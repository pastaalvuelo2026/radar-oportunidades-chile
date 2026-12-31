"""Investigación de publicación con identidad y evidencia independientes."""
import json
import os
import re
import time
import uuid
from datetime import datetime, timezone
from urllib.parse import urlparse

from selection_audit import identity, listing_analysis, listing_key, mlc, sponsored


def listing_from_url(url):
    p = urlparse(url)
    if p.scheme != "https" or p.hostname not in {"articulo.mercadolibre.cl", "www.mercadolibre.cl"}:
        return None
    if re.search(r"/p/MLC[0-9]+(?:/|$)", p.path, re.I):
        return None
    match = re.search(r"(?:^|/|_)(MLC)-?(\d{1,15})(?:[-_/]|$)", p.path, re.I)
    return "MLC" + match.group(2) if match else None


def find_capture(db, listing, cutoff=None):
    return db.execute("""SELECT payload,actor_run_id,captured_at,source FROM raw_results
        WHERE (source='category_sample' OR
          (source='market_search' AND left(catalog_id,6)='title:' AND captured_at > now()-interval '24 hours'))
          AND captured_at > coalesce(%s::timestamptz, now()-interval '7 days')
          AND EXISTS (SELECT 1 FROM jsonb_array_elements(payload) x WHERE x->>'id'=%s)
        ORDER BY captured_at DESC LIMIT 1""", (cutoff, listing)).fetchone()


def exact_listing(payload, listing):
    """Aceptar solamente la publicación solicitada, con identidad no contradictoria."""
    return next((r for r in payload if isinstance(r, dict) and not sponsored(r)
                 and (r.get("itemId") or r.get("id")) == listing
                 and all(r.get(k) in (None, "", listing) for k in ("id", "itemId"))
                 and r.get("site", "MLC") == "MLC" and r.get("site_id", "MLC") == "MLC"), None)


def search_listing_capture(db, run_id, listing, url, deadline):
    """Recuperar una muestra exacta por título si el actor de detalle no devuelve la ficha."""
    import hashlib
    from market_context import get_capture
    p = urlparse(url)
    if listing_from_url(url) != listing or p.hostname != "articulo.mercadolibre.cl":
        return None
    match = re.fullmatch(r"/MLC-?\d{1,15}-([a-zA-Z0-9-]+)(?:-_JM)?/?", p.path, re.I)
    if not match:
        return None
    query = " ".join(match.group(1).strip("-").split("-"))
    if len(query) < 3 or len(query) > 140:
        return None
    key = "title:" + hashlib.sha256(query.casefold().encode()).hexdigest()
    raw, cached = get_capture(db, run_id, key, "market_search",
        {"searchQueries": [query], "site": "MLC", "maxResults": 20, "includeDetails": False}, deadline)
    return (raw, "reutilizada" if cached else "nueva extracción") if exact_listing(raw["payload"], listing) else None


def product_capture(db, run_id, listing, url, deadline):
    import agent
    key = listing_key(listing)
    raw = db.execute("""SELECT * FROM raw_results WHERE catalog_id=%s AND source='listing_product'
        AND captured_at > now()-interval '24 hours' ORDER BY captured_at DESC LIMIT 1""", (key,)).fetchone()
    if raw:
        return raw, "reutilizada"
    if os.getenv("FEATURE_LISTING_REVIEWS", "false").lower() != "true":
        return None, "Extracción de publicación deshabilitada"
    if not os.environ.get("APIFY_TOKEN") or (deadline and time.monotonic() > deadline - 35):
        return None, "Sin credencial o tiempo para consultar la publicación"
    actor, cap, _ = agent.ACTORS["products"]
    try:
        agent.verify_pricing(actor)
        agent.reserve(db, run_id, cap, "listing_product:" + listing)
        params = {"productUrls": ["https://articulo.mercadolibre.cl/MLC-" + listing[3:]],
                  "site": "MLC", "maxResults": 1, "includeDetails": True}
        run, payload = agent.extract(actor, params, cap, deadline)
        cost = agent.confirmed_cost(run, len(payload))
        raw = agent.save_raw(db, run_id, key, "listing_product", run["id"], payload,
                             agent.parse_date(run.get("finishedAt")) or datetime.now(timezone.utc),
                             cost, scope="publicación solicitada")
        if cost is not None:
            db.execute("""UPDATE research_runs SET reserved_usd=reserved_usd-%s,
                cost_usd=cost_usd+%s WHERE id=%s""", (cap, cost, run_id))
        return raw, "nueva extracción"
    except Exception as exc:
        return None, "Publicación: " + type(exc).__name__


