-- Radar v1: schema aislado, aditivo y reversible.
-- Este archivo NO modifica objetos del schema `radar` del piloto.
-- PostgreSQL 13+ incluye gen_random_uuid() en core. Neon consultado: PG 18.7;
-- pgcrypto no está instalado, así que no se crea una extensión global.

CREATE SCHEMA IF NOT EXISTS radar_v1;

CREATE TABLE IF NOT EXISTS radar_v1.investigaciones (
    investigacion_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    consulta_original text NOT NULL,
    tipo_consulta text NOT NULL DEFAULT 'informativa'
        CHECK (tipo_consulta IN ('informativa', 'tracking', 'crecimiento', 'descubrimiento', 'shortlist', 'validacion')),
    estado text NOT NULL DEFAULT 'pendiente'
        CHECK (estado IN ('pendiente', 'en_curso', 'completa', 'parcial', 'fallida', 'detenida_presupuesto')),
    pais char(2) NOT NULL DEFAULT 'CL' CHECK (pais = upper(pais)),
    parametros_entrada jsonb NOT NULL DEFAULT '{}'::jsonb,
    input_hash text,
    iniciada_en timestamptz,
    finalizada_en timestamptz,
    creada_en timestamptz NOT NULL DEFAULT now(),
    actualizada_en timestamptz NOT NULL DEFAULT now()
);

COMMENT ON TABLE radar_v1.investigaciones IS 'Consulta del usuario; separa la pregunta original de los conceptos que resuelve.';
COMMENT ON COLUMN radar_v1.investigaciones.consulta_original IS 'Texto o URL exactos recibidos del usuario.';
COMMENT ON COLUMN radar_v1.investigaciones.parametros_entrada IS 'Parámetros de resolución y ejecución de esta investigación.';
COMMENT ON COLUMN radar_v1.investigaciones.input_hash IS 'Hash de la consulta y parámetros completos para idempotencia; no es el hash de comparabilidad entre conceptos.';

CREATE TABLE IF NOT EXISTS radar_v1.conceptos (
    concepto_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    pais char(2) NOT NULL DEFAULT 'CL' CHECK (pais = upper(pais)),
    nombre_canonico text NOT NULL,
    nombre_normalizado text NOT NULL,
    sinonimos_chilenos jsonb NOT NULL DEFAULT '[]'::jsonb
        CHECK (jsonb_typeof(sinonimos_chilenos) = 'array'),
    estado text NOT NULL DEFAULT 'pendiente_mapeo'
        CHECK (estado IN ('activo', 'pendiente_mapeo', 'archivado')),
    creado_en timestamptz NOT NULL DEFAULT now(),
    actualizado_en timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT conceptos_pais_nombre_normalizado_key UNIQUE (pais, nombre_normalizado)
);

COMMENT ON TABLE radar_v1.conceptos IS 'Conceptos o nichos canónicos; llave común entre fuentes, sin afirmar identidad cross-platform de SKU.';
COMMENT ON COLUMN radar_v1.conceptos.nombre_normalizado IS 'Forma normalizada utilizada para resolver coincidencias exactas y la restricción única por país.';
COMMENT ON COLUMN radar_v1.conceptos.sinonimos_chilenos IS 'Alias para resolver consultas; v1 no los ejecuta automáticamente como búsquedas adicionales.';

CREATE TABLE IF NOT EXISTS radar_v1.investigacion_conceptos (
    investigacion_id uuid NOT NULL REFERENCES radar_v1.investigaciones(investigacion_id) ON DELETE CASCADE,
    concepto_id uuid NOT NULL REFERENCES radar_v1.conceptos(concepto_id) ON DELETE RESTRICT,
    rol text NOT NULL DEFAULT 'detectado'
        CHECK (rol IN ('principal', 'candidato', 'shortlist', 'finalista', 'detectado')),
    confianza_vinculo numeric(4,3) NOT NULL DEFAULT 1.000
        CHECK (confianza_vinculo BETWEEN 0 AND 1),
    confirmacion_humana boolean NOT NULL DEFAULT false,
    nota text,
    creado_en timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (investigacion_id, concepto_id)
);

COMMENT ON TABLE radar_v1.investigacion_conceptos IS 'Relación N:M; una pregunta amplia puede resolver varios conceptos y distintas preguntas pueden reutilizar uno.';
COMMENT ON COLUMN radar_v1.investigacion_conceptos.confianza_vinculo IS 'Confianza de que la consulta o URL se resolvió al concepto; el default 1 aplica solo a coincidencia exacta o confirmada. En similitud parcial el código debe pasar un valor explícito menor que 1.';

