"""Fixtures sintéticos para clasificar muestras y series."""
import unittest
from datetime import datetime, timezone, timedelta
from market_context import concept_for, comparable, competition_stats, trends_summary, catalog_rows, compatible_context


class MarketContextTests(unittest.TestCase):
    def test_shared_pet_clipper_concept(self):
        titles = ["Maquina Corta Pelo Mascotas Perro Gato Kit Completo - Petpal Negro",
                  "Cortadora de pelo para mascotas KOBA Kit de aseo para mascota color negro",
                  "Maquina Corta Pelo Perros Cortadora Usb Accesorios Gatos Doradonegro - 262189"]
        concepts = [concept_for(t) for t in titles]
        self.assertEqual(len({x["key"] for x in concepts}), 1)
        self.assertNotIn("KOBA", concepts[1]["terms"])

    def test_accessory_filter(self):
        c = concept_for("Cortadora de pelo para mascotas")
        self.assertTrue(comparable({"id": "1", "title": "Máquina cortadora de pelo para perros y gatos"}, c))
        self.assertFalse(comparable({"id": "2", "title": "Repuesto cuchilla cortadora pelo perro"}, c))
        self.assertFalse(comparable({"id": "3", "title": "Champú para perros y gatos"}, c))
        self.assertFalse(comparable({"id": "4", "title": "Afeitadora para patas de mascotas"}, c))

    def test_stats_deduplicate_and_unknown(self):
        rows = [{"id": "1", "seller_id": "A", "price": 100, "currency": "CLP", "is_fulfillment": True, "is_ad": False},
                {"id": "1", "seller_id": "A", "price": 100, "currency": "CLP"},
                {"id": "2", "seller_id": "B", "price": 200, "currency": "CLP", "is_ad": True},
                {"id": "3", "price": 300, "currency": "CLP"}]
        s = competition_stats(rows)
        self.assertEqual(s["publications"], 3)
        self.assertEqual(s["seller_coverage_pct"], 66.67)
        self.assertEqual(competition_stats([])["top1_pct"], "no sé")
        self.assertEqual(s["median_clp"], 200)

    def test_trends_insufficient_is_unknown(self):
        self.assertEqual(trends_summary({"interestOverTime_timelineData": []}, "concepto")["direction"], "no evaluable")

    def test_catalog_offers_keep_identity(self):
        rows = [{"id": "1", "product_id": "X", "offers": [{"itemId": "2", "sellerId": "S"},
                                                            {"id": "3", "product_id": "Y"}]}]
        self.assertEqual({x["id"] for x in catalog_rows("X", rows)}, {"1", "2"})
        merged = catalog_rows("X", [{"id": "1", "product_id": "X", "seller_id": None},
                                    {"id": "1", "product_id": "X", "seller_id": "S"}])
        self.assertEqual(merged[0]["seller_id"], "S")

    def test_sparse_trends_are_not_evaluable(self):
        now = datetime(2026, 12, 19, tzinfo=timezone.utc)
        points = [{"time": str(int((now - timedelta(days=i)).timestamp())),
                   "value": [50], "hasData": [i % 5 == 0]} for i in range(90)]
        self.assertEqual(trends_summary({"interestOverTime_timelineData": points}, "concepto", 90, now)
                         ["direction"], "no evaluable")

    def test_method_changes_require_new_baseline(self):
        a = {"catalog": "X", "concept": "clipper", "methodology": "v1"}
        self.assertTrue(compatible_context(a, dict(a)))
        self.assertFalse(compatible_context(a, dict(a, methodology="v2")))
        self.assertFalse(compatible_context(a, dict(a, catalog="Y")))


if __name__ == "__main__":
    unittest.main()
