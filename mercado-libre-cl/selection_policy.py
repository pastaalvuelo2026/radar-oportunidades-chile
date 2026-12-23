"""Política de descubrimiento v2. No cambia indicadores ni recomienda compras."""
import math
import re

LEGACY = "ranking-resenas-v1"
CURRENT = "ranking-ventas-resenas-v2"
SALES_SLOTS = 3
EVIDENCE_VERSION = "ranking-ventas-resenas-v4"
MIN_VISIBLE_COUNTER = 10  # criterio provisional de descubrimiento, no ventas recientes


def positive_counter(value):
    """Ordena tramos observados, no estima unidades exactas ni ritmo de ventas."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value if math.isfinite(value) and value > 0 else None
    if not isinstance(value, str):
        return None
    value = value.strip().casefold()
    match = re.fullmatch(r"(?:más de\s*|mas de\s*|\+\s*)?(\d+(?:[.,]\d+)?)[\s]*(mil|k)?\s*(?:vendidos?)?", value)
    if not match:
        return None
    number, multiplier = match.groups()
    if multiplier:
        number = float(number.replace(",", ".")) * 1000
    elif re.fullmatch(r"\d{1,3}[.,]\d{3}", number):
        number = int(number.replace(".", "").replace(",", ""))
    elif number.isdigit():
        number = int(number)
    else:
        return None
    return number if math.isfinite(number) and number > 0 else None


def sample_counter(row):
    """Solo evidencia explícita de esta publicación de la muestra, nunca seller_sales."""
    listing = row.get("id")
    if not isinstance(listing, str) or not re.fullmatch(r"MLC\d+", listing):
        return None
    subtitle = row.get("subtitle")
    if isinstance(subtitle, str):
        for part in subtitle.split("|"):
            if "vendido" in part.casefold():
                value = positive_counter(part)
                if value is not None:
                    return {"counter": value, "text": part.strip(), "listing": listing,
                            "field": "subtitle", "scope": "contador acumulado visible; alcance no verificado"}
    value = positive_counter(row.get("sold_quantity"))
    if value is not None:
        return {"counter": value, "text": str(row["sold_quantity"]), "listing": listing,
                "field": "sold_quantity", "scope": "valor informado por fuente; tramo y alcance no verificados"}
    return None


def attach_sample_evidence(entry, row):
    evidence = sample_counter(row)
    if evidence is not None:
        old = entry.get("sales_evidence")
        # Una sola publicación representativa del catálogo, jamás la suma de vendedores/variantes.
        if old is None or (-evidence["counter"], evidence["listing"]) < (-old["counter"], old["listing"]):
            entry["sales_evidence"] = evidence


def select(entries, priority, limit, version=CURRENT):
    ordered = sorted(entries, key=priority)
    if version == LEGACY:
        return ordered[:limit]
    ranked = [e for e in ordered if e["ranking_position"] is not None][:limit]
    for e in ranked:
        e["selection_reason"] = "ranking oficial observado"
    chosen = {e["catalog"] for e in ranked}
    sales = sorted((e for e in ordered if e["catalog"] not in chosen and e.get("sales_evidence")),
                   key=lambda e: (-e["sales_evidence"]["counter"], priority(e)))
    for e in sales[:min(SALES_SLOTS, limit-len(ranked))]:
        e["selection_reason"] = "contador acumulado observado en la muestra"
        ranked.append(e)
        chosen.add(e["catalog"])
    for e in ordered:
        if len(ranked) >= limit:
            break
        if e["catalog"] not in chosen:
            e["selection_reason"] = ("reseñas/valoraciones observadas" if e["reviews_count"] is not None or
                                     e["rating"] is not None else "posición de listado/identidad; datos incompletos")
            ranked.append(e)
            chosen.add(e["catalog"])
    return ranked


def selection_note(entry):
    return {"catalog": entry["catalog"], "reason": entry.get("selection_reason", "selección previa conservada"),
            "ranking_position": entry.get("ranking_position"), "listing_position": entry.get("listing_position"),
            "review_count": entry.get("reviews_count"), "rating": entry.get("rating"),
            "sales_evidence": entry.get("sales_evidence")}


def should_resume(prior):
    if not prior:
        return False
    return prior["status"] in ("running", "partial")


def eligibility(entry):
    """Señal mínima de descubrimiento, no validación de oportunidad."""
    rank = entry.get("ranking_position")
    if type(rank) is int and rank > 0:
        return "ranking oficial observado"
    sales = entry.get("sales_evidence") or {}
    if (positive_counter(sales.get("counter")) or 0) >= MIN_VISIBLE_COUNTER:
        return "contador acumulado observado en la muestra"
    if (positive_counter(entry.get("reviews_count")) or 0) >= 1:
        return "reseñas/valoraciones observadas"
    return None


def select_evidence(entries, priority, limit):
    eligible = [e for e in entries if eligibility(e)]
    ranked = sorted((e for e in eligible if eligibility(e) == "ranking oficial observado"), key=priority)
    chosen = ranked[:limit]
    remaining = [e for e in eligible if e not in chosen]
    sales = sorted((e for e in remaining if eligibility(e) == "contador acumulado observado en la muestra"),
                   key=lambda e: (-e["sales_evidence"]["counter"], priority(e)))
    chosen += sales[:min(SALES_SLOTS, limit - len(chosen))]
    for e in sorted((e for e in eligible if e not in chosen),
                    key=lambda e: (not bool(positive_counter(e.get("reviews_count"))),
                                   -(positive_counter(e.get("reviews_count")) or 0),
                                   -(positive_counter((e.get("sales_evidence") or {}).get("counter")) or 0),
                                   priority(e))):
        if len(chosen) >= limit:
            break
        chosen.append(e)
    for e in chosen:
        e["selection_reason"] = eligibility(e)
    return chosen
