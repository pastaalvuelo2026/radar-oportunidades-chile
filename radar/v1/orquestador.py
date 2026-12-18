"""Gate mínimo de actores para Radar v1.

El flujo de extracción se implementa en una fase posterior. Todo ejecutor v1
debe pasar por ``execute_v1_actor``; el piloto no importa este módulo.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from .carriles import summarize_direct_demand
from .costos import check_stage_budget, estimate_actor_cost
from .resolucion import (
    idempotency_key,
    method_hash,
    normalize_name,
    parse_marketplace_url,
    resolve_concept,
    input_hash as make_input_hash,
)


REGISTRY_PATH = Path(__file__).with_name("actores.json")


class ActorRegistryError(RuntimeError):
    """El registro v1 falta o no cumple su contrato estructural."""


class ActorNotValidated(RuntimeError):
    """El actor no pasó el gate de validación de v1."""


def load_actor_registry(path: Path | None = None) -> dict[str, Any]:
    """Carga y valida la estructura básica del registro, sin hacer red."""
    registry_path = path or REGISTRY_PATH
    try:
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ActorRegistryError(f"No se pudo leer el registro v1: {registry_path}") from exc

    if registry.get("version") != "v1" or not isinstance(registry.get("actores"), list):
        raise ActorRegistryError("El registro de actores no cumple el formato v1")

    keys: set[str] = set()
    for actor in registry["actores"]:
        if not isinstance(actor, dict):
            raise ActorRegistryError("Cada actor debe ser un objeto JSON")
        key = actor.get("clave")
        actor_id = actor.get("actor_id")
        if not isinstance(key, str) or not key or not isinstance(actor_id, str) or not actor_id:
            raise ActorRegistryError("Cada actor requiere clave y actor_id")
        if key in keys:
            raise ActorRegistryError(f"Clave duplicada en actores.json: {key}")
        keys.add(key)
        if not isinstance(actor.get("validado"), bool):
            raise ActorRegistryError(f"El actor {key} requiere validado booleano")
    return registry


def require_validated_actor(
    actor_key: str, registry: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Devuelve el actor solo si validado y el contrato están aprobados."""
    current = registry or load_actor_registry()
    matches = [actor for actor in current["actores"] if actor.get("clave") == actor_key]
    if len(matches) != 1:
        raise ActorNotValidated(f"Actor v1 inexistente o ambiguo: {actor_key}")

    actor = matches[0]
    if actor.get("validado") is not True or actor.get("contrato_pasa") is not True:
        raise ActorNotValidated(
            f"Actor bloqueado en v1: {actor_key}; requiere validado=true y contrato_pasa=true"
        )
    return actor


def execute_v1_actor(
    actor_key: str,
    runner: Callable[..., Any],
    *args: Any,
    registry: dict[str, Any] | None = None,
    **kwargs: Any,
) -> Any:
    """Aplica el gate antes de delegar a un ejecutor futuro.

    Este módulo no inicia actores por sí mismo. La implementación de extracción
    de fase 3 debe delegar todos los runs mediante esta función.
    """
    actor = require_validated_actor(actor_key, registry)
    return runner(actor, *args, **kwargs)


