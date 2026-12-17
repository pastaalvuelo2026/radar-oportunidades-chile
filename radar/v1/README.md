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
- `orquestador.py`: resuelve la consulta, aplica caché/costos y coordina la cascada.

Fase 1 dejó contratos/documentación y Fase 2 creó el schema `radar_v1`. Fase 3a agrega código de orquestación y persistencia con pruebas simuladas; no conecta nuevos actores ni escribe en Neon productivo.

## Flujo previsto

La arquitectura objetivo es consulta/URL → investigación y concepto → consulta de Neon v1 → plan con tarifas y presupuesto → actores validados en cascada → persistencia v1 → análisis desde snapshots → ficha e historial en Sheets v1. El flujo es batch y manual; nunca debe describirse como tiempo real. El detalle de cada fase está en `AGENTS_V1.md`.

## Git y despliegue

La implementación se desarrolla desde el entorno cloud en una rama temporal. Cada bloque lógico se confirma y sube a GitHub para revisión; `main` se integra solo después de aprobar los cambios. No se crea un segundo repositorio ni una segunda especificación competidora.
# Fase 3a: interfaz de orquestación y persistencia

La implementación v1 se prueba sin lanzar actores. `ResearchOrchestrator`
recibe un repositorio y un runner inyectados; no inicia Apify ni conecta a
Neon implícitamente. Los actores del registro real siguen bloqueados mientras
`validado=false` o `contrato_pasa` no sea `true`.

Módulos actuales:

- `resolucion.py`: normalización, hash de entrada/método/idempotencia y
  extracción de IDs locales de URLs. No fusiona productos cross-platform.
- `cascada.py`: actor principal y respaldo por fallo concreto; reconciliación
  0/1/N de runs; reserva idempotente antes de llamar al runner.
- `costos.py`: estimación con cotizaciones explícitas. La tarifa histórica de
  `actores.json` nunca se considera vigente.
- `persistencia.py`: repositorio PostgreSQL limitado a `radar_v1`. Usa
  `RADAR_V1_DATABASE_URL` (o `DATABASE_URL`) y `psycopg` de forma diferida.
  Tests inyectan una conexión simulada y no usan Neon productivo.
- `delta.py` y `carriles.py`: delta solo entre dos snapshots compatibles a
  14–30 días, y clasificación de demanda directa/indirecta.

Una cotización para el orquestador debe incluir `vigente: true`,
`consultado_en` (ISO-8601, máximo 24 horas), `tarifas_usd`, `event_counts`,
`usd_to_clp` y, cuando aplique, `proxy_gb`/`costos_plataforma_usd_por_unidad`.
Se bloquea la planificación si falta cotización para el actor principal o el
respaldo potencial, o si excede el tope de etapa/barrida. La conexión que
consulta precios vigentes y el adaptador real de Apify quedan para Fase 3b.
Para habilitar el driver de PostgreSQL al desplegar v1, instalar
`radar/v1/requirements.txt`; las dependencias generales del piloto no cambian.

Ejecutar pruebas sin servicios externos:

```bash
python -m unittest discover -s radar/v1/tests -v
```

Las pruebas no ejecutan migraciones, no escriben en Neon y no tocan las tablas
del piloto. `migrations/001_create_schema_radar_v1.down.sql` es destructivo
para los datos de v1 y no forma parte del flujo de pruebas.
