"""Agente de producto. Uso: python agent.py URL [--dry-run]."""
import argparse
import json
import os
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

from analysis_product import analyze, parse_date, review_id

ROOT = Path(__file__).resolve().parent
ACTORS = {
    "products": ("omkar-cloud/mercado-libre-scraper", .25, 24),
    "competition": ("omkar-cloud/mercado-libre-scraper", .25, 24),
    "reviews": ("juanoox/mercadolibre-reviews-scraper", .45, 6),
    "ranking": ("gangary/mercado-libre-best-sellers-scraper", .20, 24),
    "trends": ("apify/google-trends-scraper", .20, 168),
    "review_backup": ("omkar-cloud/mercado-libre-reviews-scraper", .20, 6),
    "seller": ("gangary/mercado-libre-seller-scraper", .25, 24),
    "category_ranking": ("gangary/mercado-libre-best-sellers-scraper", .20, 24),
    "category_sample": ("omkar-cloud/mercado-libre-scraper", .25, 24),
    "listing_ranking_backup": ("omkar-cloud/mercado-libre-scraper", .20, 24),
    "market_search": ("omkar-cloud/mercado-libre-scraper", .25, 24),
    "market_details": ("omkar-cloud/mercado-libre-scraper", .75, 24),
    "concept_trends": ("apify/google-trends-scraper", .20, 168),
}
RUN_CAP, MONTH_CAP = 2, 100
SHEET_ID = os.environ.get("SPREADSHEET_ID", "")


def catalog_from_url(url):
    p = urlparse(url)
    if p.scheme != "https" or p.hostname not in {"mercadolibre.cl", "www.mercadolibre.cl",
                                                "articulo.mercadolibre.cl"}:
        raise ValueError("Se requiere un enlace HTTPS de Mercado Libre Chile")
    m = re.search(r"(?:/p/|/)(MLC-?\d+)(?:[-_/]|$)", p.path, re.I)
    if not m:
        raise ValueError("No se encontró un identificador MLC")
    return m.group(1).upper().replace("-", "")


def inputs(kind, catalog, title=None, category=None, seller=None):
    url = "https://www.mercadolibre.cl/p/" + catalog
    if kind == "products":
        return {"productUrls": [url], "site": "MLC", "maxResults": 1, "includeDetails": True}
    if kind == "competition" and title:
        return {"searchQueries": [" ".join(title.split()[:7])], "site": "MLC",
                "maxResults": 10, "includeDetails": False}
    if kind == "reviews":
        start = (datetime.now(timezone.utc) - timedelta(days=90)).date().isoformat()
        return {"products": [url], "sortBy": "most_recent", "publishedAfter": start,
                "maxItems": 330, "maxReviewsPerProduct": 330}
    if kind == "ranking":
        return {"country": "CL", "mode": "best-sellers", "categoryIds": [category] if category else [],
                "maxItems": 20}
    if kind == "trends":
        if not title:
            return None
        term = " ".join(title.split()[:5])
        return {"startUrls": [{"url": "https://trends.google.com/trends/explore?" +
                 urlencode({"date": period, "geo": "CL", "q": term})}
                 for period in ("today 3-m", "today 12-m")], "maxItems": 2}
    if kind == "review_backup":
        return {"products": [catalog], "maxReviewsPerProduct": 40, "maxResults": 40}
    if kind == "seller" and seller:
        return {"country": "CL", "sellers": [str(seller)], "maxItemsPerSeller": 5, "maxItems": 5,
                "includeProfile": True}
    return None


def request(path, method="GET", data=None):
    token = os.environ["APIFY_TOKEN"]
    headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
    body = json.dumps(data).encode() if data is not None else None
    with urlopen(Request("https://api.apify.com/v2/" + path, data=body, headers=headers,
                         method=method), timeout=45) as response:
        return json.load(response)


def verify_pricing(actor):
    meta = request("acts/" + actor.replace("/", "~"))["data"]
    infos = meta.get("pricingInfos") or []
    active = [i for i in infos if not i.get("startedAt") or
              (parse_date(i["startedAt"]) or datetime.max.replace(tzinfo=timezone.utc)) <= datetime.now(timezone.utc)]
    info = max(active, key=lambda i: i.get("startedAt") or "") if active else {}
    if info.get("pricingModel") != "PAY_PER_EVENT" or info.get("isPPEPlatformUsagePaidByUser") is True:
        raise ValueError("Modelo de cobro sin límite total verificable para " + actor)
    return info