class ResearchOrchestrator:
    """Orquestación v1 por concepto, con repositorio y runners inyectables.

    La clase no contiene cliente Apify ni crea una conexión por su cuenta. Un
    runner real solo puede entrar después de la validación de actor y de pasar
    una cotización vigente al planificador; los tests usan runners mock.
    """

    def __init__(self, repository, *, registry: dict[str, Any] | None = None, config: dict[str, Any] | None = None,
                 sheet_sync=None):
        if sheet_sync is None and os.getenv("RADAR_V1_SHEET_SYNC") == "1":
            from .sheet_sync import SheetSync
            from .sheet_writer import GoogleSheetsWriter
            sheet_sync = SheetSync(repository, GoogleSheetsWriter())
        self.sheet_sync = sheet_sync
        self.repository = repository
        self.registry = registry or load_actor_registry()
        if config is None:
            config = json.loads(Path(__file__).with_name("config_v1.json").read_text(encoding="utf-8"))
        self.config = config

    def make_apify_runner(self, adapter):
        """Build the audited production runner; tests pass a mock adapter."""
        from .apify_adapter import AuditedApifyRunner
        return AuditedApifyRunner(adapter, self.repository, self.config)

    def _resolve(self, query: str, canonical_concept: str | None, concepts: list[dict], confirmed_concept_id: str | None):
        reference = None
        candidate_query = canonical_concept or query
        if query.strip().lower().startswith(("https://", "http://")):
            reference = parse_marketplace_url(query)
            if canonical_concept is None:
                candidate_query = (reference.title_slug or "").replace("-", " ").replace("_", " ").strip()
                if not candidate_query:
                    return None, reference, "url_sin_nombre_de_concepto"
        result = resolve_concept(candidate_query, concepts, confirmed_concept_id=confirmed_concept_id)
        if result.status == "confirmation_required":
            return result, reference, "confirmacion_humana_requerida"
        return result, reference, None

    def _quotes_and_budget(self, platforms: list[str], stage: str, quotes: dict[str, dict], *, now: datetime, extra_actor_ids: list[str] | None = None) -> tuple[list[dict], dict]:
        estimates = []
        stale = []
        selected: dict[str, dict] = {}
        for platform in platforms:
            candidates = [a for a in self.registry["actores"] if a.get("plataforma") == platform and a.get("principal_o_respaldo") in {"principal", "respaldo"} and a.get("rol") in {"principal", "respaldo"}]
            selected.update({actor["actor_id"]: actor for actor in candidates})
        for actor_id in extra_actor_ids or []:
            actor = next((item for item in self.registry["actores"] if item.get("actor_id") == actor_id), None)
            if actor:
                selected[actor_id] = actor
        # El máximo reserva respaldos y enriquecimientos solicitados; no se
        # ejecuta algo cuyo costo no cupo en el presupuesto previo.
        for actor in selected.values():
            quote = quotes.get(actor["actor_id"])
            try:
                quoted_fx = float(quote.get("usd_to_clp", 0) or 0) if quote else 0
            except (ValueError, TypeError):
                quoted_fx = 0
            if (not quote or quote.get("vigente") is not True or not quote.get("consultado_en")
                    or not quote.get("event_counts") or quoted_fx <= 0
                    or (quote.get("proxy_required") is True and quote.get("proxy_gb") is None)):
                stale.append(actor["actor_id"])
                continue
            try:
                checked_at = datetime.fromisoformat(str(quote["consultado_en"]).replace("Z", "+00:00"))
            except ValueError:
                stale.append(actor["actor_id"])
                continue
            if checked_at.tzinfo is None:
                checked_at = checked_at.replace(tzinfo=timezone.utc)
            if now - checked_at.astimezone(timezone.utc) > timedelta(hours=24) or checked_at > now + timedelta(minutes=5):
                stale.append(actor["actor_id"])
                continue
            quoted_actor = dict(actor)
            quoted_actor["tarifas_usd"] = quote.get("tarifas_usd", [])
            quoted_actor["costos_plataforma_usd_por_unidad"] = quote.get("costos_plataforma_usd_por_unidad", {})
            try:
                estimate = estimate_actor_cost(
                    quoted_actor, quote.get("event_counts", {}),
                    usd_to_clp=quoted_fx, proxy_gb=float(quote.get("proxy_gb", 0)),
                )
            except (ValueError, KeyError, TypeError):
                stale.append(actor["actor_id"])
                continue
            estimate.update({"actor_key": actor["clave"], "consultado_en": quote["consultado_en"], "referencia": quote.get("referencia")})
            estimates.append(estimate)
        if stale:
            return estimates, {"estado": "detenida_presupuesto", "razon": "tarifa_vigente_faltante_o_vencida", "actores": stale}
        return estimates, check_stage_budget(estimates, stage=stage, config=self.config)

    def run(
        self,
        query: str,
        *,
        kind: str = "informativa",
        stage: str = "validacion",
        canonical_concept: str | None = None,
        confirmed_concept_id: str | None = None,
        platforms: list[str] | None = None,
        enrichment_requests: list[dict] | None = None,
        method: dict | None = None,
        price_quotes: dict[str, dict] | None = None,
        runner: Callable[..., dict] | None = None,
        run_lookup: Callable[[str, str, str], list[dict]] | None = None,
        quote_provider: Callable[[str, int], dict] | None = None,
        now: datetime | None = None,
    ) -> dict:
        """Resuelve, revisa caché/costo, ejecuta cascada inyectada y persiste.

        Sin runner mock/integrado retorna solo resolución/cache; no hay llamada
        de red implícita. Los tipos ``tracking``/``crecimiento`` siempre fuerzan
        una captura nueva.
        """
        now = now or datetime.now(timezone.utc)
        if kind not in {"informativa", "tracking", "crecimiento", "descubrimiento", "shortlist", "validacion"}:
            raise ValueError(f"Tipo de consulta no admitido: {kind}")
        if stage not in self.config["presupuesto"]["topes_etapa"]:
            raise ValueError(f"Etapa sin tope configurado: {stage}")
        requests = enrichment_requests or []
        for request in requests:
            role = request.get("role")
            if role not in {"detalle", "resenas", "social", "ads", "trends"}:
                raise ValueError(f"Rol de enriquecimiento no admitido: {role}")
            if int(request.get("max_items", 50)) < 1:
                raise ValueError("max_items de enriquecimiento debe ser positivo")
            if role in {"detalle", "resenas"} and not request.get("platform"):
                raise ValueError(f"El enriquecimiento {role} requiere indicar platform")
        params = {"kind": kind, "stage": stage, "country": "CL", "enrichment": requests, **(method or {})}
        exact_input_hash = make_input_hash(query, params)
        resolution, reference, resolution_error = self._resolve(
            query, canonical_concept, self.repository.list_concepts("CL"), confirmed_concept_id
        )
        if resolution_error:
            return {"estado": resolution_error, "resolucion": resolution.as_dict() if resolution else None, "referencia": reference}

        concept = resolution.concept
        confidence = float(resolution.similarity or 1.0)
        if resolution.status == "new":
            name = canonical_concept or (reference.title_slug.replace("-", " ").replace("_", " ") if reference and reference.title_slug else query)
            concept = self.repository.get_or_create_concept(name, normalize_name(name), country="CL")
            confidence = 1.0
        investigation = self.repository.get_or_create_investigation(query, exact_input_hash, kind=kind, country="CL", params=params)
        self.repository.link_concept(
            investigation["investigacion_id"], concept["concepto_id"],
            role="principal", confidence=confidence,
            human_confirmed=resolution.status == "confirmed",
            note="coincidencia exacta" if resolution.status == "exact" else resolution.reason,
        )

        method_config = {"fuentes": platforms or ["mercadolibre_cl", "falabella_cl"], "metodo": method or {}, "enrichment": requests, "version": "v1"}
        comparable_hash = method_hash(method_config)
        windows = self.config["reuse_windows_dias"]
        if kind == "informativa":
            reuse_days = min(int(windows.get("precio_stock", 1)), int(windows.get("listing_estructura", 7)))
            reusable_snapshot = getattr(self.repository, "puede_reutilizar_snapshot", None)
            if reusable_snapshot:
                cached = reusable_snapshot(concept_id=concept["concepto_id"], parametros_hash=comparable_hash,
                                           since=now - timedelta(days=max(windows.values())), windows_days=windows)
            else:
                cached = self.repository.recent_snapshot(concept["concepto_id"], since=now - timedelta(days=reuse_days))
            if cached and cached.get("parametros_hash") == comparable_hash:
                reuse = getattr(self.repository, "reuse_snapshot", None)
                if reuse:
                    reused = reuse(origin_snapshot_id=cached["snapshot_id"],
                                   investigation_id=investigation["investigacion_id"],
                                   concept_id=concept["concepto_id"], snapshot=cached)
                    return {"estado": "reutilizada", "investigacion": investigation, "concepto": concept,
                            "snapshot": cached | reused, "sin_costo": True,
                            "ficha": {"concepto": concept["nombre_canonico"], "snapshot_id": reused["snapshot_id"],
                                      "veredicto": "INDETERMINADO", "razon": "captura_reutilizada_sin_recalculo"}}
                return {"estado": "reutilizada", "investigacion": investigation, "concepto": concept, "snapshot": cached, "sin_costo": True}

        selected_platforms = platforms or ["mercadolibre_cl", "falabella_cl"]
        available = {
            a.get("plataforma") for a in self.registry["actores"]
            if a.get("rol") == "principal" and a.get("principal_o_respaldo") == "principal"
        }
        missing_platforms = [platform for platform in selected_platforms if platform not in available]
        if missing_platforms:
            return {"estado": "sin_actor_principal", "plataformas": missing_platforms, "investigacion": investigation, "concepto": concept}
        extra_actor_ids = []
        for request in requests:
            role, source_platform = request.get("role"), request.get("platform")
            matching_actors = [
                actor["actor_id"] for actor in self.registry["actores"]
                if actor.get("rol") == role and (not source_platform or actor.get("plataforma") == source_platform)
            ]
            if not matching_actors:
                return {"estado": "sin_actor_enriquecimiento", "rol": role, "plataforma": source_platform, "investigacion": investigation, "concepto": concept}
            extra_actor_ids.extend(matching_actors)
        estimates, budget = self._quotes_and_budget(selected_platforms, stage, price_quotes or {}, now=now, extra_actor_ids=extra_actor_ids)
        if budget.get("estado") != "planificada":
            return {"estado": budget.get("estado"), "razon": budget.get("razon"), "presupuesto": budget, "investigacion": investigation, "concepto": concept}
        if runner is None:
            return {"estado": "planificada_sin_runner", "investigacion": investigation, "concepto": concept, "presupuesto": budget, "costo_estimado": estimates}

        snapshot_type = "tracking" if kind == "crecimiento" else (kind if kind in {"descubrimiento", "shortlist", "validacion", "tracking"} else "validacion")
        snapshot_record = {
            "parametros_hash": comparable_hash, "input_hash": exact_input_hash,
            "metodo_muestreo": json.dumps(method_config, ensure_ascii=False, sort_keys=True),
            "tipo": snapshot_type, "estado": "pendiente", "fecha_captura": now,
        }
        snapshot_id = self.repository.create_snapshot(investigation["investigacion_id"], concept["concepto_id"], snapshot_record)

        def reserve(actor, actor_params_hash, key, quote_override=None, estimate_override=None):
            quote = quote_override or (price_quotes or {}).get(actor["actor_id"], {})
            matching = estimate_override or next((item for item in estimates if item["actor_id"] == actor["actor_id"]), {})
            if quote_override and quote.get("estimated_event_usd") is not None:
                matching = {"total_usd": quote["estimated_event_usd"], "total_clp": quote["estimated_clp"]}
            fx_quote = quote.get("usd_to_clp") or (quote.get("fx") or {}).get("rate")
            reserve_budget = getattr(self.repository, "reserve_budget", None)
            budget_reservation = {}
            if reserve_budget:
                levels = self.config["presupuesto"].get("niveles", {})
                fx = float(fx_quote or self.config["presupuesto"].get("tipo_cambio_clp_usd", 900))
                reserve_estimate_usd = float(matching.get("total_usd", 0)) * (1 + float(self.config["presupuesto"].get("margen_estimacion", 0.5)))
                budget_reservation = reserve_budget(
                    actor_id=actor["actor_id"], concept_id=concept["concepto_id"],
                    estimate_usd=reserve_estimate_usd, fx=fx,
                    global_cap_usd=float(levels.get("global_mensual_usd", 100)),
                    concept_cap_clp=float(levels.get("por_concepto_mensual_clp", 3000)),
                    actor_cap_clp=float(levels.get("por_actor_clp", 1500)),
                    sweep_cap_clp=float(levels.get("por_barrida_clp", 3000)),
                )
                if not budget_reservation.get("created"):
                    return budget_reservation
            execution = self.repository.reserve_execution(
                snapshot_id=snapshot_id, investigation_id=investigation["investigacion_id"],
                actor_id=actor["actor_id"], actor_version=str(quote.get("version") or "sin_version"),
                parametros_hash=actor_params_hash, key=key, quote=quote,
                estimated_clp=matching.get("total_clp"),
            )
            if not execution.get("created") and budget_reservation.get("reserva_id"):
                release = getattr(self.repository, "release_unlaunched_reservation", None)
                if release:
                    release(budget_reservation["reserva_id"])
                return execution
            return {**execution, **budget_reservation,
                    "max_total_charge_usd": reserve_estimate_usd if reserve_budget else float(matching.get("total_usd", 0)),
                    "usd_to_clp": float(fx_quote or self.config["presupuesto"].get("tipo_cambio_clp_usd", 900))}

        def quote_before_batch(actor, batch):
            if quote_provider:
                return quote_provider(actor["actor_id"], len(batch))
            # Production runs ask Apify for a fresh quote for each Hyperbach
            # batch. A mock runner remains entirely network-free.
            from .apify_adapter import AuditedApifyRunner
            if isinstance(runner, AuditedApifyRunner):
                from .tarifas import quote_run
                hyper = self.config.get("hyperbach", {})
                per_listing = int(hyper.get("max_reviews_por_publicacion", 15)) + 1
                return quote_run(actor["actor_id"], result_limit=per_listing * len(batch), run_count=1)
            return None

        def reserve_batch(actor, actor_params_hash, key, batch, quote):
            return reserve(actor, actor_params_hash, key, quote_override=quote)

        cascades = []
        from .cascada import run_platform_search

        for platform in selected_platforms:
            cascades.append(run_platform_search(
                platform, canonical_concept or concept["nombre_canonico"], registry=self.registry,
                runner=runner, run_lookup=run_lookup, parametros_hash=comparable_hash,
                window=now.date().isoformat(), reserve_run=reserve,
            ))
        from .cascada import run_enrichment

        for request in requests:
            role, source_platform = request["role"], request.get("platform")
            limit = int(request.get("max_items", 50))
            if role in {"social", "ads", "trends"}:
                targets = [concept["nombre_canonico"]]
            else:
                source_result = next((result for result in cascades if result.platform == source_platform), None)
                targets = []
                if source_result:
                    for item in source_result.items:
                        local_id = ((item.get("url") or item.get("permalink") or item.get("productUrl")
                                     or item.get("itemId") or item.get("item_id")) if role == "resenas"
                                    else (item.get("itemId") or item.get("item_id") or item.get("sku_id") or item.get("id")))
                        if local_id and str(local_id) not in targets:
                            targets.append(str(local_id))
                        if role != "resenas" and len(targets) >= limit:
                            break
            if not targets:
                continue
            enrichment_hash = method_hash({"base": comparable_hash, "role": role, "targets": targets})
            enrichment_result = run_enrichment(
                role, targets, registry=self.registry, runner=runner,
                parametros_hash=enrichment_hash, window=now.date().isoformat(),
                reserve_run=reserve, platform=source_platform, batch_size=6,
                quote_before_batch=quote_before_batch, reserve_batch=reserve_batch,
                pending_target=(lambda target, reason: self.repository.record_pending_enrichment(
                    investigation_id=investigation["investigacion_id"], concept_id=concept["concepto_id"],
                    entity_key=str(target), kind=role,
                    reason=reason if reason in {"presupuesto_insuficiente", "tope_investigacion_alcanzado", "tope_global_mensual_alcanzado", "lote_limite_hyperbach", "actor_no_validado"} else "presupuesto_insuficiente"
                )) if hasattr(self.repository, "record_pending_enrichment") else None,
            )
            for attempt in enrichment_result.attempts:
                if attempt.result is not None:
                    attempt.result["parametros_hash"] = enrichment_hash
            cascades.append(enrichment_result)
        all_attempts = [attempt for result in cascades for attempt in result.attempts]
        errored = [result for result in cascades if result.status not in {"ok", "parcial"}]
        ambiguous = any(r.status == "run_ambiguo_pendiente" for r in cascades)
        snapshot_state = "ok" if not errored else ("parcial" if ambiguous or any(r.items for r in cascades) else "fallo")
        snapshot_record.update({
            "estado": snapshot_state,
            "nota_limitacion": None if not errored else ";".join(result.status for result in errored),
        })

        executions = []
        for attempt in all_attempts:
            if attempt.status in {"bloqueado", "idempotency_duplicate"}:
                continue
            quote = (price_quotes or {}).get(attempt.actor_id, {})
            matching = next((estimate for estimate in estimates if estimate["actor_id"] == attempt.actor_id), {})
            run_id = (attempt.result or {}).get("run_id") if attempt.result else None
            raw_status = str(attempt.status).casefold()
            state = "ok" if raw_status in {"success", "succeeded", "ok"} else raw_status
            if state not in {"ok", "parcial", "fallo", "bloqueado", "run_ambiguo_pendiente", "detenida_presupuesto"}:
                state = "fallo"
            executions.append({
                "actor_id": attempt.actor_id, "actor_version": str(quote.get("version") or "sin_version"),
                "parametros_hash": attempt.parametros_hash or comparable_hash,
                "idempotency_key": idempotency_key(attempt.actor_id, attempt.parametros_hash or comparable_hash, now.date().isoformat()),
                "run_id": run_id, "estado": state,
                "tarifa_consultada": quote, "costo_estimado_clp": matching.get("total_clp"),
                "error_resumen": attempt.error, "result": attempt.result,
            })
        observations = [obs for result in cascades for item in result.items for obs in item.get("observaciones", [])]
        from .captura import review_observations
        role_by_actor = {a["actor_id"]: a.get("rol") for a in self.registry["actores"]}
        listings_by_platform: dict[str, list[dict]] = {}
        for result in cascades:
            if any(role_by_actor.get(attempt.actor_id) == "principal" for attempt in result.attempts):
                listings_by_platform[result.platform] = list(result.items)
        review_rows_by_platform: dict[str, list[dict]] = {}
        for result in cascades:
            if not any(role_by_actor.get(attempt.actor_id) == "resenas" for attempt in result.attempts):
                continue
            platform = result.platform
            target_listings = listings_by_platform.get(platform, [])
            for attempt in result.attempts:
                if role_by_actor.get(attempt.actor_id) != "resenas" or not attempt.result:
                    continue
                raw_reviews = list(attempt.result.get("items") or [])
                review_rows_by_platform.setdefault(platform, []).extend(raw_reviews)
                observations.extend(review_observations(
                    raw_reviews, canonical_concept=concept["nombre_canonico"],
                    target_listings=target_listings, actor_id=attempt.actor_id,
                    actor_version=str((price_quotes or {}).get(attempt.actor_id, {}).get("version") or "sin_version"),
                    run_id=str(attempt.result.get("run_id") or "sin-run"), captured_at=now.isoformat(),
                ))
        persisted = self.repository.persist_capture(
            investigation_id=investigation["investigacion_id"], concept_id=concept["concepto_id"],
            snapshot=snapshot_record, attempts=executions, observations=observations, snapshot_id=snapshot_id,
        )
        from .decision_v1 import assess_review_sample
        sample_min = int(self.config.get("sample_sizes", {}).get(stage, {}).get("minimo_efectivo", 40))
        requested = int(self.config.get("sample_sizes", {}).get(stage, {}).get("solicitados", 50))
        platform_assessments = {}
        for platform, listings in listings_by_platform.items():
            platform_observations = [o for o in observations if o.get("fuente") == platform]
            platform_review_obs = [o for o in observations if o.get("actor_id") in {
                a["actor_id"] for a in self.registry["actores"] if a.get("rol") == "resenas" and a.get("plataforma") == platform
            }]
            assessment = assess_review_sample(
                listings, review_rows_by_platform.get(platform, []), platform_review_obs,
                platform=platform, canonical_concept=concept["nombre_canonico"],
                requested=requested, today=now.date(), minimum_effective=sample_min,
                stable_thresholds=self.config.get("umbrales_v1_estable"),
                emergent_thresholds=self.config.get("umbrales_v1_emergente"),
            )
            platform_assessments[platform] = assessment
        demand = summarize_direct_demand(observations, minimum_listings=int(self.config["demanda_directa"]["muestra_minima_listings"]), today=now.date())
        enrichment_status = []
        for result in cascades:
            if hasattr(result, "enriquecimiento_parcial"):
                counts = result.enriquecimiento_parcial
                enrichment_status.append({"fuente": result.platform, **counts,
                                          "razon": "presupuesto_insuficiente" if counts["pendientes"] else None})
        primary_assessment = platform_assessments.get("mercadolibre_cl") or next(iter(platform_assessments.values()), None)
        decision = primary_assessment.get("decision", {}) if primary_assessment else {
            "veredicto": "INDETERMINADO", "razon": "sin_datos", "n_efectivo": 0,
            "veredicto_texto": "INDETERMINADO · sin_datos · en_muestra_N_efectivo=0",
        }
        sample_report = primary_assessment.get("muestra", {}) if primary_assessment else {}
        ficha = {
            "concepto": concept["nombre_canonico"], "investigacion": investigation["consulta_original"],
            "investigacion_id": investigation["investigacion_id"], "snapshot_id": persisted["snapshot_id"],
            "parametros_hash": comparable_hash, "veredicto": decision.get("veredicto", "INDETERMINADO"),
            "razon": decision.get("razon"), "veredicto_texto": decision.get("veredicto_texto"),
            "N_efectivo": decision.get("n_efectivo", 0),
            "N_solicitados": sample_report.get("n_solicitados", requested),
            "N_obtenidos": sample_report.get("n_obtenidos", 0),
            "N_unicos": sample_report.get("n_unicos", 0),
            "N_relevantes": sample_report.get("n_relevantes", 0),
            "N_con_resenas_recientes": sample_report.get("n_con_resenas_recientes_90d", 0),
            "datos_pendientes": ([decision.get("razon")] if decision.get("razon") else []),
            "por_plataforma": platform_assessments,
            "enriquecimiento_resenas": enrichment_status,
        }
        result = {
            "estado": snapshot_state, "investigacion": investigation, "concepto": concept,
            "snapshot": snapshot_record | persisted, "cascadas": cascades, "demanda_directa": demand,
            "decision": decision, "evaluacion_muestra_por_plataforma": platform_assessments,
            "costo_estimado": estimates, "presupuesto": budget, "ficha": ficha,
        }
        if self.sheet_sync is not None:
            try:
                result["sheet_sync"] = self.sheet_sync.publish_result(result, listings_by_platform)
            except Exception as exc:
                result["sheet_sync"] = {"estado": "error_sincronizacion", "error": type(exc).__name__,
                                        "snapshot_id": persisted["snapshot_id"]}
        return result
