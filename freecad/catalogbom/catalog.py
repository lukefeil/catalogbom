"""Read catalog rows and perform explicit, undoable spreadsheet entry edits."""

import re
import math
from pathlib import Path
from decimal import Decimal, InvalidOperation

from . import model, preferences
from .errors import CatalogBOMError


BASE_COLUMNS = ("PartNumber", "Type", "Make", "Model", "Description", "NominalDimensions", "Unit")
LENGTH_COLUMNS = ("stockLength", "stockWidth", "stockHeight", "toolingTakeoff", "stockRadius")
COLUMNS = BASE_COLUMNS + ("Category",) + LENGTH_COLUMNS + ("packageSize", "Price")
CATALOG_TYPES = ("Part", "Standard", "Stock")


def entryType(entry):
    """Legacy descriptive types remain readable as Part until explicitly migrated."""
    return next((value for value in CATALOG_TYPES if value.casefold() == entry.get("Type", "").casefold()), "Part")


def packageSize(entry):
    """Quantity in one package, in the catalog Unit; legacy empty values mean one."""
    try:
        value = Decimal(str(entry.get("packageSize", "") or "1").strip())
    except InvalidOperation as error:
        raise ValueError("Package size must be a positive number in the item's Unit.") from error
    if not value.is_finite() or value <= 0 or not math.isfinite(float(value)) or float(value) <= 0:
        raise ValueError("Package size must be a positive finite number.")
    if entry.get("Unit", "").strip().casefold() in ("pcs", "pc", "piece", "pieces", "ea", "each") and value != value.to_integral_value():
        raise ValueError("Piece-unit package sizes must be whole numbers.")
    return value


def price(entry):
    """Optional price per purchase unit; blank is unknown, not zero."""
    text = str(entry.get("Price", "")).strip()
    if not text:
        return None
    try:
        value = Decimal(text)
    except InvalidOperation as error:
        raise ValueError("Price must be a nonnegative number, without a currency symbol.") from error
    if not value.is_finite() or value < 0 or not math.isfinite(float(value)):
        raise ValueError("Price must be a finite nonnegative number.")
    return value


def localCatalog(document):
    """Return the managed snapshot independently of whether it is the active source."""
    spreadsheet = document.getObject("catalog")
    if spreadsheet is not None and spreadsheet.isDerivedFrom("Spreadsheet::Sheet") and "CatalogBOMLocal" in spreadsheet.PropertiesList and spreadsheet.CatalogBOMLocal:
        return spreadsheet
    return None


def activeLocalCatalog(document):
    local = localCatalog(document)
    if local is not None and ("UseLocalCatalog" not in local.PropertiesList or local.UseLocalCatalog):
        return local
    return None


def selectCatalogSource(application, document, useLocal):
    """Explicitly change this model's source, never the global user preference."""
    local = localCatalog(document)
    if useLocal and local is None:
        raise ValueError("Store a local catalog first.")
    spreadsheet = local if useLocal else openCatalog(application)
    if not useLocal and spreadsheet is local:
        raise ValueError("The configured global catalog points to this local copy.")
    readCatalog(spreadsheet, allowEmpty=True)
    document.openTransaction("Catalog BOM Select Catalog Source")
    try:
        model.saveCatalogSpreadsheet(document, spreadsheet, manageTransaction=False)
        if local is not None:
            if "UseLocalCatalog" not in local.PropertiesList:
                local.addProperty("App::PropertyBool", "UseLocalCatalog", "Catalog BOM")
            local.UseLocalCatalog = useLocal
        document.recompute()
        document.commitTransaction()
    except Exception:
        document.abortTransaction()
        raise
    return spreadsheet


def usedPartNumbers(document):
    """Collect unique keys from document objects and linked assembly descendants."""
    result = set()

    def visit(documentObject, ancestors):
        source = documentObject
        if documentObject.isDerivedFrom("App::Link"):
            source = documentObject.getLinkedObject(True)
            if source is None or source is documentObject:
                raise ValueError("Resolve broken model links before storing a local catalog.")
        if not any(source.isDerivedFrom(typeId) for typeId in ("App::Part", "Assembly::AssemblyObject", "App::DocumentObjectGroup", "PartDesign::Body", "Part::Feature")):
            return
        identity = (source.Document.Name, source.Name)
        if identity in ancestors:
            raise ValueError("Circular model hierarchy prevents local catalog extraction.")
        partNumber = getattr(documentObject, "PartNumber", getattr(source, "PartNumber", ""))
        if isinstance(partNumber, str) and partNumber.strip():
            result.add(partNumber.strip())
        for child in getattr(source, "Group", []):
            visit(child, ancestors | {identity})

    for documentObject in document.Objects:
        visit(documentObject, set())
    return result