def extract(actor, params, cap, deadline=None, item_limit=None):
    pricing = verify_pricing(actor)
    if (pricing.get("minimalMaxTotalChargeUsd") or 0) > cap:
        raise ValueError("El mínimo del actor supera el tope autorizado")
    limit = item_limit or params.get("maxItems") or params.get("maxResults") or 2
    timeout = min(180, int(deadline - time.monotonic() - 15)) if deadline else 180
    if timeout < 10:
        raise TimeoutError("Tiempo de ejecución insuficiente")
    query = urlencode({"maxTotalChargeUsd": cap, "maxItems": limit, "timeout": timeout})
    run = request("acts/" + actor.replace("/", "~") + "/runs?" + query, "POST", params)["data"]
    deadline = min(deadline, time.monotonic() + timeout + 30) if deadline else time.monotonic() + timeout + 30
    while run["status"] in {"READY", "RUNNING", "TIMING-OUT", "ABORTING"} and time.monotonic() < deadline:
        time.sleep(3)
        run = request("actor-runs/" + run["id"])["data"]
    if run["status"] != "SUCCEEDED":
        raise RuntimeError("Ejecución sin completar: " + run["id"] + " " + run["status"])
    dataset = run["defaultDatasetId"]
    items = []
    offset = 0
    while True:
        page = request("datasets/" + dataset + "/items?clean=true&limit=500&offset=" + str(offset))
        items.extend(page)
        if len(page) < 500:
            break
        offset += len(page)
    return run, items


def connect():
    if os.environ.get("NEON_HTTP", "1") == "1" and ".neon.tech" in os.environ["DATABASE_URL"]:
        from neon_http import NeonHTTP
        return NeonHTTP(os.environ["DATABASE_URL"])
    import psycopg
    from psycopg.rows import dict_row
    return psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row, autocommit=True)


def initialize(db):
    for statement in (ROOT / "schema.sql").read_text(encoding="utf-8").split(";"):
        if statement.strip():
            db.execute(statement)


def cached(db, catalog, kind):
    return db.execute("""SELECT * FROM raw_results WHERE catalog_id=%s AND source=%s
        AND captured_at > now() - (%s * interval '1 hour')
        ORDER BY captured_at DESC LIMIT 1""", (catalog, kind, ACTORS[kind][2])).fetchone()


def cached_since(db, catalog, kind, cutoff):
    """Una captura posterior al corte sigue sirviendo para recuperar el mismo seguimiento."""
    return db.execute("""SELECT * FROM raw_results WHERE catalog_id=%s AND source=%s
        AND captured_at >= %s ORDER BY captured_at DESC LIMIT 1""", (catalog, kind, cutoff)).fetchone()


def reserve(db, run_id, cap):
    if hasattr(db, "batch"):
        results = db.batch([
            ("SELECT pg_advisory_xact_lock(78432815)", ()),
            ("""UPDATE research_runs SET reserved_usd=reserved_usd+%s::numeric
                WHERE id=%s AND cost_usd+reserved_usd+%s::numeric <= %s::numeric
                AND (SELECT coalesce(sum(cost_usd+reserved_usd),0) FROM research_runs
                     WHERE started_at >= date_trunc('month', now() AT TIME ZONE 'UTC')
                     AT TIME ZONE 'UTC') + %s::numeric <= %s::numeric RETURNING id""",
             (cap, run_id, cap, RUN_CAP, cap, MONTH_CAP))
        ])
        if not results[1].fetchone():
            raise ValueError("Presupuesto insuficiente")
        return
    with db.transaction():
        db.execute("SELECT pg_advisory_xact_lock(78432815)")
        monthly = db.execute("""SELECT coalesce(sum(cost_usd+reserved_usd),0) AS total
            FROM research_runs WHERE started_at >= date_trunc('month', now() AT TIME ZONE 'UTC')
            AT TIME ZONE 'UTC'""").fetchone()["total"]
        current = db.execute("SELECT cost_usd+reserved_usd AS total FROM research_runs WHERE id=%s",
                             (run_id,)).fetchone()["total"]
        if float(monthly) + cap > MONTH_CAP or float(current) + cap > RUN_CAP:
            raise ValueError("Presupuesto insuficiente")
        db.execute("UPDATE research_runs SET reserved_usd=reserved_usd+%s WHERE id=%s", (cap, run_id))


