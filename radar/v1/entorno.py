"""Configuración local y comprobaciones de solo lectura. Ejecutar con -m radar.v1.entorno."""
from __future__ import annotations

import argparse
import getpass
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.request
from urllib.parse import urlsplit

from .sheet_writer import GoogleSheetsWriter, PRODUCTION_SHEET_ID

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / ".secrets" / "radar.json"
NEON_HOST = "ep-late-heart-av78j491.c-11.us-east-1.aws.neon.tech"
GOOGLE_EMAIL = "radar-sheets-writer@importalofacil.iam.gserviceaccount.com"


def validate_google(path: Path):
    try:
        credentials = json.loads(path.read_text(encoding="utf-8"))
        if (credentials.get("type") != "service_account"
                or credentials.get("client_email") != GOOGLE_EMAIL
                or not credentials.get("private_key")):
            raise ValueError()
    except (OSError, ValueError, AttributeError):
        raise ValueError("El JSON no corresponde a la cuenta de servicio esperada") from None


def setup():
    if CONFIG.exists():
        raise SystemExit("Ya existe .secrets/radar.json. Consérvalo o renómbralo antes de configurar.")
    print("Introduce los secretos únicamente en esta terminal. La entrada queda oculta.")
    database = getpass.getpass("DATABASE_URL de Neon main: ").strip()
    token = getpass.getpass("APIFY_TOKEN: ").strip()
    google_path = input("Ruta absoluta al JSON de la cuenta de servicio Google: ").strip().strip('"')
    if not database or not token or not Path(google_path).is_file():
        raise SystemExit("Faltan datos o el archivo Google no existe. No se guardó nada.")
    try:
        validate_google(Path(google_path))
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    CONFIG.parent.mkdir(exist_ok=True)
    with CONFIG.open("x", encoding="utf-8") as file:
        json.dump({"DATABASE_URL": database, "APIFY_TOKEN": token,
                   "GOOGLE_APPLICATION_CREDENTIALS": str(Path(google_path).resolve()),
                   "RADAR_V1_SHEET_ID": PRODUCTION_SHEET_ID}, file)
    print("Configuración guardada en .secrets/radar.json, excluido de Git.")


def load_environment():
    if CONFIG.exists():
        values = json.loads(CONFIG.read_text(encoding="utf-8"))
        for key, value in values.items():
            os.environ.setdefault(key, str(value))


def check():
    def neon():
        import psycopg
        url = os.environ["DATABASE_URL"]
        host = urlsplit(url).hostname or ""
        if host.replace("-pooler.", ".") != NEON_HOST:
            raise ValueError("Endpoint distinto de main")
        with psycopg.connect(url, connect_timeout=15) as conn:
            with conn.cursor() as cur:
                cur.execute("SET TRANSACTION READ ONLY")
                cur.execute("SELECT current_database()")
                if cur.fetchone()[0] != "neondb":
                    raise ValueError("Base distinta")

    def apify():
        req = urllib.request.Request("https://api.apify.com/v2/users/me",
            headers={"Authorization": "Bearer " + os.environ["APIFY_TOKEN"]})
        with urllib.request.urlopen(req, timeout=20) as response:
            if response.status != 200:
                raise ValueError("Respuesta inesperada")

    def google():
        if os.getenv("GOOGLE_APPLICATION_CREDENTIALS") and not os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON"):
            validate_google(Path(os.environ["GOOGLE_APPLICATION_CREDENTIALS"]))
        writer = GoogleSheetsWriter()
        if writer.credentials.get("client_email") != GOOGLE_EMAIL:
            raise ValueError("Cuenta de servicio distinta")
        writer.read("'v1 · Conceptos'!A1")

    ok = True
    for name, action in [("Neon main", neon), ("Apify", apify), ("Google Sheets lectura", google)]:
        try:
            action()
            print(name + ": OK")
        except Exception as exc:
            ok = False
            print(name + ": pendiente o error (" + type(exc).__name__ + ")")
    return ok


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["setup", "check", "run"])
    parser.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.command == "setup":
        setup()
        return
    load_environment()
    if args.command == "check":
        sys.exit(0 if check() else 1)
    if not args.args:
        parser.error("Indica los argumentos de Python después de run")
    sys.exit(subprocess.call([sys.executable, *args.args], cwd=ROOT))


if __name__ == "__main__":
    main()
