"""Normaliza resultados de búsqueda de marketplaces para el diagnóstico v1.

No estima ventas ni enlaza productos entre plataformas. Los datos originales
se conservan aparte en ``registros_raw``; aquí solo se generan observaciones
con alcance y procedencia explícitos.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from statistics import median
from typing import Any
from urllib.parse import unquote, urlparse

from .resolucion import normalize_name


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _id_for(platform: str, row: dict[str, Any]) -> tuple[str | None, str, str]:
    if platform == "mercadolibre_cl":
        item_id = str(row.get("itemId") or row.get("id") or "") or None
        url = str(row.get("url") or "")
        catalog_id = str(row.get("productId") or "") or None
        if not catalog_id:
            match = re.search(r"/p/(MLC\d+)", url, re.I)
            catalog_id = match.group(1).upper() if match else None
        return item_id, f"MLC:publicacion:{item_id}" if item_id else "", catalog_id or ""
    local_id = str(row.get("sku_id") or row.get("id") or row.get("product_id") or "") or None
    return local_id, f"FAL:publicacion:{local_id}" if local_id else "", ""


def _confidence(canonical: str, title: str) -> float:
    def tokens(text: str) -> set[str]:
        normalized = normalize_name(text).replace("slow feeder", "comedero lento")
        normalized = normalized.replace("antivoracidad", "lento").replace("anti ansiedad", "lento")
        normalized = normalized.replace("cuencos", "comedero").replace("cuenco", "comedero")
        words = normalized.split()
        return {word[:-1] if len(word) > 4 and word.endswith("s") else word for word in words
                if word not in {"para", "de", "del", "y", "en"}}

    terms = tokens(canonical)
    title_terms = tokens(title)
    if not terms:
        return 0.4
    overlap = len(terms & title_terms) / len(terms)
    # "Lento" distingue este concepto de comederos genéricos o automáticos.
    if "lento" in terms and "lento" not in title_terms:
        return round(max(0.4, min(0.66, overlap)), 2)
    # Es relevancia del resultado a la consulta, no identidad de SKU.
    return round(max(0.4, min(1.0, overlap)), 2)


def listing_observations(
    platform: str,
    row: dict[str, Any],
    *,
    canonical_concept: str,
    actor_id: str,
    actor_version: str,
    run_id: str,
    index: int,
    captured_at: str | None = None,
) -> list[dict[str, Any]]:
    """Convierte una ficha en métricas con IDs locales y alcance conservador."""
    if platform not in {"mercadolibre_cl", "falabella_cl"}:
        raise ValueError(f"Fuente no soportada en v1: {platform}")
    local_id, listing_key, catalog_id = _id_for(platform, row)
    if not local_id or not listing_key:
        return []
    title = str(row.get("title") or row.get("name") or "")
    confidence = _confidence(canonical_concept, title)
    url = str(row.get("url") or "")
    captured_at = captured_at or datetime.now(timezone.utc).isoformat()
    observations: list[dict[str, Any]] = []

    def add(metric: str, value: Any, *, scope: str = "publicacion", key: str = listing_key,
            normalized: Any = None, unit: str | None = None, geo: str = "no_aplica",
            period_start: str | None = None, signal_scope: str = "no_aplica") -> None:
        if value is None or value == "":
            return
        observations.append({
            "fuente": platform, "pais": "CL", "site_context": "MLC" if platform == "mercadolibre_cl" else "CL",
            "entidad_tipo": scope,
            "entidad_id_local": (catalog_id if scope == "catalogo" else
                                 key.rsplit(":", 1)[-1] if scope == "vendedor" else local_id),
            "entidad_clave_compuesta": key, "metrica": metric, "valor_original": str(value),
            "valor_normalizado": normalized if normalized is not None else value, "unidad": unit,
            "periodo_inicio": period_start, "periodo_fin": captured_at if period_start else None,
            "alcance": scope, "alcance_senal": signal_scope, "confianza_vinculo": confidence,
            "confianza_senal": None, "geografia_ventas": geo, "actor_id": actor_id,
            "actor_version": actor_version, "run_id": run_id, "url": url,
            "capturado_en": captured_at, "indice_registro": index,
        })

    price = row.get("price") if platform == "mercadolibre_cl" else (
        row.get("best_price_clp") or row.get("internet_price_clp") or row.get("price_clp")
    )
    currency = str(row.get("currency") or row.get("currency_id") or "CLP").upper()
    if _number(price) is not None and currency == "CLP":
        add("precio", price, normalized={"monto": _number(price), "moneda": "CLP"}, unit="CLP")

    if platform == "mercadolibre_cl":
        sold = row.get("soldQuantity")
        if sold is not None:
            is_catalog = bool(catalog_id) or "/p/" in urlparse(url).path
            if is_catalog:
                add("vendidos_texto", sold, scope="catalogo", key=f"MLC:catalogo:{catalog_id or 'desconocido'}",
                    normalized={"contador_original": sold, "periodo": "acumulado_desconocido"},
                    unit="unidades", geo="desconocida")
            else:
                add("vendidos_texto", sold,
                    normalized={"contador_original": sold, "periodo": "acumulado_desconocido"},
                    unit="unidades", geo="desconocida")
        reviews = row.get("reviewCount")
        rating = row.get("rating")
        if reviews is not None:
            scope = "catalogo" if catalog_id else "publicacion"
            key = f"MLC:catalogo:{catalog_id}" if catalog_id else listing_key
            add("reviews_count", reviews, scope=scope, key=key,
                normalized={"conteo_total": reviews, "fechas_individuales": False},
                unit="resenas", geo="no_aplica")
        if rating is not None:
            add("rating", rating, normalized=_number(rating), unit="estrellas")
    else:
        seller_id = row.get("seller_id")
        if seller_id:
            add("seller_id", seller_id, scope="vendedor", key=f"FAL:vendedor:{seller_id}")
        reviews = row.get("review_count")
        if reviews is not None:
            add("reviews_count", reviews,
                normalized={"conteo_total": reviews, "fechas_individuales": False},
                unit="resenas")
        if row.get("rating") is not None:
            add("rating", row.get("rating"), normalized=_number(row.get("rating")), unit="estrellas")
        if row.get("in_stock") is not None:
            add("disponible", row.get("in_stock"), normalized=bool(row.get("in_stock")))
    add("titulo", title, normalized={"titulo": title})
    return observations


def platform_summary(platform: str, items: list[dict[str, Any]], *, canonical_concept: str) -> dict[str, Any]:
    prices = []
    sellers: set[str] = set()
    direct_sales = 0
    catalog_sales: list[str] = []
    relevant = 0
    for row in items:
        title = str(row.get("title") or row.get("name") or "")
        if _confidence(canonical_concept, title) >= 0.67:
            relevant += 1
        price = row.get("price") if platform == "mercadolibre_cl" else (
            row.get("best_price_clp") or row.get("internet_price_clp") or row.get("price_clp")
        )
        if _number(price) is not None:
            prices.append(float(price))
        seller_id = row.get("seller_id")
        if seller_id:
            sellers.add(str(seller_id))
        if platform == "mercadolibre_cl" and row.get("soldQuantity") is not None:
            url = str(row.get("url") or "")
            if row.get("productId") or "/p/" in urlparse(url).path:
                catalog_sales.append(str(row["soldQuantity"]))
            elif _confidence(canonical_concept, title) >= 0.67:
                direct_sales += 1
    return {
        "publicaciones_observadas": len(items), "publicaciones_con_relevancia_lexica": relevant,
        "precios_clp": {"n": len(prices), "mediana": median(prices) if prices else None},
        "vendedores_unicos_identificados": len(sellers) if sellers else None,
        "contadores_vendidos_publicacion_observados": direct_sales,
        "contadores_catalogo_no_atribuibles": catalog_sales,
        "reviews_con_fecha_individual": 0,
        "nota": "Captura puntual; búsquedas por plataforma no prueban identidad cross-platform ni crecimiento.",
    }


def review_observations(
    items: list[dict[str, Any]],
    *,
    canonical_concept: str,
    target_listings: list[dict[str, Any]],
    actor_id: str,
    actor_version: str,
    run_id: str,
    captured_at: str,
) -> list[dict[str, Any]]:
    """Preserva reseñas fechadas y evita atribuir coincidencias dudosas.

    Solo una coincidencia exacta de ``review_item_id`` con una publicación
    enriquecida queda a nivel publicación. Las respuestas obtenidas desde una
    URL de catálogo (o con ID discordante) se guardan como evidencia de
    catálogo solicitada, con vínculo cero al concepto hasta verificarla.
    """
    by_item = {str(row.get("itemId")): row for row in target_listings if row.get("itemId")}
    output = []
    for index, row in enumerate(items):
        if row.get("record_type") != "review" or not row.get("review_id") or not row.get("date"):
            continue
        if row.get("review_site") != "MLC":
            continue
        review_item = str(row.get("review_item_id") or "")
        listing = by_item.get(review_item)
        if review_item and listing:
            scope, local_id = "publicacion", review_item
            key = f"MLC:publicacion:{review_item}"
            confidence = _confidence(canonical_concept, str(listing.get("title") or ""))
        else:
            input_url = str(row.get("input") or "")
            path = urlparse(input_url).path
            input_catalog_match = re.search(r"/p/(MLC\d+)", path, re.I)
            input_catalog_id = input_catalog_match.group(1).upper() if input_catalog_match else None
            actor_catalog_id = (row.get("catalog_product_id") or row.get("review_catalog_id"))
            product_id = str(row.get("product_id") or "")
            if actor_catalog_id is None and product_id and product_id != review_item:
                actor_catalog_id = product_id
            actor_catalog_id = str(actor_catalog_id).upper() if actor_catalog_id else None
            if actor_catalog_id or input_catalog_id:
                # Keep the requested catalog identity when the actor returns a
                # conflicting catalog/product ID; the conflict gets no link.
                catalog_id = input_catalog_id or actor_catalog_id or "desconocido"
                scope, local_id = "catalogo", catalog_id
                key = f"MLC:catalogProductId:{catalog_id}"
                title_for_link = str(row.get("catalog_title") or row.get("product_title") or "")
                if not title_for_link and input_catalog_id:
                    title_for_link = unquote(path.rsplit("/p/", 1)[0].rsplit("/", 1)[-1]).replace("-", " ")
                confidence = (
                    _confidence(canonical_concept, title_for_link)
                    if actor_catalog_id == catalog_id and title_for_link else 0.0
                )
            elif review_item:
                # A returned listing ID proves publication identity, but it
                # does not link an unsampled listing to this concept/seller.
                scope, local_id = "publicacion", review_item
                key = f"MLC:itemId:{review_item}"
                confidence = 0.0
            else:
                scope, local_id = "desconocido", str(row["review_id"])
                key = f"MLC:desconocido:review:{row['review_id']}"
                confidence = 0.0
        entity_type = "producto" if scope == "desconocido" else scope
        output.append({
            "fuente": "mercadolibre_cl", "pais": "CL", "site_context": "MLC",
            "entidad_tipo": entity_type, "entidad_id_local": str(row["review_id"]),
            "entidad_clave_compuesta": key, "metrica": "review_individual_date",
            "valor_original": str(row["date"]),
            "valor_normalizado": {"review_id": str(row["review_id"]), "fecha": row["date"],
                                  "review_site": row.get("review_site"), "review_item_id": review_item or None,
                                  "review_catalog_id": row.get("review_catalog_id"),
                                  "catalog_product_id": row.get("catalog_product_id"),
                                  "product_id": row.get("product_id"), "rating": row.get("rating"),
                                  "has_text": row.get("has_text"), "input_url": row.get("input"),
                                  "identity_match": bool(review_item and listing),
                                  "alcance_identidad": scope},
            "unidad": "fecha_iso8601", "periodo_inicio": row["date"], "periodo_fin": row["date"],
            "alcance": scope, "alcance_senal": "producto", "confianza_vinculo": confidence,
            "confianza_senal": None, "geografia_ventas": "no_aplica", "actor_id": actor_id,
            "actor_version": actor_version, "run_id": run_id,
            "url": str(row.get("product_url") or row.get("input") or ""),
            "capturado_en": captured_at, "indice_registro": index,
        })
    return output


def build_diagnostic(*, query: str, concept_id: str, investigation_id: str, snapshot_id: str,
                     parametros_hash: str, runs: dict[str, dict], captured_at: str,
                     canonical_concept: str = "comedero lento para perros",
                     review_summary: dict[str, Any] | None = None) -> dict[str, Any]:
    concept = canonical_concept
    review_summary = review_summary or {}
    summary = {platform: platform_summary(platform, result.get("items") or [], canonical_concept=concept)
               for platform, result in runs.items()}
    recent_listing_reviews = int(review_summary.get("recent_listing_reviews", 0))
    listings_with_recent_reviews = int(review_summary.get("listings_with_recent_reviews", 0))
    ambiguous_catalog_reviews = int(review_summary.get("ambiguous_catalog_reviews", 0))
    reviewed_listings = int(review_summary.get("reviewed_listings", 0))
    direct_state = "muestra_minima_alcanzada" if listings_with_recent_reviews >= 10 else "insuficiente_para_gate"
    direct_reason = (
        f"solo {listings_with_recent_reviews} publicaciones tienen reseñas recientes atribuibles; "
        f"la muestra directa mínima es 10 publicaciones"
    ) if listings_with_recent_reviews < 10 else "la muestra directa mínima se alcanza"
    return {
        "consulta": query, "concepto_id": concept_id, "concepto": concept,
        "investigacion_id": investigation_id, "snapshot_id": snapshot_id,
        "parametros_hash": parametros_hash, "capturado_en": captured_at,
        "fuentes": summary,
        "demanda_directa": {
            "estado": direct_state,
            "razon": direct_reason,
            "publicaciones_con_senal_directa_90d": listings_with_recent_reviews,
            "publicaciones_enriquecidas_con_resenas": reviewed_listings,
            "resenas_individuales_90d_atribuibles_a_publicacion": recent_listing_reviews,
            "resenas_catalogo_sin_vinculo_al_concepto": ambiguous_catalog_reviews,
            "calibracion_ventas": "sin_calibrar_v1",
        },
        "demanda_indirecta": {"estado": "no_consultada_en_3b"},
        "veredicto": "INDETERMINADO",
        "razon_veredicto": "primera captura; sin segunda medición comparable y demanda directa por debajo de la muestra mínima",
        "score": None,
        "limitaciones": [
            "Contadores de catálogo quedan con geografía desconocida y no se asignan a una publicación.",
            "Los conteos agregados de reseñas no tienen fechas individuales y no habilitan el gate.",
            "Las reseñas devueltas para una URL de catálogo con IDs de publicación discordantes se conservan sin vínculo al concepto ni al vendedor.",
            "Falabella y Mercado Libre se resumen por separado; no se fusionan fichas de producto.",
        ],
    }
