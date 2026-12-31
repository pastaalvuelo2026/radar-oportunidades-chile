"""Contexto comercial adicional. No participa en la selección ni en el momentum."""
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from statistics import median
from urllib.parse import urlencode, urlparse, parse_qs
import json
import re
import unicodedata
import uuid

UNKNOWN = "no sé"
METHODOLOGY = "contexto-concepto-v1"

# Vocabulario controlado para evitar que marcas, SKU y colores definan la consulta.
CONCEPTS = [
    ("aspiradora-robot", r"\baspiradora\b.*\brobot\b|\brobot\b.*\baspiradora\b",
     ["aspiradora robot", "robot aspirador"], "limpieza del hogar"),
    ("licuadora", r"\blicuadora\b", ["licuadora de vaso", "licuadora de cocina"], "electrodomésticos de cocina"),
    ("freidora-aire", r"\bfreidora\b.*\b(aire|air fryer)\b",
     ["freidora de aire", "freidora sin aceite"], "electrodomésticos de cocina"),
    ("aspiradora", r"\baspiradora\b", ["aspiradora para el hogar", "aspiradora de polvo"], "limpieza del hogar"),
    ("organizador-cocina", r"\borganizador\b.*\bcocina\b",
     ["organizador de cocina", "organizador para cocina"], "organización del hogar"),
    ("soporte-celular-auto", r"\bsoporte\b.*\b(celular|telefono)\b.*\b(auto|automovil|coche)\b",
     ["soporte de celular para auto", "soporte de teléfono para auto"], "accesorios para auto"),
]


def clean(value):
    return " ".join(re.findall(r"[a-z]+|[0-9]+", "".join(
        c for c in unicodedata.normalize("NFKD", str(value or "").lower())
        if not unicodedata.combining(c))))


def concept_for(title):
    t = clean(title)
    if re.search(r"\b(cortadora|cortador|maquina|clipper)\b", t) and re.search(
            r"\b(pelo|peluqueria|esquiladora)\b", t) and re.search(r"\b(mascotas?|perros?|gatos?|canina)\b", t):
        return {"key": "cortadora-pelo-mascotas", "scope": "concepto",
                "terms": ["máquina para cortar pelo de perros", "cortadora de pelo para mascotas",
                          "cortadora de pelo para perros"],
                "searches": ["cortadora de pelo para mascotas", "máquina corta pelo perros",
                             "cortadora pelo perros gatos"], "category_term": "peluquería canina"}
    if re.search(r"\b(shampoo|champu|shampo|jabon)\b", t) and re.search(r"\b(perros?|gatos?|mascotas?)\b", t):
        return {"key": "champu-mascotas", "scope": "concepto",
                "terms": ["champú para perros", "champú para mascotas", "champú para perros y gatos"],
                "searches": ["shampoo para perros y gatos", "champú para mascotas"],
                "category_term": "higiene de mascotas"}
    if re.search(r"\b(cepillo|cepillos)\b", t) and re.search(r"\b(perros?|gatos?|mascotas?)\b", t):
        return {"key": "cepillo-pelo-mascotas", "scope": "concepto",
                "terms": ["cepillo para perros", "cepillo de pelo para mascotas", "cepillo para gatos"],
                "searches": ["cepillo para mascotas", "cepillo pelo perros gatos"],
                "category_term": "peluquería canina"}
    for key, pattern, terms, category in CONCEPTS:
        if re.search(pattern, t):
            return {"key": key, "scope": "concepto", "terms": terms, "searches": terms,
                    "category_term": category, "pattern": pattern}
    return None


