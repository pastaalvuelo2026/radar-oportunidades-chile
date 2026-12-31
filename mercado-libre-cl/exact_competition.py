"""Vendedores por catálogo o GTIN. Lectura histórica separada de la adquisición."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import median
import os
import re
import time

from analysis_product import parse_date
from selection_audit import mlc

# Proyección acotada a identificadores y campos comerciales. Una consulta por lote.
SQL = """
SELECT r.captured_at, r.source, r.actor_run_id,
    x->>'id' id, x->>'itemId' "itemId", x->>'item_id' item_id,
    x->>'site' site, x->>'site_id' site_id, x->>'siteId' "siteId",
    x->>'catalogProductId' "catalogProductId", x->'offersOnPage' "offersOnPage",
    x->>'input' AS input, x->>'country' country, x->'isBuyBoxWinner' as winner, x->>'product_id' product_id,
    x->>'productId' "productId", x->>'catalog_product_id' catalog_product_id,
    x->>'seller_id' seller_id, x->>'sellerId' "sellerId",
    left(coalesce(x->>'seller_name',x->>'sellerName'),100) seller_name,
    x->'price' price, x->>'currency' currency, coalesce(nullif(x->'has_stock','null'::jsonb),x->'available') has_stock,
    x->>'status' status, coalesce(nullif(x->'is_fulfillment','null'::jsonb),x->'fullShipping') is_fulfillment, x->'offers' offers,
    x->>'gtin' gtin, x->>'ean' ean, x->>'upc' upc,
    jsonb_path_query_array(x, '$.attributes[*] ? (@.id == "GTIN" || @.id == "EAN" || @.id == "UPC").value_name') codes
FROM raw_results r CROSS JOIN LATERAL jsonb_array_elements(
  CASE WHEN jsonb_typeof(r.payload)='array' THEN r.payload ELSE '[]'::jsonb END) x
WHERE r.source IN ('products','competition','category_sample','market_search','market_details','listing_product','catalog_offers')
  AND r.captured_at > %s::timestamptz AND r.captured_at <= %s::timestamptz
