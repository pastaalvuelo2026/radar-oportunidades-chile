-- Migration 002: persist exact Apify request and run metadata for v1.
-- Review this file before execution. The pilot schema is not modified.
ALTER TABLE radar_v1.ejecuciones_v1
  ADD COLUMN IF NOT EXISTS apify_input jsonb,
  ADD COLUMN IF NOT EXISTS apify_response jsonb,
  ADD COLUMN IF NOT EXISTS resultados_solicitados integer,
  ADD COLUMN IF NOT EXISTS resultados_obtenidos integer;

COMMENT ON COLUMN radar_v1.ejecuciones_v1.apify_input IS
  'JSON real de entrada enviado al actor (resultsLimit, maxItems, query, country, etc.).';
COMMENT ON COLUMN radar_v1.ejecuciones_v1.apify_response IS
  'Metadata de la ejecución de Apify (status, startedAt, finishedAt, stats, usage).';
COMMENT ON COLUMN radar_v1.ejecuciones_v1.resultados_solicitados IS
  'Cantidad solicitada al actor para esta ejecución, cuando aplica.';
COMMENT ON COLUMN radar_v1.ejecuciones_v1.resultados_obtenidos IS
  'Cantidad de resultados recibidos del dataset del actor.';
