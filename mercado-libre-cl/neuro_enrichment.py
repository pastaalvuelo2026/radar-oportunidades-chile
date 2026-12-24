"""Adaptación aislada de Neuro. Los datos originales se guardan sin transformar."""
import os
from datetime import datetime, timezone

from analysis_product import parse_date, review_id
from selection_audit import mlc, listing_key

SOURCE = "listing_reviews_neuro"
ACTOR = "neuro-scraper/mercadolibre-reviews-scraper"
CAP = .10


def normalize_review(row, subject):
    """Solo acepta la identidad solicitada. El país del sitio no es el del autor."""
    if not isinstance(row, dict) or not mlc(subject):
        return None
    if row.get("siteId") != "MLC" or mlc(row.get("productId")) != subject:
        return None
    if row.get("itemId") and mlc(row["itemId"]) != subject:
        return None
    rid = review_id(row.get("reviewId") or row.get("id"))
    if row.get("reviewId") and row.get("id") and review_id(row["id"]) != rid:
        return None
    date = parse_date(row.get("reviewDate") or row.get("createdAt"))
    if not rid or not date:
        return None
    return {"id": rid, "productId": subject, "publishedAt": date.isoformat(),
            "authorCountry": row.get("reviewCountry"), "rating": row.get("reviewRating") or row.get("rating"),
            "text": row.get("reviewText"), "catalogProductId": row.get("catalogProductId")}


def adapted_capture(raw, subject):
    rows = {}
    for original in raw["payload"]:
        row = normalize_review(original, subject)
        if row:
            rows.setdefault(row["id"], row)
    return dict(raw, payload=list(rows.values()))


def params(subject):
    if not mlc(subject):
        raise ValueError("Publicación inválida")
    return {"productUrls": ["https://articulo.mercadolibre.cl/MLC-" + subject[3:]],
            "productIds": [], "startUrls": [], "country": "CL", "sort": "dateCreated",
            "maxReviewsPerProduct": 40, "maxItems": 40, "maxConcurrency": 1,
            "includeProductSummary": False, "proxyConfiguration": {"useApifyProxy": False}}


def capture_listing(db, run_id, subject, deadline=None):
    """Respaldo optativo. La política de cobro existente debe aprobar el actor primero."""
    import agent
    if os.getenv("FEATURE_NEURO_REVIEWS", "false").lower() != "true":
        return None, "respaldo deshabilitado"
    key = listing_key(subject)
    raw = db.execute("""SELECT * FROM raw_results WHERE catalog_id=%s AND source=%s
        AND captured_at > now() - interval '6 hours' ORDER BY captured_at DESC LIMIT 1""",
        (key, SOURCE)).fetchone()
    if raw:
        return adapted_capture(raw, subject), "reutilizada"
    if not os.getenv("APIFY_TOKEN"):
        return None, "sin credencial"
    try:
        agent.verify_pricing(ACTOR)
        agent.reserve(db, run_id, CAP)
        run, payload = agent.extract(ACTOR, params(subject), CAP, deadline)
        cost = run.get("usageTotalUsd")
        raw = agent.save_raw(db, run_id, key, SOURCE, run["id"], payload,
                             parse_date(run.get("finishedAt")) or datetime.now(timezone.utc),
                             cost, scope="publicación solicitada")
        if cost is not None:
            with db.transaction():
                db.execute("""UPDATE research_runs SET reserved_usd=reserved_usd-%s,
                    cost_usd=cost_usd+%s WHERE id=%s""", (CAP, cost, run_id))
        return adapted_capture(raw, subject), "nueva extracción"
    except Exception as exc:
        # Si hubo reserva y el costo es incierto, se conserva.
        return None, "respaldo no disponible: " + type(exc).__name__
