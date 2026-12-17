-- Migration 004: conservar y exponer límites de plan observados de Apify.
-- Aditiva: no modifica el schema ni los objetos del piloto.

BEGIN;

ALTER TABLE radar_v1.ejecuciones_v1
  ADD COLUMN IF NOT EXISTS advertencia_plan text,
  ADD COLUMN IF NOT EXISTS limite_plan_detectado integer;

COMMENT ON COLUMN radar_v1.ejecuciones_v1.advertencia_plan IS
  'Texto de advertencia sobre límite de plan devuelto por el actor o el dataset de Apify.';
COMMENT ON COLUMN radar_v1.ejecuciones_v1.limite_plan_detectado IS
  'Límite observado de filas por búsqueda. Se registra ante advertencia explícita o evidencia repetida; no cambia umbrales de análisis.';

-- Backfill de la advertencia explícita ya capturada en el D4 de Lergassy.
UPDATE radar_v1.ejecuciones_v1
SET advertencia_plan = apify_response->>'actorNotice',
    limite_plan_detectado = NULLIF(
      substring(apify_response->>'actorNotice' FROM '(?:at most|max(?:imum)?|máximo) ([0-9]+) rows?'),
      ''
    )::integer
WHERE actor_id = 'lergassy/mercadolibre-products-scraper'
  AND advertencia_plan IS NULL
  AND coalesce(apify_response->>'actorNotice', '') <> '';

COMMIT;