def run_listing(url, deadline=None):
    from agent import connect, sheet_rows, publish
    from listing_reviews import enrich
    listing = listing_from_url(url)
    if not listing or os.getenv("FEATURE_LISTING_ANALYSIS", "false").lower() != "true":
        raise ValueError("análisis de publicación deshabilitado o URL inválida")
    with connect() as db:
        capture = find_capture(db, listing)
        if capture:
            from title_search import options
            from agent import run_research
            hit = exact_listing(capture["payload"], listing)
            if hit and isinstance(hit.get("title"), str):
                matches = options(hit["title"], [x for x in capture["payload"]
                    if isinstance(x, dict) and (x.get("id") or x.get("itemId")) == listing])
                if len(matches) == 1 and matches[0].get("catalog_id"):
                    return run_research(matches[0]["url"] + "?from=title", deadline=deadline)
        key = listing_key(listing)
        if capture:
            run_id = uuid.uuid5(uuid.NAMESPACE_URL, "mercado-libre-cl:listing-reviews-v1:" + listing + ":" + capture["actor_run_id"])
        else:
            run_id = uuid.uuid4()
        inserted = db.execute("""INSERT INTO research_runs(id,catalog_id,subject_type,subject_id,url,status,details)
            VALUES (%s,NULL,'listing',%s,%s,'running',%s::jsonb)
            ON CONFLICT (id) DO NOTHING RETURNING id""",
            (run_id, listing, url, json.dumps({"kind": "listing", "subject_id": listing}))).fetchone()
        if not inserted:
            return resume_listing(db, db.execute("SELECT * FROM research_runs WHERE id=%s", (run_id,)).fetchone())
        return finish_listing(db, run_id, url, listing, capture, deadline)


def finish_listing(db, run_id, url, listing, capture, deadline):
    from listing_reviews import enrich
    key = listing_key(listing)
    sources, issues = [], []
    if capture:
        payload = capture["payload"]
        source = {"source": capture.get("source", "category_sample"), "run_id": capture["actor_run_id"],
                  "captured_at": str(capture["captured_at"]), "acquisition": "reutilizada"}
    else:
        raw, acquisition = product_capture(db, run_id, listing, url, deadline)
        payload = raw["payload"] if raw else []
        source = ({"source": "listing_product", "run_id": raw["actor_run_id"],
                   "captured_at": str(raw["captured_at"]), "acquisition": acquisition} if raw else {})
        if not raw:
            issues.append(acquisition)
    if source:
        sources.append(source)
    row = exact_listing(payload, listing)
    if not row and os.getenv("FEATURE_LISTING_REVIEWS", "false").lower() == "true":
        try:
            fallback = search_listing_capture(db, run_id, listing, url, deadline)
            if fallback:
                raw, acquisition = fallback
                row = exact_listing(raw["payload"], listing)
                source = {"source": "market_search", "run_id": raw["actor_run_id"],
                          "captured_at": str(raw["captured_at"]), "acquisition": acquisition}
                sources.append(source)
                issues.append("Ficha identificada en muestra de búsqueda; detalle completo no disponible")
        except Exception as exc:
            issues.append("Búsqueda complementaria: " + type(exc).__name__)
    ident = identity(row) if row else None
    if not ident or sponsored(row):
        issues.append("No se encontró la publicación exacta en la fuente")
        details = {"kind": "listing", "subject_id": listing, "sources": sources,
                   "limitations": issues, "results": {}}
        db.execute("UPDATE research_runs SET status='partial',finished_at=now(),details=(%s::jsonb || jsonb_build_object('capture_claims',coalesce(details->'capture_claims','{}'::jsonb))) WHERE id=%s",
                   (json.dumps(details, ensure_ascii=False), run_id))
        return {"run_id": str(run_id), "technical_status": "partial", "limitations": issues}
    # La ficha sigue siendo de la publicación aunque exista un catálogo vinculado.
    linked_catalog = ident["catalog_id"]
    entry = dict(ident, catalog_id=None, subject_type="listing", subject_id=listing,
                 listing_id=listing, rows=[row])
    result = listing_analysis(entry, source)
    result["linked_catalog_id"] = linked_catalog or "no sé"
    if os.getenv("FEATURE_LISTING_REVIEWS", "false").lower() == "true":
        result, refs, review_issues = enrich(db, run_id, listing, result, deadline)
        issues += review_issues
        sources += refs
    else:
        issues.append("Reseñas de publicación deshabilitadas")
    if linked_catalog:
        from review_scope import cached_comparison
        comparison = cached_comparison(db, linked_catalog, listing)
        if comparison:
            result["review_scope_comparison"] = comparison
    from exact_competition import enrich as enrich_sellers
    enrich_sellers(db, run_id, key, result, sources, deadline)
    details = {"kind": "listing", "subject_type": "listing", "subject_id": listing,
               "results": {key: {"analysis": result, "sources": sources, "limitations": issues}},
               "sources": sources, "limitations": issues}
    db.execute("UPDATE research_runs SET status='partial',finished_at=now(),details=(%s::jsonb || jsonb_build_object('capture_claims',coalesce(details->'capture_claims','{}'::jsonb))) WHERE id=%s",
               (json.dumps(details, ensure_ascii=False), run_id))
    return resume_listing(db, db.execute("SELECT * FROM research_runs WHERE id=%s", (run_id,)).fetchone())

