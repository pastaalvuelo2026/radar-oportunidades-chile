"""Fixtures sintéticos: no servicios externos."""
import unittest
import selection_policy as p
from selection_audit import category_entries, audit, selection_note, VERSION

class EvidenceSelectorTests(unittest.TestCase):
    def test_no_fill_for_identity_position_seller_counter_or_two_sales(self):
        sample = [{"id":"MLC3309033274","product_id":"MLC2120936103","position":1},
                  {"id":"MLC101","sold_quantity":2},{"id":"MLC102","seller_sales":5000},
                  {"id":"MLC103","rating":5},{"id":"MLC104","sold_quantity":10},
                  {"id":"MLC105","reviewsCount":2},{"id":"MLC106","sold_quantity":1000,"is_ad":True}]
        old = category_entries([], sample, version=VERSION)
        self.assertEqual(len(old), 5)
        selected = category_entries([], sample, version=p.EVIDENCE_VERSION)
        self.assertEqual([x["subject_id"] for x in selected],["MLC104","MLC105"])
        reasons = audit(sample, selected, p.EVIDENCE_VERSION)["rows"]
        self.assertIn("evidencia insuficiente", reasons[0]["reason"])
        self.assertFalse(reasons[0]["selected"])
        self.assertEqual(reasons[-1]["reason"],"publicación patrocinada")

    def test_official_rank_and_dedup(self):
        sample = [{"id":"MLC101","product_id":"MLC201","sold_quantity":500},
                  {"id":"MLC102","product_id":"MLC201","sold_quantity":600}]
        ranked = [{"productId":"MLC202","position":1}]
        selected = category_entries(ranked,sample,version=p.EVIDENCE_VERSION)
        self.assertEqual([e["catalog"] for e in selected],["MLC202","MLC201"])
        self.assertEqual(selected[1]["sales_evidence"]["counter"],600)

    def test_pinned_old_and_empty_plan(self):
        sample = [{"id":"MLC101","position":1},{"id":"MLC102","sold_quantity":100}]
        old = category_entries([],sample,version=VERSION)
        pinned = [selection_note(e) for e in old]
        recovered=category_entries([],sample,pinned,version=p.EVIDENCE_VERSION)
        self.assertEqual([e["catalog"] for e in recovered],[e["catalog"] for e in old])
        self.assertEqual(category_entries([],sample,[],version=p.EVIDENCE_VERSION),[])
        self.assertEqual(category_entries([],sample[:1],version=p.EVIDENCE_VERSION),[])

class ReviewQualityTests(unittest.TestCase):
    def test_rating_without_text_counts_and_boundaries(self):
        from datetime import datetime, timedelta, timezone
        from analysis_product import analyze
        now=datetime(2026,12,23,tzinfo=timezone.utc)
        rows=[{"id": i, "productId":"MLC100", "authorCountry":"CL","rating":5,
               "publishedAt":(now-timedelta(days=d)).isoformat()} for i,d in enumerate((1,7,30,60,90),1)]
        x=analyze("MLC100",[],rows,[],[],now=now)
        self.assertEqual(x["counts_cl_30d"],[2,1,1])
        self.assertEqual(x["review_quality"]["windows_cl_observed"],{"7":1,"30":2,"60":3,"90":4})
        self.assertEqual(x["review_quality"]["without_comment_cl"],5)
        self.assertEqual(x["review_quality"]["status"],"parcial")
        self.assertEqual(x["momentum_validated"],"no evaluable")

    def test_unknown_not_zero(self):
        from analysis_product import analyze
        x=analyze("MLC100",[],[],[],[])
        self.assertEqual(x["review_quality"]["windows_cl_observed"]["7"],"no sé")
        self.assertEqual(x["review_quality"]["status"],"no disponible")
