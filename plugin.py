"""QGIS entry point and launchers for grid and raster Processing workflows."""
from pathlib import Path

from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QDialog, QHBoxLayout, QTabWidget, QVBoxLayout
from qgis.core import QgsApplication

try:
    from qgis.PyQt.QtGui import QAction
except ImportError:
    from qgis.PyQt.QtWidgets import QAction

from .localization import tr
from .grid_processing import WorkbenchProvider
from .grid_workbench import GridWorkbench
from .indicator_studio import ThematicWorkspace
from .studio import button


class MainDialog(QDialog):
    def __init__(self, iface):
        super().__init__(iface.mainWindow())
        self.setWindowTitle(tr('Grid and Thematic Mapping'))
        self.setMinimumSize(795, 540)
        self.resize(1040, 735)
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        self.grid = GridWorkbench(iface)
        self.thematic = ThematicWorkspace(iface)
        tabs.addTab(self.grid, tr('Grid Analysis'))
        tabs.addTab(self.thematic, tr('Thematic Mapping'))
        layout.addWidget(tabs)
        footer = QHBoxLayout()
        footer.addStretch()
        footer.addWidget(button(tr('Close'), self.close))
        layout.addLayout(footer)


class GridThematicPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.provider = WorkbenchProvider()
        self.dialog = None
        self.action = None
        self.menu = tr('Grid and Thematic Mapping')

    def initGui(self):
        QgsApplication.processingRegistry().addProvider(self.provider)
        self.action = QAction(QIcon(str(Path(__file__).with_name('icon.png'))), self.menu, self.iface.mainWindow())
        self.action.triggered.connect(self.run)
        self.iface.addPluginToMenu(self.menu, self.action)
        self.iface.addToolBarIcon(self.action)

    def run(self):
        if self.dialog is None:
            self.dialog = MainDialog(self.iface)
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def unload(self):
        if self.dialog is not None:
            for window in self.dialog.grid.windows[:]:
                window.close()
            self.dialog.thematic.standard.canvas.stopRendering()
            self.dialog.thematic.indicators.canvas.stopRendering()
            self.dialog.close()
            self.dialog.deleteLater()
            self.dialog = None
        if self.action is not None:
            self.iface.removePluginMenu(self.menu, self.action)
            self.iface.removeToolBarIcon(self.action)
            self.action.deleteLater()
        QgsApplication.processingRegistry().removeProvider(self.provider)
