"""Internal dependencies and catalog assignments on parts and material lines."""

import math

from .errors import CatalogBOMError

SETTINGS_NAME = "CatalogBOMSettings"
MAX_QUANTITY = 2147483647


def getSettings(document):
    settingsObject = document.getObject(SETTINGS_NAME)
    if settingsObject is not None:
        if not {"CatalogPath", "CatalogSpreadsheet"}.intersection(settingsObject.PropertiesList):
            raise ValueError("An unrelated object already uses the name CatalogBOMSettings.")
        if "CatalogSpreadsheet" in settingsObject.PropertiesList:
            if settingsObject.getTypeIdOfProperty("CatalogSpreadsheet") != "App::PropertyXLink":
                raise ValueError("CatalogBOMSettings.CatalogSpreadsheet must be a native object link.")
        elif settingsObject.getTypeIdOfProperty("CatalogPath") != "App::PropertyString":
            raise ValueError("The legacy CatalogPath setting has an incompatible type.")
    return settingsObject


def getCatalogSpreadsheet(document, hide=True):
    """Return the actual linked object, not a name or path-based substitute."""
    settingsObject = getSettings(document)
    if settingsObject is None:
        raise ValueError("Select a catalog spreadsheet in Catalog BOM Settings first.")
    if "CatalogSpreadsheet" not in settingsObject.PropertiesList:
        raise ValueError("Reselect the spreadsheet in Settings to replace the legacy catalog path.")
    spreadsheet = settingsObject.CatalogSpreadsheet
    if spreadsheet is None:
        raise ValueError("The catalog spreadsheet link is missing or unresolved. Check its source file and reselect it in Settings.")
    if not spreadsheet.isDerivedFrom("Spreadsheet::Sheet"):
        raise ValueError("The linked catalog object is not a spreadsheet.")
    if hide:
        hideCatalogDependency(settingsObject)
    return spreadsheet


def documentDependsOn(document, dependencyDocument):
    """Follow native object links across document boundaries to detect dependencies."""
    pendingDocuments = [document]
    visitedNames = set()
    while pendingDocuments:
        currentDocument = pendingDocuments.pop()
        if currentDocument.Name in visitedNames:
            continue
        visitedNames.add(currentDocument.Name)
        for documentObject in currentDocument.Objects:
            for linkedObject in documentObject.OutList:
                linkedDocument = linkedObject.Document
                if linkedDocument is currentDocument:
                    continue
                if linkedDocument is dependencyDocument:
                    return True
                pendingDocuments.append(linkedDocument)
    return False


def saveCatalogSpreadsheet(document, spreadsheet, manageTransaction=True):
    """Persist an internal spreadsheet dependency; catalog choice is a global preference."""
    if spreadsheet is None or not spreadsheet.isDerivedFrom("Spreadsheet::Sheet"):
        raise ValueError("Select a spreadsheet object.")
    if spreadsheet.Document is not document and not spreadsheet.Document.FileName:
        raise ValueError("Save the external catalog document before linking its spreadsheet.")
    if spreadsheet.Document is not document and not document.FileName:
        raise ValueError("Save the model document before linking an external spreadsheet.")
    if spreadsheet.Document is not document and documentDependsOn(spreadsheet.Document, document):
        raise ValueError("The catalog already depends on this model; linking it would create a circular document dependency.")
    settingsObject = getSettings(document)
    if settingsObject is not None and "CatalogSpreadsheet" in settingsObject.PropertiesList:
        if settingsObject.CatalogSpreadsheet is spreadsheet:
            hideCatalogDependency(settingsObject)
            return
    if manageTransaction:
        document.openTransaction("Catalog BOM dependency")
    try:
        if settingsObject is None:
            settingsObject = document.addObject("App::FeaturePython", SETTINGS_NAME)
            settingsObject.Label = "Catalog BOM dependency"
        if "CatalogSpreadsheet" not in settingsObject.PropertiesList:
            settingsObject.addProperty("App::PropertyXLink", "CatalogSpreadsheet", "Catalog BOM")
        settingsObject.CatalogSpreadsheet = spreadsheet
        settingsObject.Label = "Catalog BOM dependency"
        hideCatalogDependency(settingsObject)
        if "CatalogPath" in settingsObject.PropertiesList:
            settingsObject.removeProperty("CatalogPath")
        if manageTransaction:
            document.recompute()
            document.commitTransaction()
    except Exception:
        if manageTransaction:
            document.abortTransaction()
        raise


