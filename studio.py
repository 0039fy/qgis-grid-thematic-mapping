"""Vector styling on a draft layer, with the native QGIS map renderer."""
import math

from qgis.PyQt.QtCore import QSignalBlocker, Qt, QTimer
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QPushButton, QSizePolicy, QSpinBox, QSplitter,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)
from qgis.core import (
    Qgis, QgsApplication, QgsCategorizedSymbolRenderer, QgsExpression, QgsGradientColorRamp,
    QgsHeatmapRenderer, QgsMapLayer, QgsPalLayerSettings, QgsPointDisplacementRenderer, QgsProject,
    QgsRectangle, QgsRendererCategory,
    QgsRuleBasedRenderer, QgsSingleSymbolRenderer, QgsStyle, QgsSymbol, QgsTextBufferSettings,
    QgsTextFormat, QgsVariantUtils, QgsVectorLayerSimpleLabeling,
)
from qgis.gui import (QgsColorButton, QgsColorRampButton, QgsMapCanvas, QgsMapLayerComboBox,
                      QgsMapToolPan, QgsRendererPropertiesDialog)


STYLE_CATEGORIES = (QgsMapLayer.StyleCategory.Symbology | QgsMapLayer.StyleCategory.Rendering |
                    QgsMapLayer.StyleCategory.Labeling)


def button(text, callback):
    widget = QPushButton(text)
    widget.clicked.connect(callback)
    return widget


def spin(value, minimum, maximum):
    widget = QDoubleSpinBox()
    widget.setRange(minimum, maximum)
    widget.setValue(value)
    return widget


def color_button(color):
    widget = QgsColorButton()
    widget.setColor(QColor(color))
    return widget


def display_value(value):
    return repr(value).removesuffix('.0')


from .localization import tr


