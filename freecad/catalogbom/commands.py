"""FreeCAD toolbar commands and native Qt dialogs, loaded on workbench activation."""

from pathlib import Path
import traceback

import FreeCAD
import FreeCADGui
from PySide import QtCore, QtGui, QtWidgets

from . import catalog, model, preferences, dimensions, bom, placement
from .i18n import translate


ICON_FOLDER = Path(__file__).resolve().parents[2] / "Resources" / "icons"
COMMAND_NAMES = ["CatalogBOM_Settings", "CatalogBOM_AddPartNumber", "CatalogBOM_LookupPartNumber", "CatalogBOM_AddMaterialLine", "CatalogBOM_PlaceStock", "CatalogBOM_GenerateBOM", "CatalogBOM_OpenCatalog", "CatalogBOM_StoreLocalCatalog"]


def commandIcon(iconFileName):
    """Return a project-owned icon path, independent of FreeCAD core icon names."""
    return str(ICON_FOLDER / iconFileName)


def showError(error):
    message = str(error)
    FreeCAD.Console.PrintError(f"Catalog BOM: {message}\n")
    if not isinstance(error, ValueError):
        FreeCAD.Console.PrintError(traceback.format_exc())
    QtWidgets.QMessageBox.warning(FreeCADGui.getMainWindow(), translate("Catalog BOM"), translate(message))


def selectedAssignmentTargets():
    """Validate the entire bulk selection without silently skipping invalid items."""
    document = FreeCAD.ActiveDocument
    if document is None:
        raise ValueError("Open a model document first.")
    selection = FreeCADGui.Selection.getSelectionEx()
    if not selection or any(item.SubElementNames for item in selection):
        raise ValueError("Select one or more whole part/assembly objects in the tree.")
    targets = []
    seenNames = set()
    for item in selection:
        target = item.Object
        if target.Document is not document:
            raise ValueError("Select objects from the active model document only.")
        model.validateProperties(target)
        if target.Name not in seenNames:
            targets.append(target)
            seenNames.add(target.Name)
    return targets


def selectedTarget():
    """Share whole-object selection rules between lookup and assignment commands."""
    document = FreeCAD.ActiveDocument
    if document is None:
        raise ValueError("Open a model document first.")
    selection = FreeCADGui.Selection.getSelectionEx()
    if len(selection) != 1 or selection[0].SubElementNames:
        raise ValueError("Select exactly one part or assembly object in the tree, not a face or edge.")
    target = selection[0].Object
    if target.Document is not document:
        raise ValueError("Select an object in the active model document.")
    model.classifyTarget(target)
    return target