CREATE TABLE IF NOT EXISTS radar_v1.snapshots (
    snapshot_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    investigacion_id uuid NOT NULL,
    concepto_id uuid NOT NULL,
    parametros_hash text NOT NULL,
    input_hash text,
    metodo_muestreo text NOT NULL,
    tipo text NOT NULL CHECK (tipo IN ('descubrimiento', 'shortlist', 'validacion', 'tracking')),
    estado text NOT NULL DEFAULT 'pendiente'
        CHECK (estado IN ('pendiente', 'ok', 'parcial', 'fallo', 'detenida_presupuesto')),
    fecha_captura timestamptz NOT NULL DEFAULT now(),
    ventana_inicio timestamptz,
    ventana_fin timestamptz,
    nota_limitacion text,
    creado_en timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT snapshots_investigacion_concepto_fk
        FOREIGN KEY (investigacion_id, concepto_id)
        REFERENCES radar_v1.investigacion_conceptos(investigacion_id, concepto_id) ON DELETE CASCADE,
    CONSTRAINT snapshots_id_investigacion_concepto_key UNIQUE (snapshot_id, investigacion_id, concepto_id),
    CONSTRAINT snapshots_ventana_check CHECK (
        ventana_inicio IS NULL OR ventana_fin IS NULL OR ventana_inicio <= ventana_fin
    )
);

COMMENT ON TABLE radar_v1.snapshots IS 'Captura batch fechada de un concepto; una captura inicial es línea base, no demuestra crecimiento.';
COMMENT ON COLUMN radar_v1.snapshots.parametros_hash IS 'Hash del método comparable; excluye el concepto y la consulta exacta.';
COMMENT ON COLUMN radar_v1.snapshots.input_hash IS 'Hash de entrada que conserva consulta y parámetros exactos para idempotencia.';
COMMENT ON COLUMN radar_v1.snapshots.metodo_muestreo IS 'Descripción/versionado del muestreo que debe coincidir para calcular deltas.';
COMMENT ON COLUMN radar_v1.snapshots.tipo IS 'Etapa de la barrida o seguimiento manual.';

CREATE TABLE IF NOT EXISTS radar_v1.ejecuciones_v1 (
    ejecucion_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    investigacion_id uuid NOT NULL REFERENCES radar_v1.investigaciones(investigacion_id) ON DELETE CASCADE,
    snapshot_id uuid REFERENCES radar_v1.snapshots(snapshot_id) ON DELETE SET NULL,
    actor_id text NOT NULL,
    actor_version text NOT NULL,
    parametros_hash text NOT NULL,
    idempotency_key text NOT NULL UNIQUE,
    run_id text,
    estado text NOT NULL DEFAULT 'pendiente'
        CHECK (estado IN ('pendiente', 'en_curso', 'ok', 'parcial', 'fallo', 'bloqueado', 'run_ambiguo_pendiente', 'detenida_presupuesto')),
    run_ambiguo_pendiente boolean NOT NULL DEFAULT false,
    tarifa_consultada jsonb,
    costo_estimado_clp numeric(14,2) CHECK (costo_estimado_clp IS NULL OR costo_estimado_clp >= 0),
    costo_real_clp numeric(14,2) CHECK (costo_real_clp IS NULL OR costo_real_clp >= 0),
    iniciada_en timestamptz,
    finalizada_en timestamptz,
    error_resumen text,
    creada_en timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ejecuciones_v1_ambiguo_estado_check CHECK (
        run_ambiguo_pendiente = (estado = 'run_ambiguo_pendiente')
    )
);

COMMENT ON TABLE radar_v1.ejecuciones_v1 IS 'Ejecuciones propias de v1; no extiende ni referencia radar.ejecuciones.';
COMMENT ON COLUMN radar_v1.ejecuciones_v1.idempotency_key IS 'Clave única actor + parámetros + ventana de ejecución para prevenir cargos duplicados.';
COMMENT ON COLUMN radar_v1.ejecuciones_v1.run_ambiguo_pendiente IS 'Marca runs duplicados/no conciliables; requiere revisión humana, no auto-selección.';
COMMENT ON COLUMN radar_v1.ejecuciones_v1.tarifa_consultada IS 'Instantánea de precio, moneda, proxy y tipo de cambio consultados antes de ejecutar.';

CREATE TABLE IF NOT EXISTS radar_v1.registros_raw (
    raw_record_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    snapshot_id uuid NOT NULL REFERENCES radar_v1.snapshots(snapshot_id) ON DELETE CASCADE,
    ejecucion_id uuid REFERENCES radar_v1.ejecuciones_v1(ejecucion_id) ON DELETE SET NULL,
    actor_id text NOT NULL,
    actor_version text NOT NULL,
    run_id text NOT NULL,
    dataset_item_id text,
    indice_registro integer,
    payload jsonb NOT NULL,
    url text,
    capturado_en timestamptz NOT NULL DEFAULT now(),
    creado_en timestamptz NOT NULL DEFAULT now()
);

