"""Optional isolated smoke checks using FreeCAD's bundled Python and offscreen Qt."""

from pathlib import Path
from tempfile import TemporaryDirectory
import importlib
import unittest
from unittest.mock import patch

try:
    import FreeCAD
except ImportError:
    FreeCAD = None

from freecad.catalogbom import catalog, model, preferences, dimensions, bom, placement


@unittest.skipUnless(FreeCAD is not None, "Requires FreeCAD's bundled Python")
class NativeTests(unittest.TestCase):
    def setUp(self):
        self.document = FreeCAD.newDocument("CatalogBOMNativeSmoke")
        originalParamGet = FreeCAD.ParamGet
        testParameters = originalParamGet("User parameter:BaseApp/Preferences/Mod/CatalogBOMNativeTests")
        testParameters.RemString("CatalogFile")
        testParameters.RemString("CatalogSheet")
        testParameters.RemString("BOMProfiles")
        testParameters.RemGroup("presets")
        parameterPatch = patch.object(FreeCAD, "ParamGet", side_effect=lambda parameterPath: testParameters if parameterPath == preferences.PREFERENCE_PATH else originalParamGet(parameterPath))
        parameterPatch.start()
        self.addCleanup(parameterPatch.stop)
        self.addCleanup(originalParamGet("User parameter:BaseApp/Preferences/Mod").RemGroup, "CatalogBOMNativeTests")

    def tearDown(self):
        FreeCAD.closeDocument(self.document.Name)

    def createCatalogSheet(self, document, name="Data"):
        importlib.import_module("Spreadsheet")
        sheet = document.addObject("Spreadsheet::Sheet", name)
        sheet.Label = "A freely named catalog"
        rows = [catalog.COLUMNS, ["PN-001", "Part", "Acme", "Model X", "A part", "M6", "ea"]]
        for rowIndex, row in enumerate(rows, 1):
            for columnIndex, value in enumerate(row):
                sheet.set(f"{chr(65 + columnIndex)}{rowIndex}", value)
        document.recompute()
        return sheet

    def test_decimal_quantities_and_report_time_measurement(self):
        importlib.import_module("PartDesign")
        part = self.document.addObject("App::Part", "StockPart")
        body = self.document.addObject("PartDesign::Body", "StockBody")
        part.addObject(body)
        box = body.newObject("PartDesign::AdditiveBox", "StockBox")
        box.Length = 100
        box.Width = 20
        box.Height = 3
        body.Tip = box
        self.document.recompute()
        part.addProperty("App::PropertyInteger", "PartQuantity", "Catalog BOM")
        part.PartQuantity = 2
        model.assignPartNumber(part, "STOCK", 2.5)
        self.assertEqual(part.getTypeIdOfProperty("PartQuantity"), "App::PropertyFloat")
        self.assertEqual(part.PartQuantity, 2.5)
        measured = dimensions.measureStock(part)
        self.assertEqual(measured, {"Length": 100, "Width": 20, "Height": 3})
        self.assertNotIn("Length", part.PropertiesList)
        box.Length = 120
        body.Placement.Rotation = FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), 35)
        self.document.recompute()
        self.assertAlmostEqual(dimensions.measureStock(part)["Length"], 120)

    def test_place_stock_box_and_four_longitudinal_fillets(self):
        entry = {name: "" for name in catalog.COLUMNS}
        entry.update(PartNumber="2x4", Type="Stock", Unit="in", stockLength="96", stockWidth="1.5", stockHeight="3.5", toolingTakeoff="0.125", stockRadius="0")
        part = placement.placeStock(FreeCAD, self.document, entry, 600)
        self.assertEqual(part.PartNumber, "2x4")
        self.assertEqual(part.PartQuantity, 1)
        self.assertNotIn("Length", part.PropertiesList)
        body = dimensions.nestedBody(part)
        self.assertEqual(body.Tip.TypeId, "PartDesign::AdditiveBox")
        entry["stockRadius"] = "0.25 in"
        rounded = placement.placeStock(FreeCAD, self.document, entry, 500)
        roundedBody = dimensions.nestedBody(rounded)
        self.assertEqual(roundedBody.Tip.TypeId, "PartDesign::Fillet")
        self.assertEqual(len(roundedBody.Tip.Base[1]), 4)
        self.assertAlmostEqual(roundedBody.Tip.Radius.Value, 6.35)
        self.assertAlmostEqual(dimensions.measureStock(rounded)["Length"], 500)
        self.assertAlmostEqual(dimensions.measureStock(rounded)["Width"], 38.1)
        self.assertNotIn("Width", rounded.PropertiesList)

    def test_place_stock_browser_and_panel_prompt(self):
        import FreeCADGui
        from PySide import QtWidgets
        from freecad.catalogbom import commands

        self.qtApplication = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        entry = {name: "" for name in catalog.COLUMNS}
        entry.update(PartNumber="Panel", Type="Stock", Unit="mm", stockLength="2400", stockWidth="1200", stockHeight="18", stockRadius="0")

        def placePanel(dialog):
            self.assertFalse(dialog.widthEdit.isEnabled())
            dialog.modeCombo.setCurrentIndex(1)
            dialog.lengthEdit.setText("600 mm")
            dialog.widthEdit.setText("400 mm")
            dialog.place()
            return dialog.result()

        with patch.object(FreeCADGui, "getMainWindow", return_value=None, create=True):
            browser = commands.CatalogDialog(self.document, [entry], placementDocument=self.document)
            self.assertEqual(browser.typeTabs.currentIndex(), 2)
            self.assertFalse(browser.typeTabs.isTabEnabled(0))
            browser.table.selectRow(0)
            with patch.object(commands.StockPlacementDialog, "exec", placePanel):
                browser.applyButton.click()
            self.assertEqual(browser.result(), QtWidgets.QDialog.Accepted)
        part = next(documentObject for documentObject in self.document.Objects if documentObject.isDerivedFrom("App::Part") and "PartNumber" in documentObject.PropertiesList)
        self.assertEqual(dimensions.measureStock(part), {"Length": 600, "Width": 400, "Height": 18})
        self.assertNotIn("Width", part.PropertiesList)

    def test_geometry_only_parts_and_grouped_purchase_cutoffs(self):
        importlib.import_module("Assembly")
        sheet = self.createCatalogSheet(self.document)
        entry = catalog.readCatalog(sheet)[0]
        entry.update(Type="Stock", Unit="mm", stockLength="1000", stockWidth="500", stockHeight="18", toolingTakeoff="2", stockRadius="0")
        catalog.writeEntry(sheet, entry, "PN-001")
        model.saveCatalogSpreadsheet(self.document, sheet)
        root = self.document.addObject("Assembly::AssemblyObject", "Panels")
        model.assignPartNumber(root, "PN-001", 3)
        part = placement.placeStock(FreeCAD, self.document, entry, 600, 400, parent=root)
        model.assignPartNumber(part, "PN-001", 2)
        partProperties = tuple(part.PropertiesList)
        report = bom.generateReport(FreeCAD, root, "Parts List")
        self.assertEqual(str(report.get("D2")), "600")
        self.assertEqual(str(report.get("E2")), "400")
        self.assertEqual(str(report.get("H2")), "6")
        bom.generateReport(FreeCAD, root, "Purchase List", report=report)
        self.assertEqual(str(report.get("D2")), "6000")
        self.assertEqual(str(report.get("E2")), "6")
        self.assertIn("Stock 1:", str(report.get("F2")))
        self.assertIn("Stock 6:", str(report.get("F2")))
        self.assertEqual(tuple(part.PropertiesList), partProperties)
        self.assertNotIn("Length", part.PropertiesList)

    def test_stock_reports_labels_and_item_length_units(self):
        sheet = self.createCatalogSheet(self.document)
        entry = catalog.readCatalog(sheet)[0]
        entry.update(Type="Stock", Unit="in", stockLength="96", stockWidth="1.5", stockHeight="3.5", toolingTakeoff="0.125", stockRadius="0")
        catalog.writeEntry(sheet, entry, "PN-001")
        model.saveCatalogSpreadsheet(self.document, sheet)
        part = placement.placeStock(FreeCAD, self.document, entry, 609.6)
        part.Label = "Front leg"
        report = bom.generateReport(FreeCAD, part, "Parts List")
        self.assertEqual(str(report.get("D2")), "24")
        self.assertEqual(str(report.get("E2")), "1.5")
        self.assertEqual(str(report.get("I2")), "Front leg")
        self.assertEqual(str(report.get("J2")), "in")
        bom.generateReport(FreeCAD, part, "Purchase List", report=report)
        self.assertIn("Front leg: 24 x 1.5 in", str(report.get("F2")))
        self.assertEqual(str(report.get("G2")), "Front leg")
        bom.generateReport(FreeCAD, part, "Cut Plan", report=report)
        self.assertEqual(str(report.get("D2")), "24")
        self.assertEqual(str(report.get("K2")), "Front leg")
        self.assertEqual(str(report.get("L2")), "in")

    def test_place_stock_command_ignores_selection_and_creates_at_root(self):
        import FreeCADGui
        from PySide import QtWidgets
        from unittest.mock import Mock
        from freecad.catalogbom import commands

        self.qtApplication = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        sheet = self.createCatalogSheet(self.document)
        entry = catalog.readCatalog(sheet)[0]
        entry.update(Type="Stock", Unit="mm", stockLength="1000", stockWidth="100", stockHeight="18", toolingTakeoff="2", stockRadius="0")
        catalog.writeEntry(sheet, entry, "PN-001")
        model.saveCatalogSpreadsheet(self.document, sheet)
        selectedPart = self.document.addObject("App::Part", "PreviouslySelectedPart")
        selectionAPI = Mock()
        selectionAPI.getSelectionEx.return_value = [Mock(Object=selectedPart, SubElementNames=[])]

        def chooseStock(browser):
            self.assertIs(browser.placementDocument, self.document)
            self.assertIsNone(browser.placementParent)
            browser.table.selectRow(0)
            browser.applyButton.click()
            return browser.result()

        def enterSize(dialog):
            dialog.lengthEdit.setText("400 mm")
            dialog.place()
            return dialog.result()

        with patch.object(FreeCADGui, "getMainWindow", return_value=None, create=True), patch.object(FreeCADGui, "Selection", selectionAPI, create=True), patch.object(commands.CatalogDialog, "exec", chooseStock), patch.object(commands.StockPlacementDialog, "exec", enterSize):
            FreeCAD.setActiveDocument(self.document.Name)
            commands.PlaceStockCommand().Activated()
            selectionAPI.getSelectionEx.assert_not_called()
        part = next(obj for obj in self.document.Objects if obj.isDerivedFrom("App::Part") and "PartNumber" in obj.PropertiesList)
        self.assertNotIn(part, selectedPart.Group)
        self.assertIsNone(part.getParentGeoFeatureGroup())
        self.assertAlmostEqual(dimensions.measureStock(part)["Length"], 400)

    def test_package_entry_and_purchase_report(self):
        importlib.import_module("Assembly")
        import FreeCADGui
        from PySide import QtWidgets
        from freecad.catalogbom import commands

        self.qtApplication = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        sheet = self.createCatalogSheet(self.document)
        entry = catalog.readCatalog(sheet)[0]
        entry.update(Type="Standard", Unit="pcs", packageSize="10", Price="4.99")
        with patch.object(FreeCADGui, "getMainWindow", return_value=None, create=True):
            editor = commands.CatalogEntryDialog(sheet, entry)
            self.assertTrue(editor.fieldEditors["packageSize"].isEnabled())
            editor.save()
            self.assertEqual(editor.result(), QtWidgets.QDialog.Accepted)
            stockEditor = commands.CatalogEntryDialog(sheet, entry)
            stockEditor.fieldEditors["Type"].setCurrentText("Stock")
            self.assertFalse(stockEditor.fieldEditors["packageSize"].isEnabled())
            stockEditor.reject()
        model.saveCatalogSpreadsheet(self.document, sheet)
        root = self.document.addObject("Assembly::AssemblyObject", "PackageProduct")
        model.addMaterialLine(root, entry, 7)
        model.addMaterialLine(root, entry, 4)
        report = bom.generateReport(FreeCAD, root, "Purchase List")
        self.assertEqual(str(report.get("C2")), "packages")
        self.assertEqual(str(report.get("D2")), "2")
        self.assertEqual(str(report.get("H2")), "11")
        self.assertEqual(str(report.get("I2")), "pcs")
        self.assertEqual(str(report.get("J2")), "10")
        self.assertEqual(str(report.get("K2")), "20")
        self.assertEqual(str(report.get("L2")), "9")
        self.assertEqual(str(report.get("M2")), "4.99")
        self.assertEqual(str(report.get("N2")), "9.98")
        self.assertEqual(catalog.readCatalog(sheet)[0]["packageSize"], "10")

    def test_bulk_assignments_preserve_quantities_and_undo_atomically(self):
        import FreeCADGui
        from PySide import QtWidgets
        from freecad.catalogbom import commands

        self.qtApplication = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self.document.UndoMode = 1
        parts = [self.document.addObject("App::Part", name) for name in ("FirstPart", "SecondPart")]
        model.assignPartNumber(parts[0], "OLD-A", 2)
        model.assignPartNumber(parts[1], "OLD-B", 3)
        model.assignPartNumbers(parts, "NEW")
        self.assertEqual([(part.PartNumber, part.PartQuantity) for part in parts], [("NEW", 2), ("NEW", 3)])
        self.document.undo()
        self.assertEqual([part.PartNumber for part in parts], ["OLD-A", "OLD-B"])
        parts[1].setEditorMode("PartNumber", 1)
        with self.assertRaises(ValueError):
            model.assignPartNumbers(parts, "INVALID")
        self.assertEqual(parts[0].PartNumber, "OLD-A")
        parts[1].setEditorMode("PartNumber", 0)
        entry = {name: "" for name in catalog.COLUMNS}
        entry.update(PartNumber="CATALOG", Type="Part", Unit="pcs")
        with patch.object(FreeCADGui, "getMainWindow", return_value=None, create=True):
            picker = commands.CatalogDialog(parts[0], [entry], targets=parts)
            self.assertFalse(picker.quantityEdit.isEnabled())
            picker.table.selectRow(0)
            picker.applyButton.click()
            self.assertEqual([part.PartQuantity for part in parts], [2, 3])
            picker = commands.CatalogDialog(parts[0], [entry], targets=parts)
            picker.setBulkQuantity.setChecked(True)
            picker.quantityEdit.setValue(4.5)
            picker.table.selectRow(0)
            picker.applyButton.click()
            self.assertEqual([part.PartQuantity for part in parts], [4.5, 4.5])

    def test_bulk_command_selection_and_midwrite_rollback(self):
        import FreeCADGui
        from PySide import QtWidgets
        from unittest.mock import Mock
        from freecad.catalogbom import commands

        self.qtApplication = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self.document.UndoMode = 1
        sheet = self.createCatalogSheet(self.document)
        model.saveCatalogSpreadsheet(self.document, sheet)
        parts = [self.document.addObject("App::Part", name) for name in ("BulkA", "BulkB")]
        for part in parts:
            model.assignPartNumber(part, "ORIGINAL", 2)
        selectionAPI = Mock()
        selectionAPI.getSelectionEx.return_value = [Mock(Object=part, SubElementNames=[]) for part in parts]

        def applyPicker(dialog):
            self.assertEqual(dialog.assignmentTargets, parts)
            dialog.table.selectRow(0)
            dialog.applyButton.click()
            return dialog.result()

        with patch.object(FreeCADGui, "Selection", selectionAPI, create=True), patch.object(FreeCADGui, "getMainWindow", return_value=None, create=True), patch.object(commands.CatalogDialog, "exec", applyPicker):
            FreeCAD.setActiveDocument(self.document.Name)
            commands.AddPartNumberCommand().Activated()
        self.assertEqual([part.PartNumber for part in parts], ["PN-001", "PN-001"])
        originalAssign = model.assignPartNumber

        def failSecond(target, *arguments, **keywords):
            if target is parts[1]:
                raise RuntimeError("Injected assignment failure")
            return originalAssign(target, *arguments, **keywords)

        with patch.object(model, "assignPartNumber", side_effect=failSecond):
            with self.assertRaises(RuntimeError):
                model.assignPartNumbers(parts, "MUST-ROLL-BACK")
        self.assertEqual([part.PartNumber for part in parts], ["PN-001", "PN-001"])

    def test_full_length_stock_needs_no_cut_in_report(self):
        sheet = self.createCatalogSheet(self.document)
        entry = catalog.readCatalog(sheet)[0]
        entry.update(Type="Stock", Unit="in", stockLength="48", stockWidth="1.5", stockHeight="3.5", toolingTakeoff="0.125", stockRadius="0")
        catalog.writeEntry(sheet, entry, "PN-001")
        model.saveCatalogSpreadsheet(self.document, sheet)
        part = placement.placeStock(FreeCAD, self.document, entry, 1219.2)
        report = bom.generateReport(FreeCAD, part, "Cut Plan")
        self.assertEqual(str(report.get("D2")), "48")
        self.assertEqual(str(report.get("E2")), "0")
        self.assertEqual(str(report.get("F2")), "0")
        self.assertEqual(str(report.get("L2")), "in")

    def test_open_catalog_command_without_model_selection_or_dependency(self):
        import FreeCADGui
        from PySide import QtWidgets
        from unittest.mock import Mock
        from freecad.catalogbom import commands

        self.qtApplication = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        sourceDocument = None
        try:
            with TemporaryDirectory() as folderPath:
                filePath = Path(folderPath) / "ManageCatalog.FCStd"
                spreadsheet = catalog.createCatalog(FreeCAD, str(filePath))
                preferences.saveCatalogSelection(FreeCAD, spreadsheet)
                FreeCAD.closeDocument(spreadsheet.Document.Name)
                FreeCAD.setActiveDocument("")
                selectionAPI = Mock()

                def manage(browser):
                    self.assertTrue(browser.catalogOnly)
                    self.assertIsNone(browser.target)
                    self.assertTrue(browser.quantityEdit.isHidden())
                    self.assertTrue(browser.applyButton.isHidden())
                    entry = {name: "" for name in catalog.COLUMNS}
                    entry.update(PartNumber="MANAGED", Type="Part", Unit="pcs")
                    catalog.writeEntry(browser.spreadsheet, entry)
                    browser.reloadEntries("MANAGED")
                    browser.apply()
                    self.assertEqual(browser.result(), QtWidgets.QDialog.Rejected)
                    browser.saveCatalogButton.click()
                    browser.reject()
                    return browser.result()

                with patch.object(FreeCADGui, "Selection", selectionAPI, create=True), patch.object(FreeCADGui, "getMainWindow", return_value=None, create=True), patch.object(commands.CatalogDialog, "exec", manage):
                    command = commands.OpenCatalogCommand()
                    self.assertTrue(command.IsActive())
                    command.Activated()
                    selectionAPI.getSelectionEx.assert_not_called()
                self.assertIsNone(model.getSettings(self.document))
                sourceDocument = next(document for document in FreeCAD.listDocuments().values() if document.FileName == str(filePath))
                self.assertIsNone(model.getSettings(sourceDocument))
                FreeCAD.closeDocument(sourceDocument.Name)
                sourceDocument = FreeCAD.openDocument(str(filePath))
                self.assertEqual(catalog.readCatalog(sourceDocument.getObject("Catalog"))[0]["PartNumber"], "MANAGED")
        finally:
            if sourceDocument is not None:
                FreeCAD.closeDocument(sourceDocument.Name)

    def test_command_metadata_uses_bundled_icons_and_transaction_types(self):
        import FreeCADGui
        from PySide import QtWidgets
        from freecad.catalogbom import commands

        self.qtApplication = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        modifyingCommands = (
            commands.AddPartNumberCommand,
            commands.AddMaterialLineCommand,
            commands.PlaceStockCommand,
            commands.GenerateBOMCommand,
            commands.StoreLocalCatalogCommand,
        )
        for commandType in modifyingCommands:
            resources = commandType().GetResources()
            self.assertEqual(resources["CmdType"], "AlterDoc")
            self.assertTrue((commands.ICON_FOLDER / resources["Pixmap"]).is_file())
        for commandType in (commands.SettingsCommand, commands.LookupPartNumberCommand, commands.OpenCatalogCommand):
            resources = commandType().GetResources()
            self.assertEqual(resources["CmdType"], "NoTransaction")
            self.assertTrue((commands.ICON_FOLDER / resources["Pixmap"]).is_file())
        self.assertEqual(commands.commandIcon("lookup.svg"), str(commands.ICON_FOLDER / "lookup.svg"))
        target = self.document.addObject("App::Part", "IconPart")
        sheet = self.createCatalogSheet(self.document)
        with patch.object(FreeCADGui, "getMainWindow", return_value=None, create=True):
            browser = commands.CatalogDialog(target, catalog.readCatalog(sheet), spreadsheet=sheet)
            for button in (browser.addButton, browser.copyButton, browser.changeButton, browser.deleteButton):
                self.assertFalse(button.icon().isNull())
                self.assertTrue(button.toolTip())
            browser.reject()

    def test_error_dialog_translates_structured_error_templates(self):
        from freecad.catalogbom import commands
        from freecad.catalogbom.errors import CatalogBOMError

        error = CatalogBOMError("PartNumber '{partNumber}' was not found.", partNumber="PN-404")
        with patch.object(commands, "translate", side_effect=lambda sourceText: f"translated:{sourceText}"), patch.object(
            commands.QtWidgets.QMessageBox, "warning"
        ) as warning, patch.object(commands.FreeCAD.Console, "PrintError"), patch.object(
            commands.FreeCADGui, "getMainWindow", return_value=None, create=True
        ):
            commands.showError(error)
        warning.assert_called_once_with(
            None,
            "translated:Catalog BOM",
            "translated:PartNumber 'PN-404' was not found.",
        )

    def test_translated_choice_labels_keep_stable_values(self):
        import FreeCADGui
        from PySide import QtWidgets
        from freecad.catalogbom import commands

        self.qtApplication = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        sheet = self.createCatalogSheet(self.document)
        root = self.document.addObject("App::Part", "TranslatedRoot")
        with patch.object(commands, "translate", side_effect=lambda sourceText: f"translated:{sourceText}"), patch.object(FreeCADGui, "getMainWindow", return_value=None, create=True):
            entryDialog = commands.CatalogEntryDialog(sheet, defaultType="Stock")
            typeEditor = entryDialog.fieldEditors["Type"]
            self.assertEqual(typeEditor.currentText(), "translated:Stock")
            self.assertEqual(typeEditor.currentData(), "Stock")
            self.assertTrue(entryDialog.fieldEditors["stockLength"].isEnabled())
            reportDialog = commands.BOMDialog(root)
            self.assertEqual(reportDialog.reportCombo.currentText(), "translated:Purchase List")
            self.assertEqual(reportDialog.reportCombo.currentData(), "Purchase List")
            entryDialog.reject()
            reportDialog.reject()

    def test_local_catalog_snapshot_is_used_without_external_source(self):
        sourceDocument = FreeCAD.newDocument("LocalCatalogSource")
        try:
            sheet = self.createCatalogSheet(sourceDocument)
            unused = dict(catalog.readCatalog(sheet)[0])
            unused["PartNumber"] = "PRIVATE-UNUSED"
            catalog.writeEntry(sheet, unused)
            with TemporaryDirectory() as folderPath:
                sourceDocument.saveAs(str(Path(folderPath) / "FullCatalog.FCStd"))
                self.document.saveAs(str(Path(folderPath) / "SharedModel.FCStd"))
                preferences.saveCatalogSelection(FreeCAD, sheet)
                part = self.document.addObject("App::Part", "UsedPart")
                model.assignPartNumber(part, "PN-001", 2)
                catalog.loadCatalog(FreeCAD, self.document)
                self.assertTrue(model.documentDependsOn(self.document, sourceDocument))
                stored = catalog.storeLocalCatalog(FreeCAD, self.document)
                self.assertEqual(stored.Name, "catalog")
                self.assertEqual([entry["PartNumber"] for entry in catalog.readCatalog(stored)], ["PN-001"])
                self.assertIs(model.getCatalogSpreadsheet(self.document), stored)
                self.assertFalse(model.documentDependsOn(self.document, sourceDocument))
                self.assertEqual(len(catalog.readCatalog(sheet)), 2)
                modelFile = self.document.FileName
                self.document.save()
                FreeCAD.closeDocument(self.document.Name)
                FreeCAD.closeDocument(sourceDocument.Name)
                sourceDocument = None
                sourceFile = Path(folderPath) / "FullCatalog.FCStd"
                sourceFile.rename(sourceFile.with_suffix(".offline"))
                self.document = FreeCAD.openDocument(modelFile)
                with patch.object(FreeCAD, "openDocument", side_effect=AssertionError("External catalog must not open")):
                    self.assertEqual(catalog.loadCatalog(FreeCAD, self.document)[0]["PartNumber"], "PN-001")
        finally:
            if sourceDocument is not None:
                FreeCAD.closeDocument(self.document.Name)
                self.document = FreeCAD.newDocument("CatalogBOMNativeSmoke")
                FreeCAD.closeDocument(sourceDocument.Name)

    def test_save_profile_without_generating_report(self):
        import FreeCADGui
        from PySide import QtWidgets
        from freecad.catalogbom import commands

        self.qtApplication = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        root = self.document.addObject("App::Part", "ProfileScope")
        with patch.object(FreeCADGui, "getMainWindow", return_value=None, create=True):
            dialog = commands.BOMDialog(root)
            self.assertEqual(dialog.profileCombo.currentText(), "Default")
            self.assertEqual(dialog.reportCombo.currentText(), "Purchase List")
            self.assertEqual(dialog.trimEdit.value(), 0)
            self.assertFalse(dialog.includeAssemblies.isChecked())
            dialog.profileCombo.setEditText("Shop trim")
            dialog.reportCombo.setCurrentText("Cut Plan")
            dialog.trimEdit.setValue(3)
            dialog.saveProfileButton.click()
            saved = preferences.getBOMProfiles(FreeCAD)["Shop trim"]
            self.assertEqual(saved, {"reportType": "Cut Plan", "endTrim": 3, "includeAssemblies": False})
            self.assertIsNone(dialog.report)
            dialog.reject()

    def test_bom_profiles_migrate_and_recover_from_corruption(self):
        import json

        parameters = FreeCAD.ParamGet(preferences.PREFERENCE_PATH)
        parameters.SetString("BOMProfiles", json.dumps({
            "Legacy profile": {
                "reportType": "Manufacturing",
                "endTrim": 3,
                "includeAssemblies": True,
            },
            "Malformed type": {"reportType": []},
        }))

        profiles = preferences.getBOMProfiles(FreeCAD)
        self.assertEqual(profiles["Legacy profile"], {
            "reportType": "Parts List",
            "endTrim": 3.0,
            "includeAssemblies": True,
        })
        self.assertEqual(profiles["Malformed type"]["reportType"], "Purchase List")
        self.assertEqual(parameters.GetString("BOMProfiles", ""), "")
        presets = parameters.GetGroup("presets")
        self.assertIn("Legacy%20profile", presets.GetGroups())
        legacyGroup = presets.GetGroup("Legacy%20profile")
        self.assertEqual(legacyGroup.GetString("reportType", ""), "Parts List")
        self.assertEqual(legacyGroup.GetFloat("endTrim", 0), 3)
        self.assertTrue(legacyGroup.GetBool("includeAssemblies", False))

        parameters.RemGroup("presets")
        parameters.SetString("BOMProfiles", "{invalid json")
        self.assertEqual(preferences.getBOMProfiles(FreeCAD), {
            "Default": {
                "reportType": "Purchase List",
                "endTrim": 0.0,
                "includeAssemblies": False,
            },
        })

    def test_local_snapshot_optional_redirection_and_source_switching(self):
        sourceDocument = FreeCAD.newDocument("OptionalLocalSource")
        try:
            sourceSheet = self.createCatalogSheet(sourceDocument)
            with TemporaryDirectory() as folderPath:
                sourceDocument.saveAs(str(Path(folderPath) / "Source.FCStd"))
                self.document.saveAs(str(Path(folderPath) / "Model.FCStd"))
                preferences.saveCatalogSelection(FreeCAD, sourceSheet)
                part = self.document.addObject("App::Part", "Used")
                model.assignPartNumber(part, "PN-001", 1)
                catalog.loadCatalog(FreeCAD, self.document)
                local = catalog.storeLocalCatalog(FreeCAD, self.document, redirect=False)
                self.assertIsNone(catalog.activeLocalCatalog(self.document))
                self.assertIs(model.getCatalogSpreadsheet(self.document), sourceSheet)
                self.assertTrue(model.documentDependsOn(self.document, sourceDocument))
                catalog.selectCatalogSource(FreeCAD, self.document, True)
                self.assertIs(catalog.activeLocalCatalog(self.document), local)
                self.assertIs(model.getCatalogSpreadsheet(self.document), local)
                self.assertFalse(model.documentDependsOn(self.document, sourceDocument))
                catalog.selectCatalogSource(FreeCAD, self.document, False)
                self.assertIsNone(catalog.activeLocalCatalog(self.document))
                self.assertIs(model.getCatalogSpreadsheet(self.document), sourceSheet)
                self.assertTrue(model.documentDependsOn(self.document, sourceDocument))
        finally:
            FreeCAD.closeDocument(self.document.Name)
            self.document = FreeCAD.newDocument("CatalogBOMNativeSmoke")
            FreeCAD.closeDocument(sourceDocument.Name)

    def test_catalog_merge_preview_preserves_unrelated_rows_and_rejects_stale(self):
        importlib.import_module("Spreadsheet")
        source = self.createCatalogSheet(self.document, "MergeSource")
        destination = self.document.addObject("Spreadsheet::Sheet", "MergeDestination")
        for index, name in enumerate(catalog.COLUMNS, 1):
            destination.set(catalog.columnAddress(index) + "1", name)
        self.document.recompute()
        original = dict(catalog.readCatalog(source)[0])
        different = dict(original)
        different["Description"] = "Local edited details"
        catalog.writeEntry(destination, different)
        extra = dict(original)
        extra["PartNumber"] = "DESTINATION-ONLY"
        catalog.writeEntry(destination, extra)
        preview = catalog.catalogChanges(source, destination)
        self.assertEqual(preview[0]["status"], "Changed")
        self.assertIn("Description", preview[0]["fields"])
        catalog.applyCatalogChanges(source, destination, preview)
        self.assertEqual(catalog.findEntry(catalog.readCatalog(destination), "PN-001")["Description"], original["Description"])
        self.assertEqual(len(catalog.readCatalog(destination)), 2)
        preview = catalog.catalogChanges(source, destination)
        changed = dict(original)
        changed["Description"] = "Changed after preview"
        catalog.writeEntry(destination, changed, "PN-001")
        with self.assertRaisesRegex(ValueError, "after preview"):
            catalog.applyCatalogChanges(source, destination, preview)
        self.assertEqual(catalog.findEntry(catalog.readCatalog(destination), "PN-001")["Description"], "Changed after preview")

    def test_local_checkbox_and_confirmed_transfer_preview(self):
        import FreeCADGui
        from PySide import QtWidgets, QtCore
        from freecad.catalogbom import commands

        self.qtApplication = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        sourceDocument = FreeCAD.newDocument("CatalogTransferSource")
        try:
            globalSheet = self.createCatalogSheet(sourceDocument)
            privateEntry = dict(catalog.readCatalog(globalSheet)[0])
            privateEntry["PartNumber"] = "PRIVATE-UNUSED"
            catalog.writeEntry(globalSheet, privateEntry)
            with TemporaryDirectory() as folderPath:
                sourceDocument.saveAs(str(Path(folderPath) / "Global.FCStd"))
                self.document.saveAs(str(Path(folderPath) / "Model.FCStd"))
                preferences.saveCatalogSelection(FreeCAD, globalSheet)
                part = self.document.addObject("App::Part", "Used")
                model.assignPartNumber(part, "PN-001", 1)
                catalog.loadCatalog(FreeCAD, self.document)
                with patch.object(FreeCADGui, "getMainWindow", return_value=None, create=True):
                    storeDialog = commands.StoreLocalCatalogDialog(self.document)
                    storeDialog.redirectCheck.setChecked(False)
                    storeDialog.store()
                    self.assertEqual(storeDialog.result(), QtWidgets.QDialog.Accepted)
                    local = catalog.localCatalog(self.document)
                    self.assertFalse(local.UseLocalCatalog)
                    self.assertIs(model.getCatalogSpreadsheet(self.document), globalSheet)
                    entry = dict(catalog.readCatalog(globalSheet)[0])
                    entry["Description"] = "Global revised"
                    catalog.writeEntry(globalSheet, entry, "PN-001")
                    preview = commands.CatalogTransferDialog(globalSheet, local, catalog.catalogChanges(globalSheet, local), "Import")
                    self.assertEqual(preview.table.item(0, 0).checkState(), QtCore.Qt.Unchecked)
                    preview.table.item(0, 0).setCheckState(QtCore.Qt.Checked)
                    preview.table.item(1, 0).setCheckState(QtCore.Qt.Unchecked)
                    with patch.object(QtWidgets.QMessageBox, "question", return_value=QtWidgets.QMessageBox.No) as question:
                        preview.transfer()
                        self.assertEqual(question.call_args.args[-1], QtWidgets.QMessageBox.No)
                    self.assertNotEqual(catalog.readCatalog(local)[0]["Description"], "Global revised")
                    with patch.object(QtWidgets.QMessageBox, "question", return_value=QtWidgets.QMessageBox.Yes):
                        preview.transfer()
                    self.assertEqual(catalog.readCatalog(local)[0]["Description"], "Global revised")
                    self.assertEqual(len(catalog.readCatalog(local)), 1)
                    manager = commands.CatalogDialog(None, catalog.readCatalog(local), spreadsheet=local, catalogOnly=True, catalogDocument=self.document)
                    manager.openCatalogView(True)
                    self.assertIs(model.getCatalogSpreadsheet(self.document), globalSheet)
                    manager.useCatalog(True)
                    self.assertIs(model.getCatalogSpreadsheet(self.document), local)
                    seen = []

                    def inspectImport(dialog):
                        seen.extend(change["PartNumber"] for change in dialog.changes)
                        return QtWidgets.QDialog.Rejected

                    with patch.object(commands.CatalogTransferDialog, "exec", inspectImport):
                        manager.transferCatalog(True)
                    self.assertNotIn("PRIVATE-UNUSED", seen)
                    edited = dict(catalog.readCatalog(local)[0])
                    edited["Price"] = "12.50"
                    catalog.writeEntry(local, edited, "PN-001")
                    newEntry = dict(edited)
                    newEntry["PartNumber"] = "LOCAL-NEW"
                    catalog.writeEntry(local, newEntry)
                    exportPreview = catalog.catalogChanges(local, globalSheet)
                    catalog.applyCatalogChanges(local, globalSheet, exportPreview)
                    exported = catalog.readCatalog(globalSheet)
                    self.assertEqual(catalog.findEntry(exported, "PN-001")["Price"], "12.50")
                    self.assertEqual(catalog.findEntry(exported, "LOCAL-NEW")["Price"], "12.50")
                    self.assertEqual(len(exported), 3)
                    manager.reject()
                    catalog.selectCatalogSource(FreeCAD, self.document, False)
                    localEntry = dict(catalog.findEntry(catalog.readCatalog(local), "PN-001"))
                    localEntry["Description"] = "Local lookup details"
                    catalog.writeEntry(local, localEntry, "PN-001")
                    lookup = commands.LookupDialog(part, catalog.readCatalog(globalSheet), spreadsheet=globalSheet)

                    def chooseLocal(browser):
                        self.assertTrue(browser.catalogOnly)
                        self.assertIs(browser.catalogDocument, self.document)
                        browser.useCatalog(True)
                        return QtWidgets.QDialog.Rejected

                    with patch.object(commands.CatalogDialog, "exec", chooseLocal):
                        lookup.manageButton.click()
                    self.assertIs(lookup.spreadsheet, local)
                    self.assertEqual(lookup.valueLabels["Description"].text(), "Local lookup details")
                    lookup.reject()
        finally:
            FreeCAD.closeDocument(self.document.Name)
            self.document = FreeCAD.newDocument("CatalogBOMNativeSmoke")
            FreeCAD.closeDocument(sourceDocument.Name)

    def test_create_empty_catalog_from_settings_without_changing_preferences(self):
        import FreeCADGui
        from PySide import QtWidgets
        from freecad.catalogbom.commands import SettingsDialog

        self.qtApplication = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        sourceDocument = None
        try:
            with TemporaryDirectory() as folderPath:
                catalogFile = Path(folderPath) / "Empty.FCStd"
                with patch.object(FreeCADGui, "getMainWindow", return_value=None, create=True), patch.object(
                    QtWidgets.QFileDialog, "getSaveFileName", return_value=(str(catalogFile), "")
                ):
                    dialog = SettingsDialog(self.document)
                    beforeDocuments = set(FreeCAD.listDocuments())
                    with patch.object(QtWidgets.QFileDialog, "getSaveFileName", return_value=("", "")):
                        dialog.createButton.click()
                    self.assertEqual(set(FreeCAD.listDocuments()), beforeDocuments)
                    dialog.createButton.click()
                    sourceDocument = FreeCAD.getDocument(dialog.documentCombo.currentData())
                    spreadsheet = sourceDocument.getObject(dialog.sheetCombo.currentData())
                    self.assertEqual([spreadsheet.get(catalog.columnAddress(index) + "1") for index in range(1, len(catalog.COLUMNS) + 1)], list(catalog.COLUMNS))
                    self.assertEqual(catalog.readCatalog(spreadsheet, allowEmpty=True), [])
                    self.assertTrue(catalogFile.is_file())
                    self.assertEqual(preferences.getCatalogSelection(FreeCAD), ("", ""))
                    self.assertIsNone(model.getSettings(self.document))
                    self.assertEqual(FreeCAD.ActiveDocument.Name, self.document.Name)
                    with self.assertRaisesRegex(ValueError, "already exists"):
                        catalog.createCatalog(FreeCAD, str(catalogFile))
                    dialog.reject()
                    self.assertIn(sourceDocument.Name, FreeCAD.listDocuments())
                reopenedName = sourceDocument.Name
                FreeCAD.closeDocument(reopenedName)
                sourceDocument = FreeCAD.openDocument(str(catalogFile))
                self.assertEqual(catalog.readCatalog(sourceDocument.getObject("Catalog"), allowEmpty=True), [])
        finally:
            if sourceDocument is not None:
                FreeCAD.closeDocument(sourceDocument.Name)

    def test_settings_selects_current_spreadsheet_and_migrates_path(self):
        import FreeCADGui
        from PySide import QtWidgets
        from freecad.catalogbom.commands import SettingsDialog

        self.qtApplication = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        temporaryFolder = TemporaryDirectory()
        self.addCleanup(temporaryFolder.cleanup)
        self.document.saveAs(str(Path(temporaryFolder.name) / "model.FCStd"))
        sheet = self.createCatalogSheet(self.document, "LocalData")
        legacySettings = self.document.addObject("App::FeaturePython", model.SETTINGS_NAME)
        legacySettings.addProperty("App::PropertyString", "CatalogPath")
        legacySettings.CatalogPath = "old/catalog.FCStd"
        with patch.object(FreeCADGui, "getMainWindow", return_value=None, create=True):
            dialog = SettingsDialog(self.document)
            self.assertEqual(dialog.documentCombo.currentData(), self.document.Name)
            dialog.sheetCombo.setCurrentIndex(dialog.sheetCombo.findData(sheet.Name))
            dialog.save()
            self.assertEqual(dialog.result(), QtWidgets.QDialog.Accepted)
            self.assertIs(model.getCatalogSpreadsheet(self.document), sheet)
            self.assertEqual(preferences.getCatalogSelection(FreeCAD), (str(Path(self.document.FileName).resolve()), sheet.Name))
            self.assertNotIn("CatalogPath", legacySettings.PropertiesList)
            sheet.Label = "Changed label"
            secondDialog = SettingsDialog(self.document)
            self.assertEqual(secondDialog.sheetCombo.currentData(), sheet.Name)
            secondDialog.reject()

    def test_global_catalog_is_shared_while_models_keep_native_dependencies(self):
        import FreeCADGui
        from PySide import QtWidgets
        from freecad.catalogbom.commands import SettingsDialog

        self.qtApplication = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        sourceDocument = FreeCAD.newDocument("CatalogBOMGlobalSource")
        secondModel = None
        try:
            sheet = self.createCatalogSheet(sourceDocument)
            with TemporaryDirectory() as folderPath:
                sourceDocument.saveAs(str(Path(folderPath) / "catalog.FCStd"))
                preferences.saveCatalogSelection(FreeCAD, sheet)
                with patch.object(FreeCADGui, "getMainWindow", return_value=None, create=True):
                    dialog = SettingsDialog(None)
                    dialog.save()
                    self.assertEqual(dialog.result(), QtWidgets.QDialog.Accepted)
                self.assertIsNone(model.getSettings(sourceDocument))
                self.document.saveAs(str(Path(folderPath) / "model1.FCStd"))
                secondModel = FreeCAD.newDocument("CatalogBOMSecondModel")
                secondModel.saveAs(str(Path(folderPath) / "model2.FCStd"))
                for modelDocument in (self.document, secondModel):
                    entries = catalog.loadCatalog(FreeCAD, modelDocument)
                    self.assertEqual(entries[0]["PartNumber"], "PN-001")
                    self.assertIs(model.getCatalogSpreadsheet(modelDocument), sheet)
                    self.assertTrue(model.documentDependsOn(modelDocument, sourceDocument))
                self.assertEqual(preferences.getCatalogSelection(FreeCAD), (str(Path(sourceDocument.FileName).resolve()), sheet.Name))
        finally:
            if secondModel is not None:
                FreeCAD.closeDocument(secondModel.Name)
            FreeCAD.closeDocument(self.document.Name)
            self.document = FreeCAD.newDocument("CatalogBOMNativeSmoke")
            FreeCAD.closeDocument(sourceDocument.Name)

    def test_settings_browse_cancel_and_dependency_retention(self):
        import FreeCADGui
        from PySide import QtWidgets
        from freecad.catalogbom.commands import SettingsDialog

        self.qtApplication = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        sourceDocument = FreeCAD.newDocument("CatalogBOMBrowseSource")
        try:
            self.createCatalogSheet(sourceDocument)
            with TemporaryDirectory() as folderPath:
                catalogFile = Path(folderPath) / "source.FCStd"
                sourceDocument.saveAs(str(catalogFile))
                FreeCAD.closeDocument(sourceDocument.Name)
                sourceDocument = None
                self.document.saveAs(str(Path(folderPath) / "model.FCStd"))
                FreeCAD.setActiveDocument(self.document.Name)
                with patch.object(FreeCADGui, "getMainWindow", return_value=None, create=True), patch.object(
                    QtWidgets.QFileDialog, "getOpenFileName", return_value=(str(catalogFile), "")
                ):
                    cancelDialog = SettingsDialog(self.document)
                    cancelDialog.browse()
                    openedName = cancelDialog.documentCombo.currentData()
                    self.assertNotEqual(openedName, self.document.Name)
                    self.assertEqual(FreeCAD.ActiveDocument.Name, self.document.Name)
                    cancelDialog.reject()
                    self.assertNotIn(openedName, FreeCAD.listDocuments())
                    self.assertIsNone(model.getSettings(self.document))
                    saveDialog = SettingsDialog(self.document)
                    saveDialog.browse()
                    saveDialog.save()
                    self.assertEqual(saveDialog.result(), QtWidgets.QDialog.Accepted)
                    sheet = model.getCatalogSpreadsheet(self.document)
                    sourceDocument = sheet.Document
                    self.assertIn(sourceDocument.Name, FreeCAD.listDocuments())
                    self.assertTrue(model.documentDependsOn(self.document, sourceDocument))
                    self.assertEqual(catalog.loadCatalog(FreeCAD, self.document)[0]["PartNumber"], "PN-001")
                    existingDialog = SettingsDialog(self.document)
                    existingDialog.browse()
                    self.assertEqual(existingDialog.openedDocumentNames, set())
                    existingDialog.reject()
                    self.assertIn(sourceDocument.Name, FreeCAD.listDocuments())
        finally:
            if sourceDocument is not None:
                FreeCAD.closeDocument(self.document.Name)
                self.document = FreeCAD.newDocument("CatalogBOMNativeSmoke")
                FreeCAD.closeDocument(sourceDocument.Name)

    def test_native_circular_document_dependency_is_rejected(self):
        sourceDocument = FreeCAD.newDocument("CatalogBOMCycleSource")
        try:
            modelSheet = self.createCatalogSheet(self.document, "LocalData")
            catalogSheet = self.createCatalogSheet(sourceDocument)
            with TemporaryDirectory() as folderPath:
                self.document.saveAs(str(Path(folderPath) / "model.FCStd"))
                sourceDocument.saveAs(str(Path(folderPath) / "catalog.FCStd"))
                reverseLink = sourceDocument.addObject("App::FeaturePython", "ReverseLink")
                reverseLink.addProperty("App::PropertyXLink", "ModelSheet")
                reverseLink.ModelSheet = modelSheet
                with self.assertRaisesRegex(ValueError, "circular"):
                    model.saveCatalogSpreadsheet(self.document, catalogSheet)
                self.assertIsNone(model.getSettings(self.document))
        finally:
            FreeCAD.closeDocument(sourceDocument.Name)

    def test_spreadsheet_reference_persists_and_survives_rename(self):
        importlib.import_module("Spreadsheet")
        sourceDocument = FreeCAD.newDocument("CatalogBOMReferenceSource")
        try:
            sheet = sourceDocument.addObject("Spreadsheet::Sheet", "Data")
            sheet.Label = "Any sheet label"
            with TemporaryDirectory() as folderPath:
                sourceDocument.saveAs(str(Path(folderPath) / "catalog.FCStd"))
                modelFile = Path(folderPath) / "model.FCStd"
                self.document.saveAs(str(modelFile))
                model.saveCatalogSpreadsheet(self.document, sheet)
                self.assertIs(model.getCatalogSpreadsheet(self.document), sheet)
                settingsObject = model.getSettings(self.document)
                self.assertEqual(settingsObject.getTypeIdOfProperty("CatalogSpreadsheet"), "App::PropertyXLink")
                self.assertIn(sheet, settingsObject.OutList)
                sheet.Label = "Renamed sheet"
                sourceDocument.save()
                self.document.saveAs(str(modelFile))
                FreeCAD.closeDocument(self.document.Name)
                FreeCAD.closeDocument(sourceDocument.Name)
                sourceDocument = None
                self.document = FreeCAD.openDocument(str(modelFile))
                restoredSheet = model.getCatalogSpreadsheet(self.document)
                self.assertEqual(restoredSheet.Name, "Data")
                self.assertEqual(restoredSheet.Label, "Renamed sheet")
                sourceDocument = restoredSheet.Document
        finally:
            if sourceDocument is not None:
                FreeCAD.closeDocument(self.document.Name)
                self.document = FreeCAD.newDocument("CatalogBOMNativeSmoke")
                FreeCAD.closeDocument(sourceDocument.Name)

    def test_spreadsheet_reference_in_current_unsaved_document(self):
        importlib.import_module("Spreadsheet")
        sheet = self.document.addObject("Spreadsheet::Sheet", "LocalData")
        model.saveCatalogSpreadsheet(self.document, sheet)
        self.assertIs(model.getCatalogSpreadsheet(self.document), sheet)

    def test_live_dimensions_follow_body_not_outer_part_rotation(self):
        importlib.import_module("PartDesign")
        container = self.document.addObject("App::Part", "StockPart")
        innerContainer = self.document.addObject("App::Part", "InnerPart")
        container.addObject(innerContainer)
        body = self.document.addObject("PartDesign::Body", "StockBody")
        innerContainer.addObject(body)
        stockFeature = body.newObject("PartDesign::AdditiveBox", "Stock")
        stockFeature.Length = 100
        stockFeature.Width = 20
        stockFeature.Height = 3
        body.Tip = stockFeature
        self.document.recompute()
        self.assertIs(dimensions.loadDimensions(container), container)
        model.assignPartNumber(container, "STOCK-001", 1)
        self.assertEqual({container.getGroupOfProperty(name) for name in ("PartNumber", "PartQuantity", "Length", "Width", "Height")}, {"Catalog BOM"})
        self.assertEqual(tuple(getattr(container, name).Value for name, axis in dimensions.DIMENSION_AXES), (100, 20, 3))
        self.assertEqual(dict(container.ExpressionEngine)["Length"], "StockBody.Tip.Shape.BoundBox.XLength")
        self.assertNotIn("Length", body.PropertiesList)
        container.Placement = FreeCAD.Placement(FreeCAD.Vector(30, 40, 50), FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), 37))
        self.document.recompute()
        self.assertEqual(tuple(getattr(container, name).Value for name, axis in dimensions.DIMENSION_AXES), (100, 20, 3))
        stockFeature.Length = 125
        stockFeature.Width = 25
        self.document.recompute()
        self.assertEqual(tuple(getattr(container, name).Value for name, axis in dimensions.DIMENSION_AXES), (125, 25, 3))
        dimensions.loadDimensions(container)
        self.assertNotIn("Invalid", container.State)
        instance = self.document.addObject("App::Link", "StockInstance")
        instance.setLink(container)
        instance.Placement = FreeCAD.Placement(FreeCAD.Vector(80, 90, 100), FreeCAD.Rotation(FreeCAD.Vector(1, 0, 0), 63))
        self.assertIs(dimensions.loadDimensions(instance), container)
        self.assertEqual(tuple(getattr(container, name).Value for name, axis in dimensions.DIMENSION_AXES), (125, 25, 3))
        importlib.import_module("Assembly")
        bomObject = self.document.addObject("Assembly::BomObject", "DimensionBOM")
        bomObject.columnsNames = ["Name", ".Length", ".Width", ".Height"]
        self.document.recompute()
        dataRows = sorted({int(cellAddress[1:]) for cellAddress in bomObject.getNonEmptyCells() if cellAddress.startswith("A") and cellAddress[1:].isdigit() and int(cellAddress[1:]) > 1})
        matchingRows = [rowNumber for rowNumber in dataRows if str(bomObject.get(f"A{rowNumber}")) == container.Label]
        self.assertTrue(matchingRows)
        rowNumber = matchingRows[0]
        for columnLetters, propertyName in zip(("B", "C", "D"), ("Length", "Width", "Height"), strict=True):
            exportedValue = FreeCAD.Units.Quantity(str(bomObject.get(f"{columnLetters}{rowNumber}"))).Value
            formattedValue = FreeCAD.Units.Quantity(getattr(container, propertyName).UserString).Value
            self.assertAlmostEqual(exportedValue, formattedValue)

    def test_dimensions_ignore_body_placement_and_migrate_old_bindings(self):
        importlib.import_module("PartDesign")
        container = self.document.addObject("App::Part", "Shelf")
        body = self.document.addObject("PartDesign::Body", "ShelfBody")
        container.addObject(body)
        stockFeature = body.newObject("PartDesign::AdditiveBox", "ShelfStock")
        stockFeature.Length = 196.85
        stockFeature.Width = 285.75
        stockFeature.Height = 19.05
        body.Tip = stockFeature
        body.Placement = FreeCAD.Placement(FreeCAD.Vector(-84.3278, 337.95, 0), FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), -25))
        self.document.recompute()
        for propertyName, axisName in dimensions.DIMENSION_AXES:
            container.addProperty("App::PropertyLength", propertyName, "Catalog BOM Dimensions")
            container.setExpression(propertyName, f"{body.Name}.Shape.BoundBox.{axisName}")
        self.document.recompute()
        self.assertGreater(container.Length.Value, 290)
        dimensions.loadDimensions(container)
        self.assertEqual({container.getGroupOfProperty(name) for name in ("Length", "Width", "Height")}, {"Catalog BOM"})
        for propertyName, expectedValue in zip(("Length", "Width", "Height"), (196.85, 285.75, 19.05), strict=True):
            self.assertAlmostEqual(getattr(container, propertyName).Value, expectedValue)
        body.Placement.Rotation = FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), 41)
        container.Placement.Rotation = FreeCAD.Rotation(FreeCAD.Vector(0, 1, 0), 67)
        stockFeature.Length = 210
        self.document.recompute()
        self.assertAlmostEqual(container.Length.Value, 210)
        self.assertAlmostEqual(container.Width.Value, 285.75)
        self.assertAlmostEqual(container.Height.Value, 19.05)
        extension = body.newObject("PartDesign::AdditiveBox", "ShelfExtension")
        extension.Length = 225
        extension.Width = 285.75
        extension.Height = 19.05
        extension.Placement = FreeCAD.Placement()
        body.Tip = extension
        self.document.recompute()
        self.assertAlmostEqual(container.Length.Value, 225)
        self.assertAlmostEqual(container.Width.Value, 285.75)
        self.assertAlmostEqual(container.Height.Value, 19.05)

    def test_typed_catalog_migration_and_stock_units(self):
        importlib.import_module("Spreadsheet")
        sheet = self.document.addObject("Spreadsheet::Sheet", "LegacyCatalog")
        rows = [catalog.BASE_COLUMNS, ["STUD-8", "Timber", "", "", "Stud", "2x4", "pcs"]]
        for rowNumber, row in enumerate(rows, 1):
            for columnNumber, value in enumerate(row, 1):
                sheet.set(catalog.columnAddress(columnNumber) + str(rowNumber), value)
        self.document.recompute()
        catalog.migrateCatalog(sheet)
        entry = catalog.readCatalog(sheet)[0]
        self.assertEqual(entry["Type"], "Part")
        self.assertEqual(entry["Category"], "Timber")
        entry.update(Type="Stock", Category="Timber/Softwood/Studs", stockLength="8 ft", stockWidth="38.1 mm", stockHeight="88.9 mm", toolingTakeoff="3 mm")
        catalog.writeEntry(sheet, entry, "STUD-8")
        self.assertAlmostEqual(catalog.lengthValue(FreeCAD, catalog.readCatalog(sheet)[0]["stockLength"]), 2438.4)
        with self.assertRaises(ValueError):
            catalog.lengthValue(FreeCAD, "2 kg")

    def test_stock_purchase_and_cut_reports_use_occurrences_only(self):
        importlib.import_module("Assembly")
        sheet = self.createCatalogSheet(self.document)
        entry = catalog.readCatalog(sheet)[0]
        entry.update(PartNumber="STOCK-100", Type="Stock", Unit="pcs", Category="Timber/Studs", stockLength="100 mm", stockWidth="20 mm", stockHeight="3 mm", toolingTakeoff="3 mm")
        catalog.writeEntry(sheet, entry, "PN-001")
        model.saveCatalogSpreadsheet(self.document, sheet)
        root = self.document.addObject("Assembly::AssemblyObject", "Product")
        parts = []
        for index, length in enumerate((30, 60, 35)):
            part = self.document.addObject("App::Part", f"CutPart{index}")
            root.addObject(part)
            model.assignPartNumber(part, "STOCK-100", 1)
            for name, value in (("Length", length), ("Width", 20), ("Height", 3)):
                part.addProperty("App::PropertyLength", name, "Catalog BOM")
                setattr(part, name, value)
            parts.append(part)
        before = [tuple(part.PropertiesList) for part in parts]
        result = bom.calculate(FreeCAD, catalog.readCatalog(sheet), bom.collectDemand(root))
        self.assertEqual(result["purchase"], [("STOCK-100", "Stock", "pcs", 2)])
        self.assertEqual([cut[1] for cut in result["cuts"]], [1, 2, 1])
        report = bom.generateReport(FreeCAD, root, "Cut Plan")
        self.assertEqual(report.ScopeName, root.Name)
        self.assertEqual(report.SolverVersion, bom.SOLVER_VERSION)
        self.assertEqual(str(report.get("B2")), "1")
        bom.generateReport(FreeCAD, root, "Purchase", report=report)
        self.assertEqual(str(report.get("D2")), "2")
        self.assertEqual([tuple(part.PropertiesList) for part in parts], before)
        instance = self.document.addObject("App::Link", "RepeatedPart")
        instance.setLink(parts[0])
        root.addObject(instance)
        self.assertEqual(len(bom.collectDemand(root)), 4)
        parts[0].Width = 10
        result = bom.calculate(FreeCAD, catalog.readCatalog(sheet), bom.collectDemand(root))
        self.assertEqual(result["issues"], [])
        self.assertTrue(any(cut[6] == 10 for cut in result["cuts"]))

    def test_stock_tabs_categories_and_report_profiles(self):
        importlib.import_module("Assembly")
        import FreeCADGui
        from PySide import QtWidgets
        from freecad.catalogbom import commands

        self.qtApplication = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        sheet = self.createCatalogSheet(self.document)
        entry = catalog.readCatalog(sheet)[0]
        entry.update(Type="Stock", Category="Timber/Softwood/Studs", stockLength="8 ft", stockWidth="38.1 mm", stockHeight="88.9 mm", toolingTakeoff="3 mm")
        catalog.writeEntry(sheet, entry, "PN-001")
        standard = dict(entry)
        standard.update(PartNumber="BOLT", Type="Standard", Category="Hardware/Bolts")
        catalog.writeEntry(sheet, standard)
        model.saveCatalogSpreadsheet(self.document, sheet)
        part = self.document.addObject("App::Part", "FinishedPart")
        model.assignPartNumber(part, "PN-001", 1)
        for name, value in (("Length", 600), ("Width", 38.1), ("Height", 88.9)):
            part.addProperty("App::PropertyLength", name)
            setattr(part, name, value)
        with patch.object(FreeCADGui, "getMainWindow", return_value=None, create=True):
            browser = commands.CatalogDialog(part, catalog.readCatalog(sheet), spreadsheet=sheet)
            self.assertEqual([browser.typeTabs.tabText(index) for index in range(3)], list(catalog.CATALOG_TYPES))
            self.assertEqual(browser.typeTabs.currentIndex(), 2)
            self.assertEqual(browser.proxyModel.rowCount(), 1)
            browser.categoryCombo.setCurrentIndex(browser.categoryCombo.findData("Timber"))
            self.assertEqual(browser.proxyModel.rowCount(), 1)
            browser.typeTabs.setCurrentIndex(1)
            self.assertEqual(browser.proxyModel.rowCount(), 0)
            browser.categoryCombo.setCurrentIndex(0)
            self.assertEqual(browser.proxyModel.rowCount(), 1)
            editor = commands.CatalogEntryDialog(sheet, entry)
            self.assertTrue(editor.fieldEditors["stockLength"].isEnabled())
            editor.fieldEditors["Type"].setCurrentText("Standard")
            self.assertFalse(editor.fieldEditors["stockLength"].isEnabled())
            editor.reject()
            browser.reject()
            dialog = commands.BOMDialog(part)
            dialog.profileCombo.setEditText("Workshop")
            dialog.reportCombo.setCurrentText("Purchase List")
            dialog.trimEdit.setValue(2)
            dialog.generate()
            self.assertEqual(dialog.result(), QtWidgets.QDialog.Accepted)
            self.assertEqual(preferences.getBOMProfiles(FreeCAD)["Workshop"]["endTrim"], 2)
            secondDialog = commands.BOMDialog(part, dialog.report)
            self.assertEqual(secondDialog.trimEdit.value(), 2)
            secondDialog.reportCombo.setCurrentText("Parts List")
            secondDialog.generate()
            self.assertEqual(secondDialog.report.ReportType, "Parts List")

    def test_stock_length_unit_defaults_and_purchase_piece_counts(self):
        import FreeCADGui
        from PySide import QtWidgets
        from freecad.catalogbom import commands

        self.qtApplication = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        sheet = self.createCatalogSheet(self.document)
        entry = catalog.readCatalog(sheet)[0]
        entry.update(Type="Stock", Unit="ft", stockLength="8", stockWidth="1.5 in", stockHeight="3.5 in", toolingTakeoff="0.125 in", Price="1.25")
        with patch.object(FreeCADGui, "getMainWindow", return_value=None, create=True):
            editor = commands.CatalogEntryDialog(sheet, entry)
            editor.save()
            self.assertEqual(editor.result(), QtWidgets.QDialog.Accepted)
        spec = catalog.stockDimensions(FreeCAD, entry)
        self.assertAlmostEqual(spec["stockLength"], 2438.4)
        self.assertAlmostEqual(spec["stockWidth"], 38.1)
        demands = [{"PartNumber": "PN-001", "quantity": 1, "material": False, "Unit": "", "path": "Part1", "Length": 2000, "Width": 38.1, "Height": 88.9},
                   {"PartNumber": "PN-001", "quantity": 1, "material": False, "Unit": "", "path": "Part2", "Length": 2000, "Width": 38.1, "Height": 88.9}]
        result = bom.calculate(FreeCAD, [entry], demands)
        self.assertEqual(result["stockPieces"]["PN-001"], 2)
        self.assertAlmostEqual(result["purchase"][0][3], 16)
        self.assertEqual(result["issues"], [])
        importlib.import_module("Assembly")
        model.saveCatalogSpreadsheet(self.document, sheet)
        root = self.document.addObject("Assembly::AssemblyObject", "StockUnitAssembly")
        for index in range(2):
            part = self.document.addObject("App::Part", f"StockUnitPart{index}")
            root.addObject(part)
            model.assignPartNumber(part, "PN-001", 1)
            for name, value in (("Length", 2000), ("Width", 38.1), ("Height", 88.9)):
                part.addProperty("App::PropertyLength", name)
                setattr(part, name, value)
        report = bom.generateReport(FreeCAD, root)
        self.assertEqual(str(report.get("C2")), "ft")
        self.assertEqual(str(report.get("D2")), "16")
        self.assertEqual(str(report.get("E2")), "2")
        self.assertEqual(str(report.get("M2")), "1.25")
        self.assertEqual(str(report.get("N2")), "20")
        for unit, scale in (("in", 25.4), ("ft", 304.8), ("m", 1000)):
            self.assertAlmostEqual(catalog.stockUnitScale(FreeCAD, unit), scale)
        with self.assertRaises(ValueError):
            catalog.stockUnitScale(FreeCAD, "kg")

    def test_catalog_entry_add_change_delete_and_undo(self):
        sheet = self.createCatalogSheet(self.document)
        self.document.UndoMode = 1
        newEntry = {columnName: "" for columnName in catalog.COLUMNS}
        newEntry.update(PartNumber="00123", Type="Part", Category="Panels", Description="=2+3", Unit="ea")
        catalog.writeEntry(sheet, newEntry)
        entries = catalog.readCatalog(sheet)
        self.assertEqual(entries[1]["PartNumber"], "00123")
        self.assertEqual(entries[1]["Description"], "=2+3")
        self.assertEqual(sheet.getContents("A3"), "'00123")
        with self.assertRaisesRegex(ValueError, "already exists"):
            catalog.writeEntry(sheet, newEntry)
        sheet.set("D2", "=2+3")
        self.document.recompute()
        originalFormula = sheet.getContents("D2")
        changedEntry = dict(catalog.findEntry(catalog.readCatalog(sheet), "PN-001"))
        changedEntry["Description"] = "Changed description"
        catalog.writeEntry(sheet, changedEntry, previousPartNumber="PN-001")
        self.assertEqual(sheet.getContents("D2"), originalFormula)
        self.assertEqual(catalog.readCatalog(sheet)[0]["Description"], "Changed description")
        catalog.deleteEntry(sheet, "00123")
        self.assertEqual(len(catalog.readCatalog(sheet)), 1)
        self.document.undo()
        self.document.recompute()
        self.assertEqual(len(catalog.readCatalog(sheet)), 2)
        catalog.deleteEntry(sheet, "00123")
        catalog.deleteEntry(sheet, "PN-001")
        self.assertEqual(catalog.readCatalog(sheet, allowEmpty=True), [])
        catalog.writeEntry(sheet, newEntry)
        self.assertEqual(catalog.readCatalog(sheet)[0]["PartNumber"], "00123")

    def test_catalog_browser_add_change_delete_confirmations(self):
        import FreeCADGui
        from PySide import QtWidgets
        from freecad.catalogbom import commands

        self.qtApplication = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        sheet = self.createCatalogSheet(self.document)
        target = self.document.addObject("App::Part", "Part")
        model.assignPartNumber(target, "PN-001", 1)

        def addEditor(editorDialog):
            self.assertEqual(tuple(editorDialog.fieldEditors), catalog.COLUMNS)
            editorDialog.fieldEditors["PartNumber"].setText("NEW-001")
            editorDialog.fieldEditors["Type"].setCurrentText("Part")
            editorDialog.fieldEditors["Description"].setPlainText("New panel")
            editorDialog.fieldEditors["Unit"].setText("ea")
            editorDialog.save()
            return editorDialog.result()

        def changeEditor(editorDialog):
            self.assertEqual(editorDialog.fieldEditors["PartNumber"].text(), "NEW-001")
            editorDialog.fieldEditors["Description"].setPlainText("Updated panel")
            editorDialog.save()
            return editorDialog.result()

        with patch.object(FreeCADGui, "getMainWindow", return_value=None, create=True):
            browser = commands.CatalogDialog(target, catalog.readCatalog(sheet), spreadsheet=sheet)
            browser.show()
            self.qtApplication.processEvents()
            self.assertTrue(browser.addButton.isEnabled())
            with patch.object(commands.CatalogEntryDialog, "exec", addEditor):
                browser.addButton.click()
            self.assertEqual(browser.selectedPartNumber(), "NEW-001")
            self.assertEqual(target.PartNumber, "PN-001")
            with patch.object(commands.CatalogEntryDialog, "exec", changeEditor):
                browser.changeButton.click()
            self.assertEqual(catalog.findEntry(catalog.readCatalog(sheet), "NEW-001")["Description"], "Updated panel")
            with patch.object(QtWidgets.QMessageBox, "question", return_value=QtWidgets.QMessageBox.No) as question:
                browser.deleteButton.click()
                self.assertEqual(question.call_args.args[-1], QtWidgets.QMessageBox.No)
            self.assertEqual(len(catalog.readCatalog(sheet)), 2)
            with patch.object(QtWidgets.QMessageBox, "question", return_value=QtWidgets.QMessageBox.Yes):
                browser.deleteButton.click()
            self.assertEqual(len(catalog.readCatalog(sheet)), 1)
            browser.table.selectRow(0)
            with patch.object(QtWidgets.QMessageBox, "question", return_value=QtWidgets.QMessageBox.Yes):
                browser.deleteButton.click()
            self.assertEqual(browser.proxyModel.rowCount(), 0)
            self.assertFalse(browser.applyButton.isEnabled())
            self.assertTrue(browser.addButton.isEnabled())
            with patch.object(commands.CatalogEntryDialog, "exec", return_value=QtWidgets.QDialog.Rejected):
                browser.addButton.click()
            self.assertEqual(catalog.readCatalog(sheet, allowEmpty=True), [])
            browser.reject()
            self.assertEqual(target.PartNumber, "PN-001")

    def test_copy_part_prompts_for_key_then_opens_details(self):
        import FreeCADGui
        from PySide import QtWidgets
        from freecad.catalogbom import commands

        self.qtApplication = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        sheet = self.createCatalogSheet(self.document)
        originalEntry = dict(catalog.readCatalog(sheet)[0])
        target = self.document.addObject("App::Part", "Part")
        model.assignPartNumber(target, "PN-001", 1)

        def copyEditor(dialog):
            self.assertEqual(len(dialog.findChildren(QtWidgets.QLineEdit)), 1)
            self.assertEqual(dialog.addButton.text(), "Add")
            dialog.partNumberEdit.setText("COPY-001")
            dialog.addButton.click()
            return dialog.result()

        def detailsEditor(dialog):
            self.assertEqual(dialog.windowTitle(), "Change Part Details")
            self.assertEqual(dialog.fieldEditors["PartNumber"].text(), "COPY-001")
            for columnName in catalog.COLUMNS[1:]:
                editor = dialog.fieldEditors[columnName]
                value = editor.currentText() if isinstance(editor, QtWidgets.QComboBox) else editor.toPlainText() if isinstance(editor, QtWidgets.QPlainTextEdit) else editor.text()
                self.assertEqual(value, originalEntry[columnName])
            dialog.fieldEditors["Model"].setText("Copy model")
            dialog.save()
            return dialog.result()

        with patch.object(FreeCADGui, "getMainWindow", return_value=None, create=True):
            browser = commands.CatalogDialog(target, catalog.readCatalog(sheet), spreadsheet=sheet)
            with patch.object(commands.CopyPartDialog, "exec", copyEditor), patch.object(commands.CatalogEntryDialog, "exec", detailsEditor):
                browser.copyButton.click()
            self.assertEqual(catalog.findEntry(catalog.readCatalog(sheet), "COPY-001")["Model"], "Copy model")
            self.assertEqual(catalog.findEntry(catalog.readCatalog(sheet), "PN-001"), originalEntry)
            self.assertEqual(browser.selectedPartNumber(), "COPY-001")
            self.assertEqual(target.PartNumber, "PN-001")
            with patch.object(commands.CopyPartDialog, "exec", return_value=QtWidgets.QDialog.Rejected), patch.object(commands, "CatalogEntryDialog") as detailsFactory:
                browser.copyButton.click()
                detailsFactory.assert_not_called()
            self.assertEqual(len(catalog.readCatalog(sheet)), 2)
            browser.reject()

    def test_catalog_editor_rejects_duplicates_and_confirms_renames(self):
        import FreeCADGui
        from PySide import QtWidgets
        from freecad.catalogbom import commands

        self.qtApplication = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        sheet = self.createCatalogSheet(self.document)
        target = self.document.addObject("App::Part", "Part")
        model.assignPartNumber(target, "PN-001", 1)
        with patch.object(FreeCADGui, "getMainWindow", return_value=None, create=True), patch.object(commands, "showError") as errorHandler:
            duplicateEditor = commands.CatalogEntryDialog(sheet)
            duplicateEditor.fieldEditors["PartNumber"].setText("PN-001")
            duplicateEditor.save()
            self.assertIn("already exists", str(errorHandler.call_args.args[0]))
            self.assertEqual(duplicateEditor.result(), QtWidgets.QDialog.Rejected)
            self.assertEqual(len(catalog.readCatalog(sheet)), 1)
            duplicateEditor.reject()
            editor = commands.CatalogEntryDialog(sheet, catalog.readCatalog(sheet)[0])
            editor.fieldEditors["PartNumber"].setText("RENAMED")
            with patch.object(QtWidgets.QMessageBox, "question", return_value=QtWidgets.QMessageBox.No):
                editor.save()
            self.assertEqual(catalog.readCatalog(sheet)[0]["PartNumber"], "PN-001")
            with patch.object(QtWidgets.QMessageBox, "question", return_value=QtWidgets.QMessageBox.Yes):
                editor.save()
            self.assertEqual(catalog.readCatalog(sheet)[0]["PartNumber"], "RENAMED")
            self.assertEqual(target.PartNumber, "PN-001")

    def test_lookup_refreshes_catalog_edits_even_when_assignment_is_canceled(self):
        import FreeCADGui
        from PySide import QtWidgets
        from freecad.catalogbom import commands

        self.qtApplication = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        sheet = self.createCatalogSheet(self.document)
        target = self.document.addObject("App::Part", "Part")
        model.assignPartNumber(target, "PN-001", 1)

        def changeAndCancel(browser):
            entry = dict(catalog.readCatalog(sheet)[0])
            entry["Description"] = "Catalog description updated"
            catalog.writeEntry(sheet, entry, "PN-001")
            browser.catalogChanged = True
            browser.reloadEntries()
            browser.reject()
            return browser.result()

        def deleteAndCancel(browser):
            catalog.deleteEntry(sheet, "PN-001")
            browser.catalogChanged = True
            browser.reloadEntries()
            browser.reject()
            return browser.result()

        with patch.object(FreeCADGui, "getMainWindow", return_value=None, create=True):
            lookup = commands.LookupDialog(target, catalog.readCatalog(sheet), spreadsheet=sheet)
            with patch.object(commands.CatalogDialog, "exec", changeAndCancel):
                lookup.editButton.click()
            self.assertEqual(lookup.valueLabels["Description"].text(), "Catalog description updated")
            with patch.object(commands.CatalogDialog, "exec", deleteAndCancel), patch.object(commands, "showError") as errorHandler:
                lookup.editButton.click()
                self.assertIn("not found", str(errorHandler.call_args.args[0]))
            self.assertEqual(lookup.valueLabels["Description"].text(), "")
            self.assertEqual(target.PartNumber, "PN-001")
            lookup.reject()

    def test_material_line_picker_count_consumables_and_bom(self):
        importlib.import_module("Assembly")
        importlib.import_module("Part")
        import FreeCADGui
        from PySide import QtWidgets
        from freecad.catalogbom import commands

        self.qtApplication = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        assembly = self.document.addObject("Assembly::AssemblyObject", "Product")
        board = self.document.addObject("App::Part", "Board")
        boardShape = self.document.addObject("Part::Box", "BoardShape")
        board.addObject(boardShape)
        assembly.addObject(board)
        entries = [
            {"PartNumber": "BOLT-01", "Type": "Bolt", "Make": "", "Model": "", "Description": "Bolts", "NominalDimensions": "", "Unit": "pcs"},
            {"PartNumber": "GLUE-01", "Type": "Glue", "Make": "", "Model": "", "Description": "Glue", "NominalDimensions": "", "Unit": "oz"},
        ]
        with patch.object(FreeCADGui, "getMainWindow", return_value=None, create=True):
            for rowIndex, quantity in ((0, 10), (1, 5.25)):
                picker = commands.CatalogDialog(assembly, entries, materialAssembly=assembly)
                picker.table.selectRow(rowIndex)
                self.assertTrue(picker.quantityEdit.isEnabled())
                picker.quantityEdit.setValue(quantity)
                picker.applyButton.click()
                self.assertEqual(picker.result(), QtWidgets.QDialog.Accepted)
        materialLines = [child for child in assembly.Group if "MaterialLine" in child.PropertiesList]
        self.assertEqual(len(materialLines), 2)
        self.assertEqual([(line.PartNumber, line.PartQuantity, line.Unit) for line in materialLines], [("BOLT-01", 10, "pcs"), ("GLUE-01", 5.25, "oz")])
        self.assertNotIn("PartNumber", assembly.PropertiesList)
        self.assertTrue(all(not line.Group for line in materialLines))
        bom = self.document.addObject("Assembly::BomObject", "MaterialBOM")
        bom.columnsNames = ["Name", ".PartNumber", ".PartQuantity", ".Unit", "Quantity"]
        bom.detailSubAssemblies = True
        bom.detailParts = False
        self.document.recompute()
        rows = sorted({int(address[1:]) for address in bom.getNonEmptyCells() if address.startswith("A") and address[1:].isdigit() and int(address[1:]) > 1})
        materialRows = [row for row in rows if str(bom.get(f"B{row}")) in ("BOLT-01", "GLUE-01")]
        self.assertEqual(len(materialRows), 2)
        model.assignPartNumber(materialLines[0], "BOLT-01", 12, "pcs")
        self.assertEqual(materialLines[0].PartQuantity, 12)
        with self.assertRaises(ValueError):
            model.assignPartNumber(materialLines[0], "BOLT-01", 12.5, "pcs")
        self.assertEqual(materialLines[0].PartQuantity, 12)
        with patch.object(FreeCADGui, "getMainWindow", return_value=None, create=True):
            canceledPicker = commands.CatalogDialog(assembly, entries, materialAssembly=assembly)
            canceledPicker.reject()
        self.assertEqual(len([child for child in assembly.Group if "MaterialLine" in child.PropertiesList]), 2)

    def test_native_catalog_load_settings_and_assignment(self):
        importlib.import_module("Spreadsheet")
        catalogDocument = FreeCAD.newDocument("CatalogBOMNativeCatalog")
        try:
            rows = [catalog.COLUMNS, ["PN-001", "Bolt", "Acme", "Model X", "A part", "M6", "ea"]]
            sheet = catalogDocument.addObject("Spreadsheet::Sheet", "Data")
            sheet.Label = "catalog"
            for rowIndex, row in enumerate(rows, 1):
                for columnIndex, value in enumerate(row):
                    sheet.set(f"{chr(65 + columnIndex)}{rowIndex}", value)
            catalogDocument.recompute()
            with TemporaryDirectory() as folderPath:
                catalogFile = Path(folderPath) / "catalog.FCStd"
                catalogDocument.saveAs(str(catalogFile))
                self.document.saveAs(str(Path(folderPath) / "model.FCStd"))
                model.saveCatalogSpreadsheet(self.document, sheet)
                self.assertIs(model.getCatalogSpreadsheet(self.document), sheet)
                FreeCAD.setActiveDocument(self.document.Name)
                entries = catalog.loadCatalog(FreeCAD, self.document)
                self.assertEqual(entries[0]["Make"], "Acme")
                self.assertEqual(entries[0]["Unit"], "ea")
                self.assertEqual(FreeCAD.ActiveDocument.Name, self.document.Name)
                target = self.document.addObject("App::Part", "Part")
                model.assignPartNumber(target, entries[0]["PartNumber"], 9)
                model.assignPartNumber(target, "PN-002", 9)
                self.assertEqual(target.PartNumber, "PN-002")
                self.assertEqual(target.PartQuantity, 9)
                self.document.save()
        finally:
            if catalogDocument is not None:
                FreeCAD.closeDocument(self.document.Name)
                self.document = FreeCAD.newDocument("CatalogBOMNativeSmoke")
                FreeCAD.closeDocument(catalogDocument.Name)

    def test_catalog_dialog_cancel_and_lookup_do_not_bind_dependency(self):
        import FreeCADGui
        from PySide import QtWidgets
        from freecad.catalogbom import commands

        self.qtApplication = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        sourceDocument = FreeCAD.newDocument("CatalogBOMReadOnlySource")
        try:
            sheet = self.createCatalogSheet(sourceDocument)
            with TemporaryDirectory() as folderPath:
                sourceDocument.saveAs(str(Path(folderPath) / "catalog.FCStd"))
                self.document.saveAs(str(Path(folderPath) / "model.FCStd"))
                self.document.UndoMode = 1
                preferences.saveCatalogSelection(FreeCAD, sheet)
                FreeCAD.setActiveDocument(self.document.Name)
                part = self.document.addObject("App::Part", "ReadOnlyPart")
                assembly = self.document.addObject("Assembly::AssemblyObject", "ReadOnlyAssembly")
                with patch.object(FreeCADGui, "getMainWindow", return_value=None, create=True):
                    with patch.object(commands, "selectedAssignmentTargets", return_value=[part]), patch.object(
                        commands.CatalogDialog, "exec", return_value=QtWidgets.QDialog.Rejected
                    ):
                        commands.AddPartNumberCommand().Activated()
                    with patch.object(commands, "selectedTarget", return_value=assembly), patch.object(
                        commands.CatalogDialog, "exec", return_value=QtWidgets.QDialog.Rejected
                    ):
                        commands.AddMaterialLineCommand().Activated()
                self.assertIsNone(model.getSettings(self.document))
                self.assertEqual(assembly.Group, [])

                model.assignPartNumber(part, "PN-001", 1)
                undoCount = self.document.UndoCount
                FreeCAD.setActiveDocument(self.document.Name)
                with patch.object(commands, "selectedTarget", return_value=part), patch.object(
                    commands.LookupDialog, "exec", return_value=QtWidgets.QDialog.Rejected
                ), patch.object(FreeCADGui, "getMainWindow", return_value=None, create=True):
                    commands.LookupPartNumberCommand().Activated()
                self.assertEqual(self.document.UndoCount, undoCount)
                self.assertIsNone(model.getSettings(self.document))

                undoCountBeforeReport = self.document.UndoCount
                report = bom.generateReport(FreeCAD, part, "Parts List")
                reportName = report.Name
                self.assertEqual(report.CatalogFile, Path(sourceDocument.FileName).name)
                self.assertNotIn(folderPath, report.CatalogFile)
                undoCountAfterReport = self.document.UndoCount
                self.assertIsNotNone(model.getSettings(self.document))
                self.document.undo()
                self.assertIsNone(
                    self.document.getObject(reportName),
                    (undoCountBeforeReport, undoCountAfterReport, FreeCAD.ActiveDocument.Name),
                )
                self.assertIsNone(model.getSettings(self.document))
        finally:
            if sourceDocument.Name in FreeCAD.listDocuments():
                FreeCAD.closeDocument(sourceDocument.Name)

    def test_offscreen_dialog_filters_and_apply(self):
        import FreeCADGui
        from PySide import QtWidgets
        from freecad.catalogbom.commands import CatalogDialog, SettingsDialog

        self.qtApplication = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        entries = [{"PartNumber": "PN-001", "Type": "Bolt", "Make": "Acme", "Model": "X", "Description": "A bolt", "NominalDimensions": "M6", "Unit": "ea"}]
        with patch.object(FreeCADGui, "getMainWindow", return_value=None, create=True):
            settingsDialog = SettingsDialog(self.document)
            settingsDialog.reject()
            self.assertIsNone(model.getSettings(self.document))
            for isMaterial in (False, True):
                with self.subTest(isMaterial=isMaterial):
                    target = self.document.addObject("App::Part", "Material" if isMaterial else "Part")
                    if isMaterial:
                        target.addProperty("App::PropertyBool", "MaterialLine", "Catalog BOM")
                        target.MaterialLine = True
                    dialog = CatalogDialog(target, entries)
                    dialog.show()
                    self.qtApplication.processEvents()
                    self.assertTrue(dialog.quantityEdit.isEnabled())
                    dialog.proxyModel.setSearch("not-present")
                    self.assertEqual(dialog.proxyModel.rowCount(), 0)
                    dialog.proxyModel.setSearch("m6")
                    self.assertEqual(dialog.proxyModel.rowCount(), 1)
                    dialog.proxyModel.setColumnFilter(2, "unknown")
                    self.assertEqual(dialog.proxyModel.rowCount(), 0)
                    dialog.proxyModel.setColumnFilter(2, "acme")
                    dialog.proxyModel.setColumnFilter(6, "kg")
                    self.assertEqual(dialog.proxyModel.rowCount(), 0)
                    dialog.proxyModel.setColumnFilter(6, "EA")
                    self.assertEqual(dialog.proxyModel.rowCount(), 1)
                    dialog.quantityEdit.setValue(5)
                    dialog.table.selectRow(0)
                    self.qtApplication.processEvents()
                    self.assertTrue(dialog.applyButton.isEnabled())
                    dialog.applyButton.click()
                    self.assertEqual(target.PartNumber, "PN-001")
                    self.assertEqual(target.PartQuantity, 5)
                    self.assertEqual(dialog.result(), QtWidgets.QDialog.Accepted)

    def test_lookup_details_edit_apply_and_cancel(self):
        import FreeCADGui
        from PySide import QtWidgets
        from freecad.catalogbom import commands

        self.qtApplication = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        entries = [
            {"PartNumber": "PN-001", "Type": "Bolt", "Make": "Acme", "Model": "X", "Description": "A bolt", "NominalDimensions": "M6", "Unit": "ea"},
            {"PartNumber": "PN-002", "Type": "Nut", "Make": "Acme", "Model": "Y", "Description": "<b>A nut</b>", "NominalDimensions": "M8", "Unit": "ea"},
        ]
        target = self.document.addObject("App::Part", "Part")
        model.assignPartNumber(target, "PN-001", 1)

        def applyEditor(editorDialog):
            self.assertTrue(editorDialog.windowTitle().startswith("Add/Change Part Number:"))
            self.assertEqual(editorDialog.table.selectionModel().selectedRows()[0].row(), 0)
            editorDialog.table.selectRow(1)
            editorDialog.applyButton.click()
            return editorDialog.result()

        with patch.object(FreeCADGui, "getMainWindow", return_value=None, create=True):
            lookupDialog = commands.LookupDialog(target, entries)
            lookupDialog.show()
            self.qtApplication.processEvents()
            self.assertEqual(tuple(lookupDialog.valueLabels), catalog.COLUMNS)
            self.assertEqual(lookupDialog.valueLabels["PartNumber"].text(), "PN-001")
            self.assertEqual(target.PartQuantity, 1)
            with patch.object(commands.CatalogDialog, "exec", applyEditor):
                lookupDialog.editButton.click()
            self.assertEqual(target.PartNumber, "PN-002")
            self.assertEqual(lookupDialog.valueLabels["PartNumber"].text(), "PN-002")
            self.assertEqual(lookupDialog.valueLabels["Description"].text(), "<b>A nut</b>")
            self.assertEqual(lookupDialog.valueLabels["Description"].textFormat(), commands.QtCore.Qt.PlainText)
            with patch.object(commands.CatalogDialog, "exec", return_value=QtWidgets.QDialog.Rejected):
                lookupDialog.editButton.click()
            self.assertEqual(target.PartNumber, "PN-002")
            self.assertEqual(lookupDialog.valueLabels["PartNumber"].text(), "PN-002")
            target.setEditorMode("PartNumber", 1)
            with patch.object(commands, "showError") as errorHandler, patch.object(commands, "CatalogDialog") as editorFactory:
                lookupDialog.editButton.click()
                editorFactory.assert_not_called()
                self.assertIn("not editable", str(errorHandler.call_args.args[0]))
            self.assertEqual(lookupDialog.valueLabels["PartNumber"].text(), "PN-002")
            lookupDialog.reject()

    def test_lookup_command_errors_and_registration(self):
        import FreeCADGui
        from freecad.catalogbom import commands

        target = self.document.addObject("App::Part", "Part")
        with patch.object(commands, "selectedTarget", return_value=target), patch.object(commands, "showError") as errorHandler:
            with patch.object(catalog, "resolveCatalog") as loader:
                commands.LookupPartNumberCommand().Activated()
                self.assertIn("no assigned PartNumber", str(errorHandler.call_args.args[0]))
                loader.assert_not_called()
            model.assignPartNumber(target, "MISSING", 1)
            with patch.object(catalog, "resolveCatalog", return_value=(None, [])):
                commands.LookupPartNumberCommand().Activated()
                self.assertIn("not found", str(errorHandler.call_args.args[0]))
        with patch.object(FreeCADGui, "addCommand", create=True) as commandRegistrar:
            self.assertEqual(commands.registerCommands(), commands.COMMAND_NAMES)
            self.assertEqual([call.args[0] for call in commandRegistrar.call_args_list], commands.COMMAND_NAMES)
            self.assertEqual(commandRegistrar.call_args_list[2].args[1].GetResources()["MenuText"], "Lookup PartNumber")
            self.assertEqual(commandRegistrar.call_args_list[3].args[1].GetResources()["MenuText"], "Add Material Line")
            self.assertEqual(commandRegistrar.call_args_list[4].args[1].GetResources()["MenuText"], "Place Stock")

    def test_native_link_assignment_is_instance_local(self):
        sourceObject = self.document.addObject("App::Part", "Source")
        model.assignPartNumber(sourceObject, "SOURCE", 1)
        linkObject = self.document.addObject("App::Link", "Instance")
        linkObject.setLink(sourceObject)
        model.assignPartNumber(linkObject, "INSTANCE", 1)
        self.assertEqual(sourceObject.PartNumber, "SOURCE")
        self.assertEqual(linkObject.PartNumber, "INSTANCE")

    def test_native_assembly_classification_and_quantity(self):
        importlib.import_module("Assembly")
        assemblyObject = self.document.addObject("Assembly::AssemblyObject", "NativeAssembly")
        model.assignPartNumber(assemblyObject, "ASM-001", 7)
        self.assertEqual(assemblyObject.PartQuantity, 7)


if __name__ == "__main__":
    unittest.main()