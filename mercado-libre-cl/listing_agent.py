"""Investigación parcial de publicación usando una captura de categoría ya almacenada."""
import json
import os
import re
import uuid
from urllib.parse import urlparse

from selection_audit import identity, listing_analysis, listing_key


def listing_from_url(url):
    p = urlparse(url)
    if p.scheme != "https" or p.hostname not in {"articulo.mercadolibre.cl", "www.mercadolibre.cl"}:
        return None
    if p.path.startswith("/p/"):
        return None
    match = re.search(r"(?:^|/|_)(MLC)-?(\d{1,15})(?:[-_/]|$)", p.path, re.I)
    return "MLC" + match.group(2) if match else None


def find_capture(db, listing, cutoff=None):
    return db.execute("""SELECT payload,actor_run_id,captured_at FROM raw_results
        WHERE source='category_sample' AND captured_at > coalesce(%s::timestamptz, now()-interval '7 days')
          AND EXISTS (SELECT 1 FROM jsonb_array_elements(payload) x WHERE x->>'id'=%s)
        ORDER BY captured_at DESC LIMIT 1""", (cutoff, listing)).fetchone()


def run_listing(url):
    from agent import connect, sheet_rows, publish
    listing = listing_from_url(url)
    if not listing or os.getenv("FEATURE_LISTING_ANALYSIS", "false").lower() != "true":
        raise ValueError("análisis de publicación deshabilitado o URL inválida")
    with connect() as db:
        # Solo capturas existentes. Nunca ejecutar actores por una lectura de evidencia.
        capture = find_capture(db, listing)
        if not capture:
            raise ValueError("No hay captura vigente de esta publicación; requiere extracción verificable")
        row = next((r for r in capture["payload"] if isinstance(r, dict) and r.get("id") == listing), None)
        ident = identity(row) if row else None
        if not ident or ident["catalog_id"] or row.get("is_ad") is True:
            raise ValueError("La captura requiere identidad de publicación sin catálogo y sin publicidad")
        key = listing_key(listing)
        run_id = uuid.uuid5(uuid.NAMESPACE_URL, "mercado-libre-cl:listing:" + listing + ":" + capture["actor_run_id"])
        source = {"source": "category_sample", "run_id": capture["actor_run_id"],
                  "captured_at": str(capture["captured_at"]), "acquisition": "reutilizada"}
        result = listing_analysis({**ident, "rows": [row]}, source)
        issues = ["Ficha parcial basada en muestra; reseñas de publicación no verificadas"]
        details = {"kind": "listing", "subject_type": "listing", "subject_id": listing,
                   "results": {key: {"analysis": result, "sources": [source], "limitations": issues}},
                   "sources": [source], "limitations": issues}
        # Requiere la migración explícita. No inicializa ni altera el esquema automáticamente.
        inserted = db.execute("""INSERT INTO research_runs(id,catalog_id,subject_type,subject_id,url,status,finished_at,details)
            VALUES (%s,NULL,'listing',%s,%s,'partial',now(),%s::jsonb) ON CONFLICT (id) DO NOTHING RETURNING id""",
                   (run_id, listing, url, json.dumps(details, ensure_ascii=False))).fetchone()
        if not inserted:
            return resume_listing(db, db.execute("SELECT * FROM research_runs WHERE id=%s", (run_id,)).fetchone())
        radar, control = sheet_rows(key, url, {}, result, run_id, [source], issues, 0)
        try:
            publish(radar, control)
        except Exception as exc:
            issues.append("Google Sheets: " + type(exc).__name__)
            db.execute("UPDATE research_runs SET details=%s::jsonb WHERE id=%s", (json.dumps(details, ensure_ascii=False), run_id))
        return {"run_id": str(run_id), "technical_status": "partial", "cost_usd": 0,
                "subject_type": "listing", "subject_id": listing, "limitations": issues}


def resume_listing(db, row):
    from agent import sheet_rows, publish
    details = row["details"]
    key = listing_key(details["subject_id"])
    item = details["results"][key]
    issues = list(item["limitations"])
    radar, control = sheet_rows(key, row["url"], {}, item["analysis"], row["id"], item["sources"], issues, 0)
    try:
        publish(radar, control)
    except Exception as exc:
        issues.append("Google Sheets: " + type(exc).__name__)
    return {"run_id": str(row["id"]), "technical_status": "partial", "cost_usd": str(row["cost_usd"]),
            "subject_type": "listing", "subject_id": details["subject_id"], "limitations": issues}
