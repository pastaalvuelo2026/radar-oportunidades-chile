"""Consultas parametrizadas de solo lectura para el portal."""
from urllib.parse import urlparse
from temporal_context import temporal_context
from exact_competition import attach

UNKNOWN = "no sé"

# Las tres formas de resultados existentes comparten una proyección de lectura.
RESULTS = """
WITH base AS (
 SELECT id, catalog_id, url, started_at, finished_at, status, details FROM research_runs
 WHERE status IN ('complete','partial') AND url ~ '^https://(www[.]|listado[.]|articulo[.])?mercadolibre[.]cl/'
), items AS (
 SELECT id, catalog_id AS catalog, url, started_at, finished_at, status,
        details->'analysis' AS analysis, details->'sources' AS sources,
        details->>'kind' AS kind, NULL::jsonb AS comparison,
        NULL::jsonb AS sample, details->'limitations' AS issues
 FROM base WHERE jsonb_typeof(details->'analysis')='object'
 UNION ALL
 SELECT b.id, e.key, b.url, b.started_at, b.finished_at, b.status,
        e.value->'analysis', e.value->'sources', b.details->>'kind', e.value->'comparison',
        CASE WHEN b.details->>'kind'='category' AND e.key ~ '^MLC[0-9]+$'
          AND (coalesce(e.value->'analysis'->>'title','') IN ('','no sé')
               OR jsonb_typeof(e.value->'analysis'->'price_median_clp') IS DISTINCT FROM 'number')
        THEN (SELECT jsonb_build_object('listing',x->>'id','title',x->>'title',
                'price',x->'price','currency',x->>'currency','catalog',x->>'product_id',
                'captured_at',r.captured_at,'run_id',r.actor_run_id)
              FROM raw_results r CROSS JOIN LATERAL jsonb_array_elements(
                CASE WHEN jsonb_typeof(r.payload)='array' THEN r.payload ELSE '[]'::jsonb END) x
              WHERE r.source='category_sample'
                AND r.actor_run_id=b.details#>>'{category_sample_summary,source,run_id}'
                AND r.captured_at<=b.finished_at AND x->>'product_id'=e.key
                AND x->>'id' ~ '^MLC[0-9]+$'
                AND coalesce(x->>'isAd','false')!='true' AND coalesce(x->>'is_ad','false')!='true'
                AND coalesce(x->>'sponsored','false')!='true' AND coalesce(x->>'isSponsored','false')!='true'
              ORDER BY x->>'id' LIMIT 1) END, e.value->'limitations'
 FROM base b CROSS JOIN LATERAL jsonb_each(
    CASE WHEN jsonb_typeof(b.details->'results')='object' THEN b.details->'results' ELSE '{}'::jsonb END
 ) e WHERE jsonb_typeof(e.value->'analysis')='object'
)
"""
FIELDS = ("title", "listing", "price_median_clp", "sold_text", "sold_scope", "sold_source", "counts_cl_30d",
          "daily_observed", "weekly_observed", "momentum", "momentum_status", "momentum_observed",
          "momentum_validated", "variation_observed_pct", "ranking_position", "ranking_category",
          "category", "sellers_observed", "competition", "full_observed", "trends", "timing",
          "confidence", "decision", "reason", "signals", "complaints", "differentiation", "coverage",
          "linked_catalog_id", "listing_position", "selection_evidence", "catalog_activity_evidence", "listing_review_evidence", "review_quality", "review_scope_comparison", "opportunity_evidence_status")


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
    if a.get("ranking_evidence_source") in ("Sleepmode", "Omkar"):
        result.update(ranking_evidence_source=a["ranking_evidence_source"],
                      ranking_certainty="posición informada por el actor")
    if isinstance(a.get("exact_competition"), dict):
        result["exact_competition"] = a["exact_competition"]
    from agent import technical_issues
    result["source_issues"] = technical_issues(row.get("issues") or [])
    sample = row.get("sample") or {}
    if sample.get("catalog") == row["catalog"] and sample.get("listing"):
        result["sample_source"] = {k: sample.get(k) for k in ("listing", "captured_at", "run_id")}
        if not result["title"] or result["title"] == UNKNOWN:
            result["title"] = sample.get("title") or row["catalog"]
        if sample.get("currency") == "CLP" and type(sample.get("price")) in (int, float) and sample["price"] > 0:
            result["sample_price_clp"] = sample["price"]
    if a.get("subject_type") == "listing" and row["catalog"] == "listing:" + str(a.get("subject_id")):
        listing = a["subject_id"]
        if not __import__("re").fullmatch(r"MLC[0-9]{1,15}", listing):
            raise ValueError("publicación inválida")
        result.update(catalog=None, subject_key=row["catalog"], subject_type="listing", listing_id=listing,
                      run_id=str(row["id"]), date=str(row.get("finished_at") or row["started_at"]),
                      url="https://articulo.mercadolibre.cl/MLC-" + listing[3:], kind=row.get("kind"),
                      sources=row.get("sources") or [], temporal=temporal_context(a, row.get("sources") or ()))
        return result
    result.update(catalog=row["catalog"], run_id=str(row["id"]), date=str(row.get("finished_at") or row["started_at"]),
                  url="https://www.mercadolibre.cl/p/" + row["catalog"], kind=row.get("kind") or "producto",
                  sources=[{"source": s.get("source"), "run_id": s.get("run_id") or s.get("actor_run_id"),
                            "captured_at": s.get("captured_at"), "acquisition": s.get("acquisition", UNKNOWN),
                            "origin_freshness": "no verificada"}
                           for s in (row.get("sources") or []) if isinstance(s, dict)])
    result["subject_key"] = row["catalog"]
    result["temporal"] = temporal_context(a, row.get("sources") or ())
    return result


