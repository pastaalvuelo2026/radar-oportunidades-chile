"""Portal privado. Las consultas del chat nunca invocan el motor de extracción."""
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
import json
import os
import re
import sys
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agent
import ai_assistant as ai
import portal_data as data
import portal_security as security
import category_lookup
import listing_agent
from category_agent import is_category_url, run_category, category_input


def validated_url(value):
    if not isinstance(value, str) or len(value) > 2048:
        raise ValueError("Enlace inválido")
    u = urlsplit(value)
    if u.scheme != "https" or u.netloc.lower() not in {
        "mercadolibre.cl", "www.mercadolibre.cl", "articulo.mercadolibre.cl", "listado.mercadolibre.cl"
    }:
        raise ValueError("Utiliza un enlace HTTPS de Mercado Libre Chile")
    if is_category_url(value):
        category_input(value)
    elif os.getenv("FEATURE_LISTING_ANALYSIS", "false").lower() != "true" or not listing_agent.listing_from_url(value):
        agent.catalog_from_url(value)
    return value


def compact(result):
    return {k: result[k] for k in ("run_id", "technical_status", "cost_usd", "reserved_usd",
            "subject_type", "subject_id", "product_title", "linked_catalog_id", "sold_text", "sold_scope", "review_counts", "review_coverage",
            "limitations", "finalists", "category", "sheet_published", "retry", "category_sample_summary",
            "momentum_status") if k in result}


