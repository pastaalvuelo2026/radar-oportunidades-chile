"""Selección y fallback controlado de actores, sin llamadas de red propias."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from .orquestador import ActorNotValidated, execute_v1_actor
from .resolucion import idempotency_key


@dataclass
class ActorAttempt:
    actor_key: str
    actor_id: str
    status: str
    fallback_reason: str | None = None
    result: dict[str, Any] | None = None
    error: str | None = None
    parametros_hash: str | None = None


@dataclass
class CascadeResult:
    platform: str
    status: str
    attempts: list[ActorAttempt] = field(default_factory=list)
    items: list[dict] = field(default_factory=list)
    pending_fields: list[str] = field(default_factory=list)


def platform_actors(registry: dict, platform: str) -> list[dict]:
    return [a for a in registry.get("actores", []) if a.get("plataforma") == platform]


def primary_actor(registry: dict, platform: str) -> dict | None:
    candidates = [
        a for a in platform_actors(registry, platform)
        if a.get("principal_o_respaldo") == "principal" and a.get("rol") == "principal"
    ]
    return candidates[0] if len(candidates) == 1 else None


def fallback_actor(registry: dict, platform: str, exclude: str | None = None) -> dict | None:
    candidates = [
        a for a in platform_actors(registry, platform)
        if a.get("principal_o_respaldo") == "respaldo"
        and a.get("rol") == "respaldo"
        and a.get("clave") != exclude
    ]
    return candidates[0] if len(candidates) == 1 else None


def fallback_reason(result: dict | None, *, valid_query: bool = True) -> str | None:
    if not result:
        return "actor_sin_resultado"
    status = str(result.get("status", "")).casefold()
    if status in {"failed", "fallo", "blocked", "bloqueado", "timed-out", "aborted"}:
        return status
    if result.get("schema_mismatch"):
        return "schema_mismatch"
    if valid_query and not result.get("items") and status in {"ok", "success", "succeeded", "parcial", "partial"}:
        return "empty_query_valida"
    items = result.get("items") or []
    expected = result.get("required_fields") or []
    if len(items) >= 3 and expected:
        total = len(items) * len(expected)
        populated = sum(1 for item in items for key in expected if item.get(key) not in (None, "", [], {}))
        if total and populated / total < 0.5:
            return "menos_50_por_ciento_campos_en_3_o_mas_items"
    # Cobertura regional reducida se reporta; no dispara otro actor.
    return None


def reconcile_runs(matches: list[dict]) -> dict:
    if len(matches) == 1:
        return {"accion": "reutilizar", "run": matches[0], "estado": "encontrado"}
    if len(matches) > 1:
        return {"accion": "pausar", "run": None, "estado": "run_ambiguo_pendiente", "candidatos": matches}
    return {"accion": "crear", "run": None, "estado": "sin_run_previo"}


def run_platform_search(
    platform: str,
    query: str,
    *,
    registry: dict,
    runner: Callable[..., dict],
    run_lookup: Callable[[str, str, str], list[dict]] | None = None,
    parametros_hash: str = "",
    window: str = "",
    reserve_run: Callable[[dict, str, str], dict] | None = None,
) -> CascadeResult:
    """Lanza principal; solo intenta respaldo ante fallo/fallback explícito."""
    primary = primary_actor(registry, platform)
    if primary is None:
        return CascadeResult(platform, "sin_actor_principal")
    attempts: list[ActorAttempt] = []

    def attempt(actor: dict) -> tuple[dict | None, str | None]:
        try:
            from .orquestador import require_validated_actor
            require_validated_actor(actor["clave"], registry)
        except ActorNotValidated as exc:
            attempts.append(ActorAttempt(actor["clave"], actor["actor_id"], "bloqueado", error=str(exc), parametros_hash=parametros_hash))
            return None, "bloqueado"
        if run_lookup:
            reconciliation = reconcile_runs(run_lookup(actor["actor_id"], parametros_hash, window))
            if reconciliation["accion"] == "pausar":
                if reserve_run:
                    key = idempotency_key(actor["actor_id"], parametros_hash, window)
                    reservation = reserve_run(actor, parametros_hash, key)
                    if not reservation.get("created"):
                        attempts.append(ActorAttempt(actor["clave"], actor["actor_id"], "idempotency_duplicate", error="La clave ya está reservada; no se altera la ejecución existente", parametros_hash=parametros_hash))
                        return None, "idempotency_duplicate"
                attempts.append(ActorAttempt(actor["clave"], actor["actor_id"], "run_ambiguo_pendiente", error="requiere revisión humana", parametros_hash=parametros_hash))
                return None, "run_ambiguo_pendiente"
            if reconciliation["accion"] == "reutilizar":
                if reserve_run:
                    key = idempotency_key(actor["actor_id"], parametros_hash, window)
                    reservation = reserve_run(actor, parametros_hash, key)
                    if not reservation.get("created"):
                        attempts.append(ActorAttempt(actor["clave"], actor["actor_id"], "idempotency_duplicate", error="La clave ya está reservada; no se repite la llamada al actor", parametros_hash=parametros_hash))
                        return None, "idempotency_duplicate"
                reused = reconciliation["run"]
                result = {"status": "succeeded", "run_id": reused.get("run_id"), "items": reused.get("items", []), "reused_run": reused}
                attempts.append(ActorAttempt(actor["clave"], actor["actor_id"], "succeeded", result=result, parametros_hash=parametros_hash))
                return result, None
        try:
            # La clave única queda reservada antes de invocar el proveedor.
            idem = idempotency_key(actor["actor_id"], parametros_hash, window)
            reservation = {}
            if reserve_run:
                reservation = reserve_run(actor, parametros_hash, idem)
                if not reservation.get("created"):
                    attempts.append(ActorAttempt(
                        actor["clave"], actor["actor_id"], "idempotency_duplicate",
                        error="La clave ya está reservada; no se repite la llamada al actor", parametros_hash=parametros_hash,
                    ))
                    return None, "idempotency_duplicate"
            result = execute_v1_actor(
                actor["clave"], runner, query, registry=registry,
                run_metadata={"parametros_hash": parametros_hash, "window": window, "idempotency_key": idem, **reservation},
            )
        except ActorNotValidated as exc:
            attempts.append(ActorAttempt(actor["clave"], actor["actor_id"], "bloqueado", error=str(exc), parametros_hash=parametros_hash))
            return None, "bloqueado"
        except Exception as exc:  # runner exceptions become auditable attempt outcomes
            attempts.append(ActorAttempt(actor["clave"], actor["actor_id"], "fallo", error=f"{type(exc).__name__}: {exc}", parametros_hash=parametros_hash))
            return None, "fallo"
        if not isinstance(result, dict):
            result = {"status": "failed", "items": [], "error": "runner_no_devolvio_objeto"}
        reason = fallback_reason(result)
        state = str(result.get("status", "ok")).casefold()
        attempts.append(ActorAttempt(actor["clave"], actor["actor_id"], state, reason, result, parametros_hash=parametros_hash))
        return result, reason

    result, reason = attempt(primary)
    if reason == "run_ambiguo_pendiente":
        return CascadeResult(platform, "run_ambiguo_pendiente", attempts)
    # El gate no es un fallo del proveedor: no prueba ni cobra respaldos.
    if reason == "bloqueado":
        return CascadeResult(platform, "bloqueado", attempts)
    if reason == "idempotency_duplicate":
        return CascadeResult(platform, "idempotency_duplicate", attempts)
    if reason:
        backup = fallback_actor(registry, platform, exclude=primary["clave"])
        if not backup:
            return CascadeResult(platform, "fallo", attempts, result.get("items", []) if result else [], [reason])
        result, backup_reason = attempt(backup)
        if backup_reason == "run_ambiguo_pendiente":
            return CascadeResult(platform, "run_ambiguo_pendiente", attempts)
        if backup_reason == "idempotency_duplicate":
            return CascadeResult(platform, "idempotency_duplicate", attempts)
        if attempts:
            attempts[-1].fallback_reason = reason
        if backup_reason:
            status = "bloqueado" if backup_reason == "bloqueado" else "fallo"
            return CascadeResult(platform, status, attempts)
    if result is None:
        return CascadeResult(platform, "bloqueado" if reason == "bloqueado" else "fallo", attempts)
    items = result.get("items") or []
    return CascadeResult(platform, "ok" if not fallback_reason(result) else "parcial", attempts, items)


def enrichment_actors(registry: dict, role: str) -> list[dict]:
    """Devuelve actores de detalle/reseñas por rol; no ejecuta búsquedas nuevas."""
    if role not in {"detalle", "resenas", "social", "ads", "trends"}:
        raise ValueError(f"Rol de enriquecimiento no admitido: {role}")
    return [a for a in registry.get("actores", []) if a.get("rol") == role]


def run_enrichment(
    role: str,
    target_ids: list[str],
    *,
    registry: dict,
    runner: Callable[..., dict],
    parametros_hash: str,
    window: str,
    reserve_run: Callable[[dict, str, str], dict] | None = None,
    platform: str | None = None,
    pending_target: Callable[[str, str], None] | None = None,
    batch_size: int = 6,
    quote_before_batch: Callable[[dict, list[str]], dict] | None = None,
    reserve_batch: Callable[[dict, str, str, list[str], dict | None], dict] | None = None,
) -> CascadeResult:
    """Enriquece IDs existentes; no lanza búsquedas independientes.

    El llamador limita los finalistas y verifica presupuesto antes de llamar.
    Tendencias, social y publicidad usan el ID de concepto/nicho como destino.
    """
    if not target_ids:
        return CascadeResult(platform or role, "sin_objetivos")
    actors = enrichment_actors(registry, role)
    if platform:
        actors = [actor for actor in actors if actor.get("plataforma") == platform]
    if batch_size < 1 or batch_size > 6:
        raise ValueError("batch_size de enriquecimiento debe estar entre 1 y 6")
    attempts: list[ActorAttempt] = []
    items: list[dict] = []
    completed_targets: list[str] = []
    pending_targets: list[str] = []
    for actor in actors:
        try:
            from .orquestador import require_validated_actor
            require_validated_actor(actor["clave"], registry)
        except ActorNotValidated as exc:
            attempts.append(ActorAttempt(actor["clave"], actor["actor_id"], "bloqueado", error=str(exc), parametros_hash=parametros_hash))
            if pending_target:
                for target in target_ids:
                    pending_target(str(target), "actor_no_validado")
            pending_targets.extend(target_ids)
            continue
        for offset in range(0, len(target_ids), batch_size if role == "resenas" else len(target_ids)):
            batch = list(target_ids[offset:offset + (batch_size if role == "resenas" else len(target_ids))])
            batch_hash = __import__("hashlib").sha256((parametros_hash + "|" + "|".join(batch)).encode()).hexdigest()
            key = idempotency_key(actor["actor_id"], batch_hash, window)
            reservation = {}
            batch_quote = quote_before_batch(actor, batch) if quote_before_batch else None
            if reserve_batch:
                reservation = reserve_batch(actor, batch_hash, key, batch, batch_quote)
                if not reservation.get("created"):
                    reason = reservation.get("razon") or "presupuesto_insuficiente"
                    pending_targets.extend(batch)
                    if pending_target:
                        for target in batch:
                            pending_target(target, reason)
                    attempts.append(ActorAttempt(actor["clave"], actor["actor_id"], "detenida_presupuesto", error=reason, parametros_hash=batch_hash))
                    continue
            elif reserve_run:
                reservation = reserve_run(actor, batch_hash, key)
                if not reservation.get("created"):
                    reason = reservation.get("razon") or "presupuesto_insuficiente"
                    pending_targets.extend(batch)
                    if pending_target:
                        for target in batch:
                            pending_target(target, reason)
                    attempts.append(ActorAttempt(actor["clave"], actor["actor_id"], "detenida_presupuesto", error=reason, parametros_hash=batch_hash))
                    continue
            try:
                result = execute_v1_actor(
                    actor["clave"], runner, batch, registry=registry,
                    run_metadata={"parametros_hash": batch_hash, "window": window,
                                  "idempotency_key": key, "rol": role, **reservation},
                )
            except Exception as exc:
                attempts.append(ActorAttempt(actor["clave"], actor["actor_id"], "fallo", error=f"{type(exc).__name__}: {exc}", parametros_hash=batch_hash))
                continue
            if not isinstance(result, dict):
                result = {"status": "failed", "items": []}
            reason = fallback_reason(result)
            state = str(result.get("status", "ok")).casefold()
            attempts.append(ActorAttempt(actor["clave"], actor["actor_id"], state, reason, result, parametros_hash=batch_hash))
            if not reason:
                items.extend(result.get("items") or [])
                completed_targets.extend(batch)
    status = "ok" if attempts and not pending_targets and all(item.status in {"ok", "success", "succeeded"} for item in attempts) else ("parcial" if completed_targets else ("bloqueado" if attempts and all(item.status in {"bloqueado", "idempotency_duplicate"} for item in attempts) else "fallo"))
    result = CascadeResult(platform or role, status, attempts, items)
    result.completed_targets = completed_targets
    result.pending_targets = pending_targets
    result.enriquecimiento_parcial = {"completadas": len(completed_targets), "total": len(target_ids), "pendientes": len(pending_targets)}
    return result
