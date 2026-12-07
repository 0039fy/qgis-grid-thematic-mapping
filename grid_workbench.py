"""Task picker and before/after sketches for grid and raster Processing tools."""
from dataclasses import dataclass

from qgis.PyQt.QtCore import QPointF, QRectF, QSize, Qt
from qgis.PyQt.QtGui import QColor, QPainter, QPainterPath, QPalette, QPen, QPolygonF
from qgis.PyQt.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget,
)
from qgis.core import Qgis, QgsApplication

from .localization import tr


@dataclass(frozen=True)
class GridTool:
    name: str
    sketch: str
    summary: str
    inputs: str
    output: str
    captions: tuple[str, str]
    algorithms: tuple[str, ...]
    input_parameter: str = ''
    geometry: object = None


POINT = Qgis.GeometryType.Point
POLYGON = Qgis.GeometryType.Polygon
TOOLS = (
    ('Create grids', (
        GridTool('Create occupied grid from points', 'occupied', 'Create cells only where points are present. Use this for sites, samples, and event locations.',
                 'A point layer, cell width and height, and an optional numeric field.', 'Occupied cells with counts and an optional point layer with grid IDs.',
                 ('Input points', 'Cells with points'), ('thematic_grid:occupied_grid',), 'INPUT', POINT),
        GridTool('Create full grid from extent', 'extent', 'Cover an extent with a full grid, including empty cells. The tool checks the estimated size before generating the grid.',
                 'A map, layer, or drawn extent, plus cell spacing and shape.', 'A complete grid of rectangles, diamonds, or hexagons.',
                 ('Selected extent', 'Full grid'), ('thematic_grid:extent_grid',)),
    )),
    ('Analyze and refine', (
        GridTool('Count points in cells', 'count', 'Count points in each cell, with optional weights or distinct categories.',
                 'Grid polygons and a point layer, with optional weight and category fields.', 'Grid cells with counts, weighted sums or distinct category counts.',
                 ('Grid and points', 'Point count per cell'), ('native:countpointsinpolygon',), 'POLYGONS', POLYGON),
        GridTool('Summarize attributes by location', 'summary', 'Summarize attributes from other features based on their spatial relationship to each cell.',
                 'Grid polygons, a point, line, or polygon layer, a spatial relationship, and fields to summarize.', 'Grid cells with the selected statistics, such as sums or means.',
                 ('Grid and observations', 'Summary per cell'), ('native:joinbylocationsummary', 'qgis:joinbylocationsummary'),
                 'INPUT', POLYGON),
        GridTool('Select cells by location', 'select', 'Extract cells that match a spatial relationship and keep their full geometry.',
                 'A grid, a reference layer, and a spatial relationship.', 'Whole cells that match the spatial condition.',
                 ('Grid with selection boundary', 'Keep whole intersecting cells'), ('native:extractbylocation',), 'INPUT', POLYGON),
        GridTool('Clip cells to a boundary', 'clip', 'Keep the portion of each cell inside a polygon boundary.',
                 'A grid and a polygon boundary.', 'Grid cells clipped to the boundary.',
                 ('Grid with clip boundary', 'Keep the clipped portions'), ('native:clip',), 'INPUT', POLYGON),
    )),
    ('Raster tools', (
        GridTool('Raster zonal statistics', 'zonal', 'Summarize raster cell values, such as elevation or imagery, within polygon zones.',
                 'Polygon zones, a raster band, and the statistics to calculate.', 'Polygon zones with raster statistics such as mean or minimum.',
                 ('Zones and raster cells', 'Statistics per zone'), ('native:zonalstatisticsfb',), 'INPUT', POLYGON),
        GridTool('Rasterize vector data', 'rasterize', 'Convert features and their values to a regular raster.',
                 'A vector layer, pixel size, and a field or constant value to burn in.', 'A raster with the resulting pixel values.',
                 ('Vector geometry', 'Raster cells'), ('gdal:rasterize',)),
        GridTool('Raster calculator', 'calculate', 'Apply arithmetic, thresholds, or index calculations to raster bands.',
                 'Raster bands, an expression, and optional extent and resolution.', 'A new raster with the calculated values.',
                 ('Input cell values', 'Calculated cells'), ('native:rastercalc',)),
    )),
)


