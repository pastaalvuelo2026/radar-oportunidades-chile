"""Pruebas dinámicas controladas de los contratos Apify para Radar v1."""

from __future__ import annotations

import json
import re
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .apify_adapter import ApifyAdapter
from .persistencia import PostgresRepository
from .tarifas import QuoteError, quote_run


class BudgetStop(RuntimeError):
    """La prueba excede un tope configurado; no se inicia el actor."""


def actor_input(actor_id: str, query: str, *, max_items: int = 5,
                target_urls: list[str] | None = None, max_reviews_per_product: int = 5,
                date_from_days: int | None = None, site_pools: str = "own") -> dict[str, Any]:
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
    if actor_id == "hyperbach/mercadolibre-reviews-scraper":
        urls = target_urls or []
        if not urls or any(not _url_is_local(url, "mercadolibre_cl") for url in urls):
            raise ValueError("Hyperbach requiere al menos una URL de Mercado Libre Chile")
        if max_reviews_per_product < 1 or max_reviews_per_product * len(urls) > 90:
            raise ValueError("El máximo de reseñas supera el límite controlado de 90")
        # Hyperbach emits a product outcome row as well as individual reviews.
        # Reserve both in the dataset limit so 50 one-review probes can still
        # report the per-publication completeness/no-reviews status.
        output_rows = (max_reviews_per_product + 1) * len(urls)
        result = {"productUrls": urls, "maxItems": output_rows,
                "maxReviewsPerProduct": max_reviews_per_product, "includeStarsOnly": False,
                "sort": "newest", "sitePools": site_pools}
        if date_from_days is not None:
            if date_from_days < 1:
                raise ValueError("date_from_days debe ser positivo")
            result["dateFrom"] = (datetime.now(timezone.utc).date() - timedelta(days=date_from_days)).isoformat()
        return result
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
        item_id = (row.get("itemId") or row.get("item_id") or row.get("id")
                   or row.get("sku_id") or row.get("sku"))
        title = row.get("title") or row.get("name")
        price = row.get("price") or row.get("price_clp") or row.get("internet_price_clp")
        currency = str(row.get("currency") or row.get("currency_id") or ("CLP" if row.get("price_clp") is not None else "")).upper()
        country = str(row.get("country") or row.get("countryCode") or row.get("siteId") or row.get("site_id") or "").upper()
        url = str(row.get("url") or row.get("productUrl") or row.get("permalink_canonical")
                  or row.get("permalink_original") or "")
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
        estimate_remaining = float(quote["estimated_clp"]) * 1.5 * runs_remaining
        levels = p.get("niveles", {})
        per_actor_cap = float(levels.get("por_actor_clp", v.get("cap_por_actor_clp", 1500)))
        global_cap = float(levels.get("global_mensual_usd", 100)) * float(quote["fx"]["rate"])
        if actor_spend + estimate_remaining > per_actor_cap:
            raise BudgetStop("validacion_pendiente_presupuesto: excede cap de actor")
        if spend["global_clp"] + estimate_remaining > global_cap:
            raise BudgetStop("validacion_pendiente_presupuesto: excede tope global mensual")
        if estimate_remaining > float(levels.get("por_barrida_clp", p["tope_barrida_clp"])):
            raise BudgetStop("validacion_pendiente_presupuesto: excede tope por barrida")

    def validate(self, actor_key: str, query: str, *, attempt_start: int = 1,
                 max_items: int = 5, runs: int = 2, target_urls: list[str] | None = None,
                 max_reviews_per_product: int = 5) -> dict[str, Any]:
        actor = next((a for a in self.registry["actores"] if a["clave"] == actor_key), None)
        if actor is None:
            raise ValueError(f"Actor no registrado: {actor_key}")
        if actor.get("validado") is True:
            raise ValueError("Actor ya está validado; use el gate normal y no repita prueba pagada")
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
            remaining_actor = float(self.config["presupuesto"].get("niveles", {}).get("por_actor_clp", 1500)) - actor_spend
            global_cap = float(self.config["presupuesto"].get("niveles", {}).get("global_mensual_usd", 100)) * fx
            remaining_global = global_cap - spend
            run_ceiling_clp = min(remaining_actor, remaining_global,
                                  float(self.config["presupuesto"].get("niveles", {}).get("por_barrida_clp", 3000))) / max(attempt_start + runs - number, 1)
            max_charge_usd = max(run_ceiling_clp / fx, 0.001)
            estimate_clp = float(quote["estimated_clp"])
            budget_reservation = self.repository.reserve_budget(
                actor_id=actor["actor_id"], concept_id=None,
                estimate_usd=float(quote["estimated_event_usd"]) * 1.5, fx=fx,
                global_cap_usd=float(self.config["presupuesto"].get("niveles", {}).get("global_mensual_usd", 100)),
                actor_cap_clp=float(self.config["presupuesto"].get("niveles", {}).get("por_actor_clp", 1500)),
                sweep_cap_clp=float(self.config["presupuesto"].get("niveles", {}).get("por_barrida_clp", 3000)),
            )
            if not budget_reservation.get("created"):
                raise BudgetStop(f"validacion_pendiente_presupuesto: {budget_reservation.get('razon')}")
            # A contract run is the sole pre-validation gate exception. Keep
            # its exact request alongside the quote before the actor launches,
            # so a failed/timeout run remains diagnosable without an executions_v1 row.
            quote = {**quote, "apify_input": data, "resultados_solicitados": run_item_limit,
                     "actor_version_solicitada": (actor.get("actor_version") or "latest")}
            validation_id = self.repository.record_validation_pending(
                actor_id=actor["actor_id"], attempt=number, quote=quote,
                estimated_clp=estimate_clp, fase="3b")
            try:
                self.repository.mark_reservation_launched(budget_reservation["reserva_id"])
                result = self.adapter.run(actor["actor_id"], data, max_items=run_item_limit,
                                          max_total_charge_usd=max_charge_usd)
            except Exception as exc:
                self.repository.mark_reservation_unresolved(budget_reservation["reserva_id"])
                self.repository.finish_validation(validation_id, state="fallida", actual_clp=None,
                                                   run_id=None, contract={"fase": "3b", "run_error": type(exc).__name__,
                                                                          "error": str(exc)},
                                                   reason=f"run no conciliado automáticamente: {type(exc).__name__}: {exc}")
                raise
            if result.get("actual_cost_usd") is None:
                self.repository.mark_reservation_unresolved(budget_reservation["reserva_id"], run_id=result.get("run_id"))
                self.repository.finish_validation(validation_id, state="fallida", actual_clp=None,
                                                   run_id=result.get("run_id"),
                                                   contract={"fase": "3b", "costo_real_no_disponible": True},
                                                   reason="Apify no devolvió costo real; pausar antes de cualquier otro actor")
                raise RuntimeError("Costo real del run no disponible; no se inicia otro run")
            actual_clp = round(float(result["actual_cost_usd"]) * fx, 2)
            self.repository.reconcile_reservation(budget_reservation["reserva_id"],
                                                  actual_usd=float(result["actual_cost_usd"]),
                                                  fx=fx, run_id=result.get("run_id"))
            actor_spend += actual_clp
            if estimate_clp > 0 and actual_clp > estimate_clp * 1.5:
                self.repository.finish_validation(validation_id, state="fallida", actual_clp=actual_clp,
                                                   run_id=result.get("run_id"),
                                                   contract={"fase": "3b", "estimado_clp": estimate_clp,
                                                             "real_clp": actual_clp, "tope_50pct_excedido": True},
                                                   reason="costo real excedió el estimado en más del 50%",
                                                   actual_usd=float(result["actual_cost_usd"]), fx=fx)
                raise BudgetStop("Costo real excedió el estimado en más de 50%; fase pausada")
            rows = result.get("items") or []
            collected.extend(rows)
            contract = (evaluate_review_contract(rows) if actor["rol"] == "resenas"
                        else _latest_contract(rows[:max_items], actor["plataforma"]))
            schemas.append(contract["top_level_schema"])
            report = {"attempt": number, "run_id": result["run_id"], "dataset_id": result.get("dataset_id"),
                      "apify_input": data,
                      "status": result["status"], "items": len(rows), "estimated_clp": estimate_clp,
                      "actual_clp": actual_clp, "actual_usd": result["actual_cost_usd"],
                      "apify_response": {"status": result.get("apify_status", result["status"]).upper(),
                                         "run_id": result.get("run_id"), "dataset_id": result.get("dataset_id"),
                                         "startedAt": result.get("started_at"),
                                         "finishedAt": result.get("finished_at"),
                                         "actor_version": result.get("actor_version"),
                                         "chargedEventCounts": result.get("charged_event_counts"),
                                         "eventUsage": result.get("event_usage"),
                                         "usageTotalUsd": result.get("actual_cost_usd"),
                                         "resultados_obtenidos": len(rows),
                                         "error": result.get("error_message")},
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
                contract={"fase": "3b", "resultado": contract, "estimado_clp": estimate_clp,
                          "real_clp": actual_clp, "actor_version": result.get("actor_version"),
                          "apify_input": data, "apify_response": report["apify_response"],
                          "override_usuario_aprobado": False},
                reason=None if result["status"] in {"succeeded", "success"} else (
                    f"actor_status_no_succeeded: {result.get('error_message') or result.get('apify_status') or result['status']}"),
                actual_usd=float(result["actual_cost_usd"]), fx=fx)
            if result["status"] not in {"succeeded", "success"} or len(rows) < 5:
                break

        stability = len(schemas) == runs and all(schema == schemas[0] for schema in schemas[1:])
        contract = (evaluate_review_contract(collected) if actor["rol"] == "resenas"
                    else _latest_contract(collected[:max_items], actor["plataforma"]))
        passed = len(run_reports) == runs and all(r["status"] in {"succeeded", "success"} and r["items"] >= 5 and r["contract"]["contract_pasa"] for r in run_reports) and stability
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
