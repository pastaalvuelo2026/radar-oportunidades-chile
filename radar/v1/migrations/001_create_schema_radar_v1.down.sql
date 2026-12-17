-- Reversión de 001_create_schema_radar_v1.up.sql.
-- El CASCADE se limita a radar_v1, schema nuevo de v1. No ejecutarlo sin
-- revisar y respaldar datos v1 que pudieran haberse creado tras la migración.
DROP SCHEMA IF EXISTS radar_v1 CASCADE;
