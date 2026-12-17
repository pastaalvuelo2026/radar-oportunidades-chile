"""Delta entre dos capturas compatibles. No calcula series temporales v1."""

from __future__ import annotations

from datetime import date, datetime
from typing import Sequence


def _date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
        except ValueError:
            return date.fromisoformat(value[:10])
    return None


def _period_days(snapshot: dict) -> int | None:
    start, end = _date(snapshot.get("periodo_inicio")), _date(snapshot.get("periodo_fin"))
    return (end - start).days if start and end else None


def calculate_delta(previous: dict | None, latest: dict | None, *, window_days: tuple[int, int] = (14, 30)) -> dict:
    if previous is None or latest is None:
        return {"estado": "INDETERMINADO", "razon": "sin_segunda_medicion", "delta_porcentual": None}
    required = ("concepto_id", "parametros_hash", "metodo_muestreo", "fuente", "metrica")
    if any(previous.get(key) != latest.get(key) for key in required):
        return {"estado": "INDETERMINADO", "razon": "snapshots_no_comparables", "delta_porcentual": None}
    captured_before = _date(previous.get("fecha_captura"))
    captured_after = _date(latest.get("fecha_captura"))
    if captured_before is None or captured_after is None:
        return {"estado": "INDETERMINADO", "razon": "fecha_captura_faltante", "delta_porcentual": None}
    gap_days = (captured_after - captured_before).days
    if not window_days[0] <= gap_days <= window_days[1]:
        return {"estado": "INDETERMINADO", "razon": "ventana_delta_fuera_de_rango", "delta_porcentual": None, "dias_entre_capturas": gap_days}
    prior_days, latest_days = _period_days(previous), _period_days(latest)
    if prior_days is None or latest_days is None or abs(prior_days - latest_days) > 1:
        return {"estado": "INDETERMINADO", "razon": "periodos_no_comparables", "delta_porcentual": None}
    try:
        old, new = float(previous["valor"]), float(latest["valor"])
    except (KeyError, TypeError, ValueError):
        return {"estado": "INDETERMINADO", "razon": "valor_no_numerico", "delta_porcentual": None}
    if old <= 0:
        return {"estado": "INDETERMINADO", "razon": "base_cero_o_negativa", "delta_porcentual": None}
    delta = (new - old) / old * 100
    return {"estado": "calculado", "razon": None, "delta_porcentual": round(delta, 4), "valor_anterior": old, "valor_actual": new}


def calculate_two_snapshot_delta(snapshots: Sequence[dict]) -> dict:
    if len(snapshots) < 2:
        return calculate_delta(None, None)
    if len(snapshots) != 2:
        return {"estado": "INDETERMINADO", "razon": "series_de_3_o_mas_fuera_de_v1", "delta_porcentual": None}
    ordered = sorted(snapshots, key=lambda item: _date(item.get("fecha_captura")) or date.min)
    return calculate_delta(ordered[0], ordered[1])
