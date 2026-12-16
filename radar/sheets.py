"""Small Google Sheets REST client using a service-account JSON key.

Credentials are read from GOOGLE_APPLICATION_CREDENTIALS and never persisted
in the Radar database or logs. Writes use a single process lock and stable IDs.
"""
from __future__ import annotations

import base64
import fcntl
import json
import os
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.serialization import load_pem_private_key


SCOPE = "https://www.googleapis.com/auth/spreadsheets"
TABLES = {
    "products": ("Productos", "producto_id", ["producto_id","familia_id","created_at","updated_at","nombre","variante","categoria","subcategoria","origen","precio_ref_clp","puntos","max_evaluable","cobertura","confianza","estado","motivo","alertas_json","proxima_accion","revisar_en"]),
    "evidences": ("Evidencias", "evidencia_id", ["evidencia_id","producto_id","ejecucion_id","fecha","fuente","pais","tipo","dato_original","valor_normalizado","unidad","periodo","muestra","url","observaciones"]),
    "observations": ("Observaciones", "observacion_id", ["observacion_id","producto_id","publicacion_id","fecha","plataforma","vendedor","precio","moneda","ranking","texto_ventas","resenas","calificacion","envio","disponibilidad","url","parametros_json"]),
    "runs": ("Ejecuciones", "ejecucion_id", ["ejecucion_id","modo","alcance","started_at","ended_at","sources_expected_json","sources_completed_json","estado","sync_status","counts_json","errors_json","estimated_cost","reported_cost","methodology_version"]),
    "pending_tasks": ("Tareas pendientes", "tarea_id", ["tarea_id","ejecucion_id","producto_id","operacion","fuente","parametros_json","estado","intentos","referencia_externa","motivo","accion_necesaria","suggested_at"]),
}


def _b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode().rstrip("=")


