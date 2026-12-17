# AGENTE 01 — RADAR DE OPORTUNIDADES CHILE v1

## Autoridad y separación del piloto

Este documento es la especificación canónica de v1, elaborada a partir del prompt unificado aprobado por el usuario en este hilo y sus decisiones posteriores. Si hay diferencias entre implementaciones, esta especificación y las decisiones aprobadas en el hilo definen el comportamiento de v1. `AGENTS.md` describe el piloto y se mantiene separado: sus reglas de `producto_id`, `familia_id` y matching entre fuentes no se trasladan a v1 salvo aprobación explícita.

El piloto queda congelado. v1 se construye en `radar/v1/`, en el schema `radar_v1` y en pestañas o una hoja v1 separadas. No modificar ni migrar `radar.ejecuciones`, `radar.registros_scraper`, los módulos del piloto, sus datos ni sus pestañas. No ejecutar actores durante la fase de contratos ni crear migraciones antes de aprobar el DDL de fase 2.

## 1. Propósito y alcance

Investigar oportunidades de productos y conceptos para vender en Chile. La salida es `CUMPLE`, `NO_CUMPLE` o `INDETERMINADO`, con razones, evidencia, alcance, fecha de captura y confianza. La señal `CUMPLE` deriva el concepto para evaluación posterior; no autoriza compras ni sustituye el análisis de rentabilidad.

El análisis une evidencias entre plataformas por `concepto_id`, no por identidad inferida de un producto. Conserva los IDs originales de cada plataforma y la clave local compuesta. No fusiona productos de Mercado Libre, Falabella, TikTok o Meta automáticamente. Las señales sociales no se atribuyen a una publicación salvo identificación comprobada; en otro caso quedan al nivel de categoría o nicho.

## 2. Embudo y presupuesto

Las etapas son descubrimiento, shortlist y validación, con topes respectivos de $500, $1.000 y $1.500 CLP; el máximo por barrida es $3.000 CLP. Antes de cada etapa calcula el costo máximo con tarifas vigentes, proxy y tipo de cambio. Si excede el tope, detén la etapa o reduce explícitamente el alcance. El control de presupuesto permanece activo aunque el gasto típico observado sea bajo.

Finalistas son dinámicos y se limitan por configuración. No recortes enriquecimientos sin registrar los campos pendientes. En v1 se ejecuta solo el término canónico; sinónimos son metadata, no búsquedas adicionales.

## 3. Actores y validación

`radar/v1/actores.json` es el registro de actores de v1. Todos empiezan con `validado=false`. Ningún actor se ejecuta en v1 sin pasar el gate de `radar/v1/orquestador.py`; el piloto conserva su selección original.

Valida primero la ficha pública, parámetros, cobertura local declarada, campos, versión y tarifa. La prueba dinámica requiere dos corridas de cinco resultados y respeta un cap de $300 CLP por actor y un total de setup de $1.500 CLP. Consulta tarifa vigente antes de cada prueba. Incluye cargos por eventos, inicio, proxy y conversión CLP. Si no cabe en el presupuesto, registra `validacion_pendiente_presupuesto` y conserva `validado=false`. No infieras validación a partir de corridas históricas del piloto.

Para búsqueda de marketplace usa un actor principal por plataforma. Otros actores se usan como respaldo solo ante condiciones de fallback documentadas, o para enriquecer finalistas por ID local. No ejecutes búsquedas duplicadas para aumentar artificialmente la muestra. Falabella tiene un único actor declarado hasta validar un respaldo.

## 4. Resolución de consulta y concepto

Registra la pregunta o URL original en `investigaciones`. Resuelve una URL a su plataforma, sitio e ID local. Match exacto de nombre normalizado o alias conocido reutiliza `concepto_id`; una similitud ambigua requiere confirmación; una consulta nueva crea concepto pendiente. Una investigación amplia puede vincular varios conceptos. En `investigacion_conceptos`, `confianza_vinculo=1.0` aplica solo a coincidencia exacta o confirmada; para una similitud parcial el código pasa explícitamente una confianza menor que 1.

La idempotencia de la fila de investigación se maneja en la aplicación: antes de crear una nueva fila, consultar explícitamente `input_hash` con la clave calculada. `input_hash` es nullable y no tiene restricción `UNIQUE` en v1; si se requiere unicidad en base de datos, debe agregarse en una migración posterior aprobada.