class CatalogFilter(QtCore.QSortFilterProxyModel):
    """Combine a global search with AND-combined per-column substring filters."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.searchText = ""
        self.columnFilters = [""] * len(catalog.COLUMNS)
        self.typeFilter = "Part"
        self.categoryFilter = ""

    def setSearch(self, searchText):
        self.searchText = searchText.casefold().strip()
        self.invalidate()

    def setColumnFilter(self, columnIndex, filterText):
        self.columnFilters[columnIndex] = filterText.casefold().strip()
        self.invalidate()

    def filterAcceptsRow(self, sourceRow, sourceParent):
        sourceModel = self.sourceModel()
        values = [str(sourceModel.data(sourceModel.index(sourceRow, columnIndex, sourceParent)) or "").casefold()
                  for columnIndex in range(len(catalog.COLUMNS))]
        kind = catalog.entryType({"Type": values[1]})
        categoryPath = values[7]
        category = self.categoryFilter.casefold()
        return kind == self.typeFilter and (not category or categoryPath == category or categoryPath.startswith(category + "/")) and (not self.searchText or any(self.searchText in value for value in values)) and all(
            not filterText or filterText in values[columnIndex]
            for columnIndex, filterText in enumerate(self.columnFilters)
        )


class SettingsDialog(QtWidgets.QDialog):
    """Edit the global workbench preference and maintain internal model dependencies."""

    def __init__(self, document=None):
        super().__init__(FreeCADGui.getMainWindow())
        self.document = document
        self.setWindowTitle(translate("Catalog BOM Settings"))
        self.resize(620, 180)
        self.openedDocumentNames = set()
        self.savedSourceName = None
        layout = QtWidgets.QVBoxLayout(self)
        formLayout = QtWidgets.QFormLayout()
        documentLayout = QtWidgets.QHBoxLayout()
        self.documentCombo = QtWidgets.QComboBox()
        documentLayout.addWidget(self.documentCombo, 1)
        browseButton = QtWidgets.QToolButton()
        browseButton.setIcon(self.style().standardIcon(QtWidgets.QStyle.SP_DirOpenIcon))
        browseButton.setToolTip(translate("Open a FreeCAD file to select a spreadsheet"))
        browseButton.clicked.connect(self.browse)
        documentLayout.addWidget(browseButton)
        formLayout.addRow(translate("Document"), documentLayout)
        self.sheetCombo = QtWidgets.QComboBox()
        formLayout.addRow(translate("Spreadsheet"), self.sheetCombo)
        layout.addLayout(formLayout)
        self.createButton = QtWidgets.QPushButton(translate("Create Catalog"))
        self.createButton.setIcon(QtGui.QIcon(commandIcon("catalogbom.svg")))
        self.createButton.setToolTip(translate("Create a new catalog spreadsheet file"))
        self.createButton.clicked.connect(self.createCatalog)
        layout.addWidget(self.createButton)
        upgradeButton = QtWidgets.QPushButton(translate("Upgrade Catalog Schema"))
        upgradeButton.clicked.connect(self.upgradeSchema)
        layout.addWidget(upgradeButton)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel)
        self.saveButton = buttons.button(QtWidgets.QDialogButtonBox.Save)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.documentCombo.currentIndexChanged.connect(lambda index: self.refreshSheets())
        self.sheetCombo.currentIndexChanged.connect(self.updateSave)
        self.finished.connect(self.cleanupDocuments)
        currentSheet = None
        catalogFile, sheetName = preferences.getCatalogSelection(FreeCAD)
        configuredDocument = next((sourceDocument for sourceDocument in FreeCAD.listDocuments().values()
                                   if catalogFile and sourceDocument.FileName and Path(sourceDocument.FileName).resolve() == Path(catalogFile).resolve()), None)
        if configuredDocument is not None:
            currentSheet = configuredDocument.getObject(sheetName)
        elif document is not None:
            try:
                currentSheet = model.getCatalogSpreadsheet(document)
            except ValueError:
                pass
        self.refreshDocuments(
            currentSheet.Document.Name if currentSheet is not None else (document.Name if document is not None else None),
            currentSheet.Name if currentSheet is not None else None,
        )
        if configuredDocument is None and catalogFile and Path(catalogFile).is_file():
            self.openFile(catalogFile)
            self.refreshSheets(sheetName)

    def refreshDocuments(self, preferredDocumentName, preferredSheetName=None):
        self.documentCombo.blockSignals(True)
        self.documentCombo.clear()
        openDocuments = sorted(FreeCAD.listDocuments().values(), key=lambda sourceDocument: (sourceDocument is not self.document, sourceDocument.Label, sourceDocument.Name))
        for sourceDocument in openDocuments:
            suffix = " [current]" if sourceDocument is self.document else ""
            self.documentCombo.addItem(f"{sourceDocument.Label} ({sourceDocument.Name}){suffix}", sourceDocument.Name)
        self.documentCombo.setCurrentIndex(self.documentCombo.findData(preferredDocumentName))
        self.documentCombo.blockSignals(False)
        self.refreshSheets(preferredSheetName)

    def refreshSheets(self, preferredSheetName=None):
        self.sheetCombo.clear()
        sourceDocument = FreeCAD.listDocuments().get(self.documentCombo.currentData())
        if sourceDocument is not None:
            for spreadsheet in sourceDocument.Objects:
                if spreadsheet.isDerivedFrom("Spreadsheet::Sheet"):
                    self.sheetCombo.addItem(f"{spreadsheet.Label} ({spreadsheet.Name})", spreadsheet.Name)
        if preferredSheetName is not None:
            self.sheetCombo.setCurrentIndex(self.sheetCombo.findData(preferredSheetName))
        self.updateSave()

    def updateSave(self, index=0):
        self.saveButton.setEnabled(self.sheetCombo.currentIndex() >= 0)

    def browse(self):
        startingPath = (self.document.FileName if self.document is not None else "") or str(Path.home())
        selectedPath, selectedFilter = QtWidgets.QFileDialog.getOpenFileName(
            self, translate("Choose catalog file"), startingPath, translate("FreeCAD documents (*.FCStd *.fcstd)")
        )
        if not selectedPath:
            return
        self.openFile(selectedPath)

    def openFile(self, selectedPath):
        """Open configured/browsed files while preserving the model command context."""
        existingDocuments = FreeCAD.listDocuments()
        try:
            filePath = Path(selectedPath).resolve()
            sourceDocument = next((sourceDocument for sourceDocument in existingDocuments.values()
                                   if sourceDocument.FileName and Path(sourceDocument.FileName).resolve() == filePath), None)
            if sourceDocument is None:
                sourceDocument = FreeCAD.openDocument(str(filePath))
            self.openedDocumentNames.update(set(FreeCAD.listDocuments()) - set(existingDocuments))
            if sourceDocument is None:
                raise ValueError("FreeCAD could not open the selected document.")
            self.refreshDocuments(sourceDocument.Name)
        except Exception as error:
            self.openedDocumentNames.update(set(FreeCAD.listDocuments()) - set(existingDocuments))
            self.cleanupDocuments()
            self.refreshDocuments(self.document.Name if self.document is not None else None)
            showError(error)
        finally:
            if self.document is not None:
                FreeCAD.setActiveDocument(self.document.Name)

    def cleanupDocuments(self, result=0):
        openDocuments = FreeCAD.listDocuments()
        existingRoots = [sourceDocument for sourceDocument in openDocuments.values()
                         if sourceDocument.Name not in self.openedDocumentNames]
        if self.savedSourceName in openDocuments:
            existingRoots.append(openDocuments[self.savedSourceName])
        for documentName in self.openedDocumentNames:
            sourceDocument = openDocuments.get(documentName)
            if sourceDocument is not None and documentName != self.savedSourceName and not any(model.documentDependsOn(rootDocument, sourceDocument) for rootDocument in existingRoots):
                FreeCAD.closeDocument(documentName)
        self.openedDocumentNames.clear()

    def createCatalog(self):
        """Create a user-owned file; canceling Settings does not discard that file."""
        folderPath = Path(self.document.FileName).parent if self.document is not None and self.document.FileName else Path.home()
        selectedPath, selectedFilter = QtWidgets.QFileDialog.getSaveFileName(
            self, translate("Create Catalog"), str(folderPath / "Catalog.FCStd"), translate("FreeCAD documents (*.FCStd *.fcstd)")
        )
        if not selectedPath:
            return
        if not Path(selectedPath).suffix:
            selectedPath += ".FCStd"
        try:
            spreadsheet = catalog.createCatalog(FreeCAD, selectedPath)
            self.refreshDocuments(spreadsheet.Document.Name, spreadsheet.Name)
        except Exception as error:
            showError(error)
        finally:
            if self.document is not None:
                FreeCAD.setActiveDocument(self.document.Name)

    def upgradeSchema(self):
        try:
            sourceDocument = FreeCAD.listDocuments().get(self.documentCombo.currentData())
            spreadsheet = sourceDocument.getObject(self.sheetCombo.currentData()) if sourceDocument is not None else None
            if spreadsheet is None:
                raise ValueError("Select a spreadsheet first.")
            answer = QtWidgets.QMessageBox.question(
                self,
                translate("Upgrade Catalog"),
                translate("Add Category/stock columns and move legacy Type classifications into Category? Save the catalog normally afterward."),
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                QtWidgets.QMessageBox.No,
            )
            if answer == QtWidgets.QMessageBox.Yes:
                catalog.migrateCatalog(spreadsheet)
        except Exception as error:
            showError(error)

    def save(self):
        try:
            sourceDocument = FreeCAD.listDocuments().get(self.documentCombo.currentData())
            spreadsheet = sourceDocument.getObject(self.sheetCombo.currentData()) if sourceDocument is not None else None
            catalog.readCatalog(spreadsheet, allowEmpty=True)
            preferences.validateCatalogSelection(spreadsheet)
            if self.document is not None and (self.document.FileName or spreadsheet.Document is self.document):
                model.saveCatalogSpreadsheet(self.document, spreadsheet)
            preferences.saveCatalogSelection(FreeCAD, spreadsheet)
            self.savedSourceName = spreadsheet.Document.Name
        except Exception as error:
            showError(error)
            return
        self.accept()


class CatalogEntryDialog(QtWidgets.QDialog):
    """Edit one catalog row; Save modifies the spreadsheet, not the model assignment."""

    def __init__(self, spreadsheet, entry=None, parent=None, defaultType="Part"):
        super().__init__(parent or FreeCADGui.getMainWindow())
        self.spreadsheet = spreadsheet
        self.previousPartNumber = entry["PartNumber"] if entry is not None else None
        self.savedEntry = None
        self.setWindowTitle(translate("Change Part Details") if entry is not None else translate("Add Part"))
        self.resize(580, 360)
        layout = QtWidgets.QVBoxLayout(self)
        formLayout = QtWidgets.QFormLayout()
        self.fieldEditors = {}
        for columnName in catalog.COLUMNS:
            value = entry.get(columnName, "") if entry is not None else ""
            if columnName == "Type":
                fieldEditor = QtWidgets.QComboBox()
                for kind in catalog.CATALOG_TYPES:
                    fieldEditor.addItem(translate(kind), kind)
                if value and value not in catalog.CATALOG_TYPES:
                    fieldEditor.addItem(value, value)
                fieldEditor.setCurrentIndex(fieldEditor.findData(value or defaultType))
            elif columnName == "Description":
                fieldEditor = QtWidgets.QPlainTextEdit(value)
                fieldEditor.setMaximumHeight(100)
            else:
                fieldEditor = QtWidgets.QLineEdit(value)
                if columnName == "packageSize":
                    fieldEditor.setPlaceholderText("1")
                    fieldEditor.setToolTip(translate("Quantity in one purchased package, expressed in the catalog Unit; blank means 1"))
                elif columnName == "Price":
                    fieldEditor.setToolTip(translate("Part/Standard: price per package. Stock: price per catalog purchase Unit. Blank means unknown."))
            self.fieldEditors[columnName] = fieldEditor
            formLayout.addRow(translate(columnName), fieldEditor)
        layout.addLayout(formLayout)
        self.fieldEditors["Type"].currentTextChanged.connect(self.updateType)
        self.updateType()
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel)
        self.saveButton = buttons.button(QtWidgets.QDialogButtonBox.Save)
        self.saveButton.setEnabled(bool(self.fieldEditors["PartNumber"].text().strip()))
        self.fieldEditors["PartNumber"].textChanged.connect(lambda value: self.saveButton.setEnabled(bool(value.strip())))
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def updateType(self, value=""):
        isStock = self.fieldEditors["Type"].currentData() == "Stock"
        for name in catalog.LENGTH_COLUMNS:
            self.fieldEditors[name].setEnabled(isStock)
        self.fieldEditors["packageSize"].setEnabled(not isStock)

    def save(self):
        values = {columnName: (editor.currentData() if isinstance(editor, QtWidgets.QComboBox) else editor.toPlainText() if isinstance(editor, QtWidgets.QPlainTextEdit) else editor.text())
                  for columnName, editor in self.fieldEditors.items()}
        if values["Type"] == "Stock":
            try:
                lengths = catalog.stockDimensions(FreeCAD, values)
                if any(lengths[name] <= 0 for name in ("stockLength", "stockWidth", "stockHeight")):
                    raise ValueError("Stock length, width, and height must be positive.")
                if not values["Unit"].strip():
                    raise ValueError("Enter the Stock Unit, such as in, ft, mm, or m.")
            except Exception as error:
                showError(error)
                return
        if self.previousPartNumber is not None and values["PartNumber"].strip() != self.previousPartNumber:
            answer = QtWidgets.QMessageBox.question(
                self,
                translate("Change PartNumber"),
                translate("Change '{previousPartNumber}' to '{partNumber}'? Existing model assignments will not be updated.").format(
                    previousPartNumber=self.previousPartNumber,
                    partNumber=values["PartNumber"].strip(),
                ),
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No, QtWidgets.QMessageBox.No,
            )
            if answer != QtWidgets.QMessageBox.Yes:
                return
        try:
            self.savedEntry = catalog.writeEntry(self.spreadsheet, values, self.previousPartNumber)
        except Exception as error:
            showError(error)
            return
        self.accept()


class CopyPartDialog(QtWidgets.QDialog):
    """Copy one catalog row using only a new PartNumber, without changing its source."""

    def __init__(self, spreadsheet, sourceEntry, parent=None):
        super().__init__(parent or FreeCADGui.getMainWindow())
        self.spreadsheet = spreadsheet
        self.sourceEntry = dict(sourceEntry)
        self.savedEntry = None
        self.setWindowTitle(translate("Copy Part"))
        self.resize(440, 130)
        layout = QtWidgets.QVBoxLayout(self)
        formLayout = QtWidgets.QFormLayout()
        self.partNumberEdit = QtWidgets.QLineEdit()
        formLayout.addRow(translate("New PartNumber"), self.partNumberEdit)
        layout.addLayout(formLayout)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Cancel)
        self.addButton = buttons.addButton(translate("Add"), QtWidgets.QDialogButtonBox.AcceptRole)
        self.addButton.setIcon(QtGui.QIcon(commandIcon("catalogbom.svg")))
        self.addButton.setEnabled(False)
        self.partNumberEdit.textChanged.connect(lambda value: self.addButton.setEnabled(bool(value.strip())))
        buttons.accepted.connect(self.add)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def add(self):
        entry = dict(self.sourceEntry)
        entry["PartNumber"] = self.partNumberEdit.text().strip()
        try:
            self.savedEntry = catalog.writeEntry(self.spreadsheet, entry)
        except Exception as error:
            showError(error)
            return
        self.accept()


class CatalogTransferDialog(QtWidgets.QDialog):
    """Preview and explicitly select row changes before import/export."""

    def __init__(self, source, destination, changes, title, parent=None):
        super().__init__(parent or FreeCADGui.getMainWindow())
        self.source, self.destination, self.changes = source, destination, changes
        self.setWindowTitle(title)
        self.resize(850, 460)
        layout = QtWidgets.QVBoxLayout(self)
        self.table = QtWidgets.QTableWidget(len(changes), 4)
        self.table.setHorizontalHeaderLabels(tuple(translate(label) for label in ("Transfer", "PartNumber", "Action", "Destination -> Source")))
        self.table.horizontalHeader().setStretchLastSection(True)
        for row, change in enumerate(changes):
            check = QtWidgets.QTableWidgetItem()
            check.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsUserCheckable if change["status"] != "Unchanged" else QtCore.Qt.NoItemFlags)
            check.setCheckState(QtCore.Qt.Checked if change["status"] == "New" else QtCore.Qt.Unchecked)
            self.table.setItem(row, 0, check)
            details = "\n".join(
                f"{translate(name)}: {change['destination'][name] if change['destination'] else translate('(new)')} -> {change['source'][name]}"
                for name in change["fields"]
            )
            for column, value in enumerate((change["PartNumber"], translate(change["status"]), details), 1):
                item = QtWidgets.QTableWidgetItem(value)
                item.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable)
                self.table.setItem(row, column, item)
        layout.addWidget(self.table)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Cancel)
        buttons.addButton(translate("Transfer Selected"), QtWidgets.QDialogButtonBox.AcceptRole)
        buttons.accepted.connect(self.transfer)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def transfer(self):
        selected = [change for row, change in enumerate(self.changes) if self.table.item(row, 0).checkState() == QtCore.Qt.Checked]
        if not selected:
            return
        answer = QtWidgets.QMessageBox.question(
            self,
            translate("Confirm Catalog Transfer"),
            translate("Write {count} selected rows into {destination}? Existing selected rows will be updated. Save the destination document normally afterward.").format(
                count=len(selected),
                destination=f"{self.destination.Document.Label}/{self.destination.Label}",
            ),
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
            QtWidgets.QMessageBox.No,
        )
        if answer != QtWidgets.QMessageBox.Yes:
            return
        try:
            catalog.applyCatalogChanges(self.source, self.destination, selected)
        except Exception as error:
            showError(error)
            return
        self.accept()


class StoreLocalCatalogDialog(QtWidgets.QDialog):
    """Snapshot choices are separate from the document's current catalog source."""

    def __init__(self, document, parent=None):
        super().__init__(parent or FreeCADGui.getMainWindow())
        self.document = document
        self.setWindowTitle(translate("Store Local Catalog"))
        layout = QtWidgets.QVBoxLayout(self)
        self.redirectCheck = QtWidgets.QCheckBox(translate("Redirect this document to the local catalog"))
        self.redirectCheck.setChecked(True)
        self.redirectCheck.setToolTip(translate("Unchecked preserves the previously configured source and dependency; the file may still require the global catalog"))
        layout.addWidget(self.redirectCheck)
        try:
            usedNumbers = catalog.usedPartNumbers(self.document)
            local = catalog.localCatalog(self.document)
            localCount = len(catalog.readCatalog(local, allowEmpty=True)) if local is not None else 0
            layout.addWidget(QtWidgets.QLabel(translate("Used unique PartNumbers: {count}").format(count=len(usedNumbers))))
            layout.addWidget(QtWidgets.QLabel(translate("Current local catalog rows: {count}").format(count=localCount)))
        except Exception:
            layout.addWidget(QtWidgets.QLabel(translate("Used unique PartNumbers: unavailable")))
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Cancel)
        buttons.addButton(translate("Store"), QtWidgets.QDialogButtonBox.AcceptRole)
        buttons.accepted.connect(self.store)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def store(self):
        if catalog.localCatalog(self.document) is not None:
            answer = QtWidgets.QMessageBox.question(self, translate("Refresh Local Catalog"), translate("Replace the managed local snapshot? Existing local edits may be replaced."), QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No, QtWidgets.QMessageBox.No)
            if answer != QtWidgets.QMessageBox.Yes:
                return
        try:
            catalog.storeLocalCatalog(FreeCAD, self.document, redirect=self.redirectCheck.isChecked())
        except Exception as error:
            showError(error)
            return
        self.accept()