def hideCatalogDependency(dependencyObject):
    """Keep the native link carrier internal without changing its dependency behavior."""
    viewObject = dependencyObject.ViewObject
    if viewObject is not None:
        viewObject.ShowInTree = False


def classifyTarget(target):
    """Classify the linked source, but return no replacement assignment target."""
    sourceObject = target
    if target.isDerivedFrom("App::Link"):
        if getattr(target, "ElementCount", 0):
            raise ValueError("Select an individual part or assembly, not a link array.")
        sourceObject = target.getLinkedObject(True)
        if sourceObject is None or sourceObject is target:
            raise ValueError("The selected link has no valid source object.")
    if sourceObject.isDerivedFrom("Assembly::AssemblyObject"):
        return "assembly"
    if sourceObject.isDerivedFrom("App::Part"):
        return "assembly" if getattr(sourceObject, "Type", "") == "Assembly" else "part"
    if sourceObject.isDerivedFrom("PartDesign::Body"):
        return "part"
    if sourceObject.isDerivedFrom("Part::Feature"):
        if sourceObject.isDerivedFrom("PartDesign::Feature"):
            raise ValueError("Select the Part Design Body, not an individual modeling feature.")
        if not sourceObject.Shape.Solids:
            raise ValueError("Select a solid part, not a sketch, surface, or datum object.")
        return "part"
    raise ValueError("Select a part, Body, part container, native assembly, or a link to one.")


def assignmentKind(target):
    """Distinguish ordinary parts, optional assembly assignments, and material lines."""
    sourceObject = target.getLinkedObject(True) if target.isDerivedFrom("App::Link") else target
    if classifyTarget(target) == "assembly":
        return "assembly"
    if not sourceObject.isDerivedFrom("App::Part"):
        raise ValueError("Select a part container, not a Body or individual feature.")
    if "MaterialLine" in sourceObject.PropertiesList:
        if sourceObject.getTypeIdOfProperty("MaterialLine") == "App::PropertyBool" and sourceObject.MaterialLine:
            return "material"
    return "part"


def validateProperties(target):
    isMaterial = assignmentKind(target) == "material"
    for propertyName, allowedTypes in (
        ("PartNumber", ("App::PropertyString",)),
        ("PartQuantity", ("App::PropertyFloat", "App::PropertyInteger", "App::PropertyIntegerConstraint")),
        ("Unit", ("App::PropertyString",)),
    ):
        if propertyName in target.PropertiesList:
            if target.getTypeIdOfProperty(propertyName) not in allowedTypes:
                raise CatalogBOMError("{propertyName} has an incompatible existing property type.", propertyName=propertyName)
            if any(expressionPath == propertyName for expressionPath, expressionText in target.ExpressionEngine):
                raise CatalogBOMError("Remove the expression on {propertyName} before assigning it.", propertyName=propertyName)
            editorMode = target.getEditorMode(propertyName)
            if editorMode == 1 or (isinstance(editorMode, (list, tuple)) and "ReadOnly" in editorMode):
                raise CatalogBOMError("{propertyName} is not editable on the selected object.", propertyName=propertyName)


def validateMaterialQuantity(quantity, unit):
    """Keep counts integral and consumable usage positive; units are catalog text."""
    if not isinstance(unit, str) or not unit.strip():
        raise ValueError("Material lines require a Unit in the catalog entry.")
    if isinstance(quantity, bool) or not isinstance(quantity, (int, float)) or not math.isfinite(quantity) or not 0 < quantity <= MAX_QUANTITY:
        raise ValueError("Material quantity must be a positive finite number.")
    if unit.strip().casefold() in ("pcs", "pc", "piece", "pieces", "ea", "each") and quantity != int(quantity):
        raise ValueError("Piece units require a positive whole-number quantity.")


def validateAssignment(target, partNumber, quantity, unit=""):
    """Validate the complete write before opening either a single or batch transaction."""
    targetKind = assignmentKind(target)
    validateProperties(target)
    if not isinstance(partNumber, str) or not partNumber.strip():
        raise ValueError("Select a catalog entry with a nonempty PartNumber.")
    if targetKind == "material":
        validateMaterialQuantity(quantity, unit)
    elif isinstance(quantity, bool) or not isinstance(quantity, (int, float)) or not math.isfinite(quantity) or not 0 < quantity <= MAX_QUANTITY:
        raise ValueError("Part quantity must be a positive finite number.")
    return targetKind


