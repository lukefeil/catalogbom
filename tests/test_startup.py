"""Check the startup contract without requiring an installed FreeCAD GUI."""

from pathlib import Path
import importlib
import runpy
import sys
from types import ModuleType
import unittest
from unittest.mock import Mock, patch
import xml.etree.ElementTree as ElementTree

from freecad import catalogbom


ROOT = Path(__file__).resolve().parent.parent


class StartupTests(unittest.TestCase):
    def test_legacy_startup_hooks_are_absent(self):
        self.assertFalse((ROOT / "Init.py").exists())
        self.assertFalse((ROOT / "InitGui.py").exists())

    def test_package_import_does_not_require_freecad(self):
        with patch.dict(sys.modules, {"FreeCAD": None, "FreeCADGui": None}):
            namespace = runpy.run_path(str(ROOT / "freecad" / "catalogbom" / "__init__.py"))
        self.assertEqual(namespace["__version__"], catalogbom.__version__)

    def test_gui_registers_an_activatable_python_workbench(self):
        calls = []
        freecad = ModuleType("FreeCAD")
        freecad.Qt = type("Qt", (), {
            "translate": staticmethod(lambda context, sourceText: calls.append(("translate", sourceText)) or sourceText),
        })
        gui = ModuleType("FreeCADGui")
        registered = []
        gui.Workbench = type("Workbench", (), {"appendToolbar": Mock(), "appendMenu": Mock()})
        gui.addWorkbench = registered.append
        gui.addIconPath = Mock()
        gui.addLanguagePath = Mock(side_effect=lambda path: calls.append(("language", path)))
        commands = ModuleType("freecad.catalogbom.commands")
        commandNames = ["CatalogBOM_Settings", "CatalogBOM_AddPartNumber", "CatalogBOM_LookupPartNumber", "CatalogBOM_AddMaterialLine", "CatalogBOM_PlaceStock", "CatalogBOM_GenerateBOM", "CatalogBOM_OpenCatalog", "CatalogBOM_StoreLocalCatalog"]
        commands.registerCommands = Mock(return_value=commandNames)

        with patch.dict(sys.modules, {"FreeCAD": freecad, "FreeCADGui": gui, "freecad.catalogbom.commands": commands}):
            sys.modules.pop("freecad.catalogbom.workbench", None)
            sys.modules.pop("freecad.catalogbom.init_gui", None)
            importlib.import_module("freecad.catalogbom.init_gui")
            self.assertEqual(len(registered), 1)
            workbench = registered[0]
            self.assertIsInstance(workbench, gui.Workbench)
            self.assertEqual(workbench.MenuText, "Catalog BOM")
            self.assertEqual(workbench.GetClassName(), "Gui::PythonWorkbench")
            self.assertTrue((ROOT / "Resources" / "icons" / workbench.Icon).is_file())
            gui.addIconPath.assert_called_with(str(ROOT / "Resources" / "icons"))
            gui.addLanguagePath.assert_called_with(str(ROOT / "translations"))
            self.assertLess(calls.index(("language", str(ROOT / "translations"))), calls.index(("translate", "Catalog BOM")))
            self.assertIsNone(workbench.Initialize())
            workbench.appendToolbar.assert_called_with("Catalog BOM", commandNames)
            workbench.appendMenu.assert_called_with("Catalog BOM", commandNames)

    def test_icon_is_valid_svg(self):
        for iconName in ("catalogbom.svg", "settings.svg", "lookup.svg", "dimensions.svg"):
            with self.subTest(iconName=iconName):
                icon = ElementTree.parse(ROOT / "Resources" / "icons" / iconName)
                self.assertEqual(icon.getroot().tag, "{http://www.w3.org/2000/svg}svg")


if __name__ == "__main__":
    unittest.main()