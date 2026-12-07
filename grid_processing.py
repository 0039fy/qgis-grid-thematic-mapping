"""QGIS Processing entry point for occupied, aligned vector grids."""
import math

from qgis.PyQt.QtCore import QMetaType
from qgis.core import (
    Qgis, QgsCoordinateTransform, QgsCsException, QgsFeature, QgsFeatureSink,
    QgsField, QgsFields, QgsGeometry, QgsProcessingAlgorithm, QgsProcessingException, QgsProcessingParameterBoolean,
    QgsProcessingParameterCrs, QgsProcessingParameterEnum, QgsProcessingParameterExtent, QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource, QgsProcessingParameterField,
    QgsProcessingParameterNumber, QgsProcessingProvider, QgsRectangle,
    QgsVariantUtils,
)

from .localization import tr


class OccupiedGrid(QgsProcessingAlgorithm):
    def name(self):
        return 'occupied_grid'

    def displayName(self):
        return tr('Create occupied grid from points')

    def group(self):
        return tr('Grid Analysis')

    def groupId(self):
        return 'grid'

    def createInstance(self):
        return OccupiedGrid()

    def shortHelpString(self):
        return tr(
            'Bin points into rectangles using a fixed origin and horizontal and vertical spacing. '
            'Only occupied cells are created. The optional point output keeps the source geometry '
            'and attributes and adds a grid ID. A numeric field can be summarized by count, sum, mean, '
            'minimum, and maximum. Each cell includes its left and bottom edges. Points on its right '
            'and top edges belong to adjacent cells. The default origin is (0,0). Use the same CRS, '
            'spacing, and origin to compare runs.'
        )

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterFeatureSource(
            'INPUT', tr('Input point layer'), [Qgis.ProcessingSourceType.VectorPoint]))
        self.addParameter(QgsProcessingParameterCrs('CRS', tr('Grid CRS (blank uses input CRS, metres required)'), optional=True))
        for name, label, default, minimum in (
            ('WIDTH', tr('Cell width (m)'), 100, 0.001), ('HEIGHT', tr('Cell height (m)'), 100, 0.001),
            ('ORIGIN_X', tr('Origin X (m)'), 0, -1e15), ('ORIGIN_Y', tr('Origin Y (m)'), 0, -1e15),
        ):
            parameter = QgsProcessingParameterNumber(name, label, QgsProcessingParameterNumber.Double,
                                                     default, False, minimum)
            if name.startswith('ORIGIN'):
                parameter.setFlags(parameter.flags() | Qgis.ProcessingParameterFlag.Advanced)
            self.addParameter(parameter)
        self.addParameter(QgsProcessingParameterField(
            'VALUE', tr('Numeric field to summarize (optional)'), parentLayerParameterName='INPUT',
            type=QgsProcessingParameterField.Numeric, optional=True))
        self.addParameter(QgsProcessingParameterFeatureSink(
            'GRID', tr('Occupied grid'), Qgis.ProcessingSourceType.VectorPolygon))
        points = QgsProcessingParameterFeatureSink(
            'POINTS', tr('Input points with grid IDs (optional)'), Qgis.ProcessingSourceType.VectorPoint, optional=True)
        points.setCreateByDefault(False)
        self.addParameter(points)

    def processAlgorithm(self, parameters, context, feedback):
        source = self.parameterAsSource(parameters, 'INPUT', context)
        if source is None:
            raise QgsProcessingException(self.invalidSourceError(parameters, 'INPUT'))
        source_crs = source.sourceCrs()
        target = self.parameterAsCrs(parameters, 'CRS', context)
        target = target if target.isValid() else source_crs
        if not source_crs.isValid() or not target.isValid() or target.isGeographic() or target.mapUnits() != Qgis.DistanceUnit.Meters:
            raise QgsProcessingException(tr('Check the input CRS and choose a projected grid CRS in metres.'))
        transform = QgsCoordinateTransform(source_crs, target, context.transformContext())
        width = self.parameterAsDouble(parameters, 'WIDTH', context)
        height = self.parameterAsDouble(parameters, 'HEIGHT', context)
        ox = self.parameterAsDouble(parameters, 'ORIGIN_X', context)
        oy = self.parameterAsDouble(parameters, 'ORIGIN_Y', context)
        if not all(math.isfinite(value) for value in (width, height, ox, oy)) or min(width, height) <= 0:
            raise QgsProcessingException(tr('Grid spacing and origin must be valid. Spacing must be greater than zero.'))
        value_field = self.parameterAsString(parameters, 'VALUE', context)
        field_index = source.fields().indexFromName(value_field)
        output_fields = QgsFields()
        output_fields.append(QgsField('grid_id', QMetaType.Type.QString))
        output_fields.append(QgsField('point_count', QMetaType.Type.LongLong))
        if field_index >= 0:
            output_fields.append(QgsField('value_count', QMetaType.Type.LongLong))
            for name in ('value_sum', 'value_mean', 'value_min', 'value_max'):
                output_fields.append(QgsField(name, QMetaType.Type.Double))
        # Keyed by grid row and column, independent of the layer's bounding rectangle.
        cells = {}
        missing = 0
        total = max(1, source.featureCount())
        want_points = bool(parameters.get('POINTS'))

        def records(start, span):
            for index, feature in enumerate(source.getFeatures()):
                if feedback.isCanceled():
                    return
                if index % 256 == 0:
                    feedback.setProgress(start + span * min(1, index / total))
                geom = feature.geometry()
                if geom.isEmpty() or geom.isMultipart():
                    yield feature, None
                    continue
                try:
                    position = transform.transform(geom.asPoint())
                except QgsCsException as error:
                    message = tr('Could not transform the coordinates of feature {feature}. {error}')
                    raise QgsProcessingException(message.format(feature=feature.id(), error=error)) from error
                x, y = position.x(), position.y()
                if not math.isfinite(x) or not math.isfinite(y):
                    yield feature, None
                    continue
                yield feature, (math.floor((x - ox) / width), math.floor((y - oy) / height))

        for feature, key in records(0, 60 if want_points else 85):
            if key is None:
                missing += 1
                continue
            # Point count, valid value count, sum, minimum and maximum.
            stats = cells.setdefault(key, [0, 0, 0., None, None])
            stats[0] += 1
            if field_index >= 0:
                value = feature[field_index]
                if not QgsVariantUtils.isNull(value) and math.isfinite(float(value)):
                    value = float(value)
                    stats[1] += 1
                    stats[2] += value
                    stats[3] = value if stats[3] is None else min(stats[3], value)
                    stats[4] = value if stats[4] is None else max(stats[4], value)
        if feedback.isCanceled():
            return {}
        if not cells:
            raise QgsProcessingException(tr('The input has no valid single-point features to bin.'))
        if missing:
            feedback.pushWarning(tr(
                '{count:,} records lack valid single-point geometry. '
                'Their grid IDs are empty in the point output.'
            ).format(count=missing))

        grid_sink, grid_id = self.parameterAsSink(parameters, 'GRID', context, output_fields,
                                                   Qgis.WkbType.Polygon, target)
        if grid_sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, 'GRID'))
        for index, ((column, row), stats) in enumerate(cells.items()):
            if feedback.isCanceled():
                return {}
            x, y = ox + column * width, oy + row * height
            feature = QgsFeature(output_fields)
            feature.setGeometry(QgsGeometry.fromRect(QgsRectangle(
                x, y, ox + (column + 1) * width, oy + (row + 1) * height)))
            count, valid, summed, low, high = stats
            values = [f'{column}_{row}', count]
            if field_index >= 0:
                values.extend([valid, summed if valid else None, summed / valid if valid else None, low, high])
            feature.setAttributes(values)
            if not grid_sink.addFeature(feature, QgsFeatureSink.FastInsert):
                raise QgsProcessingException(self.writeFeatureError(grid_sink, parameters, 'GRID'))
            if index % 256 == 0:
                start, span = (60, 15) if want_points else (85, 15)
                feedback.setProgress(start + span * index / len(cells))
        grid_sink.flushBuffer()
        del grid_sink
        results = {'GRID': grid_id}
        if want_points:
            fields = source.fields()
            name = 'grid_id'
            suffix = 2
            while fields.lookupField(name) >= 0:
                name = f'grid_id_{suffix}'
                suffix += 1
            fields.append(QgsField(name, QMetaType.Type.QString))
            point_sink, point_id = self.parameterAsSink(parameters, 'POINTS', context, fields,
                                                        source.wkbType(), source_crs)
            if point_sink is None:
                raise QgsProcessingException(self.invalidSinkError(parameters, 'POINTS'))
            for feature, key in records(75, 25):
                result = QgsFeature(fields)
                result.setGeometry(feature.geometry())
                result.setAttributes(feature.attributes() + [f'{key[0]}_{key[1]}' if key is not None else None])
                if not point_sink.addFeature(result, QgsFeatureSink.FastInsert):
                    raise QgsProcessingException(self.writeFeatureError(point_sink, parameters, 'POINTS'))
            point_sink.flushBuffer()
            del point_sink
            if feedback.isCanceled():
                return {}
            results['POINTS'] = point_id
            feedback.pushInfo(tr('The grid ID field on the point output is {field}.').format(field=name))
        feedback.pushInfo(tr('Created {count:,} occupied cells.').format(count=len(cells)))
        feedback.setProgress(100)
        return results


