"""Construcción de fichas y matrices de presentación Radar v1.

Este módulo transforma datos ya persistidos; no consulta fuentes externas ni
escribe en Neon. Las escrituras a Sheets se realizan mediante ``drive_v1.js``.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .captura import _confidence, normalize_meli_row


DEFAULT_CONFIG = Path(__file__).with_name("config_v1.json")
DEFAULT_FIELDS_META = Path(__file__).with_name("fields_meta.json")


def calcular_score(dimensiones: dict[str, float | None], *, config: dict | None = None,
                   demanda_local_directa: bool) -> dict[str, Any]:
    """Calcula un score ponderado solo si hay cobertura y demanda directa.

    Cada valor disponible debe estar normalizado entre 0 y 1. Los faltantes no
    se convierten en cero: se excluyen y se renormalizan.
    """
    cfg = config or json.loads(DEFAULT_CONFIG.read_text(encoding="utf-8"))
    weights = cfg.get("pesos", {})
    total_weight = sum(float(value) for value in weights.values())
    present = {key: float(value) for key, value in dimensiones.items()
               if value is not None and key in weights}
    if any(value < 0 or value > 1 for value in present.values()):
        raise ValueError("Cada dimensión disponible debe estar entre 0 y 1")
    observed_weight = sum(float(weights[key]) for key in present)
    coverage = observed_weight / total_weight if total_weight else 0.0
    result = {
        "score": None,
        "score_display": None,
        "dimensiones_con_datos": len(present),
        "dimensiones_totales": len(weights),
        "cobertura": coverage,
        "cobertura_texto": f"{len(present)} de {len(weights)} dimensiones",
        "razon": None,
        "calibracion": "provisional (v1)",
    }
    if not demanda_local_directa:
        result["razon"] = "sin_demanda_local_directa"
        return result
    if coverage < float(cfg.get("score_min_coverage", 0.6)):
        result["razon"] = "cobertura_insuficiente"
        return result
    if not present or observed_weight == 0:
        result["razon"] = "sin_dimensiones_con_datos"
        return result
    score = sum(float(weights[key]) * value for key, value in present.items()) / observed_weight
    result.update(score=score, score_display=round(score * float(cfg.get("score_display_scale", 100)), 1), razon="calculado")
    return result


def build_publication_rows(listings: Iterable[dict[str, Any]], *, concept_id: str,
                           snapshot_id: str, canonical_concept: str,
                           selected_for_d6: set[str] | None = None,
                           review_stats: dict[str, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Lista descriptiva por posición, sin ordenar por mérito.

    El campo ``confianza_heuristica`` deja visible que relevancia automática
    es una coincidencia léxica, mientras ``enriquecida_d6`` identifica la
    entrada concreta enviada a Hyperbach.
    """
    selected_for_d6 = selected_for_d6 or set()
    review_stats = review_stats or {}
    rows = []
    for row in sorted(listings, key=lambda item: int(item.get("position") or item.get("posicion") or 10**9)):
        row = normalize_meli_row(row)
        item_id = str(row.get("itemId") or row.get("item_id") or row.get("id") or "")
        if not item_id:
            continue
        title = str(row.get("title") or row.get("titulo") or "")
        confidence = _confidence(canonical_concept, title)
        stats = review_stats.get(item_id, {})
        catalog_id = row.get("productId") or row.get("catalog_product_id")
        sold = row.get("soldQuantity", row.get("vendidos_texto"))
        subtitle = row.get("subtitle")
        if sold is not None and isinstance(subtitle, str) and "vendidos" in subtitle.lower():
            sold = subtitle.split("|")[-1].strip()
        # El payload disponible no permite verificar el alcance vendedor/listing.
        sold_scope = "desconocido" if sold not in (None, "") else "—"
        # A display name in ``seller`` is not a seller identifier.
        seller = row.get("seller_id") or row.get("sellerId")
        review_count = stats.get("resenas_90d")
        if stats.get("estado", "pendiente") == "pendiente":
            review_count = None
        rows.append({
            "concepto_id": concept_id,
            "snapshot_id": snapshot_id,
            "item_id": item_id,
            "seller_id": seller,
            "catalog_product_id": catalog_id,
            "titulo": title,
            "precio_clp": row.get("price", row.get("precio_clp")),
            "stock": row.get("available_quantity", row.get("stock")),
            "envio_full": row.get("fullShipping", row.get("envio_full")),
            "patrocinado": row.get("isSponsored", row.get("patrocinado")),
            "posicion": row.get("position", row.get("posicion")),
            "reviews_count": row.get("reviewCount", row.get("reviews_count")),
            "rating": row.get("rating"),
            "vendidos_texto": sold,
            "vendidos_texto_alcance": sold_scope,
            "confianza_heuristica": confidence,
            "relevante_automatico": confidence >= 0.67,
            "enriquecida_d6": item_id in selected_for_d6,
            "resenas_recientes_observadas": review_count,
            "estado_extraccion_resenas": stats.get("estado", "pendiente"),
            "url_publicacion": row.get("url"),
        })
    return rows


