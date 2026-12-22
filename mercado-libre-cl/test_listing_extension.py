"""Fixtures sintéticos de identidad y fichas parciales. Sin servicios externos."""
import unittest
from unittest.mock import patch, MagicMock

import selection_audit as selection
from listing_agent import listing_from_url, run_listing
from portal_data import project


class ListingExtensionTests(unittest.TestCase):
    def setUp(self):
        self.rows = [{"id": "MLC101", "title": "Producto", "price": 1200, "currency": "CLP",
                      "sold_quantity": 500}, {"id": "MLC102", "product_id": "MLC202", "sold_quantity": 50}]

    def test_typed_selection_and_pinned_recovery(self):
        entries = selection.category_entries([], self.rows)
        self.assertEqual([e["catalog"] for e in entries], ["listing:MLC101", "MLC202"])
        notes = [selection.selection_note(e) for e in entries]
        recovered = selection.category_entries([], self.rows + [{"id": "MLC103", "sold_quantity": 999}], notes)
        self.assertEqual([e["catalog"] for e in recovered], ["listing:MLC101", "MLC202"])

    def test_listing_has_no_catalog_or_reviews(self):
        entry = selection.category_entries([], self.rows)[0]
        result = selection.listing_analysis(entry, {"run_id": "fixture"})
        self.assertIsNone(result["catalog"])
        self.assertEqual(result["price_median_clp"], 1200)
        self.assertEqual(result["momentum_validated"], "no evaluable")
        self.assertEqual(result["sold_text"], "500")
        p = project({"catalog": "listing:MLC101", "analysis": result, "id": "fixture", "started_at": "2026-12-22"})
        self.assertIsNone(p["catalog"])
        self.assertEqual(p["subject_key"], "listing:MLC101")
        self.assertNotIn("/p/", p["url"])

    def test_listing_url_is_distinct(self):
        self.assertEqual(listing_from_url("https://articulo.mercadolibre.cl/MLC-101-producto"), "MLC101")
        self.assertIsNone(listing_from_url("https://www.mercadolibre.cl/p/MLC101"))
        self.assertIsNone(listing_from_url("https://evil.example/MLC-101"))

    def test_disabled_never_connects(self):
        with patch.dict("os.environ", {"FEATURE_LISTING_ANALYSIS": "false"}), patch("agent.connect") as connect:
            with self.assertRaises(ValueError):
                run_listing("https://articulo.mercadolibre.cl/MLC-101")
            connect.assert_not_called()

    def test_direct_reuses_saved_identity(self):
        db = MagicMock()
        db.__enter__.return_value = db
        db.execute.return_value.fetchone.side_effect = [
            {"payload": self.rows, "actor_run_id": "fixture", "captured_at": "2026-12-22"}, {"id": "fixture"}]
        with patch.dict("os.environ", {"FEATURE_LISTING_ANALYSIS": "true"}), patch("agent.connect", return_value=db), patch("agent.publish"):
            result = run_listing("https://articulo.mercadolibre.cl/MLC-101")
        self.assertEqual(result["cost_usd"], 0)
        self.assertEqual(result["subject_id"], "MLC101")
        self.assertIn("NULL,'listing'", db.execute.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
