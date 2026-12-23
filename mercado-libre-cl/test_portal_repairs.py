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

    def test_exact_publication_fallback(self):
        import listing_agent
        listing = "MLC2843366478"
        url = "https://articulo.mercadolibre.cl/MLC-2843366478-cadena-cuban-link-8mm-_JM"
        row = dict(id=listing, title="Cadena Cuban Link 8mm", site="MLC", price=31199)
        with patch("market_context.get_capture", return_value=({"payload": [dict(row,id="MLC1"), row]}, True)) as cache:
            raw, acquisition = listing_agent.search_listing_capture(MagicMock(), "fixture", listing, url, None)
            self.assertEqual(acquisition, "reutilizada")
            self.assertEqual(listing_agent.exact_listing(raw["payload"], listing), row)
            self.assertEqual(cache.call_args.args[4]["searchQueries"], ["cadena cuban link 8mm"])
        self.assertIsNone(listing_agent.exact_listing([dict(row,itemId="MLC1"),dict(row,is_ad=True)], listing))
        with patch("market_context.get_capture", return_value=({"payload": [dict(row,id="MLC1")]}, True)):
            self.assertIsNone(listing_agent.search_listing_capture(MagicMock(), "fixture", listing, url, None))

    def test_listing_rank_scope(self):
        from category_agent import listing_rank_evidence
        row = dict(source="best_sellers", site="MLC", input="MLC457383",
                   id="MLC4480640948", position=6)
        self.assertEqual(listing_rank_evidence([row], "MLC457383", "MLC4480640948"), 6)
        self.assertIsNone(listing_rank_evidence([row], "MLC455695", "MLC4480640948"))
        self.assertIsNone(listing_rank_evidence([dict(row,source="search")], "MLC457383", "MLC4480640948"))
        self.assertIsNone(listing_rank_evidence([row,dict(row,position=7)], "MLC457383", "MLC4480640948"))
