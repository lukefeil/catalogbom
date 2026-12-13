"""Cross-cut planner tests without FreeCAD or third-party dependencies."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from freecad.catalogbom.stock import planCuts, planPanels
from freecad.catalogbom import bom, catalog


class StockTests(unittest.TestCase):
    def test_longest_first_and_first_usable_offcut(self):
        result = planCuts(100, 3, [30, 60, 35])
        self.assertEqual([cut["demandIndex"] for cut in result["allocations"]], [1, 2, 0])
        self.assertEqual([cut["stockPiece"] for cut in result["allocations"]], [1, 2, 1])
        self.assertEqual([piece["remaining"] for piece in result["pieces"]], [4, 62])

    def test_exact_stock_fit_requires_no_crosscut_kerf(self):
        result = planCuts(100, 3, [60, 34])
        self.assertEqual(len(result["pieces"]), 1)
        self.assertEqual(result["pieces"][0]["remaining"], 0)
        full = planCuts(100, 3, [100])
        self.assertEqual(full["unfulfilled"], [])
        self.assertEqual(full["allocations"][0]["kerf"], 0)

    def test_exact_offcut_fit_requires_no_second_cut(self):
        plan = planCuts(100, 3, [60, 37])
        self.assertEqual(len(plan["pieces"]), 1)
        self.assertEqual([cut["kerf"] for cut in plan["allocations"]], [3, 0])
        self.assertEqual(plan["pieces"][0]["remaining"], 0)

    def test_trim_is_applied_to_each_end(self):
        result = planCuts(100, 3, [80], endTrim=5)
        self.assertEqual(result["pieces"][0]["remaining"], 7)

    def test_invalid_lengths_are_rejected(self):
        for arguments in ((0, 3, [1]), (100, -1, [1]), (100, 3, [float("nan")]), (100, 3, [0])):
            with self.subTest(arguments=arguments), self.assertRaises(ValueError):
                planCuts(*arguments)

    def test_empty_demand_uses_no_stock(self):
        self.assertEqual(planCuts(100, 3, [])["pieces"], [])


def makeNode(name, kind="Part", children=None, linked=None, **properties):
    document = SimpleNamespace(Name="Model")
    node = SimpleNamespace(Name=name, Document=document, Group=children or [], Type="Assembly" if kind == "Assembly" else "Part", PropertiesList=[], **properties)
    node.isDerivedFrom = lambda typeId: typeId == {"Part": "App::Part", "Assembly": "Assembly::AssemblyObject", "Link": "App::Link"}[kind]
    node.getLinkedObject = lambda recursive: linked
    node.ElementCount = 0
    node.Scale = 1
    return node


class BOMTests(unittest.TestCase):
    def test_repeated_subassemblies_are_counted_per_occurrence(self):
        part = makeNode("Cut", PartNumber="STOCK", Length=30, Width=20, Height=3)
        subassembly = makeNode("Sub", "Assembly", [part])
        link = makeNode("SubInstance", "Link", linked=subassembly)
        root = makeNode("Root", "Assembly", [subassembly, link])
        demands = bom.collectDemand(root)
        self.assertEqual(len(demands), 2)
        self.assertEqual([demand["path"] for demand in demands], ["Root/Sub/Cut", "Root/SubInstance/Cut"])

    def test_parent_assembly_assignment_is_optional(self):
        root = makeNode("Root", "Assembly", PartNumber="PRODUCT", PartQuantity=2)
        self.assertEqual(bom.collectDemand(root), [])
        self.assertEqual(bom.collectDemand(root, includeAssemblies=True)[0]["quantity"], 2)

    def test_resawing_demand_is_not_counted_as_feasible_stock(self):
        entry = {name: "" for name in catalog.COLUMNS}
        entry.update(PartNumber="STOCK", Type="Stock", Unit="pcs", stockLength="100", stockWidth="20", stockHeight="3", toolingTakeoff="3")
        root = makeNode("Part", PartNumber="STOCK", Length=50, Width=10, Height=2)
        with patch.object(catalog, "stockDimensions", return_value={name: float(entry[name] or 0) for name in catalog.LENGTH_COLUMNS}), patch.object(catalog, "stockUnitScale", return_value=None):
            result = bom.calculate(None, [entry], bom.collectDemand(root))
        self.assertEqual(result["purchase"], [])
        self.assertIn("resawing", result["issues"][0][2])

    def test_unknown_catalog_keys_are_reported(self):
        root = makeNode("Part", PartNumber="UNKNOWN")
        result = bom.calculate(None, [], bom.collectDemand(root))
        self.assertEqual(result["purchase"], [])
        self.assertIn("Missing catalog", result["issues"][0][2])


class PanelTests(unittest.TestCase):
    def test_full_length_panel_and_exact_offcut(self):
        full = planPanels(1219.2, 100, 3, [(1219.2, 100)])
        self.assertEqual(full["unfulfilled"], [])
        self.assertEqual(full["allocations"][0]["kerf"], 0)
        plan = planPanels(100, 50, 3, [(60, 50), (37, 50)])
        self.assertEqual(len(plan["pieces"]), 1)
        self.assertEqual([cut["kerf"] for cut in plan["allocations"]], [3, 0])

    def test_strips_reuse_length_but_discard_width(self):
        plan = planPanels(100, 50, 2, [(60, 20), (30, 15)])
        self.assertEqual(len(plan["pieces"]), 1)
        self.assertEqual([cut["remaining"] for cut in plan["allocations"]], [38, 6])
        self.assertEqual(plan["allocations"][0]["discardedWidth"], 28)

    def test_rotation_when_width_does_not_fit(self):
        plan = planPanels(100, 50, 2, [(30, 60)])
        self.assertTrue(plan["allocations"][0]["rotated"])
        self.assertEqual(plan["allocations"][0]["length"], 60)

    def test_cannot_fit_or_rip_inside_kerf(self):
        plan = planPanels(100, 50, 2, [(60, 60), (30, 49)])
        self.assertEqual(len(plan["unfulfilled"]), 2)


class PackageTests(unittest.TestCase):
    def test_rounding_happens_after_aggregation(self):
        entry = {name: "" for name in catalog.COLUMNS}
        entry.update(PartNumber="BOLT", Type="Standard", Unit="pcs", packageSize="10")
        demands = bom.collectDemand(makeNode("Root", "Assembly", [
            makeNode("First", PartNumber="BOLT", PartQuantity=7),
            makeNode("Second", PartNumber="BOLT", PartQuantity=4),
        ]))
        result = bom.calculate(None, [entry], demands)
        self.assertEqual(result["purchase"], [("BOLT", "Standard", "packages", 2)])
        self.assertEqual(result["packageDetails"]["BOLT"], {"required": 11, "unit": "pcs", "size": 10, "supplied": 20, "surplus": 9})

    def test_small_demands_share_a_package(self):
        entry = {"PartNumber": "PART", "Type": "Part", "Unit": "pcs", "packageSize": "3"}
        root = makeNode("Root", "Assembly", [makeNode("A", PartNumber="PART"), makeNode("B", PartNumber="PART")])
        self.assertEqual(bom.calculate(None, [entry], bom.collectDemand(root))["purchase"][0][3], 1)

    def test_fractional_units_and_exact_decimal_totals(self):
        entry = {"PartNumber": "GLUE", "Type": "Standard", "Unit": "oz", "packageSize": "0.3"}
        root = makeNode("Root", "Assembly", [makeNode("A", PartNumber="GLUE", PartQuantity=0.1), makeNode("B", PartNumber="GLUE", PartQuantity=0.2)])
        self.assertEqual(bom.calculate(None, [entry], bom.collectDemand(root))["purchase"][0][3], 1)

    def test_invalid_and_legacy_package_sizes(self):
        self.assertEqual(catalog.packageSize({}), 1)
        for value in ("0", "-1", "nan", "inf", "text"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                catalog.packageSize({"packageSize": value})
        with self.assertRaises(ValueError):
            catalog.packageSize({"packageSize": "1.5", "Unit": "pcs"})


class PriceTests(unittest.TestCase):
    def test_package_price_uses_rounded_package_count(self):
        entry = {"PartNumber": "BOLT", "Type": "Standard", "Unit": "pcs", "packageSize": "10", "Price": "4.99"}
        root = makeNode("Bolt", PartNumber="BOLT", PartQuantity=11)
        result = bom.calculate(None, [entry], bom.collectDemand(root))
        self.assertEqual(result["pricing"]["BOLT"]["total"], 9.98)
        self.assertEqual(result["pricedSubtotal"], 9.98)

    def test_unknown_price_differs_from_free(self):
        entry = {"PartNumber": "PART", "Type": "Part", "Unit": "pcs", "Price": ""}
        demands = bom.collectDemand(makeNode("Part", PartNumber="PART"))
        result = bom.calculate(None, [entry], demands)
        self.assertEqual(result["pricing"]["PART"]["total"], "")
        self.assertEqual(result["unpricedCount"], 1)
        entry["Price"] = "0"
        result = bom.calculate(None, [entry], demands)
        self.assertEqual(result["pricing"]["PART"]["total"], 0)
        self.assertEqual(result["unpricedCount"], 0)

    def test_bad_prices_are_rejected(self):
        for value in ("-1", "NaN", "Infinity", "$12"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                catalog.price({"Price": value})

    def test_out_of_range_price_does_not_abort_report_calculation(self):
        entry = {"PartNumber": "PART", "Type": "Part", "Unit": "pcs", "Price": "1e100"}
        result = bom.calculate(None, [entry], bom.collectDemand(makeNode("Part", PartNumber="PART")))
        self.assertEqual(result["unpricedCount"], 1)
        self.assertIn("supported range", result["pricing"]["PART"]["status"])


if __name__ == "__main__":
    unittest.main()