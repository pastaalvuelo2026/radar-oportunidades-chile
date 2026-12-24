"""Fixtures sintéticos de calidad y cascada. Sin llamadas externas."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock
from review_scope import verified_review, verified_capture, load_commercial_reviews
from ranking_cascade import primary_position, normalize, position_for

NOW = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)
SUBJECT = "MLC123"


def review(**changes):
    return dict({"id": "mercadolibre-review:1", "productId": SUBJECT,
                 "publishedAt": (NOW - timedelta(days=2)).isoformat(),
                 "authorCountry": "CL", "rating": 5}, **changes)


class ReviewQualityTests(unittest.TestCase):
    def test_chile_without_comment_is_kept_and_deduplicated(self):
        rows = verified_capture([review(), review(id="1")], SUBJECT, NOW, NOW, "reviews")
        self.assertEqual(len(rows), 1)
        self.assertNotIn("text", rows[0])

    def test_site_is_not_author_country(self):
        for country in (None, "", "AR", "MLC", "CLP", "es"):
            self.assertIsNone(verified_review(review(authorCountry=country, site="MLC"),
                                              SUBJECT, NOW, NOW, "reviews"))

    def test_identity_dates_and_source_required(self):
        for row in (review(id=None), review(productId="MLC456"), review(object_id="MLC456"),
                    review(publishedAt="bad"), review(publishedAt=(NOW+timedelta(days=1)).isoformat())):
            self.assertIsNone(verified_review(row, SUBJECT, NOW, NOW, "reviews"))
        self.assertIsNone(verified_review(review(), SUBJECT, NOW, NOW-timedelta(seconds=1), "reviews"))
        self.assertIsNone(verified_review(review(), SUBJECT, NOW, NOW, "neuro"))
        self.assertIsNotNone(verified_review(review(), SUBJECT, NOW, NOW, "review_backup"))

    def test_only_pinned_primary_capture_used(self):
        db = MagicMock()
        db.execute.return_value.fetchone.return_value = {
            "payload": [review(), review(id="2", authorCountry=None)], "captured_at": NOW, "source": "reviews"}
        rows = load_commercial_reviews(db, SUBJECT, [
            {"source": "neuro", "run_id": "old"},
            {"source": "reviews", "run_id": "pinned"}], NOW)
        self.assertEqual(len(rows), 1)
        self.assertEqual(db.execute.call_count, 1)
        self.assertEqual(db.execute.call_args.args[1], (SUBJECT, "reviews", "pinned", NOW))


class RankingQualityTests(unittest.TestCase):
    def test_partial_primary_does_not_cover_other_subjects(self):
        rows = [{"country": "CL", "rankingCategoryId": "MLC9", "productId": SUBJECT,
                 "itemId": "MLC456", "position": 2}]
        self.assertEqual(primary_position(rows, "MLC9", "catalog", SUBJECT), 2)
        self.assertIsNone(primary_position(rows, "MLC9", "catalog", "MLC789"))
        self.assertIsNone(primary_position(rows, "MLC8", "catalog", SUBJECT))
        self.assertIsNone(primary_position(rows, "MLC9", "catalog", "MLC456"))

    def test_conflicting_or_sponsored_primary_rejected(self):
        row = {"country": "CL", "rankingCategoryId": "MLC9", "productId": SUBJECT, "position": 2}
        self.assertIsNone(primary_position([dict(row, sponsored=True)], "MLC9", "catalog", SUBJECT))
        self.assertIsNone(primary_position([row, dict(row, position=3)], "MLC9", "catalog", SUBJECT))
        self.assertIsNone(primary_position([dict(row, country="AR")], "MLC9", "catalog", SUBJECT))

    def test_sleep_listing_never_becomes_catalog(self):
        row = {"itemId": "MLC456", "position": 1, "siteId": "MLC", "country": "CL",
               "sponsored": False, "sourceUrl": "best sellers MLC9",
               "url": "https://articulo.mercadolibre.cl/MLC-456"}
        normalized = normalize([row], "MLC9")
        self.assertEqual(position_for(normalized, "listing", "MLC456"), 1)
        self.assertIsNone(position_for(normalized, "catalog", "MLC456"))
        self.assertEqual(normalize([dict(row, categoryId="MLC8")], "MLC9"), [])

class OmkarRankingTests(unittest.TestCase):
    def test_only_explicit_rank_and_exact_scope(self):
        from ranking_cascade import omkar_position
        row = {"source": "best_sellers", "site": "MLC", "input": "MLC9",
               "id": "MLC456", "product_id": SUBJECT, "position": 4}
        self.assertEqual(omkar_position([row], "MLC9", "catalog", SUBJECT), 4)
        self.assertEqual(omkar_position([row], "MLC9", "listing", "MLC456"), 4)
        self.assertIsNone(omkar_position([dict(row, source="search")], "MLC9", "catalog", SUBJECT))
        self.assertIsNone(omkar_position([row, dict(row, position=5)], "MLC9", "catalog", SUBJECT))

class ProductCascadeTests(unittest.TestCase):
    def test_primary_cache_stops_cascade(self):
        from unittest.mock import patch
        from ranking_cascade import product_capture
        raw = {"source": "category_ranking", "actor_run_id": "fixture", "captured_at": NOW,
               "payload": [{"country": "CL", "rankingCategoryId": "MLC9",
                            "productId": SUBJECT, "position": 2}]}
        with patch("agent.cached", return_value=raw), patch("ranking_cascade.capture") as sleep, \
                patch("agent.extract") as extract:
            rows, refs, issues = product_capture(None, "run", "MLC9", SUBJECT)
        sleep.assert_not_called()
        extract.assert_not_called()
        self.assertEqual(rows[0]["position"], 2)
        self.assertEqual(refs[0]["acquisition"], "reutilizada")
        self.assertFalse(issues)

    def test_partial_primary_uses_sleep_without_omkar(self):
        from unittest.mock import patch
        from ranking_cascade import product_capture
        raw = {"source": "category_ranking", "actor_run_id": "fixture", "captured_at": NOW,
               "payload": [{"country": "CL", "rankingCategoryId": "MLC9",
                            "productId": "MLC456", "position": 2}]}
        sleep = [{"productId": SUBJECT, "itemId": "MLC456", "position": 3}]
        with patch("agent.cached", return_value=raw), patch("ranking_cascade.capture",
              return_value=(sleep, {"source": "sleep", "run_id": "s"}, None)), \
             patch("category_agent.listing_ranking_backup") as omkar, patch("agent.extract") as extract:
            rows, refs, issues = product_capture(None, "run", "MLC9", SUBJECT)
        omkar.assert_not_called()
        extract.assert_not_called()
        self.assertEqual(rows[0]["ranking_evidence_source"], "Sleepmode")

class CostTests(unittest.TestCase):
    def test_delayed_charge_never_releases_reservation(self):
        from agent import confirmed_cost
        run = {"status": "SUCCEEDED", "usageTotalUsd": .00005,
               "chargedEventCounts": {"start": 1, "product": 5},
               "eventUsage": {"start": {"eventTotalUsd": .00005}}}
        self.assertIsNone(confirmed_cost(run))
        run["eventUsage"]["product"] = {"eventTotalUsd": .00445}
        self.assertIsNone(confirmed_cost(run))
        run["usageTotalUsd"] = .0045
        self.assertEqual(confirmed_cost(run), .0045)

    def test_empty_or_unfinished_cost_is_unknown(self):
        from agent import confirmed_cost
        self.assertIsNone(confirmed_cost({"status": "SUCCEEDED", "usageTotalUsd": 0,
                                          "chargedEventCounts": {}, "eventUsage": {}}))
        self.assertIsNone(confirmed_cost({"status": "RUNNING", "usageTotalUsd": .1,
                                          "chargedEventCounts": {"start": 1},
                                          "eventUsage": {"start": {"eventTotalUsd": .1}}}))

class NormalizationTests(unittest.TestCase):
    def test_unverified_raw_never_becomes_commercial_event(self):
        import agent
        db = MagicMock(spec=["execute"])
        raw = {"id": "fixture", "source": "reviews", "catalog_id": SUBJECT, "captured_at": NOW,
               "payload": [review(authorCountry=None), review(id="2", authorCountry="AR")]}
        agent.normalize(db, raw)
        statements = [call.args[0] for call in db.execute.call_args_list]
        self.assertFalse(any("INSERT INTO review_events" in sql for sql in statements))

    def test_verified_rating_without_text_is_stored(self):
        import agent
        db = MagicMock(spec=["execute"])
        captured = datetime.now(timezone.utc) - timedelta(days=1)
        row = review(publishedAt=(captured - timedelta(days=1)).isoformat())
        raw = {"id": "fixture", "source": "reviews", "catalog_id": SUBJECT, "captured_at": captured,
               "payload": [row]}
        agent.normalize(db, raw)
        statements = [call.args[0] for call in db.execute.call_args_list]
        self.assertTrue(any("INSERT INTO review_events" in sql for sql in statements))

class DelayedCostTests(unittest.TestCase):
    def test_start_fee_alone_does_not_settle_a_nonempty_dataset(self):
        from agent import confirmed_cost
        run = {"status": "SUCCEEDED", "usageTotalUsd": .00005,
               "chargedEventCounts": {"start": 1},
               "eventUsage": {"start": {"eventTotalUsd": .00005}}}
        self.assertIsNone(confirmed_cost(run, 5))

class ReviewBackupTests(unittest.TestCase):
    def test_no_paid_fallback_without_verified_history(self):
        from unittest.mock import patch
        import agent
        with patch("agent.cached", return_value=None), patch("agent.backup_has_verified_evidence", return_value=False), \
             patch("agent.extract") as extract:
            raw, reused, issue = agent.review_backup_capture(None, "run", SUBJECT)
        extract.assert_not_called()
        self.assertIsNone(raw)
        self.assertFalse(reused)
        self.assertTrue(issue)

    def test_verified_backup_cache_reused_without_actor(self):
        from unittest.mock import patch
        import agent
        captured = datetime.now(timezone.utc) - timedelta(days=1)
        raw = {"payload": [review(publishedAt=(captured-timedelta(days=1)).isoformat())],
               "captured_at": captured}
        with patch("agent.cached", return_value=raw), patch("agent.extract") as extract:
            result, reused, issue = agent.review_backup_capture(None, "run", SUBJECT)
        extract.assert_not_called()
        self.assertIs(result, raw)
        self.assertTrue(reused)
        self.assertIsNone(issue)

    def test_only_chilean_backup_rows_count(self):
        rows = verified_capture([review(), review(id="2", authorCountry=None),
                                 review(id="3", authorCountry="AR")], SUBJECT, NOW, NOW, "review_backup")
        self.assertEqual([r["id"] for r in rows], ["1"])

class RolloutTests(unittest.TestCase):
    def test_incremental_capture_does_not_erase_history(self):
        from review_scope import commercial_history
        db = MagicMock()
        db.execute.return_value.fetchone.return_value = dict(payload=[review()], source="reviews", captured_at=NOW)
        db.execute.return_value.fetchall.return_value = [
            dict(data=row, source="reviews", captured_at=NOW)
            for row in [review(), review(id="2"), review(id="3", authorCountry=None)]]
        rows, comparable = commercial_history(db, SUBJECT, [{"source":"reviews","run_id":"test"}], NOW)
        self.assertEqual({r["id"] for r in rows}, {"1","2"})
        self.assertFalse(comparable)

    def test_conflicting_sleepmode_ids(self):
        from test_ranking_cascade import row, CATEGORY
        for field in ({"item_id":"MLC99"}, {"isAd":True}, {"catalogProductId":"MLC123"}):
            self.assertEqual(normalize([row(**field)], CATEGORY), [])
