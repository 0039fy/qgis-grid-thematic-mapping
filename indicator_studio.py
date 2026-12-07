"""Single and paired indicator classification with optional point overlay."""
from qgis.PyQt.QtCore import pyqtSignal, QTimer
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox, QHeaderView,
    QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QSplitter, QStackedWidget,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)
from qgis.core import (
    Qgis, QgsCoordinateTransform, QgsCsException, QgsExpression, QgsMarkerSymbol,
    QgsPalLayerSettings, QgsPointDisplacementRenderer, QgsProject, QgsRectangle,
    QgsRuleBasedRenderer, QgsSymbol, QgsTextBufferSettings, QgsTextFormat, QgsVectorLayerSimpleLabeling,
)
from qgis.gui import QgsMapCanvas, QgsMapLayerComboBox, QgsMapToolPan

from .localization import tr
from .studio import ThemeStudio, button, color_button, display_value, spin


CLASSES = (
    ('Both values are zero', '#38bf38', 1.8),
    ('Neither exceeds its threshold', '#168afa', 2.0),
    ('Only A exceeds its threshold', '#ff8b00', 3.2),
    ('Only B exceeds its threshold', '#ee1d2c', 3.2),
    ('Both exceed their thresholds', '#8725d5', 3.8),
)
SINGLE_CLASSES = (
    ('≤ 0', '#38bf38', 1.8),
    ('(0, 5]', '#168afa', 2.0),
    ('(5, 10]', '#ff8b00', 3.2),
    ('> 10', '#ee1d2c', 4.0),
)
VOICE_FIELDS = (
    ('语音单通次数', '语音单通次', '语音单�'),
    ('语音断续次数', '语音断续次', '语音断�'),
)


class ThresholdSpin(QDoubleSpinBox):
    def __init__(self, value):
        super().__init__()
        self.setDecimals(6)
        self.setRange(-1e12, 1e12)
        self.setValue(value)

    def textFromValue(self, value):
        text = super().textFromValue(value)
        separator = self.locale().decimalPoint()
        return text.rstrip('0').removesuffix(separator) if separator in text else text


