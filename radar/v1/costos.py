"""Estimación determinística de costos; no ejecuta ni consulta actores."""

from __future__ import annotations

from threading import Lock


_TEST_BUDGET_LOCK = Lock()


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


def enrichment_batches(targets: list[str], *, role: str, reviews_per_target: int = 15,
                       max_review_rows_per_call: int = 90) -> list[list[str]]:
    """Split Hyperbach work into safe batches while keeping other roles whole."""
    if role != "resenas":
        return [targets] if targets else []
    if reviews_per_target < 1 or max_review_rows_per_call < 1:
        raise ValueError("Límites de reseñas deben ser positivos")
    size = max(1, min(6, max_review_rows_per_call // reviews_per_target))
    return [targets[i:i + size] for i in range(0, len(targets), size)]


def try_reserve_memory_ledger(ledger: dict, *, reservation_id: str, amount_usd: float,
                              cap_usd: float) -> bool:
    """Atomic deterministic ledger used by concurrency tests, not production storage."""
    with _TEST_BUDGET_LOCK:
        reserved = sum(float(v) for v in ledger.values())
        if amount_usd < 0 or reserved + amount_usd > cap_usd:
            return False
        ledger[reservation_id] = amount_usd
        return True