def storeLocalCatalog(application, document, redirect=True):
    """Embed used rows and optionally switch sources; otherwise preserve configuration."""
    existing = document.getObject("catalog")
    local = localCatalog(document)
    wasUsingLocal = activeLocalCatalog(document) is not None
    if existing is not None and local is None:
        raise ValueError("An unrelated object named catalog exists; it will not be overwritten.")
    catalogFile, sheetName = preferences.getCatalogSelection(application)
    if catalogFile and sheetName and Path(catalogFile).expanduser().is_file():
        source = openCatalog(application)
    elif local is not None:
        source = local
    else:
        source = model.getCatalogSpreadsheet(document)
    if source.Document is document and source is not local:
        raise ValueError("The full catalog is inside this model. Move it to a separate file before creating a shareable subset.")
    entries = readCatalog(source, allowEmpty=True)
    required = usedPartNumbers(document)
    selected = [findEntry(entries, partNumber) for partNumber in sorted(required)]
    document.openTransaction("Catalog BOM Store Local Catalog")
    try:
        if local is None:
            local = document.addObject("Spreadsheet::Sheet", "catalog")
            local.addProperty("App::PropertyBool", "CatalogBOMLocal", "Catalog BOM")
            local.CatalogBOMLocal = True
        else:
            local.clearAll()
        local.Label = "catalog"
        if "UseLocalCatalog" not in local.PropertiesList:
            local.addProperty("App::PropertyBool", "UseLocalCatalog", "Catalog BOM")
        local.UseLocalCatalog = bool(redirect or wasUsingLocal)
        rows = [COLUMNS, *([entry.get(name, "") for name in COLUMNS] for entry in selected)]
        for rowNumber, row in enumerate(rows, 1):
            for columnNumber, value in enumerate(row, 1):
                local.set(columnAddress(columnNumber) + str(rowNumber), "'" + str(value))
        if redirect:
            model.saveCatalogSpreadsheet(document, local, manageTransaction=False)
            if source.Document is not document and model.documentDependsOn(document, source.Document):
                raise ValueError("Other model objects still depend on the full catalog document. Remove those references before storing a portable snapshot.")
        document.recompute()
        readCatalog(local, allowEmpty=True)
        document.commitTransaction()
    except Exception:
        document.abortTransaction()
        raise
    return local


def catalogChanges(source, destination):
    """Preview additive/updated rows, preserving destination-only entries."""
    if source is destination:
        raise ValueError("Source and destination are the same spreadsheet.")
    sourceRows = readCatalog(source, allowEmpty=True)
    destinationRows = {entry["PartNumber"]: entry for entry in readCatalog(destination, allowEmpty=True)}
    changes = []
    for entry in sourceRows:
        previous = destinationRows.get(entry["PartNumber"])
        changedFields = [name for name in COLUMNS if previous is None or previous[name] != entry[name]]
        changes.append({"PartNumber": entry["PartNumber"], "status": "New" if previous is None else "Changed" if changedFields else "Unchanged",
                        "fields": changedFields, "source": dict(entry), "destination": dict(previous) if previous is not None else None})
    return changes