class ThemeInput(QGroupBox):
    layersChanged = pyqtSignal()
    settingsChanged = pyqtSignal()

    def __init__(self, title, points_only=False):
        super().__init__(title)
        self.draft = None
        self.layer = QgsMapLayerComboBox()
        kinds = Qgis.LayerFilter.PointLayer
        if not points_only:
            kinds |= Qgis.LayerFilter.LineLayer | Qgis.LayerFilter.PolygonLayer
        self.layer.setFilters(kinds)
        self.layer.setAllowEmptyLayer(True, tr('Select a layer') if not points_only else tr('Primary layer only'))
        self.layer.setLayer(None)
        self.first = QComboBox()
        self.second = QComboBox()
        self.shape = QComboBox()
        for name, key in ((tr('Circle'), 'circle'), (tr('Square'), 'square'), (tr('Triangle'), 'triangle'), (tr('Diamond'), 'diamond')):
            self.shape.addItem(name, key)
        self.shape.setCurrentIndex(1 if points_only else 0)
        self.form = QFormLayout(self)
        self.form.addRow(tr('Layer'), self.layer)
        self.form.addRow(tr('Indicator A'), self.first)
        self.form.addRow(tr('Indicator B'), self.second)
        self.form.addRow(tr('Marker shape'), self.shape)
        self.layer.layerChanged.connect(self.set_source)
        for field in (self.first, self.second, self.shape):
            field.currentIndexChanged.connect(lambda *_: self.settingsChanged.emit())
        self.set_source(self.layer.currentLayer())

    def set_source(self, layer):
        self.draft = layer.clone() if layer is not None else None
        for control in (self.first, self.second):
            old_field = control.currentData()
            control.clear()
            control.addItem(tr('Select a numeric field'), '')
            if layer is not None:
                for field in layer.fields():
                    if field.isNumeric():
                        control.addItem(field.name(), field.name())
            control.setCurrentIndex(max(0, control.findData(old_field)))
            control.setEnabled(layer is not None)
        point = layer is not None and layer.geometryType() == Qgis.GeometryType.Point
        self.shape.setVisible(point)
        self.form.labelForField(self.shape).setVisible(point)
        self.layersChanged.emit()

    def show_second(self, enabled):
        self.form.labelForField(self.first).setText(tr('Indicator A') if enabled else tr('Indicator'))
        self.form.labelForField(self.second).setVisible(enabled)
        self.second.setVisible(enabled)

    def set_voice_fields(self, view):
        fields = ((self.first, VOICE_FIELDS[1 if view == 'inter' else 0]),)
        if view == 'combined':
            fields += ((self.second, VOICE_FIELDS[1]),)
        for control, names in fields:
            match = next((control.findData(name) for name in names if control.findData(name) >= 0), -1)
            if match >= 0:
                control.setCurrentIndex(match)
        layer = self.layer.currentLayer()
        if layer is not None:
            name = layer.name().upper()
            if name.startswith(('4G', '5G')):
                self.shape.setCurrentIndex(self.shape.findData('square' if name.startswith('4G') else 'circle'))

    def expressions(self, truncate, paired):
        first, second = self.first.currentData(), self.second.currentData()
        if not first:
            raise ValueError(tr('Select a numeric field for “{layer}”.').format(layer=self.draft.name()))
        if paired and (not second or first == second):
            raise ValueError(tr('Select two different numeric fields for “{layer}”.').format(layer=self.draft.name()))
        fields = [QgsExpression.quotedColumnRef(field) for field in ((first, second) if paired else (first,))]
        if truncate:
            return [f'(CASE WHEN {field} < 0 THEN ceil({field}) ELSE floor({field}) END)' for field in fields]
        return fields


