"""Fixtures sintéticos de respaldo. No ejecutan actores ni escriben en servicios."""
import unittest
from unittest.mock import MagicMock, patch

import ranking_cascade as rc

CATEGORY = "MLC457383"


def row(item="MLC123", position=1, **changes):
    base = {"itemId": item, "position": position, "siteId": "MLC", "country": "CL",
            "sponsored": False, "sourceUrl": "best sellers " + CATEGORY,
            "url": "https://articulo.mercadolibre.cl/MLC-" + item[3:],
            "catalogProductId": None}
    return dict(base, **changes)


class RankingCascadeTests(unittest.TestCase):
    def test_listing_is_not_catalog(self):
        rows = rc.normalize([row()], CATEGORY)
        self.assertEqual(rc.position_for(rows, "listing", "MLC123"), 1)
        self.assertIsNone(rc.position_for(rows, "catalog", "MLC123"))

    def test_explicit_catalog_identity(self):
        rows = rc.normalize([row(catalogProductId="MLC456")], CATEGORY)
        self.assertEqual(rc.position_for(rows, "catalog", "MLC456"), 1)

    def test_wrong_site_category_sponsored_and_search_rejected(self):
        for change in ({"siteId": "MLA"}, {"country": "AR"}, {"sponsored": True},
                       {"sourceUrl": "search MLC457383"}, {"sourceUrl": "best sellers MLC999"},
                       {"url": "https://evil.example/MLC-123"}, {"position": 0},
                       {"url": "https://articulo.mercadolibre.cl/MLC-12345"}):
            self.assertEqual(rc.normalize([row(**change)], CATEGORY), [])

    def test_duplicate_positions_and_items_are_ambiguous(self):
        self.assertEqual(rc.normalize([row(), row("MLC456")], CATEGORY), [])
        self.assertEqual(rc.normalize([row(), row(position=2)], CATEGORY), [])

    def test_no_rank_from_search_position(self):
        self.assertFalse(rc.primary_available([{"id": "MLC123", "position": 1, "source": "search"}], CATEGORY))
        self.assertTrue(rc.primary_available([{"itemId": "MLC123", "position": 1, "source": "best_sellers",
                                               "site": "MLC", "input": CATEGORY}], CATEGORY))

    def test_cache_reused_without_actor(self):
        db = MagicMock()
        db.execute.return_value.fetchone.return_value = {"payload": [row()], "actor_run_id": "fixture",
                                                        "captured_at": "2026-12-23"}
        with patch("agent.extract") as extract:
            rows, ref, issue = rc.capture(db, "fixture", CATEGORY)
        extract.assert_not_called()
        self.assertEqual(ref["acquisition"], "reutilizada")
        self.assertEqual(len(rows), 1)
        self.assertIsNone(issue)

    def test_missing_pinned_capture_never_reextracts(self):
        db = MagicMock()
        db.execute.return_value.fetchone.return_value = None
        with patch("agent.extract") as extract:
            rows, ref, issue = rc.capture(db, "fixture", CATEGORY, previous_sources=[
                {"source": rc.SOURCE, "run_id": "fixture"}])
        extract.assert_not_called()
        self.assertTrue(issue)
        self.assertIsNone(ref)

    def test_budget_rejection_never_extracts(self):
        db = MagicMock()
        db.execute.return_value.fetchone.return_value = None
        with patch("agent.verify_pricing"), patch("agent.reserve", side_effect=ValueError), patch("agent.extract") as extract:
            _, _, issue = rc.capture(db, "fixture", CATEGORY)
        extract.assert_not_called()
        self.assertTrue(issue)

    def test_capture_uses_shared_budget_and_light_input(self):
        db = MagicMock()
        db.execute.return_value.fetchone.return_value = None
        raw = {"payload": [row()], "actor_run_id": "fixture", "captured_at": "2026-12-23", "cost_usd": .01}
        with patch("agent.verify_pricing"), patch("agent.reserve") as reserve, \
             patch("agent.extract", return_value=({"id": "fixture", "usageTotalUsd": .01, "chargedEventCounts": {"product": 1},
                                    "eventUsage": {"product": {"eventTotalUsd": .01}}}, [row()])) as extract, \
             patch("agent.save_raw", return_value=raw):
            rows, ref, issue = rc.capture(db, "run", CATEGORY)
        reserve.assert_called_once_with(db, "run", .10, rc.SOURCE + ":" + CATEGORY)
        self.assertFalse(extract.call_args.args[1]["completeRows"])
        self.assertEqual(extract.call_args.args[1]["reviewsPerProduct"], 0)
        self.assertEqual(extract.call_args.kwargs["item_limit"], 20)
        self.assertEqual(ref["source"], rc.SOURCE)
        self.assertEqual(len(rows), 1)
        self.assertIsNone(issue)

    def test_delayed_event_cost_keeps_reservation(self):
        run = {"usageTotalUsd": .00005, "chargedEventCounts": {"start": 1, "product": 5},
               "eventUsage": {"start": {"eventTotalUsd": .00005}}}
        self.assertIsNone(rc.settled_cost(run))
        run["eventUsage"]["product"] = {"eventTotalUsd": .00445}
        self.assertIsNone(rc.settled_cost(run))
        run["usageTotalUsd"] = .0045
        self.assertEqual(rc.settled_cost(run), .0045)
