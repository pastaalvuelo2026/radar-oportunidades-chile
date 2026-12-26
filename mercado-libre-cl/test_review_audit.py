import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import analysis_product
import agent
from review_scope import verified_capture

NOW = datetime(2026, 12, 26, 20, tzinfo=timezone.utc)
CAT = 'MLC2000074285'
RUN = 'aRGEPgyjnllYLcMtO'
REF = {'source':'reviews', 'run_id':RUN, 'captured_at':NOW.isoformat()}


def sample():
    days = [1, 5, 8, 9, 12, 15, 18, 20, 21, 22, 26, 41, 61, 65, 66, 68, 71, 78, 79, 82, 86]
    names = 'ABEEBAEBEEEEEEEAEBAAE'
    return [dict(id=str(i), productId=CAT, authorCountry="CL", text='ok',
                 publishedAt=(NOW-timedelta(days=d)).isoformat(),
                 variant={'A':'Aceptable','B':'Bueno','E':'Excelente'}[names[i]])
            for i,d in enumerate(days)]


def log(**changes):
    stats = dict(parsed=30, requested=2, pushed=21, skippedDuplicate=0, skippedIncomplete=0,
                 skippedOverLimit=0, failed=0, blocked=0)
    stats.update(changes)
    summary = dict(source="mercadolibre-reviews", error=None, stats=stats,
                   emitter=dict(emitted=21, limit=330, reachedLimit=False, suppressed=0, duplicates=0),
                   billing=dict(limitReached=False),extra=dict(rejections=dict(publishedAfter=9)))
    return (f"[mercadolibre-reviews] {CAT} pagina 1: 15 registro(s)\n"
            f"[mercadolibre-reviews] {CAT} pagina 2: 15 registro(s)\n"
            "[flow] resumen del run "+json.dumps(summary))


