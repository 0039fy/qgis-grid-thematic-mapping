# Grid and Thematic Mapping · 网格与专题制图

QGIS tools for creating and analyzing grids, styling vector layers, and mapping one or two indicators. Supports QGIS 3.40 and later. The interface follows the QGIS display language, with English and Simplified Chinese available.

## Installation

Place the contents of this repository in a folder named `universal_thematic_grid`. Zip that folder so `universal_thematic_grid/metadata.txt` is inside the archive. In QGIS, open **Plugins → Manage and Install Plugins → Install from ZIP** and select the archive. Grid tools use QGIS Processing. Rasterization uses the bundled GDAL provider.

## Use

1. In **Grid Analysis**, select a tool. Choose **Create occupied grid from points** for cells with observations, or **Create full grid from extent** to include empty cells. Open the parameters, choose a projected CRS in metres and enter the cell dimensions. Choose a file destination to keep the output.
2. Use point counts, spatial summaries, selection, clipping, or raster tools from the same panel. Keep the CRS, grid origin, and cell dimensions consistent when comparing separate runs.
3. In **Thematic Mapping**, choose a vector layer and a mapping method. Use **Indicator classes (one or two fields)** for threshold-based styles. Select the numeric fields, set breakpoints or thresholds, then adjust colors, sizes, and labels. Point layers can be previewed alongside an optional second layer.
4. Create the styled layer and save your QGIS project to retain its symbology and labels. The standard thematic editor also supports saving styles as QML.

## 中文用法

1. 将源码放在名为 `universal_thematic_grid` 的文件夹，再压缩该文件夹。ZIP 内应能看到 `universal_thematic_grid/metadata.txt`。在 QGIS 中打开「插件 → 管理并安装插件 → 从 ZIP 安装」。
2. 打开「网格分析」。只需要有点的格子时选「按点生成有效网格」，需要覆盖整个范围时选「按范围创建完整网格」。在参数窗口选择米制投影、格宽格高和输出位置。比较多期结果时，保持投影、网格起点和格子尺寸一致。
3. 打开「专题制图」，选择矢量图层和制图方式。需要按阈值制图时选择「指标分档（单项／双项）」，选择字段、设置分档，再调整颜色、符号大小和标注。点数据可以叠加第二个点图层。
4. 创建专题后保存 QGIS 工程，即可保留图层样式和分组。常规专题界面也可将样式保存为 QML。需切换中英文时，修改 QGIS 界面语言并重启。