def applyCatalogChanges(source, destination, selectedChanges):
    """Merge a confirmed preview atomically, rejecting stale rows and schema gaps."""
    if source is destination:
        raise ValueError("Source and destination are the same spreadsheet.")
    sourceRows = {entry["PartNumber"]: entry for entry in readCatalog(source, allowEmpty=True)}
    destinationRows = {entry["PartNumber"]: entry for entry in readCatalog(destination, allowEmpty=True)}
    headers, rows = readSheet(destination)
    rowByNumber = {values["partnumber"]: rowNumber for rowNumber, values in rows}
    populatedRows = [int(match.group(1)) for address in destination.getNonEmptyCells()
                     if (match := re.fullmatch(r"[A-Z]+([1-9][0-9]*)", address))]
    nextRow = max(populatedRows, default=1) + 1
    prepared = []
    seenNumbers = set()
    for change in selectedChanges:
        partNumber = change["PartNumber"]
        if partNumber in seenNumbers:
            continue
        seenNumbers.add(partNumber)
        entry = sourceRows.get(partNumber)
        previous = destinationRows.get(partNumber)
        if entry != change["source"] or previous != change["destination"]:
            raise ValueError("A catalog changed after preview. Reopen the import/export preview.")
        if entry["Type"] not in CATALOG_TYPES:
            raise ValueError("Upgrade legacy source Types in Settings before importing/exporting rows.")
        if entryType(entry) != "Stock":
            packageSize(entry)
        price(entry)
        for name in COLUMNS:
            if entry[name] and normalizedHeader(name) not in headers:
                raise CatalogBOMError("Destination lacks {name}. Upgrade its schema in Settings first.", name=name)
        rowNumber = rowByNumber.get(partNumber)
        if rowNumber is None:
            rowNumber = nextRow
            nextRow += 1
        prepared.append((rowNumber, entry, previous))
    if not prepared:
        return 0
    document = destination.Document
    document.openTransaction("Catalog BOM Import/Export Rows")
    try:
        for rowNumber, entry, previous in prepared:
            for name in COLUMNS:
                header = normalizedHeader(name)
                if header in headers and (previous is None or previous[name] != entry[name]):
                    destination.set(headers[header] + str(rowNumber), "'" + entry[name])
        document.recompute()
        readCatalog(destination, allowEmpty=True)
        document.commitTransaction()
    except Exception:
        document.abortTransaction()
        raise
    return len(prepared)


def lengthValue(application, value):
    """Convert unit-bearing text to millimeters, rejecting non-length quantities."""
    import math

    quantity = application.Units.Quantity(value or "0 mm")
    if quantity.Unit != application.Units.Quantity("1 mm").Unit:
        if quantity.Unit != application.Units.Quantity("1").Unit:
            raise ValueError("Stock dimensions and kerf must be lengths.")
    if not math.isfinite(quantity.Value) or quantity.Value < 0:
        raise ValueError("Stock dimensions and kerf must be finite and nonnegative.")
    return quantity.Value


def stockUnitScale(application, unit):
    """Return mm per catalog length unit, or None for legacy piece/count units."""
    if unit.strip().casefold() in ("", "pcs", "pc", "piece", "pieces", "ea", "each"):
        return None
    quantity = application.Units.Quantity("1 " + unit.strip())
    if quantity.Unit != application.Units.Quantity("1 mm").Unit or quantity.Value <= 0:
        raise ValueError("Stock Unit must be a length unit such as in, ft, mm, or m, or a legacy piece unit.")
    return quantity.Value


def stockDimensions(application, entry):
    """Apply a length-unit default to bare fields; explicit field units take precedence."""
    unitScale = stockUnitScale(application, entry.get("Unit", ""))
    dimensions = {}
    for name in LENGTH_COLUMNS:
        value = entry.get(name, "")
        quantity = application.Units.Quantity(value or "0")
        if quantity.Unit == application.Units.Quantity("1").Unit:
            dimensions[name] = quantity.Value * (unitScale if unitScale is not None else 1)
            if dimensions[name] < 0 or not math.isfinite(dimensions[name]):
                raise ValueError("Stock dimensions and kerf must be finite and nonnegative.")
        else:
            dimensions[name] = lengthValue(application, value)
    return dimensions


def columnAddress(columnNumber):
    result = ""
    while columnNumber:
        columnNumber, remainder = divmod(columnNumber - 1, 26)
        result = chr(65 + remainder) + result
    return result


