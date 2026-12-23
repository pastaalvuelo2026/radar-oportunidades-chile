"""Fixtures sintéticos de comparación de ámbitos."""
import unittest
from datetime import datetime, timedelta, timezone
from review_scope import compare

class ScopeTests(unittest.TestCase):
    def test_shared_ids_and_wrong_identity(self):
        now=datetime(2026,12,23,tzinfo=timezone.utc)
        def row(i, product):
            return {"id":i,"productId":product,"authorCountry":"CL","publishedAt":(now-timedelta(days=2)).isoformat()}
        cat={"payload":[row("a","MLC1"),row("b","MLC1"),row("c","MLC2")],"captured_at":now}
        listing={"payload":[row("a","MLC2")],"captured_at":now}
        c=compare(cat,"MLC1",listing,"MLC2",now)
        self.assertEqual(c["shared_ids"],1)
        self.assertEqual(c["catalog_summary"]["unique"],2)
        self.assertEqual(c["listing_summary"]["unique"],1)
        self.assertEqual(c["coverage"],"no demostrada")
        self.assertIsNone(compare(cat,"MLC1",listing,"MLC2",now-timedelta(days=1)))
