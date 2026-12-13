"""Collect and update Qt translation sources, including GUI-displayed errors."""

import ast
from pathlib import Path
import xml.etree.ElementTree as ElementTree

from freecad.catalogbom import bom, catalog


ROOT = Path(__file__).resolve().parents[1]
TRANSLATION_PATH = ROOT / "translations" / "CatalogBOM.ts"


def collectTranslationSources():
    """Return literal UI strings, catalog labels, report labels, and error templates."""
    sources = set()
    packagePath = ROOT / "freecad" / "catalogbom"
    for sourcePath in packagePath.glob("*.py"):
        syntaxTree = ast.parse(sourcePath.read_text(encoding="utf-8"), filename=str(sourcePath))
        for node in ast.walk(syntaxTree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "translate":
                if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                    sources.add(node.args[0].value)
            if not isinstance(node, ast.Raise) or not isinstance(node.exc, ast.Call):
                continue
            functionName = node.exc.func.id if isinstance(node.exc.func, ast.Name) else ""
            if functionName not in ("ValueError", "CatalogBOMError") or not node.exc.args:
                continue
            message = node.exc.args[0]
            if not isinstance(message, ast.Constant) or not isinstance(message.value, str):
                raise ValueError(
                    f"{sourcePath}:{node.lineno}: raised messages must use a literal translation template."
                )
            sources.add(message.value)

    sources.update(catalog.COLUMNS)
    sources.update(catalog.CATALOG_TYPES)
    sources.update(bom.REPORT_TYPES)
    sources.update(("New", "Changed", "Unchanged", "(new)", "Destination -> Source", "Transfer", "Action"))
    return sources


def updateTranslationCatalog():
    """Add missing source strings without deleting existing translator work."""
    tree = ElementTree.parse(TRANSLATION_PATH)
    context = next(
        context for context in tree.getroot().findall("context")
        if context.findtext("name") == "CatalogBOM"
    )
    messages = {}
    for message in context.findall("message"):
        sourceText = message.findtext("source")
        if sourceText:
            messages.setdefault(sourceText, message)
    for sourceText in sorted(collectTranslationSources() - messages.keys()):
        message = ElementTree.SubElement(context, "message")
        ElementTree.SubElement(message, "source").text = sourceText
        translation = ElementTree.SubElement(message, "translation")
        translation.set("type", "unfinished")
        messages[sourceText] = message
    for message in list(context.findall("message")):
        context.remove(message)
    for sourceText in sorted(messages):
        context.append(messages[sourceText])
    ElementTree.indent(tree, space="  ")
    tree.write(TRANSLATION_PATH, encoding="utf-8", xml_declaration=True)


if __name__ == "__main__":
    updateTranslationCatalog()