class CatalogDialog(QtWidgets.QDialog):
    """Shared assignment picker; only Apply writes PartNumber and PartQuantity."""

    def __init__(self, target, entries, spreadsheet=None, materialAssembly=None, placementDocument=None, placementParent=None, targets=None, catalogOnly=False, catalogDocument=None):
        super().__init__(FreeCADGui.getMainWindow())
        self.target = target
        self.assignmentTargets = list(targets) if targets is not None else [target]
        self.isBulk = len(self.assignmentTargets) > 1
        self.entries = entries
        self.spreadsheet = spreadsheet
        self.catalogChanged = False
        self.catalogOnly = catalogOnly
        self.catalogDocument = catalogDocument if catalogDocument is not None else placementDocument if placementDocument is not None else getattr(target, "Document", None)
        self.materialAssembly = materialAssembly
        self.placementDocument = placementDocument
        self.placementParent = placementParent
        self.isPlacement = placementDocument is not None
        self.isMaterial = not self.catalogOnly and not self.isPlacement and (materialAssembly is not None or model.assignmentKind(target) == "material")
        self.isAssembly = not self.catalogOnly and not self.isPlacement and materialAssembly is None and model.assignmentKind(target) == "assembly"
        if self.catalogOnly:
            self.setWindowTitle(translate("Catalog Browser"))
        elif self.isPlacement:
            self.setWindowTitle(translate("Place Stock"))
        elif materialAssembly is not None:
            self.setWindowTitle(translate("Add Material Line: {label}").format(label=target.Label))
        else:
            self.setWindowTitle(translate("Add/Change Part Number: {label}").format(label=target.Label))
        if self.isBulk:
            self.setWindowTitle(translate("Add/Change Part Number: {count} selected objects").format(count=len(self.assignmentTargets)))
        self.resize(1000, 600)
        layout = QtWidgets.QVBoxLayout(self)
        self.typeTabs = QtWidgets.QTabBar()
        for kind in catalog.CATALOG_TYPES:
            self.typeTabs.addTab(translate(kind))
        layout.addWidget(self.typeTabs)
        self.categoryCombo = QtWidgets.QComboBox()
        self.categoryCombo.addItem(translate("All categories"), "")
        categories = set()
        for entry in entries:
            components = entry.get("Category", "").split("/")
            categories.update("/".join(components[:index]) for index in range(1, len(components) + 1) if components[0])
        for categoryPath in sorted(categories):
            self.categoryCombo.addItem(categoryPath, categoryPath)
        layout.addWidget(self.categoryCombo)
        self.searchEdit = QtWidgets.QLineEdit()
        self.searchEdit.setPlaceholderText(translate("Search catalog"))
        self.searchEdit.setClearButtonEnabled(True)
        layout.addWidget(self.searchEdit)
        actionsLayout = QtWidgets.QHBoxLayout()
        self.addButton = QtWidgets.QPushButton(translate("Add Part"))
        self.addButton.setIcon(QtGui.QIcon(commandIcon("catalogbom.svg")))
        self.addButton.setToolTip(translate("Add a new catalog entry"))
        self.addButton.setEnabled(spreadsheet is not None)
        self.addButton.clicked.connect(self.addPart)
        self.copyButton = QtWidgets.QPushButton(translate("Copy Part"))
        self.copyButton.setIcon(QtGui.QIcon(commandIcon("catalogbom.svg")))
        self.copyButton.setToolTip(translate("Copy the selected catalog entry to a new PartNumber"))
        self.copyButton.setEnabled(False)
        self.copyButton.clicked.connect(self.copyPart)
        self.changeButton = QtWidgets.QPushButton(translate("Change Part Details"))
        self.changeButton.setIcon(QtGui.QIcon(commandIcon("catalogbom.svg")))
        self.changeButton.setToolTip(translate("Edit the selected catalog entry's details"))
        self.changeButton.setEnabled(False)
        self.changeButton.clicked.connect(self.changePart)
        self.deleteButton = QtWidgets.QPushButton(translate("Delete"))
        self.deleteButton.setIcon(QtGui.QIcon(commandIcon("catalogbom.svg")))
        self.deleteButton.setToolTip(translate("Delete the selected catalog entry after confirmation"))
        self.deleteButton.setEnabled(False)
        self.deleteButton.clicked.connect(self.deletePart)
        for actionButton in (self.addButton, self.copyButton, self.changeButton, self.deleteButton):
            actionsLayout.addWidget(actionButton)
        if self.catalogOnly:
            self.catalogMenuButton = QtWidgets.QToolButton()
            self.catalogMenuButton.setText(translate("Catalogs"))
            self.catalogMenuButton.setIcon(QtGui.QIcon(commandIcon("catalogbom.svg")))
            self.catalogMenuButton.setPopupMode(QtWidgets.QToolButton.InstantPopup)
            self.catalogMenuButton.setToolTip(translate("Manage global/local sources and import/export row changes"))
            menu = QtWidgets.QMenu(self.catalogMenuButton)
            menu.addAction(translate("Open Global Catalog"), lambda: self.openCatalogView(False))
            localAvailable = self.catalogDocument is not None and catalog.localCatalog(self.catalogDocument) is not None
            localAction = menu.addAction(translate("Open Local Copy"), lambda: self.openCatalogView(True))
            localAction.setEnabled(localAvailable)
            menu.addSeparator()
            for text, callback in ((translate("Import Global Changes into Local"), lambda: self.transferCatalog(True)),
                                   (translate("Export Local Changes to Global"), lambda: self.transferCatalog(False)),
                                   (translate("Use Local for This Document"), lambda: self.useCatalog(True)),
                                   (translate("Use Global for This Document"), lambda: self.useCatalog(False))):
                action = menu.addAction(text, callback)
                action.setEnabled(localAvailable)
            self.catalogMenuButton.setMenu(menu)
            actionsLayout.addWidget(self.catalogMenuButton)
            self.updateCatalogTitle()
        actionsLayout.addStretch(1)
        layout.addLayout(actionsLayout)
        self.sourceModel = QtGui.QStandardItemModel(self)
        self.sourceModel.setHorizontalHeaderLabels([translate(columnName) for columnName in catalog.COLUMNS])
        for entry in entries:
            items = [QtGui.QStandardItem(entry.get(columnName, "")) for columnName in catalog.COLUMNS]
            for item in items:
                item.setEditable(False)
            self.sourceModel.appendRow(items)
        self.proxyModel = CatalogFilter(self)
        self.proxyModel.setSourceModel(self.sourceModel)
        self.typeTabs.currentChanged.connect(self.changeTypeTab)
        self.categoryCombo.currentIndexChanged.connect(self.changeCategory)
        self.searchEdit.textChanged.connect(self.proxyModel.setSearch)
        filtersLayout = QtWidgets.QHBoxLayout()
        self.filterEdits = []
        for columnIndex, columnName in enumerate(catalog.COLUMNS):
            filterEdit = QtWidgets.QLineEdit()
            filterEdit.setPlaceholderText(translate(columnName))
            filterEdit.setToolTip(translate("Filter {columnName}").format(columnName=translate(columnName)))
            filterEdit.setClearButtonEnabled(True)
            filterEdit.textChanged.connect(
                lambda filterText, columnIndex=columnIndex: self.proxyModel.setColumnFilter(columnIndex, filterText)
            )
            filtersLayout.addWidget(filterEdit)
            self.filterEdits.append(filterEdit)
        layout.addLayout(filtersLayout)
        self.table = QtWidgets.QTableView()
        self.table.setModel(self.proxyModel)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.table.setSortingEnabled(True)
        self.table.sortByColumn(0, QtCore.Qt.AscendingOrder)
        self.table.verticalHeader().hide()
        for columnIndex, columnWidth in enumerate((130, 110, 120, 120, 280, 150, 80)):
            self.table.setColumnWidth(columnIndex, columnWidth)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table, 1)
        controlsLayout = QtWidgets.QHBoxLayout()
        quantityLabel = QtWidgets.QLabel(translate("Quantity"))
        quantityLabel.setVisible(not self.catalogOnly)
        controlsLayout.addWidget(quantityLabel)
        self.quantityEdit = QtWidgets.QDoubleSpinBox()
        self.quantityEdit.setDecimals(6)
        self.quantityEdit.setRange(0.000001, model.MAX_QUANTITY)
        existingQuantity = getattr(target, "PartQuantity", 1)
        initialQuantity = existingQuantity if isinstance(existingQuantity, (int, float)) and 0 < existingQuantity <= model.MAX_QUANTITY else 1
        self.quantityEdit.setValue(initialQuantity if materialAssembly is None and not self.isPlacement else 1)
        self.quantityEdit.setEnabled(not self.isPlacement)
        self.quantityEdit.setVisible(not self.catalogOnly)
        controlsLayout.addWidget(self.quantityEdit)
        self.setBulkQuantity = QtWidgets.QCheckBox(translate("Set quantity on all selected"))
        self.setBulkQuantity.setVisible(self.isBulk)
        self.setBulkQuantity.toggled.connect(lambda checked: self.quantityEdit.setEnabled(checked))
        if self.isBulk:
            self.quantityEdit.setEnabled(False)
        controlsLayout.addWidget(self.setBulkQuantity)
        self.unitLabel = QtWidgets.QLabel()
        self.unitLabel.setVisible(not self.catalogOnly)
        self.unitLabel.setTextFormat(QtCore.Qt.PlainText)
        controlsLayout.addWidget(self.unitLabel)
        controlsLayout.addStretch(1)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Apply | QtWidgets.QDialogButtonBox.Cancel)
        self.applyButton = buttons.button(QtWidgets.QDialogButtonBox.Apply)
        if self.catalogOnly:
            self.applyButton.setVisible(False)
            buttons.button(QtWidgets.QDialogButtonBox.Cancel).setText(translate("Close"))
            self.saveCatalogButton = buttons.addButton(translate("Save Catalog"), QtWidgets.QDialogButtonBox.ActionRole)
            self.saveCatalogButton.setIcon(self.style().standardIcon(QtWidgets.QStyle.SP_DialogSaveButton))
            self.saveCatalogButton.clicked.connect(self.saveCatalogFile)
        if self.isPlacement:
            self.applyButton.setText(translate("Place"))
        self.applyButton.setEnabled(False)
        self.applyButton.clicked.connect(self.apply)
        buttons.rejected.connect(self.reject)
        controlsLayout.addWidget(buttons)
        layout.addLayout(controlsLayout)
        self.table.selectionModel().selectionChanged.connect(self.updateApply)
        if self.isPlacement:
            self.typeTabs.setCurrentIndex(2)
            self.typeTabs.setTabEnabled(0, False)
            self.typeTabs.setTabEnabled(1, False)
        currentPartNumber = getattr(target, "PartNumber", "") if materialAssembly is None and not self.isPlacement else ""
        currentEntry = next((entry for entry in entries if entry["PartNumber"] == currentPartNumber), None)
        if currentEntry is not None:
            self.typeTabs.setCurrentIndex(catalog.CATALOG_TYPES.index(catalog.entryType(currentEntry)))
        for rowIndex in range(self.proxyModel.rowCount()):
            if self.proxyModel.data(self.proxyModel.index(rowIndex, 0)) == currentPartNumber:
                self.table.selectRow(rowIndex)
                break

    def updateCatalogTitle(self):
        if self.spreadsheet is not None:
            self.setWindowTitle(translate("Catalog Browser - {document}/{spreadsheet}").format(
                document=self.spreadsheet.Document.Label,
                spreadsheet=self.spreadsheet.Label,
            ))

    def openCatalogView(self, useLocal):
        try:
            spreadsheet = catalog.localCatalog(self.catalogDocument) if useLocal and self.catalogDocument is not None else catalog.openCatalog(FreeCAD)
            if spreadsheet is None:
                raise ValueError("Store a local catalog first.")
            self.spreadsheet = spreadsheet
            self.reloadEntries(clearFilters=True)
            self.updateCatalogTitle()
        except Exception as error:
            showError(error)

    def useCatalog(self, useLocal):
        try:
            if self.catalogDocument is None:
                raise ValueError("Open a model document first.")
            self.spreadsheet = catalog.selectCatalogSource(FreeCAD, self.catalogDocument, useLocal)
            self.reloadEntries(clearFilters=True)
            self.updateCatalogTitle()
        except Exception as error:
            showError(error)

    def transferCatalog(self, importToLocal):
        try:
            if self.catalogDocument is None:
                raise ValueError("Open a model with a local catalog first.")
            local = catalog.localCatalog(self.catalogDocument)
            if local is None:
                raise ValueError("Store a local catalog first.")
            globalSheet = catalog.openCatalog(FreeCAD)
            source, destination = (globalSheet, local) if importToLocal else (local, globalSheet)
            changes = catalog.catalogChanges(source, destination)
            if importToLocal:
                relevant = catalog.usedPartNumbers(self.catalogDocument) | {entry["PartNumber"] for entry in catalog.readCatalog(local, allowEmpty=True)}
                changes = [change for change in changes if change["PartNumber"] in relevant]
            title = translate("Import Global into Local") if importToLocal else translate("Export Local to Global")
            dialog = CatalogTransferDialog(source, destination, changes, title, self)
            if dialog.exec() == QtWidgets.QDialog.Accepted:
                self.catalogChanged = True
                self.reloadEntries()
        except Exception as error:
            showError(error)

    def changeTypeTab(self, index):
        self.proxyModel.typeFilter = catalog.CATALOG_TYPES[index]
        self.proxyModel.invalidate()

    def changeCategory(self, index):
        self.proxyModel.categoryFilter = self.categoryCombo.currentData() or ""
        self.proxyModel.invalidate()

    def updateApply(self, selected, deselected):
        hasSelection = bool(self.table.selectionModel().selectedRows())
        selectedRows = self.table.selectionModel().selectedRows()
        unit = str(self.proxyModel.data(self.proxyModel.index(selectedRows[0].row(), 6)) or "") if selectedRows else ""
        self.unitLabel.setText(unit if self.isMaterial else "")
        if self.isMaterial:
            isCount = unit.strip().casefold() in ("pcs", "pc", "piece", "pieces", "ea", "each")
            self.quantityEdit.setDecimals(0 if isCount else 6)
            self.quantityEdit.setMinimum(1 if isCount else 0.000001)
        self.applyButton.setEnabled(not self.catalogOnly and hasSelection and (not self.isMaterial or bool(unit.strip())))
        self.copyButton.setEnabled(hasSelection and self.spreadsheet is not None)
        self.changeButton.setEnabled(hasSelection and self.spreadsheet is not None)
        self.deleteButton.setEnabled(hasSelection and self.spreadsheet is not None)

    def selectedPartNumber(self):
        selectedRows = self.table.selectionModel().selectedRows()
        return self.proxyModel.data(self.proxyModel.index(selectedRows[0].row(), 0)) if selectedRows else None

    def reloadEntries(self, selectedPartNumber=None, clearFilters=False):
        """Refresh shared catalog data after a committed row edit."""
        self.entries[:] = catalog.readCatalog(self.spreadsheet, allowEmpty=True)
        previousCategory = self.categoryCombo.currentData()
        self.categoryCombo.blockSignals(True)
        self.categoryCombo.clear()
        self.categoryCombo.addItem(translate("All categories"), "")
        categories = set()
        for entry in self.entries:
            components = entry.get("Category", "").split("/")
            categories.update("/".join(components[:index]) for index in range(1, len(components) + 1) if components[0])
        for categoryPath in sorted(categories):
            self.categoryCombo.addItem(categoryPath, categoryPath)
        self.categoryCombo.setCurrentIndex(max(0, self.categoryCombo.findData(previousCategory)))
        self.categoryCombo.blockSignals(False)
        self.changeCategory(0)
        self.sourceModel.removeRows(0, self.sourceModel.rowCount())
        for entry in self.entries:
            items = [QtGui.QStandardItem(entry.get(columnName, "")) for columnName in catalog.COLUMNS]
            for item in items:
                item.setEditable(False)
            self.sourceModel.appendRow(items)
        if clearFilters:
            self.categoryCombo.setCurrentIndex(0)
            self.searchEdit.clear()
            for filterEdit in self.filterEdits:
                filterEdit.clear()
        selectedEntry = next((entry for entry in self.entries if entry["PartNumber"] == selectedPartNumber), None)
        if selectedEntry is not None:
            self.typeTabs.setCurrentIndex(catalog.CATALOG_TYPES.index(catalog.entryType(selectedEntry)))
        for rowIndex in range(self.proxyModel.rowCount()):
            if self.proxyModel.data(self.proxyModel.index(rowIndex, 0)) == selectedPartNumber:
                self.table.selectRow(rowIndex)
                break
        self.updateApply(None, None)

    def addPart(self):
        editorDialog = CatalogEntryDialog(self.spreadsheet, parent=self, defaultType=catalog.CATALOG_TYPES[self.typeTabs.currentIndex()])
        if editorDialog.exec() == QtWidgets.QDialog.Accepted:
            self.catalogChanged = True
            self.reloadEntries(editorDialog.savedEntry["PartNumber"], clearFilters=True)

    def copyPart(self):
        partNumber = self.selectedPartNumber()
        if partNumber is None:
            return
        try:
            sourceEntry = catalog.findEntry(catalog.readCatalog(self.spreadsheet, allowEmpty=True), partNumber)
            copyDialog = CopyPartDialog(self.spreadsheet, sourceEntry, parent=self)
            if copyDialog.exec() == QtWidgets.QDialog.Accepted:
                self.catalogChanged = True
                self.reloadEntries(copyDialog.savedEntry["PartNumber"], clearFilters=True)
                self.changePart()
        except Exception as error:
            showError(error)

    def changePart(self):
        partNumber = self.selectedPartNumber()
        if partNumber is None:
            return
        try:
            entry = catalog.findEntry(catalog.readCatalog(self.spreadsheet, allowEmpty=True), partNumber)
            editorDialog = CatalogEntryDialog(self.spreadsheet, entry, parent=self)
            if editorDialog.exec() == QtWidgets.QDialog.Accepted:
                self.catalogChanged = True
                self.reloadEntries(editorDialog.savedEntry["PartNumber"], clearFilters=True)
        except Exception as error:
            showError(error)

    def deletePart(self):
        partNumber = self.selectedPartNumber()
        if partNumber is None:
            return
        answer = QtWidgets.QMessageBox.question(
            self,
            translate("Delete Catalog Part"),
            translate("Delete '{partNumber}' from the catalog? Existing model PartNumber assignments will not be updated.").format(partNumber=partNumber),
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No, QtWidgets.QMessageBox.No,
        )
        if answer != QtWidgets.QMessageBox.Yes:
            return
        try:
            catalog.deleteEntry(self.spreadsheet, partNumber)
            self.catalogChanged = True
            self.reloadEntries()
        except Exception as error:
            showError(error)

    def saveCatalogFile(self):
        """Explicitly save the catalog document without closing its management browser."""
        try:
            if self.spreadsheet is None or not self.spreadsheet.Document.FileName:
                raise ValueError("The catalog needs a saved filename. Configure it in Settings first.")
            catalog.readCatalog(self.spreadsheet, allowEmpty=True)
            self.spreadsheet.Document.save()
        except Exception as error:
            showError(error)

    def apply(self):
        if self.catalogOnly:
            return
        selectedRows = self.table.selectionModel().selectedRows()
        if not selectedRows:
            return
        partNumber = self.proxyModel.data(self.proxyModel.index(selectedRows[0].row(), 0))
        try:
            if self.spreadsheet is not None:
                entries = catalog.readCatalog(self.spreadsheet, allowEmpty=True)
            else:
                entries = self.entries
            entry = catalog.findEntry(entries, partNumber)
            if self.isPlacement:
                dialog = StockPlacementDialog(
                    self.placementDocument,
                    entry,
                    self.placementParent,
                    self,
                    catalogSpreadsheet=self.spreadsheet,
                )
                if dialog.exec() != QtWidgets.QDialog.Accepted:
                    return
            elif self.materialAssembly is not None:
                model.addMaterialLine(
                    self.materialAssembly,
                    entry,
                    self.quantityEdit.value(),
                    catalogSpreadsheet=self.spreadsheet,
                )
            elif self.isBulk:
                quantity = self.quantityEdit.value() if self.setBulkQuantity.isChecked() else None
                model.assignPartNumbers(
                    self.assignmentTargets,
                    partNumber,
                    quantity,
                    entry["Unit"],
                    catalogSpreadsheet=self.spreadsheet,
                )
            else:
                model.assignPartNumber(
                    self.target,
                    partNumber,
                    self.quantityEdit.value(),
                    entry["Unit"],
                    catalogSpreadsheet=self.spreadsheet,
                )
        except Exception as error:
            showError(error)
            return
        self.accept()


