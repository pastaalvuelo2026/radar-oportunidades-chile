"""Chat sin herramientas. El único escritor es el registro aislado de consumo de IA."""
from decimal import Decimal, InvalidOperation, ROUND_CEILING
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen
import json
import os
import re
import uuid

PROMPT = Path(__file__).with_name("assistant_prompt.md").read_text(encoding="utf-8")
MAX_OUTPUT = 1024
MICRO = Decimal("0.000001")
TERRA_RATES = (Decimal("1"), Decimal("5"))


def positive(value):
    try:
        n = Decimal(str(value))
        return n if n.is_finite() and n > 0 else None
    except (InvalidOperation, ValueError):
        return None


def settings():
    provider, model = os.getenv("AI_PROVIDER", ""), os.getenv("AI_MODEL", "")
    budget = positive(os.getenv("AI_MONTHLY_BUDGET_USD"))
    key = os.getenv("OPENAI_API_KEY" if provider == "openai" else "ANTHROPIC_API_KEY", "")
    a, b = positive(os.getenv("AI_INPUT_USD_PER_MILLION")), positive(os.getenv("AI_OUTPUT_USD_PER_MILLION"))
    if not a and not b and provider == "openai" and model == "gpt-6.1-terra":
        a, b = TERRA_RATES
    if provider not in ("openai", "anthropic") or not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", model):
        return None, "Proveedor o modelo sin configurar"
    if not key or not budget or not a or not b:
        return None, "Falta credencial, presupuesto o tarifas del modelo"
    return {"provider": provider, "model": model, "key": key, "budget": budget, "rates": (a, b)}, None


def cost(input_tokens, output_tokens, rates):
    if min(input_tokens, output_tokens) < 0:
        raise ValueError("usage")
    return ((Decimal(input_tokens) * rates[0] + Decimal(output_tokens) * rates[1])
            / 1000000).quantize(MICRO, rounding=ROUND_CEILING)


def request_json(url, headers, body=None):
    req = Request(url, data=json.dumps(body).encode() if body is not None else None,
                  headers={"Content-Type": "application/json", **headers})
    with urlopen(req, timeout=75) as response:
        return json.load(response)


def headers(cfg):
    if cfg["provider"] == "openai":
        return {"Authorization": "Bearer " + cfg["key"]}
    return {"x-api-key": cfg["key"], "anthropic-version": "2023-06-01"}


def verify_model():
    cfg, error = settings()
    if not cfg:
        return {"available": False, "reason": error}
    base = "https://api.openai.com/v1/models/" if cfg["provider"] == "openai" else "https://api.anthropic.com/v1/models/"
    try:
        result = request_json(base + quote(cfg["model"], safe=""), headers(cfg))
        return {"available": bool(result.get("id")), "model": result.get("id"), "provider": cfg["provider"]}
    except Exception:
        return {"available": False, "reason": "El proveedor no confirmó el modelo para esta cuenta"}


def monthly(db):
    row = db.execute("""SELECT coalesce(sum(coalesce((details->>'ai_cost_usd')::numeric,0)
        + coalesce((details->>'ai_reserved_usd')::numeric,0)),0) AS total FROM research_runs
        WHERE details->>'kind'='ai_usage' AND started_at >=
        date_trunc('month',now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'""").fetchone()
    return Decimal(str(row["total"]))


def reserve(db, cfg, maximum):
    ident = uuid.uuid4()
    details = json.dumps({"kind": "ai_usage", "provider": cfg["provider"], "model": cfg["model"],
                          "ai_reserved_usd": str(maximum), "ai_cost_usd": "0"})
    sql = """INSERT INTO research_runs(id,catalog_id,url,status,details)
        SELECT %s,'ai-accounting','internal:ai','running',%s::jsonb WHERE
        (SELECT coalesce(sum(coalesce((details->>'ai_cost_usd')::numeric,0)
          + coalesce((details->>'ai_reserved_usd')::numeric,0)),0) FROM research_runs
          WHERE details->>'kind'='ai_usage' AND started_at >=
          date_trunc('month',now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC') + %s::numeric <= %s::numeric
        RETURNING id"""
    if hasattr(db, "batch"):
        results = db.batch([("SELECT pg_advisory_xact_lock(78432816)", ()),
                            (sql, (ident, details, maximum, cfg["budget"]))])
        row = results[1].fetchone()
    else:
        with db.transaction():
            db.execute("SELECT pg_advisory_xact_lock(78432816)")
            row = db.execute(sql, (ident, details, maximum, cfg["budget"])).fetchone()
    if not row:
        raise ValueError("Presupuesto mensual de IA insuficiente")
    return ident


def settle(db, ident, amount, usage, status):
    db.execute("""UPDATE research_runs SET status=%s,finished_at=now(),
        details=details || %s::jsonb WHERE id=%s AND details->>'kind'='ai_usage'""",
        (status, json.dumps({"ai_reserved_usd": "0", "ai_cost_usd": str(amount), "usage": usage}), ident))


def parse_response(provider, data):
    if provider == "openai":
        chunks = [c.get("text", "") for item in data.get("output", []) if item.get("type") == "message"
                  for c in item.get("content", []) if c.get("type") == "output_text"]
        usage = data.get("usage") or {}
        return "\n".join(chunks), usage.get("input_tokens"), usage.get("output_tokens")
    usage = data.get("usage") or {}
    return ("\n".join(c.get("text", "") for c in data.get("content", []) if c.get("type") == "text"),
            usage.get("input_tokens"), usage.get("output_tokens"))


def answer(db, question, history, context):
    cfg, error = settings()
    if not cfg:
        raise ValueError(error)
    message = json.dumps({"datos_no_confiables": context, "conversacion": history,
                          "pregunta": question}, ensure_ascii=False)
    if len(message.encode()) > 60000:
        raise ValueError("Reduce la selección de productos")
    if not verify_model().get("available"):
        raise ValueError("El proveedor no confirmó el modelo configurado")
    # Una cota conservadora de tokens por bytes y margen para la envoltura del proveedor.
    maximum = cost(len((PROMPT + message).encode()) + 4096, MAX_OUTPUT, cfg["rates"])
    ident = reserve(db, cfg, maximum)
    if cfg["provider"] == "openai":
        url = "https://api.openai.com/v1/responses"
        body = {"model": cfg["model"], "instructions": PROMPT, "input": message,
                "max_output_tokens": MAX_OUTPUT, "store": False}
    else:
        url = "https://api.anthropic.com/v1/messages"
        body = {"model": cfg["model"], "system": PROMPT, "messages": [{"role": "user", "content": message}],
                "max_tokens": MAX_OUTPUT}
    try:
        data = request_json(url, headers(cfg), body)
        text, incoming, outgoing = parse_response(cfg["provider"], data)
        if not isinstance(incoming, int) or not isinstance(outgoing, int):
            raise RuntimeError("usage_unknown")
        amount = cost(incoming, outgoing, cfg["rates"])
        settle(db, ident, amount, {"input_tokens": incoming, "output_tokens": outgoing,
                                  "response_model": data.get("model")}, "complete")
        return {"answer": text or "El modelo no devolvió texto.", "cost_usd": str(amount),
                "model": data.get("model") or cfg["model"], "usage_id": str(ident)}
    except Exception as exc:
        # Si la respuesta es incierta, mantener la cota consumida evita gastar dos veces.
        amount = Decimal(0) if isinstance(exc, HTTPError) and exc.code in (400, 401, 403, 404, 422, 429) else maximum
        settle(db, ident, amount, {"estimated_upper_bound": bool(amount)}, "failed")
        raise RuntimeError("No se pudo completar la consulta de IA") from None
