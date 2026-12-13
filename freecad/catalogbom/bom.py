"""Occurrence-based BOM snapshots and report-only stock allocation, without GUI imports."""

import json
import math
from collections import defaultdict
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_HALF_UP
from pathlib import Path

from . import catalog, model, stock, dimensions
from .errors import CatalogBOMError


REPORT_TYPES = ("Parts List", "Purchase List", "Cut Plan")
SOLVER_VERSION = "first-fit-strips-2d-v3-exact-fit"


def reportName(value):
    return {"Manufacturing": "Parts List", "Purchase": "Purchase List"}.get(value, value)


def displayLengthUnit(application, unit):
    """Use the item's length unit; counts/mass need a separate dimensional unit."""
    try:
        scale = catalog.stockUnitScale(application, unit)
        if scale is not None:
            return unit, scale
    except (ValueError, RuntimeError):
        pass
    return "mm", 1


def collectDemand(root, includeAssemblies=False, entries=None):
    """Expand each assembly occurrence independently; never traverse reverse references."""
    demands = []
    byNumber = {entry["PartNumber"]: entry for entry in entries or []}

    def visit(target, path, ancestors, multiplier):
        source = target
        if target.isDerivedFrom("App::Link"):
            if getattr(target, "ElementCount", 0):
                raise CatalogBOMError("Link arrays are not supported in BOM scope: {path}", path=path)
            if abs(getattr(target, "Scale", 1) - 1) > 1e-9:
                raise CatalogBOMError("Scaled links are not supported in stock reports: {path}", path=path)
            source = target.getLinkedObject(True)
            if source is None or source is target:
                raise CatalogBOMError("Unresolved link in BOM scope: {path}", path=path)
        identity = (source.Document.Name, source.Name)
        if identity in ancestors:
            raise CatalogBOMError("Circular assembly hierarchy: {path}", path=path)
        if not source.isDerivedFrom("App::Part") and not source.isDerivedFrom("Assembly::AssemblyObject"):
            return
        isAssembly = model.classifyTarget(source) == "assembly"
        partNumber = getattr(target, "PartNumber", getattr(source, "PartNumber", ""))
        isMaterial = "MaterialLine" in source.PropertiesList and source.MaterialLine
        ownQuantity = getattr(target, "PartQuantity", getattr(source, "PartQuantity", 1))
        if isinstance(ownQuantity, bool) or not isinstance(ownQuantity, (int, float)) or not math.isfinite(ownQuantity) or ownQuantity <= 0:
            raise CatalogBOMError("Invalid usage quantity at {path}", path=path)
        if partNumber and (not isAssembly or includeAssemblies):
            quantity = float(Decimal(str(ownQuantity)) * Decimal(str(multiplier)))
            if isinstance(quantity, bool) or not isinstance(quantity, (int, float)) or not math.isfinite(quantity) or quantity <= 0:
                raise CatalogBOMError("Invalid usage quantity at {path}", path=path)
            values = {}
            for name in ("Length", "Width", "Height"):
                value = getattr(target, name, getattr(source, name, 0))
                values[name] = float(value.Value if hasattr(value, "Value") else value)
            measurementError = ""
            entry = byNumber.get(partNumber)
            if entry is not None and catalog.entryType(entry) == "Stock" and not isMaterial:
                try:
                    values = dimensions.measureStock(source)
                except ValueError as error:
                    if not all(values[name] > 0 for name in values):
                        values = {name: 0 for name in values}
                    measurementError = str(error)
            demands.append({"PartNumber": partNumber, "quantity": quantity, "material": bool(isMaterial),
                            "Unit": getattr(target, "Unit", getattr(source, "Unit", "")), "path": path,
                            "label": getattr(target, "Label", getattr(source, "Label", target.Name)),
                            "measurementError": measurementError, **values})
            if not isAssembly:
                return
        children = [child for child in source.Group if child.isDerivedFrom("App::Part") or child.isDerivedFrom("App::Link") or child.isDerivedFrom("Assembly::AssemblyObject")]
        if not isAssembly and not children and not partNumber:
            demands.append({"PartNumber": "", "quantity": 1, "material": False, "Unit": "", "path": path, "Length": 0, "Width": 0, "Height": 0})
        for child in children:
            visit(child, path + "/" + child.Name, ancestors | {identity}, float(Decimal(str(multiplier)) * Decimal(str(ownQuantity))))

    visit(root, root.Name, set(), 1)
    return demands


