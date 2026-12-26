"""Búsqueda explícita. Una coincidencia es una opción, nunca un finalista automático."""
import hashlib
import os
import re
import time
import unicodedata
import uuid
from datetime import datetime, timezone

from selection_audit import sponsored


def tokens(value):
    value = unicodedata.normalize("NFKD", value.lower()).encode("ascii", "ignore").decode()
    return re.findall(r"[a-z]+|[0-9]+", value)


def options(query, payload):
    needed = set(tokens(query))
    found = {}
    links = {}
    for row in payload:
        if not isinstance(row, dict) or sponsored(row):
            continue
        listing = row.get("id") or row.get("itemId")
        title = row.get("title")
        if not isinstance(listing, str) or not re.fullmatch(r"MLC[0-9]{1,15}", listing):
            continue
        if row.get("itemId", listing) != listing or row.get("site_id", "MLC") != "MLC" or row.get("site", "MLC") != "MLC":
            continue
        if not isinstance(title, str) or not needed or not needed.issubset(tokens(title)):
            continue
        for field in ("product_id", "productId", "catalog_product_id", "catalogProductId"):
            value = row.get(field)
            if value not in (None, ""):
                links.setdefault(listing, set()).add(str(value).upper())
        price = row.get("price")
        found.setdefault(listing, dict(id=listing, title=title[:200],
            price=price if row.get("currency") == "CLP" and type(price) in (float, int) and price > 0 else None,
            url="https://articulo.mercadolibre.cl/MLC-" + listing[3:]))
    catalogs, singles = {}, []
    for listing, item in found.items():
        candidates = links.get(listing, set())
        catalog = next(iter(candidates)) if len(candidates) == 1 else None
        if catalog and catalog != listing and re.fullmatch(r"MLC[0-9]{1,15}", catalog):
            group = catalogs.setdefault(catalog, dict(item, catalog_id=catalog,
                listing_ids=[], listing_url=item["url"], url="https://www.mercadolibre.cl/p/" + catalog))
            group["listing_ids"].append(listing)
        else:
            singles.append(item)
    return [*catalogs.values(), *singles][:50]


def saved_options(db, run_id):
    """Revisar una muestra sin reiniciar el actor ni alterar el historial."""
    from urllib.parse import urlsplit, unquote
    row = db.execute("""SELECT q.url,r.payload,r.captured_at FROM raw_results r
        JOIN research_runs q ON q.id=r.research_id
        WHERE q.id=%s AND q.details->>'kind'='category' AND q.catalog_id LIKE 'url:%%'
        AND r.source='category_sample' ORDER BY r.captured_at DESC LIMIT 1""",
        (uuid.UUID(str(run_id)),)).fetchone()
    if not row:
        return {"error": "No hay muestra guardada para esta consulta."}
    name = unquote(urlsplit(row["url"]).path.strip("/").split("/")[-1]).replace("-", " ")
    return {"options": options(name, row["payload"]), "cached": True, "cost": 0,
            "captured_at": row["captured_at"], "name": name}


def search(db, name):
    import agent
    from market_context import get_capture
    if not isinstance(name, str) or not 3 <= len(name.strip()) <= 140 or not tokens(name):
        raise ValueError("título inválido")
    query = " ".join(name.split())
    key = "title:" + hashlib.sha256(query.casefold().encode()).hexdigest()
    raw = agent.cached(db, key, "market_search")
    cached = True
    if not raw:
        if not os.getenv("APIFY_TOKEN") or agent.ACTORS["market_search"][1] > .25:
            raise ValueError("fuente no disponible")
        ident = uuid.uuid5(uuid.NAMESPACE_URL, key + str(datetime.now(timezone.utc).date()))
        new = db.execute("""INSERT INTO research_runs(id,catalog_id,url,status,details)
            VALUES (%s,%s,%s,'running','{"kind":"title_search"}'::jsonb)
            ON CONFLICT (id) DO NOTHING RETURNING id""", (ident, key, key)).fetchone()
        if not new:
            return {"error": "Consulta ya iniciada hoy. Vuelve a consultar la caché en unos minutos o pega el enlace."}
        try:
            raw, cached = get_capture(db, ident, key, "market_search",
                {"searchQueries": [query], "site": "MLC", "maxResults": 20, "includeDetails": False},
                time.monotonic() + 70)
        except Exception:
            db.execute("UPDATE research_runs SET status='partial',finished_at=now() WHERE id=%s", (ident,))
            return {"error": "No se pudo confirmar la búsqueda. Se conserva la reserva si existe. Usa el enlace directo."}
        db.execute("UPDATE research_runs SET status='complete',finished_at=now() WHERE id=%s", (ident,))
    return {"options": options(query, raw["payload"]), "cached": cached,
            "cost": 0 if cached else raw.get("cost_usd"), "captured_at": raw["captured_at"]}
