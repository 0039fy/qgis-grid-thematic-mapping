# 网格与专题制图 · Grid and Thematic Mapping

[中文快速上手](#中文快速上手) · [English quick start](#english-quick-start)

## 中文快速上手

打开一个点图层，在 QGIS 工具栏点击**网格与专题制图**。下面用一套流程把观测点按 100 米网格汇总，再用颜色显示每格点数。界面支持中文和英文，随 QGIS 的显示语言切换。

### 1. 从点图层生成网格

1. 在**网格分析**页选择**按点生成有效网格**，点击**设置参数并运行…**。
2. 选择**输入点图层**，将网格投影设为适合数据所在区域、以米为单位的投影坐标系，**格宽**和**格高**都填 `100`。
3. 在**有效网格**输出栏选择保存到 GeoPackage，然后点击**运行**。结果图层只包含有点的网格。打开属性表可查看每格的 `point_count`。如需知道每个点落在哪一格，同时保存**带编号的原始点（可选）**。

![网格分析页，选中按点生成有效网格，右下方是设置参数并运行按钮](docs/images/occupied-grid.png)

### 2. 按网格点数制作专题图

1. 切换到**专题制图**，选择刚生成的网格为**数据图层**。制图方式选**数值分级（颜色）**，制图字段选 `point_count`。
2. 选择**等间距**和 `4` 级，点击**生成分级或类别**。点击**色带**选颜色，在右侧查看预览。想在格子里显示点数时，在**地图标注**中也选 `point_count`。
3. 输入输出图层名，点击**创建专题副本**。保存 QGIS 工程，下次打开即可继续使用图层的颜色和标注。

![专题制图页，左侧设置四级颜色和标注，右侧预览按点数着色的网格](docs/images/point-count-map.png)

### 换成你的数据

| 你的目标 | 在插件中选择 |
| --- | --- |
| 按行政区划等类别上色 | **专题制图 → 唯一值分类**，选择类别字段。 |
| 按一个或两个数值字段的业务阈值分档 | **专题制图 → 指标分档（单项／双项）**，选择字段和阈值。 |
| 用符号大小表达点的数值，或看点的密集程度 | **专题制图 → 分级符号大小**或**点密度热力图**。 |
| 保留研究范围内的空格 | **网格分析 → 按范围创建完整网格**，指定范围和格子间距。 |

比较不同日期或不同图层的网格时，使用相同的投影、网格起点、格宽和格高。

## English quick start

Load a point layer and open **Grid and Thematic Mapping** from the QGIS toolbar. In this example, you count observations in 100 m cells and map the counts with color. The interface follows the QGIS display language, with English and Simplified Chinese available.

### 1. Create a grid from points

1. In **Grid Analysis**, select **Create occupied grid from points** and click **Set parameters and run…**. See the [grid analysis screenshot](docs/images/occupied-grid.png).
2. Select the **Input point layer**, choose a projected CRS in metres that fits your data's location, and set both cell dimensions to `100`.
3. Save **Occupied grid** to a GeoPackage and click **Run**. The output contains cells with points, and `point_count` in the attribute table gives the count per cell. To track which cell each point belongs to, also save **Input points with grid IDs (optional)**.

### 2. Map the point counts

1. In **Thematic Mapping**, select the grid as the **Data layer**. Choose **Graduated colors** and set **Field to map** to `point_count`.
2. Select **Equal interval** and `4` classes, then click **Classify**. Choose a **Color ramp** and check the preview. To show counts on the map, also use `point_count` under **Map labels**. See the [thematic mapping screenshot](docs/images/point-count-map.png).
3. Name the output, click **Create styled layer**, and save the QGIS project to keep the colors and labels.

### Adapt the workflow

| Your goal | What to choose |
| --- | --- |
| Color features by a category, such as district | **Thematic Mapping → Unique values**. |
| Apply your own thresholds to one or two numeric fields | **Thematic Mapping → Indicator classes (one or two fields)**. |
| Represent point values by size or see where points are concentrated | **Thematic Mapping → Graduated marker size** or **Point density heatmap**. |
| Include empty cells in your study area | **Grid Analysis → Create full grid from extent**. |

Keep the CRS, grid origin, and cell dimensions the same when comparing grids across dates or layers.
