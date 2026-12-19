"""Adaptador SQL HTTPS para Neon. Cada consulta se ejecuta en el servidor."""
import contextlib
from datetime import datetime, date
from decimal import Decimal
import json
import re
import uuid
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from urllib.error import HTTPError


def parameter(value):
    if value is None:
        return None
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value)


def decode(value, oid):
    if value is None:
        return None
    if oid in (20, 21, 23, 26):
        return int(value)
    if oid == 1700:
        return Decimal(str(value))
    if oid in (700, 701):
        return float(value)
    if oid == 16:
        return value is True or value == "t" or value == "true"
    if oid == 2950:
        return uuid.UUID(str(value))
    if oid in (1114, 1184) and isinstance(value, str):
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    if oid in (114, 3802) and isinstance(value, str):
        return json.loads(value)
    return value


class Cursor:
    def __init__(self, result):
        fields = result.get("fields") or []
        self.rows = []
        for row in result.get("rows") or []:
            self.rows.append({f["name"]: decode(row.get(f["name"]) if isinstance(row, dict)
                               else row[i], f.get("dataTypeID")) for i, f in enumerate(fields)})

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows


class NeonHTTP:
    def __init__(self, dsn):
        host = urlsplit(dsn).hostname
        if not host or not host.endswith(".neon.tech"):
            raise ValueError("Se requiere un host Neon válido")
        self._dsn = dsn
        self._url = "https://" + host + "/sql"

    def _send(self, body, batch=False):
        headers = {"Content-Type": "application/json", "Neon-Connection-String": self._dsn,
                   "Neon-Raw-Text-Output": "true", "Neon-Array-Mode": "true"}
        if batch:
            headers["Neon-Batch-Isolation-Level"] = "ReadCommitted"
        req = Request(self._url, data=json.dumps(body).encode(), headers=headers)
        try:
            with urlopen(req, timeout=60) as response:
                return json.load(response)
        except HTTPError as exc:
            # El error SQL puede incluir valores de parámetros. No lo registramos.
            raise RuntimeError("Neon SQL HTTP " + str(exc.code)) from None

    @staticmethod
    def _query(sql, params):
        index = 0
        def replace(_):
            nonlocal index
            index += 1
            return "$" + str(index)
        statement = re.sub(r"%s", replace, sql)
        if index != len(params):
            raise ValueError("Cantidad de parámetros SQL incorrecta")
        return {"query": statement, "params": [parameter(v) for v in params]}

    def execute(self, sql, params=()):
        return Cursor(self._send(self._query(sql, params)))

    def batch(self, statements):
        result = self._send({"queries": [self._query(sql, params) for sql, params in statements]}, batch=True)
        return [Cursor(item) for item in result["results"]]

    def transaction(self):
        # Solo se usa para escrituras idempotentes. Las reservas usan batch atómico.
        return contextlib.nullcontext()

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
