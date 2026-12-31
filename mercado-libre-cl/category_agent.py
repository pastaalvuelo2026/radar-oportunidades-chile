"""Descubrimiento por categoría sobre el motor de productos existente."""
import json
import os
import hashlib
import re
import time
import unicodedata
import uuid
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse
from urllib.request import urlopen

import agent
from analysis_product import analyze, visible_sales, UNKNOWN
import selection_policy as policy

CATEGORY_SOURCES = ("category_ranking", "category_sample")
FINALISTS = 5


def is_category_url(url):
    p = urlparse(url)
    if re.search(r"/p/MLC\d+", p.path, re.I):
        return False
    return (p.hostname == "listado.mercadolibre.cl" or
            p.path.startswith(("/c/", "/mas-vendidos/")) or
            "_CategoryId_" in p.path or bool(set(parse_qs(p.query)) & {"categoryId", "category_id"}))


def category_input(url):
    p = urlparse(url)
    if p.scheme != "https" or p.hostname not in {
        "www.mercadolibre.cl", "mercadolibre.cl", "listado.mercadolibre.cl"
    } or p.username or p.password:
        raise ValueError("Se requiere un enlace HTTPS de categoría de Mercado Libre Chile")
    if re.search(r"/p/MLC\d+", p.path, re.I):
        raise ValueError("El enlace corresponde a un producto")
    match = re.search(r"(?:/|_|^)(MLC\d+)(?:/|_|$)", p.path, re.I)
    if not match:
        for key in ("categoryId", "category_id"):
            value = (parse_qs(p.query).get(key) or [""])[0]
            if re.fullmatch(r"MLC\d+", value, re.I):
                return value.upper(), []
    if match:
        return match.group(1).upper(), []
    parts = [v for v in p.path.split("/") if v]
    if p.hostname == "listado.mercadolibre.cl" or (parts and parts[0] == "c"):
        parts = parts[1:] if parts and parts[0] == "c" else parts
        parts = [v for v in parts if not v.startswith("_")]
        if parts and len(parts) <= 8:
            return None, parts
    raise ValueError("No se pudo identificar la categoría del enlace")


def slug(value):
    value = unicodedata.normalize("NFKD", str(value)).encode("ascii", "ignore").decode().lower()
    words = [w for w in re.findall(r"[a-z0-9]+", value) if w not in {"y", "e", "de", "del", "para"}]
    joined = "".join(words)
    return "mascotas" if joined == "animalesmascotas" else joined


def listing_url(url, category):
    parsed = urlparse(url)
    if parsed.hostname == "listado.mercadolibre.cl":
        return "https://listado.mercadolibre.cl" + parsed.path
    if parsed.path.startswith("/c/"):
        return "https://listado.mercadolibre.cl/" + parsed.path.removeprefix("/c/")
    with urlopen("https://api.mercadolibre.com/categories/" + category, timeout=15) as response:
        path = json.load(response).get("path_from_root") or []
    if not path:
        raise ValueError("Categoría sin ruta oficial para el listado")
    parts = []
    for node in path:
        name = unicodedata.normalize("NFKD", node["name"]).encode("ascii", "ignore").decode().lower()
        words = [w for w in re.findall(r"[a-z0-9]+", name) if w not in {"y", "de", "del", "para"}]
        part = "-".join(words)
        if node["id"] == "MLC1071" and node["name"] == "Mascotas":
            part = "animales-mascotas"
        parts.append(part)
    return "https://listado.mercadolibre.cl/" + "/".join(parts)


def resolve_from_sample(url, payload):
    from urllib.parse import unquote
    _, parts = category_input(url)
    wanted = [slug(unquote(p)) for p in parts if p not in ("nuevo", "usado")]
    if not wanted:
        raise ValueError("Ruta de categoría vacía")
    checked = set()
    for item in payload:
        leaf = item.get("category_id")
        if not isinstance(leaf, str) or not re.fullmatch(r"MLC\d+", leaf) or leaf in checked:
            continue
        checked.add(leaf)
        with urlopen("https://api.mercadolibre.com/categories/" + leaf, timeout=15) as response:
            path = json.load(response).get("path_from_root") or []
        pos = 0
        for node in path:
            if pos < len(wanted) and slug(node["name"]) == wanted[pos]:
                pos += 1
                if pos == len(wanted) and re.fullmatch(r"MLC\d+", node["id"]):
                    return node["id"]
        if len(checked) >= 8:
            break
    raise ValueError("No se pudo verificar la categoría en el árbol oficial")


def resolve_known_category(url):
    """Raíces verificadas por el árbol oficial. Otras rutas usan la muestra."""
    _, parts = category_input(url)
    if not parts or slug(parts[0]) != "mascotas":
        return None
    current = "MLC1071"
    for part in parts[1:]:
        if part in ("nuevo", "usado"):
            continue
        with urlopen("https://api.mercadolibre.com/categories/" + current, timeout=15) as response:
            children = json.load(response).get("children_categories") or []
        matches = [c["id"] for c in children if slug(c["name"]) == slug(part)]
        if len(matches) != 1:
            return None
        current = matches[0]
    return current


