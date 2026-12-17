-- Presupuesto renovable, reservas, reutilización y métricas auditables de Radar v1.
-- Reversible únicamente con backup; no modifica el schema radar del piloto.
BEGIN;

-- 1. Columnas antes de crear vistas que las consumen.
ALTER TABLE radar_v1.observaciones
  ADD COLUMN IF NOT EXISTS reutilizado boolean NOT NULL DEFAULT false,
  ADD COLUMN IF NOT EXISTS observacion_origen_id uuid
    REFERENCES radar_v1.observaciones(observacion_id);
CREATE INDEX IF NOT EXISTS observaciones_origen_idx
  ON radar_v1.observaciones (observacion_origen_id)
  WHERE observacion_origen_id IS NOT NULL;

ALTER TABLE radar_v1.ejecuciones_v1
  ADD COLUMN IF NOT EXISTS costo_real_usd numeric(14,4),
  ADD COLUMN IF NOT EXISTS tipo_cambio_usd_clp numeric(10,2),
  ADD COLUMN IF NOT EXISTS fx_aproximado boolean NOT NULL DEFAULT false;

ALTER TABLE radar_v1.actores_validacion_costos
  ADD COLUMN IF NOT EXISTS costo_real_usd numeric(14,4),
  ADD COLUMN IF NOT EXISTS tipo_cambio_usd_clp numeric(10,2),
  ADD COLUMN IF NOT EXISTS fx_aproximado boolean NOT NULL DEFAULT false;

-- 2. Decisiones de presupuesto explícitas, auditadas y atribuibles.
CREATE TABLE IF NOT EXISTS radar_v1.presupuesto_decisiones (
  decision_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tipo text NOT NULL CHECK (tipo IN ('override_puntual','ajuste_tope_investigacion','ajuste_tope_concepto','ajuste_global_mensual','pausa_investigacion','reactivar_investigacion','ampliacion_global')),
  alcance text NOT NULL CHECK (alcance IN ('global','investigacion','concepto','actor','barrida')),
  investigacion_id uuid REFERENCES radar_v1.investigaciones(investigacion_id),
  concepto_id uuid REFERENCES radar_v1.conceptos(concepto_id),
  actor_id text,
  valor_anterior numeric(14,2), valor_nuevo numeric(14,2), motivo text,
  autorizado_por text NOT NULL DEFAULT 'usuario_chat',
  vigencia_inicio timestamptz NOT NULL DEFAULT now(), vigencia_fin timestamptz,
  creada_en timestamptz NOT NULL DEFAULT now()
);

-- Idempotencia por entidad para no duplicar objetivos pendientes.
CREATE TABLE IF NOT EXISTS radar_v1.enriquecimiento_pendiente (
  pendiente_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  investigacion_id uuid NOT NULL REFERENCES radar_v1.investigaciones(investigacion_id),
  concepto_id uuid NOT NULL REFERENCES radar_v1.conceptos(concepto_id),
  entidad_clave_compuesta text NOT NULL,
  tipo_enriquecimiento text NOT NULL CHECK (tipo_enriquecimiento IN ('resenas','detalle','tendencias','social','ads')),
  razon text NOT NULL CHECK (razon IN ('presupuesto_insuficiente','tope_investigacion_alcanzado','tope_global_mensual_alcanzado','lote_limite_hyperbach','actor_no_validado')),
  creado_en timestamptz NOT NULL DEFAULT now(), resuelto_en timestamptz
);
CREATE UNIQUE INDEX IF NOT EXISTS enriquecimiento_pendiente_unico_idx
  ON radar_v1.enriquecimiento_pendiente (investigacion_id, concepto_id, entidad_clave_compuesta, tipo_enriquecimiento)
  WHERE resuelto_en IS NULL;

