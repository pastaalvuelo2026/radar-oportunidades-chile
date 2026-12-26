import unittest
from unittest.mock import MagicMock, patch

from title_search import options, saved_options
from listing_agent import listing_from_url, run_listing
from agent import catalog_from_url


class Restore(unittest.TestCase):
    row = dict(title="iPhone 11", id="MLC101", product_id="MLC202")

    def test_group_catalog_first_keep_listing(self):
        rows = [dict(self.row, id="MLC103", product_id=None), self.row, self.row,
                dict(self.row, id="MLC104"), dict(self.row, id="MLC105", is_ad=True)]
        group, single = options("iphone 11", rows)
        self.assertEqual(group["listing_ids"], ["MLC101", "MLC104"])
        self.assertEqual(single["id"], "MLC103")
        self.assertIsNone(listing_from_url(group["url"]))
        self.assertEqual(catalog_from_url(group["url"]), "MLC202")
        self.assertIsNone(listing_from_url("https://www.mercadolibre.cl/iphone/p/MLC202"))

    def test_ambiguous_never_promoted(self):
        for extra in [dict(self.row, productId="MLC303"), dict(self.row, product_id="MLA12"),
                      dict(self.row, product_id="MLC101")]:
            self.assertNotIn("catalog_id", options("iphone 11", [extra])[0])
        self.assertNotIn("catalog_id", options("iphone 11", [self.row,dict(self.row,product_id="MLC303")])[0])

    def test_saved_sample_read_only(self):
        db = MagicMock()
        db.execute.return_value.fetchone.return_value = dict(url="https://listado.mercadolibre.cl/iphone-11?utm=xxx",
            payload=[self.row, dict(self.row,id="MLC33",title="Filtro")], captured_at="fixture")
        res = saved_options(db,"24b3165c-3b64-4298-b986-39cd35248615")
        self.assertEqual([x["catalog_id"] for x in res["options"]], ["MLC202"])
        self.assertEqual(res["cost"], 0)
        self.assertEqual(db.execute.call_count, 1)
        self.assertTrue(db.execute.call_args.args[0].startswith("SELECT"))

    @patch.dict("os.environ", {"FEATURE_LISTING_ANALYSIS":"true"})
    @patch("agent.run_research")
    @patch("agent.connect")
    def test_direct_cached(self, connect, research):
        db = connect.return_value.__enter__.return_value
        db.execute.return_value.fetchone.return_value = dict(payload=[self.row])
        run_listing("https://articulo.mercadolibre.cl/MLC-101", deadline=42)
        research.assert_called_once_with("https://www.mercadolibre.cl/p/MLC202?from=title", deadline=42)
        self.assertEqual(db.execute.call_count,1)