class StockPlacementDialog(QtWidgets.QDialog):
    """Prompt for finished board/panel size while retaining catalog thickness/radius."""

    def __init__(self, document, entry, assembly=None, parent=None, catalogSpreadsheet=None):
        super().__init__(parent or FreeCADGui.getMainWindow())
        self.document, self.entry, self.assembly = document, dict(entry), assembly
        self.catalogSpreadsheet = catalogSpreadsheet
        self.placedPart = None
        spec = catalog.stockDimensions(FreeCAD, entry)
        self.setWindowTitle(translate("Place Stock - {partNumber}").format(partNumber=entry["PartNumber"]))
        layout = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()
        self.modeCombo = QtWidgets.QComboBox()
        self.modeCombo.addItems((translate("Board"), translate("Panel")))
        self.lengthEdit = QtWidgets.QLineEdit(f"{spec['stockLength']:.12g} mm")
        self.widthEdit = QtWidgets.QLineEdit(f"{spec['stockWidth']:.12g} mm")
        self.widthEdit.setEnabled(False)
        self.modeCombo.currentIndexChanged.connect(lambda index: self.widthEdit.setEnabled(index == 1))
        for editor in (self.lengthEdit, self.widthEdit):
            editor.setToolTip(translate("Enter a length with units; bare numbers use the catalog Stock Unit"))
        form.addRow(translate("Mode"), self.modeCombo)
        form.addRow(translate("Length"), self.lengthEdit)
        form.addRow(translate("Width"), self.widthEdit)
        form.addRow(translate("Thickness"), QtWidgets.QLabel(f"{spec['stockHeight']:.12g} mm"))
        form.addRow(translate("Edge radius"), QtWidgets.QLabel(f"{spec['stockRadius']:.12g} mm"))
        layout.addLayout(form)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Cancel)
        buttons.addButton(translate("Place"), QtWidgets.QDialogButtonBox.AcceptRole)
        buttons.accepted.connect(self.place)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def place(self):
        try:
            finished = dict(self.entry)
            finished["stockLength"] = self.lengthEdit.text()
            if self.modeCombo.currentIndex() == 1:
                finished["stockWidth"] = self.widthEdit.text()
            sizes = catalog.stockDimensions(FreeCAD, finished)
            self.placedPart = placement.placeStock(
                FreeCAD,
                self.document,
                self.entry,
                sizes["stockLength"],
                sizes["stockWidth"],
                self.assembly,
                catalogSpreadsheet=self.catalogSpreadsheet,
            )
            if FreeCAD.GuiUp and FreeCADGui.activeDocument() is not None:
                FreeCADGui.activeDocument().activeView().fitAll()
        except Exception as error:
            showError(error)
            return
        self.accept()