ORDER BY r.captured_at DESC, r.id
"""


def _gtin(value):
    """GTIN-8/12/13/14 con dígito verificador, normalizado a 14 posiciones."""
    s = str(value or "").strip()
    if len(s) not in (8, 12, 13, 14) or not re.fullmatch("[0-9]+", s) or len(set(s)) == 1:
        return None
    if sum(int(v) * (1 if i % 2 == 0 else 3) for i, v in enumerate(reversed(s))) % 10:
        return None
    return s.zfill(14)


def _ids(row, keys):
    return {mlc(row[k]) for k in keys if row.get(k) not in (None, "")}


def _index(rows, end, days=7):
    groups = defaultdict(list)
    start = end - timedelta(days=days)
    # Mantener la oferta principal y las alternativas con sus propios vendedores.
    def add(x, meta, parent=None):
        if not isinstance(x, dict) or any(x.get(k) not in (None, "", "MLC") for k in ("site", "site_id", "siteId")):
            return
        if meta["source"] == "catalog_offers" and x.get("country") not in (None,"CL"):
            return
        ids = _ids(x, ("id", "item_id", "itemId"))
        cats = _ids(x, ("product_id", "productId", "catalog_product_id", "catalogProductId"))
        if len(ids) != 1 or None in ids or None in cats or len(cats) > 1:
            return
        if parent and cats and parent not in cats:
            return
        cat = next(iter(cats), parent)
        lid = next(iter(ids))
        groups[lid].append((cat, x, meta))
        # El ganador puede ser otra publicación. Solo vincular la solicitada
        # si el actor informa explícitamente su URL de entrada y su catálogo.
        if cat and meta["source"] == "catalog_offers" and not parent:
            match = re.fullmatch(r"https://articulo[.]mercadolibre[.]cl/MLC-(\d+)(?:-.*)?", str(x.get("input")))
            if match and "MLC"+match[1] != lid:
                groups["MLC"+match[1]].append((cat, {"link_only": True}, meta))
        if cat and not parent and isinstance(x.get("offers"), list):
            for offer in x["offers"]:
                add(offer, meta, cat)

    for row in rows:
        ts = parse_date(row.get("captured_at"))
        if ts and start < ts <= end:
            add(row, dict(captured_at=ts.isoformat(), source=row["source"], run_id=row["actor_run_id"]))
    return groups


def _codes(group):
    codes = set()
    for _, row, _ in group:
        for v in [row.get(k) for k in ("gtin", "ean", "upc")] + (row.get("codes") or []):
            if code := _gtin(v):
                codes.add(code)
    return codes


def _sellers(group):
    return {str(x[k]) for _, x, _ in group for k in ("seller_id", "sellerId")
            if re.fullmatch("[1-9][0-9]*", str(x.get(k)))}


def measure(key, rows, reference, linked=None, listing=None):
    end = parse_date(reference)
    groups = _index(rows, end)
    standalone = key.startswith("listing:")
    ref = mlc(key[8:] if standalone else listing)
    base = groups.get(ref, [])
    cats = {c for c, _, _ in base if c}
    if standalone and mlc(linked):
        cats.add(mlc(linked))
    cat = (next(iter(cats)) if len(cats) == 1 else None) if standalone else mlc(key)
    if cat:
        seeds = [entry for g in groups.values() for entry in g if entry[0] == cat]
    else:
        seeds = base if not cats else []
    page = next(((x["offersOnPage"],m) for c,x,m in sorted(seeds, key=lambda v:v[2]["captured_at"], reverse=True)
                 if c and c == cat and m["source"] == "catalog_offers"
                 and type(x.get("offersOnPage")) is int and x["offersOnPage"] > 0), (None,None))
    codes = _codes(seeds)
    gtin = next(iter(codes)) if len(codes) == 1 else None
    ref_ids = _sellers(base) if (not cat or cats == {cat}) else set()
    owner = next(iter(ref_ids)) if len(ref_ids) == 1 else None
    sellers, catalog_sellers, barcode_sellers = set(), set(), set()
    offers, missing, conflicts, prices = [], [], 0, []
    for lid, group in groups.items():
        if all(x.get("link_only") for _,x,_ in group):
            continue
        products = {c for c, _, _ in group if c}
        in_catalog = bool(cat and (cat in products or (standalone and lid == ref and cat == linked)))
        barcodes = _codes(group)
        same_code = bool(gtin and barcodes == {gtin})
        if not in_catalog and not same_code:
            continue
        if len(products) > 1 or (in_catalog and products and cat not in products):
            conflicts += 1
            continue
        ids = _sellers(group)
        if len(ids) > 1:
            conflicts += 1
            continue
        stock = next((x["has_stock"] for _, x, _ in group if type(x.get("has_stock")) is bool), None)
        status = next((x["status"] for _, x, _ in group if x.get("status")), None)
        if stock is False or status in ("paused", "closed", "inactive", "deleted"):
            continue
        sid = next(iter(ids), None)
        if sid:
            sellers.add(sid)
            if in_catalog:
                catalog_sellers.add(sid)
            if same_code:
                barcode_sellers.add(sid)
        else:
            missing.append(lid)
        price, price_source = next(((x["price"], m) for _, x, m in group if x.get("currency") == "CLP"
                      and type(x.get("price")) in (int,float) and x["price"] > 0), (None, None))
        if price:
            prices.append(price)
        name = next((x["seller_name"] for _, x, _ in group if x.get("seller_name") and sid
                     and sid in _sellers([(None,x,None)])), None)
        full = next((x["is_fulfillment"] for _, x, _ in group
                     if type(x.get("is_fulfillment")) is bool), None)
        evidence = next((m for _, x, m in group if _sellers([(None,x,m)])), group[0][2])
        winner = next((x["winner"] for _, x, m in group
                       if m["source"] == "catalog_offers" and type(x.get("winner")) is bool), None)
        offers.append(dict(listing=lid, seller=sid, name=name, price=price, full=full,
                           winner=winner, price_source=price_source if price_source != evidence else None,
                           match="catálogo" if in_catalog else "GTIN", stock=stock, **evidence))

    offers.sort(key=lambda x: (x["price"] or float("inf"), x["listing"]))
    identified = len(offers) - len(missing)
    return dict(page_offers=page[0], page_source=page[1], method="exact-v1", reference_at=end.isoformat(), catalog=cat, gtin=gtin,
                missing_identity=not cat and not gtin, reference_seller=owner,
                unique_sellers=len(sellers) or None, catalog_sellers=len(catalog_sellers) or None,
                additional_gtin_sellers=len(barcode_sellers - catalog_sellers) if gtin and barcode_sellers else None,
                other_sellers=len(sellers - {owner}) if owner in sellers else None,
                publications=len(offers), identified=identified, missing_ids=sorted(missing),
                coverage_pct=round(100*identified/len(offers),1) if offers else None, conflicts=conflicts,
                min_clp=min(prices) if prices else None, median_clp=median(prices) if prices else None,
                max_clp=max(prices) if prices else None, offers=offers,
                scope="Vendedores observados en los 7 días al corte. Cobertura total y stock actual sin verificar.")


def attach(db, items, *, summary=False):
    pending = [p for p in items if not p.get("exact_competition") and parse_date(p.get("date"))]
    if pending:
        dates = [parse_date(p["date"]) for p in pending]
        rows = db.execute(SQL, (min(dates)-timedelta(days=7),max(dates))).fetchall()
        for p in pending:
            p["exact_competition"] = measure(p["subject_key"],rows,p["date"],
                                             p.get("linked_catalog_id"),p.get("listing"))
    for p in items:
        stats = p.get("exact_competition")
        if not stats:
            continue
        n = stats.get("unique_sellers")
        p["signals"] = dict(p.get("signals") or {}) if isinstance(p.get("signals"),dict) else {}
        p["signals"]["competencia"] = dict(color="amarillo" if n else "gris", confidence="baja",
            evidence=f"{n} vendedores identificados en la muestra" if n else "Sin conteo verificable")
        p["sellers_observed"] = n or "no sé"
        p["competition"] = "muestra observada" if n else "no evaluable"
        if summary:
            p["exact_competition"] = {k:v for k,v in stats.items() if k not in ("offers","missing_ids")}


def _previous_sellers(db, stats):
    # El historial aporta candidatos. Solo una oferta observada en la ventana los suma.
    end = parse_date(stats["reference_at"]) - timedelta(days=7)
    older = db.execute(SQL, (end-timedelta(days=23), end)).fetchall()
    groups = _index(older, end, days=23)
    seen = {o["seller"] for o in stats["offers"] if o["seller"]}
    candidates = []
    for group in groups.values():
        if {c for c, _, _ in group if c} != {stats["catalog"]}:
            continue
        ids = _sellers(group)
        if len(ids) == 1 and not seen.intersection(ids):
            candidates.extend(ids)
            seen.update(ids)
        if len(candidates) >= 20:
            break
    return sorted(candidates)


def enrich(db, run_id, key, result, refs, deadline, *, now=None, acquire=True):
    """Solo en investigaciones explícitas. Reutiliza el actor, las reservas y los límites del radar."""
    from market_context import get_capture, key_for
    def read():
        end = parse_date(now) if now else datetime.now(timezone.utc)
        rows = db.execute(SQL, (end-timedelta(days=7),end)).fetchall()
        stats = measure(key, rows, end, result.get("linked_catalog_id"),result.get("listing"))
        result["exact_competition"] = stats
        return stats
    stats = read()
    if not acquire or not os.getenv("APIFY_TOKEN"):
        return
    if deadline and time.monotonic() > deadline-40:
        stats["limitation"] = "Faltó tiempo para consultar las ofertas sin vendedor."
        return
    target = stats["catalog"] or key
    if target.startswith("listing:"):
        url = "https://articulo.mercadolibre.cl/MLC-" + target.removeprefix("listing:MLC")
    else:
        url = "https://www.mercadolibre.cl/p/" + target
    warnings = []
    try:
        raw, reused = get_capture(db, run_id, target, "catalog_offers",
            {"mode":"offers", "country":"CL", "productUrls":[url], "maxItems":20,
             "includeDetails":False, "monitorMode":False}, deadline)
        refs.append(dict(source="catalog_offers", run_id=raw["actor_run_id"], captured_at=str(raw["captured_at"]),
                         acquisition="reutilizada" if reused else "nueva extracción"))
        if raw.get("payload"):
            stats = read()
        else:
            warnings.append("El actor no devolvió ofertas verificables.")
    except Exception as exc:
        warnings.append("Ofertas de catálogo pendientes (" + type(exc).__name__ + ").")
    if (stats["catalog"] and (stats["page_offers"] or 0) > (stats["catalog_sellers"] or 0)
            and (not deadline or time.monotonic() < deadline-40)):
        try:
            prior = _previous_sellers(db, stats)
            if prior:
                catalog = stats["catalog"]
                check_key = key_for("offers:CL:" + catalog + ":" + ",".join(prior))
                check, reused = get_capture(db, run_id, check_key, "catalog_offers",
                    {"mode":"offers", "country":"CL", "productUrls":["https://www.mercadolibre.cl/p/"+catalog],
                     "sellerUrls":prior, "checkEverySeller":True, "maxItems":len(prior), "monitorMode":False}, deadline)
                refs.append(dict(source="catalog_offers", run_id=check["actor_run_id"],
                                 captured_at=str(check["captured_at"]), requested_sellers=len(prior),
                                 acquisition="reutilizada" if reused else "nueva extracción"))
                if check.get("payload"):
                    stats = read()
                else:
                    warnings.append("La consulta de vendedores anteriores no confirmó ofertas adicionales.")
        except Exception as exc:
            warnings.append("Revisión de vendedores anteriores pendiente (" + type(exc).__name__ + ").")
    if warnings:
        stats["limitation"] = " ".join(warnings)
    missing = stats["missing_ids"][:20]
    if not missing or (deadline and time.monotonic() > deadline-40):
        return
    try:
        raw, reused = get_capture(db, run_id, key_for("details:CL:" + ",".join(missing)), "market_details",
            {"productUrls":["https://articulo.mercadolibre.cl/MLC-" + lid[3:] for lid in missing],
             "site":"MLC", "maxResults":len(missing), "includeDetails":True}, deadline)
    except Exception as exc:
        stats["limitation"] = " ".join(warnings + ["Detalle de vendedores pendiente (" + type(exc).__name__ + ")."])
        return
    refs.append(dict(source="market_details", run_id=raw["actor_run_id"], captured_at=str(raw["captured_at"]),
                     acquisition="reutilizada" if reused else "nueva extracción"))
    refreshed = read()
    if warnings:
        refreshed["limitation"] = " ".join(warnings)
