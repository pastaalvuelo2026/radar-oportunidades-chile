import unittest
import json
import tempfile
from pathlib import Path
from unittest.mock import patch, Mock

from radar.v1.tarifas import fetch_actor_pricing, quote_run
from radar.v1.validacion import ActorValidator, actor_input, evaluate_contract, evaluate_review_contract


class PricingTests(unittest.TestCase):
    @patch("radar.v1.tarifas._get_json")
    def test_latest_event_price_and_free_tier_are_selected(self, get_json):
        get_json.return_value = {"data": {"id": "id1", "taggedBuilds": {"latest": {"buildNumber": "0.1.4"}},
            "pricingInfos": [
                {"startedAt": "2026-01-01", "pricingModel": "PAY_PER_EVENT", "pricingPerEvent": {"actorChargeEvents": {"item": {"eventPriceUsd": 0.9, "isPrimaryEvent": True}}}},
                {"startedAt": "2026-02-01", "pricingModel": "PAY_PER_EVENT", "pricingPerEvent": {"actorChargeEvents": {"item": {"eventTieredPricingUsd": {"FREE": {"tieredEventPriceUsd": 0.01}}, "isPrimaryEvent": True}}}},
            ]}}
        p = fetch_actor_pricing("user/actor", token="hidden")
        self.assertEqual(p["tarifas_usd"], {"item": 0.01})
        self.assertEqual(p["actor_version"], "0.1.4")

    @patch("radar.v1.tarifas.fetch_usd_clp", return_value={"rate": 1000.0, "provider": "test"})
    @patch("radar.v1.tarifas.fetch_actor_pricing")
    def test_quote_counts_max_items_and_fixed_events(self, fetch, fx):
        fetch.return_value = {"actor_id": "user/actor", "tarifas_usd": {"row": 0.01, "start": 0.002},
                              "eventos": {"row": {"primary": True}, "start": {"primary": False}}}
        q = quote_run("user/actor", result_limit=5, run_count=2, fixed_events_per_run={"start": 1})
        self.assertEqual(q["event_counts"], {"row": 10, "start": 2})
        self.assertEqual(q["estimated_clp"], 104.0)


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

    def test_jchame_contract_accepts_its_snake_case_local_listing_schema(self):
        rows = [{"item_id": f"MLC{i}", "title": "Comedero", "price_clp": 5000,
                 "currency_id": "CLP", "site_id": "MLC",
                 "permalink_canonical": f"https://www.mercadolibre.cl/p/MLC{i}"}
                for i in range(5)]
        result = evaluate_contract(rows, platform="mercadolibre_cl")
        self.assertTrue(result["contract_pasa"])
        self.assertEqual(result["contract_passing_items"], 5)

    def test_falabella_chile_contract_uses_chile_path_without_cl_tld(self):
        rows = [{"sku_id": f"F{i}", "name": "Producto", "price_clp": 990,
                 "url": f"https://www.falabella.com/falabella-cl/product/F{i}"} for i in range(5)]
        self.assertTrue(evaluate_contract(rows, platform="falabella_cl")["contract_pasa"])

    def test_hyperbach_input_requests_recent_chilean_listing_reviews_only(self):
        urls = [f"https://articulo.mercadolibre.cl/MLC-{i}-_JM" for i in range(1, 6)]
        data = actor_input("hyperbach/mercadolibre-reviews-scraper", "comedero lento",
                           max_items=5, target_urls=urls, max_reviews_per_product=5)
        self.assertEqual(data["productUrls"], urls)
        self.assertEqual(data["maxItems"], 30)
        self.assertFalse(data["includeStarsOnly"])
        self.assertEqual(data["sort"], "newest")
        self.assertEqual(data["sitePools"], "own")

    def test_hyperbach_reserves_dataset_rows_for_outcome_and_reviews_for_n50(self):
        urls = [f"https://articulo.mercadolibre.cl/MLC-{i}-producto" for i in range(1, 51)]
        data = actor_input("hyperbach/mercadolibre-reviews-scraper", "comedero lento",
                           max_items=50, target_urls=urls, max_reviews_per_product=1)
        self.assertEqual(len(data["productUrls"]), 50)
        self.assertEqual(data["maxItems"], 100)
        self.assertEqual(data["maxReviewsPerProduct"], 1)

    def test_hyperbach_explicit_15_cap_accepts_one_url(self):
        urls = ["https://articulo.mercadolibre.cl/MLC-1-producto"]
        data = actor_input("hyperbach/mercadolibre-reviews-scraper", "comedero lento",
                           max_items=1, target_urls=urls, max_reviews_per_product=15,
                           date_from_days=90, site_pools="own")
        self.assertEqual(data["maxReviewsPerProduct"], 15)
        self.assertEqual(data["maxItems"], 16)
        self.assertEqual(data["sitePools"], "own")
        self.assertRegex(data["dateFrom"], r"^\d{4}-\d{2}-\d{2}$")

    def test_review_contract_requires_individual_date_and_mlc_site(self):
        rows = [{"record_type": "review", "review_id": f"r{i}", "date": "2026-12-01T12:00:00Z", "review_site": "MLC",
                 "product_id": "MLC1", "review_item_id": "MLC-1"} for i in range(5)]
        rows.append({"record_type": "product", "product_id": "MLC1", "review_id": None, "date": None})
        self.assertTrue(evaluate_review_contract(rows)["contract_pasa"])
        rows[0]["date"] = None
        rows[1]["review_site"] = "MLA"
        self.assertFalse(evaluate_review_contract(rows)["contract_pasa"])