def calculate(application, entries, demands, endTrim=0):
    """Aggregate exact catalog IDs, then allocate cross-cuts independently per Stock ID."""
    byNumber = {entry["PartNumber"]: entry for entry in entries}
    manufacturing = defaultdict(float)
    purchase = defaultdict(float)
    stockDemand = defaultdict(list)
    requiredQuantities = defaultdict(Decimal)
    stockPieces = {}
    partLabels = defaultdict(set)
    purchaseLabels = defaultdict(set)
    cuts = []
    issues = []
    for demand in demands:
        entry = byNumber.get(demand["PartNumber"])
        if entry is None:
            issues.append((demand["path"], demand["PartNumber"], "Missing catalog PartNumber"))
            continue
        kind = catalog.entryType(entry)
        unit = entry["Unit"] or "pcs"
        key = (entry["PartNumber"], kind, entry.get("Category", ""), demand["Length"], demand["Width"], demand["Height"], unit)
        manufacturing[key] += demand["quantity"]
        partLabels[key].add(demand.get("label", demand["path"]))
        purchaseLabels[entry["PartNumber"]].add(demand.get("label", demand["path"]))
        if demand["material"]:
            try:
                model.validateMaterialQuantity(demand["quantity"], entry["Unit"])
            except ValueError as error:
                issues.append((demand["path"], entry["PartNumber"], str(error)))
                continue
            if demand["Unit"] and demand["Unit"] != entry["Unit"]:
                issues.append((demand["path"], entry["PartNumber"], "Material unit differs from catalog"))
                continue
            purchase[(entry["PartNumber"], kind, unit)] += demand["quantity"]
            if kind != "Stock":
                requiredQuantities[entry["PartNumber"]] += Decimal(str(demand["quantity"]))
        elif kind != "Stock":
            purchase[(entry["PartNumber"], kind, unit)] += demand["quantity"]
            requiredQuantities[entry["PartNumber"]] += Decimal(str(demand["quantity"]))
        else:
            stockDemand[entry["PartNumber"]].append(demand)
    for partNumber, requiredParts in sorted(stockDemand.items()):
        entry = byNumber[partNumber]
        try:
            spec = catalog.stockDimensions(application, entry)
            unitScale = catalog.stockUnitScale(application, entry["Unit"])
            if any(spec[name] <= 0 for name in ("stockLength", "stockWidth", "stockHeight")):
                raise ValueError("Stock length, width, and height must be positive")
        except (ValueError, RuntimeError) as error:
            issues.extend((demand["path"], partNumber, str(error)) for demand in requiredParts)
            continue
        eligible = []
        for demand in requiredParts:
            if demand.get("measurementError"):
                issues.append((demand["path"], partNumber, "Legacy dimensions used or geometry missing: " + demand["measurementError"]))
            if any(not math.isfinite(demand[name]) or demand[name] <= 0 for name in ("Length", "Width", "Height")):
                issues.append((demand["path"], partNumber, "Stock geometry with positive finished dimensions is required"))
            elif abs(demand["Height"] - spec["stockHeight"]) > 1e-6:
                issues.append((demand["path"], partNumber, "Thickness differs: resawing is not supported"))
            elif demand["quantity"] != int(demand["quantity"]):
                issues.append((demand["path"], partNumber, "Cut-piece quantities must be whole numbers"))
            else:
                if len(eligible) + int(demand["quantity"]) > 100000:
                    issues.append((demand["path"], partNumber, "Cut demand exceeds the 100000-piece planner limit"))
                else:
                    eligible.extend([demand] * int(demand["quantity"]))
        try:
            plan = stock.planPanels(spec["stockLength"], spec["stockWidth"], spec["toolingTakeoff"], [(demand["Length"], demand["Width"]) for demand in eligible], endTrim)
        except ValueError as error:
            issues.extend((demand["path"], partNumber, str(error)) for demand in eligible)
            continue
        if plan["pieces"]:
            pieceCount = len(plan["pieces"])
            stockPieces[partNumber] = pieceCount
            purchaseQuantity = pieceCount * spec["stockLength"] / unitScale if unitScale is not None else pieceCount
            purchase[(partNumber, "Stock", entry["Unit"] or "pcs")] += purchaseQuantity
        for allocation in plan["allocations"]:
            demand = eligible[allocation["demandIndex"]]
            cuts.append((partNumber, allocation["stockPiece"], demand["path"], allocation["length"], allocation["kerf"], allocation["remaining"], allocation["width"], allocation["rotated"], allocation["discardedWidth"], allocation["ripKerf"], demand.get("label", demand["path"])))
        issues.extend((eligible[item["demandIndex"]]["path"], partNumber, item["reason"]) for item in plan["unfulfilled"])
    purchaseRows = []
    packageDetails = {}
    for (partNumber, kind, unit), quantity in sorted(purchase.items()):
        if kind == "Stock":
            purchaseRows.append((partNumber, kind, unit, quantity))
            continue
        try:
            size = catalog.packageSize(byNumber[partNumber])
            required = requiredQuantities[partNumber]
            count = int((required / size).to_integral_value(rounding=ROUND_CEILING))
            supplied = count * size
            packageDetails[partNumber] = {"required": float(required), "unit": unit,
                                          "size": float(size), "supplied": float(supplied),
                                          "surplus": float(supplied - required)}
            purchaseRows.append((partNumber, kind, "packages", count))
        except ValueError as error:
            issues.append(("Catalog", partNumber, str(error)))
    pricing = {}
    pricedSubtotal = Decimal(0)
    unpricedCount = 0
    for partNumber, _kind, _unit, quantity in purchaseRows:
        try:
            unitPrice = catalog.price(byNumber[partNumber])
            if unitPrice is None:
                pricing[partNumber] = {"price": "", "total": "", "status": "Price not provided"}
                unpricedCount += 1
            else:
                total = (unitPrice * Decimal(str(quantity))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                if not math.isfinite(float(total)):
                    raise ValueError("Calculated price total is outside the supported range.")
                pricedSubtotal += total
                pricing[partNumber] = {"price": float(unitPrice), "total": float(total), "status": "Priced"}
        except (ValueError, InvalidOperation) as error:
            message = "Calculated price total is outside the supported range." if isinstance(error, InvalidOperation) else str(error)
            pricing[partNumber] = {"price": "", "total": "", "status": message}
            unpricedCount += 1
    return {"manufacturing": [(*key, quantity) for key, quantity in sorted(manufacturing.items())],
            "purchase": purchaseRows, "packageDetails": packageDetails, "cuts": cuts, "issues": issues, "stockPieces": stockPieces,
            "partLabels": partLabels, "purchaseLabels": purchaseLabels, "pricing": pricing,
            "pricedSubtotal": float(pricedSubtotal), "unpricedCount": unpricedCount}


def generateReport(application, root, reportType="Purchase", endTrim=0, includeAssemblies=False, report=None):
    """Write a snapshot spreadsheet; stock piece numbers are never model links."""
    reportType = reportName(reportType)
    if reportType not in REPORT_TYPES:
        raise ValueError("Choose Parts List, Purchase List, or Cut Plan.")
    if not isinstance(endTrim, (int, float)) or not math.isfinite(endTrim) or endTrim < 0:
        raise ValueError("End trim must be a finite nonnegative length.")
    spreadsheet, entries = catalog.resolveCatalog(application, root.Document)
    demands = collectDemand(root, includeAssemblies, entries)
    labelsByPath = {demand["path"]: demand.get("label", demand["path"]) for demand in demands}
    result = calculate(application, entries, demands, endTrim)
    document = root.Document
    if report is not None and (report.Document is not document or not report.isDerivedFrom("Spreadsheet::Sheet") or "CatalogBOMReport" not in report.PropertiesList or not report.CatalogBOMReport):
        raise ValueError("Select a Catalog BOM report to regenerate.")
    document.openTransaction("Catalog BOM Generate Report")
    try:
        model.saveCatalogSpreadsheet(document, spreadsheet, manageTransaction=False)
        if report is None:
            report = document.addObject("Spreadsheet::Sheet", "CatalogBOMReport")
            report.addProperty("App::PropertyBool", "CatalogBOMReport", "Catalog BOM")
            report.CatalogBOMReport = True
            for name in ("ReportType", "ScopeName", "ReportSettings", "SolverVersion", "CatalogFile", "CatalogSheet"):
                report.addProperty("App::PropertyString", name, "Catalog BOM")
        else:
            report.clearAll()
        report.Label = "Catalog BOM - " + reportType
        report.ReportType = reportType
        report.ScopeName = root.Name
        report.ReportSettings = json.dumps({"endTrim": endTrim, "includeAssemblies": includeAssemblies}, sort_keys=True)
        report.SolverVersion = SOLVER_VERSION
        report.CatalogFile = Path(spreadsheet.Document.FileName).name if spreadsheet.Document.FileName else ""
        report.CatalogSheet = spreadsheet.Name
        if reportType == "Parts List":
            rows = [("PartNumber", "Type", "Category", "Length", "Width", "Height", "Unit", "Quantity", "Part Labels", "Dimension Unit")]
            for row in result["manufacturing"]:
                lengthUnit, scale = displayLengthUnit(application, row[6])
                rows.append((*row[:3], *(value / scale for value in row[3:6]), *row[6:],
                             "\n".join(sorted(result["partLabels"][tuple(row[:7])])), lengthUnit))
        elif reportType == "Purchase List":
            groupedCuts = defaultdict(list)
            entryUnits = {entry["PartNumber"]: entry["Unit"] for entry in entries}
            for cut in result["cuts"]:
                lengthUnit, scale = displayLengthUnit(application, entryUnits[cut[0]])
                groupedCuts[(cut[0], cut[1])].append(f"{cut[10]}: {cut[3] / scale:.12g} x {cut[6] / scale:.12g} {lengthUnit}")
            cutDescriptions = defaultdict(list)
            for (partNumber, pieceNumber), sizes in sorted(groupedCuts.items()):
                cutDescriptions[partNumber].append(f"Stock {pieceNumber}: " + "; ".join(sizes))
            rows = [("PartNumber", "Type", "Unit", "Purchase Quantity", "Stock Pieces", "Cutoffs by Stock Item", "Part Labels", "Required Quantity", "Required Unit", "Package Size", "Supplied Quantity", "Surplus", "Price / Purchase Unit", "Line Total", "Pricing Status"),
                    *((*row, result["stockPieces"].get(row[0], ""), "\n".join(cutDescriptions[row[0]]), "\n".join(sorted(result["purchaseLabels"][row[0]])),
                       result["packageDetails"].get(row[0], {}).get("required", ""), result["packageDetails"].get(row[0], {}).get("unit", ""),
                       result["packageDetails"].get(row[0], {}).get("size", ""), result["packageDetails"].get(row[0], {}).get("supplied", ""),
                       result["packageDetails"].get(row[0], {}).get("surplus", ""), result["pricing"][row[0]]["price"],
                       result["pricing"][row[0]]["total"], result["pricing"][row[0]]["status"]) for row in result["purchase"])]
            rows += [(), ("Priced subtotal", result["pricedSubtotal"]), ("Unpriced purchase rows", result["unpricedCount"])]
        else:
            rows = [("Stock PartNumber", "Stock Piece", "Occurrence", "Cut Length", "Kerf", "Remaining", "Cut Width", "Rotated", "Discarded Width", "Rip Kerf", "Part Label", "Dimension Unit")]
            entryUnits = {entry["PartNumber"]: entry["Unit"] for entry in entries}
            for cut in result["cuts"]:
                lengthUnit, scale = displayLengthUnit(application, entryUnits[cut[0]])
                rows.append(tuple(value / scale if index in (3, 4, 5, 6, 8, 9) else value for index, value in enumerate(cut)) + (lengthUnit,))
        rows += [(), ("Unfulfilled / Warnings",), ("Occurrence", "PartNumber", "Reason", "Part Label"),
             *((*issue, labelsByPath.get(issue[0], issue[0])) for issue in result["issues"])]
        for rowNumber, row in enumerate(rows, 1):
            for columnNumber, value in enumerate(row, 1):
                cellValue = format(value, ".12g") if isinstance(value, (int, float)) else "'" + str(value)
                report.set(catalog.columnAddress(columnNumber) + str(rowNumber), cellValue)
        document.recompute()
        document.commitTransaction()
    except Exception:
        document.abortTransaction()
        raise
    return report