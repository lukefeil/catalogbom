"""Publication metadata checks that do not require a FreeCAD runtime."""

from pathlib import Path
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

        licenseElement = root.find(NAMESPACE + "license")
        self.assertEqual(licenseElement.text, "MIT")
        self.assertEqual(licenseElement.attrib.get("file"), "LICENSE")
        self.assertTrue((ROOT / licenseElement.attrib["file"]).is_file())

        icon = root.findtext(NAMESPACE + "icon")
        self.assertTrue((ROOT / icon).is_file())

        workbench = root.find(NAMESPACE + "content/" + NAMESPACE + "workbench")
        self.assertIsNotNone(workbench)
        self.assertEqual(workbench.findtext(NAMESPACE + "classname"), "CatalogBOMWorkbench")
        self.assertIsNone(workbench.find(NAMESPACE + "subdirectory"))
        self.assertTrue((ROOT / workbench.findtext(NAMESPACE + "icon")).is_file())


if __name__ == "__main__":
    unittest.main()