def save_raw(db, run_id, catalog, kind, actor_run, payload, captured, cost, scope="catálogo Chile solicitado"):
    raw_id = uuid.uuid4()
    with db.transaction():
        db.execute("""INSERT INTO raw_results
            (id,research_id,catalog_id,source,actor_run_id,captured_at,scope,certainty,cost_usd,payload)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)
            ON CONFLICT (source,actor_run_id) DO NOTHING""",
            (raw_id, run_id, catalog, kind, actor_run, captured, scope,
             "observado", cost, json.dumps(payload, ensure_ascii=False)))
        row = db.execute("SELECT * FROM raw_results WHERE source=%s AND actor_run_id=%s",
                         (kind, actor_run)).fetchone()
    return row


def normalize(db, row):
    if row.get("normalized_at"):
        return
    kind, catalog = row["source"], row["catalog_id"]
    pending = []
    def write(sql, params):
        if hasattr(db, "batch"):
            pending.append((sql, params))
            if len(pending) >= 50:
                db.batch(pending)
                pending.clear()
        else:
            db.execute(sql, params)
    for x in row["payload"]:
        if not isinstance(x, dict):
            continue
        if kind == "reviews" or kind == "review_backup":
            rid = review_id(x.get("id"))
            if not rid or x.get("productId", x.get("object_id")) != catalog:
                continue
            write("""INSERT INTO review_events
                (catalog_id,review_id,raw_id,published_at,author_country,captured_at,source,scope,certainty,data)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb) ON CONFLICT DO NOTHING""",
                (catalog, str(rid), row["id"], parse_date(x.get("publishedAt")),
                 x.get("authorCountry"), row["captured_at"], kind, "catálogo", "país informado",
                 json.dumps(x, ensure_ascii=False)))
        elif kind in {"products", "competition"} and x.get("product_id") == catalog and x.get("id"):
            write("""INSERT INTO listing_snapshots
                (id,raw_id,catalog_id,listing_id,seller_id,variant_id,captured_at,source,scope,certainty,data)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb) ON CONFLICT DO NOTHING""",
                (uuid.uuid5(row["id"], str(x.get("id"))), row["id"], catalog, x.get("id"),
                 str(x["seller_id"]) if x.get("seller_id") else None, None, row["captured_at"],
                 kind, "publicación", "observado", json.dumps(x, ensure_ascii=False)))
            for index, variant in enumerate(x.get("variations") or []):
                if not isinstance(variant, dict):
                    continue
                vid = str(variant["id"]) if variant.get("id") else None
                write("""INSERT INTO listing_snapshots
                    (id,raw_id,catalog_id,listing_id,seller_id,variant_id,captured_at,source,scope,certainty,data)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb) ON CONFLICT DO NOTHING""",
                    (uuid.uuid5(row["id"], str(x.get("id")) + ":variant:" + str(index)),
                     row["id"], catalog, x.get("id"), str(x["seller_id"]) if x.get("seller_id") else None,
                     vid, row["captured_at"], kind, "variante informada", "referencia del actor",
                     json.dumps(variant, ensure_ascii=False)))
    if pending:
        db.batch(pending)
    db.execute("UPDATE raw_results SET normalized_at=now() WHERE id=%s", (row["id"],))