class GridSketch(QWidget):
    """A schematic in grid coordinates, independent of the current project."""
    def __init__(self):
        super().__init__()
        self.kind = 'occupied'
        self.setFixedHeight(170)
        self.cells = [QRectF(28 * column, 28 * row, 28, 28) for row in range(3) for column in range(4)]
        self.points = [QPointF(x, y) for x, y in ((11, 14), (17, 20), (42, 70), (67, 46), (102, 25))]
        self.boundary = QPainterPath()
        self.boundary.addPolygon(QPolygonF([QPointF(x, y) for x, y in ((12, 35), (56, 8), (95, 15), (90, 63), (42, 76))]))
        self.boundary.closeSubpath()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        scale = min(self.width() / 402, self.height() / 103)
        painter.translate(self.width() / 2 - 201 * scale, (self.height() - 84 * scale) / 2)
        painter.scale(scale, scale)
        dark = self.palette().color(QPalette.ColorRole.Base).lightness() < 125
        stroke = QColor('#a6bbc3' if not dark else '#607681')
        accent = QColor('#127089' if not dark else '#70c7d7')
        fill = QColor('#c9e8ea' if not dark else '#255263')
        painter.save()
        painter.translate(31, 0)
        self.paint_scene(painter, False, stroke, accent, fill)
        painter.restore()
        painter.setPen(QPen(accent, 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(188, 42), QPointF(215, 42))
        painter.drawPolyline(QPolygonF([QPointF(208, 35), QPointF(215, 42), QPointF(208, 49)]))
        painter.translate(259, 0)
        self.paint_scene(painter, True, stroke, accent, fill)

    def paint_scene(self, painter, result, stroke, accent, fill):
        kind = self.kind
        extent = QRectF(0, 0, 112, 84)
        if kind == 'occupied' or (kind == 'extent' and not result):
            painter.setPen(QPen(stroke, 1, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(extent)
        if (kind == 'zonal' and result) or (kind == 'rasterize' and not result):
            painter.setPen(QPen(accent, 1.5))
            painter.setBrush(fill)
            painter.drawPath(self.boundary)
            return
        mask = kind in ('select', 'clip', 'zonal')
        raster = kind in ('zonal', 'rasterize', 'calculate')
        for i, cell in enumerate(self.cells):
            hits = sum(cell.contains(point) for point in self.points)
            intersection = self.boundary.intersects(cell)
            if kind in ('occupied', 'extent') and not result:
                continue
            if result and ((kind == 'occupied' and not hits) or (kind in ('select', 'clip') and not intersection)):
                continue
            painter.setPen(QPen(stroke, .85))
            if raster:
                color = QColor(accent)
                amount = ((i * 3 + i // 4) % 11) / 12
                if kind == 'rasterize':
                    amount = .62 if self.boundary.contains(cell.center()) else 0.
                elif kind == 'calculate' and result:
                    amount = .68 if amount > .35 else .14
                color.setAlphaF(amount)
                painter.setBrush(color)
            elif result and (kind in ('occupied', 'extent', 'select', 'clip') or hits):
                painter.setBrush(fill)
            else:
                painter.setBrush(Qt.BrushStyle.NoBrush)
            if kind == 'clip' and result:
                tile = QPainterPath()
                tile.addRect(cell)
                painter.drawPath(self.boundary.intersected(tile))
            else:
                painter.drawRect(cell)
            if result and (kind == 'count' or (kind == 'summary' and hits)):
                painter.setPen(accent)
                painter.drawText(cell, int(Qt.AlignmentFlag.AlignCenter), str(hits) if kind == 'count' else str(6 + (i % 7)))
        if mask and not result:
            painter.setPen(QPen(accent, 1.5, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(self.boundary)
        if kind == 'occupied' or (kind in ('count', 'summary') and not result):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(accent)
            for point in self.points:
                painter.drawEllipse(point, 2.7, 2.7)


class GridWorkbench(QWidget):
    def __init__(self, iface):
        super().__init__()
        self.iface = iface
        self.windows = []
        self.selected_tool = None
        self.entries = {}
        self.nav = QTreeWidget()
        self.nav.setObjectName('gridToolList')
        self.nav.setHeaderHidden(True)
        self.nav.setAllColumnsShowFocus(True)
        self.nav.setIndentation(13)
        self.nav.setRootIsDecorated(False)
        self.nav.setItemsExpandable(False)
        name_width = max(self.nav.fontMetrics().horizontalAdvance(tr(tool.name))
                         for _, tools in TOOLS for tool in tools)
        self.nav.setFixedWidth(max(230, name_width + 45))
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav.setAccessibleName(tr('Grid analysis tools'))
        dark = self.palette().color(QPalette.ColorRole.Base).lightness() < 125
        for title, tools in TOOLS:
            heading = QTreeWidgetItem(self.nav, [tr(title)])
            heading.setFlags(heading.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            heading.setSizeHint(0, QSize(0, 36))
            font = heading.font(0)
            font.setBold(True)
            heading.setFont(0, font)
            heading.setForeground(0, QColor('#a6bec9' if dark else '#526a77'))
            for tool in tools:
                child = QTreeWidgetItem(heading, [tr(tool.name)])
                child.setToolTip(0, tr(tool.name))
                child.setSizeHint(0, QSize(0, 36))
                child.setData(0, Qt.ItemDataRole.UserRole, tool.sketch)
                self.entries[tool.sketch] = tool
        self.nav.expandAll()
        self.title = QLabel()
        title_font = self.title.font()
        title_font.setBold(True)
        title_font.setPointSizeF(max(15, title_font.pointSizeF() * 1.65))
        self.title.setFont(title_font)
        self.summary = self.text_label()
        self.before = self.text_label()
        self.after = self.text_label()
        for label in (self.before, self.after):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.inputs = self.text_label()
        self.output = self.text_label()
        self.context = self.text_label()
        self.sketch = GridSketch()
        self.run_button = QPushButton(tr('Set parameters and run…'))
        self.run_button.setObjectName('gridRun')
        self.run_button.setAutoDefault(False)
        self.run_button.clicked.connect(self.run_selected)
        self._build_ui()
        self.nav.currentItemChanged.connect(self.show_tool)
        self.nav.itemActivated.connect(self.run_selected)
        self.nav.setCurrentItem(self.nav.topLevelItem(0).child(0))
        if hasattr(iface, 'currentLayerChanged'):
            iface.currentLayerChanged.connect(self.update_context)

    @staticmethod
    def text_label():
        label = QLabel()
        label.setWordWrap(True)
        label.setTextFormat(Qt.TextFormat.PlainText)
        return label

    def _build_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(14)
        layout.addWidget(self.nav)
        detail = QFrame()
        detail.setObjectName('gridDetails')
        content = QVBoxLayout(detail)
        content.setContentsMargins(23, 19, 23, 19)
        content.setSpacing(11)
        content.addWidget(self.title)
        content.addWidget(self.summary)

        visual = QFrame()
        visual.setObjectName('gridVisual')
        graphic = QVBoxLayout(visual)
        graphic.setContentsMargins(12, 12, 12, 12)
        graphic.setSpacing(3)
        legend = QLabel(tr('How it works'))
        legend.setObjectName('gridCaption')
        graphic.addWidget(legend)
        graphic.addStretch()
        graphic.addWidget(self.sketch)
        captions = QHBoxLayout()
        captions.addWidget(self.before, 1)
        captions.addWidget(self.after, 1)
        graphic.addLayout(captions)
        graphic.addStretch()
        content.addWidget(visual, 1)

        data = QHBoxLayout()
        data.setSpacing(9)
        for title, label in ((tr('Input'), self.inputs), (tr('Output'), self.output)):
            panel = QFrame()
            panel.setObjectName('gridData')
            body = QVBoxLayout(panel)
            body.setContentsMargins(13, 9, 13, 10)
            header = QLabel(title)
            font = header.font()
            font.setBold(True)
            header.setFont(font)
            body.addWidget(header)
            body.addWidget(label)
            body.addStretch()
            data.addWidget(panel, 1)
        content.addLayout(data)

        footer = QHBoxLayout()
        footer.addWidget(self.context, 1)
        footer.addWidget(self.run_button)
        content.addLayout(footer)
        layout.addWidget(detail, 1)
        self.style_controls()

    def style_controls(self):
        dark = self.palette().color(QPalette.ColorRole.Base).lightness() < 125
        surface = '#233036' if dark else '#f2f7f8'
        border = '#43525a' if dark else '#d6e1e4'
        tint = '#254c59' if dark else '#dcedf1'
        ink = '#dff6fe' if dark else '#154355'
        muted = '#a6bec9' if dark else '#526a77'
        self.setStyleSheet(f'''
            QFrame#gridDetails, QTreeWidget#gridToolList {{
                background: palette(base); border: 1px solid {border}; border-radius: 8px;
            }}
            QTreeWidget#gridToolList {{ padding: 7px; outline: 0; }}
            QTreeWidget#gridToolList::item {{ padding-left: 9px; border-radius: 5px; }}
            QTreeWidget#gridToolList::item:selected {{ background: {tint}; color: {ink}; }}
            QTreeWidget#gridToolList::branch:selected {{ background: transparent; }}
            QLabel#gridCaption {{ color: {muted}; font-weight: bold; }}
            QFrame#gridVisual, QFrame#gridData {{
                background: {surface}; border: 1px solid {border}; border-radius: 6px;
            }}
            QPushButton#gridRun {{
                background: #166078; color: white; border: 1px solid #135770;
                border-radius: 5px; padding: 9px 17px; font-weight: bold;
            }}
            QPushButton#gridRun:hover, QPushButton#gridRun:focus {{ background: #0d4c66; }}
            QPushButton#gridRun:pressed {{ background: #113b50; }}
        ''')

    def show_tool(self, item, previous):
        tool = self.entries.get(item.data(0, Qt.ItemDataRole.UserRole)) if item is not None else None
        if tool is None:
            return
        self.selected_tool = tool
        self.title.setText(tr(tool.name))
        self.summary.setText(tr(tool.summary))
        self.inputs.setText(tr(tool.inputs))
        self.output.setText(tr(tool.output))
        self.before.setText(tr(tool.captions[0]))
        self.after.setText(tr(tool.captions[1]))
        self.sketch.kind = tool.sketch
        self.sketch.update()
        self.update_context()

    def active_input(self, parameter, geometry):
        layer = self.iface.activeLayer()
        if parameter and layer and layer.type() == Qgis.LayerType.Vector and layer.geometryType() == geometry:
            return layer
        return None

    def update_context(self, *_):
        if self.selected_tool is None:
            return
        active = self.active_input(self.selected_tool.input_parameter, self.selected_tool.geometry)
        if active is not None:
            self.context.setText(tr('The active layer “{layer}” will be preselected in the tool dialog.').format(layer=active.name()))
        else:
            self.context.setText(tr('Set the inputs and output location in the tool dialog.'))

    def run_selected(self, item=None, column=0):
        if isinstance(item, QTreeWidgetItem) and not item.data(0, Qt.ItemDataRole.UserRole):
            return
        if self.selected_tool is not None:
            tool = self.selected_tool
            self.open_tool(tool.algorithms, tool.input_parameter, tool.geometry)

    def open_tool(self, algorithms, input_name=None, geometry=None):
        import processing

        registry = QgsApplication.processingRegistry()
        algorithm = next((item for item in algorithms if registry.algorithmById(item)), None)
        if algorithm is None:
            QMessageBox.information(self, tr('Tool unavailable'), tr('Enable Processing in the QGIS Plugin Manager and check the algorithm provider.'))
            return
        active = self.active_input(input_name, geometry)
        params = {input_name: active} if active is not None else {}
        dialog = processing.createAlgorithmDialog(algorithm, params)
        if dialog is None:
            return
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.windows.append(dialog)
        dialog.destroyed.connect(lambda: self.windows.remove(dialog) if dialog in self.windows else None)
        dialog.show()
