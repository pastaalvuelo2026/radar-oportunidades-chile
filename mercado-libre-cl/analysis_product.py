"""Indicadores deterministas. Las muestras incompletas nunca certifican momentum."""
from collections import Counter
from datetime import datetime, timedelta, timezone
import os
from statistics import median
UNKNOWN = "no sé"


def review_id(value):
    s = str(value or "").strip()
    if s.startswith("mercadolibre-review:"):
        s = s.split(":", 1)[1]
    return s or None


def parse_date(value):
    try:
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return d if d.tzinfo else None
    except (ValueError, TypeError):
        return None


def country(value):
    s = str(value or "").strip().casefold()
    if s in {"cl", "chile"}:
        return "Chile confirmado"
    if s in {"ar", "argentina", "co", "colombia", "br", "brasil", "brazil", "pe",
             "perú", "peru", "mx", "méxico", "mexico", "uy", "uruguay", "us",
             "united states", "estados unidos", "bo", "bolivia", "ec", "ecuador",
             "ve", "venezuela", "py", "paraguay", "es", "españa", "spain"}:
        return "Otro país"
    return "Desconocido"


def visible_sales(row):
    """Conserva el texto visible y acepta el umbral numérico de Apify."""
    subtitle = row.get("subtitle")
    if isinstance(subtitle, str):
        for part in subtitle.split("|"):
            if "vendido" in part.casefold():
                return part.strip()
    value = row.get("sold_quantity")
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0:
        return f"{value:g} vendidos (valor informado por fuente)"
    return value if isinstance(value, str) and value.strip() else UNKNOWN


def sales_evidence(catalog, first, ranking, source_data=None):
    """No atribuye al catálogo agregado un contador de una publicación concreta."""
    listing = first.get("id")
    for source in ("products", "competition"):
        for row in (source_data or {}).get(source, []):
            if (isinstance(row, dict) and listing and row.get("id") == listing
                    and row.get("product_id") == catalog):
                sold = visible_sales(row)
                if sold != UNKNOWN:
                    return sold, "publicación observada (catálogo identificado)", source
    if first.get("product_id") in (None, catalog):
        sold = visible_sales(first)
        if sold != UNKNOWN:
            return sold, ("publicación observada (catálogo identificado)" if
                          first.get("product_id") == catalog and listing else "alcance no verificado"), "captura de publicación"
    if isinstance(ranking.get("soldText"), str) and ranking["soldText"].strip():
        ranked_id = ranking.get("itemId") or ranking.get("id")
        if not listing or not ranked_id or ranked_id == listing:
            return ranking["soldText"], "ranking del catálogo; alcance del contador no verificado", "ranking"
    return UNKNOWN, "alcance no verificado", UNKNOWN


def listing_inputs(catalog, listings, source_data):
    """Completa identidad faltante solo desde capturas utilizadas de la misma publicación.
    Conserva el precio seleccionado por el motor y no mezcla otros catálogos."""
    result = []
    for row in listings:
        if row.get("product_id") not in (None, catalog):
            continue
        item = dict(row)
        for kind in ("products", "competition"):
            for x in source_data.get(kind, []):
                if (isinstance(x, dict) and item.get("id") and x.get("id") == item["id"]
                        and x.get("product_id") == catalog and not item.get("seller_id") and x.get("seller_id")):
                    item["seller_id"] = x["seller_id"]
        result.append(item)
    return result


