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
            cur.execute(
                "UPDATE radar_v1.ejecuciones_v1 SET apify_response = %s::jsonb, resultados_obtenidos = %s, "
                "advertencia_plan = %s, limite_plan_detectado = %s WHERE idempotency_key = %s RETURNING ejecucion_id",
                (_json(response), obtained, response.get("advertencia_plan"),
                 response.get("limite_plan_detectado"), key),
            )
            if cur.fetchone() is None:
                raise PersistenceError("No existe reserva para registrar respuesta Apify")

    def recent_actor_result_counts(self, actor_id: str, *, limit: int = 5) -> list[dict[str, int]]:
        """Historial breve para distinguir límites repetidos de una corrida aislada."""
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT resultados_solicitados, resultados_obtenidos FROM radar_v1.ejecuciones_v1 "
                "WHERE actor_id=%s AND resultados_solicitados IS NOT NULL "
                "AND resultados_obtenidos IS NOT NULL ORDER BY coalesce(finalizada_en,iniciada_en,creada_en) DESC LIMIT %s",
                (actor_id, int(limit)),
            )
            return [{"requested": int(row[0]), "obtained": int(row[1])} for row in cur.fetchall()]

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
            "SELECT snapshot_id::text, investigacion_id::text, concepto_id::text, parametros_hash, input_hash, "
            "metodo_muestreo, tipo, estado, fecha_captura, ventana_inicio, ventana_fin FROM radar_v1.snapshots "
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
                "SELECT coalesce((SELECT sum(costo_real_clp) FROM radar_v1.actores_validacion_costos "
                "WHERE coalesce(validado_en,creado_en) >= date_trunc('month',now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'), 0), "
                "coalesce((SELECT sum(costo_real_clp) FROM radar_v1.ejecuciones_v1 "
                "WHERE coalesce(finalizada_en,iniciada_en,creada_en) >= date_trunc('month',now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'), 0)"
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
                "SELECT coalesce((SELECT sum(costo_real_clp) FROM radar_v1.actores_validacion_costos WHERE actor_id = %s AND date_trunc('month',coalesce(validado_en,creado_en))=date_trunc('month',now())), 0) + "
                "coalesce((SELECT sum(costo_real_clp) FROM radar_v1.ejecuciones_v1 WHERE actor_id = %s AND date_trunc('month',coalesce(finalizada_en,iniciada_en,creada_en))=date_trunc('month',now())), 0)",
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
                           run_id: str | None, contract: dict, reason: str | None = None,
                           actual_usd: float | None = None, fx: float | None = None) -> None:
        """Cierra una auditoría conservando el detalle de contrato en JSONB."""
        if state not in {"ejecutada", "fallida", "aprobada", "rechazada", "validacion_pendiente_presupuesto"}:
            raise ValueError(f"Estado de validación no permitido: {state}")
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE radar_v1.actores_validacion_costos SET estado = %s, costo_real_clp = %s, costo_real_usd = %s, "
                "tipo_cambio_usd_clp = %s, fx_aproximado = false, run_id = %s, "
                "resultado_contrato = %s::jsonb, motivo = %s, validado_en = CASE WHEN %s = 'aprobada' THEN now() ELSE NULL END "
                "WHERE validacion_costo_id = %s",
                (state, actual_clp, actual_usd, fx, run_id, _json(contract), reason, state, validation_id),
            )

    def reserve_budget(self, *, actor_id: str, concept_id: str, estimate_usd: float,
                       fx: float, execution_id: str | None = None,
                       global_cap_usd: float = 100.0, concept_cap_clp: float = 3000.0,
                       actor_cap_clp: float = 1500.0, sweep_cap_clp: float = 3000.0) -> dict:
        """Atomically reserve budget under one advisory transaction lock.

        Overrides are deliberately not accepted here: actor overrides cannot
        raise the global or concept caps. Only an explicit user-approved cap
        update may change those values.
        """
        if estimate_usd < 0 or fx <= 0:
            raise ValueError("Reserva requiere costo no negativo y FX positivo")
        estimate_clp = estimate_usd * fx
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtext('radar_v1.budget'))")
            cur.execute("UPDATE radar_v1.reservas_presupuesto SET estado='liberada_sin_cargo', motivo_liberacion='creada_no_lanzada_expirada' WHERE estado='creada' AND expira_en < now() AND lanzada_en IS NULL")
            cur.execute("SELECT count(*) FROM radar_v1.reservas_presupuesto WHERE estado='pendiente_conciliacion'")
            unresolved = int(cur.fetchone()[0])
            if unresolved > 3:
                return {"created": False, "razon": "reservas_pendientes_conciliacion", "pendientes": unresolved}
            cur.execute("SELECT count(*) FROM radar_v1.ejecuciones_v1 WHERE estado='ok' AND costo_real_usd IS NULL")
            if int(cur.fetchone()[0]) > 5:
                return {"created": False, "razon": "ejecuciones_sin_costo_final_requieren_conciliacion"}
            cur.execute("SELECT coalesce(sum(costo_real_usd),0) FROM radar_v1.ejecuciones_v1 WHERE date_trunc('month',coalesce(finalizada_en,iniciada_en,creada_en))=date_trunc('month',now())")
            spend_exec = float(cur.fetchone()[0] or 0)
            cur.execute("SELECT coalesce(sum(costo_real_usd),0) FROM radar_v1.actores_validacion_costos WHERE date_trunc('month',coalesce(validado_en,creado_en))=date_trunc('month',now())")
            spend_validation = float(cur.fetchone()[0] or 0)
            cur.execute("SELECT coalesce(sum(monto_estimado_usd),0) FROM radar_v1.reservas_presupuesto WHERE estado IN ('creada','en_curso','pendiente_conciliacion')")
            reserved = float(cur.fetchone()[0] or 0)
            if spend_exec + spend_validation + reserved + estimate_usd > global_cap_usd:
                return {"created": False, "razon": "tope_global_mensual_alcanzado"}
            cur.execute("SELECT coalesce(sum(e.costo_real_clp),0) FROM radar_v1.ejecuciones_v1 e JOIN radar_v1.snapshots s USING(snapshot_id) WHERE s.concepto_id=%s AND date_trunc('month',coalesce(e.finalizada_en,e.iniciada_en,e.creada_en))=date_trunc('month',now())", (concept_id,))
            concept_spend = float(cur.fetchone()[0] or 0)
            cur.execute("SELECT coalesce(sum(monto_estimado_usd),0)*%s FROM radar_v1.reservas_presupuesto WHERE concepto_id=%s AND estado IN ('creada','en_curso','pendiente_conciliacion')", (fx, concept_id))
            concept_spend += float(cur.fetchone()[0] or 0)
            if concept_spend + estimate_clp > concept_cap_clp:
                return {"created": False, "razon": "tope_investigacion_alcanzado"}
            cur.execute("SELECT coalesce(sum(costo_real_clp),0) FROM radar_v1.ejecuciones_v1 WHERE actor_id=%s AND date_trunc('month',coalesce(finalizada_en,iniciada_en,creada_en))=date_trunc('month',now())", (actor_id,))
            actor_spend = float(cur.fetchone()[0] or 0)
            cur.execute("SELECT coalesce(sum(costo_real_clp),0) FROM radar_v1.actores_validacion_costos WHERE actor_id=%s AND date_trunc('month',coalesce(validado_en,creado_en))=date_trunc('month',now())", (actor_id,))
            actor_spend += float(cur.fetchone()[0] or 0)
            cur.execute("SELECT coalesce(sum(monto_estimado_usd),0)*%s FROM radar_v1.reservas_presupuesto WHERE actor_id=%s AND estado IN ('creada','en_curso','pendiente_conciliacion')", (fx, actor_id))
            actor_spend += float(cur.fetchone()[0] or 0)
            if estimate_clp > min(sweep_cap_clp, actor_cap_clp) or actor_spend + estimate_clp > actor_cap_clp:
                return {"created": False, "razon": "tope_actor_o_barrida_alcanzado"}
            cur.execute("INSERT INTO radar_v1.reservas_presupuesto (ejecucion_id,concepto_id,actor_id,monto_estimado_usd,estado,tipo_cambio_usd_clp) VALUES (%s,%s,%s,%s,'creada',%s) RETURNING reserva_id::text", (execution_id, concept_id, actor_id, estimate_usd, fx))
            return {"created": True, "reserva_id": cur.fetchone()[0], "estimate_usd": estimate_usd,
                    "estimate_clp": round(estimate_clp, 2), "max_total_charge_usd": estimate_usd}

    def mark_reservation_launched(self, reservation_id: str, run_id: str | None = None) -> None:
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute("UPDATE radar_v1.reservas_presupuesto SET estado='en_curso', lanzada_en=now(), run_id=%s WHERE reserva_id=%s AND estado='creada'", (run_id, reservation_id))
            if cur.rowcount != 1:
                raise PersistenceError("Reserva inexistente o no disponible para lanzar")

    def release_unlaunched_reservation(self, reservation_id: str) -> None:
        """Release only a reservation that has not been launched."""
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute("UPDATE radar_v1.reservas_presupuesto SET estado='liberada_sin_cargo', motivo_liberacion='run_no_lanzado', conciliada_en=now() WHERE reserva_id=%s AND estado='creada' AND lanzada_en IS NULL", (reservation_id,))

    def mark_reservation_unresolved(self, reservation_id: str, *, run_id: str | None = None) -> None:
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute("UPDATE radar_v1.reservas_presupuesto SET estado='pendiente_conciliacion', run_id=coalesce(%s,run_id) WHERE reserva_id=%s AND estado IN ('en_curso','pendiente_conciliacion')", (run_id, reservation_id))

    def reconcile_reservation(self, reservation_id: str, *, actual_usd: float | None,
                              fx: float, run_id: str | None = None,
                              no_charge_confirmed: bool = False) -> None:
        if actual_usd is None and not no_charge_confirmed:
            self.mark_reservation_unresolved(reservation_id)
            return
        with self._connection() as conn, conn.cursor() as cur:
            if no_charge_confirmed:
                cur.execute("UPDATE radar_v1.reservas_presupuesto SET estado='liberada_sin_cargo', motivo_liberacion='sin_cargo_confirmado', conciliada_en=now() WHERE reserva_id=%s", (reservation_id,))
            else:
                cur.execute("UPDATE radar_v1.reservas_presupuesto SET estado='conciliada', costo_real_usd=%s, tipo_cambio_usd_clp=%s, run_id=coalesce(%s,run_id), conciliada_en=now() WHERE reserva_id=%s RETURNING ejecucion_id", (actual_usd, fx, run_id, reservation_id))
                row = cur.fetchone()
                if row and row[0] is not None:
                    cur.execute("UPDATE radar_v1.ejecuciones_v1 SET costo_real_usd=%s, tipo_cambio_usd_clp=%s, costo_real_clp=round(%s*%s,2), fx_aproximado=false, run_id=coalesce(%s,run_id), finalizada_en=now() WHERE ejecucion_id=%s", (actual_usd, fx, actual_usd, fx, run_id, row[0]))

    def record_pending_enrichment(self, *, investigation_id: str, concept_id: str,
                                  entity_key: str, kind: str, reason: str) -> None:
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute("INSERT INTO radar_v1.enriquecimiento_pendiente (investigacion_id,concepto_id,entidad_clave_compuesta,tipo_enriquecimiento,razon) VALUES (%s,%s,%s,%s,%s) ON CONFLICT (investigacion_id,concepto_id,entidad_clave_compuesta,tipo_enriquecimiento) WHERE resuelto_en IS NULL DO NOTHING", (investigation_id, concept_id, entity_key, kind, reason))

    def puede_reutilizar(self, *, concept_id: str, source: str, entity_key: str,
                         country: str, scope: str, parametros_hash: str,
                         since, metric: str | None = None) -> dict | None:
        """Find one observation satisfying identity, method, scope and freshness."""
        sql = ("SELECT o.observacion_id::text, o.snapshot_id::text, o.investigacion_id::text, "
               "o.concepto_id::text, o.fuente, o.pais, o.entidad_clave_compuesta, o.metrica, o.alcance, "
               "o.actor_id, o.actor_version, o.run_id, o.url, o.valor_original, o.valor_normalizado, "
               "o.unidad, o.periodo_inicio, o.periodo_fin, o.capturado_en, s.parametros_hash "
               "FROM radar_v1.observaciones o JOIN radar_v1.snapshots s USING(snapshot_id) "
               "WHERE o.concepto_id=%s AND o.fuente=%s AND o.entidad_clave_compuesta=%s AND o.pais=%s "
               "AND o.alcance=%s AND s.parametros_hash=%s AND o.capturado_en >= %s")
        params: list[Any] = [concept_id, source, entity_key, country, scope, parametros_hash, since]
        if metric:
            sql += " AND o.metrica=%s"
            params.append(metric)
        sql += " ORDER BY o.capturado_en DESC LIMIT 1"
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(sql, tuple(params))
            row = cur.fetchone()
            return dict(zip([c.name for c in cur.description], row)) if row else None

    def puede_reutilizar_snapshot(self, *, concept_id: str, parametros_hash: str,
                                  since, windows_days: dict[str, int]) -> dict | None:
        """Reuse a whole snapshot only when all its observations remain fresh.

        Identity dimensions (concept, source, country, composite entity, scope)
        stay attached to each observation; the method hash must match exactly.
        Per-metric windows are enforced in SQL, so stale reviews cannot hitch a
        ride on a fresh price observation.
        """
        listing_days = int(windows_days.get("listing_estructura", 7))
        price_days = int(windows_days.get("precio_stock", 1))
        reviews_days = int(windows_days.get("reviews", 30))
        social_days = int(windows_days.get("tiktok_video", 7))
        trends_days = int(windows_days.get("google_trends_serie", 7))
        ads_days = int(windows_days.get("meta_ads_estado", 3))
        sql = ("SELECT s.snapshot_id::text,s.investigacion_id::text,s.concepto_id::text,s.parametros_hash,s.input_hash,"
               "s.metodo_muestreo,s.tipo,s.estado,s.fecha_captura,s.ventana_inicio,s.ventana_fin "
               "FROM radar_v1.snapshots s WHERE s.concepto_id=%s AND s.parametros_hash=%s "
               "AND s.fecha_captura >= %s AND s.estado IN ('ok','parcial') "
               "AND EXISTS (SELECT 1 FROM radar_v1.observaciones o WHERE o.snapshot_id=s.snapshot_id) "
               "AND NOT EXISTS (SELECT 1 FROM radar_v1.observaciones o WHERE o.snapshot_id=s.snapshot_id AND "
               "o.capturado_en < now() - make_interval(days => CASE "
               "WHEN o.metrica IN ('precio','stock') THEN %s "
               "WHEN o.metrica LIKE 'reviews%%' THEN %s "
               "WHEN o.fuente='tiktok_organico' THEN %s WHEN o.fuente='google_trends' THEN %s "
               "WHEN o.fuente='meta_ads' THEN %s ELSE %s END)) "
               "ORDER BY s.fecha_captura DESC LIMIT 1")
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(sql, (concept_id, parametros_hash, since, price_days, reviews_days,
                              social_days, trends_days, ads_days, listing_days))
            row = cur.fetchone()
            return dict(zip([c.name for c in cur.description], row)) if row else None

    def reuse_snapshot(self, *, origin_snapshot_id: str, investigation_id: str,
                       concept_id: str, snapshot: dict, actor_rates: dict[str, float] | None = None) -> dict:
        """Create a new snapshot and provenance-only observations referencing originals."""
        actor_rates = actor_rates or {}
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute("INSERT INTO radar_v1.snapshots (investigacion_id,concepto_id,parametros_hash,input_hash,metodo_muestreo,tipo,estado,fecha_captura,ventana_inicio,ventana_fin,nota_limitacion) VALUES (%s,%s,%s,%s,%s,%s,'ok',%s,%s,%s,'reutilizado desde snapshot reciente') RETURNING snapshot_id::text", (investigation_id, concept_id, snapshot["parametros_hash"], snapshot.get("input_hash"), snapshot["metodo_muestreo"], snapshot.get("tipo", "validacion"), snapshot.get("fecha_captura"), snapshot.get("ventana_inicio"), snapshot.get("ventana_fin")))
            new_snapshot = cur.fetchone()[0]
            cur.execute("SELECT observacion_id::text, investigacion_id::text, concepto_id::text, fuente,pais,site_context,entidad_tipo,entidad_id_local,entidad_clave_compuesta,metrica,valor_original,valor_normalizado,unidad,periodo_inicio,periodo_fin,alcance,alcance_senal,confianza_vinculo,confianza_senal,geografia_ventas,actor_id,actor_version,run_id,url,capturado_en FROM radar_v1.observaciones WHERE snapshot_id=%s ORDER BY actor_id, observacion_id", (origin_snapshot_id,))
            cols = [c.name for c in cur.description]
            rows = [dict(zip(cols, row)) for row in cur.fetchall()]
            by_actor: dict[str, list[dict]] = {}
            for row in rows:
                actor = row["actor_id"]
                by_actor.setdefault(actor, []).append(row)
                cur.execute("INSERT INTO radar_v1.observaciones (investigacion_id,concepto_id,snapshot_id,fuente,pais,site_context,entidad_tipo,entidad_id_local,entidad_clave_compuesta,metrica,valor_original,valor_normalizado,unidad,periodo_inicio,periodo_fin,alcance,alcance_senal,confianza_vinculo,confianza_senal,geografia_ventas,actor_id,actor_version,run_id,url,capturado_en,reutilizado,observacion_origen_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,true,%s)", (investigation_id,concept_id,new_snapshot,row["fuente"],row["pais"],row["site_context"],row["entidad_tipo"],row["entidad_id_local"],row["entidad_clave_compuesta"],row["metrica"],row["valor_original"],_json(row["valor_normalizado"]) if row["valor_normalizado"] is not None else None,row["unidad"],row["periodo_inicio"],row["periodo_fin"],row["alcance"],row["alcance_senal"],row["confianza_vinculo"],row["confianza_senal"],row["geografia_ventas"],row["actor_id"],row["actor_version"],row["run_id"],row["url"],row["capturado_en"],row["observacion_id"]))
            for actor, observations in by_actor.items():
                cur.execute("INSERT INTO radar_v1.decisiones_reutilizacion (investigacion_id,concepto_id,actor_evitado,entidad_tipo,snapshot_origen_id,observaciones_reutilizadas,costo_evitado_estimado_usd,razon) VALUES (%s,%s,%s,'snapshot',%s,%s,%s,'snapshot_reciente')", (investigation_id,concept_id,actor,origin_snapshot_id,len(observations),actor_rates.get(actor),))
            return {"snapshot_id": new_snapshot, "observaciones": len(rows), "actores": len(by_actor)}

    def budget_dashboard_data(self, *, month_start, month_end) -> dict:
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT * FROM radar_v1.v_presupuesto_mensual_actual WHERE mes >= %s AND mes < %s", (month_start, month_end))
            monthly = [dict(zip([c.name for c in cur.description], row)) for row in cur.fetchall()]
            cur.execute("SELECT * FROM radar_v1.v_presupuesto_mensual_por_concepto WHERE mes >= %s AND mes < %s", (month_start, month_end))
            concepts = [dict(zip([c.name for c in cur.description], row)) for row in cur.fetchall()]
            cur.execute("SELECT * FROM radar_v1.v_tasa_reutilizacion_mensual WHERE mes >= %s AND mes < %s", (month_start, month_end))
            reuse = [dict(zip([c.name for c in cur.description], row)) for row in cur.fetchall()]
            cur.execute("SELECT * FROM radar_v1.v_reservas_pendientes")
            pending = dict(zip([c.name for c in cur.description], cur.fetchone()))
            cur.execute("SELECT count(*) FROM radar_v1.ejecuciones_v1 WHERE estado='ok' AND costo_real_usd IS NULL")
            no_cost = int(cur.fetchone()[0])
            cur.execute("SELECT actor_id,sum(costo_real_usd) AS gasto_usd,count(*) AS ejecuciones FROM (SELECT actor_id,costo_real_usd,coalesce(finalizada_en,iniciada_en,creada_en) AS fecha FROM radar_v1.ejecuciones_v1 UNION ALL SELECT actor_id,costo_real_usd,coalesce(validado_en,creado_en) FROM radar_v1.actores_validacion_costos) x WHERE fecha >= %s AND fecha < %s GROUP BY actor_id", (month_start, month_end))
            actors = [dict(zip([c.name for c in cur.description], row)) for row in cur.fetchall()]
            cur.execute("SELECT coalesce(sum(costo_real_usd),0) FROM (SELECT costo_real_usd,fx_aproximado,coalesce(finalizada_en,iniciada_en,creada_en) AS fecha FROM radar_v1.ejecuciones_v1 UNION ALL SELECT costo_real_usd,fx_aproximado,coalesce(validado_en,creado_en) FROM radar_v1.actores_validacion_costos) x WHERE costo_real_usd IS NOT NULL AND fx_aproximado AND fecha >= %s AND fecha < %s", (month_start, month_end))
            backfill = float(cur.fetchone()[0] or 0)
            cur.execute("SELECT decision_id::text,actor_id,valor_nuevo AS monto_clp,motivo,creada_en FROM radar_v1.presupuesto_decisiones WHERE tipo='override_puntual' AND creada_en >= %s AND creada_en < %s ORDER BY creada_en", (month_start, month_end))
            overrides = [dict(zip([c.name for c in cur.description], row)) for row in cur.fetchall()]
            return {"monthly": monthly, "concepts": concepts, "reuse": reuse, "pending": pending,
                    "no_cost": no_cost, "actors": actors, "backfill_usd": backfill, "overrides_usd": overrides}
