"""Pruebas dinámicas controladas de los contratos Apify para Radar v1."""

from __future__ import annotations

import json
import re
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .apify_adapter import ApifyAdapter
from .persistencia import PostgresRepository
from .tarifas import QuoteError, quote_run


class BudgetStop(RuntimeError):
    """La prueba excede un tope configurado; no se inicia el actor."""


def actor_input(actor_id: str, query: str, *, max_items: int = 5,
                target_urls: list[str] | None = None, max_reviews_per_product: int = 5) -> dict[str, Any]:
    if actor_id == "lergassy/mercadolibre-products-scraper":
        # This actor explicitly returns half of its normal dataset on Apify's
        # FREE tier; request 2x to validate the requested number of product rows.
        input_limit = max_items * 2 if os.environ.get("APIFY_PRICING_TIER", "FREE").upper() == "FREE" else max_items
        return {"mode": "auto", "country": "CL", "searchTerms": [query], "maxItems": input_limit}
    if actor_id == "jchame/mercadolibre-chile-scraper":
        return {"maxPagesPerQuery": 1, "maxItems": max_items, "maxItemsPerQuery": max_items,
                "searchQueries": [query], "browserFallback": True, "failOnBlockedNoItems": True,
                "includeRaw": False}
    if actor_id == "kareninatech/falabella-scraper":
        return {"search_terms": [query], "max_items": max_items}
    if actor_id == "sourabhbgp/mercadolibre-scraper":
        urls = target_urls or []
        if len(urls) < 5 or any(not _url_is_local(url, "mercadolibre_cl") for url in urls[:5]):
            raise ValueError("Sourabh detail requiere 5 URLs de publicaciones de Mercado Libre Chile")
        return {"mode": "product", "country": "CL", "productUrls": urls[:5], "maxItems": 5,
                "includeReviews": False, "includeQuestions": False, "includeVariations": True,
                "returnSimilarListings": False}
    if actor_id == "hyperbach/mercadolibre-reviews-scraper":
        urls = target_urls or []
        if len(urls) < 5 or any(not _url_is_local(url, "mercadolibre_cl") for url in urls):
            raise ValueError("Hyperbach requiere al menos 5 URLs de publicaciones de Mercado Libre Chile")
        if max_reviews_per_product < 1 or max_reviews_per_product * len(urls) > 90:
            raise ValueError("El máximo de reseñas supera el límite controlado de 90")
        return {"productUrls": urls, "maxItems": max_reviews_per_product * len(urls),
                "maxReviewsPerProduct": max_reviews_per_product, "includeStarsOnly": False,
                "sort": "newest", "sitePools": "own"}
    if actor_id == "igolaizola/facebook-ad-library-scraper":
        return {"query": query, "country": "CL", "maxItems": max_items, "fetchDetails": False}
    if actor_id == "tenfoldfleet/google-trends-scraper":
        return {"searchTerms": [query], "geo": "CL", "timeRange": "today 3-m", "maxItems": max_items,
                "includeRegions": False, "hl": "es-CL"}
    if actor_id == "clockworks/tiktok-scraper":
        return {"searchQueries": [query], "resultsPerPage": max_items, "proxyCountryCode": "CL",
                "commentsPerPost": 0}
    if actor_id == "rastriq/fb-adlibrary-scraper":
        return {"keyword": query, "country": "CL", "maxResults": max_items,
                "proxyConfiguration": {"useApifyProxy": True, "apifyProxyGroups": ["RESIDENTIAL"],
                                        "apifyProxyCountry": "CL"}}
    raise ValueError(f"No hay constructor de input validado para {actor_id}")


