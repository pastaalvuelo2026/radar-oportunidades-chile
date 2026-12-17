"""Dashboard de presupuesto v1; consultas pasivas, no ejecuta actores."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any


def _number(value: Any) -> float:
    if value is None:
        return 0.0
    if isinstance(value, Decimal):
        return float(value)
    return float(value)


def _json_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    if isinstance(value, list):
        return [_json_value(item) for item in value]
    if isinstance(value, dict):
        return {key: _json_value(item) for key, item in value.items()}
    return value


def generar_dashboard_presupuesto(repository, *, config: dict, now: datetime | None = None,
                                  output_dir: str | Path | None = None,
                                  actores_path: str | Path | None = None) -> dict:
    """Construye y opcionalmente escribe ``runs/<fecha>/presupuesto.json``.

    ``repository.budget_dashboard_data`` es el único acceso a datos; tests
    inyectan fixtures y producción consulta vistas radar_v1.
    """
    now = now or datetime.now(timezone.utc)
    month_start = now.astimezone(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    month_end = (month_start.replace(day=28) + __import__("datetime").timedelta(days=4)).replace(day=1)
    data = repository.budget_dashboard_data(month_start=month_start, month_end=month_end)
    monthly = data.get("monthly") or []
    row = monthly[-1] if monthly else {}
    spend_usd = _number(row.get("gasto_usd"))
    real_usd = _number(row.get("gasto_real_usd"))
    approximate_usd = _number(row.get("gasto_aproximado_usd"))
    cfg = config.get("presupuesto", {})
    levels = cfg.get("niveles", {})
    global_cap = _number(levels.get("global_mensual_usd", 100))
    alerts: list[str] = []
    pct = spend_usd / global_cap * 100 if global_cap else 0
    if pct >= 100:
        alerts.append("detenida_presupuesto_global_mensual")
    elif pct >= 80:
        alerts.append("alerta_presupuesto_global_grave")
    elif pct >= 50:
        alerts.append("alerta_presupuesto_global_leve")
    concept_cap_clp = _number(levels.get("por_concepto_mensual_clp", 3000))
    fx = _number(cfg.get("tipo_cambio_clp_usd", 900))
    concept_cap_usd = concept_cap_clp / fx if fx else 0
    concept_rows = _json_value(data.get("concepts") or [])
    for concept in concept_rows:
        spend = _number(concept.get("gasto_usd"))
        concept_pct = spend / concept_cap_usd * 100 if concept_cap_usd else 0
        concept["tope_mensual_usd"] = round(concept_cap_usd, 4)
        concept["porcentaje_usado"] = round(concept_pct, 2)
        if concept_pct >= 100:
            alerts.append(f"detenida_presupuesto_concepto:{concept.get('concepto_id')}")
        elif concept_pct >= 80:
            alerts.append(f"alerta_presupuesto_concepto_grave:{concept.get('concepto_id')}")
        elif concept_pct >= 50:
            alerts.append(f"alerta_presupuesto_concepto_leve:{concept.get('concepto_id')}")
    pending = data.get("pending") or {}
    pending_count = int(pending.get("pendientes_conciliacion") or 0)
    if pending_count > 3:
        alerts.append("reservas_pendientes_bloquean_nuevas_ejecuciones")
    unknown_cost = int(data.get("no_cost") or 0)
    if unknown_cost > 5:
        alerts.append("ejecuciones_sin_costo_final_requieren_conciliacion")
    reuse_rows = data.get("reuse") or []
    reuse = reuse_rows[-1] if reuse_rows else {}
    from .limites_plan import dashboard_plan_alerts
    plan_path = actores_path or Path(__file__).with_name("actores.json")
    plan_alerts = dashboard_plan_alerts(plan_path)
    next_month = month_end
    dashboard = {
        "mes": month_start.strftime("%Y-%m"),
        "global_mensual_usd": global_cap,
        "global_mensual_clp": global_cap * _number(cfg.get("tipo_cambio_clp_usd", 900)),
        "gasto_mes_usd": round(spend_usd, 4),
        "gasto_real_usd": round(real_usd, 4),
        "gasto_aproximado_usd": round(approximate_usd, 4),
        "porcentaje_usado": round(pct, 2),
        "por_concepto": concept_rows,
        "por_actor": _json_value(data.get("actors") or []),
        "alertas_activas": alerts,
        "alertas_plan_apify": plan_alerts,
        "proxima_renovacion": next_month.isoformat().replace("+00:00", "Z"),
        "overrides_usados_mes": _json_value(data.get("overrides") or []),
        "reservas_pendientes": {
            "total": int(pending.get("total_pendientes") or 0),
            "pendientes_conciliacion": pending_count,
            "en_curso": int(pending.get("en_curso") or 0),
            "usd_retenido_pendiente": _number(pending.get("usd_retenido_pendiente")),
            "usd_retenido_en_curso": _number(pending.get("usd_retenido_en_curso")),
        },
        "tasa_reutilizacion": {
            "porcentaje_llamadas_evitadas": _number(reuse.get("porcentaje_llamadas_evitadas")),
            "porcentaje_filas_reutilizadas": _number(reuse.get("porcentaje_filas_reutilizadas")),
            "costo_evitado_estimado_usd": (None if reuse.get("costo_evitado_estimado_usd") is None else _number(reuse.get("costo_evitado_estimado_usd"))),
            "costo_evitado_es_estimacion": True,
            "costo_evitado_disponible": reuse.get("costo_evitado_estimado_usd") is not None,
        },
        "backfill_aproximado_usd": round(_number(data.get("backfill_usd")), 4),
        "backfill_fx_aproximado": True,
        "ejecuciones_sin_costo_final": unknown_cost,
    }
    if output_dir is not None:
        out = Path(output_dir) / now.astimezone(timezone.utc).strftime("%Y-%m-%d") / "presupuesto.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(dashboard, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
        dashboard["archivo"] = str(out)
    return dashboard
