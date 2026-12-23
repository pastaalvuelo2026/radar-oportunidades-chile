"""Proyección de lectura de resultados originales. No consulta ni recalcula reseñas."""
from datetime import timedelta, timezone
from zoneinfo import ZoneInfo
from analysis_product import parse_date

UNKNOWN = "no sé"


def slot(values, index):
    return values[index] if isinstance(values, list) and len(values) > index else UNKNOWN


def numeric(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def temporal_context(analysis, sources=()):
    """Los índices originales son reciente, anterior y más antiguo."""
    ref = parse_date(analysis.get("analysis_reference_at"))
    ref = ref.astimezone(timezone.utc) if ref else None
    chile = ZoneInfo("America/Santiago")
    counts = analysis.get("counts_cl_30d")
    changes = analysis.get("variation_observed_pct")
    periods = []
    for i in (2, 1, 0):
        change = slot(changes, i) if i < 2 else UNKNOWN
        periods.append({
            "period": ("últimos 30 días", "30–59 días atrás", "60–89 días atrás")[i],
            "start_exclusive_utc": (ref - timedelta(days=(i+1)*30)).isoformat() if ref else UNKNOWN,
            "end_inclusive_utc": (ref - timedelta(days=i*30)).isoformat() if ref else UNKNOWN,
            "start_exclusive_chile": (ref - timedelta(days=(i+1)*30)).astimezone(chile).isoformat() if ref else UNKNOWN,
            "end_inclusive_chile": (ref - timedelta(days=i*30)).astimezone(chile).isoformat() if ref else UNKNOWN,
            "chilean_reviews_observed": slot(counts, i),
            "daily_observed": slot(analysis.get("daily_observed"), i),
            "weekly_observed": slot(analysis.get("weekly_observed"), i),
            "change_vs_previous_pct": change if numeric(change) else UNKNOWN,
        })
    # Descripción de la serie observada, sin modificar momentum ni decisión.
    earlier, recent = slot(changes, 1), slot(changes, 0)
    if numeric(earlier) and numeric(recent) and earlier < 0 < recent:
        description = "recuperación observada después de una caída"
    elif numeric(earlier) and numeric(recent) and earlier > 0 and recent > 0:
        description = "crecimiento observado en períodos consecutivos"
    elif numeric(recent) and recent > 0:
        description = "subida reciente observada"
    else:
        description = UNKNOWN
    review_sources = [
        {"source": s.get("source") or UNKNOWN, "run_id": s.get("run_id") or s.get("actor_run_id") or UNKNOWN,
         "captured_at": s.get("captured_at") or UNKNOWN,
         "acquisition": s.get("acquisition") or UNKNOWN}
        for s in sources or () if isinstance(s, dict) and s.get("source") in ("reviews", "review_backup", "listing_reviews")
    ]
    return {
        "analysis_reference_at": ref.isoformat() if ref else UNKNOWN,
        "analysis_reference_chile": ref.astimezone(chile).isoformat() if ref else UNKNOWN,
        "reference_note": "instante de cálculo" if ref else "fecha de referencia histórica desconocida",
        "order": "del período más antiguo al más reciente",
        "scope": ("reseñas de publicación con país Chile informado" if analysis.get("subject_type") == "listing"
                  else "reseñas de catálogo con país Chile informado"),
        "periods": periods,
        "review_sources": review_sources or UNKNOWN,
        "coverage": analysis.get("coverage", UNKNOWN),
        "momentum_observed": analysis.get("momentum_observed", UNKNOWN),
        "momentum_validated": analysis.get("momentum_validated", UNKNOWN),
        "momentum_status": analysis.get("momentum_status", UNKNOWN),
        "confidence": analysis.get("confidence", UNKNOWN),
        "observed_description": description,
    }