Consulta Neon antes de pagar. Una pregunta informativa puede reutilizar capturas dentro de ventana; tracking y crecimiento requieren captura nueva. Una consulta de crecimiento nunca reutiliza el snapshot como si fuera una observación nueva.

## 5. Persistencia, alcance e identidad

v1 conserva por separado investigaciones, conceptos, relación investigación–concepto, snapshots, observaciones y validaciones/costos de actores en `radar_v1`. Los datos crudos del piloto no se migran. Si v1 almacena nuevos datos crudos, usa almacenamiento propio de v1 o una relación puente aprobada en fase 2; no crea FK a registros del piloto.

Cada observación conserva fuente, país/contexto de sitio, tipo de entidad, ID local, clave compuesta, métrica, valor original y normalizado, unidad, período, alcance, confianza de vínculo y de señal, actor/versión, run, URL, timestamp y referencia al dato crudo. El valor original no se reemplaza por una interpretación.

Separa publicación, catálogo, vendedor, producto, categoría y nicho. Un `itemId`, `catalogProductId`, SKU, seller ID, video ID o anuncio solo identifica dentro de su plataforma. `parametros_hash` representa el método comparable —fuente, filtros, versión del actor, muestreo y configuración— y excluye el texto/ID del concepto. Conserva por separado un hash de entrada que sí incluye la consulta para idempotencia. Así diferentes conceptos pueden compartir método comparable sin falsear la identidad de sus consultas.

## 6. Ventas, reseñas y demanda local

La demanda directa es un gate de `CUMPLE`; Trends, TikTok, Meta y rankings son demanda indirecta y nunca levantan por sí solos ese gate.

Un concepto tiene demanda directa si se observa al menos una de estas señales, con al menos 10 publicaciones del concepto con esa señal:

- `vendidos_texto` cuyo alcance sea una publicación y la atribución al concepto sea explícita; conserva el texto original, no lo conviertas en unidades exactas ni en ventas de un período.
- Reseñas individuales con fecha de publicación, dentro de los últimos 90 días. Un contador total agregado sin fechas no satisface este criterio.
- Un contador de catálogo solo podría habilitar demanda directa si se confirma explícitamente que su alcance geográfico es Chile-only y su atribución al concepto es válida. En v1, la geografía del contador de catálogo de Mercado Libre está `desconocida`, por lo que es solo informativo y no es gate.

Separa `alcance=catalogo` de `alcance=publicacion`; no atribuyas ventas/reseñas del catálogo a cada vendedor. Para contadores de Mercado Libre conserva `site_context=MLC` separado de `geografia_ventas`. Una página chilena no demuestra que el contador sea Chile-only. Contadores agregados o de geografía desconocida nunca se describen como ventas de un vendedor.

No calibres ni muestres estimaciones de unidades a partir de reseñas en v1. `calibracion_ventas=sin_calibrar_v1`; la ficha muestra reseñas fechadas y el texto crudo de ventas con sus alcances, sin factor de conversión. El módulo del piloto `ventas_mes.py` y sus tasas no se reutilizan.

### Manejo de reseñas: publicación vs catálogo

1. **Identidad de la reseña:** determina si pertenece a una publicación (`review_item_id`/`itemId`) o a un catálogo (`catalog_product_id`/`review_catalog_id` o URL `/p/`). Si no hay ID ni URL suficiente, conserva la fila cruda como identidad desconocida con `confianza_vinculo=0`; no inventes vendedor ni catálogo.
2. **Atribución al concepto:** es una decisión separada de identidad. La reseña solo se vincula al concepto para demanda directa si `confianza_vinculo >= 0.7`.
3. **Gate directo:** cuentan únicamente reseñas individuales con fecha ≤90 días, `alcance=publicacion` y `confianza_vinculo >= 0.7`. Reseñas de catálogo nunca habilitan `CUMPLE`, aunque el catálogo esté bien vinculado.
4. **Catálogo:** es señal complementaria; se presenta aparte, nunca se asigna a vendedor ni se suma al conteo de publicaciones del concepto. Confianza menor que 0.7 queda en “no vinculadas”.
5. **Delta:** `reviews_count_ml_fechadas` incluye solo reseñas individuales de ML con alcance de publicación, fecha en ventana comparable y confianza de vínculo ≥0.7; deduplica por `review_id`. Catálogo no entra al delta.
6. **Ficha:** separa “Reseñas de publicación (concepto): N publicaciones, M reseñas (90d)”, “Reseñas de catálogo (concepto): K reseñas (no atribuibles a vendedor)” y “Reseñas no vinculadas: L”. Una reseña de catálogo nunca propaga `sellerId`.

