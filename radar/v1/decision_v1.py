"""Muestreo y veredictos v1 limitados explícitamente a la muestra observada.

La cobertura de reseñas se calcula como publicaciones relevantes con resultado
de consulta verificable / publicaciones relevantes. No se estima usando reseñas
de catálogo, porque no son un denominador de cobertura ni evidencia de Chile.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
import json
from pathlib import Path
import warnings
from typing import Any, Iterable

from .captura import _confidence


def _local_id(row: dict[str, Any], platform: str) -> str | None:
    if platform == "mercadolibre_cl":
        value = row.get("itemId") or row.get("item_id") or row.get("id")
    elif platform == "falabella_cl":
        value = row.get("sku_id") or row.get("sku") or row.get("product_id") or row.get("id")
    else:
        value = row.get("id") or row.get("itemId")
    return str(value) if value not in (None, "") else None


def _review_fields(row: dict[str, Any]) -> tuple[str | None, str | None, str | None, float]:
    value = row.get("valor_normalizado")
    value = value if isinstance(value, dict) else {}
    review_id = value.get("review_id") or row.get("review_id")
    raw_date = row.get("fecha_resena") or value.get("fecha") or row.get("valor_original")
    item_id = value.get("review_item_id") or row.get("review_item_id")
    try:
        confidence = float(row.get("confianza_vinculo") or 0)
    except (TypeError, ValueError):
        confidence = 0
    return (str(review_id) if review_id else None,
            str(raw_date) if raw_date else None,
            str(item_id) if item_id else None,
            confidence)


def _as_date(value: str | date | datetime | None) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date()
    except ValueError:
        try:
            return date.fromisoformat(str(value)[:10])
        except ValueError:
            return None


def verified_review_outcome_listing_ids(
    actor_rows: Iterable[dict[str, Any]], listing_ids: Iterable[str]
) -> set[str]:
    """IDs with an explicit complete/no-reviews result from the reviews actor.

    Capped/incomplete product results do not count as a zero-review outcome.
    IDs are normalized only by removing the MLC prefix punctuation emitted by
    known URLs; no semantic or catalog matching is attempted.
    """
    expected = {str(value): str(value) for value in listing_ids}
    normalized = {str(value).replace("-", "").upper(): str(value) for value in listing_ids}
    covered: set[str] = set()
    for row in actor_rows:
        if not isinstance(row, dict) or row.get("record_type") != "product":
            continue
        status = str(row.get("status") or "").lower()
        verdict = str(row.get("verdict") or "").upper()
        complete = status == "no_reviews" or verdict == "COMPLETE"
        if not complete:
            continue
        local_id = str(row.get("product_id") or row.get("review_item_id") or "")
        target = expected.get(local_id) or normalized.get(local_id.replace("-", "").upper())
        if target:
            covered.add(target)
    return covered


def analyze_sample(
    listings: Iterable[dict[str, Any]],
    *,
    platform: str,
    canonical_concept: str,
    requested: int,
    review_observations: Iterable[dict[str, Any]] = (),
    review_outcome_listing_ids: Iterable[str] | None = None,
    today: date | None = None,
    minimum_review_sample: int = 40,
    recent_days: int = 90,
) -> dict[str, Any]:
    """Deduplica y clasifica resultados; distingue señal positiva de cobertura.

    `review_outcome_listing_ids` debe contener IDs para los que el actor tuvo
    resultado completo, incluso si encontró cero reseñas. Sin ese dato no se
    puede interpretar la ausencia de reseñas como señal negativa.
    """
    today = today or datetime.now(timezone.utc).date()
    rows = [row for row in listings if isinstance(row, dict)]
    unique: dict[str, dict[str, Any]] = {}
    for index, row in enumerate(rows):
        key = _local_id(row, platform) or f"sin_id:{index}"
        unique.setdefault(key, row)
    relevant = {
        key: row for key, row in unique.items()
        if _confidence(canonical_concept, str(row.get("title") or row.get("name") or "")) >= 0.67
    }
    outcomes = {str(value) for value in (review_outcome_listing_ids or [])}
    covered = {key for key in relevant if key in outcomes}
    coverage = len(covered) / len(relevant) if relevant else None

    recent_reviews: dict[str, tuple[str, str]] = {}
    listings_with_recent: set[str] = set()
    all_pub_reviews: dict[str, tuple[date, str]] = {}
    for obs in review_observations:
        if not isinstance(obs, dict) or obs.get("alcance") != "publicacion":
            continue
        if obs.get("fuente") not in {None, "mercadolibre_cl"}:
            continue
        review_id, raw_date, item_id, confidence = _review_fields(obs)
        d = _as_date(raw_date)
        if not review_id or not d or not item_id or item_id not in relevant or confidence < 0.7:
            continue
        if d > today or (today - d).days > recent_days:
            continue
        all_pub_reviews[review_id] = (d, item_id)
        listings_with_recent.add(item_id)
    recent_reviews = {rid: (str(d), item_id) for rid, (d, item_id) in all_pub_reviews.items()}

    sellers_with_stock_reviews: set[str] = set()
    seller_identity_observed = False
    by_id = {_local_id(row, platform): row for row in relevant.values()}
    for item_id in listings_with_recent:
        row = by_id.get(item_id)
        if not row:
            continue
        try:
            quantity_positive = float(row.get("available_quantity") or 0) > 0
        except (TypeError, ValueError):
            quantity_positive = False
        has_stock = row.get("in_stock") is True or quantity_positive
        seller = row.get("seller_id") or row.get("sellerId")
        if has_stock and seller:
            seller_identity_observed = True
        if has_stock and seller:
            sellers_with_stock_reviews.add(str(seller))

    return {
        "n_solicitados": max(0, int(requested)),
        "n_obtenidos": len(rows),
        "n_unicos": len(unique),
        "n_relevantes": len(relevant),
        "n_con_resenas_recientes_90d": len(listings_with_recent),
        "n_efectivo_busqueda": len(relevant),
        "n_efectivo_resenas": len(covered),
        "ids_con_resultado_resenas": sorted(covered),
        "cobertura_muestra": coverage,
        "resenas_publicacion_fechadas_90d": len(recent_reviews),
        "publicaciones_con_resenas_publicacion_90d": len(listings_with_recent),
        "vendedores_con_stock_y_resenas": len(sellers_with_stock_reviews) if seller_identity_observed else None,
        "ids_relevantes": sorted(relevant),
        "minimo_efectivo_requerido": minimum_review_sample,
        "estado_muestra": "suficiente" if len(covered) >= minimum_review_sample else "muestra_insuficiente_efectiva",
    }


def recency_index(
    review_observations: Iterable[dict[str, Any]],
    *,
    today: date | None = None,
    current_window_coverage: float | None = None,
    previous_window_coverage: float | None = None,
    minimum_coverage: float = 0.3,
) -> dict[str, Any]:
    """Calcula índice descriptivo de reseñas de publicación en la muestra.

    Cobertura de ventanas debe ser aportada por una medida verificable del
    actor. No se infiere a partir de reseñas de catálogo ni de conteos globales.
    """
    today = today or datetime.now(timezone.utc).date()
    current_start = today.fromordinal(today.toordinal() - 29)
    previous_start = today.fromordinal(today.toordinal() - 89)
    previous_end = current_start.fromordinal(current_start.toordinal() - 1)
    ids_current: set[str] = set()
    ids_previous: set[str] = set()
    for obs in review_observations:
        if not isinstance(obs, dict) or obs.get("alcance") != "publicacion":
            continue
        if obs.get("fuente") not in {None, "mercadolibre_cl"}:
            continue
        review_id, raw_date, item_id, confidence = _review_fields(obs)
        d = _as_date(raw_date)
        if not review_id or not item_id or not d or confidence < 0.7 or d > today:
            continue
        if current_start <= d <= today:
            ids_current.add(review_id)
        elif previous_start <= d <= previous_end:
            ids_previous.add(review_id)

    cov_ok = (current_window_coverage is not None and previous_window_coverage is not None
              and current_window_coverage >= minimum_coverage
              and previous_window_coverage >= minimum_coverage)
    common = {
        "ventana_actual": {"desde": current_start.isoformat(), "hasta": today.isoformat(), "dias": 30},
        "ventana_previa": {"desde": previous_start.isoformat(), "hasta": previous_end.isoformat(), "dias": 60},
        "resenas_actuales_muestra": len(ids_current),
        "resenas_previas_muestra": len(ids_previous),
        "cobertura_actual": current_window_coverage,
        "cobertura_previa": previous_window_coverage,
        "fuente_fechas": "mercadolibre_cl:reseñas_individuales_de_publicacion",
        "alcance": "solo_muestra",
    }
    if not cov_ok:
        return common | {"indice_recencia_muestra": None, "estado": "no_calculable",
                         "razon": "no_calculable_cobertura_insuficiente"}
    cur = len(ids_current) / 30
    prev = len(ids_previous) / 60
    if prev == 0 and cur > 0:
        return common | {"indice_recencia_muestra": None, "estado": "actividad_emergente_en_muestra",
                         "razon": "ventana_previa_sin_resenas_y_actual_con_actividad"}
    if prev == 0 and cur == 0:
        return common | {"indice_recencia_muestra": None, "estado": "sin_actividad_observable",
                         "razon": "ambas_ventanas_sin_resenas"}
    value = cur / prev
    label = "estable_en_muestra" if 0.8 <= value <= 1.5 else (
        "actividad_reciente_en_muestra" if value > 1.5 else "actividad_menor_en_muestra"
    )
    return common | {"indice_recencia_muestra": round(value, 4), "estado": label, "razon": None}


def decide_sample(
    sample: dict[str, Any],
    recency: dict[str, Any],
    *,
    stable: dict[str, Any] | None = None,
    emergent: dict[str, Any] | None = None,
    minimum_effective_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Aplica gates provisionales y solo emite conclusión sobre la muestra."""
    stable = stable or {"muestra_efectiva_minima": 40, "resenas_publicacion_90d_min": 15,
                        "vendedores_con_stock_y_resenas_max": 5, "cobertura_muestra_min": 0.3}
    emergent = emergent or {"muestra_efectiva_minima": 40, "resenas_publicacion_90d_min": 10,
                            "indice_recencia_muestra_min": 1.5}
    if minimum_effective_config is None:
        minimum_effective_config = json.loads(Path(__file__).with_name("config_v1.json").read_text(encoding="utf-8")).get("n_efectivo_minimo", {})
    threshold = minimum_effective_config.get("valor")
    if threshold is None:
        threshold = stable.get("muestra_efectiva_minima")
        if threshold is None:
            raise ValueError("Falta n_efectivo_minimo.valor y el umbral legacy")
        warnings.warn("n_efectivo_minimo no calibrado; se usa umbral legacy", UserWarning, stacklevel=2)
    if isinstance(threshold, bool) or int(threshold) < 1:
        raise ValueError("n_efectivo_minimo debe ser entero positivo")
    threshold = int(threshold)
    n = int(sample.get("n_efectivo_resenas", 0))
    rel_n = int(sample.get("n_unicos", 0))
    relevant = int(sample.get("n_relevantes", 0))
    relevance = (relevant / rel_n) if rel_n else None
    coverage = sample.get("cobertura_muestra")
    reviews = int(sample.get("resenas_publicacion_fechadas_90d", 0))
    seller_value = sample.get("vendedores_con_stock_y_resenas")
    sellers = int(seller_value) if seller_value is not None else None
    index = recency.get("indice_recencia_muestra")
    prefix = {"n_efectivo": n, "n_unicos": rel_n, "n_relevantes": relevant,
              "relevancia": relevance, "cobertura_muestra": coverage,
              "resenas_publicacion_90d": reviews, "vendedores_con_stock_y_resenas": sellers,
              "alcance_veredicto": "solo_muestra_observada", "calibracion": "provisional_v1"}
    if n < threshold:
        return prefix | {"veredicto": "INDETERMINADO", "razon": "muestra_insuficiente_efectiva",
                         "veredicto_texto": f"INDETERMINADO · muestra_insuficiente · N_efectivo={n} < {threshold}"}
    if coverage is None or float(coverage) < float(stable["cobertura_muestra_min"]):
        return prefix | {"veredicto": "INDETERMINADO", "razon": "cobertura_insuficiente",
                         "veredicto_texto": f"INDETERMINADO · cobertura_insuficiente · cobertura={coverage}"}

    # Rechazo conservador: el denominador representa publicaciones con resultado
    # de reseñas verificado, incluyendo explícitamente publicaciones con cero.
    if reviews < 3:
        return prefix | {"veredicto": "NO_CUMPLE", "razon": "demanda_debil_en_muestra",
                         "veredicto_texto": f"NO_CUMPLE · demanda_debil_en_muestra · en_muestra_N_efectivo={n}"}
    if sellers is not None and sellers > 20:
        return prefix | {"veredicto": "NO_CUMPLE", "razon": "muestra_concentrada",
                         "veredicto_texto": f"NO_CUMPLE · muestra_concentrada · en_muestra_N_efectivo={n}"}
    if (index is not None and float(index) < 0.5
            and recency.get("cobertura_actual", 0) >= 0.3
            and recency.get("cobertura_previa", 0) >= 0.3):
        return prefix | {"veredicto": "NO_CUMPLE", "razon": "actividad_declinante_en_muestra",
                         "veredicto_texto": f"NO_CUMPLE · actividad_declinante_en_muestra · en_muestra_N_efectivo={n}"}

    stable_ok = (reviews >= int(stable["resenas_publicacion_90d_min"])
                 and sellers is not None
                 and sellers <= int(stable["vendedores_con_stock_y_resenas_max"]))
    emergent_ok = (reviews >= int(emergent["resenas_publicacion_90d_min"])
                   and recency.get("estado") == "actividad_emergente_en_muestra") or (
                   reviews >= int(emergent["resenas_publicacion_90d_min"])
                   and index is not None and float(index) >= float(emergent["indice_recencia_muestra_min"]))
    if stable_ok or emergent_ok:
        route = "estable" if stable_ok else "emergente_en_muestra"
        return prefix | {"veredicto": "CUMPLE", "ruta": route,
                         "veredicto_texto": f"CUMPLE · en_muestra_N_efectivo={n} · relevancia={relevance:.0%} · cobertura={float(coverage):.0%}"}
    return prefix | {"veredicto": "INDETERMINADO", "razon": "no_se_alcanza_umbral_v1",
                     "veredicto_texto": f"INDETERMINADO · no_se_alcanza_umbral_v1 · en_muestra_N_efectivo={n}"}