COMMENT ON TABLE radar_v1.registros_raw IS 'Respuesta cruda de actores v1, separada de las tablas del piloto para preservar evidencia y reprocesarla.';
COMMENT ON COLUMN radar_v1.registros_raw.payload IS 'Objeto JSON original del dataset, sin normalización ni pérdida de campos.';
COMMENT ON COLUMN radar_v1.registros_raw.run_id IS 'ID del run del proveedor; se conserva como texto y no se asume universal.';

CREATE TABLE IF NOT EXISTS radar_v1.observaciones (
    observacion_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    investigacion_id uuid NOT NULL REFERENCES radar_v1.investigaciones(investigacion_id) ON DELETE CASCADE,
    concepto_id uuid NOT NULL REFERENCES radar_v1.conceptos(concepto_id) ON DELETE RESTRICT,
    snapshot_id uuid NOT NULL,
    raw_record_id uuid REFERENCES radar_v1.registros_raw(raw_record_id) ON DELETE SET NULL,
    fuente text NOT NULL CHECK (fuente IN ('mercadolibre_cl', 'falabella_cl', 'google_trends', 'tiktok_organico', 'tiktok_creative', 'meta_ads', 'google_search')),
    pais char(2) NOT NULL DEFAULT 'CL' CHECK (pais = upper(pais)),
    site_context text,
    entidad_tipo text NOT NULL CHECK (entidad_tipo IN ('publicacion', 'catalogo', 'vendedor', 'producto', 'categoria', 'nicho', 'video', 'anuncio')),
    entidad_id_local text,
    entidad_clave_compuesta text NOT NULL,
    metrica text NOT NULL,
    valor_original text,
    valor_normalizado jsonb,
    unidad text,
    periodo_inicio timestamptz,
    periodo_fin timestamptz,
    alcance text NOT NULL CHECK (alcance IN ('publicacion', 'catalogo', 'vendedor', 'producto', 'categoria', 'nicho')),
    alcance_senal text NOT NULL DEFAULT 'no_aplica'
        CHECK (alcance_senal IN ('producto', 'categoria', 'nicho', 'no_aplica')),
    confianza_vinculo numeric(4,3) NOT NULL CHECK (confianza_vinculo BETWEEN 0 AND 1),
    confianza_senal numeric(4,3) CHECK (confianza_senal IS NULL OR confianza_senal BETWEEN 0 AND 1),
    geografia_ventas text NOT NULL DEFAULT 'no_aplica'
        CHECK (geografia_ventas IN ('chile_confirmado', 'desconocida', 'global', 'multi_pais', 'no_aplica', 'otra')),
    actor_id text NOT NULL,
    actor_version text NOT NULL,
    run_id text NOT NULL,
    url text NOT NULL,
    capturado_en timestamptz NOT NULL DEFAULT now(),
    creado_en timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT observaciones_snapshot_concepto_fk
        FOREIGN KEY (snapshot_id, investigacion_id, concepto_id)
        REFERENCES radar_v1.snapshots(snapshot_id, investigacion_id, concepto_id) ON DELETE CASCADE,
    CONSTRAINT observaciones_periodo_check CHECK (
        periodo_inicio IS NULL OR periodo_fin IS NULL OR periodo_inicio <= periodo_fin
    )
);

COMMENT ON TABLE radar_v1.observaciones IS 'Métricas normalizadas en formato largo, con alcance, fuente, procedencia y fecha de captura.';
COMMENT ON COLUMN radar_v1.observaciones.entidad_clave_compuesta IS 'Identificador local prefijado por fuente/sitio/tipo; nunca es una llave cross-platform.';
COMMENT ON COLUMN radar_v1.observaciones.valor_original IS 'Representación cruda legible, por ejemplo el contador literal "+500 vendidos".';
COMMENT ON COLUMN radar_v1.observaciones.valor_normalizado IS 'Valor parseado en JSON; conserva tipos sin imponer un esquema único a métricas distintas.';
COMMENT ON COLUMN radar_v1.observaciones.alcance IS 'Entidad a la que pertenece el dato; catálogo no se atribuye a una publicación o vendedor.';
COMMENT ON COLUMN radar_v1.observaciones.alcance_senal IS 'Nivel al que aplica la señal social o de anuncios; no_aplica para fuentes no sociales.';
COMMENT ON COLUMN radar_v1.observaciones.geografia_ventas IS 'Geografía demostrada del contador; MLC como contexto de sitio no confirma Chile-only.';
COMMENT ON COLUMN radar_v1.observaciones.confianza_vinculo IS 'Confianza de vinculación al concepto, separada de la fuerza comercial de la señal.';
COMMENT ON COLUMN radar_v1.observaciones.confianza_senal IS 'Confianza de calidad de la señal; no representa probabilidad de rentabilidad.';