class handler(BaseHTTPRequestHandler):
    def reply(self, status, payload, cookie=None):
        body = json.dumps(payload, ensure_ascii=False, default=str).encode()
        self.send_response(status)
        for k, v in (("Content-Type", "application/json; charset=utf-8"), ("Cache-Control", "no-store"),
                     ("X-Content-Type-Options", "nosniff"), ("Content-Length", str(len(body)))):
            self.send_header(k, v)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def authenticated(self):
        return security.valid_session(self.headers.get("Cookie"))

    def do_GET(self):
        q = parse_qs(urlsplit(self.path).query)
        action = (q.get("action") or ["state"])[0]
        if action == "session":
            return self.reply(200, {"authenticated": self.authenticated(), "configured": security.configured()})
        if not self.authenticated():
            return self.reply(401, {"error": "Inicia sesión"})
        try:
            with agent.connect() as db:
                if action == "state":
                    sid = os.getenv("SPREADSHEET_ID", "")
                    cfg, reason = ai.settings()
                    return self.reply(200, {"costs": data.costs(db), "ai_monthly_usd": ai.monthly(db),
                        "ai_configured": bool(cfg), "ai_reason": reason,
                        "sheet": "https://docs.google.com/spreadsheets/d/" + sid + "/edit"
                            if re.fullmatch(r"[A-Za-z0-9_-]{20,100}", sid) else None})
                if action == "clock":
                    return self.reply(200, {"now": db.execute("SELECT now() AS now").fetchone()["now"]})
                if action == "progress":
                    ident = (q.get("run_id") or [None])[0]
                    url = None if ident else validated_url((q.get("url") or [None])[0])
                    row = data.progress(db, url=url, since=(q.get("since") or [None])[0], run_id=ident)
                    return self.reply(200, {"run": row})
                if action == "radar":
                    return self.reply(200, {"products": data.radar(db)})
                if action == "history":
                    return self.reply(200, {"runs": data.history(db)})
                if action == "detail":
                    return self.reply(200, {"product": data.detail(db, (q.get("catalog") or [""])[0], consult_log=True)})
            return self.reply(404, {"error": "Consulta desconocida"})
        except ValueError:
            return self.reply(400, {"error": "Producto no encontrado o identificador inválido"})
        except Exception:
            return self.reply(503, {"error": "No se pudo consultar Neon"})

    def do_POST(self):
        if not security.same_origin(self.headers.get("Origin"), self.headers.get("Host")):
            return self.reply(403, {"error": "Origen no autorizado"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 32768 or self.headers.get_content_type() != "application/json":
                raise ValueError()
            p = json.loads(self.rfile.read(size))
            if not isinstance(p, dict):
                raise ValueError()
        except (ValueError, TypeError):
            return self.reply(400, {"error": "Solicitud inválida"})
        action = p.get("action")
        if action == "login":
            if not security.configured():
                return self.reply(503, {"error": "Acceso privado sin configurar"})
            if not security.password_ok(p.get("password")):
                time.sleep(0.5)
                return self.reply(401, {"error": "Credencial incorrecta"})
            return self.reply(200, {"ok": True}, security.cookie_value(security.session()))
        if not self.authenticated():
            return self.reply(401, {"error": "Inicia sesión"})
        if action == "logout":
            return self.reply(200, {"ok": True}, security.cookie_value(clear=True))
        try:
            if action == "saved_options":
                from title_search import saved_options
                with agent.connect() as db:
                    response = saved_options(db, p.get("run_id"))
                return self.reply(400 if "error" in response else 200, response)
            if action == "resolve_title":
                if os.getenv("FEATURE_LISTING_ANALYSIS", "false").lower() != "true":
                    return self.reply(400, {"error": "El análisis de publicaciones está deshabilitado"})
                from title_search import search
                with agent.connect() as db:
                    response = search(db, p.get("name"))
                    return self.reply(409 if "error" in response else 200, response)
            if action == "resolve_category":
                try:
                    options = category_lookup.lookup(p.get("name"))
                except ValueError:
                    raise
                except Exception:
                    return self.reply(503, {"error": "Mercado Libre no pudo resolver la categoría. Intenta con el enlace."})
                return self.reply(200, {"options": options})
            if action == "verify_ai":
                return self.reply(200, ai.verify_model())
            if action == "chat":
                question = p.get("question")
                catalogs = p.get("catalogs", [])
                history = p.get("history", [])
                if not isinstance(question, str) or not 1 <= len(question.strip()) <= 2000:
                    raise ValueError("Pregunta inválida")
                if not isinstance(catalogs, list) or len(catalogs) > 5 or any(
                    not isinstance(c, str) or not re.fullmatch(r"(listing:)?MLC[0-9]{1,15}", c) for c in catalogs):
                    raise ValueError("Selección inválida")
                if not isinstance(history, list) or len(history) > 8 or any(
                    not isinstance(h, dict) or h.get("role") not in ("user", "assistant")
                    or not isinstance(h.get("text"), str) or len(h["text"]) > 1500 for h in history):
                    raise ValueError("Conversación inválida")
                cfg, error = ai.settings()
                if not cfg:
                    raise ValueError(error)
                with agent.connect() as db:
                    context = data.chat_context(db, catalogs, question.strip())
                    result = ai.answer(db, question.strip(), history, context)
                return self.reply(200, result)
            if action == "resume":
                with agent.connect() as db:
                    row = data.run_info(db, p.get("run_id"))
                url = validated_url(row["url"])
                deadline = time.monotonic() + 260
                if row["kind"] == "listing":
                    if os.getenv("FEATURE_LISTING_ANALYSIS", "false").lower() != "true":
                        raise ValueError("Publicaciones desactivadas")
                    with agent.connect() as db:
                        saved = db.execute("SELECT * FROM research_runs WHERE id=%s", (row["id"],)).fetchone()
                        result = listing_agent.resume_listing(db, saved, deadline=deadline, retry_enrichment=True)
                elif row["kind"] == "category":
                    result = run_category(run_id=row["id"], deadline=deadline)
                else:
                    result = agent.run_research(url, deadline=deadline, resume_id=row["id"])
                return self.reply(200, compact(result))
            if action == "run":
                url = validated_url(p.get("url"))
                if not all(os.getenv(k) for k in ("DATABASE_URL", "APIFY_TOKEN", "GOOGLE_CREDENTIALS_JSON")):
                    return self.reply(503, {"error": "Faltan credenciales del motor en Vercel"})
                deadline = time.monotonic() + 260
                if is_category_url(url):
                    result = run_category(url, deadline=deadline)
                elif os.getenv("FEATURE_LISTING_ANALYSIS", "false").lower() == "true" and listing_agent.listing_from_url(url):
                    result = listing_agent.run_listing(url, deadline=deadline)
                else:
                    result = agent.run_research(url, deadline=deadline)
                return self.reply(200, compact(result))
            return self.reply(404, {"error": "Acción desconocida"})
        except (ValueError, TypeError, KeyError):
            return self.reply(400, {"error": "Solicitud inválida o configuración insuficiente"})
        except Exception:
            return self.reply(503, {"error": "No se pudo completar la operación; consulta Historial"})
