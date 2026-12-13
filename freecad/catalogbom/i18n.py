"""Translation helper for Catalog BOM's GUI text."""

import FreeCAD


def translate(sourceText):
    """Translate a source string in the workbench's Qt translation context."""
    return FreeCAD.Qt.translate("CatalogBOM", sourceText)
