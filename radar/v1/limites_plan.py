"""Detección observacional de límites de plan de actores Apify.

La detección genera alertas y metadatos; nunca ajusta el umbral N ni ejecuta
actores. Un límite nuevo se registra desde una advertencia explícita o desde
dos observaciones concordantes cuando el proveedor no entrega advertencia.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


_LIMIT_RE = re.compile(
    r"(?:at\s+most|up\s+to|max(?:imum)?|máximo)\s+(\d+)\s+(?:rows?|filas?)",
    re.IGNORECASE,
)


def _messages(response: dict[str, Any]) -> list[str]:
    values: list[str] = []
    for key in ("actorNotice", "error_message", "errorMessage", "statusMessage", "notice"):
        value = response.get(key)
        if isinstance(value, str) and value.strip():
            values.append(value.strip())
    for row in response.get("raw_items") or []:
        if not isinstance(row, dict):
            continue
        for key in ("notice", "message", "error", "text"):
            value = row.get(key)
            if isinstance(value, str) and value.strip():
                values.append(value.strip())
    for row in response.get("items") or []:
        if isinstance(row, dict) and str(row.get("type", "")).lower() in {"notice", "error"}:
            values.extend(str(row[k]) for k in ("notice", "message", "error", "text") if row.get(k))
    return list(dict.fromkeys(values))


def extract_plan_warning(response: dict[str, Any]) -> tuple[str | None, int | None]:
    """Devuelve texto explícito y límite numérico si está presente."""
    messages = _messages(response)
    warning = next((m for m in messages if _LIMIT_RE.search(m)), None)
    if warning is None:
        warning = next((m for m in messages if re.search(r"free plan|plan gratuito|plan free", m, re.I)), None)
    match = _LIMIT_RE.search(warning or "")
    return warning, int(match.group(1)) if match else None


def observe_plan_limit(*, actor_id: str, requested: int, obtained: int,
                       response: dict[str, Any], registry_path: str | Path,
                       history: list[dict[str, Any]] | None = None,
                       detected_at: datetime | None = None) -> dict[str, Any] | None:
    """Registra un límite o un cambio observado en ``actores.json``.

    Una advertencia explícita basta como evidencia inicial. Sin advertencia,
    el mismo tope debe aparecer en dos ejecuciones con solicitud >=20.
    Un resultado superior a un límite conocido genera alerta de cambio, pero
    la decisión de recalibrar sigue siendo humana.
    """
    path = Path(registry_path)
    registry = json.loads(path.read_text(encoding="utf-8"))
    limits = registry.setdefault("limite_plan_observado", {})
    prior = limits.get(actor_id) or {}
    previous = prior.get("limite_filas_por_busqueda")
    warning, explicit_limit = extract_plan_warning(response)
    requested, obtained = int(requested), int(obtained)
    current_date = (detected_at or datetime.now(timezone.utc)).astimezone(timezone.utc).date().isoformat()
    run_id = response.get("run_id") or response.get("runId")
    observed_limit: int | None = None
    alert_type: str | None = None

    if isinstance(previous, int) and obtained > previous and requested > previous:
        observed_limit = obtained
        alert_type = "cambio_plan_detectado"
    elif explicit_limit is not None and requested > explicit_limit and obtained == explicit_limit:
        observed_limit = explicit_limit
        alert_type = "limite_plan_detectado"
    elif explicit_limit is None and requested >= 20 and obtained < requested:
        same = sum(1 for item in (history or [])
                   if int(item.get("requested", 0)) >= 20
                   and int(item.get("obtained", -1)) == obtained)
        if same >= 1:
            observed_limit = obtained
            alert_type = "limite_plan_detectado"

    if observed_limit is None:
        return None

    evidence = list(prior.get("evidencia_run_ids") or [])
    if run_id and run_id not in evidence:
        evidence.append(run_id)
    entry = {
        **prior,
        "limite_filas_por_busqueda": observed_limit,
        "detectado_en": current_date,
        "evidencia_run_ids": evidence,
        "plan_actual_conocido": prior.get("plan_actual_conocido") or "free",
        "ultima_corrida": {
            "results_limit_solicitado": requested,
            "resultados_obtenidos": obtained,
            "run_id": run_id,
        },
        "notas": warning or prior.get("notas") or "Límite inferido por resultados repetidos; verificar el plan en Apify.",
    }
    if alert_type == "cambio_plan_detectado":
        entry["limite_anterior"] = previous
        entry["cambio_plan_detectado"] = True
        entry["notas"] = "Resultado superior al límite observado previamente; revisar y decidir si recalibrar N."
    else:
        entry["cambio_plan_detectado"] = False
    limits[actor_id] = entry
    path.write_text(json.dumps(registry, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "actor_id": actor_id,
        "tipo": alert_type,
        "limite_filas": observed_limit,
        "limite_anterior": previous if alert_type == "cambio_plan_detectado" else None,
        "results_limit_solicitado_ultima_corrida": requested,
        "obtenidos_ultima_corrida": obtained,
        "fecha_deteccion": current_date,
        "run_id": run_id,
        "advertencia_plan": warning,
        "recomendacion": (
            "El límite observado cambió. Revisar el plan Apify y decidir manualmente si recalibrar N."
            if alert_type == "cambio_plan_detectado"
            else "Límite de plan detectado; evaluar plan Apify y mantener N sin cambios hasta decisión del usuario."
        ),
    }


def dashboard_plan_alerts(registry_path: str | Path) -> list[dict[str, Any]]:
    """Proyecta límites conocidos del registro en alertas del dashboard."""
    path = Path(registry_path)
    if not path.exists():
        return []
    registry = json.loads(path.read_text(encoding="utf-8"))
    alerts = []
    for actor_id, entry in (registry.get("limite_plan_observado") or {}).items():
        limit = entry.get("limite_filas_por_busqueda")
        if limit is None:
            continue
        last = entry.get("ultima_corrida") or {}
        changed = bool(entry.get("cambio_plan_detectado"))
        alerts.append({
            "actor_id": actor_id,
            "tipo": "cambio_plan_detectado" if changed else "limite_plan_detectado",
            "limite_filas": limit,
            "limite_anterior": entry.get("limite_anterior") if changed else None,
            "plan_actual_conocido": entry.get("plan_actual_conocido"),
            "results_limit_solicitado_ultima_corrida": last.get("results_limit_solicitado"),
            "obtenidos_ultima_corrida": last.get("resultados_obtenidos"),
            "fecha_deteccion": entry.get("detectado_en"),
            "evidencia_run_ids": entry.get("evidencia_run_ids") or [],
            "advertencia_plan": entry.get("notas"),
            "recomendacion": (
                "El límite observado cambió. Revisar el plan vigente de Apify y decidir manualmente si recalibrar N."
                if changed else "Límite observado; el sistema no modifica automáticamente el umbral N."
            ),
        })
    return alerts