class LookupDialog(QtWidgets.QDialog):
    """Read-only catalog details for one assigned object, with an assignment editor."""

    def __init__(self, target, entries, spreadsheet=None):
        super().__init__(FreeCADGui.getMainWindow())
        self.target = target
        self.entries = entries
        self.spreadsheet = spreadsheet
        self.setWindowTitle(translate("Lookup PartNumber: {label}").format(label=target.Label))
        self.resize(620, 380)
        layout = QtWidgets.QVBoxLayout(self)
        scrollArea = QtWidgets.QScrollArea()
        scrollArea.setWidgetResizable(True)
        detailsWidget = QtWidgets.QWidget()
        detailsLayout = QtWidgets.QFormLayout(detailsWidget)
        detailsLayout.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        self.valueLabels = {}
        for columnName in catalog.COLUMNS:
            valueLabel = QtWidgets.QLabel()
            valueLabel.setTextFormat(QtCore.Qt.PlainText)
            valueLabel.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
            valueLabel.setWordWrap(True)
            detailsLayout.addRow(translate(columnName), valueLabel)
            self.valueLabels[columnName] = valueLabel
        scrollArea.setWidget(detailsWidget)
        layout.addWidget(scrollArea, 1)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close)
        self.editButton = buttons.addButton(translate("Edit"), QtWidgets.QDialogButtonBox.ActionRole)
        self.editButton.setIcon(QtGui.QIcon(commandIcon("catalogbom.svg")))
        self.editButton.setToolTip(translate("Change this object's catalog assignment"))
        self.editButton.clicked.connect(self.edit)
        buttons.rejected.connect(self.reject)
        self.manageButton = buttons.addButton(translate("Manage Catalogs"), QtWidgets.QDialogButtonBox.ActionRole)
        self.manageButton.setIcon(QtGui.QIcon(commandIcon("catalogbom.svg")))
        self.manageButton.clicked.connect(self.manageCatalogs)
        layout.addWidget(buttons)
        self.refresh()

    def refresh(self):
        entry = catalog.findEntry(self.entries, getattr(self.target, "PartNumber", ""))
        for columnName, valueLabel in self.valueLabels.items():
            valueLabel.setText(entry.get(columnName, ""))

    def manageCatalogs(self):
        try:
            manager = CatalogDialog(None, list(self.entries), spreadsheet=self.spreadsheet, catalogOnly=True, catalogDocument=self.target.Document)
            manager.exec()
            self.spreadsheet, entries = catalog.resolveCatalog(FreeCAD, self.target.Document)
            self.entries[:] = entries
            self.refresh()
        except Exception as error:
            for valueLabel in self.valueLabels.values():
                valueLabel.clear()
            self.valueLabels["PartNumber"].setText(getattr(self.target, "PartNumber", ""))
            showError(error)

    def edit(self):
        """Reuse the assignment picker and refresh details only after an accepted edit."""
        try:
            model.validateProperties(self.target)
            editorDialog = CatalogDialog(self.target, self.entries, spreadsheet=self.spreadsheet)
            result = editorDialog.exec()
            if result == QtWidgets.QDialog.Accepted or editorDialog.catalogChanged:
                try:
                    self.refresh()
                except ValueError:
                    for valueLabel in self.valueLabels.values():
                        valueLabel.clear()
                    self.valueLabels["PartNumber"].setText(getattr(self.target, "PartNumber", ""))
                    raise
        except Exception as error:
            showError(error)