def comparable(row, concept):
    t = clean(row.get("title"))
    if not row.get("id") or not t:
        return False
    if concept["key"] == "cortadora-pelo-mascotas":
        if re.search(r"\b(repuesto|repuestos|cuchilla|cuchillas|aceite|cargador|adaptador|funda|cable|patas|nariz|orejas|aspiradora)\b", t):
            return False
        return bool(re.search(r"\b(cortadora|cortador|maquina|esquiladora|clipper|cortapelo|cortapelos)\b", t)
                    and re.search(r"\b(pelo|peluqueria|peladora|cortapelo|cortapelos)\b", t)
                    and re.search(r"\b(mascotas?|perros?|gatos?|canina)\b", t))
    if concept["key"] == "champu-mascotas":
        return bool(re.search(r"\b(shampoo|champu|shampo)\b", t)
                    and re.search(r"\b(perros?|gatos?|mascotas?)\b", t))
    if concept["key"] == "cepillo-pelo-mascotas":
        return bool(re.search(r"\b(cepillo|cepillos)\b", t)
                    and re.search(r"\b(perros?|gatos?|mascotas?)\b", t))
    if concept.get("pattern"):
        if re.search(r"\b(repuesto|repuestos|funda|cable|adaptador|accesorio)\b", t):
            return False
        return bool(re.search(concept["pattern"], t))
    return False


def competition_stats(rows):
    unique = {}
    for x in rows:
        if isinstance(x, dict) and x.get("id"):
            unique.setdefault(str(x["id"]), x)
    items = list(unique.values())
    sellers = Counter(str(x["seller_id"]) for x in items if x.get("seller_id"))
    names = Counter(clean(x["seller_name"]) for x in items if x.get("seller_name") and not x.get("seller_id"))
    prices = [x["price"] for x in items if x.get("currency") == "CLP"
              and isinstance(x.get("price"), (int, float)) and x["price"] > 0]
    def flag(keys):
        vals = [next((x[k] for k in keys if isinstance(x.get(k), bool)), None) for x in items]
        known = [v for v in vals if v is not None]
        return {"pct": round(100 * sum(known) / len(known), 2) if known else UNKNOWN,
                "known": len(known)}
    identified = sum(sellers.values())
    top = sorted(sellers.values(), reverse=True)
    return {"publications": len(items), "unique_sellers": len(sellers) if identified else UNKNOWN,
            "seller_coverage_pct": round(100 * identified / len(items), 2) if items else UNKNOWN,
            "top1_pct": round(100 * top[0] / identified, 2) if identified else UNKNOWN,
            "top3_pct": round(100 * sum(top[:3]) / identified, 2) if identified else UNKNOWN,
            "concentration_denominator": "publicaciones con vendedor identificado",
            "names_without_id": {"distinct": len(names) if names else UNKNOWN,
                "publications": sum(names.values()), "scope": "nombres observados sin ID, identidad provisional"},
            "min_clp": min(prices) if prices else UNKNOWN, "median_clp": median(prices) if prices else UNKNOWN,
            "max_clp": max(prices) if prices else UNKNOWN, "prices_known": len(prices),
            "full": flag(("is_fulfillment", "is_full")), "sponsored": flag(("is_ad", "isAd"))}


def catalog_rows(catalog, rows):
    """Las ofertas heredan el catálogo solo del registro padre identificado."""
    result = {}
    for x in rows:
        if not isinstance(x, dict) or x.get("product_id") != catalog:
            continue
        if x.get("id"):
            current = result.setdefault(str(x["id"]), dict(x))
            for field in ("seller_id", "seller_name", "price", "currency", "is_fulfillment", "is_ad"):
                if current.get(field) is None and x.get(field) is not None:
                    current[field] = x[field]
        for offer in x.get("offers") or []:
            if not isinstance(offer, dict) or offer.get("product_id", catalog) != catalog:
                continue
            listing = offer.get("id") or offer.get("item_id") or offer.get("itemId")
            if listing:
                result.setdefault(str(listing), dict(offer, id=listing, product_id=catalog,
                    seller_id=offer.get("seller_id") or offer.get("sellerId"),
                    currency=offer.get("currency") or x.get("currency")))
    return list(result.values())