def createCatalog(application, filePath):
    """Create a new saved, header-only catalog without overwriting existing files."""
    targetPath = Path(filePath).expanduser().resolve()
    if targetPath.suffix.lower() != ".fcstd":
        raise ValueError("Choose a filename ending in .FCStd.")
    if targetPath.exists():
        raise ValueError("The file already exists. Choose a new catalog filename.")
    if not targetPath.parent.is_dir():
        raise ValueError("The catalog folder does not exist.")
    document = application.newDocument("Catalog")
    try:
        spreadsheet = document.addObject("Spreadsheet::Sheet", "Catalog")
        spreadsheet.Label = "catalog"
        for columnNumber, columnName in enumerate(COLUMNS, 1):
            spreadsheet.set(columnAddress(columnNumber) + "1", columnName)
        document.recompute()
        readCatalog(spreadsheet, allowEmpty=True)
        document.saveAs(str(targetPath))
    except Exception:
        application.closeDocument(document.Name)
        raise
    return spreadsheet


def migrateCatalog(spreadsheet):
    """Explicitly add stock/category headers and preserve legacy classification as Category."""
    readCatalog(spreadsheet, allowEmpty=True)
    headers, rows = readSheet(spreadsheet)
    document = spreadsheet.Document
    document.openTransaction("Catalog BOM Upgrade Schema")
    try:
        populatedColumns = [match.group(1) for address in spreadsheet.getNonEmptyCells()
                            if (match := re.fullmatch(r"([A-Z]+)[1-9][0-9]*", address))]
        usedNumbers = [sum((ord(character) - 64) * 26 ** index for index, character in enumerate(reversed(column))) for column in populatedColumns]
        nextColumn = max(usedNumbers, default=0) + 1
        for columnName in COLUMNS:
            header = normalizedHeader(columnName)
            if header not in headers:
                alias = "stockwith" if columnName == "stockWidth" else ""
                if alias and alias in headers:
                    spreadsheet.set(headers[alias] + "1", columnName)
                    headers[header] = headers[alias]
                else:
                    headers[header] = columnAddress(nextColumn)
                    spreadsheet.set(headers[header] + "1", columnName)
                    nextColumn += 1
        for rowNumber, values in rows:
            oldType = values["type"]
            if oldType not in CATALOG_TYPES:
                if not values.get("category") and oldType:
                    spreadsheet.set(headers["category"] + str(rowNumber), "'" + oldType)
                spreadsheet.set(headers["type"] + str(rowNumber), "Part")
        document.recompute()
        document.commitTransaction()
    except Exception:
        document.abortTransaction()
        raise


def normalizedHeader(value):
    return "".join(character for character in value.casefold() if character.isalnum())


def readSheet(sheet):
    """Use row 1 as headers; inspect populated cells instead of guessing row limits."""
    populatedCells = set(sheet.getNonEmptyCells())

    def cellValue(cellAddress):
        if cellAddress not in populatedCells:
            return ""
        try:
            return str(sheet.get(cellAddress)).strip()
        except Exception as error:
            raise CatalogBOMError(
                "Cannot read {sheet}.{cell}: {error}",
                sheet=sheet.Label,
                cell=cellAddress,
                error=error,
            ) from error

    headers = {}
    rowNumbers = set()
    for cellAddress in populatedCells:
        match = re.fullmatch(r"([A-Z]+)([1-9][0-9]*)", cellAddress)
        if match is None:
            continue
        columnLetters, rowText = match.groups()
        rowNumber = int(rowText)
        if rowNumber == 1:
            header = normalizedHeader(cellValue(cellAddress))
            if header:
                if header in headers:
                    raise CatalogBOMError("Duplicate header in spreadsheet {label}.", label=sheet.Label)
                headers[header] = columnLetters
        else:
            rowNumbers.add(rowNumber)
    rows = []
    for rowNumber in sorted(rowNumbers):
        values = {header: cellValue(f"{columnLetters}{rowNumber}") for header, columnLetters in headers.items()}
        if any(values.values()):
            rows.append((rowNumber, values))
    return headers, rows


