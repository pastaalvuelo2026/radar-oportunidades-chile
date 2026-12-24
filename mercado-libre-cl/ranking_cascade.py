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
        if (row.get("categoryId") not in (None, category) or not item or row.get("siteId") != "MLC" or row.get("country") != "CL"
                or row.get("sponsored") is not False or not source_ok
                or type(pos) is not int or not 1 <= pos <= 20
                or url.scheme != "https" or url.hostname != "articulo.mercadolibre.cl"
                or not (url.path == "/" + item or re.match(r"^/MLC-" + item[3:] + r"(?:-|/|$)", url.path))):
            continue
        catalog = mlc(row.get("catalogProductId"))
        if (row.get("catalogProductId") and not catalog or catalog == item
                or any(row.get(k) not in (None, item) for k in ("item_id", "listingId"))
                or any(row.get(k) not in (None, catalog) for k in ("productId", "product_id"))
                or any(row.get(k) is True for k in ("isSponsored", "isAd", "is_ad"))):
            continue
        valid.append({"itemId": item, "productId": catalog, "position": pos,
                      "rankingCategoryId": category, "title": row.get("title"),
                      "ranking_evidence_source": "Sleepmode",
                      "ranking_certainty": "posición informada por el actor"})
    positions = Counter(r["position"] for r in valid)
    items = Counter(r["itemId"] for r in valid)
    return [r for r in valid if positions[r["position"]] == 1 and items[r["itemId"]] == 1]


def primary_position(rows, category, subject_type, subject):
    """Solo una posición explícita de la categoría Chile, sin publicidad identificada."""
    if subject_type not in ("catalog", "listing") or not mlc(subject) or not mlc(category):
        return None
    positions = set()
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        pos = row.get("position")
        site_ok = (row.get("country") == "CL" or row.get("site") == "MLC")
        category_id = row.get("rankingCategoryId") or row.get("input")
        if (not site_ok or category_id != category or row.get("country") not in (None, "CL")
                or row.get("site") not in (None, "MLC") or row.get("source") not in (None, "best_sellers")
                or any(row.get(k) is True for k in ("sponsored", "isAd", "is_ad", "isSponsored"))
                or type(pos) is not int or not 1 <= pos <= 20):
            continue
        identity = row.get("productId") if subject_type == "catalog" else row.get("itemId")
        if identity == subject:
            positions.add(pos)
    return next(iter(positions)) if len(positions) == 1 else None


def primary_available(rows, category):
    return any(primary_position(rows, category, kind, row.get(field)) is not None
               for row in rows or [] if isinstance(row, dict)
               for kind, field in (("catalog", "productId"), ("listing", "itemId")))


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
    if not isinstance(counts, dict) or not isinstance(usage, dict) or type(cost) not in (int, float) or cost <= 0 or not counts:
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
            agent.reserve(db, run_id, CAP, SOURCE + ":" + category)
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


def omkar_position(rows, category, subject_type, subject):
    """Omkar solo aporta ranking si declara fuente, sitio, categoría e identidad."""
    if subject_type not in ("catalog", "listing") or not mlc(subject):
        return None
    positions = set()
    for row in rows or []:
        if (not isinstance(row, dict) or row.get("source") != "best_sellers"
                or row.get("site") != "MLC" or row.get("input") != category
                or any(row.get(k) is True for k in ("sponsored", "isAd", "is_ad", "isSponsored"))):
            continue
        identity = (row.get("product_id") or row.get("productId")) if subject_type == "catalog" else row.get("id")
        pos = row.get("position")
        if identity == subject and type(pos) is int and 1 <= pos <= 20:
            positions.add(pos)
    return next(iter(positions)) if len(positions) == 1 else None


def product_capture(db, run_id, category, catalog, deadline=None):
    """Ranking compartido de categoría para un catálogo. Se habilita mediante la bandera."""
    import agent
    if not mlc(category) or not mlc(catalog):
        return [], [], ["Ranking: identidad insuficiente"]
    refs, issues = [], []
    raw = agent.cached(db, category, "category_ranking")
    if not raw:
        legacy = agent.cached(db, catalog, "ranking")
        if legacy and primary_position(legacy["payload"], category, "catalog", catalog) is not None:
            raw = legacy
    reused = bool(raw)
    if not raw:
        if deadline and time.monotonic() > deadline - 55:
            return [], [], ["Ranking: tiempo insuficiente"]
        try:
            actor, cap, _ = agent.ACTORS["category_ranking"]
            agent.verify_pricing(actor)
            agent.reserve(db, run_id, cap, "category_ranking:" + category)
            run, payload = agent.extract(actor, {"country": "CL", "mode": "best-sellers",
                "categoryIds": [category], "maxItems": 20}, cap, deadline)
            cost = agent.confirmed_cost(run, len(payload))
            raw = agent.save_raw(db, run_id, category, "category_ranking", run["id"], payload,
                agent.parse_date(run.get("finishedAt")) or datetime.now(timezone.utc), cost)
            if cost is not None:
                db.execute("""UPDATE research_runs SET reserved_usd=reserved_usd-%s,
                    cost_usd=cost_usd+%s WHERE id=%s""", (cap, cost, run_id))
            else:
                issues.append("Ranking: costo pendiente, reserva retenida")
        except Exception as exc:
            issues.append("Ranking principal: " + type(exc).__name__)
    if raw:
        refs.append({"source": raw["source"], "run_id": raw["actor_run_id"],
                     "captured_at": str(raw["captured_at"]),
                     "acquisition": "reutilizada" if reused else "nueva extracción"})
        position = primary_position(raw["payload"], category, "catalog", catalog)
        if position is not None:
            return [{"productId": catalog, "position": position, "rankingCategoryId": category}], refs, issues
    rows, ref, issue = capture(db, run_id, category, deadline)
    if ref:
        refs.append(ref)
    if issue:
        issues.append(issue)
    position = position_for(rows, "catalog", catalog)
    if position is not None:
        return [{"productId": catalog, "position": position, "rankingCategoryId": category,
                 "ranking_evidence_source": "Sleepmode"}], refs, issues
    from category_agent import listing_ranking_backup
    rows, ref, issue = listing_ranking_backup(db, run_id, category, deadline)
    if ref:
        refs.append(ref)
    if issue:
        issues.append(issue)
    position = omkar_position(rows, category, "catalog", catalog)
    if position is not None:
        return [{"productId": catalog, "position": position, "rankingCategoryId": category,
                 "ranking_evidence_source": "Omkar"}], refs, issues
    issues.append("Sin posición verificable del catálogo en la categoría")
    return [], refs, issues