## 7. Señales y veredictos

Score: siete dimensiones con los pesos versionados en `config_v1.json`: demanda local 30%, tendencia de búsqueda 15%, brecha competitiva 20%, evolución del marketplace 10%, intención social 15%, Meta Ads 5%, estacionalidad 5%. Los valores se normalizan a 0–1 y se muestran multiplicados por 100. Los datos ausentes no reciben cero; se omiten y los pesos disponibles se renormalizan. Cobertura <0,6 o falta de demanda directa implica `score=null`. Muestra cobertura ponderada y número de dimensiones con dato.

`NO_CUMPLE` requiere campos críticos completos y evidencia suficiente en contra. Falta de datos no equivale a `NO_CUMPLE`. Los umbrales son provisionales v1 y se muestran así.

### Ruta emergente

Requiere demanda directa, dos snapshots comparables y delta de al menos +15% en una ventana de 14–30 días. Google Trends es la fuente primaria. Fallback: conteos de reseñas individuales fechadas en ML o Falabella, en períodos comparables. `vendidos_texto` es informativo, nunca calcula delta. Una reseña sin fecha o un contador agregado no habilita fallback. Sin delta comparable: `INDETERMINADO`, razón `sin_delta_comparable`.

Para habilitar ruta emergente se necesita además una señal social/ads con confianza de vínculo ≥0,7. Tendencias y anuncios de categoría/nicho no se presentan como ventas de producto.

### Ruta estable con brecha

Condición A: demanda directa en al menos 10 publicaciones del concepto. Condición B: al menos una señal de brecha:

- B1, monopolio trivial: `vendedores_activos_con_stock == 1` en la muestra del concepto.
- B2, `vendedores_activos <= P25`, solo con al menos 10 conceptos comparables, misma fuente y método de muestreo, con `parametros_hash` de método idéntico.

Con A y B1 o B2: `CUMPLE`, `calibracion=provisional_v1`. Sin A: `INDETERMINADO`, razón `sin_demanda_directa`. Sin B1 ni B2: `INDETERMINADO`, razón `sin_senal_brecha_medible`. El percentil no se calcula para consulta aislada ni grupo insuficiente. `stock_ratio`, dispersión de precio y reseñas negativas no son gates v1. Se espera que muchas investigaciones permanezcan indeterminadas; no fuerces un resultado.

## 8. Tendencia, comparación e idempotencia

Delta requiere el mismo concepto, fuente/métrica, método de muestreo, `parametros_hash` y ventanas compatibles. `vendidos_texto` acumulado no mide crecimiento. La primera captura es línea base y no permite afirmar delta. Dos snapshots permiten delta; series de 3 o más, aceleración y estacionalidad quedan fuera del cálculo v1.

Si Apify devuelve un resultado ambiguo de run con coincidencias múltiples, no elijas automáticamente el más reciente: registra `run_ambiguo_pendiente` y requiere revisión humana. Usa idempotencia para evitar duplicar ejecuciones y cargos.

## 9. Cadencia y batch

Las extracciones son batch, no tiempo real. Muestra “observado en snapshot de [fecha]”. Descubrimiento de categorías es mensual o bajo demanda; shortlist es bajo demanda; seguimiento de finalistas y fuentes complementarias es manual semanal. No se barren categorías completas semanalmente ni se activa scheduler en v1. Tras 3–4 seguimientos manuales se evalúa la cadencia.

## 10. Ficha y Sheets v1

La ficha es por concepto y separa carriles de demanda directa e indirecta. Muestra oferta, competencia, búsquedas, señales sociales/anuncios, brechas, veredicto, score/cobertura, confianza, calibración, datos pendientes, próxima acción y referencias a runs/URLs/fechas.

Sheets v1 usa pestañas con prefijo `v1 ·` o una hoja separada. No modifica pestañas del piloto. Incluye historial “Mis barridas” y “Cómo leer esto”, esta última generada desde `radar/v1/fields_meta.json`.

## 11. Fuera de alcance y límites

Fuera de v1: matching automático exacto entre plataformas, normalización completa de variantes, gate de dispersión de precio, stock ratio, análisis de reseñas negativas, estimación de ventas por factor de reseñas, recurrencia automática, migración de datos del piloto y cálculo de rentabilidad.

Cuando un campo no está disponible o su alcance no se puede confirmar, informa la limitación; no inventes valores ni presentes señales indirectas como ventas.