def platform_views(platform_decisions: dict[str, dict]) -> dict[str, Any]:
    """Devuelve resultados por plataforma sin fusionar veredictos heterogéneos."""
    return {"por_plataforma": platform_decisions,
            "corroboracion": "no_comparable_en_v1",
            "nota": "No se fusionan veredictos: ML y Falabella no aportan métricas equivalentes de demanda."}


def assess_review_sample(
    listings: Iterable[dict[str, Any]],
    actor_review_rows: Iterable[dict[str, Any]],
    review_observations: Iterable[dict[str, Any]],
    *,
    platform: str,
    canonical_concept: str,
    requested: int,
    today: date | None = None,
    minimum_effective: int = 40,
    minimum_window_coverage: float = 0.3,
    stable_thresholds: dict[str, Any] | None = None,
    emergent_thresholds: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Pipeline reusable de extracción -> cobertura -> recencia -> veredicto.

    El resultado separa publicaciones relevantes de positivas; la cobertura
    solo incluye estados COMPLETE/no_reviews emitidos por el actor.
    """
    listing_rows = list(listings)
    actor_rows = list(actor_review_rows)
    configured = json.loads(Path(__file__).with_name("config_v1.json").read_text(encoding="utf-8")).get("n_efectivo_minimo", {})
    if configured.get("valor") is not None:
        minimum_effective = int(configured["valor"])
    elif stable_thresholds and stable_thresholds.get("muestra_efectiva_minima") is not None:
        warnings.warn("n_efectivo_minimo no calibrado; se usa umbral legacy", UserWarning, stacklevel=2)
        minimum_effective = int(stable_thresholds["muestra_efectiva_minima"])
    else:
        raise ValueError("Falta n_efectivo_minimo.valor y el umbral legacy")
    review_rows = list(review_observations)
    listing_ids = [
        local_id for row in listing_rows
        if (local_id := _local_id(row, platform)) is not None
    ]
    complete_ids = verified_review_outcome_listing_ids(actor_rows, listing_ids)
    sample = analyze_sample(
        listing_rows, platform=platform, canonical_concept=canonical_concept,
        requested=requested, review_observations=review_rows,
        review_outcome_listing_ids=complete_ids, today=today,
        minimum_review_sample=minimum_effective,
    )
    complete_reviews = []
    for observation in review_rows:
        _, _, item_id, _ = _review_fields(observation)
        if item_id in complete_ids:
            complete_reviews.append(observation)
    # Fracción con reseña observada, separada para cada ventana; no es
    # prueba de exhaustividad de extracción ni de representatividad.
    day = today or datetime.now(timezone.utc).date()
    relevant_ids = set(sample["ids_relevantes"])
    current_ids, previous_ids = set(), set()
    for observation in review_rows:
        if observation.get("alcance") != "publicacion" or observation.get("fuente") not in {None, "mercadolibre_cl"}:
            continue
        review_id, raw_date, item_id, confidence = _review_fields(observation)
        when = _as_date(raw_date)
        if not review_id or item_id not in relevant_ids or confidence < 0.7 or not when:
            continue
        age = (day - when).days
        if 0 <= age < 30:
            current_ids.add(item_id)
        elif 30 <= age < 90:
            previous_ids.add(item_id)
    denominator = len(relevant_ids)
    current_coverage = len(current_ids) / denominator if denominator else None
    previous_coverage = len(previous_ids) / denominator if denominator else None
    recency = recency_index(
        complete_reviews, today=today,
        current_window_coverage=current_coverage,
        previous_window_coverage=previous_coverage,
        minimum_coverage=minimum_window_coverage,
    )
    recency["nota_cobertura"] = "Fracción de publicaciones con reseña observada; no acredita extracción exhaustiva por ventana."

    decision = decide_sample(sample, recency, stable=stable_thresholds,
                             emergent=emergent_thresholds)
    return {"muestra": sample, "indice_recencia_muestra": recency,
            "decision": decision, "complete_review_listing_ids": sorted(complete_ids)}
