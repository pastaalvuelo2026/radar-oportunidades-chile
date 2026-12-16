"""Actividad de reseñas escritas en MLC por publicación y días completos de Chile."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

CHILE = ZoneInfo("America/Santiago")


def local_day(value):
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("Fecha de reseña sin huso horario")
    return stamp.astimezone(CHILE).date()


def windows(records, sku, product, cutoff):
    """Cuenta solo IDs únicos con texto, origen chileno y publicación explícita."""
    rows = [row for row in records if row.get("product_id") == product
            and row.get("site") == "MLC"]
    summaries = [r for r in rows if r.get("record_type") == "product"]
    if len(summaries) != 1 or summaries[0].get("status") != "ok":
        return []
    summary = summaries[0]
    end = local_day(summary["scraped_at"])
    reviews = {}
    missing = False
    for row in rows:
        if row.get("record_type") != "review":
            continue
        if not (row.get("review_id") and row.get("date") and row.get("has_text")
                and (row.get("text") or "").strip() and row.get("review_site")
                and row.get("review_item_id")):
            missing = True
            continue
        try:
            day = local_day(row["date"])
        except (TypeError, ValueError, AttributeError):
            missing = True
            continue
        reviews[str(row["review_id"])] = (day, row)
    if not reviews:
        return []
    full = (not missing and summary.get("rows_delivered") == len(reviews)
            and summary.get("verdict") in {"DATE_LIMIT", "COMPLETE"})
    result = []
    for offset in (0, 30):
        stop = end - timedelta(days=offset)
        start = stop - timedelta(days=30)
        period = [r for day, r in reviews.values() if start <= day < stop
                  and r["review_site"] == "MLC"]
        same = [r for r in period if r["review_item_id"] == sku]
        result.append(dict(observed=end.isoformat(), start=start.isoformat(), end=(stop-timedelta(days=1)).isoformat(),
                           count=len(same), other=len(period)-len(same),
                           five=sum(r.get("rating") == 5 for r in same),
                           limited=not full or cutoff > start.isoformat(),
                           verdict=summary["verdict"], sample=len(reviews)))
    return result


def evidence(records, details, job_id, cutoff):
    for sku, detail in details.items():
        product = detail.get("productId") or detail.get("userProductId")
        if not product or not cutoff:
            continue
        for i, w in enumerate(windows(records, sku, product, cutoff)):
            scope = ("Muestra parcial. Mínimo observado" if w["limited"]
                     else "El actor alcanzó el límite de fecha o agotó la lista")
            label = "Reseñas de la publicación · " + ("30 días previos" if i else "últimos 30 días")
            yield [f"{job_id}-{sku}-r{i}", "Mer-" + sku, job_id,
                   w["observed"],
                   "Mercado Libre", "CL", label,
                   f'{w["verdict"]} · {w["five"]} con 5 estrellas',
                   w["count"] if w["count"] or not w["limited"] else "no sé", "reseñas con texto", w["start"] + " a " + w["end"],
                   w["sample"], detail["url"],
                   f'{scope}. {w["other"]} de otras publicaciones MLC en el período. '
                   'IDs únicos por publicación y fecha de reseña en Santiago. La fecha de compra se desconoce.']