def bootstrap_category(db, run_id, url, provisional, deadline):
    row = agent.cached(db, provisional, "category_sample")
    if not row or not row["payload"]:
        actor, cap, _ = agent.ACTORS["category_sample"]
        agent.verify_pricing(actor)
        agent.reserve(db, run_id, cap, "category_sample:" + provisional)
        params = {"categories": [listing_url(url, provisional)], "site": "MLC",
                  "maxResults": 50, "includeDetails": True}
        run, payload = agent.extract(actor, params, cap, deadline)
        cost = agent.confirmed_cost(run, len(payload))
        row = agent.save_raw(db, run_id, provisional, "category_sample", run["id"], payload,
            agent.parse_date(run.get("finishedAt")) or datetime.now(timezone.utc), cost)
        if cost is not None:
            db.execute("""UPDATE research_runs SET reserved_usd=reserved_usd-%s,
                cost_usd=cost_usd+%s WHERE id=%s""", (cap, cost, run_id))
    category = resolve_from_sample(url, row["payload"])
    db.execute("UPDATE raw_results SET catalog_id=%s WHERE id=%s", (category, row["id"]))
    db.execute("UPDATE research_runs SET catalog_id=%s WHERE id=%s", (category, run_id))
    return category


def catalog_id(row):
    value = row.get("productId") or row.get("product_id")
    return value.upper() if isinstance(value, str) and re.fullmatch(r"MLC\d+", value, re.I) else None


def sponsored(row):
    return any(row.get(key) is True for key in ("isAd", "is_ad", "sponsored", "isSponsored"))


def select_finalists(ranking, sample, version=policy.CURRENT, previous_plan=None):
    """Conserva v1 para recuperar investigaciones ya iniciadas; v2 solo para nuevas."""
    candidates = {}
    for source, rows in (("ranking", ranking), ("search", sample)):
        for row in rows:
            if not isinstance(row, dict) or sponsored(row):
                continue
            catalog = catalog_id(row)
            if not catalog:
                continue
            entry = candidates.setdefault(catalog, {"catalog": catalog, "ranking_position": None,
                "search_position": None, "listing_position": None, "rating": None, "reviews_count": None, "rows": []})
            position = row.get("position")
            if isinstance(position, int) and not isinstance(position, bool) and position > 0:
                field = ("ranking_position" if source == "ranking" else
                         "search_position" if row.get("source") == "search" else "listing_position")
                old = entry[field]
                entry[field] = min(old, position) if old else position
            for dest, keys in (("rating", ("rating",)), ("reviews_count", ("reviews_count", "reviewsCount"))):
                for key in keys:
                    value = row.get(key)
                    if isinstance(value, (int, float)) and not isinstance(value, bool):
                        entry[dest] = max(entry[dest], value) if entry[dest] is not None else value
                        break
            entry["rows"].append(row)
            if source == "search":
                policy.attach_sample_evidence(entry, row)
    def priority(entry):
        return (entry["ranking_position"] or float("inf"),
                -(entry["reviews_count"] if entry["reviews_count"] is not None else -1),
                -(entry["rating"] if entry["rating"] is not None else -1),
                entry["search_position"] or entry["listing_position"] or float("inf"), entry["catalog"])
    if previous_plan:
        # Mantener IDs de la selección original incluso cuando una fuente ya no responde.
        # El resultado ya guardado nunca se sustituye por otro catálogo en una recuperación.
        entries = []
        for remembered in previous_plan[:FINALISTS]:
            catalog = remembered["catalog"]
            if catalog in {e["catalog"] for e in entries}:
                continue
            entry = candidates.get(catalog, {"catalog": catalog, "ranking_position": None,
                "search_position": None, "listing_position": None, "rating": None,
                "reviews_count": None, "rows": []})
            if version == policy.CURRENT:
                entry["selection_reason"] = remembered.get("reason", "selección previa conservada")
                entry["sales_evidence"] = remembered.get("sales_evidence")
            entries.append(entry)
        return entries
    return policy.select(candidates.values(), priority, FINALISTS, version)


