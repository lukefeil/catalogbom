"""Place catalog stock as native Part/PartDesign geometry, without allocation links."""

import math
import importlib

from . import catalog, model


def placeStock(application, document, entry, length, width=None, parent=None, catalogSpreadsheet=None):
    """Make a finished stock piece and optionally round its four longitudinal edges."""
    importlib.import_module("Part")
    importlib.import_module("PartDesign")

    if catalog.entryType(entry) != "Stock":
        raise ValueError("Select a Stock catalog entry.")
    spec = catalog.stockDimensions(application, entry)
    width = spec["stockWidth"] if width is None else width
    height = spec["stockHeight"]
    radius = spec["stockRadius"]
    if not all(isinstance(value, (int, float)) and math.isfinite(value) and value > 0 for value in (length, width, height)):
        raise ValueError("Finished stock dimensions must be positive lengths.")
    if radius >= min(width, height) / 2:
        raise ValueError("stockRadius must be less than half the finished width and height.")
    if parent is not None and (parent.Document is not document or model.classifyTarget(parent) != "assembly" or parent.isDerivedFrom("App::Link")):
        raise ValueError("Choose a source assembly in the active document for placement.")
    document.openTransaction("Catalog BOM Place Stock")
    try:
        if catalogSpreadsheet is not None:
            model.saveCatalogSpreadsheet(document, catalogSpreadsheet, manageTransaction=False)
        container = document.addObject("App::Part", "StockPart")
        container.Label = entry["PartNumber"]
        body = document.addObject("PartDesign::Body", "StockBody")
        container.addObject(body)
        box = body.newObject("PartDesign::AdditiveBox", "StockBox")
        box.Length, box.Width, box.Height = length, width, height
        body.Tip = box
        document.recompute()
        if radius > 0:
            edgeNames = []
            for edgeIndex, edge in enumerate(box.Shape.Edges, 1):
                if len(edge.Vertexes) == 2:
                    displacement = edge.Vertexes[1].Point - edge.Vertexes[0].Point
                    if abs(abs(displacement.x) - length) < 1e-6 and abs(displacement.y) < 1e-6 and abs(displacement.z) < 1e-6:
                        edgeNames.append(f"Edge{edgeIndex}")
            if len(edgeNames) != 4:
                raise ValueError("Could not identify the four longitudinal stock edges.")
            fillet = body.newObject("PartDesign::Fillet", "StockRounding")
            fillet.Base = (box, edgeNames)
            fillet.Radius = radius
            body.Tip = fillet
            document.recompute()
            if fillet.Shape.isNull() or "Invalid" in fillet.State:
                raise ValueError("The stock edge fillet could not be generated.")
            if box.ViewObject is not None:
                box.ViewObject.Visibility = False
        container.addProperty("App::PropertyString", "PartNumber", "Catalog BOM")
        container.addProperty("App::PropertyFloat", "PartQuantity", "Catalog BOM")
        container.PartNumber = entry["PartNumber"]
        container.PartQuantity = 1
        if parent is not None:
            parent.addObject(container)
        document.recompute()
        document.commitTransaction()
    except Exception:
        document.abortTransaction()
        raise
    return container