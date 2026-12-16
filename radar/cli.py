from __future__ import annotations

import argparse
import csv
import json
import os
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .db import connect, db_path, initialize, json_dump


def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def load_json(name: str) -> dict:
    with Path(name).open(encoding="utf-8") as f:
        return json.load(f)


def do_init(_args: argparse.Namespace) -> None:
    conn = connect()
    initialize(conn)
    print(f"Base lista: {db_path().resolve()}")
    conn.close()


def do_connectors(_args: argparse.Namespace) -> None:
    states = load_json("connectors.json")
    for name, item in states.items():
        suffix = f" — {item['note']}" if item.get("note") else ""
        print(f"{name}: {item['status']}{suffix}")
    token = os.environ.get("APIFY_TOKEN")
    if not token:
        print("apify: no configurado — falta APIFY_TOKEN en el entorno")
    else:
        request = urllib.request.Request("https://api.apify.com/v2/users/me", headers={"Authorization": "Bearer " + token})
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                data = json.load(response).get("data", {})
            print(f"apify: autenticación confirmada — usuario {data.get('username', 'desconocido')}")
        except urllib.error.HTTPError as exc:
            print(f"apify: error de acceso HTTP {exc.code}")
        except (urllib.error.URLError, TimeoutError, ValueError):
            print("apify: temporalmente no disponible o respuesta inválida")
    print("Comprobación de configuración y acceso; no se iniciaron extracciones.")


def do_explore(args: argparse.Namespace) -> None:
    cfg = load_json("config.json")
    run_id = str(uuid.uuid4())
    stamp = now()
    sources = args.source or cfg["sources"]
    conn = connect()
    initialize(conn)
    with conn:
        conn.execute("""INSERT INTO runs(ejecucion_id, modo, alcance, started_at,
          sources_expected_json, estado, methodology_version)
          VALUES (?, 'nicho', ?, ?, ?, 'parcial', ?)""",
          (run_id, args.niche, stamp, json_dump(sources), cfg["methodology_version"]))
        for source in sources:
            task_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{run_id}:{source}:discover"))
            conn.execute("""INSERT INTO pending_tasks(tarea_id, ejecucion_id, operacion,
              fuente, parametros_json, estado, motivo, accion_necesaria, created_at, updated_at)
              VALUES (?, ?, 'descubrimiento', ?, ?, 'pendiente', ?, ?, ?, ?)""",
              (task_id, run_id, source,
               json_dump({"nicho": args.niche, "limit": min(args.limit, cfg["limits"]["discovery_products"])}),
               "Conector no configurado o extracción desactivada", "Configurar y validar el conector antes de extraer", stamp, stamp))
    conn.close()
    print(f"Ejecución {run_id}: registrada como parcial; alcance: {args.niche}")
    print(f"Productos por barrido: hasta {min(args.limit, cfg['limits']['discovery_products'])}; presupuesto CLP: {cfg['limits']['budget_clp']}")
    print("No se consultaron sitios ni se generaron cargos. Tareas guardadas como pendientes.")


def do_resume(args: argparse.Namespace) -> None:
    conn = connect()
    initialize(conn)
    run = conn.execute("SELECT * FROM runs WHERE ejecucion_id=?", (args.run_id,)).fetchone()
    if not run:
        raise SystemExit(f"No se encontró la ejecución {args.run_id}")
    tasks = conn.execute("SELECT fuente, operacion, estado, motivo FROM pending_tasks WHERE ejecucion_id=? ORDER BY fuente", (args.run_id,)).fetchall()
    print(f"{run['ejecucion_id']} | {run['modo']} | {run['estado']} | sync: {run['sync_status']} | {run['alcance']}")
    print(f"Fuentes previstas: {', '.join(json.loads(run['sources_expected_json']))}")
    for task in tasks:
        print(f"- {task['fuente']} / {task['operacion']}: {task['estado']} — {task['motivo'] or 'sin detalle'}")
    print(f"Tareas abiertas: {sum(t['estado'] != 'completada' for t in tasks)}")
    conn.close()


def do_compare(_args: argparse.Namespace) -> None:
    conn = connect()
    initialize(conn)
    rows = conn.execute("SELECT producto_id,nombre,variante,precio_ref_clp,puntos,max_evaluable,cobertura,confianza,estado FROM products ORDER BY puntos DESC").fetchall()
    if not rows:
        print("Aún no hay productos con evidencia guardada.")
    for row in rows:
        print(" | ".join(str(v if v is not None else "no sé") for v in row))
    conn.close()


def do_sync(_args: argparse.Namespace) -> None:
    conn = connect()
    initialize(conn)
    cfg = load_json("config.json")
    sheet_id = cfg.get("google_sheet_id")
    if not sheet_id:
        print("Sincronización pendiente: falta google_sheet_id en config.json.")
        conn.close()
        return
    if not os.environ.get("GOOGLE_APPLICATION_CREDENTIALS"):
        print("Sincronización pendiente: configura GOOGLE_APPLICATION_CREDENTIALS con una cuenta de servicio con acceso de editor a la hoja.")
        conn.close()
        return
    try:
        from .sheets import synchronize
        result = synchronize(conn, sheet_id)
        print(f"Sincronización confirmada para {sheet_id}: {json.dumps(result['rows'], ensure_ascii=False)}")
    except Exception as exc:
        print(f"Error de sincronización; los datos locales se conservaron: {exc}")
    conn.close()


def do_export(args: argparse.Namespace) -> None:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    conn = connect()
    initialize(conn)
    for table, filename in (("products", "productos.csv"), ("evidences", "evidencias.csv"), ("observations", "observaciones.csv"), ("runs", "ejecuciones.csv"), ("pending_tasks", "tareas_pendientes.csv")):
        rows = conn.execute(f"SELECT * FROM {table}").fetchall()
        cols = [d[1] for d in conn.execute(f"PRAGMA table_info({table})").fetchall()]
        with (out / filename).open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(cols)
            writer.writerows([tuple(row) for row in rows])
    conn.close()
    print(f"Exportación completa: {out.resolve()}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="radar", description="Radar local de oportunidades comerciales para Chile")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, help_text, fn in [
        ("init", "Inicializar la base SQLite", do_init),
        ("connectors", "Mostrar conectores configurados sin extraer datos", do_connectors),
        ("compare", "Comparar productos almacenados", do_compare),
        ("sync", "Sincronizar tablas locales con Google Sheets por ID", do_sync),
        ("export", "Exportar tablas locales a CSV", do_export),
    ]:
        p = sub.add_parser(name, help=help_text)
        if name == "export":
            p.add_argument("--out", default="exportados")
        p.set_defaults(func=fn)
    p = sub.add_parser("explore", help="Registrar una exploración acotada sin ejecutar conectores no validados")
    p.add_argument("niche")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--source", action="append", help="Fuente; puede repetirse")
    p.set_defaults(func=do_explore)
    p = sub.add_parser("resume", help="Ver estado y tareas de una ejecución")
    p.add_argument("run_id")
    p.set_defaults(func=do_resume)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
