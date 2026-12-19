"""Pruebas con respuestas sintéticas de la API de categorías."""
import unittest
from unittest.mock import patch
import category_lookup as lookup
from agent import mark_progress


class CategoryLookupTests(unittest.TestCase):
    def test_name_resolves_official_ids_and_paths(self):
        def get(path):
            if "domain_discovery" in path:
                return [{"category_id": "MLC1271", "category_name": "Perfumes"},
                        {"category_id": "MLC1271"}, {"category_id": "MLA123"}]
            return {"name": "Perfumes", "path_from_root": [
                {"id": "MLC1", "name": "Belleza y Cuidado Personal"},
                {"id": "MLC1271", "name": "Perfumes"}]}
        with patch.object(lookup, "get", side_effect=get):
            options = lookup.lookup("perfumes")
        self.assertEqual(len(options), 1)
        self.assertIn("categoryId=MLC1271", options[0]["url"])
        self.assertEqual(options[0]["path"], "Belleza y Cuidado Personal / Perfumes")

    def test_invalid_name_rejected_before_network(self):
        with patch.object(lookup, "get") as get:
            for value in ("", "x", "https://example.com", None):
                with self.assertRaises(ValueError):
                    lookup.lookup(value)
            get.assert_not_called()

    def test_empty_prediction(self):
        with patch.object(lookup, "get", return_value=[]):
            self.assertEqual(lookup.lookup("mascotas"), [])

    def test_progress_is_best_effort(self):
        from unittest.mock import MagicMock
        db = MagicMock()
        db.execute.side_effect = RuntimeError()
        mark_progress(db, "id", "finalists", 2, 5)
        self.assertEqual(db.execute.call_count, 1)


if __name__ == "__main__":
    unittest.main()