def trends_summary(row, scope, days=90, now=None):
    now = now or datetime.now(timezone.utc)
    points = row.get("interestOverTime_timelineData") or []
    valid = {}
    for p in points:
        try:
            t, value = int(p["time"]), float(p["value"][0])
            if any(p.get("hasData") or []) and 0 <= (now.timestamp() - t) / 86400 <= days:
                valid[t] = value
        except (ValueError, TypeError, KeyError, IndexError):
            continue
    ordered = sorted(valid.items())
    # La serie puede ser diaria o semanal. Exigir extensión temporal y señal no nula.
    span = (ordered[-1][0] - ordered[0][0]) / 86400 if len(ordered) > 1 else 0
    minimum = 6 if days == 90 else 12
    sufficient = (len(ordered) >= minimum and span >= days * .65 and bool(points)
                  and len(ordered) / len(points) >= .70 and any(v > 0 for _, v in ordered))
    direction, delta = "no evaluable", None
    if sufficient:
        mid = len(ordered) // 2
        first = sum(v for _, v in ordered[:mid]) / mid
        last = sum(v for _, v in ordered[mid:]) / (len(ordered) - mid)
        if first > 0:
            delta = round((last / first - 1) * 100, 2)
            direction = "sube" if delta > 15 else "baja" if delta < -15 else "estable"
    return {"scope": scope, "days": days, "direction": direction, "points": len(ordered),
            "points_total": len(points), "valid_fraction_pct": round(100 * len(ordered) / len(points), 2) if points else UNKNOWN,
            "span_days": round(span, 1), "change_relative_pct": delta,
            "confidence": "baja" if direction != "no evaluable" else "insuficiente"}


def key_for(value):
    return "context:" + sha256(value.encode("utf-8")).hexdigest()[:32]


def compatible_context(previous, current):
    """Una comparación temporal exige igual método, catálogo y concepto."""
    return bool(previous.get("methodology") and previous.get("methodology") == current.get("methodology")
                and previous.get("catalog") and previous.get("catalog") == current.get("catalog")
                and previous.get("concept") and previous.get("concept") == current.get("concept"))


def context_baseline(db, run_id, catalog, concept):
    row = db.execute("""SELECT id FROM research_runs WHERE
        (details->'results'->%s::text->>'methodology'=%s
         AND details->'results'->%s::text->>'concept'=%s)
        OR (catalog_id=%s AND details->'analysis'->'market_context'->>'methodology'=%s
            AND details->'analysis'->'market_context'->>'concept'=%s)
        OR (details->'results'->%s::text->'analysis'->'market_context'->>'methodology'=%s
            AND details->'results'->%s::text->'analysis'->'market_context'->>'concept'=%s)
        ORDER BY started_at ASC LIMIT 1""",
        (catalog, METHODOLOGY, catalog, concept, catalog, METHODOLOGY, concept,
         catalog, METHODOLOGY, catalog, concept)).fetchone()
    return str(row["id"]) if row else str(run_id)


def get_capture(db, run_id, key, kind, params, deadline, legacy_key=None):
    import agent
    hit = agent.cached(db, key, kind)
    if not hit and legacy_key:
        hit = agent.cached(db, legacy_key, kind)
    if hit:
        return hit, True
    actor, cap, _ = agent.ACTORS[kind]
    agent.verify_pricing(actor)
    agent.reserve(db, run_id, cap, kind + ":" + key)
    run, payload = agent.extract(actor, params, cap, deadline)
    cost = agent.confirmed_cost(run, len(payload))
    captured = agent.parse_date(run.get("finishedAt")) or datetime.now(timezone.utc)
    row = db.execute("""INSERT INTO raw_results(id,research_id,catalog_id,source,actor_run_id,captured_at,
        scope,certainty,cost_usd,payload) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)
        ON CONFLICT (source,actor_run_id) DO NOTHING RETURNING *""",
        (uuid.uuid4(), run_id, key, kind, run["id"], captured,
         "ofertas visibles de catálogo Chile" if kind == "catalog_offers" else "muestra concepto Chile",
         "observado", cost, json.dumps(payload, ensure_ascii=False))).fetchone()
    if cost is not None:
        db.execute("""UPDATE research_runs SET reserved_usd=reserved_usd-%s, cost_usd=cost_usd+%s
                   WHERE id=%s""", (cap, cost, run_id))
    if not row:
        row = db.execute("SELECT * FROM raw_results WHERE source=%s AND actor_run_id=%s",
                         (kind, run["id"])).fetchone()
    return row, False


