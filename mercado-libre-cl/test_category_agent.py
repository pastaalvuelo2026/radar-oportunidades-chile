"""Fixtures sintéticos. No representan extracciones reales."""
import unittest
import io
import json
from unittest.mock import patch

import category_agent as category
import agent


class CategoryTests(unittest.TestCase):
    def test_urls(self):
        self.assertTrue(category.is_category_url("https://www.mercadolibre.cl/mas-vendidos/MLC434767"))
        self.assertEqual(category.category_input("https://www.mercadolibre.cl/mas-vendidos/MLC434767"),
                         ("MLC434767", []))
        self.assertTrue(category.is_category_url("https://listado.mercadolibre.cl/animales-mascotas/cepillos-peines"))
        self.assertFalse(category.is_category_url("https://www.mercadolibre.cl/p/MLC29340570"))
        self.assertEqual(agent.catalog_from_url("https://www.mercadolibre.cl/p/MLC29340570"), "MLC29340570")
        with self.assertRaises(ValueError):
            category.category_input("https://evil.example/mas-vendidos/MLC434767")
        self.assertEqual(category.slug("Animales y Mascotas"), category.slug("animales-mascotas"))

    def test_selection(self):
        ranking = [{"productId": "MLC10", "position": 2}, {"productId": "MLC11", "position": 1},
                   {"productId": "MLC12", "position": 3, "isAd": True}]
        sample = [{"product_id": "MLC10", "id": "MLC100", "position": 1},
                  {"product_id": "MLC13", "id": "MLC101", "position": 2},
                  {"product_id": "MLC14", "is_ad": True}, {"id": "MLC999"}]
        selected = category.select_finalists(ranking, sample)
        self.assertEqual([x["catalog"] for x in selected], ["MLC11", "MLC10", "MLC13"])
        self.assertIsNone(selected[1]["search_position"])
        self.assertEqual(selected[1]["listing_position"], 1)
        self.assertEqual(category.ranking_for(selected[2], "MLC1"), [])

    def test_five_distinct_unknowns_retained(self):
        rows = [{"product_id": f"MLC{i}", "position": i} for i in range(1, 12)]
        selected = category.select_finalists([], rows + rows)
        self.assertEqual(len(selected), 5)
        self.assertEqual(len({x["catalog"] for x in selected}), 5)

    def test_dry_run_never_extracts(self):
        with patch.dict("os.environ", {}, clear=True), patch.object(agent, "extract") as extract:
            plan = category.dry_run("https://www.mercadolibre.cl/mas-vendidos/MLC434767")
        extract.assert_not_called()
        self.assertEqual(plan["shared_max_usd"], 2)
        self.assertFalse(plan["network_extractions"])

    def test_category_activity_separate_from_finalists_and_ranking(self):
        # Fixtures sintéticos: la publicación con más ventas puede quedar fuera.
        rows = [{"id": "MLC1", "product_id": "MLC10", "sold_quantity": 50, "position": 1},
                {"id": "MLC2", "product_id": "MLC20", "sold_quantity": 5000, "position": 15},
                {"id": "MLC3", "product_id": "MLC30", "sold_quantity": 9000, "is_ad": True}]
        summary = category.category_sample_summary({"category_sample": rows + rows,
            "category_ranking": [{"ok": False, "error": "blocked"}]},
            [{"source": "category_sample", "acquisition": "reutilizada"}], [{"catalog": "MLC10"}])
        self.assertFalse(summary["official_ranking_available"])
        self.assertEqual(summary["publications_observed"], 2)
        self.assertEqual(summary["highest_reported_counters"][0]["catalog"], "MLC20")
        self.assertFalse(summary["highest_reported_counters"][0]["finalist"])
        self.assertEqual(summary["source"]["acquisition"], "reutilizada")

    def test_listing_path(self):
        fixture = {"path_from_root": [
            {"id": "MLC1071", "name": "Mascotas"}, {"id": "MLC1072", "name": "Perros"},
            {"id": "MLC1076", "name": "Estética y Cuidado"},
            {"id": "MLC434767", "name": "Artículos de Peluquería"}]}
        with patch.object(category, "urlopen", return_value=io.BytesIO(json.dumps(fixture).encode())):
            url = category.listing_url("https://www.mercadolibre.cl/mas-vendidos/MLC434767", "MLC434767")
        self.assertEqual(url, "https://listado.mercadolibre.cl/animales-mascotas/perros/estetica-cuidado/articulos-peluqueria")
        self.assertEqual(category.slug("Artículos de Peluquería"), category.slug("articulos-peluqueria"))

    def test_sample_resolves_only_matching_path(self):
        path = [{"id": "MLC1071", "name": "Mascotas"},
                {"id": "MLC1072", "name": "Perros"},
                {"id": "MLC434767", "name": "Artículos de Peluquería"}]
        url = "https://listado.mercadolibre.cl/animales-mascotas/perros/articulos-peluqueria"
        response = io.BytesIO(json.dumps({"path_from_root": path}).encode())
        with patch.object(category, "urlopen", return_value=response):
            self.assertEqual(category.resolve_from_sample(url, [{"category_id": "MLC123"}]), "MLC434767")


    def test_category_conjunction_matches_official_path(self):
        # Fixture sintético del árbol oficial; el enlace omite la conjunción.
        path = [{"id": "MLC1", "name": "Juegos y Juguetes"},
                {"id": "MLC2", "name": "Juguetes Antiestrés e Ingenio"},
                {"id": "MLC3", "name": "Squishys"}]
        class Response(io.BytesIO):
            pass
        with patch.object(category, "urlopen", return_value=Response(json.dumps({"path_from_root": path}).encode())):
            self.assertEqual(category.resolve_from_sample(
                "https://listado.mercadolibre.cl/juegos-juguetes/juguetes-antiestres-ingenio/",
                [{"category_id": "MLC3"}]), "MLC2")

    def test_category_does_not_match_unrelated_path(self):
        path = [{"id": "MLC1", "name": "Juegos y Juguetes"},
                {"id": "MLC4", "name": "Juegos de Mesa"}]
        with patch.object(category, "urlopen", return_value=io.BytesIO(json.dumps({"path_from_root": path}).encode())):
            with self.assertRaises(ValueError):
                category.resolve_from_sample(
                    "https://listado.mercadolibre.cl/juegos-juguetes/juguetes-antiestres-ingenio/",
                    [{"category_id": "MLC4"}])


if __name__ == "__main__":
    unittest.main()
