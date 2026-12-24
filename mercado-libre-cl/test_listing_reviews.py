"""Fixtures sintéticos. No conectan a Apify, Neon ni Sheets."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch
import os

import listing_reviews as lr
from selection_audit import listing_analysis
from listing_agent import listing_from_url

NOW = datetime(2026, 12, 22, 12, tzinfo=timezone.utc)
LISTING = "MLC1483561375"


def review(i, days=1, product=LISTING, country="CL"):
    return {"id": "mercadolibre-review:" + str(i), "productId": product,
            "publishedAt": (NOW - timedelta(days=days)).isoformat(),
            "authorCountry": country, "rating": 5}


def raw(rows):
    return {"id": "fixture-raw", "actor_run_id": "fixture-run", "captured_at": NOW, "payload": rows}


def base():
    return listing_analysis({"listing_id": LISTING, "catalog_id": None,
        "rows": [{"id": LISTING, "title": "Fixture", "price": 1000, "currency": "CLP"}]}, {})


class ListingReviewsTests(unittest.TestCase):
    def test_identity_rejects_catalog_and_mixed(self):
        self.assertTrue(lr.review_matches(review(1), LISTING))
        self.assertFalse(lr.review_matches(review(2, product="MLC123"), LISTING))
        self.assertFalse(lr.review_matches(dict(review(3), object_id="MLCU123"), LISTING))
        self.assertFalse(lr.review_matches({"id": 5}, LISTING))

    def test_windows_deduplicate_and_keep_country_scope(self):
        rows = [review(1), review(1), review(2, 35), review(3, 65),
                review(4, country="AR"), review(5, product="MLC123"), review(6, -1)]
        result = lr.apply_capture(base(), LISTING, raw(rows), "reutilizada", NOW)
        self.assertIsNone(result["catalog"])
        self.assertEqual(result["counts_cl_30d"], [1, 1, 1])
        self.assertEqual(result["momentum_validated"], "no evaluable")
        self.assertEqual(result["coverage"], "no demostrada")
        self.assertEqual(result["listing_review_evidence"]["accepted_unique"], 3)
        self.assertEqual(result["price_median_clp"], 1000)

    def test_future_capture_rows_never_stored(self):
        db = MagicMock()
        lr.store_reviews(db, raw([review(1), review(2, -1), review(3, product="MLC123")]), LISTING)
        self.assertEqual(db.execute.call_count, 1)
        self.assertEqual(db.execute.call_args.args[1][0], "listing:" + LISTING)

    def test_empty_or_wrong_identity_remains_unknown(self):
        result = lr.apply_capture(base(), LISTING, raw([review(1, product="MLC123")]), "nueva extracción", NOW)
        self.assertEqual(result["counts_cl_30d"], ["no sé"] * 3)
        self.assertEqual(result["listing_review_evidence"]["accepted_unique"], 0)

    def test_cache_read_never_calls_actor(self):
        db = MagicMock()
        db.execute.return_value.fetchone.return_value = raw([review(1)])
        with patch("agent.extract") as extract:
            result, refs, issues = lr.enrich(db, "fixture-run", LISTING, base())
        extract.assert_not_called()
        self.assertEqual(refs[0]["acquisition"], "reutilizada")
        self.assertFalse(issues)

    def test_disabled_and_budget_rejection_do_not_extract(self):
        db = MagicMock()
        db.execute.return_value.fetchone.return_value = None
        with patch.dict(os.environ, {"FEATURE_LISTING_REVIEWS": "false"}), patch("agent.extract") as extract:
            _, refs, issues = lr.enrich(db, "fixture-run", LISTING, base())
        extract.assert_not_called()
        self.assertFalse(refs)
        self.assertTrue(issues)
        with patch.dict(os.environ, {"FEATURE_LISTING_REVIEWS": "true", "APIFY_TOKEN": "fixture"}), \
             patch("agent.verify_pricing"), patch("agent.reserve", side_effect=ValueError), \
             patch("agent.extract") as extract:
            _, _, issues = lr.enrich(db, "fixture-run", LISTING, base())
        extract.assert_not_called()
        self.assertTrue(issues)

    def test_new_capture_uses_shared_reservation_and_cap(self):
        db = MagicMock()
        db.execute.return_value.fetchone.return_value = None
        response = ({"id": "fixture-run", "usageTotalUsd": .006}, [review(1)])
        with patch.dict(os.environ, {"FEATURE_LISTING_REVIEWS": "true", "APIFY_TOKEN": "fixture"}), \
             patch("agent.verify_pricing"), patch("agent.reserve") as reserve, \
             patch("agent.extract", return_value=response) as extract, \
             patch("agent.save_raw", return_value=raw(response[1])):
            result, refs, issues = lr.enrich(db, "fixture-run", LISTING, base())
        reserve.assert_called_once_with(db, "fixture-run", .45, "listing_reviews:" + LISTING)
        self.assertEqual(extract.call_args.args[2], .45)
        self.assertEqual(refs[0]["acquisition"], "nueva extracción")
        self.assertFalse(issues)

    def test_url_and_parameters_are_scoped(self):
        self.assertEqual(listing_from_url("https://articulo.mercadolibre.cl/MLC-1483561375-test"), LISTING)
        self.assertIsNone(listing_from_url("https://www.mercadolibre.cl/p/MLC1483561375"))
        params = lr.review_params(LISTING, NOW)
        self.assertEqual(params["sortBy"], "most_recent")
        self.assertEqual(params["maxItems"], 330)
        with self.assertRaises(ValueError):
            lr.review_params("MLCU123", NOW)

    def test_listing_pipeline_attaches_evidence_without_catalog(self):
        import listing_agent
        db = MagicMock()
        capture = {"payload": [{"id": LISTING, "title": "Fixture", "price": 1000, "currency": "CLP"}],
                   "actor_run_id": "fixture", "captured_at": NOW}
        def enriched(_db, _run, _listing, result, _deadline):
            return lr.apply_capture(result, LISTING, raw([review(1)]), "reutilizada", NOW), [
                {"source": lr.SOURCE, "run_id": "fixture-run"}], []
        with patch.dict(os.environ, {"FEATURE_LISTING_REVIEWS": "true"}), \
             patch("listing_reviews.enrich", side_effect=enriched), \
             patch("listing_agent.resume_listing", return_value={"technical_status": "complete"}):
            listing_agent.finish_listing(db, "fixture", "https://articulo.mercadolibre.cl/MLC-1483561375",
                                         LISTING, capture, None)
        import json
        updates = [c for c in db.execute.call_args_list if "UPDATE research_runs" in c.args[0]]
        details = json.loads(updates[0].args[1][0])
        analysis = details["results"]["listing:" + LISTING]["analysis"]
        self.assertIsNone(analysis["catalog"])
        self.assertEqual(analysis["listing_review_evidence"]["accepted_unique"], 1)
