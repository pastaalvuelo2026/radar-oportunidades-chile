"""Gate mínimo de actores para Radar v1.

El flujo de extracción se implementa en una fase posterior. Todo ejecutor v1
debe pasar por ``execute_v1_actor``; el piloto no importa este módulo.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable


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
