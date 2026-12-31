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
from review_scope import verified_review, verified_capture, commercial_history, backup_has_verified_evidence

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
    "catalog_offers": ("topapi/mercadolibre-scraper", .10, 24),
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


def request(path, method="GET", data=None, timeout=45):
    token = os.environ["APIFY_TOKEN"]
    headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
    body = json.dumps(data).encode() if data is not None else None
    with urlopen(Request("https://api.apify.com/v2/" + path, data=body, headers=headers,
                         method=method), timeout=timeout) as response:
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
        page_size = min(500, item_limit - offset) if item_limit else 500
        if page_size <= 0:
            break
        page = request("datasets/" + dataset + "/items?clean=true&limit=" + str(page_size) + "&offset=" + str(offset))
        items.extend(page)
        if len(page) < page_size:
            break
        offset += len(page)
    return run, items



def technical_issues(issues):
    """Los avisos puramente contables se representan mediante reserved_usd."""
    return [s for s in issues if not isinstance(s,str) or not re.fullmatch(
        r"(?:products|competition|reviews|ranking|trends|Ranking|category_sample|category_ranking): costo pendiente, reserva retenida"
        r"|Costo Sleepmode pendiente de conciliación; reserva retenida", s)]


def confirmed_cost(run, expected_items=0):
    """No libera reservas con un total de inicio o eventos aún sin liquidar."""
    counts, usage, total = run.get("chargedEventCounts"), run.get("eventUsage"), run.get("usageTotalUsd")
    if (run.get("status") not in ("SUCCEEDED", "FAILED", "TIMED-OUT", "ABORTED")
            or not isinstance(counts, dict) or not counts or not isinstance(usage, dict) or not usage
            or type(total) not in (int, float) or total <= 0):
        return None
    # Los actores pueden cobrar por lote. Solo Sleepmode exige un evento por producto.
    if expected_items and not any("start" not in event.casefold() and type(count) is int and count > 0
                                  for event, count in counts.items()):
        return None
    for event, count in counts.items():
        if count and (not isinstance(usage.get(event), dict)
                      or not isinstance(usage[event].get("eventTotalUsd"), (int, float))
                      or usage[event]["eventTotalUsd"] <= 0):
            return None
    reported = sum(v.get("eventTotalUsd", 0) for v in usage.values() if isinstance(v, dict))
    return total if total + 1e-8 >= reported else None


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



def reconcile_pending_costs(db, research_id=None):
    """Liquida solo cargos confirmados; una reserva pendiente nunca se libera por estimación."""
    if not os.environ.get("APIFY_TOKEN"):
        return
    caps = {k: v[1] for k, v in ACTORS.items()}
    caps.update({"category_ranking_sleepmode": .10, "listing_product": ACTORS["products"][1],
                 "listing_reviews": ACTORS["reviews"][1]})
    rows = db.execute("""SELECT r.id,r.research_id,r.source,r.actor_run_id,
        CASE WHEN jsonb_typeof(r.payload)='array' THEN jsonb_array_length(r.payload) ELSE 0 END AS item_count
        FROM raw_results r
        JOIN research_runs q ON q.id=r.research_id WHERE r.cost_usd IS NULL
        AND q.reserved_usd > 0 AND r.actor_run_id IS NOT NULL
        AND q.started_at >= date_trunc('month', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'
        AND (%s::uuid IS NULL OR r.research_id=%s::uuid)
        ORDER BY r.captured_at LIMIT 2""", (research_id, research_id)).fetchall()
    for row in rows:
        cap = caps.get(row["source"])
        if cap is None:
            continue
        try:
            run = request("actor-runs/" + row["actor_run_id"], timeout=8)["data"]
            if row["source"] == "category_ranking_sleepmode":
                from ranking_cascade import settled_cost
                cost = settled_cost(run, row["item_count"])
            else:
                cost = confirmed_cost(run, row["item_count"])
            if cost is None:
                continue
            # La condición sobre la captura evita liquidar dos veces con solicitudes concurrentes.
            db.execute("""WITH settled AS (
                UPDATE raw_results SET cost_usd=%s WHERE id=%s AND cost_usd IS NULL
                AND EXISTS (SELECT 1 FROM research_runs WHERE id=%s AND reserved_usd >= %s)
                RETURNING id
            ) UPDATE research_runs SET reserved_usd=reserved_usd-%s, cost_usd=cost_usd+%s
              WHERE id=%s AND EXISTS (SELECT 1 FROM settled)""",
                (cost, row["id"], row["research_id"], cap, cap, cost, row["research_id"]))
        except Exception:
            # Mantener la reserva si Apify o Neon no confirman la liquidación.
            continue


