# Radar de oportunidades Chile v1

## Contexto

El piloto vive en `radar/barrida.py`, `radar/decision.py`, `radar/resenas.py`, `radar/ventas_mes.py`, `drive.js`, `config.json` y `connectors.json`. Usa el schema Neon `radar` y las pestañas actuales de Google Sheets. El inventario del 16-12-2026 encontró 22 ejecuciones y 195 registros crudos, con claves e índices propios del piloto. GitHub `main` estaba en `f9d485d` al iniciar esta fase.

El historial del piloto registra distintos resultados por actor, pero no constituye la prueba dinámica del contrato de v1. La matriz de actores guarda ese historial como contexto y todos parten `validado=false`.

## Separación

v1 crece en paralelo. No modifica el comportamiento del piloto, no migra sus 22 ejecuciones/195 registros y no modifica las pestañas actuales. No se editan `radar/barrida.py`, `radar/decision.py`, `radar/resenas.py`, `radar/ventas_mes.py`, `drive.js`, `config.json` ni `connectors.json`. La nota mínima en `AGENTS.md` solo remite a `AGENTS_V1.md`; el resto del piloto permanece intacto.

## Documentos y contratos de v1

- `../../AGENTS_V1.md`: especificación canónica de v1.
- `config_v1.json`: pesos, gates, ventanas, topes y política de caché.
- `actores.json`: actores y su estado de validación. Las validaciones aprobadas se registran aquí; los demás actores siguen bloqueados.
- `fields_meta.json`: catálogo versionado de campos y explicación para la ficha.
- `orquestador.py`: resuelve la consulta, aplica caché/costos y coordina la cascada.

Fase 1 dejó contratos/documentación, Fase 2 creó el schema `radar_v1`, Fase 3a agregó código con pruebas simuladas y Fase 3b conectó tarifas/Apify y realizó una captura de diagnóstico controlada en `radar_v1`.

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
respaldo potencial, o si excede el tope de etapa/barrida. La consulta de tarifas
vigentes y el adaptador real de Apify están implementados en `tarifas.py` y
`apify_adapter.py`.
Para habilitar el driver de PostgreSQL al desplegar v1, instalar
`radar/v1/requirements.txt`; las dependencias generales del piloto no cambian.

Ejecutar pruebas sin servicios externos:

```bash
python -m unittest discover -s radar/v1/tests -v
```

Las pruebas no ejecutan migraciones, no escriben en Neon y no tocan las tablas
del piloto. `migrations/001_create_schema_radar_v1.down.sql` es destructivo
para los datos de v1 y no forma parte del flujo de pruebas.

## Fase 3b: ejecución controlada

- `tarifas.py` consulta cada tarifa activa por la API de Apify y un USD/CLP
  actualizado; si no hay precio o FX vigente, el run se bloquea.
- `apify_adapter.py` inicia runs con límites `maxItems` y `maxTotalChargeUsd`,
  recupera el dataset y el costo real que informa Apify.
- `validacion.py` ejecuta contrato dinámico de 5 elementos en 2 corridas,
  registra cada gasto en `radar_v1.actores_validacion_costos` y activa el gate
  normal solo si pasa cobertura local/CLP y estabilidad de esquema.
- El override requiere autorización puntual del usuario. En la tabla actual,
  sus metadatos se auditan dentro de `resultado_contrato` JSONB; no se añaden
  columnas ni se modifica el schema sin aprobación separada.
- Los diagnósticos bajo `radar/v1/runs/` están excluidos de Git.

`captura.py` transforma cada resultado en observaciones con procedencia y
alcance. No enlaza productos entre plataformas, no estima ventas y mantiene
los contadores de catálogo con geografía desconocida. Hyperbach se validó en
dos corridas y se usó para enriquecer publicaciones ML. Solo las reseñas cuyo
`review_item_id` coincide exactamente con una publicación consultada se
atribuyen a esa publicación. Reseñas devueltas desde una URL de catálogo con
IDs discordantes quedan conservadas como datos crudos y observaciones de
catálogo con vínculo cero al concepto.

La primera captura real fue `comedero lento para perros`: cinco resultados de
Mercado Libre y cinco de Falabella, cada fuente resumida por separado; luego
se añadieron 21 filas crudas de Hyperbach y 16 observaciones de reseñas. Ocho
reseñas recientes (90 días) coinciden con el ID de tres publicaciones; una de
esas publicaciones tiene vínculo semántico débil con el concepto (0,66). Cinco
respuestas obtenidas desde una URL de catálogo no se atribuyen al concepto ni
a vendedores (confianza 0). La muestra sigue bajo el mínimo de diez
publicaciones con señal directa y existe un solo snapshot. El resultado es
`INDETERMINADO`, sin score ni estimación de ventas. El JSON de diagnóstico
local está en `radar/v1/runs/<fecha>/` y queda excluido de Git.

Las pruebas unitarias simulan Apify y no consumen crédito. No guardar tokens ni
URLs de autenticación en archivos o logs.