def seed_pilot(db, run_id, catalog):
    if catalog != "MLC29340570":
        return
    if db.execute("SELECT count(*) AS n FROM raw_results WHERE catalog_id=%s",
                  (catalog,)).fetchone()["n"] >= 5:
        return
    files = {"products": "products.json", "reviews": "0b/juan-90d.json",
             "ranking": "ranking.json", "trends": "trends.json"}
    runs = json.loads((ROOT / "evidence/runs.json").read_text(encoding="utf-8"))
    jruns = json.loads((ROOT / "evidence/0b/runs.json").read_text(encoding="utf-8"))
    for kind, filename in files.items():
        match = next((r for r in runs + jruns if r.get("evidence") == filename or
                      (filename == "0b/juan-90d.json" and r.get("plan") == "juan-90d")), None)
        if not match:
            continue
        payload = json.loads((ROOT / "evidence" / filename).read_text(encoding="utf-8"))
        captured = (parse_date(match.get("finished_at")) or parse_date(match.get("started_at"))
                    or next((parse_date(x.get("scrapedAt")) for x in payload
                             if isinstance(x, dict) and parse_date(x.get("scrapedAt"))), None))
        if not captured:
            continue
        row = save_raw(db, run_id, catalog, kind, match["run_id"], payload, captured, 0)
        normalize(db, row)
    live = ROOT / "evidence/1"
    if (live / "omkar-run.json").exists():
        meta = json.loads((live / "omkar-run.json").read_text(encoding="utf-8"))
        response = json.loads((live / "omkar-product-url.json").read_text(encoding="utf-8"))
        payload = response["data"]["results"][0]["response"]["data"]["items"]
        row = save_raw(db, run_id, catalog, "products", meta["run_id"], payload,
                       parse_date(meta["finished_at"]), 0)
        normalize(db, row)


def seed_known_costs(db):
    historical_id = uuid.uuid5(uuid.NAMESPACE_URL, "mercado-libre-cl:historical-costs-0-0b-1")
    if db.execute("SELECT id FROM research_runs WHERE id=%s", (historical_id,)).fetchone():
        return
    # Gasto histórico de este proyecto, documentado en los archivos originales.
    files = ("evidence/runs.json", "evidence/0b/runs.json")
    runs = [r for f in files for r in json.loads((ROOT / f).read_text(encoding="utf-8"))]
    live = json.loads((ROOT / "evidence/1/omkar-run.json").read_text(encoding="utf-8"))
    total = sum(float(r.get("usage_total_usd") or 0) for r in runs) + live["usage_total_usd"]
    db.execute("""INSERT INTO research_runs(id,catalog_id,url,started_at,finished_at,status,cost_usd,details)
        VALUES (%s,'historico','',%s,%s,'historical',%s,%s::jsonb) ON CONFLICT DO NOTHING""",
        (historical_id,
         parse_date(live["started_at"]), parse_date(live["finished_at"]), round(total, 6),
         json.dumps({"scope": "costos históricos conocidos de diciembre 2026",
                     "sources": list(files) + ["evidence/1/omkar-run.json"]})))


def mark_progress(db, run_id, phase, completed=None, total=None):
    """Estado observable para el portal. Su fallo no interrumpe la investigación."""
    progress = {"phase": phase, "completed": completed, "total": total}
    try:
        db.execute("""UPDATE research_runs SET details=jsonb_set(details,'{portal_progress}',%s::jsonb)
            WHERE id=%s AND status='running'""", (json.dumps(progress), run_id))
    except Exception:
        pass