class SettingsCommand:
    """Edit the user-wide catalog preference, even without an active model."""

    def GetResources(self):
        return {"MenuText": translate("Settings"), "ToolTip": translate("Choose the global Catalog BOM spreadsheet"),
                "Pixmap": "settings.svg", "CmdType": "NoTransaction"}

    def IsActive(self):
        return True

    def Activated(self):
        try:
            SettingsDialog(FreeCAD.ActiveDocument).exec()
        except Exception as error:
            showError(error)


class AddPartNumberCommand:
    """Validate a model selection before opening the shared assignment picker."""

    def GetResources(self):
        return {"MenuText": translate("Add PartNumber"), "ToolTip": translate("Assign a catalog part number to a part, assembly, or material line"),
                "Pixmap": "catalogbom.svg", "CmdType": "AlterDoc"}

    def IsActive(self):
        return FreeCAD.ActiveDocument is not None

    def Activated(self):
        try:
            targets = selectedAssignmentTargets()
            target = targets[0]
            spreadsheet, entries = catalog.resolveCatalog(FreeCAD, target.Document)
            CatalogDialog(target, entries, spreadsheet=spreadsheet, targets=targets).exec()
        except Exception as error:
            showError(error)


class LookupPartNumberCommand:
    """Show catalog details without requiring editable assignment properties."""

    def GetResources(self):
        return {"MenuText": translate("Lookup PartNumber"), "ToolTip": translate("Show catalog information for the selected object's part number"),
                "Pixmap": "lookup.svg", "CmdType": "NoTransaction"}

    def IsActive(self):
        return FreeCAD.ActiveDocument is not None

    def Activated(self):
        try:
            target = selectedTarget()
            model.assignmentKind(target)
            if "PartNumber" not in target.PropertiesList:
                raise ValueError("The selected object has no assigned PartNumber. Use Add PartNumber first.")
            if target.getTypeIdOfProperty("PartNumber") != "App::PropertyString":
                raise ValueError("PartNumber has an incompatible existing property type.")
            if not target.PartNumber.strip():
                raise ValueError("The selected object has no assigned PartNumber. Use Add PartNumber first.")
            spreadsheet, entries = catalog.resolveCatalog(FreeCAD, target.Document)
            catalog.findEntry(entries, target.PartNumber)
            LookupDialog(target, entries, spreadsheet=spreadsheet).exec()
        except Exception as error:
            showError(error)