class IndicatorStudio(QWidget):
    def __init__(self, iface):
        super().__init__()
        self.primary = ThemeInput(tr('Primary layer'))
        self.secondary = ThemeInput(tr('Overlay layer (optional, points only)'), points_only=True)
        self.canvas = QgsMapCanvas()
        self.canvas.setCanvasColor(QColor('#f4f6f7'))
        self.canvas.setMinimumSize(295, 275)
        self.pan = QgsMapToolPan(self.canvas)
        self.canvas.setMapTool(self.pan)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(190)
        self.timer.timeout.connect(self.preview)
        self.count = QComboBox()
        self.count.addItem(tr('One indicator'), 1)
        self.count.addItem(tr('Two indicators'), 2)
        self.limit_a = ThresholdSpin(5)
        self.limit_b = ThresholdSpin(5)
        self.single_limits = [ThresholdSpin(value) for value in (0, 5, 10)]
        self.label_threshold = ThresholdSpin(5)
        self.single_auto_labels = [row[0] for row in SINGLE_CLASSES]
        self.truncate = QCheckBox(tr('Truncate decimals before classifying and labeling'))
        self.distinguish_zero = QCheckBox(tr('Separate class when both values are zero'))
        self.offset = QCheckBox(tr('Spread coincident points in rings'))
        self.label_mode = QComboBox()
        for name, key in ((tr('When either threshold is exceeded'), 'above'), (tr('All valid values (labels)'), 'all'), (tr('No labels'), 'none')):
            self.label_mode.addItem(name, key)
        self.prefix_a = QLineEdit('A ')
        self.prefix_b = QLineEdit('B ')
        self.prefix_a.setAccessibleName(tr('Label prefix for indicator A'))
        self.prefix_b.setAccessibleName(tr('Label prefix for indicator B'))
        self.label_size = spin(8, 5, 32)
        self.output_name = QLineEdit(tr('Indicator map'))
        self.status = QLabel()
        self.status.setWordWrap(True)
        self._build_ui()
        for pane in (self.primary, self.secondary):
            pane.layersChanged.connect(self.change_targets)
            pane.settingsChanged.connect(self.queue_preview)
        for control in (self.truncate, self.distinguish_zero, self.offset):
            control.toggled.connect(self.queue_preview)
        for control in (self.limit_a, self.limit_b, self.label_size, self.label_threshold):
            control.valueChanged.connect(self.queue_preview)
        for control in self.single_limits:
            control.valueChanged.connect(self.update_single_labels)
        self.label_mode.currentIndexChanged.connect(self.update_label_options)
        self.count.currentIndexChanged.connect(self.change_count)
        self.prefix_a.textChanged.connect(self.queue_preview)
        self.prefix_b.textChanged.connect(self.queue_preview)
        selected = iface.activeLayer()
        if selected is not None and selected.type() == Qgis.LayerType.Vector:
            self.primary.layer.setLayer(selected)
        self.change_count()
        self.change_targets()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        toolbar = QHBoxLayout()
        toolbar.addWidget(QLabel(tr('Number of indicators')))
        toolbar.addWidget(self.count)
        toolbar.addStretch()
        voice_menu = QMenu(self)
        for title, view in ((tr('One-way audio'), 'single'), (tr('Audio breakup'), 'inter'), (tr('Combined voice quality'), 'combined')):
            voice_menu.addAction(title, lambda checked=False, mode=view: self.voice_preset(mode))
        voice_button = QPushButton(tr('Voice quality presets'))
        voice_button.setMenu(voice_menu)
        toolbar.addWidget(voice_button)
        layout.addLayout(toolbar)
        inputs = QHBoxLayout()
        inputs.addWidget(self.primary, 1)
        inputs.addWidget(self.secondary, 1)
        layout.addLayout(inputs)
        split = QSplitter()
        split.setChildrenCollapsible(False)
        controls = QWidget()
        controls.setMinimumWidth(424)
        left = QVBoxLayout(controls)
        left.setContentsMargins(0, 0, 6, 0)
        self.dual_thresholds = QWidget()
        limits = QHBoxLayout(self.dual_thresholds)
        limits.setContentsMargins(0, 0, 0, 0)
        limits.addWidget(QLabel(tr('Threshold A')))
        limits.addWidget(self.limit_a, 1)
        limits.addWidget(QLabel(tr('Threshold B')))
        limits.addWidget(self.limit_b, 1)
        left.addWidget(self.dual_thresholds)
        options_row = QHBoxLayout()
        options_row.addWidget(self.truncate)
        options_row.addWidget(self.distinguish_zero)
        options_row.addStretch()
        left.addLayout(options_row)

        self.class_tables = QStackedWidget()
        self.single_table = self.class_table(SINGLE_CLASSES, self.single_limits)
        self.table = self.class_table(CLASSES)
        self.class_tables.addWidget(self.single_table)
        self.class_tables.addWidget(self.table)
        left.addWidget(self.class_tables, 1)

        annotation = QGroupBox(tr('Map labels'))
        options = QVBoxLayout(annotation)
        label_options = QHBoxLayout()
        label_options.addWidget(QLabel(tr('Labeling')))
        label_options.addWidget(self.label_mode, 1)
        label_options.addWidget(QLabel(tr('Font size')))
        label_options.addWidget(self.label_size)
        options.addLayout(label_options)
        format_options = QHBoxLayout()
        self.prefix_a_label = QLabel(tr('Prefix'))
        self.prefix_b_label = QLabel(tr('Prefix B'))
        self.label_threshold_label = QLabel(tr('Label threshold'))
        format_options.addWidget(self.prefix_a_label)
        format_options.addWidget(self.prefix_a, 1)
        format_options.addWidget(self.prefix_b_label)
        format_options.addWidget(self.prefix_b, 1)
        format_options.addWidget(self.label_threshold_label)
        format_options.addWidget(self.label_threshold)
        options.addLayout(format_options)
        left.addWidget(annotation)
        left.addWidget(self.offset)
        split.addWidget(controls)

        display = QWidget()
        right = QVBoxLayout(display)
        right.setContentsMargins(3, 0, 0, 0)
        toolbar = QHBoxLayout()
        toolbar.addWidget(QLabel(tr('Map preview')))
        toolbar.addStretch()
        toolbar.addWidget(button(tr('Zoom to theme extent'), self.zoom_to_layers))
        right.addLayout(toolbar)
        right.addWidget(self.canvas, 1)
        right.addWidget(self.status)
        split.addWidget(display)
        split.setSizes([460, 560])
        split.setStretchFactor(1, 1)
        layout.addWidget(split, 1)
        footer = QHBoxLayout()
        footer.addWidget(QLabel(tr('Theme name')))
        footer.addWidget(self.output_name, 1)
        self.create_button = button(tr('Create theme'), self.create)
        self.create_button.setEnabled(False)
        footer.addWidget(self.create_button)
        layout.addLayout(footer)

    def class_table(self, rows, breaks=None):
        extra = int(breaks is not None)
        columns = [tr('Legend label'), tr('Color'), tr('Size (mm)')]
        if extra:
            columns.insert(0, tr('Upper limit (incl.)'))
        table = QTableWidget(len(rows), len(columns))
        table.setHorizontalHeaderLabels(columns)
        table.horizontalHeader().setSectionResizeMode(extra, QHeaderView.ResizeMode.Stretch)
        table.setColumnWidth(extra + 1, 79)
        table.setColumnWidth(extra + 2, 82)
        table.verticalHeader().hide()
        table.verticalHeader().setDefaultSectionSize(26)
        table.setAlternatingRowColors(True)
        table.setMinimumHeight(155)
        for row, (name, color, size) in enumerate(rows):
            table.setItem(row, extra, QTableWidgetItem(tr(name)))
            color_cell = color_button(color)
            color_cell.colorChanged.connect(self.queue_preview)
            table.setCellWidget(row, extra + 1, color_cell)
            size_cell = spin(size, .1, 30)
            size_cell.valueChanged.connect(self.queue_preview)
            table.setCellWidget(row, extra + 2, size_cell)
        if breaks is not None:
            limit_width = table.fontMetrics().horizontalAdvance(columns[0])
            table.setColumnWidth(0, max(98, limit_width + 18))
            for row, control in enumerate(breaks):
                table.setCellWidget(row, 0, control)
            table.setCellWidget(len(breaks), 0, QLabel(tr('  No upper limit')))
        table.itemChanged.connect(self.queue_preview)
        return table

    def is_paired(self):
        return self.count.currentData() == 2

    def change_count(self, *_):
        paired = self.is_paired()
        for pane in (self.primary, self.secondary):
            pane.show_second(paired)
        self.dual_thresholds.setVisible(paired)
        self.distinguish_zero.setVisible(paired)
        self.class_tables.setCurrentIndex(int(paired))
        self.prefix_a_label.setText(tr('Prefix A') if paired else tr('Prefix'))
        self.label_mode.setItemText(0, tr('When either threshold is exceeded') if paired else tr('When above the label threshold'))
        self.update_label_options()

    def update_label_options(self, *_):
        enabled = self.label_mode.currentData() != 'none'
        paired = self.is_paired()
        self.prefix_a.setEnabled(enabled)
        self.prefix_b.setEnabled(enabled)
        self.label_size.setEnabled(enabled)
        show_threshold = not paired and self.label_mode.currentData() == 'above'
        self.label_threshold_label.setVisible(show_threshold)
        self.label_threshold.setVisible(show_threshold)
        self.prefix_b_label.setVisible(paired)
        self.prefix_b.setVisible(paired)
        self.queue_preview()

    def update_single_labels(self, *_):
        bounds = [display_value(control.value()) for control in self.single_limits]
        labels = [f'≤ {bounds[0]}', *(f'({a}, {b}]' for a, b in zip(bounds, bounds[1:])), f'> {bounds[-1]}']
        for row, text in enumerate(labels):
            cell = self.single_table.item(row, 1)
            if cell.text() == self.single_auto_labels[row]:
                cell.setText(text)
        self.single_auto_labels = labels
        self.queue_preview()

    def queue_preview(self, *_):
        self.timer.start()

    def change_targets(self):
        self.canvas.stopRendering()
        self.canvas.setLayers([])
        point = self.primary.draft is not None and self.primary.draft.geometryType() == Qgis.GeometryType.Point
        self.secondary.setEnabled(point)
        self.offset.setVisible(point)
        area = self.primary.draft is not None and self.primary.draft.geometryType() == Qgis.GeometryType.Polygon
        self.table.setColumnHidden(2, area)
        self.single_table.setColumnHidden(3, area)
        self.zoom_to_layers()
        self.queue_preview()

    def inputs(self):
        if self.primary.draft is None:
            return []
        if self.primary.draft.geometryType() == Qgis.GeometryType.Point and self.secondary.draft is not None:
            return [self.primary, self.secondary]
        return [self.primary]

    def zoom_to_layers(self):
        if self.primary.draft is None:
            return
        crs = self.primary.draft.crs()
        self.canvas.setDestinationCrs(crs)
        extent = QgsRectangle(self.primary.draft.extent())
        for pane in self.inputs()[1:]:
            layer = pane.draft
            transform = QgsCoordinateTransform(layer.crs(), crs, QgsProject.instance())
            try:
                extent.combineExtentWith(transform.transformBoundingBox(layer.extent()))
            except QgsCsException:
                continue
        if extent.width() <= 0 or extent.height() <= 0:
            extent.grow(max(extent.width(), extent.height(), .001) * .1)
        extent.scale(1.1)
        self.canvas.setExtent(extent)
        self.canvas.refresh()

    def voice_preset(self, view='combined'):
        if self.primary.draft is None:
            self.select_named_point(self.primary, '4G米制')
        if self.secondary.draft is None and self.primary.draft is not None:
            counterpart = {'4G米制': '5G米制', '5G米制': '4G米制'}.get(self.primary.draft.name())
            if counterpart:
                self.select_named_point(self.secondary, counterpart)
        paired = view == 'combined'
        self.count.setCurrentIndex(int(paired))
        self.truncate.setChecked(True)
        self.offset.setChecked(True)
        self.label_mode.setCurrentIndex(self.label_mode.findData('above'))
        self.prefix_a.setText(tr('Breakup ') if view == 'inter' else tr('One-way '))
        self.label_threshold.setValue(5)
        if paired:
            self.limit_a.setValue(5)
            self.limit_b.setValue(5)
            self.distinguish_zero.setChecked(True)
            self.prefix_b.setText(tr('Breakup '))
            self.output_name.setText(tr('Overall voice quality'))
            names = (tr('Both values are zero'), tr('Both values are at most 5'), tr('Only one-way audio above 5'), tr('Only audio breakup above 5'), tr('Both values above 5'))
        else:
            for control, value in zip(self.single_limits, (0, 5, 10)):
                control.setValue(value)
            self.output_name.setText(tr('Audio breakup') if view == 'inter' else tr('One-way audio'))
            names = (tr('0 events'), tr('1–5 events'), tr('6–10 events'), tr('More than 10 events'))
            self.single_auto_labels = list(names)
        table = self.table if paired else self.single_table
        column = 0 if paired else 1
        for row, (_, color, size) in enumerate(CLASSES if paired else SINGLE_CLASSES):
            table.item(row, column).setText(names[row])
            table.cellWidget(row, column + 1).setColor(QColor(color))
            table.cellWidget(row, column + 2).setValue(size)
        for pane in self.inputs():
            pane.set_voice_fields(view)
        self.queue_preview()

    @staticmethod
    def select_named_point(pane, name):
        matches = QgsProject.instance().mapLayersByName(name)
        if len(matches) == 1 and matches[0].type() == Qgis.LayerType.Vector:
            if matches[0].geometryType() == Qgis.GeometryType.Point:
                pane.layer.setLayer(matches[0])

    def symbol(self, pane, color, size):
        geometry = pane.draft.geometryType()
        if geometry == Qgis.GeometryType.Point:
            symbol = QgsMarkerSymbol.createSimple({'name': pane.shape.currentData(), 'size': str(size),
                                                  'outline_color': '255,255,255,255', 'outline_width': '.12'})
        else:
            symbol = QgsSymbol.defaultSymbol(geometry)
            if geometry == Qgis.GeometryType.Line:
                symbol.setWidth(size)
        symbol.setColor(color)
        return symbol

    def classifications(self, fields, breaks):
        if len(fields) == 1:
            value = fields[0]
            limits = [repr(bound) for bound in breaks]
            clauses = [f'{value} <= {limits[0]}']
            clauses.extend(f'{value} > {low} AND {value} <= {high}' for low, high in zip(limits, limits[1:]))
            clauses.append(f'{value} > {limits[-1]}')
            return self.single_table, 1, list(enumerate(clauses)), f'{value} > {self.label_threshold.value()!r}'
        a, b = fields
        a_high, b_high = f'{a} > {self.limit_a.value()!r}', f'{b} > {self.limit_b.value()!r}'
        roots = [f'{a} = 0 AND {b} = 0', f'NOT ({a_high}) AND NOT ({b_high})',
                 f'{a_high} AND NOT ({b_high})', f'NOT ({a_high}) AND {b_high}', f'{a_high} AND {b_high}']
        zero = self.distinguish_zero.isChecked()
        cases = []
        for row in range(0 if zero else 1, len(roots)):
            clause = f'({roots[row]})'
            if row > 0 and zero:
                clause += f' AND NOT ({roots[0]})'
            cases.append((row, clause))
        return self.table, 0, cases, f'{a_high} OR {b_high}'

    def style(self, pane, fields, breaks):
        valid = ' AND '.join(f'{field} IS NOT NULL' for field in fields)
        table, column, cases, exceeded = self.classifications(fields, breaks)
        root = QgsRuleBasedRenderer.Rule(None)
        for row, case in cases:
            color = table.cellWidget(row, column + 1).color()
            size = table.cellWidget(row, column + 2).value()
            rule = QgsRuleBasedRenderer.Rule(self.symbol(pane, color, size))
            rule.setFilterExpression(f'({valid}) AND ({case})')
            rule.setLabel(table.item(row, column).text())
            root.appendChild(rule)
        missing = QgsRuleBasedRenderer.Rule(self.symbol(pane, QColor('#999999'), 2.0))
        missing.setFilterExpression(f'NOT ({valid})')
        missing.setLabel(tr('No data'))
        root.appendChild(missing)
        renderer = QgsRuleBasedRenderer(root)
        layer = pane.draft
        if layer.geometryType() == Qgis.GeometryType.Point and self.offset.isChecked():
            displacement = QgsPointDisplacementRenderer()
            displacement.setEmbeddedRenderer(renderer)
            displacement.setPlacement(QgsPointDisplacementRenderer.ConcentricRings)
            displacement.setTolerance(1e-9)
            displacement.setToleranceUnit(Qgis.RenderUnit.MapUnits)
            displacement.setCircleWidth(0)
            displacement.setCircleColor(QColor(0, 0, 0, 0))
            displacement.setCenterSymbol(QgsMarkerSymbol.createSimple({'color': '0,0,0,0', 'size': '0'}))
            renderer = displacement
        layer.setRenderer(renderer)
        self.set_labeling(layer, fields, valid, exceeded)

    def set_labeling(self, layer, fields, valid, exceeded):
        mode = self.label_mode.currentData()
        if mode == 'none':
            layer.setLabelsEnabled(False)
            return
        condition = f'({valid}) AND ({exceeded})' if mode == 'above' else valid
        labels = [f'{QgsExpression.quotedString(prefix.text())} || to_string({field})'
                  for prefix, field in zip((self.prefix_a, self.prefix_b), fields)]
        text = " || ' ' || ".join(labels)
        settings = QgsPalLayerSettings()
        settings.fieldName = f'CASE WHEN {condition} THEN {text} END'
        settings.isExpression = True
        fmt = QgsTextFormat()
        fmt.setSize(self.label_size.value())
        fmt.setColor(QColor('#8a531a'))
        halo = QgsTextBufferSettings()
        halo.setEnabled(True)
        halo.setSize(.55)
        halo.setColor(QColor('white'))
        fmt.setBuffer(halo)
        settings.setFormat(fmt)
        layer.setLabeling(QgsVectorLayerSimpleLabeling(settings))
        layer.setLabelsEnabled(True)

    def preview(self):
        panes = self.inputs()
        self.table.setRowHidden(0, not self.distinguish_zero.isChecked())
        paired = self.is_paired()
        breaks = [control.value() for control in self.single_limits]
        try:
            if not panes:
                raise ValueError(tr('Select the primary layer.'))
            if len(panes) == 2 and self.primary.layer.currentLayer() == self.secondary.layer.currentLayer():
                raise ValueError(tr('Choose a different layer for the overlay.'))
            if not paired and any(low >= high for low, high in zip(breaks, breaks[1:])):
                raise ValueError(tr('Class limits for one indicator must be in ascending order.'))
            rules = [pane.expressions(self.truncate.isChecked(), paired) for pane in panes]
        except ValueError as error:
            self.canvas.setLayers([])
            self.status.setText(str(error))
            self.create_button.setEnabled(False)
            return False
        for pane, fields in zip(panes, rules):
            self.style(pane, fields, breaks)
        self.canvas.setLayers([pane.draft for pane in panes])
        self.canvas.refresh()
        self.create_button.setEnabled(True)
        self.status.setText(tr('Previewing the shared classes for both layers.') if len(panes) == 2 else tr('Previewing the current classes and labels.'))
        return True

    def create(self):
        if not self.preview():
            return
        project = QgsProject.instance()
        name = self.output_name.text().strip() or (tr('Two-indicator map') if self.is_paired() else tr('One-indicator map'))
        panes = self.inputs()
        group = project.layerTreeRoot().insertGroup(0, name) if len(panes) > 1 else None
        for pane in panes:
            layer = pane.draft.clone()
            layer.setName(f'{pane.draft.name()} · {name}' if group else name)
            project.addMapLayer(layer, group is None)
            if group is not None:
                group.addLayer(layer)
        self.status.setText(tr('Created “{name}” with {count} thematic layer(s). Save the project to keep the styles.').format(name=name, count=len(panes)))


class ThematicWorkspace(QWidget):
    def __init__(self, iface):
        super().__init__()
        self.standard = ThemeStudio(iface, include_indicators=True)
        self.indicators = IndicatorStudio(iface)
        self.pages = QStackedWidget()
        self.pages.addWidget(self.standard)
        self.pages.addWidget(self.indicators)
        layout = QVBoxLayout(self)
        toolbar = QFormLayout()
        toolbar.addRow(tr('Mapping method'), self.standard.mode)
        layout.addLayout(toolbar)
        layout.addWidget(self.pages, 1)
        self.standard.mode.currentIndexChanged.connect(self.show_editor)

    def show_editor(self, *_):
        indicator_mode = self.standard.mode.currentData() == 'indicators'
        if indicator_mode:
            source = self.standard.layer.currentLayer()
            if source is not None and self.indicators.primary.layer.currentLayer() is None:
                self.indicators.primary.layer.setLayer(source)
            self.indicators.queue_preview()
        else:
            self.indicators.timer.stop()
            self.indicators.canvas.stopRendering()
        self.pages.setCurrentWidget(self.indicators if indicator_mode else self.standard)