-- Reservas: únicamente las que nunca llegaron a lanzarse pueden expirar solas.
CREATE TABLE IF NOT EXISTS radar_v1.reservas_presupuesto (
  reserva_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  ejecucion_id uuid REFERENCES radar_v1.ejecuciones_v1(ejecucion_id),
  concepto_id uuid REFERENCES radar_v1.conceptos(concepto_id), actor_id text,
  monto_estimado_usd numeric(14,4) NOT NULL CHECK (monto_estimado_usd >= 0),
  costo_real_usd numeric(14,4), tipo_cambio_usd_clp numeric(10,2),
  estado text NOT NULL DEFAULT 'creada' CHECK (estado IN ('creada','en_curso','conciliada','pendiente_conciliacion','liberada_sin_cargo')),
  run_id text, creada_en timestamptz NOT NULL DEFAULT now(), lanzada_en timestamptz,
  expira_en timestamptz NOT NULL DEFAULT now() + interval '30 minutes', conciliada_en timestamptz,
  motivo_liberacion text,
  creada_por_investigacion_id uuid REFERENCES radar_v1.investigaciones(investigacion_id)
);
CREATE INDEX IF NOT EXISTS reservas_presupuesto_estado_idx ON radar_v1.reservas_presupuesto (estado, creada_en DESC);
CREATE INDEX IF NOT EXISTS reservas_presupuesto_concepto_idx ON radar_v1.reservas_presupuesto (concepto_id, estado);
CREATE INDEX IF NOT EXISTS reservas_presupuesto_ejecucion_idx ON radar_v1.reservas_presupuesto (ejecucion_id);

