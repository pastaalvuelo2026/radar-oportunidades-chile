"""Fixtures sintéticos: la evidencia de actividad no equivale a antigüedad."""
import unittest
from activity_evidence import catalog_activity


class ActivityTests(unittest.TestCase):
    def test_earliest_only_chile_same_catalog_before_capture(self):
        def review(i, date, country="CL", catalog="MLC1"):
            return {"id": str(i), "publishedAt": date, "authorCountry": country, "productId": catalog}
        reviews = [review(1, "2026-11-01T00:00:00Z"), review(2, "2026-09-01T00:00:00Z"),
                   review(3, "2026-08-01T00:00:00Z", "AR"), review(4, "2026-07-01T00:00:00Z", catalog="MLC2"),
                   review(5, "2026-12-21T00:00:00Z")]
        ref = {"source": "reviews", "run_id": "fixture", "captured_at": "2026-12-20T18:00:00Z"}
        result = catalog_activity("MLC1", {"reviews": reviews}, [ref], "2026-12-20T19:00:00Z")
        self.assertEqual(result["earliest_cl_review_in_capture"], "2026-09-01T00:00:00+00:00")
        self.assertEqual(result["listing_created_at"], "no sé")
        self.assertEqual(result["observed_cl_reviews_in_capture"], 2)

    def test_capture_after_analysis_not_used(self):
        ref = {"source": "reviews", "captured_at": "2026-12-21T00:00:00Z"}
        result = catalog_activity("MLC1", {}, [ref], "2026-12-20T00:00:00Z")
        self.assertEqual(result["earliest_cl_review_in_capture"], "no sé")
        self.assertEqual(result["listing_age"], "no evaluable")


if __name__ == "__main__":
    unittest.main()