class ReviewAuditTests(unittest.TestCase):
    def test_breakdown_and_threshold(self):
        rows = sample()
        valid = verified_capture(rows+[rows[0],dict(rows[1],id='x',authorCountry='BR'),
                                        dict(rows[1],id='y',productId='MLC123')], CAT,NOW,NOW,'reviews')
        r = analysis_product.analyze(CAT,[],valid,[],[],now=NOW,observed_comparable=True)
        q = r['review_quality']
        self.assertEqual(q['windows_cl_observed'],{'7':2,'30':11,'60':12,'90':21})
        self.assertEqual(q['variants']['Excelente'],{'7':0,'30':6,'60':7,'90':12})
        self.assertEqual(q['minimum_60d'],30)
        self.assertEqual(r['momentum_validated'],'no evaluable')

    def test_unknown_and_boundaries(self):
        rows=sample()[:3]
        rows[0].pop('variant')
        rows[1].update(variant=None,publishedAt=(NOW-timedelta(days=30)).isoformat(), text='')
        rows[2]['publishedAt']=(NOW-timedelta(days=90)).isoformat()
        q=analysis_product.analyze(CAT,[],rows,[],[],now=NOW)['review_quality']
        self.assertEqual(q['variants'],{'Sin variante informada':{'7':1,'30':1,'60':2,'90':2}})

    def test_technical_issues(self):
        notice = "reviews: costo pendiente, reserva retenida"
        self.assertEqual(agent.technical_issues([notice]),[])
        self.assertEqual(agent.technical_issues([notice,"reviews: TimeoutError"]),["reviews: TimeoutError"])
        self.assertEqual(agent.technical_issues(["Google Sheets: error"]),["Google Sheets: error"])

    def test_product_pending_cost_and_publication_failure(self):
        from api.portal import compact
        db = MagicMock()
        db.execute.return_value.fetchone.return_value = dict(cost_usd=0.01, reserved_usd=0.45)
        db.execute.return_value.fetchall.return_value = []
        for failure, expected in [(None, "complete"), (RuntimeError("sheets"), "partial")]:
            with patch.dict("os.environ", {"DATABASE_URL":"fixture"}), \
                 patch("agent.connect") as connect, patch("agent.initialize"), patch("agent.seed_known_costs"), \
                 patch("agent.collect",return_value=(CAT,{},["reviews: costo pendiente, reserva retenida"],[REF])), \
                 patch("market_context.safe_enrich",return_value=({},None)), \
                 patch("agent.commercial_history",return_value=(sample(),True)), \
                 patch("agent.publish",side_effect=failure):
                connect.return_value.__enter__.return_value=db
                res = compact(agent.run_research("https://www.mercadolibre.cl/p/"+CAT))
            self.assertEqual(res["technical_status"],expected)
            self.assertEqual(res["reserved_usd"],"0.45")
            self.assertEqual(bool(res["limitations"]), bool(failure))
            self.assertIn("momentum_status",res)

    def test_audit(self):
        from review_audit import check_log
        result=check_log(log(),CAT,sample())
        self.assertEqual((result["pages"], result["parsed"],result["filtered"],result["received"]),(2,30,9,21))
        self.assertEqual(result['state'],'date_cutoff')
        self.assertNotIn('verified',result)
        for bad in [log(failed=1),log(blocked=1),log(pushed=20),log(skippedIncomplete=1),
                    log().replace('pagina 2','pagina 3'),log().replace(CAT,'MLC999'),
                    log().replace('"limit": 330','"limit": 21'),log().replace('false','true'),
                    log().replace('"publishedAfter": 9','"publishedAfter": 7'), 'missing', '']:
            self.assertNotEqual(check_log(bad,CAT,sample())['state'],'date_cutoff')
        for rows in [sample()[::-1],sample()[:-1], [sample()[0]]*21]:
            self.assertNotEqual(check_log(log(),CAT,rows)['state'],'date_cutoff')

    def test_history_is_pinned(self):
        from review_audit import enrich_detail
        db=MagicMock()
        db.execute.return_value.fetchone.return_value=dict(payload=sample(),captured_at=NOW)
        analysis=analysis_product.analyze(CAT,[],sample(),[],[],now=NOW)
        analysis['review_quality'].pop('variants',None)
        with patch('review_audit.read_log', return_value=log()):
            updated=enrich_detail(db,CAT,analysis,[REF],True)
        self.assertEqual(updated['variants']['Excelente']['30'],6)
        self.assertEqual(updated['current_minimum_60d'],30)
        self.assertEqual(updated['capture_check']['state'],'date_cutoff')
        self.assertNotIn('variants',analysis['review_quality'])
        self.assertIn(RUN,db.execute.call_args.args[1])
        self.assertIn(CAT,db.execute.call_args.args[1])
        db.execute.return_value.fetchone.return_value=dict(payload=sample()[1:],captured_at=NOW)
        with patch('review_audit.read_log') as read:
            q=enrich_detail(db,CAT,analysis,[REF],False)
            read.assert_not_called()
            self.assertNotIn('variants',q)

    def test_saved_page_check_survives_log_expiry(self):
        from review_audit import check_log, enrich_detail
        db=MagicMock()
        db.execute.return_value.fetchone.return_value=dict(payload=sample(),captured_at=NOW)
        analysis=analysis_product.analyze(CAT,[],sample(),[],[],now=NOW)
        ref=dict(REF,page_check=check_log(log(),CAT,sample()))
        with patch('review_audit.read_log',return_value='') as get:
            q=enrich_detail(db,CAT,analysis,[ref],True)
            self.assertEqual(q["capture_check"]["state"],"date_cutoff")
            get.assert_not_called()

    def test_unsafe_capture_blocks_provisional_signal(self):
        for state in ("limit","inconsistent"):
            r=analysis_product.analyze(CAT,[],sample(),[],[],now=NOW,observed_comparable=True,
                                       source_data={"page_check":{"state":state}})
            self.assertEqual(r["momentum_status"],"no evaluable")
            self.assertEqual(r["counts_cl_30d"],[11,1,9])
            self.assertEqual(r["variation_observed_pct"],["no sé","no sé"])

    def test_charges_are_not_an_excuse_to_mask_a_real_problem(self):
        items = ["category_sample: costo pendiente, reserva retenida",
                 "category_sample: fuente sin publicaciones", "Tiempo insuficiente"]
        self.assertEqual(agent.technical_issues(items),items[1:])

    def test_no_billing_or_actor_call_on_failure(self):
        from review_audit import read_log
        with patch.dict('os.environ',{'APIFY_TOKEN':'fixture'}), patch('review_audit.urlopen',side_effect=TimeoutError) as fetch:
            self.assertEqual(read_log('../other'),'')
            fetch.assert_not_called()
            self.assertEqual(read_log('abc12345678900011'),'')
            request=fetch.call_args.args[0]
            self.assertEqual(request.get_method(),'GET')
            self.assertEqual(request.full_url,'https://api.apify.com/v2/logs/abc12345678900011')
