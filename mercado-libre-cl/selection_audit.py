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
        elif not catalog and listing and listing_key(listing) in chosen:
            reason, selected_now = chosen[listing_key(listing)].get("selection_reason", "selección conservada"), True
        elif version == policy.EVIDENCE_VERSION and (not catalog or catalog not in chosen):
            eligible = policy.eligibility({"sales_evidence": policy.sample_counter(row),
                                          "reviews_count": row.get("reviews_count") or row.get("reviewsCount")})
            reason = ("fuera del cupo o de menor prioridad" if eligible else
                      "evidencia insuficiente: descubierto, no finalista")
            selected_now = False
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


def preview_selection(ranking, sample, limit=5, version=VERSION):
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
                if value is None and field == "reviews_count":
                    value = row.get("reviewsCount")
                if type(value) in (int, float):
                    entry[field] = max(entry[field], value) if entry[field] is not None else value
            if source == "sample":
                policy.attach_sample_evidence(entry, dict(row, id=ident["listing_id"]))
    def priority(e):
        return (e["ranking_position"] or float("inf"), -(e["reviews_count"] if e["reviews_count"] is not None else -1),
                -(e["rating"] if e["rating"] is not None else -1), e["listing_position"] or float("inf"), e["catalog"])
    return (policy.select_evidence(entries.values(), priority, limit) if version == policy.EVIDENCE_VERSION
            else policy.select(entries.values(), priority, limit))


def listing_key(listing_id):
    listing = mlc(listing_id)
    if not listing:
        raise ValueError("publicación inválida")
    return "listing:" + listing


def category_entries(ranking, sample, pinned=None, version=VERSION):
    """Adaptador V3 para el flujo de categoría. Las claves listing: son internas."""
    selected = preview_selection(ranking, sample, limit=100 if pinned is not None else 5,
                                 version=VERSION if pinned is not None else version)
    entries = {}
    for e in selected:
        key = e["catalog_id"] or listing_key(e["listing_id"])
        rows = [r for r in ranking + sample if isinstance(r, dict) and identity(r)
                and identity(r)["subject_type"] == e["subject_type"]
                and identity(r)["subject_id"] == e["subject_id"] and not sponsored(r)]
        entries[key] = dict(e, catalog=key, rows=rows, search_position=None)
    if pinned is None:
        return list(entries.values())
    # Recuperar exactamente el plan guardado, incluso si cambió la muestra.
    out = []
    for note in pinned[:5]:
        key = note["catalog"]
        e = entries.get(key)
        if not e:
            listing = key.startswith("listing:")
            ident = key.removeprefix("listing:")
            if not mlc(ident):
                raise ValueError("identidad guardada inválida")
            e = {"catalog": key, "subject_type": "listing" if listing else "catalog",
                 "subject_id": ident, "catalog_id": None if listing else ident,
                 "listing_id": ident if listing else None, "rows": [], "ranking_position": None,
                 "listing_position": None, "search_position": None, "rating": None, "reviews_count": None}
        e["selection_reason"] = note.get("reason", "selección conservada")
        e["sales_evidence"] = note.get("sales_evidence")
        out.append(e)
    return out


def selection_note(entry):
    return dict(policy.selection_note(entry), subject_type=entry["subject_type"],
                subject_id=entry["subject_id"], catalog_id=entry["catalog_id"], listing_id=entry["listing_id"])


def listing_analysis(entry, source):
    """Ficha parcial de una publicación observada. No hereda reseñas del catálogo."""
    from datetime import datetime, timezone
    from analysis_product import UNKNOWN, analyze
    listing = entry["listing_id"]
    if not listing or entry.get("catalog_id"):
        raise ValueError("se requiere publicación sin catálogo identificado")
    row = next((r for r in entry.get("rows", []) if listing in (mlc(r.get("itemId")), mlc(r.get("id")))), None)
    if not row:
        raise ValueError("publicación sin evidencia original")
    # El motor existente calcula los indicadores desconocidos sin introducir reseñas.
    result = analyze(None, [], [], [], [], now=datetime.now(timezone.utc))
    price = row.get("price")
    if isinstance(price, (int, float)) and not isinstance(price, bool) and price > 0 and row.get("currency") == "CLP":
        result["price_median_clp"] = price
    counter = policy.sample_counter(row)
    result.update(subject_type="listing", subject_id=listing, catalog=None, listing=listing,
                  title=row.get("title") or UNKNOWN, listing_url=row.get("link"),
                  sold_text=counter["text"] if counter else UNKNOWN,
                  sold_scope=counter["scope"] if counter else UNKNOWN,
                  sold_source=counter["field"] if counter else UNKNOWN,
                  seller_id=row.get("seller_id") or UNKNOWN,
                  listing_position=row.get("position") or UNKNOWN,
                  selection_evidence={"selector_version": VERSION, "reason": entry.get("selection_reason"),
                                      "sales_evidence": counter, "source": source},
                  reason="Ficha parcial de publicación. Reseñas de publicación no verificadas.")
    return result
