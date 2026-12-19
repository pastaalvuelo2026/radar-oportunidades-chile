CREATE TABLE IF NOT EXISTS research_runs (
  id uuid PRIMARY KEY, catalog_id text NOT NULL, url text NOT NULL,
  started_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz,
  status text NOT NULL, cost_usd numeric(12,6) NOT NULL DEFAULT 0,
  reserved_usd numeric(12,6) NOT NULL DEFAULT 0, details jsonb NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS raw_results (
  id uuid PRIMARY KEY, research_id uuid NOT NULL REFERENCES research_runs(id),
  catalog_id text NOT NULL, source text NOT NULL, actor_run_id text,
  captured_at timestamptz NOT NULL, scope text NOT NULL, certainty text NOT NULL,
  cost_usd numeric(12,6), payload jsonb NOT NULL,
  UNIQUE(source, actor_run_id)
);
CREATE INDEX IF NOT EXISTS raw_results_cache ON raw_results(catalog_id, source, captured_at DESC);
ALTER TABLE raw_results ADD COLUMN IF NOT EXISTS normalized_at timestamptz;
CREATE TABLE IF NOT EXISTS listing_snapshots (
  id uuid PRIMARY KEY, raw_id uuid NOT NULL REFERENCES raw_results(id),
  catalog_id text NOT NULL, listing_id text, seller_id text, variant_id text,
  captured_at timestamptz NOT NULL, source text NOT NULL, scope text NOT NULL,
  certainty text NOT NULL, data jsonb NOT NULL
);
CREATE TABLE IF NOT EXISTS review_events (
  catalog_id text NOT NULL, review_id text NOT NULL, raw_id uuid NOT NULL REFERENCES raw_results(id),
  published_at timestamptz, author_country text, captured_at timestamptz NOT NULL,
  source text NOT NULL, scope text NOT NULL, certainty text NOT NULL, data jsonb NOT NULL,
  PRIMARY KEY(catalog_id, review_id)
);
