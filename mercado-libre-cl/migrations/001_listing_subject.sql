-- Propuesta. Aplicar únicamente con autorización y después de validar en una rama Neon aislada.
-- Las reseñas siguen siendo exclusivamente de catálogo hasta verificar el alcance por publicación.
ALTER TABLE research_runs ADD COLUMN IF NOT EXISTS subject_type text;
ALTER TABLE research_runs ADD COLUMN IF NOT EXISTS subject_id text;
ALTER TABLE research_runs ALTER COLUMN catalog_id DROP NOT NULL;
ALTER TABLE research_runs ADD CONSTRAINT research_runs_subject_identity CHECK ((
  (subject_type IS NULL AND subject_id IS NULL AND catalog_id IS NOT NULL) OR
  (subject_type = 'catalog' AND subject_id = catalog_id AND catalog_id IS NOT NULL) OR
  (subject_type = 'listing' AND catalog_id IS NULL AND subject_id ~ '^MLC[0-9]+$')
) IS TRUE);
CREATE INDEX IF NOT EXISTS research_runs_subject_idx ON research_runs(subject_type, subject_id, started_at DESC);
