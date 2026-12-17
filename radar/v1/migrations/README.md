# Migraciones de Radar v1

## Ejecución

Revisar el SQL y verificar el proyecto/rama destino antes de aplicar. Ejecutar cada archivo `up.sql` dentro de una transacción (`BEGIN; ... COMMIT;` o equivalente con `--single-transaction`). Ante cualquier error, hacer rollback; no dejar una migración parcial.

Antes y después de `001_create_schema_radar_v1.up.sql`, comprobar que `radar.ejecuciones` y `radar.registros_scraper` conservan sus conteos. La migración no debe modificar el schema `radar`.

## Reversión

`001_create_schema_radar_v1.down.sql` elimina el schema completo `radar_v1` con `CASCADE`. Esto borra todas las tablas, la vista y los datos de v1. Antes de usarlo, hacer un backup del schema o de la base, confirmar que no hay datos productivos que conservar y limitar la reversión a desarrollo/pruebas salvo aprobación expresa y respaldo verificado.

## Notas de decisiones

- `investigaciones.input_hash` no es único en la base; la aplicación consulta el hash antes de crear una investigación. Cualquier constraint de unicidad requiere migración aparte.
- `investigacion_conceptos.confianza_vinculo` tiene default `1.0` solo para coincidencia exacta o confirmada. El código debe pasar explícitamente un valor menor para similitudes parciales.
- La ejecución de `up.sql` debe ser transaccional. No ejecutar `down.sql` como parte de la operación normal.
- `002_allow_unknown_observation_scope.up.sql` amplía solo el CHECK de `radar_v1.observaciones.alcance` para conservar reseñas sin identidad resuelta. Su `down.sql` se detiene si existen filas `alcance='desconocido'`, para no reinterpretarlas silenciosamente.
