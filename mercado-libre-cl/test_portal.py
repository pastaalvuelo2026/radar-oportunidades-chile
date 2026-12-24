"""Pruebas del portal con datos sintéticos. No llaman proveedores externos."""
import os
import unittest
from unittest.mock import patch, MagicMock
from decimal import Decimal

from api.portal import validated_url, compact
import portal_security as security
import portal_data as data
import ai_assistant as ai


class PortalTests(unittest.TestCase):
    @patch.dict(os.environ, {"WEB_ACCESS_PASSWORD": "a" * 20, "WEB_SESSION_SECRET": "b" * 40})
    def test_signed_session(self):
        token = security.session(now=100)
        cookie = security.COOKIE + "=" + token
        self.assertTrue(security.valid_session(cookie, now=101))
        self.assertFalse(security.valid_session(cookie, now=100 + security.LIFETIME))
        self.assertFalse(security.valid_session(cookie + "x", now=101))
        self.assertTrue(security.password_ok("a" * 20))
        self.assertFalse(security.password_ok("wrong"))

    def test_origin(self):
        self.assertTrue(security.same_origin("https://example.vercel.app", "example.vercel.app"))
        for origin in ("http://example.vercel.app", "https://evil.test", "null", None):
            self.assertFalse(security.same_origin(origin, "example.vercel.app"))

    def test_urls(self):
        for url in ("https://www.mercadolibre.cl/p/MLC123",
                    "https://listado.mercadolibre.cl/animales-mascotas/perros"):
            self.assertEqual(validated_url(url), url)
        for url in ("https://www.mercadolibre.cl.evil.test/p/MLC123",
                    "https://x@www.mercadolibre.cl/p/MLC123",
                    "https://www.mercadolibre.cl:444/p/MLC123", "file:///tmp/a"):
            with self.assertRaises(ValueError):
                validated_url(url)

    def test_projection(self):
        row = {"catalog": "MLC123", "id": "run", "started_at": "today",
               "analysis": {"title": "Producto", "counts_cl_30d": [2, 1, 0]},
               "sources": [{"source": "reviews", "run_id": "actor"}]}
        p = data.project(row)
        self.assertEqual(p["counts_cl_30d"], [2, 1, 0])
        self.assertEqual(p["price_median_clp"], "no sé")
        self.assertEqual(p["catalog"], "MLC123")
        self.assertNotIn("analysis", compact({"run_id": "run", "analysis": {}}))
        self.assertIsNone(data.image_url("https://evil.test/image"))

    @patch.dict(os.environ, {}, clear=True)
    @patch.object(ai, "request_json")
    def test_no_budget_no_provider_call(self, request):
        with self.assertRaises(ValueError):
            ai.answer(MagicMock(), "Pregunta", [], [])
        request.assert_not_called()

    def test_cost_and_response(self):
        self.assertEqual(ai.cost(1000, 100, (Decimal(1), Decimal(5))), Decimal("0.001500"))
        self.assertEqual(ai.parse_response("openai", {"output": [{"type": "message",
            "content": [{"type": "output_text", "text": "Respuesta"}]}],
            "usage": {"input_tokens": 1, "output_tokens": 2}}), ("Respuesta", 1, 2))

    @patch.dict(os.environ, {"AI_PROVIDER": "openai", "AI_MODEL": "gpt-6.1-terra",
        "OPENAI_API_KEY": "fixture", "AI_MONTHLY_BUDGET_USD": "1"}, clear=True)
    @patch.object(ai, "request_json")
    def test_unavailable_model_does_not_reserve_or_generate(self, request):
        request.side_effect = RuntimeError()
        with self.assertRaises(ValueError):
            ai.answer(MagicMock(), "Pregunta", [], [])
        self.assertEqual(request.call_count, 1)
        self.assertIn("/v1/models/", request.call_args.args[0])

    @patch.dict(os.environ, {"AI_PROVIDER": "anthropic", "AI_MODEL": "claude-test",
        "ANTHROPIC_API_KEY": "fixture", "AI_MONTHLY_BUDGET_USD": "1"}, clear=True)
    def test_unknown_price_requires_configuration(self):
        self.assertIsNone(ai.settings()[0])

    def test_query_parameters(self):
        from neon_http import NeonHTTP
        q = NeonHTTP._query("SELECT * FROM t WHERE id=%s", ("' OR true",))
        self.assertEqual(q["query"], "SELECT * FROM t WHERE id=$1")
        self.assertEqual(q["params"], ["' OR true"])


if __name__ == "__main__":
    unittest.main()

class ListingReceiptTests(unittest.TestCase):
    def test_pending_listing_receipt(self):
        from listing_agent import resume_listing
        db = MagicMock()
        sid = "MLC2348118716"
        analysis = dict(title="Espátula", linked_catalog_id="MLC2082263725",
                        sold_text="1000", counts_cl_30d=[4, 8, 5], coverage="no demostrada")
        item = dict(analysis=analysis, sources=[], limitations=[])
        row = dict(id="fixture", url="fixture", reserved_usd=Decimal(".45"), cost_usd=0,
                   details=dict(subject_id=sid, results={"listing:"+sid:item}))
        db.execute.return_value.fetchone.return_value = row
        with patch("agent.reconcile_pending_costs") as settle, patch("agent.publish"), patch("agent.sheet_rows",return_value=([],[])) as sheet:
            result = compact(resume_listing(db,row))
            settle.assert_called_once_with(db,"fixture")
            self.assertEqual(sheet.call_args.args[-1],"Pendiente de conciliación")
        self.assertEqual(result["review_counts"],[4,8,5])
        self.assertEqual(result["linked_catalog_id"],"MLC2082263725")
        self.assertEqual(result["sold_text"],"1000")
        self.assertEqual(result["reserved_usd"],"0.45")
        self.assertNotIn("finalists",result)
