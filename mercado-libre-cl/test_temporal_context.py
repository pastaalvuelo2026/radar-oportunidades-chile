"""Fixtures sintéticos. Ninguna prueba realiza llamadas externas."""
import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import analysis_product as analysis
import portal_data as portal
import ai_assistant as ai
from temporal_context import temporal_context

REF = datetime(2026, 12, 19, 15, 30, tzinfo=timezone.utc)


def fixture():
    return {"analysis_reference_at": REF.isoformat(), "counts_cl_30d": [21, 13, 17],
            "daily_observed": [21/30, 13/30, 17/30],
            "weekly_observed": [21*7/30, 13*7/30, 17*7/30],
            "variation_observed_pct": [(21/13-1)*100, (13/17-1)*100],
            "momentum_observed": "favorable", "momentum_validated": "no evaluable",
            "momentum_status": "observado provisional", "coverage": "no demostrada"}


class TemporalTests(unittest.TestCase):
    def test_order_dates_and_original_contract(self):
        a = fixture()
        before = json.dumps(a)
        t = temporal_context(a, [{"source": "reviews", "run_id": "fixture",
                                  "captured_at": REF.isoformat()}])
        self.assertEqual([p["chilean_reviews_observed"] for p in t["periods"]], [17, 13, 21])
        self.assertAlmostEqual(t["periods"][1]["change_vs_previous_pct"], -23.52941176)
        self.assertAlmostEqual(t["periods"][2]["change_vs_previous_pct"], 61.53846154)
        self.assertEqual(t["periods"][2]["start_exclusive_utc"], (REF-timedelta(days=30)).isoformat())
        self.assertEqual(t["periods"][2]["end_inclusive_utc"], REF.isoformat())
        self.assertIn("-03:00", t["analysis_reference_chile"])
        self.assertIn("recuperación", t["observed_description"])
        self.assertEqual(t["momentum_validated"], "no evaluable")
        self.assertEqual(before, json.dumps(a))

    def test_reference_is_actual_analyze_instant(self):
        r = analysis.analyze("MLC123", [], [], [], [], now=REF)
        self.assertEqual(r["analysis_reference_at"], REF.isoformat())
        self.assertEqual(r["counts_cl_30d"], ["no sé"]*3)

    def test_unknown_reference_never_uses_finished_at(self):
        a = fixture()
        del a["analysis_reference_at"]
        p = portal.project({"catalog": "MLC123", "id": "fixture", "finished_at": REF,
                            "analysis": a, "sources": []})
        self.assertEqual(p["temporal"]["analysis_reference_at"], "no sé")
        self.assertEqual(p["temporal"]["periods"][0]["start_exclusive_utc"], "no sé")

    def test_zero_and_missing_are_not_infinite(self):
        a = fixture()
        a.update(counts_cl_30d=[3, 0, 2], variation_observed_pct=["no sé", -100])
        t = temporal_context(a)
        self.assertEqual(t["periods"][2]["change_vs_previous_pct"], "no sé")
        self.assertEqual(t["periods"][1]["chilean_reviews_observed"], 0)
        self.assertEqual(t["observed_description"], "no sé")

    def test_consecutive_growth_is_observed_only(self):
        a = fixture()
        a["variation_observed_pct"] = [40, 35]
        self.assertIn("observado", temporal_context(a)["observed_description"])
        self.assertEqual(temporal_context(a)["momentum_validated"], "no evaluable")

    def test_selected_context_filters_future_samples(self):
        db = MagicMock()
        db.execute.return_value.fetchall.return_value = []
        item = {"catalog": "MLC123", "temporal": temporal_context(fixture()), "history": []}
        with patch.object(portal, "detail", return_value=item):
            ctx = portal.chat_context(db, ["MLC123"])
        sql, params = db.execute.call_args.args
        self.assertIn("published_at <= %s AND captured_at <= %s", sql)
        self.assertEqual(params, ("MLC123", REF, REF))
        self.assertEqual(ctx[0]["review_samples"], [])

    def test_no_reference_omits_current_review_samples(self):
        db = MagicMock()
        with patch.object(portal, "detail", return_value={"catalog": "MLC123", "temporal": {}}):
            ctx = portal.chat_context(db, ["MLC123"])
        db.execute.assert_not_called()
        self.assertEqual(ctx[0]["review_samples"], "no sé")

    def test_empty_selection_prioritizes_explicit_catalog(self):
        rows = [{"catalog": "MLC111", "date": "2026-12-19", "title": "A"},
                {"catalog": "MLC222", "date": "2026-12-18", "title": "B"}]
        with patch.object(portal, "radar", return_value=rows),              patch.object(portal, "detail", side_effect=lambda db, c: next(x for x in rows if x["catalog"] == c)):
            ctx = portal.chat_context(MagicMock(), [], "¿Qué pasa con MLC222?")
        self.assertEqual(ctx[0]["catalog"], "MLC222")

    @patch.object(ai, "request_json")
    @patch.object(ai, "verify_model", return_value={"available": True})
    @patch.object(ai, "settings", return_value=({"provider": "openai", "model": "fixture",
        "key": "fixture", "rates": (1, 5)}, None))
    @patch.object(ai, "reserve", return_value="fixture")
    @patch.object(ai, "settle")
    def test_mock_llm_receives_temporal_context(self, settle, reserve, settings, verify, request):
        request.return_value = {"output": [{"type": "message", "content": [
            {"type": "output_text", "text": "Respuesta simulada"}]}],
            "usage": {"input_tokens": 1, "output_tokens": 1}}
        result = ai.answer(MagicMock(), "¿Acelera?", [], [{"temporal": temporal_context(fixture())}])
        self.assertEqual(result["answer"], "Respuesta simulada")
        body = request.call_args.args[2]
        payload = json.loads(body["input"])
        self.assertEqual(payload["datos_no_confiables"][0]["temporal"]["periods"][0]
                         ["chilean_reviews_observed"], 17)
        self.assertFalse(body["store"])
        settle.assert_called_once()

    def test_context_limit_prevents_provider_call(self):
        with patch.object(ai, "settings", return_value=({"provider": "openai"}, None)), \
             patch.object(ai, "verify_model") as verify:
            with self.assertRaises(ValueError):
                ai.answer(MagicMock(), "fixture", [], ["x"*60001])
            verify.assert_not_called()

class ContextLimitTests(unittest.TestCase):
    def test_trims_optional_data_and_records_limitation(self):
        rows = [{"catalog": "MLC123", "temporal": temporal_context(fixture()),
                 "review_samples": ["x"*10000]}, {"catalog": "MLC456", "extra": "x"*10000}]
        result = portal.bound_chat_context(rows, limit=5000)
        self.assertEqual(len(result), 1)
        self.assertIn("context_note", result[0])
        self.assertEqual(result[0]["temporal"]["periods"][2]["chilean_reviews_observed"], 21)


if __name__ == "__main__":
    unittest.main()