class JchameValidationAuditTests(unittest.TestCase):
    def test_validation_persists_exact_input_before_run_and_response_after(self):
        actor = {"clave": "MLC_RESPALDO", "actor_id": "jchame/mercadolibre-chile-scraper",
                 "plataforma": "mercadolibre_cl", "rol": "respaldo", "validado": False}
        with tempfile.TemporaryDirectory() as tmp:
            registry = Path(tmp) / "actores.json"
            config = Path(tmp) / "config.json"
            registry.write_text(json.dumps({"actores": [actor]}))
            config.write_text(json.dumps({"presupuesto": {"tipo_cambio_clp_usd": 1019.247612,
                "tope_barrida_clp": 3000, "niveles": {"global_mensual_usd": 100,
                "por_actor_clp": 1500, "por_barrida_clp": 3000}},
                "validacion_actores": {"cap_por_actor_clp": 1500}}))

            class Repo:
                def __init__(self): self.quotes=[]; self.finished=[]; self.reserved=0
                def current_spend(self): return {"global_clp": 0.0}
                def actor_spend(self, _actor): return 0.0
                def reserve_budget(self, **_kwargs):
                    self.reserved += 1
                    return {"created": True, "reserva_id": f"r{self.reserved}"}
                def record_validation_pending(self, **kwargs):
                    self.quotes.append(kwargs["quote"])
                    return f"v{len(self.quotes)}"
                def mark_reservation_launched(self, *_args, **_kwargs): pass
                def reconcile_reservation(self, *_args, **_kwargs): pass
                def finish_validation(self, validation_id, **kwargs):
                    self.finished.append((validation_id, kwargs["contract"]))

            repo = Repo()
            adapter = Mock()
            rows = [{"itemId": f"MLC{i}", "title": "Comedero lento", "price": 5000,
                     "currency": "CLP", "siteId": "MLC",
                     "url": f"https://www.mercadolibre.cl/p/MLC{i}"} for i in range(5)]
            adapter.run.side_effect = [{"status": "succeeded", "apify_status": "SUCCEEDED",
                "run_id": f"run{i}", "dataset_id": f"dataset{i}", "items": rows,
                "actor_version": "0.2.22", "started_at": f"2026-12-17T10:0{i}:00Z",
                "finished_at": f"2026-12-17T10:0{i}:10Z", "actual_cost_usd": 0.0075,
                "charged_event_counts": {"apify-default-dataset-item": 5}, "event_usage": {}}
                for i in range(1, 3)]
            quote = {"estimated_clp": 7.64, "estimated_event_usd": 0.0075,
                "fx": {"rate": 1019.247612}, "consultado_en": "2026-12-17T10:00:00Z",
                "pricing_started_at": "2026-05-14T00:29:19Z", "pricing_model": "PAY_PER_EVENT",
                "tarifas_usd": {"apify-default-dataset-item": 0.0015}}
            with patch("radar.v1.validacion.quote_run", return_value=quote):
                report = ActorValidator(repository=repo, config_path=config,
                    registry_path=registry, adapter=adapter).validate(
                        "MLC_RESPALDO", "comedero lento para perros", max_items=5, runs=2)

            expected_input = {"maxPagesPerQuery": 1, "maxItems": 5, "maxItemsPerQuery": 5,
                "searchQueries": ["comedero lento para perros"], "browserFallback": True,
                "failOnBlockedNoItems": True, "includeRaw": False}
            self.assertTrue(report["validado"])
            self.assertEqual(len(repo.quotes), 2)
            self.assertEqual([q["apify_input"] for q in repo.quotes], [expected_input, expected_input])
            self.assertEqual(report["pruebas"][0]["apify_input"], expected_input)
            self.assertEqual(report["pruebas"][0]["apify_response"]["status"], "SUCCEEDED")
            self.assertEqual(report["pruebas"][0]["apify_response"]["resultados_obtenidos"], 5)
            self.assertEqual(repo.finished[0][1]["apify_response"]["run_id"], "run1")


if __name__ == "__main__":
    unittest.main()