def resume_listing(db, row, deadline=None, retry_enrichment=False):
    from agent import sheet_rows, publish
    details = row["details"]
    key = listing_key(details["subject_id"])
    item = details.get("results", {}).get(key)
    if not item:
        claimed = db.execute("""UPDATE research_runs SET status='running',finished_at=NULL,
            details=jsonb_set(details,'{lease_until}',to_jsonb((now()+interval '300 seconds')::text))
            WHERE id=%s AND (status IN ('partial','failed') OR
              (status='running' AND started_at < now()-interval '300 seconds'))
            RETURNING id""", (row["id"],)).fetchone()
        if not claimed:
            return {"run_id": str(row["id"]), "technical_status": "running"}
        listing = details["subject_id"]
        return finish_listing(db, row["id"], row["url"], listing, find_capture(db, listing), deadline)
    issues = list(item["limitations"])
    if (retry_enrichment and not item["analysis"].get("listing_review_evidence")
            and os.getenv("FEATURE_LISTING_REVIEWS", "false").lower() == "true"):
        from listing_reviews import enrich
        result, refs, issues = enrich(db, row["id"], details["subject_id"], item["analysis"], deadline)
        item.update(analysis=result, sources=item["sources"] + refs, limitations=issues)
        details["sources"] = item["sources"]
        details["limitations"] = issues
        db.execute("UPDATE research_runs SET details=(%s::jsonb || jsonb_build_object('capture_claims',coalesce(details->'capture_claims','{}'::jsonb))) WHERE id=%s",
                   (json.dumps(details, ensure_ascii=False), row["id"]))
    from agent import reconcile_pending_costs
    if retry_enrichment or row.get("reserved_usd"):
        try:
            reconcile_pending_costs(db, row["id"])
        except Exception:
            pass  # La reserva permanece retenida si no se confirma el cargo.
        row = db.execute("SELECT id,cost_usd,reserved_usd FROM research_runs WHERE id=%s", (row["id"],)).fetchone()
    pending = bool(row.get("reserved_usd"))
    radar, control = sheet_rows(key, row["url"], {}, item["analysis"], row["id"], item["sources"], issues,
                               "Pendiente de conciliación" if pending else float(row["cost_usd"]))
    try:
        publish(radar, control)
    except Exception as exc:
        issues.append("Google Sheets: " + type(exc).__name__)
    status = "partial" if issues else "complete"
    db.execute("UPDATE research_runs SET status=%s,finished_at=now() WHERE id=%s", (status, row["id"]))
    return {"run_id": str(row["id"]), "technical_status": status,
            "cost_usd": str(row["cost_usd"]), "subject_type": "listing",
            "reserved_usd": str(row["reserved_usd"]) if row.get("reserved_usd") is not None else None,
            "linked_catalog_id": item["analysis"].get("linked_catalog_id"),
            "sold_text": item["analysis"].get("sold_text"),
            "sold_scope": item["analysis"].get("sold_scope"),
            "product_title": item["analysis"].get("title"),
            "review_counts": item["analysis"].get("counts_cl_30d"),
            "review_coverage": item["analysis"].get("coverage"),
            "subject_id": details["subject_id"], "limitations": issues}