class ThemeStudio(QWidget):
    def __init__(self, iface, include_indicators=False):
        super().__init__()
        self.iface = iface
        self.include_indicators = include_indicators
        self.draft = None
        self.rows = []
        self.auto_labels = []
        self.mode = QComboBox()
        self.layer = QgsMapLayerComboBox()
        self.layer.setFilters(Qgis.LayerFilter.PointLayer | Qgis.LayerFilter.LineLayer | Qgis.LayerFilter.PolygonLayer)
        self.layer.setAllowEmptyLayer(True, tr('Select a layer'))
        self.field = QComboBox()
        self.method = QComboBox()
        for name, key in ((tr('Equal interval'), 'EqualInterval'), (tr('Quantile'), 'Quantile'),
                          (tr('Natural breaks (Jenks)'), 'Jenks'), (tr('Pretty breaks'), 'Pretty')):
            if QgsApplication.classificationMethodRegistry().method(key):
                self.method.addItem(name, key)
        self.classes = QSpinBox()
        self.classes.setRange(2, 12)
        self.classes.setValue(5)
        self.ramp = QgsColorRampButton()
        self.ramp.setShowRandomColorRamp(False)
        self.ramp.setColorRamp(QgsStyle.defaultStyle().colorRamp('Viridis') or
                               QgsGradientColorRamp(QColor('#dcecf4'), QColor('#145481')))
        self.base_color = color_button('#216787')
        self.shape = QComboBox()
        for name, key in ((tr('Circle'), 'circle'), (tr('Square'), 'square'), (tr('Triangle'), 'triangle'), (tr('Diamond'), 'diamond')):
            self.shape.addItem(name, key)
        self.base_size = spin(2.6, .2, 20)
        self.max_size = spin(8, .2, 30)
        self.opacity = spin(92, 1, 100)
        self.radius = spin(10, .1, 100)
        self.label_field = QComboBox()
        self.label_size = spin(9, 5, 32)
        self.output_name = QLineEdit()
        self.offset = QCheckBox(tr('Spread coincident points in rings'))
        self.offset.setToolTip(tr('Moves symbols on the map while keeping feature coordinates.'))
        self.canvas = QgsMapCanvas()
        self.canvas.setCanvasColor(QColor('#f4f6f7'))
        self.canvas.setMinimumSize(295, 280)
        self.pan = QgsMapToolPan(self.canvas)
        self.canvas.setMapTool(self.pan)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(190)
        self.timer.timeout.connect(self.preview)

        self._build_ui()
        self.layer.layerChanged.connect(self.change_layer)
        self.mode.currentIndexChanged.connect(self.change_mode)
        self.field.currentIndexChanged.connect(self.clear_classes)
        self.ramp.colorRampChanged.connect(self.apply_ramp)
        for widget in (self.base_color, self.opacity, self.base_size, self.max_size, self.radius,
                       self.label_size, self.label_field, self.shape, self.offset):
            signal = (getattr(widget, 'colorChanged', None) or getattr(widget, 'valueChanged', None)
                      or getattr(widget, 'currentIndexChanged', None) or widget.toggled)
            signal.connect(self.queue_preview)
        self.table.itemChanged.connect(self.change_cell)
        selected = iface.activeLayer()
        if selected is not None:
            self.layer.setLayer(selected)
        self.change_layer(self.layer.currentLayer())

    def _build_ui(self):
        outer = QVBoxLayout(self)
        if self.include_indicators:
            outer.setContentsMargins(0, 0, 0, 0)
        inputs = QFormLayout()
        inputs.addRow(tr('Data layer'), self.layer)
        if not self.include_indicators:
            inputs.addRow(tr('Mapping method'), self.mode)
        outer.addLayout(inputs)
        split = QSplitter()
        split.setChildrenCollapsible(False)
        controls = QWidget()
        controls.setMinimumWidth(400)
        left = QVBoxLayout(controls)
        left.setContentsMargins(0, 0, 10, 0)
        self.form = QFormLayout()
        self.form.addRow(tr('Field to map'), self.field)
        self.classification = QWidget()
        classification = QHBoxLayout(self.classification)
        classification.setContentsMargins(0, 0, 0, 0)
        classification.addWidget(self.method, 1)
        classification.addWidget(self.classes)
        self.form.addRow(tr('Method and class count'), self.classification)
        self.form.addRow(tr('Color ramp'), self.ramp)
        self.form.addRow(tr('Color'), self.base_color)
        self.form.addRow(tr('Marker shape'), self.shape)
        self.form.addRow(tr('Marker size / line width (mm)'), self.base_size)
        self.form.addRow(tr('Maximum marker size (mm)'), self.max_size)
        self.form.addRow(tr('Heatmap radius (mm)'), self.radius)
        self.form.addRow(tr('Opacity (%)'), self.opacity)
        left.addLayout(self.form)
        row = QHBoxLayout()
        self.classify_button = button(tr('Classify'), self.classify)
        self.add_button = button(tr('Add break'), self.add_break)
        self.remove_button = button(tr('Remove selected break'), self.remove_break)
        for control in (self.classify_button, self.add_button, self.remove_button):
            row.addWidget(control)
        left.addLayout(row)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels([tr('Upper limit / value'), tr('Legend label'), tr('Color')])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 105)
        self.table.setColumnWidth(2, 72)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(27)
        self.table.setAlternatingRowColors(True)
        self.table.setMinimumHeight(130)
        self.table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        left.addWidget(self.table, 1)
        self.label_box = QGroupBox(tr('Map labels'))
        label_form = QHBoxLayout(self.label_box)
        label_form.addWidget(QLabel(tr('Field')))
        label_form.addWidget(self.label_field, 1)
        label_form.addWidget(QLabel(tr('Font size')))
        label_form.addWidget(self.label_size)
        left.addWidget(self.label_box)
        left.addWidget(self.offset)
        split.addWidget(controls)
        display = QWidget()
        right = QVBoxLayout(display)
        right.setContentsMargins(3, 0, 0, 0)
        toolbar = QHBoxLayout()
        toolbar.addWidget(QLabel(tr('Map preview')))
        toolbar.addStretch()
        toolbar.addWidget(button(tr('Zoom to layer'), self.zoom_to_layer))
        toolbar.addWidget(button(tr('Use project map extent'), self.zoom_to_project))
        right.addLayout(toolbar)
        right.addWidget(self.canvas, 1)
        right.addWidget(self.status)
        split.addWidget(display)
        split.setStretchFactor(1, 1)
        split.setSizes([440, 610])
        outer.addWidget(split, 1)
        row = QHBoxLayout()
        row.addWidget(button(tr('Advanced QGIS style…'), self.open_native))
        row.addWidget(button(tr('Load style…'), self.load_style))
        row.addWidget(button(tr('Save style…'), self.save_style))
        row.addStretch()
        outer.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel(tr('Output layer name')))
        row.addWidget(self.output_name, 1)
        self.create_button = button(tr('Create styled layer'), self.create)
        self.create_button.setEnabled(False)
        row.addWidget(self.create_button)
        outer.addLayout(row)

    def _show_row(self, widget, show):
        widget.setVisible(show)
        self.form.labelForField(widget).setVisible(show)

    def change_layer(self, source):
        self.canvas.stopRendering()
        self.canvas.setLayers([])
        self.timer.stop()
        self.draft = source.clone() if source is not None else None
        self.label_field.clear()
        self.label_field.addItem(tr('No labels'), '')
        keep_mode = self.mode.currentData()
        with QSignalBlocker(self.mode):
            self.mode.clear()
            for name, key in ((tr('Single symbol'), 'single'), (tr('Graduated colors'), 'graduated'),
                              (tr('Unique values'), 'category')):
                self.mode.addItem(name, key)
            if self.is_point():
                self.mode.addItem(tr('Graduated marker size'), 'size')
                self.mode.addItem(tr('Point density heatmap'), 'heat')
            if self.include_indicators:
                self.mode.addItem(tr('Indicator classes (one or two fields)'), 'indicators')
            self.mode.addItem(tr('Custom / advanced QGIS style'), 'native')
            self.mode.setCurrentIndex(max(0, self.mode.findData(keep_mode)))
        if self.draft is not None:
            for field in source.fields():
                self.label_field.addItem(field.name(), field.name())
            self.output_name.setText(source.name() + tr(' · Thematic'))
            self.canvas.setDestinationCrs(source.crs())
            self.zoom_to_layer()
        else:
            self.output_name.clear()
        self.change_mode()

    def is_point(self):
        return self.draft is not None and self.draft.geometryType() == Qgis.GeometryType.Point

    def change_mode(self):
        mode = self.mode.currentData()
        if mode == 'indicators':
            self.timer.stop()
            self.canvas.stopRendering()
            return
        graded = mode in ('graduated', 'size')
        categorical = mode == 'category'
        native = mode == 'native'
        heat = mode == 'heat'
        with QSignalBlocker(self.field):
            self.field.clear()
            self.field.addItem(tr('Unweighted (equal weight per point)') if heat else tr('Select a field'), '')
            if self.draft:
                for field in self.draft.fields():
                    if categorical or field.isNumeric():
                        self.field.addItem(field.name(), field.name())
        for widget, visible in ((self.field, graded or categorical or heat), (self.classification, graded),
                                (self.ramp, mode in ('graduated', 'category', 'heat')),
                                (self.base_color, mode in ('single', 'size')),
                                (self.shape, self.is_point() and not heat and not native),
                                (self.base_size, not heat and not native and self.draft is not None
                                 and self.draft.geometryType() != Qgis.GeometryType.Polygon),
                                (self.max_size, mode == 'size'), (self.radius, heat),
                                (self.opacity, not native)):
            self._show_row(widget, visible)
        self.classify_button.setVisible(graded or categorical)
        self.add_button.setVisible(graded)
        self.remove_button.setVisible(graded)
        self.table.setVisible(graded or categorical)
        self.table.setColumnHidden(2, mode == 'size')
        self.offset.setVisible(self.is_point() and not heat and not native)
        self.label_box.setVisible(not heat and not native)
        self.clear_classes()

    def zoom_to_layer(self):
        if self.draft is not None:
            extent = QgsRectangle(self.draft.extent())
            if extent.width() <= 0 or extent.height() <= 0:
                extent.grow(max(extent.width(), extent.height(), .001) * .13)
            extent.scale(1.12)
            self.canvas.setExtent(extent)
            self.canvas.refresh()

    def zoom_to_project(self):
        if self.draft is not None:
            from qgis.core import QgsCoordinateTransform, QgsCsException
            canvas = self.iface.mapCanvas()
            transform = QgsCoordinateTransform(canvas.mapSettings().destinationCrs(),
                                               self.draft.crs(), QgsProject.instance())
            try:
                self.canvas.setExtent(transform.transformBoundingBox(canvas.extent()))
                self.canvas.refresh()
            except QgsCsException:
                self.status.setText(tr('The project extent could not be transformed to the layer CRS.'))

    def queue_preview(self, *args):
        self.timer.start()

    def clear_classes(self, *args):
        self.rows = []
        self.auto_labels = []
        self.table.setRowCount(0)
        self.queue_preview()

    def class_color(self, index, count):
        ramp = self.ramp.colorRamp()
        return ramp.color(index / max(count - 1, 1)) if ramp else QColor('#216787')

    def fill_table(self, rows):
        self.rows = rows
        self.auto_labels = [row[2] for row in rows]
        with QSignalBlocker(self.table):
            self.table.setRowCount(0)
            for index, (value, visible, label, color, editable) in enumerate(rows):
                self.table.insertRow(index)
                cell = QTableWidgetItem(visible)
                if not editable:
                    cell.setFlags(cell.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(index, 0, cell)
                self.table.setItem(index, 1, QTableWidgetItem(label))
                color_cell = color_button(color)
                color_cell.colorChanged.connect(self.queue_preview)
                self.table.setCellWidget(index, 2, color_cell)
        self.queue_preview()

    @staticmethod
    def numeric_labels(upper):
        if not upper:
            return [tr('All valid values')]
        values = [display_value(bound) for bound in upper]
        return [f'≤ {values[0]}', *(f'({left}, {right}]' for left, right in zip(values, values[1:])),
                f'> {values[-1]}']

    def change_cell(self, item):
        if item.column() == 0 and self.mode.currentData() in ('graduated', 'size'):
            try:
                labels = self.numeric_labels(self._read_breaks())
            except ValueError:
                labels = self.auto_labels
            with QSignalBlocker(self.table):
                for index, label in enumerate(labels):
                    cell = self.table.item(index, 1)
                    if cell.text() == self.auto_labels[index]:
                        cell.setText(label)
            self.auto_labels = labels
        self.queue_preview()

    def numeric_rows(self, upper, preserved=None):
        rows = []
        for index, label in enumerate(self.numeric_labels(upper)):
            bound = upper[index] if index < len(upper) else None
            visible = display_value(bound) if bound is not None else tr('No upper limit')
            _, color = (preserved or {}).get(bound, (None, self.class_color(index, len(upper) + 1)))
            rows.append((bound, visible, label, color, bound is not None))
        self.fill_table(rows)
        if preserved:
            with QSignalBlocker(self.table):
                for index, row in enumerate(rows):
                    label, _ = preserved.get(row[0], (None, None))
                    if label is not None:
                        self.table.item(index, 1).setText(label)

    def classify(self):
        if not self.draft or not self.field.currentData():
            self.status.setText(tr('Select a field to classify.'))
            return
        field = self.field.currentData()
        if self.mode.currentData() == 'category':
            values = self.draft.uniqueValues(self.draft.fields().lookupField(field), 201)
            if len(values) > 200:
                self.status.setText(tr(
                    'The field has more than 200 categories. Choose a field with fewer values '
                    'or select categories in Advanced QGIS style.'
                ))
                return
            categories = sorted((v for v in values if not QgsVariantUtils.isNull(v)), key=lambda v: str(v).casefold())
            self.fill_table([(v, str(v), str(v), self.class_color(i, len(categories)), False)
                             for i, v in enumerate(categories)])
        else:
            method = QgsApplication.classificationMethodRegistry().method(self.method.currentData())
            ranges, error = method.classesV2(self.draft, QgsExpression.quotedColumnRef(field), self.classes.value())
            if error or not ranges:
                self.status.setText(error or tr('The selected field has no values to classify.'))
                return
            bounds = sorted({r.upperBound() for r in ranges if math.isfinite(r.upperBound())})
            self.numeric_rows(bounds[:-1])

    def _read_breaks(self):
        return [float(self.table.item(i, 0).text()) for i in range(max(0, len(self.rows) - 1))]

    def current_class_styles(self, breaks):
        styles = {}
        for index, bound in enumerate([*breaks, None] if self.rows else []):
            label = self.table.item(index, 1).text()
            styles[bound] = (label if label != self.auto_labels[index] else None,
                             self.table.cellWidget(index, 2).color())
        return styles

    def add_break(self):
        try:
            current = self._read_breaks()
            preserved = self.current_class_styles(current)
            current.append(current[-1] + max(1., abs(current[-1]) * .1) if current else 0.)
            self.numeric_rows(current, preserved)
        except ValueError:
            self.status.setText(tr('Enter valid numbers for the existing class limits first.'))

    def remove_break(self):
        try:
            row = self.table.currentRow()
            current = self._read_breaks()
            if 0 <= row < len(current):
                preserved = self.current_class_styles(current)
                current.pop(row)
                self.numeric_rows(current, preserved)
        except ValueError:
            self.status.setText(tr('Enter valid numbers for the existing class limits first.'))

    def apply_ramp(self, *args):
        for row in range(self.table.rowCount()):
            self.table.cellWidget(row, 2).setColor(self.class_color(row, self.table.rowCount()))
        self.queue_preview()

    def symbol(self, color, size):
        symbol = QgsSymbol.defaultSymbol(self.draft.geometryType())
        symbol.setColor(color)
        if self.is_point():
            from qgis.core import QgsMarkerSymbol
            symbol = QgsMarkerSymbol.createSimple({'name': self.shape.currentData(), 'size': str(size),
                                                  'outline_color': '255,255,255,255', 'outline_width': '.12'})
            symbol.setColor(color)
        elif self.draft.geometryType() == Qgis.GeometryType.Line:
            symbol.setWidth(size)
        symbol.setOpacity(self.opacity.value() / 100)
        return symbol

    def make_renderer(self):
        mode = self.mode.currentData()
        field = self.field.currentData()
        if mode == 'heat':
            renderer = QgsHeatmapRenderer()
            ramp = self.ramp.colorRamp()
            if isinstance(ramp, QgsGradientColorRamp):
                low = ramp.color1()
                low.setAlpha(0)
                ramp.setColor1(low)
            renderer.setColorRamp(ramp)
            renderer.setRadius(self.radius.value())
            renderer.setRadiusUnit(Qgis.RenderUnit.Millimeters)
            if field:
                column = QgsExpression.quotedColumnRef(field)
                renderer.setWeightExpression(f'max(0, coalesce({column}, 0))')
            return renderer
        if mode == 'single':
            renderer = QgsSingleSymbolRenderer(self.symbol(self.base_color.color(), self.base_size.value()))
        elif mode == 'category' and field and self.rows:
            size = self.base_size.value()
            categories = [QgsRendererCategory(row[0], self.symbol(self.table.cellWidget(index, 2).color(), size),
                                              self.table.item(index, 1).text())
                          for index, row in enumerate(self.rows)]
            categories.append(QgsRendererCategory(None, self.symbol(QColor('#999999'), size), tr('No data or other values')))
            renderer = QgsCategorizedSymbolRenderer(field, categories)
        else:
            if not field or not self.rows:
                raise ValueError(tr('Select a field, then choose Classify. You can also add class breaks manually.'))
            if mode == 'size' and self.max_size.value() < self.base_size.value():
                raise ValueError(tr('The maximum marker size must be at least the base size.'))
            col = QgsExpression.quotedColumnRef(field)
            renderer = QgsRuleBasedRenderer(self.symbol(self.base_color.color(), self.base_size.value()))
            root = renderer.rootRule()
            for child in list(root.children()):
                root.removeChild(child)
            bounds = self._read_breaks()
            if any(not math.isfinite(x) for x in bounds) or any(x >= y for x, y in zip(bounds, bounds[1:])):
                raise ValueError(tr('Class limits must be finite numbers in ascending order.'))
            filters = []
            for index in range(len(self.rows)):
                terms = [f'{col} IS NOT NULL']
                if index > 0:
                    terms.append(f'{col} > {bounds[index - 1]!r}')
                if index < len(bounds):
                    terms.append(f'{col} <= {bounds[index]!r}')
                filters.append(' AND '.join(terms))
            for index, condition in enumerate(filters):
                size = self.base_size.value()
                if mode == 'size':
                    size += (self.max_size.value() - size) * index / max(1, len(filters) - 1)
                color = self.base_color.color() if mode == 'size' else self.table.cellWidget(index, 2).color()
                rule = QgsRuleBasedRenderer.Rule(self.symbol(color, size))
                rule.setFilterExpression(condition)
                rule.setLabel(self.table.item(index, 1).text())
                root.appendChild(rule)
            missing = QgsRuleBasedRenderer.Rule(self.symbol(QColor('#999999'), self.base_size.value()))
            missing.setFilterExpression(col + ' IS NULL')
            missing.setLabel(tr('No data'))
            root.appendChild(missing)
        if self.is_point() and self.offset.isChecked():
            displaced = QgsPointDisplacementRenderer()
            displaced.setEmbeddedRenderer(renderer)
            displaced.setPlacement(QgsPointDisplacementRenderer.ConcentricRings)
            displaced.setTolerance(1e-9)
            displaced.setToleranceUnit(Qgis.RenderUnit.MapUnits)
            displaced.setCircleColor(QColor(0, 0, 0, 0))
            return displaced
        return renderer

    def preview(self):
        if self.mode.currentData() == 'indicators':
            return False
        if self.draft is None:
            self.create_button.setEnabled(False)
            self.status.setText(tr('Select a vector layer from the project.'))
            return False
        mode = self.mode.currentData()
        try:
            if mode != 'native':
                self.draft.setRenderer(self.make_renderer())
                self.draft.setOpacity(self.opacity.value() / 100 if mode == 'heat' else 1.)
                field = self.label_field.currentData()
                if field and mode != 'heat':
                    settings = QgsPalLayerSettings()
                    settings.fieldName = field
                    fmt = QgsTextFormat()
                    fmt.setSize(self.label_size.value())
                    halo = QgsTextBufferSettings()
                    halo.setEnabled(True)
                    halo.setSize(.65)
                    halo.setColor(QColor('white'))
                    fmt.setBuffer(halo)
                    settings.setFormat(fmt)
                    self.draft.setLabeling(QgsVectorLayerSimpleLabeling(settings))
                    self.draft.setLabelsEnabled(True)
                else:
                    self.draft.setLabelsEnabled(False)
        except ValueError as error:
            self.create_button.setEnabled(False)
            self.canvas.setLayers([])
            self.status.setText(str(error))
            return False
        self.create_button.setEnabled(True)
        self.canvas.setLayers([self.draft])
        self.canvas.refresh()
        self.status.setText(tr('Previewing the current style. Save the QGIS project after creating the layer.'))
        return True

    def open_native(self):
        if self.draft is None:
            return
        self.preview()
        dialog = QgsRendererPropertiesDialog(self.draft, QgsStyle.defaultStyle(), False, self)
        dialog.setMapCanvas(self.canvas)
        if (getattr(dialog, 'exec', None) or dialog.exec_)():
            self.mode.setCurrentIndex(self.mode.findData('native'))
            self.preview()

    def load_style(self):
        if self.draft is None:
            return
        path, _ = QFileDialog.getOpenFileName(self, tr('Load QGIS style'), '', tr('QGIS style (*.qml)'))
        if path:
            message, ok = self.draft.loadNamedStyle(path, STYLE_CATEGORIES)
            if ok:
                self.mode.setCurrentIndex(self.mode.findData('native'))
                self.preview()
            else:
                self.status.setText(message)

    def save_style(self):
        if not self.preview():
            return
        path, _ = QFileDialog.getSaveFileName(self, tr('Save QGIS style'), '', tr('QGIS style (*.qml)'))
        if path:
            message, ok = self.draft.saveNamedStyle(path if path.lower().endswith('.qml') else path + '.qml',
                                                   STYLE_CATEGORIES)
            self.status.setText(tr('Style saved.') if ok else message)

    def create(self):
        if not self.preview():
            return
        layer = self.draft.clone()
        layer.setName(self.output_name.text().strip() or self.draft.name() + tr(' · Thematic'))
        QgsProject.instance().addMapLayer(layer)
        self.iface.setActiveLayer(layer)
        self.status.setText(tr('Added “{layer}”. Save the project to keep editing this layer.').format(layer=layer.name()))
