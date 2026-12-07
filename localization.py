"""Plugin translations with English source strings and text-only catalogs."""

import json
from functools import lru_cache
from pathlib import Path

from qgis.core import QgsApplication


@lru_cache(maxsize=1)
def chinese_catalog():
    path = Path(__file__).with_name('i18n') / 'zh.json'
    return json.loads(path.read_text(encoding='utf-8'))


def tr(source):
    app = QgsApplication.instance()
    translation = app.translation() if isinstance(app, QgsApplication) else ''
    locale = translation or QgsApplication.locale()
    if locale.lower().startswith('zh'):
        return chinese_catalog().get(source, source)
    return source
