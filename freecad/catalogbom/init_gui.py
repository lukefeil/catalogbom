"""Register the Catalog BOM workbench with FreeCAD's GUI."""

from pathlib import Path

import FreeCADGui

from .workbench import CatalogBOMWorkbench

PACKAGE_ROOT = Path(__file__).resolve().parents[2]
FreeCADGui.addIconPath(str(PACKAGE_ROOT / "Resources" / "icons"))
FreeCADGui.addLanguagePath(str(PACKAGE_ROOT / "translations"))

FreeCADGui.addWorkbench(CatalogBOMWorkbench())