def collect(db, run_id, catalog, input_url, deadline=None, ranking_override=None, min_captured_at=None,
            include_trends=True, report_progress=False):
    seed_pilot(db, run_id, catalog)
    data, limitations, used = {}, [], []
    title = category = seller = None
    for kind in ("products", "competition", "reviews", "ranking", "trends"):
        if report_progress and (kind != "trends" or include_trends):
            mark_progress(db, run_id, kind)
        if kind == "trends" and not include_trends:
            # El motor conserva su entrada histórica. El contexto nuevo se calcula aparte.
            row = (cached_since(db, catalog, kind, min_captured_at) if min_captured_at
                   else cached(db, catalog, kind))
            if row:
                data[kind] = row["payload"]
                used.append({"source": kind, "run_id": row["actor_run_id"],
                             "captured_at": str(row["captured_at"]), "acquisition": "reutilizada"})
            continue
        if kind == "ranking" and ranking_override is not None:
            data["ranking"] = ranking_override
            continue
        if deadline and time.monotonic() > deadline - 35:
            limitations.append("Tiempo insuficiente para continuar; recuperar por ID")
            break
        if kind == "competition" and not title:
            limitations.append("Competencia: falta concepto verificable")
            continue
        if kind == "competition" and any(isinstance(x.get("offers"), list) and len(x["offers"]) >= 2
                                         for x in data.get("products", [])):
            continue
        row = (cached_since(db, catalog, kind, min_captured_at) if min_captured_at
               else cached(db, catalog, kind))
        if not row and min_captured_at and kind == "reviews":
            row = cached_since(db, catalog, "review_backup", min_captured_at)
        reused = bool(row)
        if not row:
            if not os.environ.get("APIFY_TOKEN"):
                limitations.append(kind + ": sin caché vigente y APIFY_TOKEN no configurado")
                continue
            params = inputs(kind, catalog, title, category, seller)
            if kind == "products":
                params["productUrls"] = [input_url]
            if params is None or (kind == "ranking" and not category):
                limitations.append(kind + ": faltan parámetros")
                continue
            actor, cap, _ = ACTORS[kind]
            try:
                # La reserva permanece si el resultado o costo no llega a confirmarse.
                verify_pricing(actor)
                reserve(db, run_id, cap)
                run, payload = extract(actor, params, cap, deadline)
                cost = run.get("usageTotalUsd")
                if cost is None:
                    limitations.append(kind + ": costo pendiente, reserva retenida")
                row = save_raw(db, run_id, catalog, kind, run["id"], payload,
                               parse_date(run.get("finishedAt")) or datetime.now(timezone.utc), cost)
                if cost is not None:
                    with db.transaction():
                        db.execute("""UPDATE research_runs SET reserved_usd=reserved_usd-%s,
                            cost_usd=cost_usd+%s WHERE id=%s""", (cap, cost, run_id))
            except Exception as exc:
                limitations.append(kind + ": " + type(exc).__name__ + " " + str(exc)[:180])
                if kind == "reviews":
                    backup, bcap, _ = ACTORS["review_backup"]
                    try:
                        verify_pricing(backup)
                        reserve(db, run_id, bcap)
                        run, payload = extract(backup, inputs("review_backup", catalog), bcap, deadline)
                        cost = run.get("usageTotalUsd")
                        row = save_raw(db, run_id, catalog, "review_backup", run["id"], payload,
                                       parse_date(run.get("finishedAt")) or datetime.now(timezone.utc), cost)
                        if cost is not None:
                            with db.transaction():
                                db.execute("""UPDATE research_runs SET reserved_usd=reserved_usd-%s,
                                    cost_usd=cost_usd+%s WHERE id=%s""", (bcap, cost, run_id))
                    except Exception as backup_exc:
                        limitations.append("respaldo: " + str(backup_exc)[:180])
                if not row:
                    continue
        normalize(db, row)
        data[kind] = row["payload"]
        used.append({"source": row["source"], "run_id": row["actor_run_id"],
                     "captured_at": str(row["captured_at"]),
                     "acquisition": "reutilizada" if reused else "nueva extracción"})
        if kind == "products":
            product = next((x for x in data[kind] if x.get("product_id") == catalog
                            or x.get("id") == catalog), {})
            resolved = product.get("product_id")
            if resolved and resolved != catalog:
                catalog = resolved
                db.execute("UPDATE research_runs SET catalog_id=%s WHERE id=%s", (catalog, run_id))
                db.execute("UPDATE raw_results SET catalog_id=%s WHERE id=%s", (catalog, row["id"]))
                normalize(db, dict(row, catalog_id=catalog, normalized_at=None))
            elif not resolved:
                limitations.append("Identidad de catálogo no resuelta; se omiten fuentes de catálogo")
                break
            title, category, seller = product.get("title"), product.get("category_id"), product.get("seller_id")
            if not product:
                limitations.append("products: no se encontró el catálogo exacto")
    return catalog, data, limitations, used


def sheet_rows(catalog, url, data, result, run_id, used, limitations, cost):
    r = result
    rank = f'{r["ranking_position"]} · {r["ranking_category"]}'
    radar = [catalog, url, r["title"], r["listing"], r["price_median_clp"], r["sold_text"],
             r["sold_scope"], *r["counts_cl_30d"], r["momentum"], rank,
             json.dumps(r["trends"], ensure_ascii=False),
             r["sellers_observed"], json.dumps(r["complaints"], ensure_ascii=False) + " · " + r["differentiation"],
             *[r["signals"][k]["color"] for k in ("demanda", "momentum", "competencia", "timing")], r["confidence"],
             r["decision"], r["reason"],
             *[r["signals"][k]["evidence"] + " · confianza " + r["signals"][k]["confidence"]
               for k in ("demanda", "momentum", "competencia", "timing")],
             r.get("momentum_status", "no evaluable"),
             *r.get("variation_observed_pct", ["no sé", "no sé"])]
    control = [str(run_id), datetime.now(timezone.utc).isoformat(), json.dumps(used, ensure_ascii=False),
               cost, "parcial" if limitations else "completo",
               "; ".join(limitations + (["Cobertura de reseñas no demostrada"] if r["coverage"] == "no demostrada" else [])),
               (datetime.now(timezone.utc) + timedelta(days=7)).date().isoformat()]
    return radar, control


