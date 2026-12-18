"""Google Sheets REST writer for Radar v1, using env-held service account JSON."""
from __future__ import annotations
import base64, json, os, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path
from typing import Any

SHEET_ID_ENV = "RADAR_V1_SHEET_ID"
PRODUCTION_SHEET_ID = "18TfNanxf77xFSZjkZAVdZpy3WhEU76gmxPw_0no8_JE"
PILOT_SHEET_ID = "1EQTvKZA6LcUWFQzkV00Tdnd_LNL8ZSHSCgNxuiieM1Y"

class SheetSyncError(RuntimeError): pass

def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")

class GoogleSheetsWriter:
    def __init__(self, spreadsheet_id: str | None = None, *, service_account_json: str | None = None,
                 timeout: float = 30, sleep=time.sleep, opener=urllib.request.urlopen):
        raw = service_account_json or os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON")
        if not raw and os.getenv("GOOGLE_APPLICATION_CREDENTIALS"):
            try: raw = Path(os.environ["GOOGLE_APPLICATION_CREDENTIALS"]).read_text(encoding="utf-8")
            except OSError as exc: raise SheetSyncError("No se pudo leer la credencial de Google") from exc
        if not raw: raise SheetSyncError("Falta la credencial de Google")
        try: self.credentials = json.loads(raw)
        except (TypeError, json.JSONDecodeError) as exc: raise SheetSyncError("GOOGLE_SERVICE_ACCOUNT_JSON no contiene JSON válido") from exc
        self.sheet_id = spreadsheet_id or os.getenv(SHEET_ID_ENV)
        if not self.sheet_id: raise SheetSyncError(f"Falta {SHEET_ID_ENV}")
        self.timeout, self.sleep, self.opener = timeout, sleep, opener

    def _request(self, url: str, *, body: dict | None = None, token: str | None = None) -> dict:
        headers={"Content-Type":"application/json"}
        if token: headers["Authorization"]="Bearer "+token
        req=urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, headers=headers, method="POST" if body is not None else "GET")
        with self.opener(req, timeout=self.timeout) as response: return json.loads(response.read() or b"{}")

    def _token(self) -> str:
        now=int(time.time()); aud=self.credentials.get("token_uri","https://oauth2.googleapis.com/token")
        header=_b64(json.dumps({"alg":"RS256","typ":"JWT"},separators=(",",":")).encode())
        claims={"iss":self.credentials["client_email"],"scope":"https://www.googleapis.com/auth/spreadsheets","aud":aud,"iat":now,"exp":now+3500}
        payload=_b64(json.dumps(claims,separators=(",",":")).encode()); message=f"{header}.{payload}"
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding
        from cryptography.hazmat.primitives.serialization import load_pem_private_key
        signature=load_pem_private_key(self.credentials["private_key"].encode(),password=None).sign(message.encode(),padding.PKCS1v15(),hashes.SHA256())
        assertion=message+"."+_b64(signature)
        req=urllib.request.Request(aud,data=urllib.parse.urlencode({"grant_type":"urn:ietf:params:oauth:grant-type:jwt-bearer","assertion":assertion}).encode(),headers={"Content-Type":"application/x-www-form-urlencoded"})
        with self.opener(req,timeout=self.timeout) as response: return json.loads(response.read())["access_token"]

    def read(self, range_a1: str) -> list[list[Any]]:
        token=self._token()
        encoded=urllib.parse.quote(range_a1, safe="!")
        url=f"https://sheets.googleapis.com/v4/spreadsheets/{self.sheet_id}/values/{encoded}"
        return self._request(url,token=token).get("values",[])

    def write_batch(self, data: list[dict]) -> None:
        if self.sheet_id == PILOT_SHEET_ID:
            raise SheetSyncError("La hoja del piloto está bloqueada")
        if self.sheet_id == PRODUCTION_SHEET_ID:
            if os.getenv("RADAR_V1_ALLOW_PRODUCTION_WRITE") != "YES":
                raise SheetSyncError("Escritura de producción sin autorización")
        elif self.sheet_id != os.getenv("RADAR_V1_STAGING_SHEET_ID"):
            raise SheetSyncError("La hoja de staging debe indicarse explícitamente")
        token=self._token(); url=f"https://sheets.googleapis.com/v4/spreadsheets/{self.sheet_id}/values:batchUpdate"
        for attempt, delay in enumerate((1,2,4), start=1):
            try: self._request(url,body={"valueInputOption":"RAW","data":data},token=token); return
            except urllib.error.HTTPError as exc:
                if exc.code not in (429,500,502,503,504) or attempt==3: raise SheetSyncError(f"Google Sheets HTTP {exc.code}") from exc
            except (TimeoutError, urllib.error.URLError) as exc:
                if attempt==3: raise SheetSyncError(f"Google Sheets timeout/conexión: {type(exc).__name__}") from exc
            self.sleep(delay)

    def upsert(self, tab: str, key_columns: list[str], rows: list[dict], *, headers: list[str],
               preserve: tuple[str, ...] = ()) -> int:
        if not rows: return 0
        quoted="'"+tab.replace("'","''")+"'"
        values=self.read(f"{quoted}!A:AZ")
        if not values or values[0][:len(headers)] != headers: raise SheetSyncError(f"Encabezados inesperados en {tab}")
        existing=values[1:] if values else []; positions={}
        indexes=[headers.index(k) for k in key_columns]
        for i,row in enumerate(existing,start=2):
            key=tuple(row[j] if j<len(row) else "" for j in indexes)
            if key in positions: raise SheetSyncError(f"Clave duplicada en {tab}")
            positions[key]=i
        seen=set()
        updates=[]; appends=[]
        for item in rows:
            vals=[item.get(h) if item.get(h) is not None else "—" for h in headers]
            key=tuple(vals[j] for j in indexes); rownum=positions.get(key)
            if any(item.get(k) is None for k in key_columns) or key in seen:
                raise SheetSyncError(f"Clave inválida o duplicada en {tab}")
            seen.add(key)
            if rownum:
                for j,h in enumerate(headers, 1):
                    if h not in preserve:
                        updates.append({"range":f"{quoted}!{_column(j)}{rownum}","values":[[vals[j-1]]]})
            else: appends.append(vals)
        batch=list(updates)
        if appends:
            start=len(existing)+2
            batch.append({"range":f"{quoted}!A{start}:{_column(len(headers))}{start+len(appends)-1}","values":appends})
        self.write_batch(batch); return len(rows)

def _column(n: int) -> str:
    out=""
    while n: n,rem=divmod(n-1,26); out=chr(65+rem)+out
    return out