class LoadDimensionsCommand:
    """Bind source part dimensions to its nested Body, without requiring a catalog."""

    def GetResources(self):
        return {"MenuText": translate("Load Dimensions"), "ToolTip": translate("Load live Length, Width, and Height from the part's nested Body"),
                "Pixmap": "dimensions.svg", "CmdType": "AlterDoc"}

    def IsActive(self):
        return FreeCAD.ActiveDocument is not None

    def Activated(self):
        try:
            dimensions.loadDimensions(selectedTarget())
        except Exception as error:
            showError(error)


class AddMaterialLineCommand:
    """Add one bulk-material row under an assembly without creating geometry."""

    def GetResources(self):
        return {"MenuText": translate("Add Material Line"), "ToolTip": translate("Add a catalog material and usage quantity to the selected assembly"),
                "Pixmap": "catalogbom.svg", "CmdType": "AlterDoc"}

    def IsActive(self):
        return FreeCAD.ActiveDocument is not None

    def Activated(self):
        try:
            assembly = selectedTarget()
            if assembly.isDerivedFrom("App::Link") or model.classifyTarget(assembly) != "assembly":
                raise ValueError("Select the source assembly container to add a material line.")
            spreadsheet, entries = catalog.resolveCatalog(FreeCAD, assembly.Document)
            CatalogDialog(assembly, entries, spreadsheet=spreadsheet, materialAssembly=assembly).exec()
        except Exception as error:
            showError(error)