def publish(radar, control, context_updates=None):
    if os.environ.get("VERCEL") and not os.environ.get("GOOGLE_CREDENTIALS_JSON"):
        raise RuntimeError("GOOGLE_CREDENTIALS_JSON no configurado en Vercel")
    import google.auth
    from googleapiclient.discovery import build
    scopes = ["https://www.googleapis.com/auth/spreadsheets"]
    if os.environ.get("GOOGLE_CREDENTIALS_JSON"):
        credentials, _ = google.auth.load_credentials_from_dict(
            json.loads(os.environ["GOOGLE_CREDENTIALS_JSON"]), scopes=scopes)
    else:
        credentials, _ = google.auth.default(scopes=scopes)
    sheets = build("sheets", "v4", credentials=credentials, cache_discovery=False).spreadsheets()
    sid = os.environ.get("SPREADSHEET_ID", SHEET_ID)
    if not sid:
        raise RuntimeError("SPREADSHEET_ID no configurado")
    metadata = sheets.get(spreadsheetId=sid, fields="sheets(properties(sheetId,title,gridProperties(columnCount)))").execute()
    requests = []
    for sheet in metadata.get("sheets", []):
        props = sheet["properties"]
        if props["title"] in ("RADAR", "CONTROL") and props["gridProperties"]["columnCount"] < 57:
            requests.append({"updateSheetProperties": {"properties": {"sheetId": props["sheetId"],
                "gridProperties": {"columnCount": 57}}, "fields": "gridProperties.columnCount"}})
    if requests:
        sheets.batchUpdate(spreadsheetId=sid, body={"requests": requests}).execute()
    service = sheets.values()
    headers = {
        "RADAR": ["Catálogo", "URL", "Producto", "Publicación", "Precio mediano CLP", "Vendidos texto",
                  "Alcance", "0-29 días CL", "30-59 días CL", "60-89 días CL", "Momentum", "Ranking",
                  "Trends", "Vendedores observados", "Quejas", "Demanda", "Momentum semáforo",
                  "Competencia", "Timing", "Confianza", "Decisión", "Justificación",
                  "Evidencia demanda", "Evidencia momentum", "Evidencia competencia", "Evidencia timing",
                  "Estado momentum", "Variación 0–29 vs 30–59 (%)", "Variación 30–59 vs 60–89 (%)",
                  "Categoría", "Posición búsqueda", "Full observado", "Concentración muestra", "Costo ficha USD",
                  "Posición listado categoría", "Momentum observado", "Momentum validado",
                  "Velocidad diaria reseñas", "Velocidad semanal reseñas",
                  "Fecha comparación", "Nuevas reseñas observadas", "Vendedores vistos por primera vez",
                  "Cambio ranking", "Cambio cantidad vendedores", "Cambio precio mediano (%)",
                  "Vendidos antes y después", "Trends comparación", "Etapa comercial hipotética",
                  "Decisión anterior", "Cambio decisión y evidencia", "Próximo seguimiento",
                  "Contexto fecha", "Concepto comercial", "Competencia catálogo (muestra)",
                  "Competencia directa (muestra)", "Trends Chile por alcance", "Limitaciones contexto"],
        "CONTROL": ["Investigación", "Fecha", "Fuentes", "Costo USD", "Estado", "Limitaciones", "Próxima medición"]}
    for name, values in (("RADAR", radar), ("CONTROL", control)):
        if values is None:
            continue
        existing = service.get(spreadsheetId=sid, range=name + "!A:A").execute().get("values", [])
        service.update(spreadsheetId=sid, range=name + "!A1", valueInputOption="RAW",
                       body={"values": [headers[name]]}).execute()
        index = next((i + 1 for i, row in enumerate(existing) if i and row and str(row[0]) == str(values[0])),
                     max(len(existing) + 1, 2))
        service.update(spreadsheetId=sid, range=name + "!A" + str(index), valueInputOption="RAW",
                       body={"values": [values]}).execute()
    if context_updates:
        existing = service.get(spreadsheetId=sid, range="RADAR!A:A").execute().get("values", [])
        service.update(spreadsheetId=sid, range="RADAR!AZ1", valueInputOption="RAW",
                       body={"values": [headers["RADAR"][51:]]}).execute()
        for catalog, ctx in context_updates.items():
            index = next((i + 1 for i, row in enumerate(existing) if i and row and str(row[0]) == catalog), None)
            if index is None:
                continue
            values = [ctx.get("captured_at", "no sé"), ctx.get("concept", "no sé"),
                      json.dumps(ctx.get("catalog_competition", "no sé"), ensure_ascii=False),
                      json.dumps(ctx.get("direct_competition", "no sé"), ensure_ascii=False),
                      json.dumps(ctx.get("trends", "no sé"), ensure_ascii=False),
                      json.dumps(ctx.get("limitations", []), ensure_ascii=False)]
            service.update(spreadsheetId=sid, range="RADAR!AZ" + str(index), valueInputOption="RAW",
                           body={"values": [values]}).execute()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("url", nargs="?")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--resume", metavar="RUN_ID")
    parser.add_argument("--followup", metavar="BASELINE_ID")
    args = parser.parse_args()
    from category_agent import is_category_url, run_category, dry_run as category_dry_run
    if args.followup:
        if args.url or args.resume:
            parser.error("--followup se utiliza sin URL ni --resume")
        from followup import run_followup
        print(json.dumps(run_followup(args.followup, dry_run=args.dry_run), ensure_ascii=False, indent=2))
        return
    if args.resume:
        if args.url or args.dry_run:
            parser.error("--resume se utiliza sin URL ni --dry-run")
        print(json.dumps(run_category(run_id=args.resume), ensure_ascii=False, indent=2))
        return
    if not args.url:
        parser.error("Falta la URL")
    if is_category_url(args.url):
        result = category_dry_run(args.url) if args.dry_run else run_category(args.url)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    from listing_agent import listing_from_url
    listing = listing_from_url(args.url)
    if listing and args.dry_run and os.getenv("FEATURE_LISTING_ANALYSIS", "false").lower() == "true":
        print(json.dumps({"subject_type": "listing", "subject_id": listing, "network_extractions": False,
                          "max_usd": 0, "source": "muestra de categoría almacenada",
                          "requires_feature": "FEATURE_LISTING_ANALYSIS"}, ensure_ascii=False, indent=2))
        return
    catalog = catalog_from_url(args.url)
    if args.dry_run:
        db = connect() if os.environ.get("DATABASE_URL") else None
        try:
            plan = []
            title = category = None
            for kind in ("products", "competition", "reviews", "ranking", "trends"):
                hit = cached(db, catalog, kind) if db else None
                actor, cap, ttl = ACTORS[kind]
                params = inputs(kind, catalog, title, category)
                if kind == "products":
                    params["productUrls"] = [args.url]
                plan.append({"source": kind, "actor": actor, "cache": bool(hit) if db else "sin conexión",
                             "maxTotalChargeUsd": 0 if hit else cap, "ttl_hours": ttl,
                             "input": params, "pending_parameters": params is None or
                             (kind == "ranking" and not category)})
                if kind == "products" and hit:
                    product = next((x for x in hit["payload"] if x.get("product_id") == catalog), {})
                    title, category = product.get("title"), product.get("category_id")
            print(json.dumps({"catalog": catalog, "network_extractions": False, "plan": plan,
                              "max_usd_primary": round(sum(x["maxTotalChargeUsd"] for x in plan), 4),
                              "max_usd_with_backups": RUN_CAP, "monthly_cap": MONTH_CAP}, indent=2))
        finally:
            if db:
                db.close()
        return
    print(json.dumps(run_research(args.url), ensure_ascii=False, indent=2))


