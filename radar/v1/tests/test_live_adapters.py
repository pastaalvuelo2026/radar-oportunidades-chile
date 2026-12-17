import unittest
from unittest.mock import patch

from radar.v1.tarifas import fetch_actor_pricing, quote_run
from radar.v1.validacion import actor_input, evaluate_actor_contract, evaluate_contract, evaluate_review_contract
from radar.v1.apify_adapter import ApifyAdapter


class PricingTests(unittest.TestCase):
    @patch("radar.v1.tarifas._get_json")
    def test_latest_event_price_and_free_tier_are_selected(self, get_json):
        get_json.return_value = {"data": {"id": "id1", "taggedBuilds": {"latest": {"buildNumber": "0.1.4"}},
            "pricingInfos": [
                {"startedAt": "2026-01-01", "pricingModel": "PAY_PER_EVENT", "pricingPerEvent": {"actorChargeEvents": {"item": {"eventPriceUsd": 0.9, "isPrimaryEvent": True}}}},
                {"startedAt": "2026-02-01", "pricingModel": "PAY_PER_EVENT", "minimalMaxTotalChargeUsd": 0.5, "pricingPerEvent": {"actorChargeEvents": {"item": {"eventTieredPricingUsd": {"FREE": {"tieredEventPriceUsd": 0.01}}, "isPrimaryEvent": True}}}},
            ]}}
        p = fetch_actor_pricing("user/actor", token="hidden")
        self.assertEqual(p["tarifas_usd"], {"item": 0.01})
        self.assertEqual(p["actor_version"], "0.1.4")
        self.assertEqual(p["minimal_max_total_charge_usd"], 0.5)

    @patch("radar.v1.tarifas.fetch_usd_clp", return_value={"rate": 1000.0, "provider": "test"})
    @patch("radar.v1.tarifas.fetch_actor_pricing")
    def test_quote_counts_max_items_and_fixed_events(self, fetch, fx):
        fetch.return_value = {"actor_id": "user/actor", "tarifas_usd": {"row": 0.01, "start": 0.002},
                              "eventos": {"row": {"primary": True}, "start": {"primary": False}}}
        q = quote_run("user/actor", result_limit=5, run_count=2, fixed_events_per_run={"start": 1})
        self.assertEqual(q["event_counts"], {"row": 10, "start": 2})
        self.assertEqual(q["estimated_clp"], 104.0)


class ApifyAdapterTests(unittest.TestCase):
    @patch("radar.v1.apify_adapter.time.sleep")
    @patch("radar.v1.apify_adapter.ApifyAdapter._request")
    def test_start_run_without_waiting_avoids_ambiguous_post_timeout(self, request, sleep):
        request.side_effect = [
            {"data": {"id": "run-1", "status": "SUCCEEDED", "storageIds": {"defaultDatasetId": "ds-1"}}},
            [],
            {"data": {"id": "run-1", "status": "SUCCEEDED", "usageTotalUsd": 0.01}},
        ]
        result = ApifyAdapter(token="test").run(
            "user/actor", {}, max_items=1, max_total_charge_usd=0.5
        )
        self.assertEqual(result["run_id"], "run-1")
        self.assertEqual(request.call_args_list[0].kwargs["query"]["waitForFinish"], 0)


