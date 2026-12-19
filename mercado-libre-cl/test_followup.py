"""Datos sintéticos exclusivamente para pruebas de seguimiento."""
import unittest
from datetime import datetime, timedelta, timezone
from followup import due_at, momentum, compare, commercial_stage, coverage_verified, trend_comparison, scheduled_allowed

UTC = timezone.utc


class FollowupTests(unittest.TestCase):
    def test_due_after_full_seven_days(self):
        t = datetime(2026, 12, 19, 4, tzinfo=UTC)
        self.assertEqual(due_at(t), t + timedelta(days=7))

    def test_momentum_requires_coverage_and_chilean_sample(self):
        self.assertEqual(momentum([20, 10, 5], False)["status"], "observado provisional")
        self.assertEqual(momentum([20, 10, 5], True)["status"], "validado")
        self.assertEqual(momentum([12, 10, 5], True)["status"], "observado provisional")
        self.assertEqual(momentum([10, 0, 3], True)["status"], "no evaluable")

    def test_threshold_boundaries_and_single_change(self):
        self.assertEqual(momentum([13, 10, 10], True)["direction"], "Estable")
        self.assertEqual(momentum([7, 10, 20], True)["direction"], "Estable")
        self.assertFalse(momentum([20, 10, 20], True)["repeated_acceleration"])

    def test_comparison_scopes_and_sellers(self):
        old = {"rank": 8, "rank_scope": "A", "sellers": ["1", "2"], "price": 100,
               "currency": "CLP", "review_ids": ["r1"], "sold": "100 vendidos", "listing": "L", "sold_scope": "publicación"}
        new = {"rank": 4, "rank_scope": "A", "sellers": ["2", "3"], "price": 120,
               "currency": "CLP", "review_ids": ["r1", "r2"], "sold": "200 vendidos", "listing": "L", "sold_scope": "publicación"}
        result = compare(old, new)
        self.assertEqual(result["rank_change"], 4)
        self.assertEqual(result["first_observed_sellers"], ["3"])
        self.assertEqual(result["new_review_ids"], 1)
        self.assertEqual(result["price_change_pct"], 20)
        self.assertTrue(result["sold_comparable"])
        new["rank_scope"], new["listing"] = "B", "OTHER"
        self.assertIsNone(compare(old, new)["rank_change"])
        self.assertFalse(compare(old, new)["sold_comparable"])

    def test_missing_is_unknown(self):
        result = compare({}, {})
        self.assertIsNone(result["new_review_ids"])
        self.assertIsNone(result["first_observed_sellers"])
        self.assertIsNone(result["price_change_pct"])
        self.assertEqual(commercial_stage({}), "No evaluable")

    def test_coverage_requires_complete_matching_windows(self):
        t = datetime(2026, 12, 19, 4, tzinfo=UTC)
        proof = {"catalog": "X", "method": "auditoría sintética", "pagination_complete": True,
                 "windows": [{"start": (t - timedelta(days=30*(i+1))).isoformat(),
                              "end": (t - timedelta(days=30*i)).isoformat(), "complete": True}
                             for i in range(3)]}
        self.assertTrue(coverage_verified(proof, "X", t))
        self.assertFalse(coverage_verified(proof, "Y", t))
        proof["windows"][1]["complete"] = False
        self.assertFalse(coverage_verified(proof, "X", t))

    def test_trends_require_same_chilean_concept_and_period(self):
        a = {"trends": [{"url": "https://trends.google.com/trends/explore?geo=CL&q=perro&date=today+3-m"}]}
        b = {"trends": [{"url": "https://trends.google.com/trends/explore?geo=PE&q=perro&date=today+3-m"}]}
        self.assertEqual(trend_comparison(a, b)["status"], "no sé")
        self.assertIn("mismo concepto", trend_comparison(a, a)["status"])

    def test_stage_requires_more_than_one_increase(self):
        m = momentum([20, 10, 10], True)
        self.assertEqual(commercial_stage({"momentum": m, "rank_improved": True}), "No evaluable")
        m = momentum([40, 20, 10], True)
        self.assertEqual(commercial_stage({"momentum": m, "rank_improved": True}), "Aceleración")

    def test_schedule_only_runs_in_acceptance_window(self):
        self.assertFalse(scheduled_allowed(datetime(2026, 12, 25, tzinfo=UTC)))
        self.assertTrue(scheduled_allowed(datetime(2026, 12, 26, 5, tzinfo=UTC)))
        self.assertFalse(scheduled_allowed(datetime(2027, 12, 26, 5, tzinfo=UTC)))


if __name__ == "__main__":
    unittest.main()