def category_sample_summary(data, used, finalists, version=policy.CURRENT, selection_plan=None):
    """Actividad visible de la muestra, independiente de los cinco finalistas."""
    rows = {}
    for row in data.get("category_sample", []):
        if isinstance(row, dict) and row.get("id") and not sponsored(row):
            rows.setdefault(str(row["id"]), row)
    def quantity(row):
        evidence = policy.sample_counter(row)
        return evidence["counter"] if evidence is not None else None
    ordered = sorted((x for x in rows.values() if quantity(x) is not None),
                     key=lambda x: (-quantity(x), str(x["id"])))
    chosen = {x["catalog"] for x in finalists}
    summary = {"scope": "muestra de categoría, no ranking oficial ni ventas mensuales",
            "publications_observed": len(rows),
            "with_visible_sales": sum(visible_sales(x) != UNKNOWN for x in rows.values()),
            "source": next((x for x in used if x["source"] == "category_sample"), {}),
            "selector_version": version,
            "selection_plan": selection_plan if selection_plan is not None else [policy.selection_note(e) for e in finalists],
            "official_ranking_available": any(isinstance(x, dict) and catalog_id(x)
                and isinstance(x.get("position"), int) and x["position"] > 0
                for x in data.get("category_ranking", [])),
            "highest_reported_counters": [{"title": x.get("title"), "catalog": catalog_id(x),
                "listing": x["id"], "sold_text": visible_sales(x),
                "listing_position": x.get("position"), "finalist": catalog_id(x) in chosen or ("listing:" + str(x["id"])) in chosen}
                for x in ordered[:10]]}
    if version == policy.EVIDENCE_VERSION or os.getenv("FEATURE_SELECTION_AUDIT", "false").lower() == "true":
        from selection_audit import audit
        try:
            summary["selection_audit"] = audit(data.get("category_sample", []), finalists, version)
        except (TypeError, ValueError, KeyError):
            summary["selection_audit_limit"] = "Auditoría no disponible"
    return summary


def ranking_for(entry, category):
    if not entry["ranking_position"]:
        return []
    return [{"productId": entry["catalog"], "position": entry["ranking_position"],
             "rankingCategoryId": category,
             "itemId": next((r.get("itemId") for r in entry["rows"] if r.get("productId") == entry["catalog"]
                             and r.get("position") == entry["ranking_position"] and r.get("soldText")), None),
             "soldText": next((r.get("soldText") for r in entry["rows"] if r.get("productId") == entry["catalog"]
                               and r.get("position") == entry["ranking_position"] and r.get("soldText")), None)}]


def collect_category(db, run_id, category, url, deadline, previous_sources=(), min_captured_at=None):
    data, limitations, used = {}, [], []
    plans = (
        ("category_ranking", {"country": "CL", "mode": "best-sellers", "categoryIds": [category], "maxItems": 20}),
        ("category_sample", None),
    )
    for kind, params in plans:
        ref = next((x for x in previous_sources if x["source"] == kind), None)
        row = (db.execute("SELECT * FROM raw_results WHERE source=%s AND actor_run_id=%s",
                          (kind, ref["run_id"])).fetchone() if ref else
               agent.cached_since(db, category, kind, min_captured_at) if min_captured_at else
               agent.cached(db, category, kind))
        if row and min_captured_at and row["captured_at"] < min_captured_at:
            row = None
        # Una respuesta vacía no satisface el descubrimiento y no debe bloquear un reintento.
        if row and not row["payload"]:
            row = (agent.cached_since(db, category, kind, min_captured_at) if min_captured_at
                   else agent.cached(db, category, kind))
            if row and (not row["payload"] or (min_captured_at and row["captured_at"] < min_captured_at)):
                row = None
        reused = bool(row)
        if not row:
            if deadline and time.monotonic() > deadline - 35:
                limitations.append(kind + ": tiempo insuficiente")
                continue
            actor, cap, _ = agent.ACTORS[kind]
            reserved = False
            try:
                if kind == "category_sample":
                    params = {"categories": [listing_url(url, category)], "site": "MLC",
                              "maxResults": 50, "includeDetails": False}
                agent.verify_pricing(actor)
                agent.reserve(db, run_id, cap, kind + ":" + category)
                reserved = True
                run, payload = agent.extract(actor, params, cap, deadline)
                cost = agent.confirmed_cost(run, len(payload))
                row = agent.save_raw(db, run_id, category, kind, run["id"], payload,
                    agent.parse_date(run.get("finishedAt")) or datetime.now(timezone.utc), cost)
                if cost is not None:
                    db.execute("""UPDATE research_runs SET reserved_usd=reserved_usd-%s,
                        cost_usd=cost_usd+%s WHERE id=%s""", (cap, cost, run_id))
                else:
                    limitations.append(kind + ": costo pendiente, reserva retenida")
                if not payload:
                    limitations.append(kind + ": fuente sin publicaciones")
            except Exception as exc:
                limitations.append(kind + ": " + type(exc).__name__)
                continue
        data[kind] = row["payload"]
        if kind == "category_ranking" and not any(
                isinstance(x, dict) and catalog_id(x) and isinstance(x.get("position"), int)
                and x["position"] > 0 for x in row["payload"]):
            limitations.append("Ranking oficial no disponible: la fuente no entregó posiciones verificables")
        used.append({"source": kind, "run_id": row["actor_run_id"], "captured_at": str(row["captured_at"]),
                     "acquisition": "reutilizada" if reused else "nueva extracción"})
    return data, limitations, used


def listing_rank_evidence(rows, category, listing):
    """Ranking por publicación de Omkar: solo fuente, categoría e ID exactos."""
    matches = [r for r in rows if isinstance(r, dict) and r.get("source") == "best_sellers"
               and r.get("site") == "MLC" and r.get("input") == category
               and r.get("id") == listing and not sponsored(r)
               and type(r.get("position")) is int and 1 <= r["position"] <= 20]
    positions = {r["position"] for r in matches}
    return next(iter(positions)) if len(positions) == 1 else None


