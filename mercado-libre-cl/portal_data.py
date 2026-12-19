"""Consultas parametrizadas de solo lectura para el portal."""
from urllib.parse import urlparse

UNKNOWN = "no sé"

# Las tres formas de resultados existentes comparten una proyección de lectura.
RESULTS = """
WITH base AS (
 SELECT id, catalog_id, url, started_at, finished_at, status, details FROM research_runs
 WHERE status IN ('complete','partial') AND url ~ '^https://(www[.]|listado[.]|articulo[.])?mercadolibre[.]cl/'
), items AS (
 SELECT id, catalog_id AS catalog, url, started_at, finished_at, status,
        details->'analysis' AS analysis, details->'sources' AS sources,
        details->>'kind' AS kind, NULL::jsonb AS comparison
 FROM base WHERE jsonb_typeof(details->'analysis')='object'
 UNION ALL
 SELECT b.id, e.key, b.url, b.started_at, b.finished_at, b.status,
        e.value->'analysis', e.value->'sources', b.details->>'kind', e.value->'comparison'
 FROM base b CROSS JOIN LATERAL jsonb_each(
    CASE WHEN jsonb_typeof(b.details->'results')='object' THEN b.details->'results' ELSE '{}'::jsonb END
 ) e WHERE jsonb_typeof(e.value->'analysis')='object'
)
"""
FIELDS = ("title", "listing", "price_median_clp", "sold_text", "sold_scope", "counts_cl_30d",
          "daily_observed", "weekly_observed", "momentum", "momentum_status", "momentum_observed",
          "momentum_validated", "variation_observed_pct", "ranking_position", "ranking_category",
          "category", "sellers_observed", "competition", "full_observed", "trends", "timing",
          "confidence", "decision", "reason", "signals", "complaints", "differentiation", "coverage")


def image_url(value):
    try:
        u = urlparse(str(value or ""))
        if u.scheme in ("http", "https") and u.hostname and (
                u.hostname.endswith(".mlstatic.com") or u.hostname == "mlstatic.com"):
            return u._replace(scheme="https").geturl()
    except ValueError:
        pass
    return None


def project(row):
    a = row.get("analysis") or {}
    result = {k: a.get(k, UNKNOWN) for k in FIELDS}
    result.update(catalog=row["catalog"], run_id=str(row["id"]), date=str(row.get("finished_at") or row["started_at"]),
                  url="https://www.mercadolibre.cl/p/" + row["catalog"], kind=row.get("kind") or "producto",
                  sources=[{"source": s.get("source"), "run_id": s.get("run_id") or s.get("actor_run_id")}
                           for s in (row.get("sources") or []) if isinstance(s, dict)])
    return result


def radar(db):
    rows = db.execute(RESULTS + """, chosen AS (
        SELECT DISTINCT ON (catalog) * FROM items WHERE catalog ~ '^MLC[0-9]+$'
        ORDER BY catalog, finished_at DESC NULLS LAST
    ) SELECT c.*, s.image FROM chosen c LEFT JOIN LATERAL (
        SELECT data->>'image' AS image FROM listing_snapshots
        WHERE catalog_id=c.catalog AND scope='publicación' AND data ? 'image'
        ORDER BY captured_at DESC LIMIT 1
    ) s ON true ORDER BY c.finished_at DESC NULLS LAST LIMIT 500""").fetchall()
    return [dict(project(x), image=image_url(x.get("image"))) for x in rows]


def detail(db, catalog):
    if not isinstance(catalog, str) or not __import__("re").fullmatch(r"MLC[0-9]{1,15}", catalog):
        raise ValueError("catalog")
    rows = db.execute(RESULTS + """SELECT * FROM items WHERE catalog=%s
        ORDER BY finished_at DESC NULLS LAST LIMIT 12""", (catalog,)).fetchall()
    if not rows:
        raise ValueError("catalog_not_found")
    current = project(rows[0])
    snap = db.execute("""SELECT data FROM listing_snapshots WHERE catalog_id=%s
        AND scope='publicación' ORDER BY captured_at DESC LIMIT 20""", (catalog,)).fetchall()
    current["image"] = next((url for r in snap for url in
        [image_url(r["data"].get("image"))] if url), None)
    ctx = db.execute("""SELECT details->'results'->%s::text AS context, finished_at FROM research_runs
        WHERE details->>'kind'='market_context_validation' AND details->'results' ? %s
          AND status='complete' ORDER BY finished_at DESC LIMIT 1""", (catalog, catalog)).fetchone()
    native = rows[0]["analysis"].get("market_context")
    observed = ctx["context"] if ctx else None
    if native and (not observed or str(native.get("captured_at", "")) > str(observed.get("captured_at", ""))):
        observed = native
    current["market_context"] = observed or UNKNOWN
    current["history"] = [{"run_id": str(r["id"]), "date": str(r.get("finished_at") or r["started_at"]),
        "counts_cl_30d": (r["analysis"] or {}).get("counts_cl_30d", UNKNOWN),
        "momentum_status": (r["analysis"] or {}).get("momentum_status", UNKNOWN),
        "price_median_clp": (r["analysis"] or {}).get("price_median_clp", UNKNOWN),
        "kind": r.get("kind") or "producto", "comparison": r.get("comparison") or UNKNOWN} for r in rows]
    current["next_followup"] = "no sé"
    from followup import due_at
    scheduled = db.execute("""SELECT finished_at FROM research_runs WHERE id=%s
        AND details->>'kind'='category'""", ("036bb135-cd51-4256-8bad-c707bbb79c37",)).fetchone()
    if scheduled and str(rows[0]["id"]) == "036bb135-cd51-4256-8bad-c707bbb79c37":
        current["next_followup"] = due_at(scheduled["finished_at"]).isoformat()
    comp = rows[0]["analysis"].get("comparison") or {}
    if comp.get("next_followup_at"):
        current["next_followup"] = comp["next_followup_at"]
    return current