def reserve(db, run_id, cap, capture_key=None):
    reconcile_pending_costs(db)
    # La misma transacción protege presupuesto y exclusión de capturas simultáneas.
    sql = """UPDATE research_runs SET reserved_usd=reserved_usd+%s::numeric,
        details=CASE WHEN %s::text IS NULL THEN details ELSE jsonb_set(details,'{capture_claims}',
          coalesce(details->'capture_claims','{}'::jsonb) ||
          jsonb_build_object(%s::text,(now()+interval '5 minutes')::text)) END
        WHERE id=%s AND cost_usd+reserved_usd+%s::numeric <= %s::numeric
          - CASE WHEN right(url,11)='?from=title' THEN 0.25 ELSE 0 END
        AND (SELECT coalesce(sum(cost_usd+reserved_usd),0) FROM research_runs
             WHERE started_at >= date_trunc('month', now() AT TIME ZONE 'UTC')
             AT TIME ZONE 'UTC') + %s::numeric <= %s::numeric
        AND (%s::text IS NULL OR NOT EXISTS (
          SELECT 1 FROM research_runs other WHERE other.details->'capture_claims' ? %s::text
          AND (other.details->'capture_claims'->>%s::text)::timestamptz > now()))
        RETURNING id"""
    params = (cap, capture_key, capture_key, run_id, cap, RUN_CAP, cap, MONTH_CAP,
              capture_key, capture_key, capture_key)
    if hasattr(db, "batch"):
        results = db.batch([("SELECT pg_advisory_xact_lock(78432815)", ()), (sql, params)])
        row = results[1].fetchone()
    else:
        with db.transaction():
            db.execute("SELECT pg_advisory_xact_lock(78432815)")
            row = db.execute(sql, params).fetchone()
    if not row:
        raise ValueError("Presupuesto insuficiente o captura ya en curso")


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
            valid = verified_review(x, catalog, row["captured_at"], datetime.now(timezone.utc), kind)
            if not valid:
                continue
            rid = valid["id"]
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