-- Una fila por llamada a actor evitada, no una por observación.
CREATE TABLE IF NOT EXISTS radar_v1.decisiones_reutilizacion (
  decision_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  investigacion_id uuid NOT NULL REFERENCES radar_v1.investigaciones(investigacion_id),
  concepto_id uuid NOT NULL REFERENCES radar_v1.conceptos(concepto_id), actor_evitado text NOT NULL,
  entidad_tipo text NOT NULL, entidad_clave_compuesta text, metrica text,
  snapshot_origen_id uuid NOT NULL REFERENCES radar_v1.snapshots(snapshot_id),
  observaciones_reutilizadas integer NOT NULL DEFAULT 0,
  costo_evitado_estimado_usd numeric(14,4),
  razon text NOT NULL CHECK (razon IN ('ventana_reutilizacion','cache_completo','enriquecimiento_previo','concepto_ya_validado','snapshot_reciente')),
  decidida_en timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS decisiones_reutilizacion_mes_idx ON radar_v1.decisiones_reutilizacion (decidida_en DESC);

-- 3. Backfill de costos antiguos; FX es aproximado, no se presenta como real.
UPDATE radar_v1.ejecuciones_v1
SET costo_real_usd=round(costo_real_clp/900.0,4), tipo_cambio_usd_clp=900.0, fx_aproximado=true
WHERE costo_real_clp IS NOT NULL AND costo_real_usd IS NULL;
UPDATE radar_v1.actores_validacion_costos
SET costo_real_usd=round(costo_real_clp/900.0,4), tipo_cambio_usd_clp=900.0, fx_aproximado=true
WHERE costo_real_clp IS NOT NULL AND costo_real_usd IS NULL;

-- 4. Vistas: ejecución y validación forman el gasto; conceptos se imputan por snapshot.
CREATE OR REPLACE VIEW radar_v1.v_presupuesto_mensual_actual AS
WITH gastos AS (
  SELECT date_trunc('month', COALESCE(finalizada_en,iniciada_en,creada_en) AT TIME ZONE 'UTC') AS mes,
         costo_real_usd, fx_aproximado, 'ejecucion'::text AS tipo
  FROM radar_v1.ejecuciones_v1
  UNION ALL
  SELECT date_trunc('month', COALESCE(validado_en,creado_en) AT TIME ZONE 'UTC'),
         costo_real_usd, fx_aproximado, 'validacion'::text
  FROM radar_v1.actores_validacion_costos
)
SELECT mes, sum(costo_real_usd) AS gasto_usd,
       sum(costo_real_usd) FILTER (WHERE fx_aproximado) AS gasto_aproximado_usd,
       sum(costo_real_usd) FILTER (WHERE NOT fx_aproximado) AS gasto_real_usd,
       count(*) FILTER (WHERE costo_real_usd IS NULL) AS costos_desconocidos,
       count(*) FILTER (WHERE tipo='ejecucion') AS ejecuciones,
       count(*) FILTER (WHERE tipo='validacion') AS validaciones
FROM gastos GROUP BY mes;

CREATE OR REPLACE VIEW radar_v1.v_presupuesto_mensual_por_concepto AS
SELECT date_trunc('month', COALESCE(e.finalizada_en,e.iniciada_en,e.creada_en) AT TIME ZONE 'UTC') AS mes,
       s.concepto_id, c.nombre_canonico, sum(e.costo_real_usd) AS gasto_usd,
       sum(e.costo_real_clp) AS gasto_clp, count(*) AS ejecuciones,
       count(*) FILTER (WHERE e.costo_real_usd IS NULL) AS costos_desconocidos
FROM radar_v1.ejecuciones_v1 e
JOIN radar_v1.snapshots s ON s.snapshot_id=e.snapshot_id
JOIN radar_v1.conceptos c ON c.concepto_id=s.concepto_id
GROUP BY 1,2,3;

CREATE OR REPLACE VIEW radar_v1.v_tasa_reutilizacion_mensual AS
WITH d AS (
  SELECT date_trunc('month',decidida_en AT TIME ZONE 'UTC') AS mes, count(*) AS llamadas_evitadas,
         sum(costo_evitado_estimado_usd) AS costo_evitado_estimado_usd
  FROM radar_v1.decisiones_reutilizacion GROUP BY 1
), e AS (
  SELECT date_trunc('month',COALESCE(finalizada_en,iniciada_en,creada_en) AT TIME ZONE 'UTC') AS mes,
         count(*) FILTER (WHERE run_id IS NOT NULL) AS ejecuciones_actor
  FROM radar_v1.ejecuciones_v1 GROUP BY 1
), f AS (
  SELECT date_trunc('month',capturado_en AT TIME ZONE 'UTC') AS mes,
         count(*) FILTER (WHERE reutilizado) AS filas_reutilizadas, count(*) AS filas_totales
  FROM radar_v1.observaciones GROUP BY 1
), meses AS (
  SELECT mes FROM d UNION SELECT mes FROM e UNION SELECT mes FROM f
)
SELECT m.mes, coalesce(d.llamadas_evitadas,0) AS llamadas_evitadas,
       coalesce(e.ejecuciones_actor,0) AS ejecuciones_actor,
       round(coalesce(d.llamadas_evitadas,0)::numeric / nullif(coalesce(d.llamadas_evitadas,0)+coalesce(e.ejecuciones_actor,0),0)*100,2) AS porcentaje_llamadas_evitadas,
       coalesce(f.filas_reutilizadas,0) AS filas_reutilizadas, coalesce(f.filas_totales,0) AS filas_totales,
       round(coalesce(f.filas_reutilizadas,0)::numeric/nullif(f.filas_totales,0)*100,2) AS porcentaje_filas_reutilizadas,
       d.costo_evitado_estimado_usd AS costo_evitado_estimado_usd
FROM meses m LEFT JOIN d USING (mes) LEFT JOIN e USING (mes) LEFT JOIN f USING (mes);

CREATE OR REPLACE VIEW radar_v1.v_reservas_pendientes AS
SELECT count(*) AS total_pendientes,
       sum(monto_estimado_usd) FILTER (WHERE estado='pendiente_conciliacion') AS usd_retenido_pendiente,
       sum(monto_estimado_usd) FILTER (WHERE estado='en_curso') AS usd_retenido_en_curso,
       count(*) FILTER (WHERE estado='pendiente_conciliacion') AS pendientes_conciliacion,
       count(*) FILTER (WHERE estado='en_curso') AS en_curso
FROM radar_v1.reservas_presupuesto WHERE estado IN ('en_curso','pendiente_conciliacion');

COMMENT ON TABLE radar_v1.presupuesto_decisiones IS 'Decisiones de presupuesto autorizadas expresamente por el usuario.';
COMMENT ON TABLE radar_v1.enriquecimiento_pendiente IS 'Objetivos pendientes de enriquecimiento por presupuesto o gate.';
COMMENT ON TABLE radar_v1.reservas_presupuesto IS 'Reservas atómicas. Runs lanzados no se liberan sin conciliación.';
COMMENT ON TABLE radar_v1.decisiones_reutilizacion IS 'Una fila por llamada a actor evitada; costo evitado es estimado.';
COMMENT ON COLUMN radar_v1.observaciones.observacion_origen_id IS 'Observación fuente reutilizada en otro snapshot.';
COMMENT ON COLUMN radar_v1.ejecuciones_v1.fx_aproximado IS 'True para backfill CLP/USD aproximado, no para cargos reales.';
COMMENT ON COLUMN radar_v1.actores_validacion_costos.fx_aproximado IS 'True para backfill CLP/USD aproximado, no para cargos reales.';

COMMIT;
