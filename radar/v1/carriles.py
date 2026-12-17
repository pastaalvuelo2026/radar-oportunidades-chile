"""Clasificación de evidencias en demanda directa o señales indirectas."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Iterable


INDIRECT_SOURCES = {"google_trends", "tiktok_organico", "tiktok_creative", "meta_ads"}


def _as_date(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
        except ValueError:
            try:
                return date.fromisoformat(value[:10])
            except ValueError:
                return None
    return None


def classify_observation(observation: dict, *, today: date | None = None, review_window_days: int = 90) -> dict:
    """Devuelve carril, elegibilidad de gate y motivo por observación."""
    today = today or datetime.now(timezone.utc).date()
    source = observation.get("fuente")
    metric = observation.get("metrica")
    scope = observation.get("alcance")
    geo = observation.get("geografia_ventas", "desconocida")
    linked = observation.get("concepto_atribuible") is True or (
        observation.get("confianza_vinculo") is not None
        and float(observation["confianza_vinculo"]) >= 0.7
    )

    if source in INDIRECT_SOURCES:
        return {"carril": "demanda_indirecta", "elegible_gate": False, "razon": "senal_indirecta"}

    if metric in {"vendidos_texto", "soldText", "soldQuantity", "sold_quantity"}:
        # Fase 3c scoring is based on dated publication reviews only. Preserve
        # sales counters as context, but don't use their uncertain accumulated
        # scope or period as the v1 demand gate.
        return {"carril": "informativa_no_gate", "elegible_gate": False,
                "razon": "contador_ventas_contextual_no_gate_v1"}

    if metric in {"review_individual_date", "review_date"}:
        review_date = _as_date(observation.get("fecha_resena") or observation.get("valor_normalizado"))
        # Reviews of a catalog are kept as a complementary signal only. They
        # never satisfy direct demand or the review recency fallback.
        if scope == "publicacion" and linked and review_date:
            age = (today - review_date).days
            if 0 <= age <= review_window_days:
                return {"carril": "demanda_directa", "elegible_gate": True, "razon": "resena_individual_fechada_reciente"}
            return {"carril": "informativa_no_gate", "elegible_gate": False, "razon": "resena_fuera_de_ventana"}
        reason = "resena_catalogo_no_gate" if scope == "catalogo" else "resena_sin_fecha_o_vinculo"
        return {"carril": "informativa_no_gate", "elegible_gate": False, "razon": reason}

    if metric in {"reviews_count", "reviewCount", "ratingCount"}:
        return {"carril": "informativa_no_gate", "elegible_gate": False, "razon": "contador_agregado_sin_fechas_individuales"}
    return {"carril": "informativa_no_gate", "elegible_gate": False, "razon": "metrica_no_es_demanda_directa"}


def summarize_direct_demand(
    observations: Iterable[dict], *, minimum_listings: int = 10, today: date | None = None,
    review_window_days: int = 90,
) -> dict:
    eligible = set()
    reasons: dict[str, int] = {}
    for obs in observations:
        result = classify_observation(obs, today=today, review_window_days=review_window_days)
        reasons[result["razon"]] = reasons.get(result["razon"], 0) + 1
        if result["elegible_gate"]:
            key = obs.get("entidad_clave_compuesta")
            if key:
                eligible.add(key)
    count = len(eligible)
    return {
        "estado": "presente" if count >= minimum_listings else "insuficiente",
        "listings_con_evidencia_directa": count,
        "muestra_minima": minimum_listings,
        "razon": None if count >= minimum_listings else "muestra_insuficiente",
        "razones_observaciones": reasons,
    }
