"""Backend privado para investigaciones de producto y categoría."""
from http.server import BaseHTTPRequestHandler
import hmac
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent import connect, run_research
from category_agent import is_category_url, run_category, dry_run as category_dry_run
from followup import run_followup


class handler(BaseHTTPRequestHandler):
    def reply(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def authorized(self):
        key = os.environ.get("AGENT_API_KEY", "")
        provided = self.headers.get("Authorization", "")
        return bool(key) and hmac.compare_digest(provided, "Bearer " + key)

    def do_GET(self):
        if not self.authorized():
            return self.reply(401, {"error": "unauthorized"})
        try:
            with connect() as db:
                ok = db.execute("SELECT 1 AS ok").fetchone()["ok"] == 1
            return self.reply(200, {"neon": ok, "apify_configured": bool(os.environ.get("APIFY_TOKEN")),
                                    "google_configured": bool(os.environ.get("GOOGLE_CREDENTIALS_JSON"))})
        except Exception as exc:
            return self.reply(503, {"error": type(exc).__name__})

    def do_POST(self):
        if not self.authorized():
            return self.reply(401, {"error": "unauthorized"})
        if not all(os.environ.get(k) for k in ("DATABASE_URL", "APIFY_TOKEN", "GOOGLE_CREDENTIALS_JSON")):
            return self.reply(503, {"error": "missing_runtime_credentials"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 4096:
                return self.reply(400, {"error": "invalid_body_size"})
            payload = json.loads(self.rfile.read(size))
            if not isinstance(payload, dict):
                raise ValueError("Solicitud inválida")
            deadline = time.monotonic() + 260
            if payload.get("market_context_validation") is True:
                from market_context import run_validation
                result = run_validation(deadline, payload.get("dry_run") is True)
            elif "followup_of" in payload:
                result = run_followup(payload["followup_of"], deadline, payload.get("dry_run") is True)
            elif "run_id" in payload:
                result = run_category(run_id=payload["run_id"], deadline=deadline)
            else:
                url = payload["url"]
                if not isinstance(url, str):
                    raise ValueError("URL inválida")
                if is_category_url(url):
                    result = category_dry_run(url) if payload.get("dry_run") is True else run_category(url, deadline=deadline)
                else:
                    result = run_research(url, deadline=deadline)
            return self.reply(200, result)
        except (ValueError, KeyError, TypeError):
            return self.reply(400, {"error": "invalid_request"})
        except Exception as exc:
            return self.reply(500, {"error": type(exc).__name__})