def readCatalog(spreadsheet, allowEmpty=False):
    """Read a selected spreadsheet of any name; all fields are stored directly."""
    if spreadsheet is None or not spreadsheet.isDerivedFrom("Spreadsheet::Sheet"):
        raise ValueError("Select a spreadsheet object for the catalog.")
    headers, rows = readSheet(spreadsheet)
    requiredHeaders = {normalizedHeader(columnName) for columnName in BASE_COLUMNS}
    if not requiredHeaders.issubset(headers):
        raise CatalogBOMError(
            "The selected spreadsheet needs row-1 headers: {headers}.",
            headers=", ".join(COLUMNS),
        )
    entries = []
    partNumbers = set()
    for rowNumber, values in rows:
        entry = {columnName: values.get(normalizedHeader(columnName), values.get("stockwith", "") if columnName == "stockWidth" else "") for columnName in COLUMNS}
        partNumber = entry["PartNumber"]
        if not partNumber or partNumber in partNumbers:
            raise CatalogBOMError(
                "Missing or duplicate PartNumber in {label}, row {row}.",
                label=spreadsheet.Label,
                row=rowNumber,
            )
        partNumbers.add(partNumber)
        entries.append(entry)
    if not entries and not allowEmpty:
        raise ValueError("The catalog contains no parts.")
    return entries


def writeEntry(spreadsheet, entry, previousPartNumber=None):
    """Append or update a row, preserving unchanged formulas and literal identifiers."""
    values = {}
    for columnName in COLUMNS:
        if columnName not in entry and columnName not in BASE_COLUMNS:
            values[columnName] = ""
            continue
        if columnName not in entry or not isinstance(entry[columnName], str):
            raise CatalogBOMError("Provide a text value for {columnName}.", columnName=columnName)
        values[columnName] = entry[columnName].strip()
    if not values["PartNumber"]:
        raise ValueError("PartNumber is required.")
    entries = readCatalog(spreadsheet, allowEmpty=True)
    oldEntry = findEntry(entries, previousPartNumber) if previousPartNumber is not None else None
    if values["Type"] not in CATALOG_TYPES:
        if oldEntry is None or values["Type"] != oldEntry["Type"]:
            values["Type"] = "Part" if not values["Type"] else values["Type"]
            if values["Type"] not in CATALOG_TYPES:
                raise ValueError("Type must be Part, Standard, or Stock. Use Category for classifications.")
    if values["Category"] and any(not component.strip() for component in values["Category"].split("/")):
        raise ValueError("Category must be a nonempty path such as Timber/Softwood/Studs.")
    if entryType(values) != "Stock":
        packageSize(values)
    price(values)
    if any(existing["PartNumber"] == values["PartNumber"] and existing["PartNumber"] != previousPartNumber for existing in entries):
        raise CatalogBOMError(
            "PartNumber '{partNumber}' already exists in the catalog.",
            partNumber=values["PartNumber"],
        )
    headers, rows = readSheet(spreadsheet)
    if previousPartNumber is None:
        populatedRows = [int(match.group(1)) for cellAddress in spreadsheet.getNonEmptyCells()
                         if (match := re.fullmatch(r"[A-Z]+([1-9][0-9]*)", cellAddress))]
        rowNumber = max(populatedRows, default=1) + 1
    else:
        rowNumber = next(rowNumber for rowNumber, row in rows if row["partnumber"] == previousPartNumber)
    document = spreadsheet.Document
    document.openTransaction("Catalog BOM Add Part" if oldEntry is None else "Catalog BOM Change Part Details")
    try:
        for columnName, value in values.items():
            if oldEntry is None or oldEntry[columnName] != value:
                header = normalizedHeader(columnName)
                if header not in headers:
                    if value:
                        raise ValueError("Upgrade the catalog schema in Settings before using new catalog fields.")
                    continue
                spreadsheet.set(f"{headers[header]}{rowNumber}", "'" + value)
        document.recompute()
        readCatalog(spreadsheet, allowEmpty=True)
        document.commitTransaction()
    except Exception:
        document.abortTransaction()
        raise
    return values


def deleteEntry(spreadsheet, partNumber):
    """Delete one spreadsheet row; model assignments are intentionally not rewritten."""
    findEntry(readCatalog(spreadsheet, allowEmpty=True), partNumber)
    headers, rows = readSheet(spreadsheet)
    rowNumber = next(rowNumber for rowNumber, row in rows if row["partnumber"] == partNumber)
    document = spreadsheet.Document
    document.openTransaction("Catalog BOM Delete Part")
    try:
        spreadsheet.removeRows(str(rowNumber), 1)
        document.recompute()
        readCatalog(spreadsheet, allowEmpty=True)
        document.commitTransaction()
    except Exception:
        document.abortTransaction()
        raise


