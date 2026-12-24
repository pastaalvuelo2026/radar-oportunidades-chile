"""Fixtures sintéticos para identidad, país, caché y seguridad del respaldo."""
import os
import unittest
from unittest.mock import MagicMock, patch
import neuro_enrichment as neuro
import listing_reviews

SUBJECT = "MLC2348118716"


def row(**changes):
    base = {"id": 123, "reviewId": 123, "productId": SUBJECT,
            "itemId": SUBJECT, "catalogProductId": "MLC2082263725",
            "siteId": "MLC", "country": "CL", "reviewCountry": None,
            "reviewDate": "2026-12-17T01:45:37Z", "rating": 5}
    return dict(base, **changes)


class NeuroTests(unittest.TestCase):
    def test_country_is_author_only(self):
        result = neuro.normalize_review(row(), SUBJECT)
        self.assertIsNone(result["authorCountry"])
        self.assertEqual(neuro.normalize_review(row(reviewCountry="Chile"), SUBJECT)["authorCountry"], "Chile")

    def test_identity_and_dates(self):
        for changes in ({"productId": "MLC111"}, {"itemId": "MLC111"},
                        {"siteId": "MLA"}, {"reviewId": 999}, {"reviewDate": None}):
            self.assertIsNone(neuro.normalize_review(row(**changes), SUBJECT))
        self.assertEqual(neuro.normalize_review(row(), SUBJECT)["id"], "123")

    def test_original_is_unchanged_and_duplicates_removed(self):
        original = {"payload": [row(), row(), row(productId="MLC111")], "source": neuro.SOURCE}
        result = neuro.adapted_capture(original, SUBJECT)
        self.assertEqual(len(result["payload"]), 1)
        self.assertEqual(len(original["payload"]), 3)
        self.assertEqual(original["payload"][0]["reviewDate"], "2026-12-17T01:45:37Z")

    def test_feature_off_does_not_call_actor(self):
        with patch.dict(os.environ, {"FEATURE_NEURO_REVIEWS": "false"}), patch("agent.extract") as extract:
            self.assertIsNone(neuro.capture_listing(MagicMock(), "fixture", SUBJECT)[0])
            extract.assert_not_called()

    def test_pricing_rejection_stops_before_reservation(self):
        with patch.dict(os.environ, {"FEATURE_NEURO_REVIEWS": "true", "APIFY_TOKEN": "fixture"}), \
             patch("agent.verify_pricing", side_effect=ValueError), patch("agent.reserve") as reserve, \
             patch("agent.extract") as extract:
            db = MagicMock()
            db.execute.return_value.fetchone.return_value = None
            self.assertIsNone(neuro.capture_listing(db, "fixture", SUBJECT)[0])
            reserve.assert_not_called()
            extract.assert_not_called()

    def test_primary_remains_preferred(self):
        with patch.dict(os.environ, {"FEATURE_NEURO_REVIEWS": "true"}), \
             patch("listing_reviews._enrich_primary", return_value=({"listing_review_evidence": {"accepted_unique": 1}}, [], [])), \
             patch("neuro_enrichment.capture_listing") as capture:
            listing_reviews.enrich(MagicMock(), "fixture", SUBJECT, {})
            capture.assert_not_called()

    def test_explicit_chile_url_and_sort(self):
        p = neuro.params(SUBJECT)
        self.assertIn("MLC-2348118716", p["productUrls"][0])
        self.assertEqual(p["sort"], "dateCreated")
        self.assertEqual(p["productIds"], [])
