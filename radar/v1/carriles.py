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


def _review_date(observation: dict) -> date | None:
    value = observation.get("fecha_resena")
    if value is None:
        normalized = observation.get("valor_normalizado")
        if isinstance(normalized, dict):
            value = normalized.get("fecha") or normalized.get("date")
        else:
            value = normalized
    return _as_date(value)


def _review_id(observation: dict) -> str | None:
    normalized = observation.get("valor_normalizado")
    if isinstance(normalized, dict):
        value = normalized.get("review_id")
        return str(value) if value else None
    return str(observation.get("entidad_id_local") or "") or None


def classify_observation(observation: dict, *, today: date | None = None, review_window_days: int = 90) -> dict:
    """Devuelve carril, elegibilidad de gate y motivo por observación."""
    today = today or datetime.now(timezone.utc).date()
    source = observation.get("fuente")
    metric = observation.get("metrica")
    scope = observation.get("alcance")
    geo = observation.get("geografia_ventas", "desconocida")
    linked = observation.get("concepto_atribuible") is True or (
        observation.get("confianza_vinculo") is not None
        and float(observation["confianza_vinculo"]) >= 0.9
    )

    if source in INDIRECT_SOURCES:
        return {"carril": "demanda_indirecta", "elegible_gate": False, "razon": "senal_indirecta"}

    if metric in {"vendidos_texto", "soldText", "soldQuantity", "sold_quantity"}:
        if scope == "publicacion" and linked:
            return {"carril": "demanda_directa", "elegible_gate": True, "razon": "ventas_texto_de_publicacion"}
        if scope == "catalogo" and geo == "chile_confirmado" and linked:
            return {"carril": "demanda_directa", "elegible_gate": True, "razon": "catalogo_chile_confirmado"}
        return {"carril": "informativa_no_gate", "elegible_gate": False, "razon": "alcance_o_geografia_no_atribuible"}

    if metric in {"review_individual_date", "review_date"}:
        review_date = _review_date(observation)
        try:
            review_linked = float(observation.get("confianza_vinculo")) >= 0.7
        except (TypeError, ValueError):
            review_linked = False
        if scope == "catalogo":
            if review_date and review_linked:
                return {"carril": "senal_catalogo", "elegible_gate": False,
                        "razon": "resena_catalogo_no_atribuible_a_publicacion"}
            return {"carril": "no_vinculada", "elegible_gate": False,
                    "razon": "resena_catalogo_sin_vinculo_suficiente"}
        if scope == "publicacion" and review_linked and review_date:
            age = (today - review_date).days
            if 0 <= age <= review_window_days:
                return {"carril": "demanda_directa", "elegible_gate": True, "razon": "resena_individual_fechada_reciente"}
            return {"carril": "informativa_no_gate", "elegible_gate": False, "razon": "resena_fuera_de_ventana"}
        return {"carril": "no_vinculada", "elegible_gate": False,
                "razon": "resena_publicacion_sin_fecha_o_vinculo_suficiente"}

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


def summarize_reviews(
    observations: Iterable[dict], *, today: date | None = None, review_window_days: int = 90,
) -> dict:
    """Resume reseñas por alcance sin mezclar catálogo con publicaciones."""
    today = today or datetime.now(timezone.utc).date()
    publication_ids: set[str] = set()
    publication_review_ids: set[str] = set()
    catalog_review_ids: set[str] = set()
    unlinked_review_ids: set[str] = set()
    for obs in observations:
        if obs.get("metrica") not in {"review_individual_date", "review_date"}:
            continue
        rid = _review_id(obs)
        if not rid:
            continue
        review_date = _review_date(obs)
        if review_date is None or (today - review_date).days < 0 or (today - review_date).days > review_window_days:
            continue
        try:
            confidence = float(obs.get("confianza_vinculo"))
        except (TypeError, ValueError):
            confidence = 0.0
        scope = obs.get("alcance")
        if scope == "publicacion" and confidence >= 0.7:
            listing_key = str(obs.get("entidad_clave_compuesta") or "")
            if listing_key:
                publication_ids.add(listing_key)
                publication_review_ids.add(rid)
            else:
                unlinked_review_ids.add(rid)
        elif scope == "catalogo" and confidence >= 0.7:
            catalog_review_ids.add(rid)
        else:
            unlinked_review_ids.add(rid)
    return {
        "publicaciones_con_resenas_recientes": len(publication_ids),
        "resenas_publicacion_recientes": len(publication_review_ids),
        "resenas_catalogo_recientes": len(catalog_review_ids),
        "resenas_no_vinculadas_recientes": len(unlinked_review_ids),
        "ventana_dias": review_window_days,
    }


def count_publication_reviews_for_delta(
    observations: Iterable[dict], *, period_start: date, period_end: date,
) -> int:
    """Fallback de delta: solo reseñas ML fechadas, publicadas y vinculadas."""
    review_ids: set[str] = set()
    for obs in observations:
        if (obs.get("fuente") != "mercadolibre_cl"
                or obs.get("metrica") not in {"review_individual_date", "review_date"}
                or obs.get("alcance") != "publicacion"):
            continue
        try:
            if float(obs.get("confianza_vinculo")) < 0.7:
                continue
        except (TypeError, ValueError):
            continue
        review_date = _review_date(obs)
        review_id = _review_id(obs)
        if review_date and review_id and period_start <= review_date <= period_end:
            review_ids.add(review_id)
    return len(review_ids)
