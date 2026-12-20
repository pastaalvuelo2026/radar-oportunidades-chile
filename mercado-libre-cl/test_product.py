"""Pruebas unitarias con datos sintéticos. No usan servicios ni credenciales."""
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
from analysis_product import analyze, review_id, country, trend_timing
from agent import catalog_from_url, inputs, collect

NOW = datetime(2026, 12, 19, 2, tzinfo=timezone.utc)


def fixture_review(i, days, country_code="CL"):
    return {"id": "mercadolibre-review:" + str(i), "productId": "MLC123",
            "authorCountry": country_code, "publishedAt": (NOW - timedelta(days=days)).isoformat(),
            "rating": 2, "text": "Hace ruido"}


class ProductTests(unittest.TestCase):
    def test_visible_sales_preserves_actual_counter_and_scope(self):
        listing = {"id": "MLC2104369723", "product_id": "MLC2097460530",
                   "subtitle": "Nuevo  |  +50 vendidos", "sold_quantity": 50,
                   "currency": "CLP", "price": 40656}
        result = analyze("MLC2097460530", [listing], [], [], [], NOW)
        self.assertEqual(result["sold_text"], "+50 vendidos")
        self.assertEqual(result["sold_scope"], "publicación observada (catálogo identificado)")
        listing.pop("subtitle")
        self.assertEqual(analyze("MLC2097460530", [listing], [], [], [], NOW)["sold_text"],
                         "50 vendidos (valor informado por fuente)")

    def test_squishys_real_capture_projection_and_no_seller_sales(self):
        # Proyección de campos leídos de Neon el 20-12-2026, no extracción nueva.
        catalog = "MLC2097460530"
        product = {"id": "MLC2104369723", "product_id": catalog, "price": 40657,
                   "currency": "CLP", "subtitle": "Nuevo  |  +50 vendidos",
                   "sold_quantity": 50, "seller_id": 2405118602, "seller_sales": "+1000"}
        newest = {"id": product["id"], "product_id": catalog, "price": 40656,
                  "currency": "CLP", "sold_quantity": 50}
        unrelated = {"id": "MLC4045562394", "product_id": "MLC2071266612",
                     "price": 6690, "currency": "CLP", "sold_quantity": 100}
        r = analyze(catalog, [newest, unrelated], [], [], [], NOW,
                    source_data={"products": [product], "competition": [unrelated, newest]})
        self.assertEqual(r["sold_text"], "+50 vendidos")
        self.assertEqual(r["sold_source"], "products")
        self.assertEqual(r["price_median_clp"], 40656)
        self.assertEqual(r["sellers_observed"], 1)
        self.assertEqual(r["momentum_validated"], "no evaluable")
        # Fixtures sintéticos: ni otro catálogo ni el contador del vendedor son sustitutos.
        bare = {"id": product["id"], "product_id": catalog, "seller_sales": "+1000"}
        other = dict(product, product_id="MLC999")
        other_listing = dict(product, id="MLC999")
        rank = {"productId": catalog, "itemId": "MLC999", "soldText": "+5000 vendidos"}
        self.assertEqual(analyze(catalog, [bare], [], [rank], [], NOW,
            source_data={"products": [other, other_listing]})["sold_text"], "no sé")
        rank["itemId"] = bare["id"]
        self.assertEqual(analyze(catalog, [bare], [], [rank], [], NOW)["sold_text"], "+5000 vendidos")

    def test_url_validation(self):
        self.assertEqual(catalog_from_url("https://www.mercadolibre.cl/p/MLC123"), "MLC123")
        self.assertEqual(catalog_from_url("https://articulo.mercadolibre.cl/MLC-123-_JM"), "MLC123")
        with self.assertRaises(ValueError):
            catalog_from_url("https://mercadolibre.cl.example.org/p/MLC123")

    def test_windows_dedup_and_country(self):
        rows = [fixture_review(1, 1), fixture_review(2, 30), fixture_review(3, 60),
                fixture_review(4, 90), fixture_review(5, 2, "CO"), fixture_review(6, 3, None)]
        rows.append(dict(rows[0], id="1"))
        result = analyze("MLC123", [], rows, [], [], NOW)
        self.assertEqual(result["counts_cl_30d"], [1, 1, 1])
        self.assertEqual(result["momentum"], "no evaluable")
        self.assertEqual(result["decision"], "En seguimiento")
        self.assertEqual(result["complaints"]["ruido"], 3)
        self.assertEqual(country(None), "Desconocido")
        self.assertEqual(review_id(rows[0]["id"]), "1")

    def test_verified_comparable_windows_only(self):
        rows = [fixture_review(i, 1 if i < 30 else 31) for i in range(50)]
        result = analyze("MLC123", [], rows, [], [], NOW)
        self.assertEqual(result["momentum"], "no evaluable")
        result = analyze("MLC123", [], rows, [], [], NOW,
                         {"verified": True, "method": "fixture exhaustivo"})
        self.assertEqual(result["momentum"], "favorable")

    def test_missing_trends_not_zero(self):
        self.assertEqual(trend_timing([], NOW)[0], "no evaluable")
        self.assertEqual(inputs("products", "MLC123")["productUrls"],
                         ["https://www.mercadolibre.cl/p/MLC123"])

    def test_observed_momentum_never_validates_itself(self):
        rows = [fixture_review(i, 1 if i < 10 else 31 if i < 18 else 61)
                for i in range(24)]
        result = analyze("MLC123", [], rows, [], [], NOW, observed_comparable=True)
        self.assertEqual(result["counts_cl_30d"], [10, 8, 6])
        self.assertEqual(result["momentum_status"], "observado provisional")
        self.assertEqual(result["momentum_validated"], "no evaluable")
        self.assertAlmostEqual(result["variation_observed_pct"][0], 25)
        self.assertEqual(result["decision"], "En seguimiento")

    def test_missing_comparable_sample_has_no_variation(self):
        result = analyze("MLC123", [], [fixture_review(1, 1)], [], [], NOW)
        self.assertEqual(result["variation_observed_pct"], ["no sé", "no sé"])
        self.assertEqual(result["momentum_status"], "no evaluable")

    def test_source_failure_is_partial(self):
        with patch("agent.seed_pilot"), patch("agent.cached", return_value=None), \
             patch("agent.verify_pricing", side_effect=ValueError("fixture sin servicio")):
            catalog, data, limitations, used = collect(None, "fixture", "MLC123",
                                                       "https://www.mercadolibre.cl/p/MLC123")
        self.assertEqual(catalog, "MLC123")
        self.assertFalse(data)
        self.assertTrue(limitations)
        self.assertFalse(used)


if __name__ == "__main__":
    unittest.main()