def build_concept_row(*, concept: dict[str, Any], snapshot: dict[str, Any],
                      investigation: dict[str, Any], decision: dict[str, Any],
                      sample: dict[str, Any], recency: dict[str, Any],
                      review_counts: dict[str, Any], score: dict[str, Any],
                      automatic_relevant: int, manually_relevant: int | None,
                      next_action: str) -> dict[str, Any]:
    """Una fila resumen, preservando los nulos como faltantes."""
    return {
        "concepto_id": concept.get("concepto_id"),
        "nombre_canonico": concept.get("nombre_canonico"),
        "nombre_normalizado": concept.get("nombre_normalizado"),
        "snapshot_id_vigente": snapshot.get("snapshot_id"),
        "fecha_captura": snapshot.get("fecha_captura"),
        "veredicto": decision.get("veredicto"),
        "razon_veredicto": decision.get("razon"),
        "N_efectivo": sample.get("n_efectivo_resenas"),
        "N_solicitados": sample.get("n_solicitados"),
        "N_obtenidos": sample.get("n_obtenidos"),
        "N_relevantes_automatico": automatic_relevant,
        "N_relevantes_manual": manually_relevant,
        "cobertura_muestra": (f"{sample['cobertura_muestra']:.0%}"
                              if sample.get("cobertura_muestra") is not None else None),
        "reseñas_publicacion_chile": review_counts.get("resenas_publicacion_chile"),
        "reseñas_catalogo_chile": review_counts.get("resenas_catalogo_chile"),
        "indice_recencia_muestra": recency.get("indice_recencia_muestra"),
        "razon_indice_recencia": recency.get("razon") or recency.get("estado"),
        "score": score.get("score_display"),
        "cobertura_score": score.get("cobertura_texto"),
        "calibracion": score.get("calibracion"),
        "datos_pendientes": "; ".join(sample.get("datos_pendientes", [])),
        "proxima_accion": next_action,
        "url_ficha_detalle": "v1 · Detalle concepto",
    }


