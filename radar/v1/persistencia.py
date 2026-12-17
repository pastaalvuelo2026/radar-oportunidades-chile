"""Persistencia PostgreSQL exclusiva del schema radar_v1.

No importa ni modifica el módulo de base de datos del piloto. Para producción
requiere ``psycopg`` y ``DATABASE_URL``; los tests inyectan una conexión falsa.
"""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from typing import Any, Callable, Iterator


class PersistenceError(RuntimeError):
    """Fallo al persistir o resolver datos de Radar v1."""


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


class PostgresRepository:
    """Repositorio acotado a tablas ``radar_v1``.

    ``connection_factory`` recibe una URL y devuelve una conexión compatible
    con psycopg. Se carga de forma diferida para que tests/piloto no requieran
    el driver.
    """

    def __init__(self, database_url: str | None = None, connection_factory: Callable | None = None):
        self.database_url = database_url
        self.connection_factory = connection_factory

    def record_apify_input(self, key: str, actor_input: dict, requested: int) -> None:
        """Commit independiente antes del POST; un fallo posterior no lo revierte."""
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute("UPDATE radar_v1.ejecuciones_v1 SET apify_input = %s::jsonb, resultados_solicitados = %s WHERE idempotency_key = %s RETURNING ejecucion_id", (_json(actor_input), requested, key))
            if cur.fetchone() is None:
                raise PersistenceError("No existe reserva para registrar input Apify")

    def record_apify_response(self, key: str, response: dict, obtained: int) -> None:
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute("UPDATE radar_v1.ejecuciones_v1 SET apify_response = %s::jsonb, resultados_obtenidos = %s WHERE idempotency_key = %s RETURNING ejecucion_id", (_json(response), obtained, key))
            if cur.fetchone() is None:
                raise PersistenceError("No existe reserva para registrar respuesta Apify")

    @contextmanager
    def _connection(self) -> Iterator[Any]:
        url = self.database_url or os.environ.get("RADAR_V1_DATABASE_URL") or os.environ.get("DATABASE_URL")
        if not url:
            raise PersistenceError("Falta RADAR_V1_DATABASE_URL o DATABASE_URL")
        factory = self.connection_factory
        if factory is None:
            try:
                import psycopg  # type: ignore[import-not-found]
            except ImportError as exc:
                raise PersistenceError("Instala psycopg[binary] para usar Neon desde v1") from exc
            factory = psycopg.connect
        conn = factory(url)
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def list_concepts(self, country: str = "CL") -> list[dict]:
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT concepto_id::text, pais, nombre_canonico, nombre_normalizado, "
                "sinonimos_chilenos, estado FROM radar_v1.conceptos WHERE pais = %s ORDER BY creado_en",
                (country,),
            )
            names = [col.name for col in cur.description]
            return [dict(zip(names, row)) for row in cur.fetchall()]

    def get_or_create_concept(self, canonical: str, normalized: str, *, country: str = "CL", aliases: list[str] | None = None) -> dict:
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO radar_v1.conceptos "
                "(pais, nombre_canonico, nombre_normalizado, sinonimos_chilenos, estado) "
                "VALUES (%s, %s, %s, %s::jsonb, 'pendiente_mapeo') "
                "ON CONFLICT (pais, nombre_normalizado) DO UPDATE SET actualizado_en = now() "
                "RETURNING concepto_id::text, pais, nombre_canonico, nombre_normalizado, sinonimos_chilenos, estado",
                (country, canonical.strip(), normalized, _json(aliases or [])),
            )
            row = cur.fetchone()
            names = [col.name for col in cur.description]
            return dict(zip(names, row))

    def get_or_create_investigation(self, query: str, input_hash: str, *, kind: str, country: str = "CL", params: dict | None = None) -> dict:
        """Idempotencia de input a nivel aplicación, serializada por advisory lock."""
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s), hashtext(%s))", ("radar_v1.input", input_hash))
            cur.execute(
                "SELECT investigacion_id::text, consulta_original, tipo_consulta, estado, pais, parametros_entrada "
                "FROM radar_v1.investigaciones WHERE input_hash = %s ORDER BY creada_en DESC LIMIT 1",
                (input_hash,),
            )
            row = cur.fetchone()
            if row:
                return dict(zip([col.name for col in cur.description], row))
            cur.execute(
                "INSERT INTO radar_v1.investigaciones "
                "(consulta_original, tipo_consulta, pais, parametros_entrada, input_hash, estado) "
                "VALUES (%s, %s, %s, %s::jsonb, %s, 'pendiente') "
                "RETURNING investigacion_id::text, consulta_original, tipo_consulta, estado, pais, parametros_entrada",
                (query, kind, country, _json(params or {}), input_hash),
            )
            row = cur.fetchone()
            return dict(zip([col.name for col in cur.description], row))

    def link_concept(self, investigation_id: str, concept_id: str, *, role: str, confidence: float, human_confirmed: bool = False, note: str | None = None) -> None:
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO radar_v1.investigacion_conceptos "
                "(investigacion_id, concepto_id, rol, confianza_vinculo, confirmacion_humana, nota) "
                "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (investigacion_id, concepto_id) "
                "DO UPDATE SET rol = EXCLUDED.rol, confianza_vinculo = EXCLUDED.confianza_vinculo, "
                "confirmacion_humana = EXCLUDED.confirmacion_humana, nota = EXCLUDED.nota",
                (investigation_id, concept_id, role, confidence, human_confirmed, note),
            )

    def recent_snapshot(self, concept_id: str, *, since, kind: str | None = None) -> dict | None:
        query = (
            "SELECT snapshot_id::text, investigacion_id::text, concepto_id::text, parametros_hash, "
            "metodo_muestreo, tipo, estado, fecha_captura FROM radar_v1.snapshots "
            "WHERE concepto_id = %s AND fecha_captura >= %s AND estado IN ('ok', 'parcial')"
        )
        params: list[Any] = [concept_id, since]
        if kind:
            query += " AND tipo = %s"
            params.append(kind)
        query += " ORDER BY fecha_captura DESC LIMIT 1"
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(query, tuple(params))
            row = cur.fetchone()
            return dict(zip([col.name for col in cur.description], row)) if row else None

    def create_snapshot(self, investigation_id: str, concept_id: str, snapshot: dict) -> str:
        """Crea el snapshot antes de cualquier llamada a un actor."""
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO radar_v1.snapshots "
                "(investigacion_id, concepto_id, parametros_hash, input_hash, metodo_muestreo, tipo, estado, "
                "fecha_captura, ventana_inicio, ventana_fin, nota_limitacion) "
                "VALUES (%s, %s, %s, %s, %s, %s, 'pendiente', %s, %s, %s, %s) RETURNING snapshot_id::text",
                (investigation_id, concept_id, snapshot["parametros_hash"], snapshot.get("input_hash"),
                 snapshot["metodo_muestreo"], snapshot["tipo"], snapshot.get("fecha_captura"),
                 snapshot.get("ventana_inicio"), snapshot.get("ventana_fin"), snapshot.get("nota_limitacion")),
            )
            return cur.fetchone()[0]

    def reserve_execution(self, *, snapshot_id: str, investigation_id: str, actor_id: str,
                          actor_version: str, parametros_hash: str, key: str,
                          quote: dict | None = None, estimated_clp: float | None = None) -> dict:
        """Reserva la clave única en DB antes de invocar el proveedor."""
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO radar_v1.ejecuciones_v1 "
                "(investigacion_id, snapshot_id, actor_id, actor_version, parametros_hash, idempotency_key, estado, "
                "tarifa_consultada, costo_estimado_clp, iniciada_en) "
                "VALUES (%s, %s, %s, %s, %s, %s, 'en_curso', %s::jsonb, %s, now()) "
                "ON CONFLICT (idempotency_key) DO NOTHING RETURNING ejecucion_id::text",
                (investigation_id, snapshot_id, actor_id, actor_version, parametros_hash, key,
                 _json(quote) if quote is not None else None, estimated_clp),
            )
            row = cur.fetchone()
            if row:
                return {"created": True, "ejecucion_id": row[0]}
            cur.execute(
                "SELECT ejecucion_id::text, estado, run_id FROM radar_v1.ejecuciones_v1 WHERE idempotency_key = %s",
                (key,),
            )
            existing = cur.fetchone()
            return {"created": False, "ejecucion_id": existing[0], "estado": existing[1], "run_id": existing[2]}

    def persist_capture(
        self,
        *,
        investigation_id: str,
        concept_id: str,
        snapshot: dict,
        attempts: list[dict],
        observations: list[dict],
        snapshot_id: str | None = None,
    ) -> dict:
        """Guarda snapshot, runs, payloads originales y observaciones atómicamente."""
        raw_ids: dict[tuple[str, str, int], str] = {}
        execution_ids: dict[str, str] = {}
        with self._connection() as conn, conn.cursor() as cur:
            if snapshot_id is None:
                cur.execute(
                    "INSERT INTO radar_v1.snapshots "
                    "(investigacion_id, concepto_id, parametros_hash, input_hash, metodo_muestreo, tipo, estado, "
                    "fecha_captura, ventana_inicio, ventana_fin, nota_limitacion) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING snapshot_id::text",
                    (investigation_id, concept_id, snapshot["parametros_hash"], snapshot.get("input_hash"),
                     snapshot["metodo_muestreo"], snapshot["tipo"], snapshot.get("estado", "ok"),
                     snapshot.get("fecha_captura"), snapshot.get("ventana_inicio"), snapshot.get("ventana_fin"),
                     snapshot.get("nota_limitacion")),
                )
                snapshot_id = cur.fetchone()[0]
            else:
                cur.execute(
                    "UPDATE radar_v1.snapshots SET estado = %s, nota_limitacion = %s WHERE snapshot_id = %s",
                    (snapshot.get("estado", "ok"), snapshot.get("nota_limitacion"), snapshot_id),
                )
            for attempt in attempts:
                key = attempt["idempotency_key"]
                actor_id, actor_version = attempt["actor_id"], attempt["actor_version"]
                state = attempt.get("estado", "ok")
                ambiguous = state == "run_ambiguo_pendiente"
                cur.execute(
                    "UPDATE radar_v1.ejecuciones_v1 SET run_id = %s, estado = %s, run_ambiguo_pendiente = %s, "
                    "tarifa_consultada = coalesce(%s::jsonb, tarifa_consultada), costo_estimado_clp = coalesce(%s, costo_estimado_clp), "
                    "costo_real_clp = %s, finalizada_en = %s, error_resumen = %s "
                    "WHERE idempotency_key = %s RETURNING ejecucion_id::text",
                    (attempt.get("run_id"), state, ambiguous,
                     _json(attempt.get("tarifa_consultada")) if attempt.get("tarifa_consultada") is not None else None,
                     attempt.get("costo_estimado_clp"), attempt.get("costo_real_clp"), attempt.get("finalizada_en"),
                     attempt.get("error_resumen"), key),
                )
                row = cur.fetchone()
                if row is None:
                    raise PersistenceError(f"Ejecución no reservada antes del run: {key}")
                execution_id = row[0]
                execution_ids[key] = execution_id
                run_id = attempt.get("run_id") or f"sin-run:{key}"
                result = attempt.get("result") or {}
                for index, raw in enumerate(result.get("items") or []):
                    cur.execute(
                        "INSERT INTO radar_v1.registros_raw "
                        "(snapshot_id, ejecucion_id, actor_id, actor_version, run_id, dataset_item_id, indice_registro, payload, url) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s) RETURNING raw_record_id::text",
                        (snapshot_id, execution_id, actor_id, actor_version, run_id,
                         str(raw.get("id") or raw.get("itemId") or raw.get("sku_id") or "") or None,
                         index, _json(raw), raw.get("url") or raw.get("webVideoUrl")),
                    )
                    raw_ids[(actor_id, run_id, index)] = cur.fetchone()[0]

            for obs in observations:
                raw_id = obs.get("raw_record_id")
                if raw_id is None and obs.get("indice_registro") is not None:
                    raw_id = raw_ids.get((obs.get("actor_id", ""), obs.get("run_id", ""), int(obs["indice_registro"])))
                cur.execute(
                    "INSERT INTO radar_v1.observaciones "
                    "(investigacion_id, concepto_id, snapshot_id, raw_record_id, fuente, pais, site_context, entidad_tipo, "
                    "entidad_id_local, entidad_clave_compuesta, metrica, valor_original, valor_normalizado, unidad, "
                    "periodo_inicio, periodo_fin, alcance, alcance_senal, confianza_vinculo, confianza_senal, "
                    "geografia_ventas, actor_id, actor_version, run_id, url, capturado_en) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (investigation_id, concept_id, snapshot_id, raw_id, obs["fuente"], obs.get("pais", "CL"),
                     obs.get("site_context"), obs["entidad_tipo"], obs.get("entidad_id_local"),
                     obs["entidad_clave_compuesta"], obs["metrica"], obs.get("valor_original"),
                     _json(obs.get("valor_normalizado")) if obs.get("valor_normalizado") is not None else None,
                     obs.get("unidad"), obs.get("periodo_inicio"), obs.get("periodo_fin"), obs["alcance"],
                     obs.get("alcance_senal", "no_aplica"), obs["confianza_vinculo"], obs.get("confianza_senal"),
                     obs.get("geografia_ventas", "no_aplica"), obs["actor_id"], obs["actor_version"],
                     obs["run_id"], obs["url"], obs.get("capturado_en")),
                )
            investigation_state = {"ok": "completa", "parcial": "parcial", "fallo": "fallida", "detenida_presupuesto": "detenida_presupuesto"}.get(snapshot.get("estado", "ok"), "parcial")
            cur.execute("UPDATE radar_v1.investigaciones SET estado = %s, actualizada_en = now(), finalizada_en = now() WHERE investigacion_id = %s", (investigation_state, investigation_id))
        return {"snapshot_id": snapshot_id, "ejecuciones": execution_ids, "registros_raw": len(raw_ids), "observaciones": len(observations)}

    def current_spend(self) -> dict[str, float]:
        """Gasto registrado total; incluye validaciones y runs productivos v1."""
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT coalesce((SELECT sum(costo_real_clp) FROM radar_v1.actores_validacion_costos), 0), "
                "coalesce((SELECT sum(costo_real_clp) FROM radar_v1.ejecuciones_v1), 0)"
            )
            validation, executions = cur.fetchone()
            validation, executions = float(validation or 0), float(executions or 0)
            return {"validaciones_clp": validation, "ejecuciones_clp": executions,
                    "global_clp": round(validation + executions, 2)}

    def phase_spend(self, fase: str) -> float:
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT coalesce((SELECT sum(costo_real_clp) FROM radar_v1.actores_validacion_costos "
                "WHERE tarifa_consultada->>'fase' = %s), 0) + "
                "coalesce((SELECT sum(costo_real_clp) FROM radar_v1.ejecuciones_v1 "
                "WHERE tarifa_consultada->>'fase' = %s), 0)", (fase, fase)
            )
            return float(cur.fetchone()[0] or 0)

    def actor_spend(self, actor_id: str) -> float:
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT coalesce((SELECT sum(costo_real_clp) FROM radar_v1.actores_validacion_costos WHERE actor_id = %s), 0) + "
                "coalesce((SELECT sum(costo_real_clp) FROM radar_v1.ejecuciones_v1 WHERE actor_id = %s), 0)",
                (actor_id, actor_id)
            )
            return float(cur.fetchone()[0] or 0)

    def record_validation_pending(self, *, actor_id: str, attempt: int, quote: dict,
                                  estimated_clp: float, fase: str = "3b") -> str:
        """Audita la intención antes de iniciar un run pagado."""
        with self._connection() as conn, conn.cursor() as cur:
            quote = {**quote, "fase": fase}
            cur.execute(
                "INSERT INTO radar_v1.actores_validacion_costos "
                "(actor_id, corrida_numero, estado, tarifa_consultada, costo_estimado_clp, resultado_contrato, motivo) "
                "VALUES (%s, %s, 'pendiente', %s::jsonb, %s, %s::jsonb, %s) RETURNING validacion_costo_id::text",
                (actor_id, attempt, _json(quote), estimated_clp,
                 _json({"fase": fase, "override_usuario_aprobado": False}), "run pendiente"),
            )
            return cur.fetchone()[0]

    def finish_validation(self, validation_id: str, *, state: str, actual_clp: float | None,
                           run_id: str | None, contract: dict, reason: str | None = None) -> None:
        """Cierra una auditoría conservando el detalle de contrato en JSONB."""
        if state not in {"ejecutada", "fallida", "aprobada", "rechazada", "validacion_pendiente_presupuesto"}:
            raise ValueError(f"Estado de validación no permitido: {state}")
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE radar_v1.actores_validacion_costos SET estado = %s, costo_real_clp = %s, run_id = %s, "
                "resultado_contrato = %s::jsonb, motivo = %s, validado_en = CASE WHEN %s = 'aprobada' THEN now() ELSE NULL END "
                "WHERE validacion_costo_id = %s",
                (state, actual_clp, run_id, _json(contract), reason, state, validation_id),
            )