def findEntry(entries, partNumber):
    """Match an assigned identifier exactly, without changing model or catalog data."""
    if not isinstance(partNumber, str) or not partNumber.strip():
        raise ValueError("The selected object has no assigned PartNumber. Use Add PartNumber first.")
    for entry in entries:
        if entry["PartNumber"] == partNumber:
            return entry
    raise CatalogBOMError("PartNumber '{partNumber}' was not found in the catalog.", partNumber=partNumber)


def openCatalog(application):
    """Open the configured catalog for management without binding a model dependency."""
    catalogFile, sheetName = preferences.getCatalogSelection(application)
    if not catalogFile or not sheetName:
        raise ValueError("Choose a global catalog spreadsheet in Settings first.")
    filePath = Path(catalogFile).expanduser().resolve()
    if not filePath.is_file():
        raise ValueError("The global catalog file is missing. Reselect it in Settings.")
    existingDocuments = application.listDocuments()
    previousDocument = application.ActiveDocument
    try:
        sourceDocument = next((document for document in existingDocuments.values()
                               if document.FileName and Path(document.FileName).resolve() == filePath), None)
        if sourceDocument is None:
            sourceDocument = application.openDocument(str(filePath))
        spreadsheet = sourceDocument.getObject(sheetName) if sourceDocument is not None else None
        readCatalog(spreadsheet, allowEmpty=True)
        return spreadsheet
    except Exception:
        for documentName, document in application.listDocuments().items():
            if documentName not in existingDocuments and not any(model.documentDependsOn(root, document) for root in existingDocuments.values()):
                application.closeDocument(documentName)
        raise
    finally:
        if previousDocument is not None and previousDocument.Name in application.listDocuments():
            application.setActiveDocument(previousDocument.Name)


def resolveCatalog(application, modelDocument):
    """Read the selected catalog without writing a dependency into the model."""
    local = activeLocalCatalog(modelDocument)
    if local is not None:
        return local, readCatalog(local, allowEmpty=True)
    catalogFile, sheetName = preferences.getCatalogSelection(application)
    if not catalogFile and not sheetName:
        spreadsheet = model.getCatalogSpreadsheet(modelDocument, hide=False)
        return spreadsheet, readCatalog(spreadsheet, allowEmpty=True)
    if not catalogFile or not sheetName:
        raise ValueError("Select a catalog spreadsheet in Settings; the global preference is incomplete.")
    filePath = Path(catalogFile).expanduser().resolve()
    if not filePath.is_file():
        raise ValueError("The global catalog file is missing. Reselect it in Settings.")
    existingDocuments = application.listDocuments()
    previousDocument = application.ActiveDocument
    try:
        sourceDocument = next((document for document in existingDocuments.values()
                               if document.FileName and Path(document.FileName).resolve() == filePath), None)
        if sourceDocument is None:
            sourceDocument = application.openDocument(str(filePath))
        spreadsheet = sourceDocument.getObject(sheetName) if sourceDocument is not None else None
        entries = readCatalog(spreadsheet, allowEmpty=True)
        return spreadsheet, entries
    except Exception:
        currentDocuments = application.listDocuments()
        existingRoots = [document for name, document in currentDocuments.items() if name in existingDocuments]
        for documentName in set(currentDocuments) - set(existingDocuments):
            sourceDocument = currentDocuments[documentName]
            if not any(model.documentDependsOn(document, sourceDocument) for document in existingRoots):
                application.closeDocument(documentName)
        raise
    finally:
        activeDocument = previousDocument if previousDocument is not None else modelDocument
        if activeDocument.Name in application.listDocuments():
            application.setActiveDocument(activeDocument.Name)


def loadCatalog(application, modelDocument):
    """Resolve the selected catalog and persist its native dependency explicitly."""
    spreadsheet, entries = resolveCatalog(application, modelDocument)
    catalogFile, sheetName = preferences.getCatalogSelection(application)
    if not catalogFile and not sheetName and activeLocalCatalog(modelDocument) is None:
        return entries
    model.saveCatalogSpreadsheet(modelDocument, spreadsheet)
    return entries