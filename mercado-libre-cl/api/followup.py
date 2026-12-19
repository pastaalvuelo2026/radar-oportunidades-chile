"""Disparador protegido para la aceptación única de los cinco finalistas."""
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler
from pathlib import Path
import hmac
import json
import os
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from followup import run_followup, scheduled_allowed

BASELINE = "036bb135-cd51-4256-8bad-c707bbb79c37"


class handler(BaseHTTPRequestHandler):
    def reply(self, status, data):
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        secret = os.environ.get("CRON_SECRET", "")
        if not secret or not hmac.compare_digest(self.headers.get("Authorization", ""), "Bearer " + secret):
            return self.reply(401, {"error": "unauthorized"})
        if not scheduled_allowed(datetime.now(timezone.utc)):
            return self.reply(200, {"technical_status": "outside_schedule"})
        try:
            return self.reply(200, run_followup(BASELINE, deadline=time.monotonic() + 260))
        except Exception as exc:
            return self.reply(500, {"error": type(exc).__name__})
