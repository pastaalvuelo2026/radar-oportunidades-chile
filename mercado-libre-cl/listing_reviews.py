"""Reseñas por publicación. Las claves listing: son internas, nunca IDs de catálogo."""
import json
import os
import time
import uuid
from datetime import datetime, timedelta, timezone

from analysis_product import analyze, parse_date, review_id, country
from selection_audit import listing_key, mlc

SOURCE = "listing_reviews"
TTL_HOURS = 6


def review_matches(row, listing):
    if not isinstance(row, dict):
        return False
    # No aceptar reseñas de un catálogo o de otro producto de usuario.
    ids = [row.get(k) for k in ("productId", "object_id") if row.get(k)]
    return bool(ids) and all(mlc(value) == listing for value in ids) and bool(review_id(row.get("id")))


def review_params(listing, now):
    if not mlc(listing):
        raise ValueError("Publicación inválida")
    return {"products": ["https://articulo.mercadolibre.cl/MLC-" + listing[3:]],
            "sortBy": "most_recent", "publishedAfter": (now - timedelta(days=90)).date().isoformat(),
            "maxItems": 330, "maxReviewsPerProduct": 330}


def store_reviews(db, raw, listing):
    for row in raw["payload"]:
        if not review_matches(row, listing):
            continue
        published = parse_date(row.get("publishedAt"))
        if not published or published > raw["captured_at"]:
            continue
        db.execute("""INSERT INTO review_events
            (catalog_id,review_id,raw_id,published_at,author_country,captured_at,source,scope,certainty,data)
            VALUES (%s,%s,%s,%s,%s,%s,%s,'publicación','identidad informada',%s::jsonb)
            ON CONFLICT DO NOTHING""",
            (listing_key(listing), review_id(row["id"]), raw["id"], published,
             row.get("authorCountry"), raw["captured_at"], raw.get("source", SOURCE), json.dumps(row, ensure_ascii=False)))


def apply_capture(base, listing, raw, acquisition, now=None):
    now = now or datetime.now(timezone.utc)
    rows = {}
    for row in raw["payload"]:
        if not review_matches(row, listing):
            continue
        published = parse_date(row.get("publishedAt"))
        if not published or published > raw["captured_at"] or published > now:
            continue
        rows.setdefault(review_id(row["id"]), dict(row, productId=listing))
    # Reutilizar las fórmulas del motor sobre una identidad aislada. No sumar reseñas de catálogo.
    metrics = analyze(listing, [], list(rows.values()), [], [], now=now,
                      observed_comparable=bool(rows))
    for field in ("counts_cl_30d", "daily_observed", "weekly_observed", "variation_observed_pct",
                  "momentum_observed", "momentum_validated", "momentum_status", "momentum",
                  "origins", "ratings", "complaints", "differentiation", "coverage", "demand",
                  "confidence", "confidence_reference_60d", "review_quality", "opportunity_evidence_status"):
        base[field] = metrics[field]
    for signal in ("demanda", "momentum"):
        base["signals"][signal] = metrics["signals"][signal]
    base["analysis_reference_at"] = metrics["analysis_reference_at"]
    base["listing_review_evidence"] = {
        "scope": "publicación", "subject_id": listing, "source": raw.get("source", SOURCE),
        "actor_run_id": raw["actor_run_id"], "captured_at": str(raw["captured_at"]),
        "acquisition": acquisition, "coverage": "no demostrada",
        "accepted_unique": len(rows), "rejected": len(raw["payload"]) - len(rows),
        "chile_in_capture": sum(country(r.get("authorCountry")) == "Chile confirmado" for r in rows.values())}
    base["listing_review_evidence"]["first_cl"] = min(
        (parse_date(r["publishedAt"]).isoformat() for r in rows.values()
         if country(r.get("authorCountry")) == "Chile confirmado"), default=None)
    base["reason"] = ("Reseñas observadas de la publicación. Cobertura temporal no demostrada. "
                      "Las reseñas no equivalen a ventas.")
    if not rows:
        base["reason"] = "Sin reseñas verificables en la captura. No demuestra ausencia de actividad."
    return base


def _enrich_primary(db, run_id, listing, base, deadline=None):
    """Enriquecimiento opcional, con caché y presupuesto compartidos con la investigación."""
    import agent
    key = listing_key(listing)
    raw = db.execute("""SELECT * FROM raw_results WHERE catalog_id=%s AND source=%s
        AND captured_at > now() - (%s * interval '1 hour') ORDER BY captured_at DESC LIMIT 1""",
        (key, SOURCE, TTL_HOURS)).fetchone()
    acquisition = "reutilizada" if raw else "nueva extracción"
    if not raw:
        if os.getenv("FEATURE_LISTING_REVIEWS", "false").lower() != "true":
            return base, [], ["Reseñas de publicación deshabilitadas"]
        if not os.environ.get("APIFY_TOKEN"):
            return base, [], ["Reseñas de publicación sin credencial Apify"]
        if deadline and time.monotonic() > deadline - 35:
            return base, [], ["Tiempo insuficiente para reseñas de publicación"]
        actor, cap, _ = agent.ACTORS["reviews"]
        try:
            agent.verify_pricing(actor)
            agent.reserve(db, run_id, cap)
            run, payload = agent.extract(actor, review_params(listing, datetime.now(timezone.utc)), cap, deadline)
            cost = run.get("usageTotalUsd")
            raw = agent.save_raw(db, run_id, key, SOURCE, run["id"], payload,
                                 parse_date(run.get("finishedAt")) or datetime.now(timezone.utc), cost,
                                 scope="publicación solicitada")
            if cost is not None:
                db.execute("""UPDATE research_runs SET reserved_usd=reserved_usd-%s,
                    cost_usd=cost_usd+%s WHERE id=%s""", (cap, cost, run_id))
        except Exception as exc:
            # Una reserva sin costo confirmado permanece retenida.
            return base, [], ["Reseñas de publicación: " + type(exc).__name__]
    store_reviews(db, raw, listing)
    base = apply_capture(base, listing, raw, acquisition)
    ref = {"source": SOURCE, "run_id": raw["actor_run_id"], "captured_at": str(raw["captured_at"]),
           "acquisition": acquisition}
    issues = [] if base["listing_review_evidence"]["accepted_unique"] else ["Sin reseñas de identidad verificable"]
    return base, [ref], issues


def enrich(db, run_id, listing, base, deadline=None):
    result, refs, issues = _enrich_primary(db, run_id, listing, base, deadline)
    if os.getenv("FEATURE_NEURO_REVIEWS", "false").lower() != "true":
        return result, refs, issues
    if result.get("listing_review_evidence", {}).get("accepted_unique", 0):
        return result, refs, issues
    if deadline and time.monotonic() > deadline - 35:
        return result, refs, issues + ["Tiempo insuficiente para respaldo Neuro"]
    from neuro_enrichment import capture_listing, SOURCE as NEURO_SOURCE
    raw, acquisition = capture_listing(db, run_id, listing, deadline)
    if not raw:
        return result, refs, issues + ["Neuro: " + acquisition]
    store_reviews(db, raw, listing)
    result = apply_capture(result, listing, raw, acquisition)
    refs = refs + [{"source": NEURO_SOURCE, "run_id": raw["actor_run_id"],
                    "captured_at": str(raw["captured_at"]), "acquisition": acquisition}]
    if not result["listing_review_evidence"]["accepted_unique"]:
        issues = issues + ["Neuro sin reseñas de identidad verificable"]
    return result, refs, issues