def trend_timing(trends, now):
    for t in trends or []:
        buckets = [[], []]
        for point in t.get("interestOverTime_timelineData") or []:
            try:
                age = (now.timestamp() - int(point["time"])) / 86400
                if 0 <= age < 60 and any(point.get("hasData") or []):
                    buckets[int(age // 30)].append(float(point["value"][0]))
            except (ValueError, TypeError, KeyError, IndexError):
                continue
        if min(map(len, buckets)) >= 20 and sum(buckets[1]) > 0:
            a, b = (sum(v) / len(v) for v in buckets)
            delta = (a / b - 1) * 100
            return ("favorable" if delta > 30 else "desfavorable" if delta < -30 else "estable"), delta
    return "no evaluable", UNKNOWN


def variant_counts(dated_cl, reference):
    """Mismas filas chilenas únicas y ventanas acumuladas que la ficha."""
    groups = {}
    for review in dated_cl:
        age = (reference - parse_date(review["publishedAt"])).total_seconds() / 86400
        if not 0 <= age < 90:
            continue
        value = review.get("variant")
        label = " ".join(value.split()) if isinstance(value, str) else ""
        if not label or len(label) > 180:
            label = "Sin variante informada"
        totals = groups.setdefault(label, {"7":0, "30":0, "60":0, "90":0})
        for days in totals:
            totals[days] += int(age < int(days))
    return groups


def analyze(catalog, listings, reviews, ranking, trends, now=None, coverage_evidence=None,
            observed_comparable=False, source_data=None):
    now = now or datetime.now(timezone.utc)
    threshold = float(os.getenv("MOMENTUM_THRESHOLD_PCT", "30"))
    minimum = int(os.getenv("MIN_CL_REVIEWS_60D", "30"))
    unique = {}
    for r in reviews:
        if r.get("productId") == catalog and review_id(r.get("id")):
            unique.setdefault(review_id(r["id"]), r)
    counts = [0, 0, 0]
    ratings = Counter()
    origins = Counter()
    complaints = Counter()
    terms = {"ruido": ("ruido", "ruidos", "ruidoso"),
             "fuga": ("fuga", "gotea", "goteo"),
             "batería": ("batería", "bateria", "carga"),
             "limpieza": ("limpiar", "limpieza", "sucio"),
             "durabilidad": ("duró", "duro poco", "romp", "durabilidad"),
             "funcionamiento": ("funciona", "funcionar", "fall")}
    for r in unique.values():
        origin = country(r.get("authorCountry"))
        origins[origin] += 1
        d = parse_date(r.get("publishedAt"))
        if not d or origin != "Chile confirmado":
            continue
        age = (now - d).total_seconds() / 86400
        if not 0 <= age < 90:
            continue
        counts[int(age // 30)] += 1
        rating = r.get("rating")
        if isinstance(rating, (int, float)) and 1 <= rating <= 5:
            ratings["positiva" if rating >= 4 else "negativa" if rating <= 2 else "neutral"] += 1
            if rating <= 2:
                text = str(r.get("text") or "").casefold()
                for label, words in terms.items():
                    if any(w in text for w in words):
                        complaints[label] += 1
    # No actor has demonstrated exhaustive coverage. Counts are observed lower bounds.
    listings = listing_inputs(catalog, listings, source_data or {})
    prices = [x["price"] for x in listings if x.get("currency") == "CLP"
              and isinstance(x.get("price"), (int, float)) and x["price"] > 0]
    sellers = {str(x["seller_id"]) for x in listings if x.get("seller_id")}
    first = listings[0] if listings else {}
    rank = next((x for x in (ranking or []) if x.get("productId") == catalog), {})
    sold_text, sold_scope, sold_source = sales_evidence(catalog, first, rank, source_data)
    change = [(counts[i] / counts[i+1] - 1) * 100 if counts[i+1] else UNKNOWN
              for i in (0, 1)]
    check = (source_data or {}).get("page_check") or {}
    impaired = check.get("state") in ("limit", "inconsistent")
    comparable = bool(not impaired and coverage_evidence and coverage_evidence.get("verified")
                      and coverage_evidence.get("method") and unique and counts[1]
                      and sum(counts[:2]) >= minimum)
    def classify(value):
        return "favorable" if value > threshold + 1e-9 else "desfavorable" if value < -threshold - 1e-9 else "estable"
    provisional = bool(not impaired and observed_comparable and unique and counts[0] and counts[1])
    validated_momentum = classify(change[0]) if comparable else "no evaluable"
    observed_momentum = classify(change[0]) if provisional else "no evaluable"
    momentum_status = ("validado" if comparable else "observado provisional" if provisional
                       else "no evaluable")
    momentum = (validated_momentum if comparable else
                observed_momentum + " (observado provisional)" if provisional else "no evaluable")
    timing, trend_change = trend_timing(trends, now)
    decision = "En seguimiento"
    if comparable and validated_momentum == "favorable" and timing == "favorable" and sellers and complaints:
        decision = "Candidato"
    elif comparable and validated_momentum == "desfavorable" and timing == "desfavorable" and len(sellers) >= 5:
        decision = "Descartado"
    trend_summary = [{"concept": t.get("searchTerm") or UNKNOWN,
                      "points_with_data": sum(any(p.get("hasData") or [])
                          for p in (t.get("interestOverTime_timelineData") or [])),
                      "url": t.get("inputUrlOrTerm") or UNKNOWN} for t in (trends or [])]
    # Indicadores informativos: no cambian las listas ni las fórmulas históricas.
    dated_cl = [r for r in unique.values() if country(r.get("authorCountry")) == "Chile confirmado"
                and parse_date(r.get("publishedAt")) and parse_date(r["publishedAt"]) <= now]
    days = [(now - parse_date(r["publishedAt"])).total_seconds() / 86400 for r in dated_cl]
    windows = {str(n): sum(0 <= age < n for age in days) if dated_cl else UNKNOWN
               for n in (7, 30, 60, 90)}
    quality = {"status": "verificada" if comparable else "parcial" if unique else "no disponible",
               "unique_reviews": len(unique), "chile_dated": len(dated_cl),
               "minimum_60d": minimum, "variants": variant_counts(dated_cl, now),
               "without_comment_cl": sum(not str(r.get("text") or "").strip() for r in dated_cl),
               "windows_cl_observed": windows, "coverage": "verificada" if comparable else "no demostrada",
               "scope": "identidad analizada; recuentos observados, no ventas",
               "reference_at": now.astimezone(timezone.utc).isoformat()}
    opportunity = ("oportunidad con evidencia validada" if decision == "Candidato" and comparable
                   else "evidencia insuficiente" if not comparable else "candidato en seguimiento"
                   if decision == "En seguimiento" else "evaluación comercial")
    return {"opportunity_evidence_status": opportunity, "review_quality": quality, "analysis_reference_at": now.astimezone(timezone.utc).isoformat(),
            "catalog": catalog, "title": first.get("title") or UNKNOWN,
            "listing": first.get("id") or UNKNOWN, "price_median_clp": median(prices) if prices else UNKNOWN,
            "sold_text": sold_text, "sold_scope": sold_scope, "sold_source": sold_source,
            "sellers_observed": len(sellers) if sellers else UNKNOWN,
            "counts_cl_30d": counts if unique else [UNKNOWN] * 3,
            "daily_observed": [n / 30 for n in counts] if unique else [UNKNOWN] * 3,
            "weekly_observed": [n * 7 / 30 for n in counts] if unique else [UNKNOWN] * 3,
            "origins": dict(origins), "ratings": dict(ratings),
            "complaints": dict(complaints), "coverage": "verificada" if comparable else "no demostrada",
            "differentiation": ("Revisar " + ", ".join(k for k, _ in complaints.most_common(3))
                                if complaints else UNKNOWN),
            "momentum": momentum, "momentum_status": momentum_status,
            "momentum_observed": observed_momentum, "momentum_validated": validated_momentum,
            "variation_observed_pct": change if unique and not impaired and (observed_comparable or comparable) else [UNKNOWN, UNKNOWN],
            "ranking_position": rank.get("position") or UNKNOWN,
            "ranking_category": rank.get("rankingCategoryId") or UNKNOWN,
            "trends": trend_summary or UNKNOWN,
            "demand": "señal observada" if sum(counts) else "no evaluable",
            "competition": "muestra observada" if sellers else "no evaluable",
            "timing": timing, "trend_change_observed_pct": trend_change,
            "confidence": "media" if comparable else "baja",
            "signals": {
                "demanda": {"color": "amarillo" if sum(counts) else "gris",
                           "evidence": "Reseñas chilenas observadas" + (" y ranking disponible" if rank else ""),
                           "confidence": "baja"},
                "momentum": {"color": ("verde" if validated_momentum == "favorable" else "rojo"
                             if validated_momentum == "desfavorable" else "amarillo" if comparable or provisional else "gris"),
                             "evidence": coverage_evidence["method"] if comparable
                             else "Muestra comparable por fecha; cobertura exhaustiva no demostrada" if provisional
                             else "Captura limitada o inconsistente" if impaired else "Cobertura temporal no demostrada",
                             "confidence": "media" if comparable else "baja"},
                "competencia": {"color": "amarillo" if sellers else "gris",
                                "evidence": "Vendedores observados en la muestra",
                                "confidence": "baja"},
                "timing": {"color": ("verde" if timing == "favorable" else "rojo"
                           if timing == "desfavorable" else "amarillo" if timing == "estable" else "gris"),
                           "evidence": "Trends Chile, comparación de medias con al menos 20 días informados por ventana"
                           if timing != "no evaluable" else "Trends requiere señal temporal comparable",
                           "confidence": "baja"}},
            "decision": decision,
            "reason": ("Momentum validado con cobertura documentada. Las reseñas no equivalen a ventas."
                       if comparable else "Reseñas observadas con país informado. Cobertura temporal no demostrada; "
                       "las variaciones provisionales no representan ventas ni justifican una decisión definitiva."),
            "confidence_reference_60d": sum(counts[:2]) >= minimum}
