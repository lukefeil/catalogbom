"""Publication metadata checks that do not require a FreeCAD runtime."""

from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ElementTree


ROOT = Path(__file__).resolve().parents[1]
NAMESPACE = "{https://wiki.freecad.org/Package_Metadata}"


class PackageMetadataTests(unittest.TestCase):
    def test_package_metadata_matches_workbench_version_and_license(self):
        packagePath = ROOT / "package.xml"
        root = ElementTree.parse(packagePath).getroot()

        self.assertEqual(root.tag, NAMESPACE + "package")
        self.assertEqual(root.findtext(NAMESPACE + "name"), "CatalogBOM")
        self.assertEqual(root.findtext(NAMESPACE + "date"), "2026-12-08")
        maintainer = root.find(NAMESPACE + "maintainer")
        self.assertEqual(maintainer.attrib.get("email"), "janssenlukas88@gmail.com")

        initText = (ROOT / "freecad" / "catalogbom" / "__init__.py").read_text(encoding="utf-8")
        version = root.findtext(NAMESPACE + "version")
        self.assertIn(f'__version__ = "{version}"', initText)

        licenses = root.findall(NAMESPACE + "license")
        self.assertEqual({licenseElement.text for licenseElement in licenses}, {"MIT"})
        licenseFiles = {licenseElement.attrib.get("file") for licenseElement in licenses}
        self.assertEqual(licenseFiles, {"LICENSE-Code", "LICENSE-Assets"})
        self.assertTrue(all((ROOT / licenseFile).is_file() for licenseFile in licenseFiles))

        icon = root.findtext(NAMESPACE + "icon")
        self.assertTrue((ROOT / icon).is_file())

        workbench = root.find(NAMESPACE + "content/" + NAMESPACE + "workbench")
        self.assertIsNotNone(workbench)
        self.assertEqual(workbench.findtext(NAMESPACE + "classname"), "CatalogBOMWorkbench")
        self.assertIsNone(workbench.find(NAMESPACE + "subdirectory"))
        self.assertTrue((ROOT / workbench.findtext(NAMESPACE + "icon")).is_file())

    def test_gui_translation_sources_are_in_qt_catalog(self):
        from freecad.catalogbom import bom, catalog

        packagePath = ROOT / "freecad" / "catalogbom"
        sourceStrings = set()
        for sourcePath in packagePath.glob("*.py"):
            sourceText = sourcePath.read_text(encoding="utf-8")
            sourceStrings.update(re.findall(r'translate\("([^\"]+)"', sourceText))
        sourceStrings.update(catalog.COLUMNS)
        sourceStrings.update(catalog.CATALOG_TYPES)
        sourceStrings.update(bom.REPORT_TYPES)
        sourceStrings.update(("New", "Changed", "Unchanged", "(new)", "Destination -> Source", "Transfer", "Action"))

        translationRoot = ElementTree.parse(ROOT / "translations" / "CatalogBOM.ts").getroot()
        catalogStrings = {
            message.findtext("source")
            for message in translationRoot.findall(".//message")
        }
        self.assertTrue(sourceStrings <= catalogStrings, sorted(sourceStrings - catalogStrings))


if __name__ == "__main__":
    unittest.main()
