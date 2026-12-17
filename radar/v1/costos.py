"""Estimación determinística de costos; no ejecuta ni consulta actores."""

from __future__ import annotations


def estimate_actor_cost(actor: dict, event_counts: dict[str, float], *, usd_to_clp: float, proxy_gb: float = 0) -> dict:
    if usd_to_clp <= 0 or proxy_gb < 0:
        raise ValueError("Tipo de cambio debe ser positivo y proxy no negativo")
    rates = {row["evento"]: float(row["precio"]) for row in actor.get("tarifas_usd", [])}
    unknown = sorted(set(event_counts) - set(rates))
    if unknown:
        raise ValueError(f"Eventos sin tarifa registrada: {', '.join(unknown)}")
    event_cost = sum(rates[event] * count for event, count in event_counts.items())
    proxy_rate = float(actor.get("costos_plataforma_usd_por_unidad", {}).get("proxy_residencial_transfer_gbyte", 0))
    proxy_cost = proxy_rate * proxy_gb
    total_usd = event_cost + proxy_cost
    return {
        "actor_id": actor["actor_id"],
        "eventos_usd": round(event_cost, 6),
        "proxy_usd": round(proxy_cost, 6),
        "total_usd": round(total_usd, 6),
        "total_clp": round(total_usd * usd_to_clp, 2),
        "tarifa_estado": "referencia_no_verificada",
        "ejecuta_actor": False,
    }


def check_stage_budget(estimates: list[dict], *, stage: str, config: dict, margin: float = 0.10) -> dict:
    costs = [float(item["total_clp"]) for item in estimates]
    base = sum(costs)
    maximum = round(base * (1 + margin), 2)
    stage_cap = float(config["presupuesto"]["topes_etapa"][stage])
    sweep_cap = float(config["presupuesto"]["tope_barrida_clp"])
    cap = min(stage_cap, sweep_cap)
    return {
        "etapa": stage,
        "costo_base_clp": round(base, 2),
        "costo_maximo_clp": maximum,
        "tope_etapa_clp": stage_cap,
        "tope_barrida_clp": sweep_cap,
        "dentro_del_tope": maximum <= cap,
        "estado": "planificada" if maximum <= cap else "detenida_presupuesto",
    }
