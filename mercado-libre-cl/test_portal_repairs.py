"""Fixtures aislados sin credenciales, escrituras externas ni cobros."""
import unittest
from unittest.mock import MagicMock, patch
import portal_data
import title_search
import listing_reviews
from test_listing_reviews import review, raw, base, LISTING, NOW


class Repairs(unittest.TestCase):
    def test_specific_title(self):
        match = {"id":"MLC123","title":"Cadena Cúban Link 8 mm", "price":5000,"currency":"CLP"}
        rows = [dict(match, title="Cadena galvanizada de 8 mm"),
                dict(match, title="Cadena Cuban Link 18 mm"), dict(match, isAd=True, id="MLC456"),
                dict(match, id="MLA321"), dict(match, itemId="MLC111"), match, match]
        self.assertEqual(title_search.options("Cadena Cuban Link 8mm", rows), [
            dict(id="MLC123", title=match["title"], price=5000, url="https://articulo.mercadolibre.cl/MLC-123")])

    @patch("market_context.get_capture")
    @patch("agent.cached", return_value={"payload":[], "captured_at":"fixture"})
    def test_reuse(self, cached, fetch):
        response = title_search.search(MagicMock(), "Cadena Cuban")
        self.assertEqual(response["cost"], 0)
        fetch.assert_not_called()

    @patch.dict("os.environ", {"APIFY_TOKEN":"fixture"})
    @patch("market_context.get_capture")
    @patch("agent.cached", return_value=None)
    def test_duplicate(self, cached, fetch):
        db = MagicMock()
        db.execute.return_value.fetchone.return_value = None
        self.assertIn("error", title_search.search(db, "Cadena Cuban"))
        fetch.assert_not_called()

    def test_sample_is_not_median(self):
        row = dict(id="fixture", started_at="fixture", catalog="MLC123", analysis={"title":"no sé"},
                   sample=dict(catalog="MLC123", listing="MLC456", title="Cadenas", price=5480, currency="CLP"))
        result = portal_data.project(row)
        self.assertEqual(result["sample_price_clp"],5480)
        self.assertEqual(result["title"],"Cadenas")
        self.assertEqual(result["price_median_clp"],"no sé")
        self.assertEqual(row["analysis"],{"title":"no sé"})
        row["catalog"]="MLC999"
        self.assertNotIn("sample_price_clp",portal_data.project(row))

    def test_first_chilean_review(self):
        rows = [review(1,3), review(2,20,country="AR"), review(3,25,product="MLC555")]
        result = listing_reviews.apply_capture(base(), LISTING, raw(rows),"fixture",NOW)
        self.assertEqual(result["listing_review_evidence"]["first_cl"],rows[0]["publishedAt"])