class ExtentGrid(QgsProcessingAlgorithm):
    def name(self):
        return 'extent_grid'

    def displayName(self):
        return tr('Create full grid from extent')

    def group(self):
        return tr('Grid Analysis')

    def groupId(self):
        return 'grid'

    def createInstance(self):
        return ExtentGrid()

    def shortHelpString(self):
        return tr(
            'Create a rectangular, diamond, or hexagonal grid over a layer, map, or drawn extent. '
            'Spacing is in metres in the selected CRS. The tool checks the estimated cell count. '
            'The limit is configurable in Advanced parameters. Hexagon width is derived from vertical spacing. '
            'By default, the grid starts at the upper-left of the extent. Rectangles can be aligned '
            'to a fixed origin to match an occupied grid. Expand the input extent, then clip, '
            'if diamond or hexagon cells must cover the corners.'
        )

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterExtent('EXTENT', tr('Grid extent')))
        self.addParameter(QgsProcessingParameterCrs('CRS', tr('Grid CRS (metres)'), 'ProjectCrs'))
        self.addParameter(QgsProcessingParameterEnum('SHAPE', tr('Cell shape'), [tr('Rectangle'), tr('Diamond'), tr('Hexagon')], defaultValue=0))
        self.addParameter(QgsProcessingParameterNumber('WIDTH', tr('Horizontal spacing (m)'),
                                                        QgsProcessingParameterNumber.Double, 100, False, .001))
        self.addParameter(QgsProcessingParameterNumber('HEIGHT', tr('Vertical spacing (m)'),
                                                        QgsProcessingParameterNumber.Double, 100, False, .001))
        limit = QgsProcessingParameterNumber('LIMIT', tr('Maximum estimated cell count'),
                                             QgsProcessingParameterNumber.Integer, 250000, False, 1, 1000000000)
        for parameter in (limit, QgsProcessingParameterBoolean('ALIGN', tr('Align rectangles to a fixed origin (expands extent)'), False),
                          QgsProcessingParameterNumber('ORIGIN_X', tr('Origin X (m)'), QgsProcessingParameterNumber.Double, 0),
                          QgsProcessingParameterNumber('ORIGIN_Y', tr('Origin Y (m)'), QgsProcessingParameterNumber.Double, 0)):
            parameter.setFlags(parameter.flags() | Qgis.ProcessingParameterFlag.Advanced)
            self.addParameter(parameter)
        self.addParameter(QgsProcessingParameterFeatureSink('OUTPUT', tr('Complete grid'), Qgis.ProcessingSourceType.VectorPolygon))

    def processAlgorithm(self, parameters, context, feedback):
        import processing

        crs = self.parameterAsCrs(parameters, 'CRS', context)
        if not crs.isValid() or crs.isGeographic() or crs.mapUnits() != Qgis.DistanceUnit.Meters:
            raise QgsProcessingException(tr('Choose a projected CRS in metres.'))
        extent = self.parameterAsExtent(parameters, 'EXTENT', context, crs)
        width = self.parameterAsDouble(parameters, 'WIDTH', context)
        height = self.parameterAsDouble(parameters, 'HEIGHT', context)
        shape = self.parameterAsEnum(parameters, 'SHAPE', context)
        if extent.isEmpty() or not all(math.isfinite(v) and v > 0 for v in (extent.width(), extent.height(), width, height)):
            raise QgsProcessingException(tr('The extent and grid spacing must be valid. Spacing must be greater than zero.'))
        align = self.parameterAsBool(parameters, 'ALIGN', context)
        if align:
            if shape != 0:
                raise QgsProcessingException(tr('Fixed-origin alignment requires rectangular cells. Choose rectangles or disable alignment.'))
            ox = self.parameterAsDouble(parameters, 'ORIGIN_X', context)
            oy = self.parameterAsDouble(parameters, 'ORIGIN_Y', context)
            if not (math.isfinite(ox) and math.isfinite(oy)):
                raise QgsProcessingException(tr('Origin coordinates must be finite numbers.'))
            extent = QgsRectangle(
                ox + math.floor((extent.xMinimum() - ox) / width) * width,
                oy + math.floor((extent.yMinimum() - oy) / height) * height,
                ox + math.ceil((extent.xMaximum() - ox) / width) * width,
                oy + math.ceil((extent.yMaximum() - oy) / height) * height,
            )
        # Match the native algorithm's column pitch for each shape.
        if shape == 2:
            width = height * math.sqrt(3) / 2
            feedback.pushInfo(tr('For regular hexagons, horizontal spacing is derived from vertical spacing.'))
        pitch = width / 2 if shape == 1 else width
        estimated = math.ceil(extent.width() / pitch) * math.ceil(extent.height() / height)
        limit = self.parameterAsInt(parameters, 'LIMIT', context)
        if estimated > limit:
            message = tr(
                'The estimated size of {estimate:,} cells exceeds the limit of {limit:,}. '
                'Reduce the extent, increase the spacing, or adjust the limit in Advanced parameters. '
                'To keep only cells with points, use Create occupied grid from points.'
            )
            raise QgsProcessingException(message.format(estimate=estimated, limit=limit))
        feedback.pushInfo(tr('Estimated grid size: {count:,} cells.').format(count=estimated))
        return processing.run('native:creategrid', {
            'TYPE': shape + 2, 'EXTENT': extent, 'CRS': crs, 'HSPACING': width, 'VSPACING': height,
            'HOVERLAY': 0, 'VOVERLAY': 0, 'OUTPUT': parameters['OUTPUT'],
        }, is_child_algorithm=True, context=context, feedback=feedback)


class WorkbenchProvider(QgsProcessingProvider):
    def id(self):
        return 'thematic_grid'

    def name(self):
        return tr('Grid and Thematic Mapping')

    def loadAlgorithms(self):
        self.addAlgorithm(OccupiedGrid())
        self.addAlgorithm(ExtentGrid())
