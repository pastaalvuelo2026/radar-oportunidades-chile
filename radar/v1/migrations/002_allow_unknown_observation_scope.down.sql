-- El rollback se detiene si ya existen observaciones desconocidas para no
-- borrar o reinterpretar evidencia sin una decisión explícita.
BEGIN;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM radar_v1.observaciones WHERE alcance = 'desconocido') THEN
        RAISE EXCEPTION 'No se puede revertir: existen observaciones con alcance desconocido';
    END IF;
END $$;
ALTER TABLE radar_v1.observaciones
    DROP CONSTRAINT IF EXISTS observaciones_alcance_check;
ALTER TABLE radar_v1.observaciones
    ADD CONSTRAINT observaciones_alcance_check
    CHECK (alcance IN ('publicacion', 'catalogo', 'vendedor', 'producto', 'categoria', 'nicho'));
COMMENT ON COLUMN radar_v1.observaciones.alcance IS
    'Entidad a la que pertenece el dato; catálogo no se atribuye a una publicación o vendedor.';
COMMIT;
