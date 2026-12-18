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
ENV_FILE = ROOT / ".env"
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
    if ENV_FILE.exists() or CONFIG.exists():
        raise SystemExit("Ya existe .env o .secrets/radar.json. Consérvalo antes de configurar.")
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
    values = {"DATABASE_URL": database, "APIFY_TOKEN": token,
              "GOOGLE_APPLICATION_CREDENTIALS": str(Path(google_path).resolve()),
              "RADAR_V1_SHEET_ID": PRODUCTION_SHEET_ID}
    with ENV_FILE.open("x", encoding="utf-8") as file:
        for key, value in values.items():
            file.write(f"{key}={json.dumps(value, ensure_ascii=False)}\n")
    print("Configuración guardada en .env, excluido de Git.")


def read_env_file(path: Path) -> dict[str, str]:
    """Lee asignaciones simples y valores entre comillas, sin ejecutar código."""
    values = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if not sep or not key.isidentifier():
            raise ValueError("Asignación inválida en .env")
        if value.startswith('"'):
            try:
                value = json.loads(value)
            except ValueError:
                raise ValueError("Comillas inválidas en .env") from None
            if not isinstance(value, str):
                raise ValueError("Valor inválido en .env")
        elif value.startswith("'"):
            if len(value) < 2 or not value.endswith("'"):
                raise ValueError("Comillas inválidas en .env")
            value = value[1:-1]
        values[key] = value
    return values


def migrate_config():
    """Copia la configuración anterior sin modificarla ni mostrar sus valores."""
    if not CONFIG.is_file() or ENV_FILE.exists():
        raise SystemExit("Se requiere .secrets/radar.json y que .env no exista.")
    values = json.loads(CONFIG.read_text(encoding="utf-8"))
    if not isinstance(values, dict) or not all(
        isinstance(key, str) and key.isidentifier() and isinstance(value, str)
        for key, value in values.items()
    ):
        raise SystemExit("La configuración anterior tiene un formato inválido.")
    with ENV_FILE.open("x", encoding="utf-8") as file:
        for key, value in values.items():
            file.write(f"{key}={json.dumps(value, ensure_ascii=False)}\n")
    print("Configuración copiada a .env. Se conserva el archivo anterior.")


def load_environment():
    if ENV_FILE.exists():
        values = read_env_file(ENV_FILE)
        for key, value in values.items():
            os.environ.setdefault(key, value)
    elif CONFIG.exists():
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
    parser.add_argument("command", choices=["setup", "migrate", "check", "run"])
    parser.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.command == "setup":
        setup()
        return
    if args.command == "migrate":
        migrate_config()
        return
    load_environment()
    if args.command == "check":
        sys.exit(0 if check() else 1)
    if not args.args:
        parser.error("Indica los argumentos de Python después de run")
    sys.exit(subprocess.call([sys.executable, *args.args], cwd=ROOT))


if __name__ == "__main__":
    main()
