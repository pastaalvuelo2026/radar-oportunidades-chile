from datetime import date, timedelta
import unittest

from radar.v1.captura import _confidence
from radar.v1.decision_v1 import (analyze_sample, assess_review_sample, decide_sample, platform_views, recency_index,
                                   verified_review_outcome_listing_ids)


TODAY = date(2026, 12, 17)


def listings(n=50):
    return [{"itemId": f"MLC{i}", "title": "Comedero lento para perros", "seller_id": f"s{i}",
             "in_stock": True} for i in range(n)]


def review(review_id, item_id, days_ago, *, scope="publicacion", confidence=0.9):
    return {"fuente": "mercadolibre_cl", "alcance": scope, "confianza_vinculo": confidence,
            "valor_normalizado": {"review_id": review_id,
                                  "fecha": (TODAY - timedelta(days=days_ago)).isoformat(),
                                  "review_item_id": item_id}}


class SampleDecisionTests(unittest.TestCase):
    def test_five_requested_is_insufficient_effective_sample(self):
        data = analyze_sample(listings(5), platform="mercadolibre_cl", canonical_concept="comedero lento para perros",
                              requested=50, review_outcome_listing_ids=[f"MLC{i}" for i in range(5)], today=TODAY)
        decision = decide_sample(data, {"estado": "no_calculable", "indice_recencia_muestra": None})
        self.assertEqual(data["n_solicitados"], 50)
        self.assertEqual(data["n_efectivo_resenas"], 5)
        self.assertNotEqual(decision["razon"], "muestra_insuficiente_efectiva")

    def test_sample_counts_requested_returned_unique_relevant_and_reviewed(self):
        rows = listings(50) + [listings(1)[0], {"itemId": "MLC_EXTRA", "title": "Producto completamente distinto"}]
        data = analyze_sample(rows, platform="mercadolibre_cl", canonical_concept="comedero lento para perros",
                              requested=50, review_outcome_listing_ids=[f"MLC{i}" for i in range(42)], today=TODAY)
        self.assertEqual(data["n_obtenidos"], 52)
        self.assertEqual(data["n_unicos"], 51)
        self.assertEqual(data["n_relevantes"], 50)
        self.assertEqual(data["n_efectivo_resenas"], 42)

    def test_integrated_assessment_builds_sample_recency_and_verdict(self):
        rows = listings(50)
        product_outcomes = [{"record_type": "product", "product_id": f"MLC{i}",
                             "status": "no_reviews"} for i in range(40)]
        bundle = assess_review_sample(rows, product_outcomes, [], platform="mercadolibre_cl",
            canonical_concept="comedero lento para perros", requested=50, today=TODAY)
        self.assertEqual(bundle["muestra"]["n_efectivo_resenas"], 40)
        self.assertEqual(bundle["indice_recencia_muestra"]["estado"], "no_calculable")
        self.assertEqual(bundle["decision"]["veredicto"], "NO_CUMPLE")

    def test_catalog_reviews_never_count_toward_demand_or_recency(self):
        obs = [review(f"r{i}", f"MLC{i}", i, scope="catalogo", confidence=0.95) for i in range(15)]
        sample = analyze_sample(listings(), platform="mercadolibre_cl", canonical_concept="comedero lento para perros",
                                requested=50, review_observations=obs,
                                review_outcome_listing_ids=[f"MLC{i}" for i in range(50)], today=TODAY)
        idx = recency_index(obs, today=TODAY, current_window_coverage=1, previous_window_coverage=1)
        self.assertEqual(sample["resenas_publicacion_fechadas_90d"], 0)
        self.assertEqual(idx["resenas_actuales_muestra"], 0)

    def test_recency_requires_verified_coverage(self):
        obs = [review("recent", "MLC1", 3), review("old", "MLC2", 50)]
        idx = recency_index(obs, today=TODAY, current_window_coverage=0.4, previous_window_coverage=None)
        self.assertIsNone(idx["indice_recencia_muestra"])
        self.assertEqual(idx["estado"], "no_calculable")

    def test_only_complete_or_explicit_no_reviews_rows_count_as_review_coverage(self):
        actor_rows = [
            {"record_type": "product", "product_id": "MLC1", "verdict": "COMPLETE"},
            {"record_type": "product", "product_id": "MLC-2", "status": "no_reviews"},
            {"record_type": "product", "product_id": "MLC3", "verdict": "CAPPED"},
        ]
        self.assertEqual(verified_review_outcome_listing_ids(actor_rows, ["MLC1", "MLC2", "MLC3"]),
                         {"MLC1", "MLC2"})

    def test_ventana_previa_insuficiente_no_calcula(self):
        idx = recency_index([review("recent", "MLC1", 2), review("previous", "MLC2", 45)],
                            today=TODAY, current_window_coverage=0.5, previous_window_coverage=0.1)
        self.assertIsNone(idx["indice_recencia_muestra"])
        self.assertEqual(idx["razon"], "no_calculable_cobertura_insuficiente")

    def test_indice_no_usa_cobertura_global_para_ventanas(self):
        rows = listings(5)
        outcomes = [{"record_type": "product", "product_id": f"MLC{i}", "verdict": "COMPLETE"} for i in range(5)]
        result = assess_review_sample(rows, outcomes, [review("r", "MLC0", 2)],
            platform="mercadolibre_cl", canonical_concept="comedero lento para perros", requested=5, today=TODAY)
        idx = result["indice_recencia_muestra"]
        self.assertEqual(result["muestra"]["cobertura_muestra"], 1)
        self.assertEqual(idx["cobertura_actual"], .2)
        self.assertEqual(idx["cobertura_previa"], 0)
        self.assertIsNone(idx["indice_recencia_muestra"])

    def test_zero_previous_window_is_activity_emergent_in_sample(self):
        idx = recency_index([review("recent", "MLC1", 2)], today=TODAY,
                            current_window_coverage=0.5, previous_window_coverage=0.5)
        self.assertEqual(idx["estado"], "actividad_emergente_en_muestra")
        self.assertIsNone(idx["indice_recencia_muestra"])

    def test_weak_demand_no_cumple_only_after_effective_n_and_coverage_gates(self):
        sample = {"n_efectivo_resenas": 42, "n_unicos": 50, "n_relevantes": 45,
                  "cobertura_muestra": 0.84, "resenas_publicacion_fechadas_90d": 2,
                  "vendedores_con_stock_y_resenas": 1}
        decision = decide_sample(sample, {"indice_recencia_muestra": None})
        self.assertEqual(decision["veredicto"], "NO_CUMPLE")
        self.assertEqual(decision["razon"], "demanda_debil_en_muestra")
        self.assertIn("en_muestra_N_efectivo=42", decision["veredicto_texto"])

    def test_insufficient_sample_is_not_no_cumple(self):
        sample = {"n_efectivo_resenas": 4, "n_unicos": 15, "n_relevantes": 12,
                  "cobertura_muestra": 1, "resenas_publicacion_fechadas_90d": 0}
        self.assertEqual(decide_sample(sample, {})["veredicto"], "INDETERMINADO")

    def test_insufficient_coverage_is_not_no_cumple(self):
        sample = {"n_efectivo_resenas": 45, "n_unicos": 50, "n_relevantes": 45,
                  "cobertura_muestra": 0.15, "resenas_publicacion_fechadas_90d": 1}
        decision = decide_sample(sample, {})
        self.assertEqual(decision["veredicto"], "INDETERMINADO")
        self.assertEqual(decision["razon"], "cobertura_insuficiente")

    def test_stable_path_reports_sample_bound_verdict(self):
        sample = {"n_efectivo_resenas": 42, "n_unicos": 50, "n_relevantes": 45,
                  "cobertura_muestra": 0.84, "resenas_publicacion_fechadas_90d": 15,
                  "vendedores_con_stock_y_resenas": 5}
        decision = decide_sample(sample, {})
        self.assertEqual(decision["veredicto"], "CUMPLE")
        self.assertIn("en_muestra_N_efectivo=42", decision["veredicto_texto"])

    def test_umbral_configurado_y_fallback(self):
        sample = {"n_efectivo_resenas": 5, "n_unicos": 5, "n_relevantes": 5,
                  "cobertura_muestra": 1, "resenas_publicacion_fechadas_90d": 0}
        stable = {"muestra_efectiva_minima": 40, "cobertura_muestra_min": .3,
                  "resenas_publicacion_90d_min": 15, "vendedores_con_stock_y_resenas_max": 5}
        self.assertEqual(decide_sample(sample, {}, stable=stable, minimum_effective_config={"valor": 5})["veredicto"], "NO_CUMPLE")
        with self.assertWarns(UserWarning):
            self.assertEqual(decide_sample(sample, {}, stable=stable, minimum_effective_config={"valor": None})["razon"], "muestra_insuficiente_efectiva")
        with self.assertRaises(ValueError):
            decide_sample(sample, {}, stable={**stable, "muestra_efectiva_minima": None}, minimum_effective_config={"valor": None})

    def test_heuristica_sinonimos_y_mixtos_d6(self):
        concept = "comedero lento para perros"
        cases = {
            "bowl antiglotón": 0.4,
            "plato lento perro": 0.67,
            "comedero antiansiedad": 0.4,
            "comedero antiansiedad para perro": 0.66,
            "comedero lento para perros y gatos": 1.0,
        }
        for title, expected in cases.items():
            with self.subTest(title=title):
                self.assertEqual(_confidence(concept, title), expected)

    def test_d6_catalog_no_reviews_does_not_cover_listing(self):
        listings_ids = ["MLC4351520924", "MLC4759933188", "MLC4545007664"]
        outcomes = [
            {"record_type": "product", "product_id": "MLC4351520924", "verdict": "COMPLETE"},
            {"record_type": "product", "product_id": "MLC4759933188", "verdict": "COMPLETE"},
            {"record_type": "product", "product_id": "MLC79809837", "status": "no_reviews"},
        ]
        covered = verified_review_outcome_listing_ids(outcomes, listings_ids)
        self.assertEqual(covered, {"MLC4351520924", "MLC4759933188"})
        outcomes.append({"record_type": "product", "product_id": "MLC4545007664", "status": "no_reviews"})
        self.assertIn("MLC4545007664", verified_review_outcome_listing_ids(outcomes, listings_ids))

    def test_platform_decisions_are_not_merged(self):
        result = platform_views({"mercadolibre_cl": {"veredicto": "CUMPLE"},
                                 "falabella_cl": {"veredicto": "NO_CUMPLE"}})
        self.assertEqual(result["corroboracion"], "no_comparable_en_v1")
        self.assertEqual(len(result["por_plataforma"]), 2)


if __name__ == "__main__":
    unittest.main()
