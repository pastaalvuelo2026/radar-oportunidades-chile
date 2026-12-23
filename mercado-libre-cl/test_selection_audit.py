"""Fixtures sintéticos. No ejecutan actores ni acceden a Neon."""
import os
import unittest
from unittest.mock import patch

from category_agent import select_finalists, category_sample_summary
from selection_audit import identity, audit, preview_selection
import selection_policy as policy


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            {"id": "MLC101", "sold_quantity": 500, "position": 1},
            {"id": "MLC102", "product_id": "MLC202", "sold_quantity": 50},
            {"id": "MLC103", "product_id": "MLC203", "sold_quantity": 25},
            {"id": "MLC104", "sold_quantity": 9000, "is_ad": True},
        ]

    def test_identity_is_typed(self):
        self.assertEqual(identity(self.rows[0]), {"subject_type": "listing", "subject_id": "MLC101",
                         "catalog_id": None, "listing_id": "MLC101"})
        self.assertEqual(identity(self.rows[1])["catalog_id"], "MLC202")
        self.assertIsNone(identity({"seller_id": "MLC999", "user_product_id": "MLCU999"}))

    def test_v2_unchanged_and_audit_explains(self):
        chosen = select_finalists([], self.rows)
        self.assertEqual([e["catalog"] for e in chosen], ["MLC202", "MLC203"])
        a = audit(self.rows, chosen, policy.CURRENT)
        self.assertEqual([r["reason"] for r in a["rows"]][0], "catálogo no identificado")
        self.assertEqual(a["rows"][-1]["reason"], "publicación patrocinada")

    def test_v3_preview_uses_listing_without_inventing_catalog(self):
        chosen = preview_selection([], self.rows)
        self.assertEqual(chosen[0]["subject_type"], "listing")
        self.assertIsNone(chosen[0]["catalog_id"])
        self.assertEqual(len(chosen), 3)
        self.assertNotIn("MLC104", [e["subject_id"] for e in chosen])

    def test_v3_rank_priority_and_catalog_dedup(self):
        rows = self.rows + [{"id": "MLC105", "product_id": "MLC202", "sold_quantity": 1000}]
        chosen = preview_selection([{"productId": "MLC203", "position": 1}], rows)
        self.assertEqual(chosen[0]["subject_id"], "MLC203")
        self.assertEqual(sum(e["subject_id"] == "MLC202" for e in chosen), 1)

    def test_audit_opt_in_does_not_change_selection(self):
        chosen = select_finalists([], self.rows)
        with patch.dict(os.environ, {"FEATURE_SELECTION_AUDIT": "true"}):
            summary = category_sample_summary({"category_sample": self.rows}, [], chosen)
        self.assertEqual(summary["selection_audit"]["observed"], 4)
        self.assertEqual(len(chosen), 2)
        with patch.dict(os.environ, {"FEATURE_SELECTION_AUDIT": "false"}):
            self.assertNotIn("selection_audit", category_sample_summary({"category_sample": self.rows}, [], chosen))

    def test_duplicate_listing(self):
        chosen = select_finalists([], self.rows)
        a = audit(self.rows + [self.rows[1]], chosen, policy.CURRENT)
        self.assertEqual(a["rows"][-1]["reason"], "publicación duplicada en la muestra")


if __name__ == "__main__":
    unittest.main()