def history(db):
    return db.execute("""SELECT id,catalog_id,url,started_at,finished_at,status,cost_usd,reserved_usd,
        details->>'kind' AS kind, details->'limitations' AS limitations,
        (status IN ('partial','failed') OR (status='running' AND
         coalesce((details->>'lease_until')::timestamptz,started_at+interval '300 seconds') < now())) AS recoverable
        FROM research_runs WHERE url ~ '^https://(www[.]|listado[.]|articulo[.])?mercadolibre[.]cl/'
          AND (details->>'kind' IN ('category','followup') OR details ? 'analysis'
               OR (status IN ('running','failed','partial') AND NOT (details ? 'kind')))
        ORDER BY started_at DESC LIMIT 100""").fetchall()


def costs(db):
    return db.execute("""SELECT coalesce(sum(cost_usd),0) AS total,
        coalesce(sum(reserved_usd),0) AS reserved,
        coalesce(sum(cost_usd) FILTER (WHERE started_at >=
          date_trunc('month',now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'),0) AS monthly
        FROM research_runs WHERE coalesce(details->>'kind','') <> 'ai_usage'""").fetchone()


def progress(db, *, url=None, since=None, run_id=None):
    from datetime import datetime
    import uuid
    if run_id:
        row = db.execute("""SELECT id,status,started_at,finished_at,details->'portal_progress' AS progress
            FROM research_runs WHERE id=%s
            AND url ~ '^https://(www[.]|listado[.]|articulo[.])?mercadolibre[.]cl/'""",
            (uuid.UUID(str(run_id)),)).fetchone()
    else:
        stamp = datetime.fromisoformat(str(since).replace("Z", "+00:00"))
        if not stamp.tzinfo or not url:
            raise ValueError("progress")
        row = db.execute("""SELECT id,status,started_at,finished_at,details->'portal_progress' AS progress
            FROM research_runs WHERE url=%s AND
            (status='running' OR started_at >= %s OR finished_at >= %s)
            ORDER BY (status='running') DESC, coalesce(finished_at,started_at) DESC LIMIT 1""",
            (url, stamp, stamp)).fetchone()
    return row


def run_info(db, ident):
    import uuid
    ident = uuid.UUID(str(ident))
    row = db.execute("""SELECT id,url,status,details->>'kind' AS kind,
        (status IN ('partial','failed') OR (status='running' AND
         coalesce((details->>'lease_until')::timestamptz,started_at+interval '300 seconds') < now())) AS recoverable
        FROM research_runs
        WHERE id=%s AND url ~ '^https://(www[.]|listado[.]|articulo[.])?mercadolibre[.]cl/'""", (ident,)).fetchone()
    if not row or row["kind"] not in (None, "category") or not row["recoverable"]:
        raise ValueError("Solo se recuperan investigaciones parciales de producto o categoría")
    return row


def chat_context(db, catalogs):
    if catalogs:
        selected = [detail(db, c) for c in catalogs[:5]]
    else:
        selected = sorted(radar(db), key=lambda x: x["date"], reverse=True)[:12]
    result = []
    for item in selected:
        ctx = {k: v for k, v in item.items() if k not in ("image", "url", "history")}
        m = ctx.get("market_context")
        if isinstance(m, dict):
            ctx["market_context"] = {k: m.get(k, UNKNOWN) for k in
                ("concept", "methodology", "captured_at", "catalog_competition", "direct_competition", "trends", "limitations")}
        if catalogs:
            ctx["history"] = item.get("history", [])[:3]
            reviews = db.execute("""SELECT published_at,data->>'text' AS text FROM review_events
                WHERE catalog_id=%s AND author_country IN ('CL','Chile','chile','cl')
                ORDER BY published_at DESC NULLS LAST LIMIT 3""", (item["catalog"],)).fetchall()
            ctx["review_samples"] = [{"date": str(r["published_at"]), "text": str(r["text"] or "")[:500]}
                                     for r in reviews]
        result.append(ctx)
    return result