def assignPartNumber(target, partNumber, quantity, unit="", manageTransaction=True, catalogSpreadsheet=None):
    """Write an assignment, optionally inside an already validated batch transaction."""
    targetKind = validateAssignment(target, partNumber, quantity, unit)
    document = target.Document
    if manageTransaction:
        document.openTransaction("Catalog BOM Add PartNumber")
    try:
        if catalogSpreadsheet is not None:
            saveCatalogSpreadsheet(document, catalogSpreadsheet, manageTransaction=False)
        if "PartNumber" not in target.PropertiesList:
            target.addProperty("App::PropertyString", "PartNumber", "Catalog BOM")
        if "PartQuantity" in target.PropertiesList and target.getTypeIdOfProperty("PartQuantity") != "App::PropertyFloat":
            if not target.removeProperty("PartQuantity"):
                raise ValueError("PartQuantity could not be upgraded to a decimal property.")
        if "PartQuantity" not in target.PropertiesList:
            target.addProperty("App::PropertyFloat", "PartQuantity", "Catalog BOM")
        if targetKind == "material":
            if "Unit" not in target.PropertiesList:
                target.addProperty("App::PropertyString", "Unit", "Catalog BOM")
            target.Unit = unit.strip()
        target.PartNumber = partNumber
        target.PartQuantity = quantity
        if manageTransaction:
            document.recompute()
            document.commitTransaction()
    except Exception:
        if manageTransaction:
            document.abortTransaction()
        raise


def assignPartNumbers(targets, partNumber, quantity=None, unit="", catalogSpreadsheet=None):
    """Apply one catalog key atomically; None preserves each object's usage quantity."""
    if not targets:
        raise ValueError("Select one or more part containers.")
    document = targets[0].Document
    prepared = []
    seenNames = set()
    for target in targets:
        if target.Document is not document:
            raise ValueError("Bulk assignments must belong to the same document.")
        if target.Name in seenNames:
            continue
        seenNames.add(target.Name)
        targetQuantity = getattr(target, "PartQuantity", 1) if quantity is None else quantity
        validateAssignment(target, partNumber, targetQuantity, unit)
        prepared.append((target, targetQuantity))
    document.openTransaction("Catalog BOM Bulk PartNumber")
    try:
        if catalogSpreadsheet is not None:
            saveCatalogSpreadsheet(document, catalogSpreadsheet, manageTransaction=False)
        for target, targetQuantity in prepared:
            assignPartNumber(target, partNumber, targetQuantity, unit, manageTransaction=False)
        document.recompute()
        document.commitTransaction()
    except Exception:
        document.abortTransaction()
        raise


def addMaterialLine(assembly, entry, quantity, catalogSpreadsheet=None):
    """Create one native BOM row for bulk usage, never one object per unit."""
    if assembly.isDerivedFrom("App::Link") or classifyTarget(assembly) != "assembly":
        raise ValueError("Select an assembly container, not a linked assembly instance.")
    partNumber = entry.get("PartNumber", "")
    unit = entry.get("Unit", "")
    if not isinstance(partNumber, str) or not partNumber.strip():
        raise ValueError("Select a catalog PartNumber.")
    validateMaterialQuantity(quantity, unit)
    document = assembly.Document
    document.openTransaction("Catalog BOM Add Material Line")
    try:
        if catalogSpreadsheet is not None:
            saveCatalogSpreadsheet(document, catalogSpreadsheet, manageTransaction=False)
        material = document.addObject("App::Part", "MaterialLine")
        material.Label = f"{partNumber} - material"
        material.addProperty("App::PropertyBool", "MaterialLine", "Catalog BOM")
        material.MaterialLine = True
        material.addProperty("App::PropertyString", "PartNumber", "Catalog BOM")
        material.addProperty("App::PropertyFloat", "PartQuantity", "Catalog BOM")
        material.addProperty("App::PropertyString", "Unit", "Catalog BOM")
        material.PartNumber = partNumber
        material.PartQuantity = quantity
        material.Unit = unit.strip()
        assembly.addObject(material)
        document.recompute()
        document.commitTransaction()
    except Exception:
        document.abortTransaction()
        raise
    return material