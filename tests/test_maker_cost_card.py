import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, "src")

from maker_cost_card import calculate_card, calculate_material, main, render_markdown, serialise


SOURCE = {
    "product": "Брошь из дерева",
    "currency": "RUB",
    "batch_size": 4,
    "materials": [
        {"name": "Заготовка", "purchase_price": 600, "purchase_quantity": 6, "used_per_unit": 1, "waste_percent": 5},
        {"name": "Лак", "purchase_price": 300, "purchase_quantity": 100, "used_per_unit": 8},
    ],
    "labor": {"hours_per_unit": 0.5, "hourly_rate": 700},
    "packaging_per_unit": 25,
    "overhead_percent": 10,
    "price_strategy": "margin",
    "target_percent": 40,
}


class MakerCostCardTests(unittest.TestCase):
    def test_includes_waste_in_material_cost(self):
        item = calculate_material(SOURCE["materials"][0])
        self.assertEqual(str(item["cost_per_unit"]), "105.00")

    def test_calculates_unit_and_batch_costs_with_margin(self):
        card = calculate_card(SOURCE)
        self.assertEqual(str(card["unit"]["cost"]), "554.40")
        self.assertEqual(str(card["unit"]["suggested_price"]), "924.00")
        self.assertEqual(str(card["batch"]["suggested_revenue"]), "3696.00")

    def test_calculates_markup_strategy(self):
        source = {**SOURCE, "price_strategy": "markup", "target_percent": 50}
        self.assertEqual(str(calculate_card(source)["unit"]["suggested_price"]), "831.60")

    def test_rejects_margin_at_or_above_one_hundred(self):
        with self.assertRaisesRegex(ValueError, "меньше 100"):
            calculate_card({**SOURCE, "target_percent": 100})

    def test_rejects_zero_purchase_quantity(self):
        invalid = {**SOURCE, "materials": [{**SOURCE["materials"][0], "purchase_quantity": 0}]}
        with self.assertRaisesRegex(ValueError, "больше нуля"):
            calculate_card(invalid)

    def test_renders_markdown_and_serialises_decimal_values(self):
        card = calculate_card(SOURCE)
        self.assertIn("Карта себестоимости", render_markdown(card))
        self.assertEqual(serialise(card)["unit"]["cost"], "554.40")

    def test_cli_writes_json_report(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "card.json"
            output = Path(directory) / "report.json"
            source.write_text(json.dumps(SOURCE, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(main([str(source), "--format", "json", "--output", str(output)]), 0)
            self.assertEqual(json.loads(output.read_text(encoding="utf-8"))["product"], "Брошь из дерева")


if __name__ == "__main__":
    unittest.main()