def enrich(db, run_id, catalog, title, deadline=None, memo=None):
    import agent
    import time
    concept = concept_for(title)
    if not concept:
        stored = db.execute("""SELECT data FROM listing_snapshots WHERE catalog_id=%s
            AND scope='publicación' AND captured_at > now()-interval '7 days'
            ORDER BY captured_at DESC""", (catalog,)).fetchall()
        exact = catalog_rows(catalog, [x["data"] for x in stored])
        return {"status": "no evaluable", "reason": "Concepto no identificado con confianza",
                "catalog": catalog, "catalog_competition": competition_stats(exact) if exact else UNKNOWN,
                "direct_competition": UNKNOWN,
                "limitations": ["Competencia directa no evaluable: sin concepto verificable; "
                                "la competencia de catálogo es solo una muestra, no todas las ofertas."]}
    refs, issues, rows, trend_rows = [], [], {}, []
    def capture(key, kind, params, legacy_key=None):
        if memo is not None and (kind, key) in memo:
            saved = memo[(kind, key)]
            if isinstance(saved, Exception):
                raise saved
            refs.append({"source": kind, "actor_run_id": saved["actor_run_id"], "reused": True,
                         "captured_at": str(saved["captured_at"])})
            return saved["payload"]
        if deadline and time.monotonic() > deadline - 35:
            raise TimeoutError()
        try:
            hit, reused = get_capture(db, run_id, key, kind, params, deadline, legacy_key)
        except Exception as exc:
            if memo is not None:
                memo[(kind, key)] = exc
            raise
        if memo is not None:
            memo[(kind, key)] = hit
        refs.append({"source": kind, "actor_run_id": hit["actor_run_id"], "reused": reused,
                     "captured_at": str(hit["captured_at"])})
        return hit["payload"]
    for query in concept["searches"]:
        try:
            payload = capture(key_for("search:CL:" + concept["key"] + ":" + clean(query)), "market_search",
                              {"searchQueries": [query], "site": "MLC", "maxResults": 50,
                               "includeDetails": False}, legacy_key=key_for("search:CL:" + clean(query)))
            for x in payload:
                if isinstance(x, dict) and comparable(x, concept):
                    rows.setdefault(str(x["id"]), dict(x))
            if len(rows) >= 30:
                break
        except Exception as exc:
            issues.append("Búsqueda: " + type(exc).__name__)
            break
    sample = list(rows.values())[:50]
    # Solicitar detalle únicamente cuando la búsqueda omite la identidad del vendedor.
    missing = sorted(str(x["id"]) for x in sample if not x.get("seller_id")
                     and re.fullmatch(r"MLC[0-9]+", str(x["id"])))
    if missing:
        try:
            detail_key = key_for("details:CL:" + ",".join(missing))
            detail = capture(detail_key, "market_details",
                {"productUrls": ["https://articulo.mercadolibre.cl/MLC-" + x[3:] for x in missing],
                 "site": "MLC", "maxResults": len(missing), "includeDetails": True})
            for x in detail:
                if isinstance(x, dict) and str(x.get("id")) in rows:
                    old = rows[str(x["id"])]
                    # La publicidad se observa en la búsqueda, no en la página de detalle.
                    for field in ("seller_id", "seller_name", "is_fulfillment", "price", "currency"):
                        if x.get(field) is not None:
                            old[field] = x[field]
        except Exception as exc:
            issues.append("Detalle vendedores: " + type(exc).__name__)
    # La competencia exacta se limita al ID de catálogo, incluyendo capturas previas.
    stored = db.execute("""SELECT data FROM listing_snapshots WHERE catalog_id=%s
        AND scope='publicación' AND captured_at > now()-interval '7 days'
        ORDER BY captured_at DESC""", (catalog,)).fetchall()
    exact = catalog_rows(catalog, [s["data"] for s in stored] + sample)
    urls = lambda terms: [{"url": "https://trends.google.com/trends/explore?" +
        urlencode({"date": period, "geo": "CL", "q": term})}
        for term in terms for period in ("today 3-m", "today 12-m")]
    try:
        wanted = urls(concept["terms"])
        def signature(url):
            q = parse_qs(urlparse(str(url)).query)
            if q.get("geo") != ["CL"] or not q.get("q") or not q.get("date"):
                return None
            return clean(q["q"][0]), q["date"][0]
        pending = {signature(x["url"]): x for x in wanted}
        # Reutilizar consultas antiguas únicamente si coinciden término, país y período.
        legacy = db.execute("""SELECT actor_run_id,payload FROM raw_results WHERE source='trends'
            AND captured_at > now()-interval '7 days' ORDER BY captured_at DESC LIMIT 300""").fetchall()
        for item in legacy:
            for x in item["payload"]:
                if isinstance(x, dict) and signature(x.get("inputUrlOrTerm")) in pending:
                    pending.pop(signature(x.get("inputUrlOrTerm")))
                    trend_rows.append((x, "concepto"))
                    refs.append({"source": "trends", "actor_run_id": item["actor_run_id"], "reused": True})
        if pending:
            payload = capture(key_for("trends:CL:" + concept["key"]), "concept_trends",
                              {"startUrls": list(pending.values()), "maxItems": len(pending)})
            trend_rows += [(x, "concepto") for x in payload if isinstance(x, dict)
                           and signature(x.get("inputUrlOrTerm")) in pending]
        if not any(trends_summary(x, scope, days)["direction"] != "no evaluable"
                   for x, scope in trend_rows for days in (90, 365)):
            fallback = concept.get("category_term")
            if fallback:
                extra = capture(key_for("trends:CL:category:" + clean(fallback)), "concept_trends",
                                {"startUrls": urls([fallback]), "maxItems": 2})
                trend_rows += [(x, "categoría") for x in extra if isinstance(x, dict)]
    except Exception as exc:
        issues.append("Trends: " + type(exc).__name__)
    trends = []
    for x, scope in trend_rows:
        q = parse_qs(urlparse(str(x.get("inputUrlOrTerm") or "")).query)
        if q.get("geo") != ["CL"] or not q.get("q"):
            continue
        period = q.get("date", [""])[0]
        if period not in ("today 3-m", "today 12-m"):
            continue
        trends.append(dict(trends_summary(x, scope, 90 if period == "today 3-m" else 365),
                           keyword=q["q"][0], country="CL"))
    return {"status": "observado", "catalog": catalog, "concept": concept["key"],
            "methodology": METHODOLOGY, "baseline_run_id": context_baseline(db, run_id, catalog, concept["key"]),
            "captured_in_run_id": str(run_id),
            "comparison_policy": "Comparar solo igual metodología, catálogo y alcance. Nueva línea base al cambiar el método.",
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "_trend_payload": [x for x, scope in trend_rows if scope == "concepto"],
            "catalog_competition": dict(competition_stats(exact), scope="catálogo, capturas de hasta 7 días"),
            "direct_competition": competition_stats(sample), "trends": trends or UNKNOWN,
            "sample_target": "30 a 50 publicaciones comparables",
            "sample_sufficient": len(sample) >= 30, "sources": refs, "limitations": issues}


