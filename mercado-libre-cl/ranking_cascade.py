"""Respaldo de ranking por categoría, separado de la selección y del ranking principal."""
import re
import time
from collections import Counter
from datetime import datetime, timezone
from urllib.parse import urlparse

from selection_audit import mlc

SOURCE = "category_ranking_sleepmode"
ACTOR = "sleepmodesystems/mercadolibre-best-sellers-scraper"
CAP = .10
TTL_HOURS = 24


def normalize(rows, category):
    """Conserva solo posiciones declaradas para esta categoría y una publicación identificable."""
    if not mlc(category) or not isinstance(rows, list):
        return []
    valid = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        item = mlc(row.get("itemId"))
        pos = row.get("position")
        source = str(row.get("sourceUrl") or "").strip()
        source_ok = source.casefold() == ("best sellers " + category).casefold()
        if not source_ok:
            parsed = urlparse(source)
            source_ok = (parsed.scheme == "https" and parsed.hostname == "www.mercadolibre.cl"
                         and parsed.path.rstrip("/") == "/mas-vendidos/" + category)
        url = urlparse(str(row.get("url") or ""))
        if (not item or row.get("siteId") != "MLC" or row.get("country") != "CL"
                or row.get("sponsored") is not False or not source_ok
                or type(pos) is not int or not 1 <= pos <= 20
                or url.scheme != "https" or url.hostname != "articulo.mercadolibre.cl"
                or not (url.path == "/" + item or re.match(r"^/MLC-" + item[3:] + r"(?:-|/|$)", url.path))):
            continue
        catalog = mlc(row.get("catalogProductId"))
        valid.append({"itemId": item, "productId": catalog, "position": pos,
                      "rankingCategoryId": category, "title": row.get("title"),
                      "ranking_evidence_source": "Sleepmode",
                      "ranking_certainty": "posición informada por el actor"})
    positions = Counter(r["position"] for r in valid)
    items = Counter(r["itemId"] for r in valid)
    return [r for r in valid if positions[r["position"]] == 1 and items[r["itemId"]] == 1]


def primary_available(rows, category):
    return any(isinstance(r, dict) and type(r.get("position")) is int and 1 <= r["position"] <= 20
               and (mlc(r.get("productId") or r.get("product_id")) or mlc(r.get("itemId") or r.get("id")))
               and r.get("site") in (None, "MLC")
               and r.get("input") in (None, category)
               and r.get("rankingCategoryId") in (None, category)
               and r.get("source") in (None, "best_sellers")
               for r in rows)


def position_for(rows, subject_type, subject):
    if subject_type not in ("catalog", "listing") or not mlc(subject):
        return None
    matches = [r for r in rows if r.get("productId" if subject_type == "catalog" else "itemId") == subject]
    positions = {r["position"] for r in matches}
    return next(iter(positions)) if len(positions) == 1 else None


def settled_cost(run, expected_items=0):
    """Apify puede informar primero el costo de inicio y completar eventos después."""
    counts, usage = run.get("chargedEventCounts"), run.get("eventUsage")
    cost = run.get("usageTotalUsd")
    if not isinstance(counts, dict) or not isinstance(usage, dict) or not isinstance(cost, (int, float)):
        return None
    if sum(counts.get(k, 0) for k in ("product", "product-search-fields")) < expected_items:
        return None
    for event, count in counts.items():
        if count and not (isinstance(usage.get(event), dict) and usage[event].get("eventTotalUsd", 0) > 0):
            return None
    total = sum(v.get("eventTotalUsd", 0) for v in usage.values() if isinstance(v, dict))
    return cost if cost + 1e-8 >= total else None


def capture(db, run_id, category, deadline=None, previous_sources=()):
    import agent
    if not mlc(category):
        return [], None, "Categoría inválida"
    ref = next((s for s in previous_sources if s.get("source") == SOURCE), None)
    row = (db.execute("SELECT * FROM raw_results WHERE source=%s AND actor_run_id=%s AND catalog_id=%s",
                      (SOURCE, ref["run_id"], category)).fetchone() if ref else
           db.execute("""SELECT * FROM raw_results WHERE source=%s AND catalog_id=%s
               AND captured_at > now() - (%s * interval '1 hour') ORDER BY captured_at DESC LIMIT 1""",
                      (SOURCE, category, TTL_HOURS)).fetchone())
    reused = bool(row)
    if ref and not row:
        return [], None, "Captura Sleepmode de la investigación no disponible"
    if not row:
        if deadline and time.monotonic() > deadline - 55:
            return [], None, "Sin tiempo para respaldo de ranking"
        try:
            agent.verify_pricing(ACTOR)
            agent.reserve(db, run_id, CAP)
            run, payload = agent.extract(ACTOR, {"categories": [category], "country": "CL",
                "completeRows": False, "includeSubcategories": False, "reviewsPerProduct": 0},
                CAP, deadline, item_limit=20)
            cost = settled_cost(run, len(payload))
            row = agent.save_raw(db, run_id, category, SOURCE, run["id"], payload,
                                 agent.parse_date(run.get("finishedAt")) or datetime.now(timezone.utc),
                                 cost, scope="ranking de categoría informado por Sleepmode")
            if cost is not None:
                db.execute("""UPDATE research_runs SET reserved_usd=reserved_usd-%s,
                    cost_usd=cost_usd+%s WHERE id=%s""", (CAP, cost, run_id))
        except Exception as exc:
            return [], None, "Respaldo Sleepmode: " + type(exc).__name__
    pending = not reused and row.get("cost_usd") is None
    return normalize(row["payload"], category), {
        "source": SOURCE, "run_id": row["actor_run_id"], "captured_at": str(row["captured_at"]),
        "acquisition": "reutilizada" if reused else "nueva extracción"}, (
            "Costo Sleepmode pendiente de conciliación; reserva retenida" if pending else None)
