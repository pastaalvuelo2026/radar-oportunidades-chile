import unittest
from datetime import date

from radar.v1.carriles import (
    classify_observation,
    count_publication_reviews_for_delta,
    summarize_direct_demand,
    summarize_reviews,
)
from radar.v1.captura import review_observations


TODAY = date(2026, 12, 17)


def review(*, review_id, scope, confidence, when="2026-12-10T12:00:00Z", listing="MLC1"):
    return {
        "fuente": "mercadolibre_cl",
        "metrica": "review_individual_date",
        "alcance": scope,
        "confianza_vinculo": confidence,
        "entidad_clave_compuesta": f"MLC:{scope}:{listing}",
        "valor_normalizado": {"review_id": review_id, "fecha": when},
    }


class ReviewScopeRulesTests(unittest.TestCase):
    def test_publication_review_confidence_at_least_point_seven_is_direct(self):
        row = review(review_id="r1", scope="publicacion", confidence=0.7)
        self.assertTrue(classify_observation(row, today=TODAY)["elegible_gate"])
        self.assertEqual(summarize_direct_demand([row], today=TODAY, minimum_listings=1)["listings_con_evidencia_directa"], 1)

    def test_publication_review_below_point_seven_is_unlinked_for_gate(self):
        row = review(review_id="r1", scope="publicacion", confidence=0.69)
        self.assertFalse(classify_observation(row, today=TODAY)["elegible_gate"])
        result = summarize_reviews([row], today=TODAY)
        self.assertEqual(result["resenas_publicacion_recientes"], 0)
        self.assertEqual(result["resenas_no_vinculadas_recientes"], 1)

    def test_catalog_review_at_high_confidence_is_complementary_not_direct(self):
        row = review(review_id="r1", scope="catalogo", confidence=0.95)
        classified = classify_observation(row, today=TODAY)
        self.assertFalse(classified["elegible_gate"])
        self.assertEqual(classified["carril"], "senal_catalogo")
        result = summarize_reviews([row], today=TODAY)
        self.assertEqual(result["resenas_catalogo_recientes"], 1)
        self.assertEqual(result["resenas_publicacion_recientes"], 0)

    def test_unlinked_catalog_review_is_preserved_but_not_counted(self):
        row = review(review_id="r1", scope="catalogo", confidence=0.0)
        self.assertFalse(classify_observation(row, today=TODAY)["elegible_gate"])
        result = summarize_reviews([row], today=TODAY)
        self.assertEqual(result["resenas_catalogo_recientes"], 0)
        self.assertEqual(result["resenas_no_vinculadas_recientes"], 1)

    def test_review_delta_counts_only_confident_publication_reviews(self):
        rows = [
            review(review_id="pub-ok", scope="publicacion", confidence=0.8),
            review(review_id="cat-ok", scope="catalogo", confidence=0.99),
            review(review_id="pub-weak", scope="publicacion", confidence=0.5),
        ]
        count = count_publication_reviews_for_delta(rows, period_start=date(2026, 12, 1), period_end=TODAY)
        self.assertEqual(count, 1)

    def test_concept_aggregation_deduplicates_and_separates_scopes(self):
        rows = [
            review(review_id="p1", scope="publicacion", confidence=0.9, listing="MLC1"),
            review(review_id="p1", scope="publicacion", confidence=0.9, listing="MLC1"),
            review(review_id="p2", scope="publicacion", confidence=0.8, listing="MLC2"),
            review(review_id="c1", scope="catalogo", confidence=0.8),
            review(review_id="u1", scope="catalogo", confidence=0.0),
        ]
        result = summarize_reviews(rows, today=TODAY)
        self.assertEqual(result["publicaciones_con_resenas_recientes"], 2)
        self.assertEqual(result["resenas_publicacion_recientes"], 2)
        self.assertEqual(result["resenas_catalogo_recientes"], 1)
        self.assertEqual(result["resenas_no_vinculadas_recientes"], 1)

    def test_catalog_review_never_inherits_a_seller_id(self):
        rows = [{"record_type": "review", "review_id": "r1", "date": "2026-12-10T00:00:00Z",
                 "review_site": "MLC", "review_item_id": "MLC-OTHER", "catalog_product_id": "MLC99",
                 "product_title": "Comedero lento para perros", "input": "https://www.mercadolibre.cl/x/p/MLC99"}]
        result = review_observations(
            rows, canonical_concept="comedero lento para perros",
            target_listings=[{"itemId": "MLC1", "title": "Comedero lento", "seller_id": "seller-1"}],
            actor_id="hyperbach/mercadolibre-reviews-scraper", actor_version="0.1.12",
            run_id="run", captured_at="2026-12-11T00:00:00Z",
        )[0]
        self.assertEqual(result["alcance"], "catalogo")
        self.assertEqual(result["entidad_clave_compuesta"], "MLC:catalogProductId:MLC99")
        self.assertGreaterEqual(result["confianza_vinculo"], 0.7)
        self.assertNotIn("seller_id", result)
        self.assertNotIn("sellerId", result["valor_normalizado"])
        self.assertFalse(classify_observation(result, today=TODAY)["elegible_gate"])

    def test_unknown_review_identity_is_marked_unknown_with_zero_confidence(self):
        rows = [{"record_type": "review", "review_id": "r1", "date": "2026-12-10T00:00:00Z",
                 "review_site": "MLC", "input": "https://www.mercadolibre.cl/"}]
        result = review_observations(
            rows, canonical_concept="comedero lento para perros", target_listings=[],
            actor_id="hyperbach/mercadolibre-reviews-scraper", actor_version="0.1.12",
            run_id="run", captured_at="2026-12-11T00:00:00Z",
        )[0]
        self.assertEqual(result["alcance"], "desconocido")
        self.assertEqual(result["confianza_vinculo"], 0.0)


if __name__ == "__main__":
    unittest.main()