def build_detail_rows(*, concept: dict[str, Any], snapshot: dict[str, Any],
                      investigation: dict[str, Any], decision: dict[str, Any],
                      sample: dict[str, Any], recency: dict[str, Any],
                      review_counts: dict[str, Any], offer: dict[str, Any],
                      score: dict[str, Any], pending: list[str], disclaimer: str,
                      now: date | datetime | None = None) -> list[list[Any]]:
    """Contenido vertical legible para la ficha humana del concepto."""
    recency_value = recency.get("indice_recencia_muestra")
    recency_display = "no calculable" if recency_value is None else recency_value
    captured = snapshot.get("fecha_captura")
    captured_date = None
    if isinstance(captured, datetime):
        captured_date = captured.date()
    elif isinstance(captured, date):
        captured_date = captured
    elif captured:
        try:
            captured_date = datetime.fromisoformat(str(captured).replace("Z", "+00:00")).date()
        except ValueError:
            captured_date = None
    today = now.date() if isinstance(now, datetime) else (now or datetime.now(timezone.utc).date())
    if captured_date is None:
        freshness = "Fecha de captura desconocida; vigencia de precio/stock no verificable."
    else:
        age_days = max(0, (today - captured_date).days)
        freshness = (f"⚠ Precio y stock capturados hace {age_days} días; vencidos (>7 días)."
                     if age_days > 7 else
                     f"Precio y stock capturados hace {age_days} días; considerar vencidos después de 7 días.")
    return [
        ["Campo", "Valor"],
        ["CONCEPTO", concept.get("nombre_canonico")],
        ["INVESTIGACIÓN", f"{investigation.get('consulta_original')} · {snapshot.get('fecha_captura')}"],
        ["SNAPSHOT", snapshot.get("snapshot_id")],
        ["PARÁMETROS", snapshot.get("parametros_hash")],
        ["CAPTURA", snapshot.get("fecha_captura")],
        ["VEREDICTO", decision.get("veredicto_texto")],
        ["CALIBRACIÓN", decision.get("calibracion", "provisional (v1)")],
        ["DEMANDA DIRECTA · RESEÑAS PUBLICACIÓN CHILE", review_counts.get("resenas_publicacion_chile")],
        ["PUBLICACIONES CON ≥1 RESEÑA CHILE + CONFIANZA ≥0.7", review_counts.get("publicaciones_viables_gate")],
        ["N EFECTIVO", sample.get("n_efectivo_resenas")],
        ["COBERTURA MUESTRA", f"{sample.get('n_efectivo_resenas')}/{sample.get('n_relevantes')} = {sample.get('cobertura_muestra', 0):.0%}" if sample.get("cobertura_muestra") is not None else "—"],
        ["ÍNDICE RECENCIA", recency_display],
        ["RAZÓN ÍNDICE RECENCIA", recency.get("razon") or recency.get("estado")],
        ["COBERTURA VENTANA ACTUAL", f"{recency['cobertura_actual']:.0%}" if recency.get("cobertura_actual") is not None else "—"],
        ["COBERTURA VENTANA PREVIA", f"{recency['cobertura_previa']:.0%}" if recency.get("cobertura_previa") is not None else "—"],
        ["DEMANDA INDIRECTA · RESEÑAS CATÁLOGO CHILE (NO GATE)", review_counts.get("resenas_catalogo_chile")],
        ["PROPORCIÓN PUBLICACIÓN / CATÁLOGO (DESCRIPTIVA, NO COBERTURA)",
         (f"{review_counts['proporcion_publicacion_catalogo']:.2%}"
          if review_counts.get("proporcion_publicacion_catalogo") is not None else "—")],
        ["Google Trends", "pendiente"],
        ["TikTok", "pendiente"],
        ["Meta Ads", "pendiente"],
        ["OFERTA · PUBLICACIONES ENTRADA D6", offer.get("publicaciones")],
        ["Vendedores únicos identificados", offer.get("vendedores_unicos")],
        ["Mediana precio CLP", offer.get("mediana_precio_clp")],
        ["Stock mediano", offer.get("stock_mediano")],
        ["Full", offer.get("full_texto")],
        ["RELEVANCIA AUTOMÁTICA", offer.get("publicaciones_relevantes_automatico")],
        ["RELEVANCIA MANUAL", offer.get("publicaciones_relevantes_manual") if offer.get("publicaciones_relevantes_manual") is not None else "sin revisión manual registrada"],
        ["TRAZABILIDAD REVISIÓN MANUAL", "Conteo informado en D4; los IDs revisados manualmente no quedaron registrados. No atribuir la diferencia a publicaciones concretas." if offer.get("publicaciones_relevantes_manual") is not None else "—"],
        ["ADVERTENCIA DE RELEVANCIA", "La heurística léxica puede admitir mixtos; revisar manualmente conceptos nuevos o ambiguos."],
        ["SCORE", score.get("score_display") if score.get("score_display") is not None else "—"],
        ["RAZÓN SCORE", score.get("razon")],
        ["COBERTURA SCORE", score.get("cobertura_texto")],
        ["DATOS PENDIENTES", "\n".join(pending)],
        ["PRÓXIMA ACCIÓN", "Revisar la muestra y programar seguimiento manual en 7 días."],
        ["NOTA", disclaimer],
        ["ALCANCE", "Muestra observada en Mercado Libre Chile; no es una recomendación de compra ni de rentabilidad."],
        ["VIGENCIA", freshness],
    ]