def review_backup_capture(db, run_id, catalog, deadline=None, min_captured_at=None):
    """Omkar solo se consulta si ya existe evidencia chilena válida en su histórico."""
    now = datetime.now(timezone.utc)
    raw = (cached_since(db, catalog, "review_backup", min_captured_at) if min_captured_at
           else cached(db, catalog, "review_backup"))
    if raw:
        if verified_capture(raw["payload"], catalog, raw["captured_at"], now, "review_backup"):
            return raw, True, None
        return None, True, "Captura Omkar vigente sin reseñas chilenas verificables"
    if not backup_has_verified_evidence(db, now):
        return None, False, "Omkar reseñas sin evidencia histórica chilena verificable"
    if not os.environ.get("APIFY_TOKEN") or (deadline and time.monotonic() > deadline - 35):
        return None, False, "Omkar reseñas sin credencial o tiempo"
    actor, cap, _ = ACTORS["review_backup"]
    try:
        verify_pricing(actor)
        reserve(db, run_id, cap, "review_backup:" + catalog)
        run, payload = extract(actor, inputs("review_backup", catalog), cap, deadline)
        cost = confirmed_cost(run, len(payload))
        raw = save_raw(db, run_id, catalog, "review_backup", run["id"], payload,
                       parse_date(run.get("finishedAt")) or now, cost)
        if cost is not None:
            db.execute("""UPDATE research_runs SET reserved_usd=reserved_usd-%s,
                cost_usd=cost_usd+%s WHERE id=%s""", (cap, cost, run_id))
        return raw, False, None
    except Exception as exc:
        return None, False, "Omkar reseñas: " + type(exc).__name__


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
        if (kind == "ranking" and ranking_override is None and category
                and os.getenv("FEATURE_SLEEPMODE_RANKING", "false").lower() == "true"):
            from ranking_cascade import product_capture
            rows, refs, issues = product_capture(db, run_id, category, catalog, deadline)
            data["ranking"] = rows
            used.extend(refs)
            limitations.extend(issues)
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
        reused = bool(row)
        if not row and not os.environ.get("APIFY_TOKEN"):
            limitations.append(kind + ": sin caché vigente y APIFY_TOKEN no configurado")
        if not row and os.environ.get("APIFY_TOKEN"):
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
                reserve(db, run_id, cap, kind + ":" + catalog)
                run, payload = extract(actor, params, cap, deadline)
                cost = confirmed_cost(run, len(payload))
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
            now = datetime.now(timezone.utc)
            usable = bool(row and verified_capture(row["payload"], catalog, row["captured_at"], now, "reviews"))
            if not usable:
                try:
                    backup, backup_reused, issue = review_backup_capture(db, run_id, catalog, deadline, min_captured_at)
                except Exception as exc:
                    backup, backup_reused, issue = None, False, "Omkar reseñas: " + type(exc).__name__
                if issue:
                    limitations.append(issue)
                if backup and verified_capture(backup["payload"], catalog, backup["captured_at"],
                                               datetime.now(timezone.utc), "review_backup"):
                    row, reused = backup, backup_reused
        if not row:
            continue
        normalize(db, row)
        data[kind] = row["payload"]
        used.append({"source": row["source"], "run_id": row["actor_run_id"],
                     "captured_at": str(row["captured_at"]),
                     "acquisition": "reutilizada" if reused else "nueva extracción"})
        if (kind == "reviews" and row["source"] == "reviews" and not min_captured_at
                and (not deadline or time.monotonic() < deadline - 40)):
            from review_audit import check_log, read_log
            check = check_log(read_log(row["actor_run_id"]), catalog, row["payload"])
            if check["state"] != "unavailable":
                data["page_check"] = check
                used[-1]["page_check"] = check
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
    exact = r.get("exact_competition")
    if exact:
        count = exact["unique_sellers"]
        scope = "catálogo o GTIN" if not exact["missing_identity"] else "sin catálogo ni GTIN verificados"
        evidence = f'{scope} · {exact["identified"]}/{exact["publications"]} publicaciones con vendedor · {exact["reference_at"]}'
        signal = dict(color="amarillo" if count else "gris", evidence=evidence, confidence="baja")
        r = dict(r, sellers_observed=count or "no sé", signals=dict(r["signals"],competencia=signal))
    rank = f'{r["ranking_position"]} · {r["ranking_category"]}'
    if r.get("ranking_evidence_source") in ("Sleepmode", "Omkar"):
        rank += " · informado por " + r["ranking_evidence_source"]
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
                  "Similares por concepto (muestra)", "Trends Chile por alcance", "Limitaciones contexto"],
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
            reference = datetime.now(timezone.utc)
            review_data, single_capture = commercial_history(db, catalog, used, reference)
            listings = db.execute("""SELECT data FROM listing_snapshots WHERE catalog_id=%s AND scope='publicación'
                ORDER BY captured_at DESC""", (catalog,)).fetchall()
            unique = {}
            for item in listings:
                x = item["data"]
                unique.setdefault(x.get("id"), x)
            observed_comparable = single_capture
            result = analyze(catalog, list(unique.values()), review_data,
                             data.get("ranking"), data.get("trends"),
                             now=reference, observed_comparable=observed_comparable, source_data=data)
            for ranked in data.get("ranking") or []:
                if (isinstance(ranked, dict) and ranked.get("productId") == catalog
                        and ranked.get("ranking_evidence_source") in ("Sleepmode", "Omkar")):
                    result.update(ranking_evidence_source=ranked["ranking_evidence_source"],
                                  ranking_certainty="posición informada por el actor")
            from activity_evidence import catalog_activity
            result["catalog_activity_evidence"] = catalog_activity(
                catalog, data, used, result["analysis_reference_at"])
            from exact_competition import enrich
            enrich(db, run_id, catalog, result, used, deadline)
            limitations = technical_issues(limitations)
            balance = db.execute("SELECT cost_usd,reserved_usd FROM research_runs WHERE id=%s", (run_id,)).fetchone()
            cost = balance["cost_usd"]
            result["market_context"] = context
            radar, control = sheet_rows(catalog, url, data, result, run_id, used, limitations,
                                        "Pendiente de conciliación" if balance["reserved_usd"] else float(cost))
            published = False
            try:
                mark_progress(db, run_id, "sheets")
                publish(radar, control, context_updates={catalog: context})
                published = True
            except Exception as exc:
                limitations.append("Google Sheets: " + type(exc).__name__ + " " + str(exc)[:180])
            technical_status = "complete" if published and not limitations else "partial"
            db.execute("""UPDATE research_runs SET status=%s,finished_at=now(),
                details=(%s::jsonb || jsonb_build_object('capture_claims',coalesce(details->'capture_claims','{}'::jsonb))) WHERE id=%s""",
                       (technical_status, json.dumps({"limitations": limitations, "sources": used, "analysis": result,
                             "sheet_published": published, "technical_status": technical_status}, ensure_ascii=False), run_id))
            return {"run_id": str(run_id), "technical_status": technical_status, "cost_usd": str(cost), "analysis": result,
                    "reserved_usd": str(balance["reserved_usd"]), "momentum_status": result["momentum_status"],
                    "subject_type": "catalog", "subject_id": catalog, "product_title": result["title"],
                    "review_counts": result["counts_cl_30d"], "review_coverage": result["coverage"],
                              "limitations": limitations, "sheet_published": published,
                              "sheet": os.environ.get("SPREADSHEET_ID", SHEET_ID)}
        except Exception as exc:
            db.execute("UPDATE research_runs SET status='failed',finished_at=now(),details=(%s::jsonb || jsonb_build_object('capture_claims',coalesce(details->'capture_claims','{}'::jsonb))) WHERE id=%s",
                       (json.dumps({"error": str(exc)}), run_id))
            raise


if __name__ == "__main__":
    main()