def safe_enrich(db, run_id, catalog, title, deadline=None, memo=None):
    try:
        context = enrich(db, run_id, catalog, title, deadline, memo)
        trend_payload = context.pop("_trend_payload", [])
        return context, trend_payload
    except Exception as exc:
        return {"status": "parcial", "catalog": catalog, "limitations": [type(exc).__name__]}, []


def run_validation(deadline=None, dry_run=False):
    """Valida solo los tres catálogos ya seleccionados en la investigación indicada."""
    import agent
    baseline_id = "036bb135-cd51-4256-8bad-c707bbb79c37"
    catalogs = ["MLC27236999", "MLC49040540", "MLC59015271"]
    with agent.connect() as db:
        baseline = db.execute("SELECT details FROM research_runs WHERE id=%s", (baseline_id,)).fetchone()
        if not baseline or any(c not in baseline["details"].get("results", {}) for c in catalogs):
            raise ValueError("Base de peluquería no disponible")
        titles = {c: baseline["details"]["results"][c]["analysis"]["title"] for c in catalogs}
        if dry_run:
            return {"catalogs": catalogs, "concepts": {c: (concept_for(titles[c]) or {}).get("key") for c in catalogs},
                    "max_usd": agent.RUN_CAP, "monthly_cap_usd": agent.MONTH_CAP, "extractions": False}
        run_id = uuid.uuid4()
        db.execute("""INSERT INTO research_runs(id,catalog_id,url,status,details)
            VALUES (%s,%s,%s,'running',%s::jsonb)""",
            (run_id, "MLC434767", "https://listado.mercadolibre.cl/animales-mascotas/perros/estetica-cuidado/articulos-peluqueria",
             json.dumps({"kind": "market_context_validation", "baseline_id": baseline_id})))
        results, memo = {}, {}
        for catalog in catalogs:
            ctx, _ = safe_enrich(db, run_id, catalog, titles[catalog], deadline, memo)
            concept = concept_for(titles[catalog])
            old_sources = baseline["details"]["results"][catalog].get("sources", [])
            old_rows, old_trends = [], []
            for ref in old_sources:
                if ref["source"] not in ("competition", "trends"):
                    continue
                raw = db.execute("SELECT payload FROM raw_results WHERE source=%s AND actor_run_id=%s",
                                 (ref["source"], ref["run_id"])).fetchone()
                if not raw:
                    continue
                if ref["source"] == "competition" and concept:
                    old_rows += [x for x in raw["payload"] if isinstance(x, dict) and comparable(x, concept)]
                if ref["source"] == "trends":
                    old_trends += [dict(trends_summary(x, "concepto anterior",
                        365 if "12-m" in str(x.get("inputUrlOrTerm")) else 90),
                        keyword=x.get("searchTerm") or UNKNOWN) for x in raw["payload"] if isinstance(x, dict)]
            ctx["before"] = {"direct_competition": competition_stats(old_rows) if old_rows else UNKNOWN,
                             "trends": old_trends or UNKNOWN,
                             "temporal_comparison_allowed": False,
                             "note": "Diagnóstico de calidad anterior por título, hasta 10 resultados. Método distinto, sin comparación temporal."}
            results[catalog] = ctx
            db.execute("UPDATE research_runs SET details=%s::jsonb WHERE id=%s",
                (json.dumps({"kind": "market_context_validation", "baseline_id": baseline_id,
                             "results": results}, ensure_ascii=False), run_id))
        cost = db.execute("SELECT cost_usd,reserved_usd FROM research_runs WHERE id=%s", (run_id,)).fetchone()
        published = False
        try:
            agent.publish(None, [str(run_id), datetime.now(timezone.utc).isoformat(),
                json.dumps([r for ctx in results.values() for r in ctx.get("sources", [])]),
                float(cost["cost_usd"]), "validación contexto", "Ver detalle en RADAR",
                "no aplica"], context_updates=results)
            published = True
        except Exception:
            pass
        status = "complete" if published and all(c.get("status") == "observado" and not c.get("limitations")
                                                  for c in results.values()) else "partial"
        db.execute("UPDATE research_runs SET status=%s,finished_at=now() WHERE id=%s", (status, run_id))
        return {"run_id": str(run_id), "status": status, "cost_usd": str(cost["cost_usd"]),
                "reserved_usd": str(cost["reserved_usd"]), "published": published, "results": results}
