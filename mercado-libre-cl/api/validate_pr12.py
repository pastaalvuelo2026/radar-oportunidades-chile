"""Endpoint exclusivo de validación en preview. Nunca habilitar en producción."""
import contextlib
import json
import os
from http.server import BaseHTTPRequestHandler
from unittest.mock import patch

import psycopg
from psycopg.rows import dict_row
import agent
import followup
import listing_agent
import portal_data


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        status, result = 200, {}
        if os.getenv("VERCEL_ENV") != "preview" or os.getenv("RADAR_VALIDATION_ONLY") != "true":
            status, result = 404, {"error": "disabled"}
        else:
            stage = "connect"
            try:
                with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row, connect_timeout=15) as db:
                    stage = "isolated_marker"
                    marker = db.execute("SELECT 1 FROM research_runs WHERE id=%s AND details->>'kind'='pr12_validation_marker'",
                        ("5db15284-fd4b-4f60-9f65-14aa1b7912f3",)).fetchone()
                    if not marker:
                        raise ValueError("isolated database required")
                    @contextlib.contextmanager
                    def connection():
                        yield db
                    real_sheets = bool(os.getenv("GOOGLE_CREDENTIALS_JSON") and os.getenv("SPREADSHEET_ID")
                        and os.getenv("SPREADSHEET_ID") == os.getenv("RADAR_TEST_SPREADSHEET_ID"))
                    with contextlib.ExitStack() as stack:
                        stack.enter_context(patch.object(agent, "connect", connection))
                        if not real_sheets:
                            stack.enter_context(patch.object(agent, "publish", return_value=None))
                        stage = "listing_first"
                        first = listing_agent.run_listing("https://articulo.mercadolibre.cl/MLC-1483561375")
                        stage = "listing_repeat"
                        second = listing_agent.run_listing("https://articulo.mercadolibre.cl/MLC-1483561375")
                        assert first["run_id"] == second["run_id"]
                        stage = "portal"
                        p = portal_data.detail(db, "listing:MLC1483561375")
                        assert p["catalog"] is None and p["listing_id"] == "MLC1483561375"
                        stage = "followup_plan"
                        _, plan = followup.plan_followup(db, first["run_id"])
                        assert not plan["eligible"]
                    db.rollback()
                    result = {"python_neon": "pass", "repeated_run": "same_id", "portal": "pass",
                        "followup_planning": "pass", "sheets": "written_test_sheet" if real_sheets else "not_configured",
                        "db_changes": "rolled_back", "paid_extractions": 0}
            except Exception as exc:
                status, result = 500, {"stage": stage, "error_type": type(exc).__name__}
        data = json.dumps(result).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)
