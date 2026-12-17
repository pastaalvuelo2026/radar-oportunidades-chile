-- Permite conservar observaciones de reseñas cuya identidad no se pudo
-- determinar. Las filas siguen con confianza_vinculo=0 y no cuentan para gates.
BEGIN;
ALTER TABLE radar_v1.observaciones
    DROP CONSTRAINT IF EXISTS observaciones_alcance_check;
ALTER TABLE radar_v1.observaciones
    ADD CONSTRAINT observaciones_alcance_check
    CHECK (alcance IN ('publicacion', 'catalogo', 'vendedor', 'producto', 'categoria', 'nicho', 'desconocido'));
COMMENT ON COLUMN radar_v1.observaciones.alcance IS
    'Entidad del dato. desconocido preserva identidad no resuelta; requiere confianza_vinculo=0 y nunca cuenta como demanda.';
COMMIT;