def _url_is_local(url: str, platform: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    path = urlparse(url).path.lower()
    if platform == "falabella_cl":
        return host.endswith("falabella.com") and ("falabella-cl" in path or "cl/" in path)
    return host.endswith("mercadolibre.cl") or host.endswith("mercadolivre.cl")


def evaluate_contract(items: list[dict], *, platform: str) -> dict[str, Any]:
    """Valida identidad/CLP/alcance local y estabilidad estructural básica."""
    fields: set[str] = set()
    passing: list[int] = []
    field_coverage: dict[str, int] = {}
    for index, row in enumerate(items):
        if not isinstance(row, dict):
            continue
        fields.update(row.keys())
        for key, value in row.items():
            if value not in (None, "", [], {}):
                field_coverage[key] = field_coverage.get(key, 0) + 1
        item_id = row.get("itemId") or row.get("id") or row.get("sku_id") or row.get("sku")
        title = row.get("title") or row.get("name")
        price = row.get("price") or row.get("price_clp") or row.get("internet_price_clp")
        currency = str(row.get("currency") or row.get("currency_id") or ("CLP" if row.get("price_clp") is not None else "")).upper()
        country = str(row.get("country") or row.get("countryCode") or row.get("siteId") or row.get("site_id") or "").upper()
        url = str(row.get("url") or row.get("productUrl") or "")
        country_ok = country in {"CL", "MLC"} or (platform == "falabella_cl" and _url_is_local(url, platform))
        if item_id and title and price is not None and currency == "CLP" and country_ok and _url_is_local(url, platform):
            passing.append(index)
    ratio = len(passing) / max(len(items), 1)
    return {"items": len(items), "contract_passing_items": len(passing), "contract_ratio": round(ratio, 3),
            "contract_pasa": len(items) >= 5 and len(passing) >= 4,
            "fields_union": sorted(fields), "field_populated_counts": field_coverage,
            "criterios": {"identidad_titulo_precio": "itemId/id/sku + title/name + precio", "moneda": "CLP",
                          "sitio": "MLC/CL o ruta/dominio chileno reconocido", "urls": ".cl para Mercado Libre; ruta Falabella-CL para Falabella"}}


def _latest_contract(rows: list[dict], platform: str) -> dict[str, Any]:
    result = evaluate_contract(rows, platform=platform)
    result["top_level_schema"] = sorted(set().union(*(set(x.keys()) for x in rows if isinstance(x, dict)))) if rows else []
    return result


def evaluate_review_contract(items: list[dict]) -> dict[str, Any]:
    """Contrato de reseñas fechadas, con sitio chileno y filas individuales."""
    fields = set().union(*(set(row) for row in items if isinstance(row, dict))) if items else set()
    review_rows = [row for row in items if isinstance(row, dict) and row.get("record_type") == "review"]
    valid = []
    for row in review_rows:
        if not isinstance(row, dict):
            continue
        date_value = row.get("date")
        date_ok = False
        if date_value:
            try:
                datetime.fromisoformat(str(date_value).replace("Z", "+00:00"))
                date_ok = True
            except ValueError:
                pass
        if (row.get("review_id") and row.get("review_site") == "MLC" and date_ok
                and row.get("product_id")):
            valid.append(row)
    ratio = len(valid) / max(len(review_rows), 1)
    return {"items": len(items), "contract_passing_items": len(valid),
            "contract_ratio": round(ratio, 3), "contract_pasa": len(valid) >= 5 and ratio >= 0.8,
            "fields_union": sorted(fields), "top_level_schema": sorted(fields),
            "criterios": {"review_id": "presente", "date": "ISO-8601 parseable",
                          "review_site": "MLC", "product_id": "present", "review_item_id": "retained when present; null means do not attribute to a seller"}}


def evaluate_actor_contract(items: list[dict], *, actor: dict, input_data: dict) -> dict[str, Any]:
    """Evalúa forma/contrato de cada actor sin convertir señales indirectas en ventas."""
    role = actor.get("rol")
    if role == "resenas":
        return evaluate_review_contract(items)
    if role in {"principal", "respaldo", "detalle"}:
        result = evaluate_contract(items, platform=actor["plataforma"])
        if role == "detalle":
            required_ids = {"MLC" + match.group(1) for url in input_data.get("productUrls", [])
                            if (match := re.search(r"/MLC-(\d+)-_JM", str(url)))}
            got_ids = {str(row.get("itemId") or row.get("item_id") or row.get("id") or "") for row in items}
            result["coincidencias_item_id"] = len(required_ids & got_ids)
            result["contract_pasa"] = result["contract_pasa"] and len(required_ids & got_ids) >= 4
        return result
    fields = sorted(set().union(*(set(x) for x in items if isinstance(x, dict)))) if items else []
    if role == "trends":
        passing = [row for row in items if (row.get("geo") or row.get("geoCode")) == "CL"
                   and (bool(row.get("timeline"))
                        or (row.get("searchTerm") and row.get("trendsUrl") and row.get("error")))]
        return {"items": len(items), "contract_passing_items": len(passing),
                "contract_ratio": len(passing) / max(len(items), 1),
                "contract_pasa": bool(passing), "fields_union": fields,
                "top_level_schema": ["geo", "searchTerm", "timeRange", "trendsUrl"],
                "dato_utilizable": any(bool(row.get("timeline")) for row in passing),
                "nota_cobertura": "geo=CL es país de la consulta; el error explícito de poco volumen valida respuesta, no aporta una serie utilizable ni equivale a ventas locales."}
    if role == "social":
        passing = [row for row in items if (row.get("id") or row.get("videoId"))
                   and (row.get("playCount") is not None or row.get("play_count") is not None)
                   and (row.get("webVideoUrl") or row.get("url"))]
        return {"items": len(items), "contract_passing_items": len(passing),
                "contract_ratio": len(passing) / max(len(items), 1),
                "contract_pasa": len(passing) >= 4, "fields_union": fields,
                "top_level_schema": ["id", "playCount", "webVideoUrl"],
                "nota_cobertura": "proxyCountryCode=CL no acredita país del creador ni audiencia."}
    if role == "ads":
        passing = [row for row in items if (row.get("ad_archive_id") or row.get("id"))
                   and (row.get("page_id") or row.get("page_name") or row.get("advertiserName"))]
        return {"items": len(items), "contract_passing_items": len(passing),
                "contract_ratio": len(passing) / max(len(items), 1),
                "contract_pasa": len(passing) >= 4, "fields_union": fields,
                "top_level_schema": ["ad_archive_id|id", "page_id|page_name|advertiserName"],
                "pais_consulta": input_data.get("country"),
                "nota_cobertura": "país del filtro de biblioteca; anuncios no prueban ventas."}
    return {"items": len(items), "contract_passing_items": 0, "contract_ratio": 0,
            "contract_pasa": False, "fields_union": fields, "razon": "rol_sin_contrato"}


class ActorValidator:
    def __init__(self, *, repository: PostgresRepository | None = None, config_path: Path | None = None,
                 registry_path: Path | None = None, adapter: ApifyAdapter | None = None):
        root = Path(__file__).parent
        self.repository = repository or PostgresRepository()
        self.config_path = config_path or root / "config_v1.json"
        self.registry_path = registry_path or root / "actores.json"
        self.adapter = adapter or ApifyAdapter()
        self.config = json.loads(self.config_path.read_text())
        self.registry = json.loads(self.registry_path.read_text())

    def _spend(self) -> dict[str, float]:
        return self.repository.current_spend()

    def _check_limits(self, quote: dict, *, runs_remaining: int, actor_spend: float) -> None:
        p = self.config["presupuesto"]
        v = self.config["validacion_actores"]
        spend = self._spend()
        phase = p.get("fase_actual", "3c")
        phase_spend = self.repository.phase_spend(phase)
        estimate_remaining = float(quote["estimated_clp"]) * 1.5 * runs_remaining
        per_actor_cap = float(v["cap_por_actor_clp"])
        phase_cap = float(p["tope_fase_actual_clp"])
        global_cap = float(p["tope_global_v1_clp"])
        if actor_spend + estimate_remaining > per_actor_cap:
            raise BudgetStop("validacion_pendiente_presupuesto: excede cap de actor")
        if spend["global_clp"] + estimate_remaining > global_cap:
            raise BudgetStop("validacion_pendiente_presupuesto: excede tope global v1")
        if phase_spend + estimate_remaining > phase_cap:
            raise BudgetStop(f"validacion_pendiente_presupuesto: excede tope de fase {phase}")
        if estimate_remaining > float(p["tope_barrida_clp"]):
            raise BudgetStop("validacion_pendiente_presupuesto: excede tope por barrida")
        # Al 80% se detiene la fase incluso antes de empezar una prueba nueva.
        if phase_spend >= phase_cap * float(p["pausar_al_porcentaje_fase"]) / 100:
            raise BudgetStop("pausa obligatoria: gasto real alcanzó 80% del tope de fase")

    def validate(self, actor_key: str, query: str, *, attempt_start: int = 1,
                 max_items: int = 5, runs: int = 2, target_urls: list[str] | None = None,
                 max_reviews_per_product: int = 5, fase: str | None = None) -> dict[str, Any]:
        actor = next((a for a in self.registry["actores"] if a["clave"] == actor_key), None)
        if actor is None:
            raise ValueError(f"Actor no registrado: {actor_key}")
        if actor.get("validado") is True:
            raise ValueError("Actor ya está validado; use el gate normal y no repita prueba pagada")
        phase = fase or self.config["presupuesto"].get("fase_actual", "3c")
        free_half_results = actor["actor_id"] == "lergassy/mercadolibre-products-scraper" and os.environ.get("APIFY_PRICING_TIER", "FREE").upper() == "FREE"
        if actor["rol"] == "resenas":
            run_item_limit = max_reviews_per_product * max_items
        else:
            run_item_limit = max_items * 2 if free_half_results else max_items
        data = actor_input(actor["actor_id"], query, max_items=max_items,
                           target_urls=target_urls, max_reviews_per_product=max_reviews_per_product)
        collected: list[dict] = []
        run_reports: list[dict] = []
        schemas: list[list[str]] = []
        actor_spend = self.repository.actor_spend(actor["actor_id"])
        for number in range(attempt_start, attempt_start + runs):
            fixed_events = {"start": 1} if actor["rol"] == "resenas" else None
            quote = quote_run(actor["actor_id"], result_limit=run_item_limit, run_count=1,
                              fixed_events_per_run=fixed_events)
            self._check_limits(quote, runs_remaining=attempt_start + runs - number, actor_spend=actor_spend)
            # El presupuesto de Apify limita el run; el share se divide entre
            # intentos restantes para que dos corridas no puedan gastar 2x el cap.
            fx = quote["fx"]["rate"]
            caps = self.config["validacion_actores"]
            spend = self._spend()["global_clp"]
            phase_spend = self.repository.phase_spend(phase)
            remaining_actor = float(caps["cap_por_actor_clp"]) - actor_spend
            remaining_phase = float(self.config["presupuesto"]["tope_fase_actual_clp"]) - phase_spend
            remaining_global = float(self.config["presupuesto"]["tope_global_v1_clp"]) - spend
            run_ceiling_clp = min(remaining_actor, remaining_phase, remaining_global,
                                  float(self.config["presupuesto"]["tope_barrida_clp"])) / max(attempt_start + runs - number, 1)
            min_provider_cap = float(quote.get("minimal_max_total_charge_usd") or 0)
            provider_ceiling_usd = run_ceiling_clp / fx
            if min_provider_cap > provider_ceiling_usd:
                raise BudgetStop("validacion_pendiente_presupuesto: el mínimo maxTotalChargeUsd del actor excede el margen reservado")
            max_charge_usd = max(min_provider_cap, min(provider_ceiling_usd, float(quote["estimated_event_usd"]) * 1.5))
            estimate_clp = float(quote["estimated_clp"])
            validation_id = self.repository.record_validation_pending(
                actor_id=actor["actor_id"], attempt=number, quote=quote,
                estimated_clp=estimate_clp, fase=phase)
            try:
                result = self.adapter.run(actor["actor_id"], data, max_items=run_item_limit,
                                          max_total_charge_usd=max_charge_usd)
            except Exception as exc:
                self.repository.finish_validation(validation_id, state="fallida", actual_clp=None,
                                                   run_id=None, contract={"fase": phase, "run_error": type(exc).__name__},
                                                   reason=f"run no conciliado automáticamente: {type(exc).__name__}")
                raise
            if result.get("actual_cost_usd") is None:
                self.repository.finish_validation(validation_id, state="fallida", actual_clp=None,
                                                   run_id=result.get("run_id"),
                                                   contract={"fase": phase, "costo_real_no_disponible": True},
                                                   reason="Apify no devolvió costo real; pausar antes de cualquier otro actor")
                raise RuntimeError("Costo real del run no disponible; no se inicia otro run")
            actual_clp = round(float(result["actual_cost_usd"]) * fx, 2)
            actor_spend += actual_clp
            if estimate_clp > 0 and actual_clp > estimate_clp * 1.5:
                self.repository.finish_validation(validation_id, state="fallida", actual_clp=actual_clp,
                                                   run_id=result.get("run_id"),
                                                   contract={"fase": phase, "estimado_clp": estimate_clp,
                                                             "real_clp": actual_clp, "tope_50pct_excedido": True},
                                                   reason="costo real excedió el estimado en más del 50%")
                raise BudgetStop("Costo real excedió el estimado en más de 50%; fase pausada")
            rows = result.get("items") or []
            collected.extend(rows)
            contract = evaluate_actor_contract(rows[:max_items], actor=actor, input_data=data)
            contract["top_level_schema"] = contract.get("fields_union", [])
            schemas.append(contract["top_level_schema"])
            report = {"attempt": number, "run_id": result["run_id"], "dataset_id": result.get("dataset_id"),
                      "status": result["status"], "items": len(rows), "estimated_clp": estimate_clp,
                      "actual_clp": actual_clp, "actual_usd": result["actual_cost_usd"],
                      "charged_event_counts": result.get("charged_event_counts"), "contract": contract,
                      "actor_version": result.get("actor_version"),
                      "pricing_quote": {"consultado_en": quote["consultado_en"],
                                        "pricing_started_at": quote["pricing_started_at"],
                                        "pricing_model": quote["pricing_model"],
                                        "tarifas_usd": quote["tarifas_usd"], "fx": quote["fx"]}}
            run_reports.append(report)
            self.repository.finish_validation(validation_id,
                state="ejecutada" if result["status"] in {"succeeded", "success"} else "fallida",
                actual_clp=actual_clp, run_id=result.get("run_id"),
                contract={"fase": phase, "resultado": contract, "estimado_clp": estimate_clp,
                          "real_clp": actual_clp, "actor_version": result.get("actor_version"),
                          "override_usuario_aprobado": False},
                reason=None if result["status"] in {"succeeded", "success"} else "actor_status_no_succeeded")
            if result["status"] not in {"succeeded", "success"} or len(rows) < 5:
                break

        stability = len(schemas) == runs and all(schema == schemas[0] for schema in schemas[1:])
        contract = evaluate_actor_contract(collected[:max_items], actor=actor, input_data=data)
        min_rows_per_run = 1 if actor["rol"] == "trends" else max_items
        passed = len(run_reports) == runs and all(
            r["status"] in {"succeeded", "success"}
            and r["items"] >= min_rows_per_run
            and r["contract"]["contract_pasa"]
            for r in run_reports
        ) and stability
        result = {"actor_id": actor["actor_id"], "clave": actor_key, "validado": passed,
                  "contrato_pasa": passed, "schema_estable_entre_corridas": stability,
                  "pruebas": run_reports, "contrato_agregado": contract,
                  "costo_real_clp": round(actor_spend, 2), "fecha_prueba_dinamica": datetime.now(timezone.utc).isoformat()}
        self._update_registry(actor, result)
        return result

    def _update_registry(self, actor: dict, report: dict) -> None:
        actor.update({"validado": report["validado"], "contrato_pasa": report["contrato_pasa"],
                      "fecha_prueba_dinamica": report["fecha_prueba_dinamica"],
                      "campos_minimos_cubiertos": report["contrato_agregado"]["fields_union"],
                      "ultima_validacion_3b": {"schema_estable_entre_corridas": report["schema_estable_entre_corridas"],
                                                "costo_real_clp": report["costo_real_clp"],
                                                "corridas": report["pruebas"]}})
        if report["pruebas"]:
            latest = report["pruebas"][-1]["pricing_quote"]
            actor["tarifa_consultada_en"] = latest["consultado_en"]
            actor["pricing_model"] = report["pruebas"][-1]["pricing_quote"].get("pricing_model")
            actor["tarifas_usd"] = [{"evento": event, "unidad": "evento", "precio": price}
                                     for event, price in latest["tarifas_usd"].items()]
            actor["fx_consultado"] = latest["fx"]
        path = self.registry_path
        path.write_text(json.dumps(self.registry, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
