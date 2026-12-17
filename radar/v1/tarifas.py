"""Consulta en vivo de precios Apify y tipo de cambio USD/CLP.

No contiene credenciales; el token se lee del entorno y solo se envía como
Bearer. Las respuestas retornadas omiten secretos.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any


class QuoteError(RuntimeError):
    """No se pudo obtener un precio actual y verificable."""


def _get_json(url: str, *, token: str | None = None, timeout: int = 20) -> dict[str, Any]:
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        # No propagar URL/headers para evitar filtrar credenciales.
        raise QuoteError(f"No se pudo consultar tarifa vigente ({type(exc).__name__})") from None


def fetch_usd_clp(*, now: datetime | None = None) -> dict[str, Any]:
    """Obtiene FX de un feed público con actualización UTC y exige dato reciente."""
    data = _get_json("https://open.er-api.com/v6/latest/USD")
    rate = float((data.get("rates") or {}).get("CLP") or 0)
    updated = data.get("time_last_update_utc")
    if rate <= 0 or not updated:
        raise QuoteError("El proveedor FX no devolvió USD/CLP verificable")
    try:
        checked = datetime.strptime(updated, "%a, %d %b %Y %H:%M:%S %z").astimezone(timezone.utc)
    except ValueError:
        raise QuoteError("Fecha de actualización FX inválida") from None
    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    age_hours = (current - checked).total_seconds() / 3600
    if age_hours < -1 or age_hours > 36:
        raise QuoteError("Tipo de cambio USD/CLP vencido")
    return {"rate": rate, "provider": "open.er-api.com", "updated_at": checked.isoformat(), "consulted_at": current.isoformat()}


def _active_pricing_info(infos: list[dict[str, Any]]) -> dict[str, Any]:
    if not infos:
        raise QuoteError("Apify no publica un esquema de tarifas para este actor")
    # Las páginas pueden conservar esquemas históricos; escoger la tarifa con
    # startedAt más reciente, que es la actualmente activa.
    return max(infos, key=lambda row: str(row.get("startedAt") or row.get("createdAt") or ""))


def fetch_actor_pricing(actor_id: str, *, token: str | None = None) -> dict[str, Any]:
    auth = token or os.environ.get("APIFY_TOKEN")
    if not auth:
        raise QuoteError("Falta APIFY_TOKEN")
    url = "https://api.apify.com/v2/acts/" + urllib.parse.quote(actor_id, safe="")
    payload = _get_json(url, token=auth)
    actor = payload.get("data") or {}
    infos = actor.get("pricingInfos") or []
    active = _active_pricing_info(infos)
    event_data = ((active.get("pricingPerEvent") or {}).get("actorChargeEvents") or {})
    if not event_data:
        raise QuoteError(f"Apify no publica eventos de cobro para {actor_id}")
    tier = os.environ.get("APIFY_PRICING_TIER", "FREE").upper()
    rates: dict[str, float] = {}
    event_meta: dict[str, dict[str, Any]] = {}
    for event, spec in event_data.items():
        tiered = spec.get("eventTieredPricingUsd") or {}
        price = tiered.get(tier, {}).get("tieredEventPriceUsd") if tiered else spec.get("eventPriceUsd")
        if price is None:
            continue
        rates[event] = float(price)
        event_meta[event] = {"title": spec.get("eventTitle"), "description": spec.get("eventDescription"),
                             "one_time": bool(spec.get("isOneTimeEvent")), "primary": bool(spec.get("isPrimaryEvent"))}
    if not rates:
        raise QuoteError(f"No se pudo resolver el precio del nivel {tier} para {actor_id}")
    return {"actor_id": actor_id, "apify_actor_id": actor.get("id"), "actor_version": (actor.get("taggedBuilds") or {}).get("latest", {}).get("buildNumber"),
            "pricing_model": active.get("pricingModel"), "pricing_started_at": active.get("startedAt"),
            "minimal_max_total_charge_usd": active.get("minimalMaxTotalChargeUsd"),
            "tier": tier, "currency": "USD", "tarifas_usd": rates, "eventos": event_meta,
            "consultado_en": datetime.now(timezone.utc).isoformat(), "fuente": "Apify API v2 / pricingInfos"}


def quote_run(actor_id: str, *, result_limit: int, run_count: int = 1,
              fixed_events_per_run: dict[str, int] | None = None,
              token: str | None = None, now: datetime | None = None) -> dict[str, Any]:
    """Conservadoramente estima cada evento de resultado y evento fijo por run."""
    if result_limit < 0 or run_count < 1:
        raise ValueError("Límites de eventos inválidos")
    pricing = fetch_actor_pricing(actor_id, token=token)
    fx = fetch_usd_clp(now=now)
    primary = [k for k, meta in pricing["eventos"].items() if meta["primary"]]
    if result_limit and len(primary) != 1:
        raise QuoteError(f"El actor {actor_id} no tiene un evento primario único para estimar resultados")
    counts: dict[str, int] = {}
    if result_limit:
        counts[primary[0]] = result_limit * run_count
    for event, meta in pricing["eventos"].items():
        if meta.get("one_time"):
            counts[event] = counts.get(event, 0) + run_count
    for event, count in (fixed_events_per_run or {}).items():
        if event not in pricing["tarifas_usd"]:
            raise QuoteError(f"Evento fijo sin tarifa vigente: {event}")
        counts[event] = counts.get(event, 0) + int(count) * run_count
    total_usd = sum(pricing["tarifas_usd"][event] * count for event, count in counts.items())
    return {**pricing, "fx": fx, "event_counts": counts,
            "estimated_event_usd": round(total_usd, 8),
            "estimated_clp": round(total_usd * fx["rate"], 2),
            "minimal_max_total_charge_clp": round(float(pricing.get("minimal_max_total_charge_usd") or 0) * fx["rate"], 2),
            "max_items_per_run": result_limit, "runs": run_count,
            "proxy_included_or_unknown": True,
            "nota": "La estimación usa tarifas de eventos; maxTotalChargeUsd/maxItems se fijan en el run cuando Apify lo admite."}