class SheetsClient:
    def __init__(self, sheet_id: str):
        credential_path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
        if not credential_path:
            raise RuntimeError("Falta GOOGLE_APPLICATION_CREDENTIALS con una clave de cuenta de servicio que tenga acceso de editor a la hoja.")
        self.credentials = json.loads(Path(credential_path).read_text(encoding="utf-8"))
        self.sheet_id = sheet_id
        self.token = self._access_token()

    def _access_token(self) -> str:
        now = int(time.time())
        header = _b64(json.dumps({"alg":"RS256","typ":"JWT"},separators=(",",":")).encode())
        claims = {"iss":self.credentials["client_email"],"scope":SCOPE,"aud":self.credentials.get("token_uri","https://oauth2.googleapis.com/token"),"iat":now,"exp":now+3500}
        payload = _b64(json.dumps(claims,separators=(",",":")).encode())
        message = f"{header}.{payload}".encode()
        key = load_pem_private_key(self.credentials["private_key"].encode(),password=None)
        signature = key.sign(message,padding.PKCS1v15(),hashes.SHA256())
        assertion = f"{header}.{payload}.{_b64(signature)}"
        body = urllib.parse.urlencode({"grant_type":"urn:ietf:params:oauth:grant-type:jwt-bearer","assertion":assertion}).encode()
        data = self._request(self.credentials.get("token_uri","https://oauth2.googleapis.com/token"),body=body,headers={"Content-Type":"application/x-www-form-urlencoded"},auth=False)
        return data["access_token"]

    def _request(self, url: str, body: bytes | None = None, headers: dict | None = None, auth: bool = True) -> dict:
        request_headers = dict(headers or {})
        if auth: request_headers["Authorization"] = f"Bearer {self.token}"
        request = urllib.request.Request(url,data=body,headers=request_headers,method="POST" if body is not None else "GET")
        try:
            with urllib.request.urlopen(request,timeout=30) as response:
                return json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8","replace")[:500]
            raise RuntimeError(f"Google API respondió HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"No se pudo conectar con Google API: {exc.reason}") from exc

    def values(self, range_a1: str) -> list[list]:
        encoded = urllib.parse.quote(range_a1,safe="!")
        url = f"https://sheets.googleapis.com/v4/spreadsheets/{self.sheet_id}/values/{encoded}?valueRenderOption=UNFORMATTED_VALUE"
        return self._request(url).get("values",[])

    def update(self, ranges: list[dict]) -> None:
        url = f"https://sheets.googleapis.com/v4/spreadsheets/{self.sheet_id}/values:batchUpdate"
        body = json.dumps({"valueInputOption":"RAW","data":ranges}).encode()
        self._request(url,body,{"Content-Type":"application/json"})

    def append(self, range_a1: str, values: list) -> None:
        encoded = urllib.parse.quote(range_a1,safe="!")
        url = f"https://sheets.googleapis.com/v4/spreadsheets/{self.sheet_id}/values/{encoded}:append?valueInputOption=RAW&insertDataOption=INSERT_ROWS"
        self._request(url,json.dumps({"values":[values]}).encode(),{"Content-Type":"application/json"})


def _col(n: int) -> str:
    result = ""
    while n:
        n, rem = divmod(n-1,26)
        result = chr(65+rem)+result
    return result


SHEET_NAMES = {
    "max_evaluable":"maximo_evaluable",
    "created_at":"fecha_creacion", "updated_at":"fecha_actualizacion",
    "precio_ref_clp":"precio_referencia_clp", "alertas_json":"alertas",
    "revisar_en":"fecha_revision", "started_at":"fecha_inicio", "ended_at":"fecha_fin",
    "sources_expected_json":"fuentes_previstas", "sources_completed_json":"fuentes_completadas",
    "sync_status":"estado_sincronizacion", "counts_json":"conteos", "errors_json":"errores",
    "estimated_cost":"costo_estimado", "reported_cost":"costo_informado",
    "methodology_version":"version_metodologia", "suggested_at":"fecha_sugerida",
}


def _synchronize(conn: sqlite3.Connection, sheet_id: str) -> dict:
    """Append new records by ID and stop on conflicts with existing sheet rows."""
    client = SheetsClient(sheet_id)
    counts: dict[str,int] = {}
    for table,(tab,key,columns) in TABLES.items():
        headers = client.values(f"'{tab}'!A1:{_col(len(columns))}1")
        names = dict(SHEET_NAMES, parametros_json="parametros_consulta" if table=="observations" else "parametros")
        if table=="runs":
            names["estado"]="estado_investigacion"
        localized=[names.get(field,field) for field in columns]
        if not headers or headers[0][:len(columns)] not in (columns,localized):
            raise RuntimeError(f"Los encabezados de {tab} no coinciden con los campos esperados. No se escribió esa pestaña.")
        rows = conn.execute(f"SELECT {','.join(columns)} FROM {table} ORDER BY rowid").fetchall()
        existing = client.values(f"'{tab}'!A2:{_col(len(columns))}")
        rows_by_id = {str(r[0]): r for r in existing if r and r[0] not in (None,"")}
        appends=[]
        for row in rows:
            values=[]
            for value in tuple(row):
                values.append(value if value is not None else "")
            if table=="runs":
                values[columns.index("sync_status")]="confirmado"
            previous = rows_by_id.get(str(values[0]))
            if previous is not None:
                padded = (previous + [""] * len(columns))[:len(columns)]
                if padded != values:
                    raise RuntimeError(f"La fila {values[0]} de {tab} contiene cambios. Se conserva y queda pendiente de revisión.")
            else:
                appends.append(values)
        for values in appends: client.append(f"'{tab}'!A:{_col(len(columns))}",values)
        counts[tab]=len(rows)
    stamp=datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    conn.execute("UPDATE runs SET sync_status='confirmado' WHERE sync_status!='confirmado'")
    conn.commit()
    return {"rows":counts,"confirmed_at":stamp}


def synchronize(conn: sqlite3.Connection, sheet_id: str) -> dict:
    lock_name = "radar-sheets-" + "".join(c for c in sheet_id if c.isalnum()) + ".lock"
    lock_path = Path(os.environ.get("TMPDIR", "/tmp")) / lock_name
    with lock_path.open("w") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        return _synchronize(conn, sheet_id)