def listing_ranking_backup(db, run_id, category, deadline, previous_sources=()):
    """Fuente complementaria; nunca altera el plan de selección ni el seguimiento programado."""
    kind = "listing_ranking_backup"
    ref = next((x for x in previous_sources if x["source"] == kind), None)
    row = (db.execute("SELECT * FROM raw_results WHERE source=%s AND actor_run_id=%s",
                      (kind, ref["run_id"])).fetchone() if ref else agent.cached(db, category, kind))
    reused = bool(row)
    if not row:
        if deadline and time.monotonic() > deadline - 55:
            return [], None, "Sin tiempo para ranking complementario"
        actor, cap, _ = agent.ACTORS[kind]
        try:
            agent.verify_pricing(actor)
            agent.reserve(db, run_id, cap, kind + ":" + category)
            run, payload = agent.extract(actor, {"bestSellerCategories": [category],
                "site":"MLC", "maxResults":20, "includeDetails":False}, cap, deadline)
            cost = agent.confirmed_cost(run, len(payload))
            row = agent.save_raw(db, run_id, category, kind, run["id"], payload,
                agent.parse_date(run.get("finishedAt")) or datetime.now(timezone.utc), cost,
                scope="ranking por publicación observado")
            if cost is not None:
                db.execute("""UPDATE research_runs SET reserved_usd=reserved_usd-%s,
                    cost_usd=cost_usd+%s WHERE id=%s""", (cap, cost, run_id))
        except Exception as exc:
            return [], None, "Ranking complementario: " + type(exc).__name__
    return row["payload"], {"source": kind, "run_id": row["actor_run_id"],
                             "captured_at": str(row["captured_at"]),
                             "acquisition": "reutilizada" if reused else "nueva extracción"}, None


def analyze_stored(db, catalog, data, refs=()):
    from review_scope import commercial_history
    reference = datetime.now(timezone.utc)
    review_data, single_capture = commercial_history(db, catalog, refs, reference)
    listings = db.execute("""SELECT data FROM listing_snapshots WHERE catalog_id=%s AND scope='publicación'
                             ORDER BY captured_at DESC""", (catalog,)).fetchall()
    unique = {}
    for item in listings:
        x = item["data"]
        unique.setdefault(x.get("id"), x)
    return analyze(catalog, list(unique.values()), review_data, data.get("ranking"), data.get("trends"),
                   now=reference, observed_comparable=single_capture,
                   source_data=data)


def reconcile_failed_runs(db, run_id, results):
    """Liquida reservas de actores fallidos solo con costo confirmado por Apify."""
    receipts = []
    for catalog, item in results.items():
        for issue in item.get("limitations", []):
            match = re.match(r"^(\w+): RuntimeError Ejecución sin completar: ([A-Za-z0-9]+) (TIMED-OUT|FAILED|ABORTED)", issue)
            if not match or match.group(1) not in agent.ACTORS:
                continue
            kind, actor_run, _ = match.groups()
            source = "receipt_" + kind
            if db.execute("SELECT id FROM raw_results WHERE source=%s AND actor_run_id=%s",
                          (source, actor_run)).fetchone():
                continue
            try:
                run = agent.request("actor-runs/" + actor_run)["data"]
                cost = agent.confirmed_cost(run)
                if run["status"] not in ("TIMED-OUT", "FAILED", "ABORTED") or cost is None:
                    continue
                cap = agent.ACTORS[kind][1]
                payload = {k: run.get(k) for k in ("id", "status", "startedAt", "finishedAt", "usageTotalUsd")}
                # Inserción y liquidación se realizan en una sola sentencia.
                db.execute("""WITH receipt AS (
                    INSERT INTO raw_results(id,research_id,catalog_id,source,actor_run_id,captured_at,
                        scope,certainty,cost_usd,payload)
                    SELECT %s,%s,%s,%s,%s,now(),'ejecución fallida','costo informado',%s,%s::jsonb
                    FROM research_runs WHERE id=%s AND reserved_usd >= %s
                    ON CONFLICT (source,actor_run_id) DO NOTHING RETURNING id
                ) UPDATE research_runs SET reserved_usd=reserved_usd-%s::numeric,
                    cost_usd=cost_usd+%s::numeric WHERE id=%s AND EXISTS (SELECT 1 FROM receipt)""",
                    (uuid.uuid4(), run_id, catalog, source, actor_run, cost, json.dumps([payload]),
                     run_id, cap, cap, cost, run_id))
                receipts.append({"run_id": actor_run, "cost_usd": cost})
            except Exception:
                # La reserva sigue vigente mientras no se confirme el costo.
                continue
    return receipts