class BOMDialog(QtWidgets.QDialog):
    """Create/regenerate native spreadsheets using global profiles and report snapshots."""

    def __init__(self, root, report=None):
        super().__init__(FreeCADGui.getMainWindow())
        import json

        self.root = root
        self.report = report
        self.setWindowTitle(translate("Generate Catalog BOM"))
        layout = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()
        self.profileCombo = QtWidgets.QComboBox()
        self.profileCombo.setEditable(True)
        self.profileCombo.setToolTip(translate("Choose a saved profile or type a new name. Stores report type, end trim, and assembly inclusion."))
        self.profiles = preferences.getBOMProfiles(FreeCAD)
        self.profileCombo.addItems(list(self.profiles))
        self.reportCombo = QtWidgets.QComboBox()
        for reportType in bom.REPORT_TYPES:
            self.reportCombo.addItem(translate(reportType), reportType)
        self.trimEdit = QtWidgets.QDoubleSpinBox()
        self.trimEdit.setRange(0, 1000000)
        self.trimEdit.setDecimals(4)
        self.trimEdit.setSuffix(" mm")
        self.includeAssemblies = QtWidgets.QCheckBox(translate("Include assembly PartNumber assignments"))
        self.includeAssemblies.setToolTip(translate("Including both parent assignments and child materials can double-count purchases"))
        form.addRow(translate("Profile"), self.profileCombo)
        form.addRow(translate("Report"), self.reportCombo)
        form.addRow(translate("Trim at each stock end"), self.trimEdit)
        form.addRow(self.includeAssemblies)
        layout.addLayout(form)
        self.profileCombo.currentTextChanged.connect(self.loadProfile)
        self.loadProfile(self.profileCombo.currentText())
        if report is not None:
            settings = json.loads(report.ReportSettings)
            reportType = bom.reportName(report.ReportType)
            self.reportCombo.setCurrentIndex(self.reportCombo.findData(reportType))
            self.trimEdit.setValue(settings.get("endTrim", 0))
            self.includeAssemblies.setChecked(settings.get("includeAssemblies", False))
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Cancel)
        self.saveProfileButton = buttons.addButton(translate("Save Profile"), QtWidgets.QDialogButtonBox.ActionRole)
        self.saveProfileButton.setIcon(QtGui.QIcon(commandIcon("catalogbom.svg")))
        self.saveProfileButton.clicked.connect(self.saveProfile)
        buttons.addButton(translate("Generate"), QtWidgets.QDialogButtonBox.AcceptRole)
        buttons.accepted.connect(self.generate)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def loadProfile(self, name):
        if name not in self.profiles:
            return
        settings = self.profiles.get(name, {})
        reportType = bom.reportName(settings.get("reportType", "Purchase List"))
        self.reportCombo.setCurrentIndex(self.reportCombo.findData(reportType))
        self.trimEdit.setValue(settings.get("endTrim", 0))
        self.includeAssemblies.setChecked(settings.get("includeAssemblies", False))

    def saveProfile(self):
        try:
            settings = {"reportType": self.reportCombo.currentData(), "endTrim": self.trimEdit.value(), "includeAssemblies": self.includeAssemblies.isChecked()}
            preferences.saveBOMProfile(FreeCAD, self.profileCombo.currentText(), settings)
            self.profiles = preferences.getBOMProfiles(FreeCAD)
            name = self.profileCombo.currentText().strip()
            if self.profileCombo.findText(name) < 0:
                self.profileCombo.addItem(name)
            self.profileCombo.setCurrentText(name)
        except Exception as error:
            showError(error)

    def generate(self):
        try:
            settings = {"reportType": self.reportCombo.currentData(), "endTrim": self.trimEdit.value(), "includeAssemblies": self.includeAssemblies.isChecked()}
            if not self.profileCombo.currentText().strip():
                raise ValueError("Enter a profile name.")
            self.report = bom.generateReport(FreeCAD, self.root, settings["reportType"], settings["endTrim"], settings["includeAssemblies"], self.report)
            preferences.saveBOMProfile(FreeCAD, self.profileCombo.currentText(), settings)
        except Exception as error:
            showError(error)
            return
        self.accept()


class GenerateBOMCommand:
    def GetResources(self):
        return {"MenuText": translate("Generate BOM"), "ToolTip": translate("Generate or refresh Parts List, Purchase List, and cut-plan reports"), "Pixmap": "catalogbom.svg", "CmdType": "AlterDoc"}

    def IsActive(self):
        return FreeCAD.ActiveDocument is not None

    def Activated(self):
        try:
            selection = FreeCADGui.Selection.getSelectionEx()
            if len(selection) != 1 or selection[0].SubElementNames:
                raise ValueError("Select one assembly/part scope or an existing Catalog BOM report.")
            target = selection[0].Object
            if target.Document is not FreeCAD.ActiveDocument:
                raise ValueError("Select a BOM scope in the active document.")
            if "CatalogBOMReport" in target.PropertiesList and target.CatalogBOMReport:
                root = target.Document.getObject(target.ScopeName)
                if root is None:
                    raise ValueError("The saved BOM scope no longer exists.")
                BOMDialog(root, target).exec()
            else:
                model.assignmentKind(target)
                BOMDialog(target).exec()
        except Exception as error:
            showError(error)


class PlaceStockCommand:
    def GetResources(self):
        return {"MenuText": translate("Place Stock"), "ToolTip": translate("Place a board or panel from catalog Stock geometry"), "Pixmap": "dimensions.svg", "CmdType": "AlterDoc"}

    def IsActive(self):
        return FreeCAD.ActiveDocument is not None

    def Activated(self):
        try:
            document = FreeCAD.ActiveDocument
            if document is None:
                raise ValueError("Open a document before placing stock.")
            spreadsheet, entries = catalog.resolveCatalog(FreeCAD, document)
            CatalogDialog(document, entries, spreadsheet=spreadsheet, placementDocument=document).exec()
        except Exception as error:
            showError(error)


class OpenCatalogCommand:
    """Manage catalog rows independently of any selected model or assignment."""

    def GetResources(self):
        return {"MenuText": translate("Open Catalog"), "ToolTip": translate("Browse and edit the global catalog without assigning a part number"), "Pixmap": "catalogbom.svg", "CmdType": "NoTransaction"}

    def IsActive(self):
        return True

    def Activated(self):
        try:
            document = FreeCAD.ActiveDocument
            spreadsheet = catalog.activeLocalCatalog(document) if document is not None else None
            if spreadsheet is None:
                spreadsheet = catalog.openCatalog(FreeCAD)
            CatalogDialog(None, catalog.readCatalog(spreadsheet, allowEmpty=True), spreadsheet=spreadsheet, catalogOnly=True, catalogDocument=document).exec()
        except Exception as error:
            showError(error)


class StoreLocalCatalogCommand:
    """Store evaluated used rows locally and replace the workbench catalog dependency."""

    def GetResources(self):
        return {"MenuText": translate("Store Local Catalog"), "ToolTip": translate("Embed only used catalog entries in the active model for sharing"), "Pixmap": "catalogbom.svg", "CmdType": "AlterDoc"}

    def IsActive(self):
        return FreeCAD.ActiveDocument is not None

    def Activated(self):
        try:
            document = FreeCAD.ActiveDocument
            if document is None:
                raise ValueError("Open a model document first.")
            StoreLocalCatalogDialog(document).exec()
        except Exception as error:
            showError(error)


def registerCommands():
    """Register stable command identifiers when the workbench is initialized."""
    FreeCADGui.addCommand(COMMAND_NAMES[0], SettingsCommand())
    FreeCADGui.addCommand(COMMAND_NAMES[1], AddPartNumberCommand())
    FreeCADGui.addCommand(COMMAND_NAMES[2], LookupPartNumberCommand())
    FreeCADGui.addCommand(COMMAND_NAMES[3], AddMaterialLineCommand())
    FreeCADGui.addCommand(COMMAND_NAMES[4], PlaceStockCommand())
    FreeCADGui.addCommand(COMMAND_NAMES[5], GenerateBOMCommand())
    FreeCADGui.addCommand(COMMAND_NAMES[6], OpenCatalogCommand())
    FreeCADGui.addCommand(COMMAND_NAMES[7], StoreLocalCatalogCommand())
    return list(COMMAND_NAMES)