def build_barrida_rows(rows: Iterable[dict[str, Any]], *, concept_name: str,
                       concept_id: str, snapshot_decisions: dict[str, dict] | None = None) -> list[dict[str, Any]]:
    """Normaliza investigaciones y evita duplicar filas por múltiples snapshots."""
    snapshot_decisions = snapshot_decisions or {}
    latest: dict[str, dict] = {}
    for row in rows:
        key = str(row.get("investigacion_id"))
        if key not in latest or str(row.get("fecha_captura") or "") > str(latest[key].get("fecha_captura") or ""):
            latest[key] = row
    result = []
    for row in sorted(latest.values(), key=lambda item: str(item.get("iniciada_en") or ""), reverse=True):
        snapshot_id = row.get("snapshot_id")
        decision = snapshot_decisions.get(str(snapshot_id), {})
        investigation_state = row.get("estado_investigacion") or row.get("estado")
        snapshot_state = row.get("snapshot_estado")
        state = investigation_state or snapshot_state
        if investigation_state and snapshot_state and investigation_state != snapshot_state:
            state = f"{investigation_state} (snapshot {snapshot_state})"
        result.append({
            "fecha": row.get("fecha_captura") or row.get("iniciada_en"),
            "investigacion_id": row.get("investigacion_id"),
            "consulta_original": row.get("consulta_original"),
            "tipo_consulta": row.get("tipo_consulta"),
            "conceptos_detectados": concept_name,
            "concepto_principal_id": concept_id,
            "snapshot_id": snapshot_id,
            "veredicto": decision.get("veredicto", row.get("veredicto", "no_recalculado_en_esta_ficha")),
            "estado": state,
            "link_ficha_concepto": "v1 · Detalle concepto",
        })
    return result


def build_readme_rows(fields_meta: dict[str, Any] | None = None) -> list[list[Any]]:
    """Genera automáticamente el glosario legible desde ``fields_meta.json``."""
    meta = fields_meta or json.loads(DEFAULT_FIELDS_META.read_text(encoding="utf-8"))
    rows: list[list[Any]] = [["Campo", "Nombre simple", "Tipo", "Alcance", "Qué significa", "Qué NO demuestra"]]
    for item in meta.get("campos", []):
        rows.append([item.get("campo"), item.get("nombre_simple"), item.get("tipo"),
                     item.get("alcance"), item.get("definicion"), item.get("no_demuestra")])
    return rows


def build_workbook_data(*, concept_rows: list[dict], publication_rows: list[dict],
                        detail_rows: list[list[Any]], barrida_rows: list[dict],
                        budget: dict, fields_meta: dict | None = None) -> dict[str, list[list[Any]]]:
    """Devuelve pestañas en el orden público de Radar v1."""
    def table(rows: list[dict]) -> list[list[Any]]:
        if not rows:
            return [["Sin datos"]]
        headers = list(rows[0])
        values = [[row.get(header) for header in headers] for row in rows]
        return [headers, *values]

    budget_rows: list[list[Any]] = [
        ["Presupuesto Radar v1", "Valor"],
        ["Mes", budget.get("mes")],
        ["Global mensual USD", budget.get("global_mensual_usd")],
        ["Gasto mes USD", budget.get("gasto_mes_usd")],
        ["Gasto real USD", budget.get("gasto_real_usd")],
        ["Gasto aproximado USD", budget.get("gasto_aproximado_usd")],
        ["Porcentaje usado", f"{budget.get('porcentaje_usado')}%" if budget.get("porcentaje_usado") is not None else "—"],
        ["Próxima renovación", budget.get("proxima_renovacion")],
        ["Alertas activas", "; ".join(budget.get("alertas_activas") or []) or "—"],
        ["Alertas plan Apify", json.dumps(budget.get("alertas_plan_apify") or [], ensure_ascii=False)],
        ["Reservas pendientes", json.dumps(budget.get("reservas_pendientes") or {}, ensure_ascii=False)],
        ["Tasa reutilización", json.dumps(budget.get("tasa_reutilizacion") or {}, ensure_ascii=False)],
        ["Backfill aproximado USD", budget.get("backfill_aproximado_usd")],
        ["Ejecuciones sin costo final", budget.get("ejecuciones_sin_costo_final")],
    ]
    for concept in budget.get("por_concepto", []):
        budget_rows.append(["Concepto · " + str(concept.get("nombre_canonico") or concept.get("concepto_id")),
                            f"USD {concept.get('gasto_usd')} / CLP {concept.get('gasto_clp')} · {concept.get('porcentaje_usado')}%"])
    for actor in budget.get("por_actor", []):
        budget_rows.append(["Actor · " + str(actor.get("actor_id")), f"USD {actor.get('gasto_usd')} · {actor.get('ejecuciones')} ejecuciones"])
    return {
        "v1 · Conceptos": table(concept_rows),
        "v1 · Publicaciones": table(publication_rows),
        "v1 · Detalle concepto": detail_rows,
        "v1 · Mis barridas": table(barrida_rows),
        "v1 · Presupuesto": budget_rows,
        "v1 · Cómo leer esto": build_readme_rows(fields_meta),
    }