def run_category(url=None, run_id=None, deadline=None):
    with agent.connect() as db:
        agent.initialize(db)
        agent.seed_known_costs(db)
        if run_id:
            run_id = uuid.UUID(str(run_id))
            row = db.execute("SELECT * FROM research_runs WHERE id=%s", (run_id,)).fetchone()
            if row and row["details"].get("kind") == "listing":
                from listing_agent import resume_listing
                return resume_listing(db, row)
            if not row or row["details"].get("kind") != "category":
                raise ValueError("Investigación de categoría inexistente")
            url, category = row["url"], row["catalog_id"]
            claimed = db.execute("""UPDATE research_runs SET status='running',
                details=jsonb_set(details,'{lease_until}',to_jsonb((now()+interval '300 seconds')::text))
                WHERE id=%s AND (status <> 'running' OR
                  coalesce((details->>'lease_until')::timestamptz, 'epoch') < now()) RETURNING id""",
                (run_id,)).fetchone()
            if not claimed:
                return {"run_id": str(run_id), "technical_status": "running", "retry": True}
        else:
            category, _ = category_input(url)
            if not category:
                category = resolve_known_category(url)
            if not category:
                known = db.execute("""SELECT catalog_id FROM research_runs WHERE url=%s
                    AND details->>'kind'='category' AND catalog_id LIKE 'MLC%%'
                    ORDER BY started_at DESC LIMIT 1""", (url,)).fetchone()
                category = known["catalog_id"] if known else "url:" + hashlib.sha256(url.encode()).hexdigest()
            prior = db.execute("""SELECT id,status,details->>'selector_version' AS selector_version FROM research_runs WHERE catalog_id=%s
                AND details->>'kind'='category'
                AND started_at > now()-interval '24 hours' ORDER BY started_at DESC LIMIT 1""",
                (category,)).fetchone()
            selector = ((policy.EVIDENCE_VERSION if os.getenv("FEATURE_EVIDENCE_SELECTOR", "true").lower() == "true"
                         else "ranking-ventas-resenas-v3") if os.getenv("FEATURE_LISTING_ANALYSIS", "false").lower() == "true"
                        else policy.CURRENT)
            # Una ejecución activa conserva su plan. Un método nuevo inicia su propia investigación.
            if policy.should_resume(prior) and (prior["status"] == "running" or
                    (prior["selector_version"] or policy.LEGACY) == selector):
                return run_category(run_id=prior["id"], deadline=deadline)
            run_id = uuid.uuid4()
            db.execute("""INSERT INTO research_runs(id,catalog_id,url,status,details)
                VALUES (%s,%s,%s,'running',%s::jsonb)""",
                       (run_id, category, url, json.dumps({"kind": "category", "selector_version": selector, "lease_until":
                  datetime.fromtimestamp(datetime.now(timezone.utc).timestamp() + 300, timezone.utc).isoformat()})))
        previous = db.execute("SELECT details FROM research_runs WHERE id=%s", (run_id,)).fetchone()["details"]
        try:
            agent.mark_progress(db, run_id, "discovery")
            if category.startswith("url:"):
                category = bootstrap_category(db, run_id, url, category, deadline)
            receipts = previous.get("receipts", []) + reconcile_failed_runs(db, run_id, previous.get("results", {}))
            data, limitations, used = collect_category(db, run_id, category, url, deadline, previous.get("sources", []))
            selector_version = previous.get("selector_version") or policy.LEGACY
            pinned = previous.get("selection_plan") or [{"catalog": c} for c in previous.get("finalists", [])]
            selection_sources = (previous.get("selection_sources") or previous.get("sources", [])) if pinned else used
            if selector_version in ("ranking-ventas-resenas-v3", policy.EVIDENCE_VERSION):
                from selection_audit import category_entries, selection_note
                finalists = category_entries(data.get("category_ranking", []), data.get("category_sample", []),
                    pinned if pinned or "selection_plan" in previous else None, version=selector_version)
                selection_plan = pinned or [selection_note(e) for e in finalists]
            else:
                finalists = select_finalists(data.get("category_ranking", []), data.get("category_sample", []),
                                             version=selector_version, previous_plan=pinned)
                selection_plan = (pinned if pinned else [policy.selection_note(e) for e in finalists])
            # El respaldo enriquece identidades ya seleccionadas. Nunca participa en la selección.
            import ranking_cascade as rank_cascade
            primary_rows = data.get("category_ranking", [])
            def subject(entry):
                return (entry.get("subject_type") or "catalog", entry.get("subject_id") or entry.get("catalog"))
            def primary_position(entry):
                return rank_cascade.primary_position(primary_rows, category, *subject(entry))
            sleep_rows = []
            has_sleep = any(x.get("source") == rank_cascade.SOURCE for x in previous.get("sources", []))
            enabled = os.getenv("FEATURE_SLEEPMODE_RANKING", "false").lower() == "true"
            if finalists and ((enabled and any(primary_position(e) is None for e in finalists)) or has_sleep):
                sleep_rows, sleep_ref, sleep_issue = rank_cascade.capture(
                    db, run_id, category, deadline, previous.get("sources", []))
                if sleep_ref:
                    used.append(sleep_ref)
                if sleep_issue:
                    limitations.append(sleep_issue)
                if sleep_ref and not sleep_rows:
                    limitations.append("Sleepmode sin posiciones de identidad verificable")
            def sleep_position(entry):
                return rank_cascade.position_for(sleep_rows, *subject(entry))
            # Copiar fuentes de selección para que el respaldo no se atribuya al selector.
            selection_sources = list(selection_sources)
            # Enriquecer únicamente publicaciones ya seleccionadas; preservar selección y recuperación.
            backup_rows = []
            has_backup = any(x.get("source") == "listing_ranking_backup" for x in previous.get("sources", []))
            if selector_version in ("ranking-ventas-resenas-v3", policy.EVIDENCE_VERSION) and (not pinned or has_backup or enabled or has_sleep) and any(
                    (subject(e)[0] == "listing" or enabled or has_sleep) and sleep_position(e) is None
                    and primary_position(e) is None for e in finalists):
                backup_rows, backup_ref, backup_issue = listing_ranking_backup(
                    db, run_id, category, deadline, previous.get("sources", []))
                if backup_ref:
                    used.append(backup_ref)
                if backup_issue:
                    limitations.append(backup_issue)
            discovery_summary = category_sample_summary(data, used, finalists, selector_version, selection_plan)
            backup_positions = {e["subject_id"]: position for e in finalists
                if e.get("subject_type") == "listing"
                and (position := listing_rank_evidence(backup_rows, category, e["subject_id"])) is not None}
            if backup_positions:
                discovery_summary["listing_ranking_backup"] = backup_positions
                limitations = [x for x in limitations if x != "Ranking oficial no disponible: la fuente no entregó posiciones verificables"]
                limitations.append("Ranking principal sin posiciones verificables; Omkar confirma posiciones de publicaciones identificadas")
            discovery_summary["selection_sources"] = selection_sources
            if selector_version == policy.EVIDENCE_VERSION:
                discovery_summary["commercial_selection_status"] = ("finalistas para profundizar" if finalists else
                    "evidencia comercial insuficiente en la muestra")
            elif not finalists:
                limitations.append("Sin catálogos identificados en las fuentes disponibles")
            old_sources = {(x["source"], x["run_id"]) for x in previous.get("sources", [])}
            new_sources = {(x["source"], x["run_id"]) for x in used}
            results = previous.get("results", {}) if old_sources == new_sources else {}
            selected_ids = {e["catalog"] for e in finalists}
            results = {c: item for c, item in results.items() if c in selected_ids}
            # Guardar el plan antes de enriquecer, para reanudar con los mismos IDs.
            checkpoint = dict(previous, kind="category", category=category, receipts=receipts,
                              finalists=[e["catalog"] for e in finalists], results=results,
                              selector_version=selector_version, selection_plan=selection_plan,
                              selection_sources=selection_sources,
                              sources=used, limitations=limitations, category_sample_summary=discovery_summary)
            db.execute("UPDATE research_runs SET details=(%s::jsonb || jsonb_build_object('capture_claims',coalesce(details->'capture_claims','{}'::jsonb))) WHERE id=%s",
                       (json.dumps(checkpoint, ensure_ascii=False), run_id))
            for entry in finalists:
                catalog = entry["catalog"]
                if catalog in results and entry.get("subject_type") == "listing" and (
                        os.getenv("FEATURE_LISTING_REVIEWS", "false").lower() != "true" or
                        results[catalog].get("analysis", {}).get("listing_review_evidence")):
                    continue
                if catalog in results and not agent.technical_issues(results[catalog].get("limitations") or []):
                    continue
                if selector_version in ("ranking-ventas-resenas-v3", policy.EVIDENCE_VERSION) and entry["subject_type"] == "listing":
                    agent.mark_progress(db, run_id, "finalists", len(results), len(finalists))
                    if deadline and time.monotonic() > deadline - 40:
                        limitations.append("Tiempo insuficiente para completar finalistas; recuperar por ID")
                        break
                    from selection_audit import listing_analysis
                    try:
                        result = listing_analysis(entry, next((x for x in used if x["source"] == "category_sample"), {}))
                    except ValueError:
                        limitations.append("Publicación sin captura original: " + entry["subject_id"])
                        continue
                    result["category"] = category
                    review_refs, review_issues = [], ["Reseñas de publicación no verificadas"]
                    before_cost = db.execute("SELECT cost_usd FROM research_runs WHERE id=%s", (run_id,)).fetchone()["cost_usd"]
                    if os.getenv("FEATURE_LISTING_REVIEWS", "false").lower() == "true":
                        from listing_reviews import enrich
                        result, review_refs, review_issues = enrich(
                            db, run_id, entry["subject_id"], result, deadline)
                    position = primary_position(entry)
                    if position is not None:
                        result["ranking_position"] = position
                        result["ranking_category"] = category
                    elif (position := sleep_position(entry)) is not None:
                        result["ranking_position"] = position
                        result["ranking_category"] = category
                        result["ranking_evidence_source"] = "Sleepmode"
                        result["ranking_certainty"] = "posición informada por el actor"
                    elif backup_rows:
                        position = rank_cascade.omkar_position(backup_rows, category, *subject(entry))
                        if position is not None:
                            result["ranking_position"] = position
                            result["ranking_category"] = category
                            result["ranking_evidence_source"] = "Omkar"
                            result["ranking_certainty"] = "posición informada por el actor"
                    from exact_competition import enrich as enrich_sellers
                    enrich_sellers(db, run_id, catalog, result, review_refs, deadline, acquire=False)
                    after_cost = db.execute("SELECT cost_usd FROM research_runs WHERE id=%s", (run_id,)).fetchone()["cost_usd"]
                    results[catalog] = {"analysis": result, "sources": used + review_refs, "cost_usd": float(after_cost - before_cost),
                        "limitations": review_issues}
                    db.execute("""UPDATE research_runs SET details=jsonb_set(details,'{results}',%s::jsonb)
                                  WHERE id=%s""", (json.dumps(results, ensure_ascii=False), run_id))
                    continue
                done = sum(1 for item in results.values() if not item.get("limitations"))
                agent.mark_progress(db, run_id, "finalists", done, len(finalists))
                if deadline and time.monotonic() > deadline - 40:
                    limitations.append("Tiempo insuficiente para completar finalistas; recuperar por ID")
                    break
                product_url = "https://www.mercadolibre.cl/p/" + catalog
                resolved, sources, issues, product_used = agent.collect(
                    db, run_id, catalog, product_url, deadline, ranking_override=(ranking_for(entry, category) if primary_position(entry) is not None else []),
                    include_trends=False)
                if resolved != catalog:
                    issues.append("Identidad de catálogo distinta de la seleccionada")
                from market_context import safe_enrich
                title = next((x.get("title") for x in sources.get("products", [])
                              if x.get("product_id") == resolved), None)
                context, _ = safe_enrich(db, run_id, resolved, title, deadline)
                product_used += [{"source": x["source"], "run_id": x["actor_run_id"],
                                  "captured_at": x.get("captured_at"),
                                  "acquisition": "reutilizada" if x.get("reused") else "nueva extracción"}
                                 for x in context.get("sources", [])]
                result = analyze_stored(db, resolved, sources, product_used)
                if primary_position(entry) is None and (position := sleep_position(entry)) is not None:
                    result["ranking_position"] = position
                    result["ranking_category"] = category
                    result["ranking_evidence_source"] = "Sleepmode"
                    result["ranking_certainty"] = "posición informada por el actor"
                elif primary_position(entry) is None and backup_rows:
                    position = rank_cascade.omkar_position(backup_rows, category, *subject(entry))
                    if position is not None:
                        result["ranking_position"] = position
                        result["ranking_category"] = category
                        result["ranking_evidence_source"] = "Omkar"
                        result["ranking_certainty"] = "posición informada por el actor"

                from activity_evidence import catalog_activity
                result["catalog_activity_evidence"] = catalog_activity(
                    resolved, sources, product_used, result["analysis_reference_at"])
                from exact_competition import enrich as enrich_sellers
                enrich_sellers(db, run_id, catalog, result, product_used, deadline)
                result["market_context"] = context
                result["category"] = category
                result["selection_evidence"] = {"selector_version": selector_version,
                    **next((e for e in selection_plan if e["catalog"] == catalog), {"catalog": catalog}),
                    "sources": selection_sources}
                result["search_position"] = entry["search_position"]
                result["listing_position"] = entry["listing_position"]
                full = [x.get("is_full") if isinstance(x.get("is_full"), bool)
                        else x.get("shipping_logistic_type") == "fulfillment"
                        for x in sources.get("products", [])
                        if isinstance(x.get("is_full"), bool) or x.get("shipping_logistic_type")]
                result["full_observed"] = any(full) if full else "no sé"
                sellers = {}
                for row in entry["rows"]:
                    seller = row.get("sellerId") or row.get("seller_id") or row.get("sellerName") or row.get("seller_name")
                    listing = row.get("itemId") or row.get("id")
                    if seller and listing:
                        sellers.setdefault(str(seller), set()).add(str(listing))
                total = sum(len(v) for v in sellers.values())
                result["sample_concentration"] = ({"sellers": len(sellers), "listings": total,
                    "largest_share_observed_pct": round(max(map(len, sellers.values())) / total * 100, 2)}
                    if total else "no sé")
                cost_row = db.execute("""SELECT coalesce(sum(cost_usd),0) AS cost FROM raw_results
                    WHERE research_id=%s AND catalog_id=%s""", (run_id, resolved)).fetchone()
                if not any("Tiempo insuficiente" in issue or "TimeoutError" in issue for issue in issues):
                    results[catalog] = {"analysis": result, "limitations": issues, "sources": product_used,
                                        "cost_usd": float(cost_row["cost"])}
                else:
                    limitations.append("Tiempo insuficiente para " + catalog + "; recuperar por ID")
                details = {"kind": "category", "category": category, "results": results, "receipts": receipts,
                    "finalists": [e["catalog"] for e in finalists], "limitations": limitations,
                    "selector_version": selector_version, "selection_plan": selection_plan,
                    "selection_sources": selection_sources,
                    "sources": used, "category_sample_summary": discovery_summary, "lease_until": previous.get("lease_until")}
                db.execute("UPDATE research_runs SET details=(%s::jsonb || jsonb_build_object('capture_claims',coalesce(details->'capture_claims','{}'::jsonb))) WHERE id=%s",
                           (json.dumps(details, ensure_ascii=False), run_id))
                if catalog not in results:
                    break
            limitations = agent.technical_issues(limitations)
            for item in results.values():
                item["limitations"] = agent.technical_issues(item.get("limitations") or [])
            cost = db.execute("SELECT cost_usd,reserved_usd FROM research_runs WHERE id=%s", (run_id,)).fetchone()
            agent.mark_progress(db, run_id, "sheets",
                                sum(1 for item in results.values() if not item.get("limitations")), len(finalists))
            for catalog, item in results.items():
                is_listing = item["analysis"].get("subject_type") == "listing"
                product_url = ("https://articulo.mercadolibre.cl/MLC-" + item["analysis"]["subject_id"][3:]
                               if is_listing else "https://www.mercadolibre.cl/p/" + catalog)
                radar, _ = agent.sheet_rows(catalog, product_url,
                    {}, item["analysis"], run_id, item["sources"], item["limitations"], 0)
                radar += [category, item["analysis"].get("search_position") or "no sé",
                          item["analysis"].get("full_observed", "no sé"),
                          json.dumps(item["analysis"].get("sample_concentration"), ensure_ascii=False),
                          item.get("cost_usd", "no sé"), item["analysis"].get("listing_position") or "no sé",
                          item["analysis"].get("momentum_observed", "no sé"),
                          item["analysis"].get("momentum_validated", "no sé"),
                          json.dumps(item["analysis"].get("daily_observed"), ensure_ascii=False),
                          json.dumps(item["analysis"].get("weekly_observed"), ensure_ascii=False)]
                try:
                    agent.publish(radar, [str(run_id), datetime.now(timezone.utc).isoformat(),
                        json.dumps(used), float(cost["cost_usd"]), "categoría",
                        "; ".join(limitations), "Pendiente"],
                        context_updates={catalog: item["analysis"].get("market_context", {})})
                except Exception as exc:
                    limitations.append("Google Sheets: " + type(exc).__name__)
                    break
            if not results:
                try:
                    agent.publish(None, [str(run_id), datetime.now(timezone.utc).isoformat(),
                        json.dumps(used), float(cost["cost_usd"]),
                        "categoría sin finalistas" if selector_version == policy.EVIDENCE_VERSION and not limitations else "categoría parcial",
                        "; ".join(limitations), "Pendiente"])
                except Exception as exc:
                    limitations.append("Google Sheets: " + type(exc).__name__)
            complete = (len(results) == len(finalists) and (bool(finalists) or selector_version == policy.EVIDENCE_VERSION) and not limitations
                        and all(not x["limitations"] for x in results.values()))
            status = "complete" if complete else "partial"
            details = {"kind": "category", "category": category, "results": results, "receipts": receipts,
                "selector_version": selector_version, "selection_plan": selection_plan,
                "selection_sources": selection_sources,
                "finalists": [e["catalog"] for e in finalists], "limitations": limitations, "sources": used,
                "category_sample_summary": discovery_summary}
            db.execute("""UPDATE research_runs SET status=%s,finished_at=now(),details=(%s::jsonb || jsonb_build_object('capture_claims',coalesce(details->'capture_claims','{}'::jsonb))) WHERE id=%s""",
                       (status, json.dumps(details, ensure_ascii=False), run_id))
            return {"run_id": str(run_id), "category": category, "technical_status": status,
                "finalists": list(results), "cost_usd": str(cost["cost_usd"]),
                "reserved_usd": str(cost["reserved_usd"]), "limitations": limitations,
                "category_sample_summary": discovery_summary}
        except Exception as exc:
            db.execute("""UPDATE research_runs SET status='partial',finished_at=now(),
                details=jsonb_set(details,'{error_type}',to_jsonb(%s::text)) WHERE id=%s""",
                (type(exc).__name__, run_id))
            return {"run_id": str(run_id), "technical_status": "partial", "error": type(exc).__name__,
                    "limitations": ["Recuperar por ID cuando la fuente esté disponible"]}


def dry_run(url):
    category, parts = category_input(url)
    if not category:
        category = resolve_known_category(url)
    hits = {}
    import os
    if category and os.environ.get("DATABASE_URL"):
        with agent.connect() as db:
            for kind in CATEGORY_SOURCES:
                row = agent.cached(db, category, kind)
                hits[kind] = bool(row and row["payload"])
    return {"category": category or "pendiente de resolución", "path": parts,
            "category_sources": [{"actor": agent.ACTORS[k][0], "cache": hits.get(k, "no sé"),
                                  "maxTotalChargeUsd": 0 if hits.get(k) else agent.ACTORS[k][1]}
                                 for k in CATEGORY_SOURCES],
            "max_finalists": FINALISTS, "shared_max_usd": agent.RUN_CAP, "monthly_cap": agent.MONTH_CAP,
            "network_extractions": False, "note": "Si falta ID, se verifica con una muestra Omkar y el árbol oficial. El límite compartido incluye finalistas."}
