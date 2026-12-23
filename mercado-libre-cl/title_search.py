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
        price = row.get("price")
        found.setdefault(listing, dict(id=listing, title=title[:200],
            price=price if row.get("currency") == "CLP" and type(price) in (float, int) and price > 0 else None,
            url="https://articulo.mercadolibre.cl/MLC-" + listing[3:]))
    return list(found.values())[:20]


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
