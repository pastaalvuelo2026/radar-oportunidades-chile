"""Auditoría de la muestra y selección propuesta. Sin red ni persistencia propia."""
import re

import selection_policy as policy

VERSION = "ranking-ventas-resenas-v3"


def mlc(value):
    return value.upper() if isinstance(value, str) and re.fullmatch(r"MLC\d+", value, re.I) else None


def identity(row):
    catalog = mlc(row.get("productId") or row.get("product_id"))
    listing = mlc(row.get("itemId") or row.get("id"))
    if catalog:
        return {"subject_type": "catalog", "subject_id": catalog, "catalog_id": catalog, "listing_id": listing}
    if listing:
        return {"subject_type": "listing", "subject_id": listing, "catalog_id": None, "listing_id": listing}
    return None


def sponsored(row):
    return any(row.get(k) is True for k in ("isAd", "is_ad", "sponsored", "isSponsored"))


def audit(sample, selected, version):
    """Describe la selección efectivamente realizada; no reconstruye motivos históricos."""
    chosen = {e["catalog"]: e for e in selected}
    seen = set()
    rows = []
    for row in sample:
        if not isinstance(row, dict):
            continue
        ident = identity(row)
        listing = ident and ident["listing_id"]
        catalog = ident and ident["catalog_id"]
        duplicate = bool(listing and listing in seen)
        if listing:
            seen.add(listing)
        if sponsored(row):
            reason, selected_now = "publicación patrocinada", False
        elif duplicate:
            reason, selected_now = "publicación duplicada en la muestra", False
        elif not ident:
            reason, selected_now = "identidad insuficiente", False
        elif not catalog:
            reason, selected_now = "catálogo no identificado", False
        elif catalog in chosen:
            reason, selected_now = chosen[catalog].get("selection_reason", "selección conservada"), True
        else:
            reason, selected_now = "fuera del cupo o de menor prioridad", False
        rows.append({"identity": ident, "title": row.get("title"), "url": row.get("link"),
                     "image": row.get("image"), "seller_id": row.get("seller_id") or row.get("sellerId"),
                     "variant_id": row.get("variation_id"), "price": row.get("price"),
                     "currency": row.get("currency"), "rating": row.get("rating"),
                     "review_count": row.get("reviews_count"), "sales_evidence": policy.sample_counter(row),
                     "listing_position": row.get("position"), "source": row.get("source"),
                     "scraped_at": row.get("scraped_at"), "sponsored": sponsored(row),
                     "selected": selected_now, "reason": reason})
    return {"selector_version": version, "rows": rows, "observed": len(rows),
            "with_catalog": sum(bool(r["identity"] and r["identity"]["catalog_id"]) for r in rows),
            "without_catalog": sum(bool(r["identity"] and not r["identity"]["catalog_id"]) for r in rows),
            "selected_subjects": len(chosen)}


def preview_selection(ranking, sample, limit=5):
    """V3 en memoria. Las claves tipadas nunca se usan como catalog_id en Neon."""
    entries = {}
    for source, rows in (("ranking", ranking), ("sample", sample)):
        for row in rows:
            if not isinstance(row, dict) or sponsored(row):
                continue
            ident = identity(row)
            if not ident or (source == "ranking" and not ident["catalog_id"]):
                continue
            key = (ident["subject_type"], ident["subject_id"])
            entry = entries.setdefault(key, {**ident, "catalog": ":".join(key), "ranking_position": None,
                "listing_position": None, "reviews_count": None, "rating": None})
            pos = row.get("position")
            if type(pos) is int and pos > 0:
                field = "ranking_position" if source == "ranking" else "listing_position"
                entry[field] = min(entry[field] or pos, pos)
            for field in ("reviews_count", "rating"):
                value = row.get(field)
                if type(value) in (int, float):
                    entry[field] = max(entry[field], value) if entry[field] is not None else value
            if source == "sample":
                policy.attach_sample_evidence(entry, dict(row, id=ident["listing_id"]))
    def priority(e):
        return (e["ranking_position"] or float("inf"), -(e["reviews_count"] if e["reviews_count"] is not None else -1),
                -(e["rating"] if e["rating"] is not None else -1), e["listing_position"] or float("inf"), e["catalog"])
    return policy.select(entries.values(), priority, limit)
