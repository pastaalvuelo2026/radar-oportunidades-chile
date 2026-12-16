from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path


SCHEMA_VERSION = 1


def db_path() -> Path:
    return Path(os.environ.get("RADAR_DB_PATH", "data/radar.sqlite3")).expanduser()


def connect(path: Path | None = None) -> sqlite3.Connection:
    target = path or db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def initialize(conn: sqlite3.Connection) -> None:
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS schema_meta (version INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS products (
      producto_id TEXT PRIMARY KEY, familia_id TEXT, created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL, nombre TEXT NOT NULL, variante TEXT,
      categoria TEXT, subcategoria TEXT, origen TEXT, precio_ref_clp REAL,
      puntos REAL, max_evaluable REAL, cobertura REAL, confianza TEXT,
      estado TEXT NOT NULL DEFAULT 'Pendiente de validación', motivo TEXT,
      alertas_json TEXT NOT NULL DEFAULT '[]', proxima_accion TEXT, revisar_en TEXT
    );
    CREATE TABLE IF NOT EXISTS evidences (
      evidencia_id TEXT PRIMARY KEY, producto_id TEXT NOT NULL REFERENCES products(producto_id),
      ejecucion_id TEXT, fecha TEXT NOT NULL, fuente TEXT NOT NULL, pais TEXT,
      tipo TEXT, dato_original TEXT, valor_normalizado REAL, unidad TEXT,
      periodo TEXT, muestra INTEGER, url TEXT, observaciones TEXT
    );
    CREATE TABLE IF NOT EXISTS observations (
      observacion_id TEXT PRIMARY KEY, producto_id TEXT NOT NULL REFERENCES products(producto_id),
      publicacion_id TEXT, fecha TEXT NOT NULL, plataforma TEXT NOT NULL, vendedor TEXT,
      precio REAL, moneda TEXT, ranking TEXT, texto_ventas TEXT, resenas INTEGER,
      calificacion REAL, envio TEXT, disponibilidad TEXT, url TEXT, parametros_json TEXT
    );
    CREATE TABLE IF NOT EXISTS runs (
      ejecucion_id TEXT PRIMARY KEY, modo TEXT NOT NULL, alcance TEXT NOT NULL,
      started_at TEXT NOT NULL, ended_at TEXT, sources_expected_json TEXT NOT NULL,
      sources_completed_json TEXT NOT NULL DEFAULT '[]', estado TEXT NOT NULL,
      sync_status TEXT NOT NULL DEFAULT 'pendiente', counts_json TEXT NOT NULL DEFAULT '{}',
      errors_json TEXT NOT NULL DEFAULT '[]', estimated_cost REAL, reported_cost REAL,
      methodology_version TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS pending_tasks (
      tarea_id TEXT PRIMARY KEY, ejecucion_id TEXT NOT NULL REFERENCES runs(ejecucion_id),
      producto_id TEXT, operacion TEXT NOT NULL, fuente TEXT NOT NULL,
      parametros_json TEXT NOT NULL, estado TEXT NOT NULL, intentos INTEGER NOT NULL DEFAULT 0,
      referencia_externa TEXT, motivo TEXT, accion_necesaria TEXT, suggested_at TEXT,
      created_at TEXT NOT NULL, updated_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS ix_tasks_status ON pending_tasks(estado, fuente);
    CREATE INDEX IF NOT EXISTS ix_evidence_product_date ON evidences(producto_id, fecha);
    CREATE INDEX IF NOT EXISTS ix_obs_product_date ON observations(producto_id, fecha);
    """)
    row = conn.execute("SELECT version FROM schema_meta LIMIT 1").fetchone()
    if row is None:
        conn.execute("INSERT INTO schema_meta(version) VALUES (?)", (SCHEMA_VERSION,))
    elif row["version"] > SCHEMA_VERSION:
        raise RuntimeError("La base fue creada por una versión más nueva del Radar.")
    conn.commit()


def json_dump(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)
