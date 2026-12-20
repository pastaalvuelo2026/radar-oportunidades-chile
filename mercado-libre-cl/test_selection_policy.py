"""Fixtures sintéticos: sin red, sin gastos ni cambios a Neon."""
import unittest
from category_agent import select_finalists, category_sample_summary
import selection_policy as policy


def item(i, sold=None, reviews=None, rating=None, catalog=None, **extra):
    return {"id": f"MLC{1000+i}", "product_id": catalog or f"MLC{i}",
            "sold_quantity": sold, "reviews_count": reviews, "rating": rating,
            "position": i, **extra}


class SelectionTests(unittest.TestCase):
    def test_blocked_ranking_three_counters_and_two_review_slots(self):
        rows = [item(1, 5000), item(2, 1500), item(3, 1000), item(4, 50, 500),
                item(5, 25, 300), item(6, 500, 10), item(7, 9000, 1000, is_ad=True)]
        selected = select_finalists([{"ok": False, "error": "blocked"}], rows)
        self.assertEqual([e["catalog"] for e in selected], ["MLC1","MLC2","MLC3","MLC4","MLC5"])
        self.assertEqual([e["selection_reason"] for e in selected[:3]],
                         ["contador acumulado observado en la muestra"]*3)

    def test_full_official_rank_retains_priority(self):
        rows = [item(i, 5000 if i == 6 else 5) for i in range(1,7)]
        ranking = [{"productId": f"MLC{i}", "position": i} for i in range(1,6)]
        self.assertEqual([e["catalog"] for e in select_finalists(ranking, rows)],
                         [e["catalog"] for e in select_finalists(ranking, rows, policy.LEGACY)])

    def test_catalog_dedup_not_sum_or_seller_sales(self):
        rows = [item(1, 500, catalog="MLC9"), item(2, 500, catalog="MLC9"), item(3, 900),
                item(4, None, seller_sales="+5000"), item(5, None, catalog="MLC12")]
        selected = select_finalists([], rows)
        self.assertEqual(selected[0]["catalog"], "MLC3")
        shared = next(e for e in selected if e["catalog"] == "MLC9")
        self.assertEqual(shared["sales_evidence"]["counter"], 500)
        self.assertNotIn("sales_evidence", next(e for e in selected if e["catalog"] == "MLC4"))
        self.assertEqual(len({e["catalog"] for e in selected}), len(selected))

    def test_unknown_zero_and_text_counter(self):
        rows = [item(1, 0), item(2, None, subtitle="Nuevo | +5 mil vendidos"),
                item(3, None), item(4, 1000), item(5, None)]
        selected = select_finalists([], rows)
        self.assertEqual(selected[0]["catalog"], "MLC2")
        self.assertEqual(selected[0]["sales_evidence"]["counter"], 5000)
        self.assertEqual(len(selected), 5)
        self.assertIsNone(policy.positive_counter(True))
        self.assertIsNone(policy.positive_counter("no sé"))

    def test_pin_old_plan_and_resume_without_new_selector(self):
        rows = [item(1, 5000), item(2, 1), item(3, 2)]
        pinned = [{"catalog": "MLC3"}, {"catalog": "MLC2"}]
        self.assertEqual([e["catalog"] for e in select_finalists([], rows, policy.LEGACY, pinned)],
                         ["MLC3", "MLC2"])
        self.assertTrue(policy.should_resume({"status":"partial", "selector_version":None}))
        self.assertTrue(policy.should_resume({"status":"partial", "selector_version":policy.CURRENT}))
        self.assertTrue(policy.should_resume({"status":"running"}))

    def test_summary_keeps_version_and_scope(self):
        rows = [item(1, 5000), item(2, 100)]
        selected = select_finalists([], rows)
        summary = category_sample_summary({"category_sample":rows}, [], selected)
        self.assertEqual(summary["selector_version"], policy.CURRENT)
        self.assertIn("no ranking oficial ni ventas mensuales", summary["scope"])
        self.assertEqual(summary["selection_plan"][0]["sales_evidence"]["listing"], "MLC1001")


if __name__ == "__main__":
    unittest.main()