def radar(db):
    rows = db.execute(RESULTS + """, chosen AS (
        SELECT DISTINCT ON (catalog) * FROM items WHERE catalog ~ '^(listing:)?MLC[0-9]+$'
        ORDER BY catalog, finished_at DESC NULLS LAST
    ) SELECT c.*, s.image FROM chosen c LEFT JOIN LATERAL (
        SELECT data->>'image' AS image FROM listing_snapshots
        WHERE catalog_id=c.catalog AND scope='publicación' AND data ? 'image'
        ORDER BY captured_at DESC LIMIT 1
    ) s ON true ORDER BY c.finished_at DESC NULLS LAST LIMIT 500""").fetchall()
    products = [dict(project(x), image=image_url(x.get("image"))) for x in rows]
    attach(db, products, summary=True)
    return products


def detail(db, catalog, *, consult_log=False):
    if not isinstance(catalog, str) or not __import__("re").fullmatch(r"(listing:)?MLC[0-9]{1,15}", catalog):
        raise ValueError("catalog")
    rows = db.execute(RESULTS + """SELECT * FROM items WHERE catalog=%s
        ORDER BY finished_at DESC NULLS LAST LIMIT 12""", (catalog,)).fetchall()
    if not rows:
        raise ValueError("catalog_not_found")
    current = project(rows[0])
    attach(db, [current])
    if current.get("subject_type") == "listing":
        current["history"] = [{"run_id": str(r["id"]), "date": str(r.get("finished_at") or r["started_at"])} for r in rows]
        current["next_followup"] = "no sé"
        current["market_context"] = "no sé"
        return current
    if isinstance(current.get("review_quality"), dict):
        from review_audit import enrich_detail
        current["review_quality"] = enrich_detail(db, catalog, rows[0]["analysis"],
                                                   rows[0].get("sources") or [], consult_log)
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
    # Una misma ejecución de actor en dos análisis indica reutilización de esa captura.
    prior_sources = {(x.get("source"), x.get("run_id") or x.get("actor_run_id"))
                     for r in rows[1:] for x in (r.get("sources") or []) if isinstance(x, dict)}
    for source in current["temporal"]["review_sources"] if isinstance(current["temporal"]["review_sources"], list) else []:
        key = (source["source"], source["run_id"])
        source["reuse_relative_to_history"] = ("captura reutilizada" if key in prior_sources
            else "captura distinta de las anteriores disponibles" if prior_sources and key[1] != UNKNOWN
            else "no determinado")
    current["history"] = [{"run_id": str(r["id"]), "date": str(r.get("finished_at") or r["started_at"]),
        "counts_cl_30d": (r["analysis"] or {}).get("counts_cl_30d", UNKNOWN),
        "momentum_status": (r["analysis"] or {}).get("momentum_status", UNKNOWN),
        "price_median_clp": (r["analysis"] or {}).get("price_median_clp", UNKNOWN),
        "kind": r.get("kind") or "producto", "comparison": r.get("comparison") or UNKNOWN,
        "analysis_reference_at": (r["analysis"] or {}).get("analysis_reference_at") or UNKNOWN,
        "sources": [{"source": x.get("source"), "run_id": x.get("run_id") or x.get("actor_run_id"),
                     "captured_at": x.get("captured_at") or UNKNOWN, "acquisition": x.get("acquisition", UNKNOWN)}
                    for x in (r.get("sources") or []) if isinstance(x, dict)]} for r in rows]
    for entry, row in zip(current["history"][:3], rows[:3]):
        entry["temporal"] = temporal_context(row.get("analysis") or {}, row.get("sources") or ())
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
    return db.execute("""SELECT id,catalog_id,url,started_at,finished_at,status,cost_usd,reserved_usd, details->>'subject_id' AS subject_id,
        details->>'kind' AS kind, details->'limitations' AS limitations,
        details->'sheet_published' AS sheet_published,
        details->'category_sample_summary' AS category_sample_summary,
        (status IN ('partial','failed') OR (status='running' AND
         coalesce((details->>'lease_until')::timestamptz,started_at+interval '300 seconds') < now())) AS recoverable
        FROM research_runs WHERE url ~ '^https://(www[.]|listado[.]|articulo[.])?mercadolibre[.]cl/'
          AND (details->>'kind' IN ('category','followup','listing') OR details ? 'analysis'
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
        row = db.execute("""SELECT id,status,started_at,finished_at,cost_usd,reserved_usd,
            details->'limitations' AS limitations,details->'finalists' AS finalists,
            details->'sheet_published' AS sheet_published,
            details->'analysis'->>'momentum_status' AS momentum_status,
            coalesce(details->>'kind',case when details ? 'analysis' then 'catalog' end) AS subject_type,
            coalesce(details->>'subject_id',catalog_id) AS subject_id,
            details->'analysis'->>'title' AS product_title,details->'analysis'->'counts_cl_30d' AS review_counts,
            details->'analysis'->>'coverage' AS review_coverage,
            details->'portal_progress' AS progress
            FROM research_runs WHERE id=%s
            AND url ~ '^https://(www[.]|listado[.]|articulo[.])?mercadolibre[.]cl/'""",
            (uuid.UUID(str(run_id)),)).fetchone()
    else:
        stamp = datetime.fromisoformat(str(since).replace("Z", "+00:00"))
        if not stamp.tzinfo or not url:
            raise ValueError("progress")
        row = db.execute("""SELECT id,status,started_at,finished_at,cost_usd,reserved_usd,
            details->'limitations' AS limitations,details->'finalists' AS finalists,
            details->'sheet_published' AS sheet_published,
            details->'analysis'->>'momentum_status' AS momentum_status,
            coalesce(details->>'kind',case when details ? 'analysis' then 'catalog' end) AS subject_type,
            coalesce(details->>'subject_id',catalog_id) AS subject_id,
            details->'analysis'->>'title' AS product_title,details->'analysis'->'counts_cl_30d' AS review_counts,
            details->'analysis'->>'coverage' AS review_coverage,
            details->'portal_progress' AS progress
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
    if not row or row["kind"] not in (None, "category", "listing") or not row["recoverable"]:
        raise ValueError("Solo se recuperan investigaciones parciales de producto, publicación o categoría")
    return row


def chat_context(db, catalogs, question=""):
    if catalogs:
        selected = [detail(db, c) for c in catalogs[:5]]
    else:
        import re
        candidates = sorted(radar(db), key=lambda x: x["date"], reverse=True)
        candidates = [dict(x, subject_key=x.get("subject_key") or x.get("catalog")) for x in candidates]
        # Prioriza coincidencias explícitas sin consultar fuentes externas.
        q = question.casefold()
        matches = [x for x in candidates if x["subject_key"].casefold() in q]
        if not matches:
            matches = [x for x in candidates if isinstance(x.get("title"), str)
                       and len(x["title"].strip()) >= 5 and x["title"].casefold() in q]
        if not matches:
            words = set(re.findall(r"[a-záéíóúñ0-9]{4,}", q))
            stop = {"cual", "cuál", "como", "cómo", "este", "esta", "tiene", "reseñas", "producto",
                    "productos", "momentum", "mejor", "sobre", "para", "entre", "estan", "están"}
            words -= stop
            scored = [(len(words & set(re.findall(r"[a-záéíóúñ0-9]{4,}", str(x.get("title", "")).casefold()))), x)
                      for x in candidates]
            matches = [x for score, x in sorted(scored, key=lambda v: -v[0]) if score > 0]
        ids = {x["subject_key"] for x in matches}
        selected = (matches + [x for x in candidates if x["subject_key"] not in ids])[:12]
        selected = [detail(db, x["subject_key"]) if x["subject_key"] in ids and i < 5 else x
                    for i, x in enumerate(selected)]
    result = []
    for item in selected:
        ctx = {k: v for k, v in item.items() if k not in ("image", "url", "history")}
        if isinstance(ctx.get("exact_competition"), dict):
            stats = ctx["exact_competition"]
            ctx["exact_competition"] = dict(stats, offers=stats.get("offers", [])[:10],
                                            missing_ids=stats.get("missing_ids", [])[:10])
        m = ctx.get("market_context")
        if isinstance(m, dict):
            ctx["market_context"] = {k: m.get(k, UNKNOWN) for k in
                ("concept", "methodology", "captured_at", "catalog_competition", "direct_competition", "trends", "limitations")}
        if "history" in item:
            ctx["history"] = item.get("history", [])[:3]
        if catalogs:
            from analysis_product import parse_date
            ref = parse_date((item.get("temporal") or {}).get("analysis_reference_at"))
            if ref and item.get("catalog"):
                reviews = db.execute("""SELECT published_at,captured_at,source,data FROM review_events
                    WHERE catalog_id=%s AND lower(trim(author_country)) IN ('cl','chile') AND source IN ('reviews','listing_reviews','review_backup')
                      AND published_at <= %s AND captured_at <= %s
                    ORDER BY published_at DESC LIMIT 3""", (item["catalog"], ref, ref)).fetchall()
                from review_scope import verified_review
                reviews = [r for r in reviews if verified_review(r["data"], item["catalog"],
                           r["captured_at"], ref, r["source"])]
                ctx["review_samples"] = [{"published_at": str(r["published_at"]),
                    "captured_at": str(r["captured_at"]), "source": r["source"],
                    "text": str(r["data"].get("text") or "")[:500]} for r in reviews]
            else:
                ctx["review_samples"] = UNKNOWN
        result.append(ctx)
    return bound_chat_context(result)


def bound_chat_context(items, limit=48000):
    """Deja margen para pregunta y conversación dentro del límite del proveedor."""
    import json
    def size():
        return len(json.dumps(items, ensure_ascii=False, default=str).encode())
    if size() <= limit:
        return items
    for item in items:
        item.pop("review_samples", None)
        if "history" in item:
            item["history"] = item["history"][:1]
    while len(items) > 1 and size() > limit:
        items.pop()
    if items and size() > limit:
        items[0].pop("market_context", None)
        items[0].pop("history", None)
    if items:
        items[0]["context_note"] = "Contexto reducido por límite de tamaño; pueden faltar detalles."
    return items
