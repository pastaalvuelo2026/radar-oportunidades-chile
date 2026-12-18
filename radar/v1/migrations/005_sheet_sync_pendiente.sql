BEGIN;

CREATE TABLE IF NOT EXISTS radar_v1.sheet_sync_pendiente (
  sync_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  investigacion_id uuid NOT NULL REFERENCES radar_v1.investigaciones(investigacion_id),
  snapshot_id uuid REFERENCES radar_v1.snapshots(snapshot_id),
  concepto_id uuid REFERENCES radar_v1.conceptos(concepto_id),
  spreadsheet_id text NOT NULL,
  payload jsonb NOT NULL,
  estado text NOT NULL DEFAULT 'pendiente' CHECK (estado IN ('pendiente','resuelta')),
  intentos integer NOT NULL DEFAULT 0 CHECK (intentos >= 0),
  ultimo_error text,
  razon text,
  creado_en timestamptz NOT NULL DEFAULT now(),
  actualizado_en timestamptz NOT NULL DEFAULT now(),
  resuelto_en timestamptz
);
CREATE INDEX IF NOT EXISTS sheet_sync_pendiente_estado_idx
  ON radar_v1.sheet_sync_pendiente (estado, creado_en);
CREATE UNIQUE INDEX IF NOT EXISTS sheet_sync_pendiente_abierta_investigacion_idx
  ON radar_v1.sheet_sync_pendiente (investigacion_id)
  WHERE estado = 'pendiente';
COMMENT ON TABLE radar_v1.sheet_sync_pendiente IS
  'Cola durable para reintentar publicación a Google Sheets sin repetir actores.';

COMMIT;
