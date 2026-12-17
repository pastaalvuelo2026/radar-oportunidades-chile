import unittest
from datetime import date

from radar.v1.presentacion import (
    build_barrida_rows,
    build_concept_row,
    build_detail_rows,
    build_publication_rows,
    build_readme_rows,
    build_workbook_data,
    calcular_score,
)


class PresentationTests(unittest.TestCase):
    def test_score_null_when_coverage_below_sixty_percent(self):
        score = calcular_score({"demanda_local": 0.8, "brecha_competitiva": 0.7}, demanda_local_directa=True)
        self.assertIsNone(score["score"])
        self.assertIsNone(score["score_display"])
        self.assertEqual(score["razon"], "cobertura_insuficiente")
        self.assertEqual(score["cobertura_texto"], "2 de 7 dimensiones")

    def test_score_null_without_direct_demand(self):
        score = calcular_score({"demanda_local": 0.9, "tendencia_busqueda": 0.4, "brecha_competitiva": 0.5,
                                "evolucion_marketplace": 0.5, "intencion_social": 0.4},
                               demanda_local_directa=False)
        self.assertIsNone(score["score_display"])
        self.assertEqual(score["razon"], "sin_demanda_local_directa")

    def test_score_renormalizes_available_dimensions(self):
        score = calcular_score({"demanda_local": 1, "tendencia_busqueda": 0}, demanda_local_directa=True,
                               config={"pesos":{"demanda_local":60,"tendencia_busqueda":40},
                                       "score_min_coverage":0.6,"score_display_scale":100})
        self.assertEqual(score["score_display"], 60)
        self.assertEqual(score["cobertura"], 1)

    def test_publication_rows_keep_auto_and_d6_selection_separate(self):
        rows = build_publication_rows([
            {"itemId":"MLC1","title":"Comedero lento perro mixto","position":2,"soldQuantity":25},
            {"itemId":"MLC2","title":"Comedero Perro Elevado + Cuenco Lento","position":1,"productId":"MLC_CAT"},
        ], concept_id="c", snapshot_id="s", canonical_concept="Comedero lento para perros",
            selected_for_d6={"MLC1"})
        self.assertEqual([r["posicion"] for r in rows], [1,2])
        self.assertTrue(rows[0]["relevante_automatico"])
        self.assertFalse(rows[0]["enriquecida_d6"])
        self.assertTrue(rows[1]["enriquecida_d6"])
        self.assertEqual(rows[1]["vendidos_texto_alcance"], "desconocido")
        self.assertIsNone(rows[0]["seller_id"])

    def test_missing_review_outcome_and_seller_id_are_not_fabricated(self):
        rows = build_publication_rows([
            {"itemId": "MLC1", "title": "Comedero lento perro", "seller": "nombre vendedor"},
        ], concept_id="c", snapshot_id="s", canonical_concept="Comedero lento para perros",
           review_stats={"MLC1": {"resenas_90d": 0, "estado": "pendiente"}})
        self.assertIsNone(rows[0]["resenas_recientes_observadas"])
        self.assertEqual(rows[0]["estado_extraccion_resenas"], "pendiente")
        self.assertIsNone(rows[0]["seller_id"])

    def test_concept_row_preserves_nulls_and_two_relevance_counts(self):
        row = build_concept_row(
            concept={"concepto_id":"c","nombre_canonico":"X","nombre_normalizado":"x"},
            snapshot={"snapshot_id":"s","fecha_captura":"2026-12-17"},
            investigation={"consulta_original":"x"},
            decision={"veredicto":"INDETERMINADO","razon":"muestra_insuficiente_efectiva"},
            sample={"n_efectivo_resenas":2,"n_solicitados":50,"n_obtenidos":10,"n_relevantes":5,"cobertura_muestra":.4},
            recency={"indice_recencia_muestra":None,"razon":"no_calculable_cobertura_insuficiente"},
            review_counts={"resenas_publicacion_chile":1,"resenas_catalogo_chile":26},
            score={"score_display":None,"cobertura_texto":"1 de 7 dimensiones"},
            automatic_relevant=8, manually_relevant=5, next_action="revisar",
        )
        self.assertIsNone(row["indice_recencia_muestra"])
        self.assertIsNone(row["score"])
        self.assertEqual(row["N_relevantes_automatico"],8)
        self.assertEqual(row["N_relevantes_manual"],5)
        self.assertEqual(row["razon_indice_recencia"], "no_calculable_cobertura_insuficiente")
        self.assertEqual(row["cobertura_muestra"], "40%")

    def test_detail_keeps_direct_indirect_and_score_reason_separate(self):
        rows = build_detail_rows(
            concept={"nombre_canonico":"X"}, snapshot={"fecha_captura":"2026-12-17","snapshot_id":"s"},
            investigation={"consulta_original":"q"}, decision={"veredicto_texto":"INDETERMINADO"},
            sample={"n_efectivo_resenas":2,"n_relevantes":5,"cobertura_muestra":.4},
            recency={"indice_recencia_muestra":None,"razon":"no_calculable"},
            review_counts={"resenas_publicacion_chile":1,"resenas_catalogo_chile":26,"publicaciones_viables_gate":1},
            offer={"publicaciones":5,"publicaciones_relevantes_automatico":8,"publicaciones_relevantes_manual":5},
            score={"score_display":None,"razon":"cobertura_insuficiente","cobertura_texto":"1 de 7 dimensiones"},
            pending=["Trends"], disclaimer="Muestra.")
        values={row[0]:row[1] for row in rows[1:]}
        self.assertEqual(values["DEMANDA DIRECTA · RESEÑAS PUBLICACIÓN CHILE"],1)
        self.assertEqual(values["DEMANDA INDIRECTA · RESEÑAS CATÁLOGO CHILE (NO GATE)"],26)
        self.assertEqual(values["SCORE"],"—")
        self.assertEqual(values["RELEVANCIA AUTOMÁTICA"],8)
        self.assertEqual(values["RELEVANCIA MANUAL"],5)

    def test_detail_flags_stale_price_stock_and_formats_window_coverage(self):
        rows = build_detail_rows(
            concept={"nombre_canonico": "X"}, snapshot={"fecha_captura": "2026-12-01", "snapshot_id": "s"},
            investigation={"consulta_original": "q"}, decision={"veredicto_texto": "INDETERMINADO"},
            sample={"n_efectivo_resenas": 2, "n_relevantes": 5, "cobertura_muestra": .4},
            recency={"indice_recencia_muestra": None, "razon": "no_calculable_cobertura_insuficiente",
                     "cobertura_actual": .2, "cobertura_previa": .2},
            review_counts={}, offer={}, score={"score_display": None}, pending=[], disclaimer="Muestra.",
            now=date(2026, 12, 17))
        values={row[0]:row[1] for row in rows[1:]}
        self.assertEqual(values["COBERTURA VENTANA ACTUAL"], "20%")
        self.assertEqual(values["COBERTURA VENTANA PREVIA"], "20%")
        self.assertIn("vencidos", values["VIGENCIA"])
        self.assertEqual(values["RAZÓN ÍNDICE RECENCIA"], "no_calculable_cobertura_insuficiente")

    def test_barridas_deduplicates_investigation_to_latest_snapshot(self):
        rows = build_barrida_rows([
            {"investigacion_id":"i","snapshot_id":"old","fecha_captura":"2026-01-01","estado":"ok"},
            {"investigacion_id":"i","snapshot_id":"new","fecha_captura":"2026-02-01","estado":"parcial"},
        ], concept_name="X", concept_id="c")
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["snapshot_id"],"new")

    def test_workbook_contains_six_prefixed_tabs_and_generated_glossary(self):
        workbook=build_workbook_data(concept_rows=[{"concepto_id":"c"}], publication_rows=[],
            detail_rows=[["Campo","Valor"]], barrida_rows=[], budget={"mes":"2026-12"})
        self.assertEqual(len(workbook),6)
        self.assertEqual(set(workbook), {
            "v1 · Conceptos", "v1 · Publicaciones", "v1 · Detalle concepto",
            "v1 · Mis barridas", "v1 · Presupuesto", "v1 · Cómo leer esto",
        })
        glossary=workbook["v1 · Cómo leer esto"]
        self.assertGreater(len(glossary),1)
        self.assertEqual(glossary[0][0],"Campo")
        self.assertEqual(workbook["v1 · Presupuesto"][0], ["Presupuesto Radar v1","Valor"])
        self.assertEqual(workbook["v1 · Conceptos"][0], ["concepto_id"])
        self.assertEqual(workbook["v1 · Publicaciones"], [["Sin datos"]])

    def test_workbook_tables_keep_expected_identity_and_relevance_columns(self):
        workbook=build_workbook_data(
            concept_rows=[{"concepto_id":"c", "N_efectivo":2, "cobertura_muestra":"40%", "score":None}],
            publication_rows=[{"item_id":"MLC1", "relevante_automatico":True,
                               "enriquecida_d6":False, "vendidos_texto_alcance":"desconocido"}],
            detail_rows=[["Campo","Valor"]], barrida_rows=[], budget={})
        self.assertEqual(workbook["v1 · Conceptos"][0], ["concepto_id", "N_efectivo", "cobertura_muestra", "score"])
        self.assertEqual(workbook["v1 · Publicaciones"][0], [
            "item_id", "relevante_automatico", "enriquecida_d6", "vendidos_texto_alcance"])


if __name__ == "__main__":
    unittest.main()
