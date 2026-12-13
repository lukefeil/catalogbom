"""Live part-container dimensions sourced from one nested Part Design Body."""

from . import model
from .errors import CatalogBOMError


DIMENSION_AXES = (("Length", "XLength"), ("Width", "YLength"), ("Height", "ZLength"))


def partContainer(target):
    """Keep dimensions on the source part container, never on an assembly instance."""
    container = target
    if target.isDerivedFrom("App::Link"):
        if getattr(target, "ElementCount", 0):
            raise ValueError("Select an individual part container, not a link array.")
        container = target.getLinkedObject(True)
        if container is None or container is target:
            raise ValueError("The selected link has no valid part container source.")
    if not container.isDerivedFrom("App::Part") or model.classifyTarget(container) != "part":
        raise ValueError("Load Dimensions requires a part container, not a Body, feature, or assembly.")
    return container


def nestedBody(container):
    """Find a single owned Body, excluding linked geometry and nested assemblies."""
    pendingObjects = list(container.Group)
    visitedNames = set()
    bodies = []
    while pendingObjects:
        child = pendingObjects.pop()
        if child.Name in visitedNames:
            continue
        visitedNames.add(child.Name)
        if child.Document is not container.Document or child.isDerivedFrom("App::Link"):
            continue
        if child.isDerivedFrom("PartDesign::Body"):
            bodies.append(child)
        elif child.isDerivedFrom("App::Part"):
            if model.classifyTarget(child) == "part":
                pendingObjects.extend(child.Group)
        elif child.isDerivedFrom("App::DocumentObjectGroup"):
            pendingObjects.extend(child.Group)
    if len(bodies) != 1:
        raise ValueError("The part container must contain exactly one nested Part Design Body.")
    return bodies[0]


def measureStock(target):
    """Read final-feature bounds at report time without adding model properties."""
    container = partContainer(target)
    body = nestedBody(container)
    if body.Tip is None or body.Tip.Shape.isNull() or not body.Tip.Shape.Solids:
        raise ValueError("Stock requires one Body with a valid final solid feature.")
    bounds = body.Tip.Shape.BoundBox
    return {name: float(getattr(bounds, axis)) for name, axis in DIMENSION_AXES}


def loadDimensions(target):
    """Create native unit-aware properties and live expressions in one transaction."""
    container = partContainer(target)
    body = nestedBody(container)
    if body.Shape.isNull() or not body.Shape.Solids:
        raise ValueError("The nested Body must contain valid solid geometry.")
    if body.Tip is None or body.Tip.Shape.isNull() or not body.Tip.Shape.Solids:
        raise ValueError("The nested Body must have a valid final feature (Tip).")
    expressions = {propertyName: f"{body.Name}.Tip.Shape.BoundBox.{axisName}"
                   for propertyName, axisName in DIMENSION_AXES}
    legacyExpressions = {propertyName: f"{body.Name}.Shape.BoundBox.{axisName}"
                         for propertyName, axisName in DIMENSION_AXES}
    existingExpressions = dict(container.ExpressionEngine)
    for propertyName, expressionText in expressions.items():
        if propertyName not in container.PropertiesList:
            continue
        if container.getTypeIdOfProperty(propertyName) != "App::PropertyLength":
            raise CatalogBOMError(
                "{propertyName} already exists with an incompatible property type.",
                propertyName=propertyName,
            )
        editorMode = container.getEditorMode(propertyName)
        if editorMode == 1 or (isinstance(editorMode, (list, tuple)) and "ReadOnly" in editorMode):
            raise CatalogBOMError("{propertyName} is read-only on the part container.", propertyName=propertyName)
        if existingExpressions.get(propertyName) not in (None, expressionText, legacyExpressions[propertyName]):
            raise CatalogBOMError(
                "{propertyName} already has another expression; it will not be overwritten.",
                propertyName=propertyName,
            )
    document = container.Document
    document.openTransaction("Catalog BOM Load Dimensions")
    try:
        for propertyName, expressionText in expressions.items():
            if propertyName not in container.PropertiesList:
                container.addProperty("App::PropertyLength", propertyName, "Catalog BOM")
            container.setGroupOfProperty(propertyName, "Catalog BOM")
            container.setExpression(propertyName, expressionText)
        document.recompute()
        if "Invalid" in container.State:
            raise CatalogBOMError(
                "Dimension expressions could not be evaluated: {status}",
                status=container.getStatusString(),
            )
        document.commitTransaction()
    except Exception:
        document.abortTransaction()
        raise
    return container