CREATE TABLE IF NOT EXISTS radar_v1.actores_validacion_costos (
    validacion_costo_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    actor_id text NOT NULL,
    corrida_numero smallint CHECK (corrida_numero IS NULL OR corrida_numero BETWEEN 1 AND 2),
    estado text NOT NULL CHECK (estado IN ('validacion_pendiente_presupuesto', 'pendiente', 'ejecutada', 'fallida', 'aprobada', 'rechazada')),
    tarifa_consultada jsonb,
    costo_estimado_clp numeric(14,2) CHECK (costo_estimado_clp IS NULL OR costo_estimado_clp >= 0),
    costo_real_clp numeric(14,2) CHECK (costo_real_clp IS NULL OR costo_real_clp >= 0),
    run_id text,
    resultado_contrato jsonb NOT NULL DEFAULT '{}'::jsonb,
    motivo text,
    validado_en timestamptz,
    creado_en timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT actores_validacion_costo_estado_fecha_check CHECK (
        estado <> 'aprobada' OR validado_en IS NOT NULL
    )
);

COMMENT ON TABLE radar_v1.actores_validacion_costos IS 'Auditoría del costo y resultado por prueba estática/dinámica; no contiene credenciales del actor.';
COMMENT ON COLUMN radar_v1.actores_validacion_costos.tarifa_consultada IS 'Precio y unidades de cobro observadas antes de una validación pagada.';
COMMENT ON COLUMN radar_v1.actores_validacion_costos.resultado_contrato IS 'Campos devueltos, cobertura del contrato y resultado estructurado de la prueba.';

CREATE INDEX IF NOT EXISTS observaciones_concepto_capturado_idx
    ON radar_v1.observaciones (concepto_id, capturado_en DESC);
CREATE INDEX IF NOT EXISTS observaciones_fuente_pais_entidad_idx
    ON radar_v1.observaciones (fuente, pais, entidad_clave_compuesta);
CREATE INDEX IF NOT EXISTS snapshots_concepto_fecha_idx
    ON radar_v1.snapshots (concepto_id, fecha_captura DESC);
CREATE INDEX IF NOT EXISTS ejecuciones_v1_investigacion_idx
    ON radar_v1.ejecuciones_v1 (investigacion_id);
CREATE INDEX IF NOT EXISTS ejecuciones_v1_snapshot_idx
    ON radar_v1.ejecuciones_v1 (snapshot_id);
CREATE INDEX IF NOT EXISTS registros_raw_snapshot_idx
    ON radar_v1.registros_raw (snapshot_id, capturado_en DESC);
CREATE INDEX IF NOT EXISTS investigacion_conceptos_concepto_idx
    ON radar_v1.investigacion_conceptos (concepto_id, creado_en DESC);

CREATE OR REPLACE VIEW radar_v1.v_conceptos_con_historial AS
WITH conteo AS (
    SELECT concepto_id, count(*)::bigint AS snapshots_count
    FROM radar_v1.snapshots
    GROUP BY concepto_id
), ultimo AS (
    SELECT DISTINCT ON (concepto_id)
        concepto_id, snapshot_id, fecha_captura, tipo, estado, parametros_hash
    FROM radar_v1.snapshots
    ORDER BY concepto_id, fecha_captura DESC, snapshot_id DESC
)
SELECT
    c.concepto_id,
    c.pais,
    c.nombre_canonico,
    c.nombre_normalizado,
    c.estado AS concepto_estado,
    coalesce(n.snapshots_count, 0) AS snapshots_count,
    u.snapshot_id AS ultimo_snapshot_id,
    u.fecha_captura AS ultimo_snapshot_en,
    u.tipo AS ultimo_snapshot_tipo,
    u.estado AS ultimo_snapshot_estado,
    u.parametros_hash AS ultimo_parametros_hash
FROM radar_v1.conceptos AS c
LEFT JOIN conteo AS n USING (concepto_id)
LEFT JOIN ultimo AS u USING (concepto_id);

COMMENT ON VIEW radar_v1.v_conceptos_con_historial IS 'Resumen por concepto con cantidad y metadatos del snapshot más reciente; no calcula tendencia.';
