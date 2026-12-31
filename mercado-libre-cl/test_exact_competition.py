import unittest
from unittest.mock import MagicMock, patch
from exact_competition import measure, attach, enrich

NOW = "2026-12-19T16:00:00+00:00"
CAT = "MLC51869713"
KEY = "listing:MLC971664092"


def row(lid, seller=None, pid=CAT, **kwargs):
    return dict(id=lid, seller_id=seller, product_id=pid, captured_at=NOW,
                source="products", actor_run_id="test", **kwargs)


class ExactTests(unittest.TestCase):
    def test_merge_real_shapes(self):
        rows = [row("MLC1676707923", 772893257, seller_name="Yauras"),
                row("MLC3479798760", 529948030, price=29990, currency="CLP"),
                row("MLC3479798760"), row("MLC8", "529948030"),
                row("MLC9", 99, "MLC80", title="Igual"), row("MLC7", 7, has_stock=False)]
        result = measure(CAT, rows, NOW)
        self.assertEqual(result["unique_sellers"], 2)
        self.assertEqual(result["publications"], 3)
        self.assertEqual(result["min_clp"], 29990)
        self.assertEqual(result["coverage_pct"], 100)
        self.assertIsNone(result["other_sellers"])

    def test_unlinked_socks(self):
        result = measure(KEY, [row("MLC971664092", 1088211258, None),
                               row("MLC33", 77, None, title="Calcetines")], NOW)
        self.assertIsNone(result["unique_sellers"])
        self.assertEqual(result["reference_seller"], "1088211258")
        self.assertTrue(result["missing_identity"])

    def test_offers_and_details(self):
        rows = [row("MLC971664092", 11, offers=[{"item_id":"MLC971664092"},
                {"item_id":"MLC3"}, {"item_id":"MLC4"}, {"item_id":"MLC5","product_id":"MLC99"}]),
                row("MLC3",22,None), row("MLC33",43,"MLC99")]
        r = measure(KEY, rows, NOW)
        self.assertEqual((r["unique_sellers"],r["other_sellers"]), (2,1))
        self.assertEqual(r["missing_ids"], ["MLC4"])
        self.assertEqual(r["coverage_pct"], 66.7)

    def test_gtin_only_with_check_digit_and_no_conflicts(self):
        rows = [row("MLC971664092", 11, None, gtin="4006381333931"),
                row("MLC3", 22, None, ean="4006381333931"),
                row("MLC4", 33, None, gtin="4006381333932")]
        self.assertEqual(measure(KEY, rows, NOW)["unique_sellers"], 2)
        rows[0]["gtin"]="4006381333932"
        self.assertIsNone(measure(KEY, rows, NOW)["unique_sellers"])

    def test_time_identity_and_seller_conflicts(self):
        rows = [row("MLC1", 11), row("MLC1", 12), row("MLC2", 1, site="MLA"),
                row("MLC3", 2), row("MLC4", 3), row("MLC5", 4, itemId="MLC6"),
                row("MLC8", 8, "MLC70"), row("MLC8", 9)]
        rows[3]["captured_at"]="2026-12-11T00:00:00Z"
        rows[4]["captured_at"]="2026-12-20T00:00:00Z"
        r = measure(CAT, rows, NOW)
        self.assertIsNone(r["unique_sellers"])
        self.assertGreaterEqual(r["conflicts"],2)

    @patch("market_context.get_capture")
    def test_reads_no_actor(self, actor):
        db=MagicMock()
        db.execute.return_value.fetchall.return_value=[row("MLC1",1)]
        items=[dict(subject_key=CAT,date=NOW),dict(subject_key=KEY,date=NOW)]
        attach(db,items)
        self.assertEqual(items[0]["exact_competition"]["unique_sellers"],1)
        self.assertEqual(db.execute.call_count,1)
        actor.assert_not_called()

    @patch.dict("os.environ", {"APIFY_TOKEN":"fixture"})
    @patch("market_context.get_capture")
    def test_only_missing(self, actor):
        db=MagicMock()
        rows=[row("MLC1",1,offers=[{"item_id":"MLC3"}])]
        db.execute.return_value.fetchall.side_effect=[rows,rows+[row("MLC3",2)]]
        actor.return_value=({"actor_run_id":"x","captured_at":NOW},False)
        result, refs = {}, []
        enrich(db,"run",CAT,result,refs,None,now=NOW)
        self.assertEqual(actor.call_args.args[4]["productUrls"],["https://articulo.mercadolibre.cl/MLC-3"])
        self.assertEqual(result["exact_competition"]["unique_sellers"],2)
        self.assertEqual(refs[-1]["run_id"],"x")

    def test_visible_offers_do_not_count_as_sellers(self):
        sample = dict(source="catalog_offers", actor_run_id="x", captured_at=NOW,
                      itemId="MLC1676707923", catalogProductId=CAT, sellerId=772893257,
                      siteId="MLC", offersOnPage=55, price=34990, currency="CLP", available=True)
        result = measure(CAT, [sample, dict(sample,siteId="MLA",sellerId=789)], NOW)
        self.assertEqual(result["page_offers"], 55)
        self.assertEqual(result["unique_sellers"], 1)
        self.assertEqual(result["publications"], 1)

    @patch.dict("os.environ", {"APIFY_TOKEN":"fixture"})
    @patch("market_context.get_capture")
    def test_catalog_actor_for_unlinked_listing(self, actor):
        db=MagicMock()
        db.execute.return_value.fetchall.return_value=[row("MLC971664092",1,None)]
        actor.return_value=({"actor_run_id":"offer-run","captured_at":NOW, "payload":[]}, False)
        result, refs = {}, []
        enrich(db,"run",KEY,result,refs,None,now=NOW)
        self.assertEqual(actor.call_args.args[4]["mode"],"offers")
        self.assertEqual(actor.call_args.args[4]["country"],"CL")
        self.assertIsNone(result["exact_competition"]["unique_sellers"])
        self.assertEqual(refs[0]["source"],"catalog_offers")

    @patch.dict("os.environ", {"APIFY_TOKEN":"fixture"})
    @patch("market_context.get_capture")
    def test_prior_sellers_are_only_candidates(self, actor):
        db = MagicMock()
        current = row("MLC1", 11, offersOnPage=55)
        current["source"] = "catalog_offers"
        old = row("MLC2", 22)
        old["captured_at"] = "2026-12-09T16:00:00Z"
        db.execute.return_value.fetchall.side_effect = [[current], [current], [old]]
        actor.side_effect = [({"actor_run_id":"fresh","captured_at":NOW,"payload":[current]}, True),
                             ({"actor_run_id":"check","captured_at":NOW,"payload":[]}, False)]
        result, refs = {}, []
        enrich(db,"run",CAT,result,refs,None,now=NOW)
        self.assertEqual(actor.call_args.args[4]["sellerUrls"], ["22"])
        self.assertEqual(result["exact_competition"]["unique_sellers"], 1)
        self.assertEqual(len(refs), 2)

    def test_no_transfer_from_winning_listing(self):
        sample = dict(source="catalog_offers", actor_run_id="x", captured_at=NOW,
                      itemId="MLC789", catalogProductId=CAT, sellerId=123,
                      siteId="MLC", offersOnPage=55, input="https://articulo.mercadolibre.cl/MLC-971664092")
        result = measure(KEY, [sample,row("MLC971664092",987,None)], NOW)
        self.assertEqual(result["reference_seller"],"987")
        self.assertEqual(result["other_sellers"],1)

    @patch.dict("os.environ", {"APIFY_TOKEN":"fixture"})
    @patch("market_context.get_capture",side_effect=ValueError("presupuesto"))
    def test_budget_preserves_sample(self, actor):
        db=MagicMock()
        db.execute.return_value.fetchall.return_value=[row("MLC1",11)]
        result, refs = {}, []
        enrich(db,"test",CAT,result,refs,None,now=NOW)
        self.assertEqual(result["exact_competition"]["unique_sellers"],1)
        self.assertIn("pendientes",result["exact_competition"]["limitation"])
        self.assertEqual(refs,[])

    def test_cross_catalog_barcode_distinct_accounts(self):
        rows = [row("MLC1",1,gtin="4006381333931"),
                row("MLC2",1,"MLC80",gtin="4006381333931"),
                row("MLC3",2,"MLC81",codes=["4006381333931"]),
                row("MLC4",3,"MLC82",codes=["4006381333931","036000291452"])]
        stats=measure(CAT,rows,NOW,listing="MLC1")
        self.assertEqual(stats["catalog_sellers"],1)
        self.assertEqual(stats["additional_gtin_sellers"],1)
        self.assertEqual(stats["unique_sellers"],2)
        self.assertEqual(stats["other_sellers"],1)

    def test_summary_preserves_original(self):
        stats=measure(CAT,[row("MLC1",11)],NOW)
        item=dict(exact_competition=stats)
        db=MagicMock()
        attach(db,[item],summary=True)
        db.execute.assert_not_called()
        self.assertEqual(item["sellers_observed"],1)
        self.assertNotIn("offers",item["exact_competition"])
        self.assertEqual(len(stats["offers"]),1)
