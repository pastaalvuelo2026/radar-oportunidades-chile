"""Publicación optativa de resultados persistidos y reintentos sin ejecutar actores."""
from __future__ import annotations

import json
from .presentacion import build_concept_row, build_publication_rows, build_barrida_rows
from .sheet_writer import GoogleSheetsWriter


class SheetSync:
    def __init__(self, repository, writer: GoogleSheetsWriter, *, max_attempts: int = 5):
        self.repository = repository
        self.writer = writer
        self.max_attempts = max_attempts

    def publish_result(self, result: dict, listings_by_platform: dict) -> dict:
        """Encola el resultado ya guardado en Neon. Nunca vuelve a ejecutar la búsqueda."""
        concept, snapshot = result["concepto"], result["snapshot"]
        investigation = result["investigacion"]
        cid, sid = str(concept["concepto_id"]), str(snapshot["snapshot_id"])
        assessment = (result.get("evaluacion_muestra_por_plataforma") or {}).get("mercadolibre_cl") or {}
        sample = assessment.get("muestra") or {}
        listings = listings_by_platform.get("mercadolibre_cl", [])
        publications = build_publication_rows(listings, concept_id=cid, snapshot_id=sid,
                                               canonical_concept=concept["nombre_canonico"])
        summary = build_concept_row(concept=concept, snapshot=snapshot, investigation=investigation,
            decision=result.get("decision") or {}, sample=sample, recency={}, review_counts={},
            score={}, automatic_relevant=sum(bool(p["relevante_automatico"]) for p in publications),
            manually_relevant=None, next_action=None)
        summary["N_relevantes_manual_nota"] = None
        history = build_barrida_rows([dict(investigation, snapshot_id=sid,
            fecha_captura=snapshot.get("fecha_captura"), snapshot_estado=snapshot.get("estado"))],
            concept_name=concept["nombre_canonico"], concept_id=cid,
            snapshot_decisions={sid: result.get("decision") or {}})
        payload = [
            {"tab": "v1 · Conceptos", "keys": ["concepto_id"], "rows": [summary],
             "preserve": ["N_relevantes_manual", "N_relevantes_manual_nota", "proxima_accion"]},
            {"tab": "v1 · Publicaciones", "keys": ["snapshot_id", "item_id"], "rows": publications},
            {"tab": "v1 · Mis barridas", "keys": ["investigacion_id"], "rows": history},
        ]
        try:
            sync_id = self.enqueue(str(investigation["investigacion_id"]), sid, cid, payload)
        except Exception as exc:
            return {"estado": "error_encolado", "error": type(exc).__name__, "snapshot_id": sid}
        return self.retry_one(sync_id)

    def enqueue(self, investigation_id: str, snapshot_id: str, concept_id: str, payload: list) -> str:
        with self.repository._connection() as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO radar_v1.sheet_sync_pendiente "
                "(investigacion_id,snapshot_id,concepto_id,spreadsheet_id,payload) "
                "VALUES (%s,%s,%s,%s,%s::jsonb) "
                "ON CONFLICT (investigacion_id) WHERE estado='pendiente' "
                "DO UPDATE SET actualizado_en=now(), snapshot_id=EXCLUDED.snapshot_id, "
                "concepto_id=EXCLUDED.concepto_id, payload=EXCLUDED.payload, intentos=0, ultimo_error=NULL "
                "WHERE radar_v1.sheet_sync_pendiente.spreadsheet_id=EXCLUDED.spreadsheet_id RETURNING sync_id::text",
                (investigation_id, snapshot_id, concept_id, self.writer.sheet_id,
                 json.dumps(payload, ensure_ascii=False, default=str)))
            row = cur.fetchone()
            if row is None:
                raise ValueError("La investigación ya tiene una sincronización para otro destino")
            return row[0]

    def retry_one(self, sync_id: str) -> dict:
        # El bloqueo evita dos publicaciones simultáneas del mismo trabajo.
        with self.repository._connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT payload,spreadsheet_id,intentos FROM radar_v1.sheet_sync_pendiente "
                        "WHERE sync_id=%s AND estado='pendiente' FOR UPDATE SKIP LOCKED", (sync_id,))
            row = cur.fetchone()
            if not row:
                return {"estado": "no_disponible", "sync_id": sync_id}
            payload, destination, attempts = row
            if destination != self.writer.sheet_id:
                return {"estado": "destino_distinto", "sync_id": sync_id}
            if attempts >= self.max_attempts:
                return {"estado": "intentos_agotados", "sync_id": sync_id}
            try:
                for part in payload:
                    rows = part["rows"]
                    if rows:
                        quoted = "'" + part["tab"].replace("'", "''") + "'"
                        sheet_values = self.writer.read(f"{quoted}!A1:AZ1")
                        sheet_headers = sheet_values[0] if sheet_values else []
                        row_headers = set(rows[0])
                        headers = sheet_headers[:len(row_headers)]
                        if len(headers) != len(row_headers) or set(headers) != row_headers:
                            raise ValueError("Encabezados incompatibles")
                        if any(set(row) != row_headers for row in rows):
                            raise ValueError("Filas con columnas diferentes")
                        self.writer.upsert(part["tab"], part["keys"], rows,
                            headers=headers, preserve=tuple(part.get("preserve", ())))
            except Exception as exc:
                # Los mensajes de proveedores pueden contener URLs o datos sensibles.
                cur.execute("UPDATE radar_v1.sheet_sync_pendiente SET intentos=intentos+1, "
                            "ultimo_error=%s, actualizado_en=now() WHERE sync_id=%s",
                            (type(exc).__name__, sync_id))
                return {"estado": "pendiente", "sync_id": sync_id, "error": type(exc).__name__}
            cur.execute("UPDATE radar_v1.sheet_sync_pendiente SET estado='resuelta', intentos=intentos+1, "
                        "ultimo_error=NULL, actualizado_en=now(), resuelto_en=now() WHERE sync_id=%s", (sync_id,))
            return {"estado": "resuelta", "sync_id": sync_id}

    def retry_pending(self, *, limit: int = 20) -> list[dict]:
        with self.repository._connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT sync_id::text FROM radar_v1.sheet_sync_pendiente "
                        "WHERE estado='pendiente' AND spreadsheet_id=%s AND intentos<%s "
                        "ORDER BY creado_en LIMIT %s", (self.writer.sheet_id, self.max_attempts, limit))
            ids = [row[0] for row in cur.fetchall()]
        return [self.retry_one(sync_id) for sync_id in ids]