class ContractTests(unittest.TestCase):
    @patch.dict("os.environ", {"APIFY_PRICING_TIER": "FREE"})
    def test_lergassy_free_plan_doubles_requested_items_to_offset_half_sample(self):
        data = actor_input("lergassy/mercadolibre-products-scraper", "comedero lento", max_items=5)
        self.assertEqual(data["maxItems"], 10)
        self.assertEqual(data["country"], "CL")

    def test_ml_contract_requires_local_domain_currency_and_id(self):
        rows = [{"itemId": f"MLC{i}", "title": "Producto", "price": 1000, "currency": "CLP",
                 "siteId": "MLC", "url": f"https://www.mercadolibre.cl/p/MLC{i}"} for i in range(4)]
        rows.append({"itemId": "MLB5", "title": "Wrong country", "price": 1000, "currency": "BRL",
                     "siteId": "MLB", "url": "https://www.mercadolivre.com.br/p/MLB5"})
        result = evaluate_contract(rows, platform="mercadolibre_cl")
        self.assertTrue(result["contract_pasa"])
        self.assertEqual(result["contract_passing_items"], 4)

    def test_falabella_chile_contract_uses_chile_path_without_cl_tld(self):
        rows = [{"sku_id": f"F{i}", "name": "Producto", "price_clp": 990,
                 "url": f"https://www.falabella.com/falabella-cl/product/F{i}"} for i in range(5)]
        self.assertTrue(evaluate_contract(rows, platform="falabella_cl")["contract_pasa"])

    def test_hyperbach_input_requests_recent_chilean_listing_reviews_only(self):
        urls = [f"https://articulo.mercadolibre.cl/MLC-{i}-_JM" for i in range(1, 6)]
        data = actor_input("hyperbach/mercadolibre-reviews-scraper", "comedero lento",
                           max_items=5, target_urls=urls, max_reviews_per_product=5)
        self.assertEqual(data["productUrls"], urls)
        self.assertEqual(data["maxItems"], 25)
        self.assertFalse(data["includeStarsOnly"])
        self.assertEqual(data["sort"], "newest")
        self.assertEqual(data["sitePools"], "own")

    def test_review_contract_requires_individual_date_and_mlc_site(self):
        rows = [{"record_type": "review", "review_id": f"r{i}", "date": "2026-12-01T12:00:00Z", "review_site": "MLC",
                 "product_id": "MLC1", "review_item_id": "MLC-1"} for i in range(5)]
        rows.append({"record_type": "product", "product_id": "MLC1", "review_id": None, "date": None})
        self.assertTrue(evaluate_review_contract(rows)["contract_pasa"])
        rows[0]["date"] = None
        rows[1]["review_site"] = "MLA"
        self.assertFalse(evaluate_review_contract(rows)["contract_pasa"])

    def test_remaining_actor_inputs_are_chile_scoped_and_bounded(self):
        self.assertEqual(actor_input("igolaizola/facebook-ad-library-scraper", "comedero", max_items=5),
                         {"query": "comedero", "country": "CL", "maxItems": 5, "fetchDetails": False})
        trend = actor_input("tenfoldfleet/google-trends-scraper", "comedero", max_items=5)
        self.assertEqual((trend["geo"], trend["maxItems"]), ("CL", 5))
        tiktok = actor_input("clockworks/tiktok-scraper", "comedero", max_items=5)
        self.assertEqual((tiktok["proxyCountryCode"], tiktok["commentsPerPost"]), ("CL", 0))
        meta = actor_input("rastriq/fb-adlibrary-scraper", "comedero", max_items=5)
        self.assertEqual((meta["country"], meta["maxResults"]), ("CL", 5))

    def test_trends_contract_is_indirect_and_requires_chile_timeline(self):
        actor = {"rol": "trends", "plataforma": "google_trends"}
        rows = [{"geo": "CL", "timeline": [{"date": "2026-12-01", "value": 35}]}]
        report = evaluate_actor_contract(rows, actor=actor, input_data={"geo": "CL"})
        self.assertTrue(report["contract_pasa"])
        self.assertIn("equivale a ventas", report["nota_cobertura"])
        rows[0]["geo"] = "US"
        self.assertFalse(evaluate_actor_contract(rows, actor=actor, input_data={})["contract_pasa"])

    def test_social_and_ads_contracts_do_not_claim_sales(self):
        social = {"rol": "social", "plataforma": "tiktok_organico"}
        videos = [{"id": str(i), "playCount": 10, "webVideoUrl": "https://tiktok.com/v"} for i in range(4)]
        self.assertTrue(evaluate_actor_contract(videos, actor=social, input_data={})["contract_pasa"])
        ads = {"rol": "ads", "plataforma": "meta_ads"}
        ad_rows = [{"ad_archive_id": str(i), "page_id": "p"} for i in range(4)]
        self.assertTrue(evaluate_actor_contract(ad_rows, actor=ads, input_data={"country": "CL"})["contract_pasa"])
        self.assertIn("no prueban ventas", evaluate_actor_contract(ad_rows, actor=ads, input_data={})["nota_cobertura"])

    def test_sourabh_detail_requires_five_local_listing_urls_and_matching_ids(self):
        urls = [f"https://articulo.mercadolibre.cl/MLC-{i}-_JM" for i in range(1, 6)]
        data = actor_input("sourabhbgp/mercadolibre-scraper", "comedero", target_urls=urls)
        self.assertEqual(data["mode"], "product")
        self.assertEqual(data["country"], "CL")
        actor = {"rol": "detalle", "plataforma": "mercadolibre_cl"}
        rows = [{"itemId": f"MLC{i}", "title": "Comedero", "price": 1000, "currency": "CLP",
                 "siteId": "MLC", "url": urls[i-1]} for i in range(1, 6)]
        self.assertTrue(evaluate_actor_contract(rows, actor=actor, input_data=data)["contract_pasa"])


if __name__ == "__main__":
    unittest.main()
