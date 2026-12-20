import unittest

from radar.v1.captura import build_diagnostic, listing_observations, platform_summary, review_observations


class CaptureNormalizationTests(unittest.TestCase):
    def test_apify_catalog_fields_and_unrelated_prices(self):
        rows = [
            {"id": "MLC2104369723", "product_id": "MLC2097460530",
             "title": "Squishy antiestrés 8 piezas", "price": 40656,
             "sold_quantity": 50, "reviews_count": 9,
             "link": "https://www.mercadolibre.cl/p/MLC2097460530"},
            {"id": "MLC2", "title": "Brocas para metal", "price": 6690},
        ]
        obs = listing_observations("mercadolibre_cl", rows[0], canonical_concept="squishy antiestrés",
                                   actor_id="actor", actor_version="1", run_id="r", index=0)
        sold = next(o for o in obs if o["metrica"] == "vendidos_texto")
        self.assertEqual(sold["valor_normalizado"]["contador_original"], 50)
        self.assertEqual(sold["alcance"], "catalogo")
        summary = platform_summary("mercadolibre_cl", rows, canonical_concept="squishy antiestrés")
        self.assertEqual(summary["precios_clp"], {"n": 1, "mediana": 40656})
        self.assertEqual(summary["frescura"]["estado"], "frescura_fuente_no_verificada")

    def test_source_timestamp_is_distinct_from_query_time(self):
        summary = platform_summary("mercadolibre_cl", [
            {"id": "MLC1", "title": "Squishy", "scrapedAt": "2026-12-19T12:00:00Z"},
            {"id": "MLC2", "title": "Squishy"},
        ], canonical_concept="squishy")
        self.assertEqual(summary["frescura"]["registros_con_fecha_fuente"], 1)
        self.assertEqual(summary["frescura"]["registros_sin_fecha_fuente"], 1)

    def test_catalog_sales_counter_is_not_attributed_to_individual_listing(self):
        row = {"itemId": "MLC1", "productId": "MLC99", "title": "Comedero lento para perros",
               "price": 10000, "currency": "CLP", "siteId": "MLC", "soldQuantity": 500,
               "url": "https://www.mercadolibre.cl/item/p/MLC99"}
        obs = listing_observations("mercadolibre_cl", row, canonical_concept="comedero lento para perros",
                                   actor_id="actor", actor_version="1", run_id="r1", index=0)
        sold = next(x for x in obs if x["metrica"] == "vendidos_texto")
        self.assertEqual(sold["alcance"], "catalogo")
        self.assertEqual(sold["entidad_clave_compuesta"], "MLC:catalogo:MLC99")
        self.assertEqual(sold["geografia_ventas"], "desconocida")

    def test_listing_sales_and_aggregate_reviews_remain_separate(self):
        row = {"itemId": "MLC1", "title": "Comedero lento para perros", "price": 10000,
               "currency": "CLP", "siteId": "MLC", "soldQuantity": 50, "reviewCount": 12,
               "url": "https://articulo.mercadolibre.cl/MLC-1-_JM"}
        obs = listing_observations("mercadolibre_cl", row, canonical_concept="comedero lento para perros",
                                   actor_id="actor", actor_version="1", run_id="r1", index=0)
        sold = next(x for x in obs if x["metrica"] == "vendidos_texto")
        reviews = next(x for x in obs if x["metrica"] == "reviews_count")
        self.assertEqual(sold["alcance"], "publicacion")
        self.assertEqual(reviews["valor_normalizado"]["fechas_individuales"], False)
        self.assertIsNone(reviews["periodo_inicio"])

    def test_marketplaces_are_summarized_separately_and_no_verdict_is_invented(self):
        ml = [{"itemId": "MLC1", "title": "Comedero lento para perros", "price": 10000,
               "soldQuantity": 25, "url": "https://articulo.mercadolibre.cl/MLC-1-_JM"}]
        fal = [{"id": "F1", "sku_id": "F1", "name": "Comedero lento para perros", "price_clp": 12000,
                "seller_id": "seller1", "url": "https://www.falabella.com/falabella-cl/product/F1"}]
        self.assertEqual(platform_summary("mercadolibre_cl", ml, canonical_concept="comedero lento para perros")["precios_clp"]["mediana"], 10000)
        self.assertEqual(platform_summary("falabella_cl", fal, canonical_concept="comedero lento para perros")["vendedores_unicos_identificados"], 1)
        report = build_diagnostic(query="comedero lento para perros", concept_id="c", investigation_id="i",
                                  snapshot_id="s", parametros_hash="h", runs={"mercadolibre_cl":{"items":ml},"falabella_cl":{"items":fal}},
                                  captured_at="2026-12-17T10:30:00+00:00")
        self.assertEqual(report["veredicto"], "INDETERMINADO")
        self.assertIsNone(report["score"])
        self.assertIn("mercadolibre_cl", report["fuentes"])
        self.assertIn("falabella_cl", report["fuentes"])

    def test_diagnostic_shows_recent_exact_reviews_but_keeps_gate_indeterminate_below_listing_minimum(self):
        report = build_diagnostic(query="comedero lento", concept_id="c", investigation_id="i",
                                  snapshot_id="s", parametros_hash="h", runs={},
                                  captured_at="2026-12-17T10:30:00+00:00",
                                  review_summary={"recent_listing_reviews": 8,
                                                  "listings_with_recent_reviews": 3,
                                                  "ambiguous_catalog_reviews": 5,
                                                  "reviewed_listings": 4})
        self.assertEqual(report["demanda_directa"]["estado"], "insuficiente_para_gate")
        self.assertEqual(report["demanda_directa"]["resenas_individuales_90d_atribuibles_a_publicacion"], 8)
        self.assertEqual(report["demanda_directa"]["publicaciones_con_senal_directa_90d"], 3)
        self.assertEqual(report["demanda_directa"]["resenas_catalogo_sin_vinculo_al_concepto"], 5)
        self.assertIsNone(report["score"])

    def test_review_rows_keep_date_and_publication_or_catalog_scope_separate(self):
        rows = [
            {"record_type": "review", "review_id": "r1", "date": "2026-12-01T00:00:00Z",
             "review_site": "MLC", "review_item_id": "MLC1", "product_id": "MLC1", "rating": 5},
            {"record_type": "review", "review_id": "r2", "date": "2026-12-02T00:00:00Z",
             "review_site": "MLC", "review_item_id": "MLC2", "review_catalog_id": "MLC99",
             "product_id": "MLC99", "input": "https://www.mercadolibre.cl/comedero/p/MLC99"},
            {"record_type": "review", "review_id": "r3", "date": "2026-12-02T00:00:00Z", "review_site": "MLA"},
        ]
        out = review_observations(rows, canonical_concept="comedero lento para perros",
                                  target_listings=[{"itemId":"MLC1","title":"Slow Feeder para perro"}],
                                  actor_id="hyperbach/mercadolibre-reviews-scraper", actor_version="0.1.12",
                                  run_id="r", captured_at="2026-12-03T00:00:00Z")
        self.assertEqual(len(out), 2)
        self.assertEqual(out[0]["alcance"], "publicacion")
        self.assertEqual(out[0]["periodo_inicio"], "2026-12-01T00:00:00Z")
        self.assertEqual(out[0]["valor_normalizado"]["identity_match"], True)
        self.assertEqual(out[1]["alcance"], "catalogo")
        self.assertEqual(out[1]["entidad_clave_compuesta"], "MLC:catalogo:input:MLC99")
        self.assertEqual(out[1]["confianza_vinculo"], 0.0)
        self.assertEqual(out[1]["valor_normalizado"]["review_item_id"], "MLC2")
        self.assertEqual(out[1]["valor_normalizado"]["identity_match"], False)


if __name__ == "__main__":
    unittest.main()