def run_research(url, deadline=None, resume_id=None):
    from listing_agent import listing_from_url, run_listing
    if os.getenv("FEATURE_LISTING_ANALYSIS", "false").lower() == "true" and listing_from_url(url):
        if resume_id:
            raise ValueError("Recuperar publicación mediante su ID de investigación")
        return run_listing(url)
    catalog = catalog_from_url(url)
    for key in ("DATABASE_URL",):
        if not os.environ.get(key):
            raise SystemExit("Falta configurar " + key + ". No se ejecutaron actores.")
    with connect() as db:
        initialize(db)
        seed_known_costs(db)
        if resume_id:
            run_id = uuid.UUID(str(resume_id))
            claimed = db.execute("""UPDATE research_runs SET status='running',finished_at=NULL,
                details=jsonb_set(details,'{lease_until}',to_jsonb((now()+interval '300 seconds')::text))
                WHERE id=%s AND catalog_id=%s AND url=%s AND
                (status IN ('partial','failed') OR (status='running' AND
                 coalesce((details->>'lease_until')::timestamptz,started_at+interval '300 seconds') < now()))
                AND NOT (details ? 'kind') RETURNING id""", (run_id, catalog, url)).fetchone()
            if not claimed:
                raise ValueError("Investigación no recuperable")
        else:
            run_id = uuid.uuid4()
            db.execute("""INSERT INTO research_runs(id,catalog_id,url,status,details)
                VALUES (%s,%s,%s,'running',jsonb_build_object('lease_until',(now()+interval '300 seconds')::text))""",
                       (run_id, catalog, url))
        try:
            catalog, data, limitations, used = collect(db, run_id, catalog, url, deadline,
                                                       include_trends=False, report_progress=True)
            from market_context import safe_enrich
            mark_progress(db, run_id, "context")
            title = next((x.get("title") for x in data.get("products", [])
                          if x.get("product_id") == catalog), None)
            context, _ = safe_enrich(db, run_id, catalog, title, deadline)
            used += [{"source": x["source"], "run_id": x["actor_run_id"], "captured_at": x.get("captured_at"),
                      "acquisition": "reutilizada" if x.get("reused") else "nueva extracción"}
                     for x in context.get("sources", [])]
            mark_progress(db, run_id, "analysis")
            reviews = db.execute("SELECT data,raw_id FROM review_events WHERE catalog_id=%s", (catalog,)).fetchall()
            review_data = []
            for item in reviews:
                x = item["data"]
                review_data.append(dict(x, productId=x.get("productId") or x.get("object_id")))
            listings = db.execute("""SELECT data FROM listing_snapshots WHERE catalog_id=%s AND scope='publicación'
                ORDER BY captured_at DESC""", (catalog,)).fetchall()
            unique = {}
            for item in listings:
                x = item["data"]
                unique.setdefault(x.get("id"), x)
            observed_comparable = bool(reviews and len({str(x["raw_id"]) for x in reviews}) == 1)
            result = analyze(catalog, list(unique.values()), review_data,
                             data.get("ranking"), data.get("trends"),
                             observed_comparable=observed_comparable, source_data=data)
            from activity_evidence import catalog_activity
            result["catalog_activity_evidence"] = catalog_activity(
                catalog, data, used, result["analysis_reference_at"])
            cost = db.execute("SELECT cost_usd FROM research_runs WHERE id=%s", (run_id,)).fetchone()["cost_usd"]
            result["market_context"] = context
            radar, control = sheet_rows(catalog, url, data, result, run_id, used, limitations, float(cost))
            published = False
            try:
                mark_progress(db, run_id, "sheets")
                publish(radar, control, context_updates={catalog: context})
                published = True
            except Exception as exc:
                limitations.append("Google Sheets: " + type(exc).__name__ + " " + str(exc)[:180])
            technical_status = "complete" if published and not limitations else "partial"
            db.execute("""UPDATE research_runs SET status=%s,finished_at=now(),
                details=%s::jsonb WHERE id=%s""",
                       (technical_status, json.dumps({"limitations": limitations, "sources": used, "analysis": result,
                             "sheet_published": published, "technical_status": technical_status}, ensure_ascii=False), run_id))
            return {"run_id": str(run_id), "technical_status": technical_status, "cost_usd": str(cost), "analysis": result,
                              "limitations": limitations, "sheet_published": published,
                              "sheet": os.environ.get("SPREADSHEET_ID", SHEET_ID)}
        except Exception as exc:
            db.execute("UPDATE research_runs SET status='failed',finished_at=now(),details=%s::jsonb WHERE id=%s",
                       (json.dumps({"error": str(exc)}), run_id))
            raise


if __name__ == "__main__":
    main()
