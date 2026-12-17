# Radar de oportunidades Chile v1

## Contexto

El piloto vive en `radar/barrida.py`, `radar/decision.py`, `radar/resenas.py`, `radar/ventas_mes.py`, `drive.js`, `config.json` y `connectors.json`. Usa el schema Neon `radar` y las pestañas actuales de Google Sheets. El inventario del 16-12-2026 encontró 22 ejecuciones y 195 registros crudos, con claves e índices propios del piloto. GitHub `main` estaba en `f9d485d` al iniciar esta fase.

El historial del piloto registra distintos resultados por actor, pero no constituye la prueba dinámica del contrato de v1. La matriz de actores guarda ese historial como contexto y todos parten `validado=false`.

## Separación

v1 crece en paralelo. No modifica el comportamiento del piloto, no migra sus 22 ejecuciones/195 registros y no modifica las pestañas actuales. No se editan `radar/barrida.py`, `radar/decision.py`, `radar/resenas.py`, `radar/ventas_mes.py`, `drive.js`, `config.json` ni `connectors.json`. La nota mínima en `AGENTS.md` solo remite a `AGENTS_V1.md`; el resto del piloto permanece intacto.

## Documentos y contratos de v1

- `../../AGENTS_V1.md`: especificación canónica de v1.
- `config_v1.json`: pesos, gates, ventanas, topes y política de caché.
- `actores.json`: actores y su estado de validación. En esta fase ninguno queda validado.
- `fields_meta.json`: catálogo versionado de campos y explicación para la ficha.
- `orquestador.py`: gate mínimo; bloquea toda ejecución de actor que no esté validada.

La fase 1 crea contratos y documentación únicamente. No conecta nuevos actores, no ejecuta scrapers, no crea objetos en Neon y no escribe Sheets. El schema `radar_v1`, migraciones y persistencia son fase 2 tras aprobación del DDL.

## Flujo previsto

La arquitectura objetivo es consulta/URL → investigación y concepto → consulta de Neon v1 → plan con tarifas y presupuesto → actores validados en cascada → persistencia v1 → análisis desde snapshots → ficha e historial en Sheets v1. El flujo es batch y manual; nunca debe describirse como tiempo real. El detalle de cada fase está en `AGENTS_V1.md`.

## Git y despliegue

La implementación se desarrolla desde el entorno cloud en una rama temporal. Cada bloque lógico se confirma y sube a GitHub para revisión; `main` se integra solo después de aprobar los cambios. No se crea un segundo repositorio ni una segunda especificación competidora.
