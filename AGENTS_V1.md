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

En el modelo de veredictos Fase 3c, la demanda que habilita un `CUMPLE` se evalúa con reseñas individuales fechadas de publicación, con confianza de vínculo >=0.7 y dentro de los últimos 90 días. Los umbrales por muestra se especifican en §12. Trends, TikTok, Meta y rankings son señales indirectas y nunca levantan por sí solos ese gate. Texto de ventas observado a nivel publicación se conserva como evidencia contextual separada; no se convierte en unidades ni reemplaza el requisito de reseñas del modelo Fase 3c.

Los contadores agregados de reseñas sin fechas no satisfacen el gate. Reseñas de catálogo nunca satisfacen el gate ni se suman con reseñas de publicación, incluso si el catálogo tiene vínculo semántico al concepto. Un contador de ventas de catálogo tampoco habilita el gate en v1, aun cuando aparezca en MLC: geografía y atribución siguen siendo desconocidas.

Separa `alcance=catalogo` de `alcance=publicacion`; no atribuyas ventas/reseñas del catálogo a cada vendedor. Para contadores de Mercado Libre conserva `site_context=MLC` separado de `geografia_ventas`. Una página chilena no demuestra que el contador sea Chile-only. Contadores agregados o de geografía desconocida nunca se describen como ventas de un vendedor.

No calibres ni muestres estimaciones de unidades a partir de reseñas en v1. `calibracion_ventas=sin_calibrar_v1`; la ficha muestra reseñas fechadas y el texto crudo de ventas con sus alcances, sin factor de conversión. El módulo del piloto `ventas_mes.py` y sus tasas no se reutilizan.

## 7. Señales y veredictos

Score: siete dimensiones con los pesos versionados en `config_v1.json`: demanda local 30%, tendencia de búsqueda 15%, brecha competitiva 20%, evolución del marketplace 10%, intención social 15%, Meta Ads 5%, estacionalidad 5%. Los valores se normalizan a 0–1 y se muestran multiplicados por 100. Los datos ausentes no reciben cero; se omiten y los pesos disponibles se renormalizan. Cobertura <0,6 o falta de demanda directa implica `score=null`. Muestra cobertura ponderada y número de dimensiones con dato.

`NO_CUMPLE` requiere campos críticos completos y evidencia suficiente en contra. Falta de datos no equivale a `NO_CUMPLE`. Los umbrales son provisionales v1 y se muestran así.

### Ruta emergente y estable

En la versión provisional Fase 3c, ambas rutas se limitan a la muestra: la ruta estable exige N efectivo >=40, cobertura verificada >=0.3, >=15 reseñas recientes de publicación y <=5 vendedores con stock y reseñas. La ruta emergente exige N efectivo >=40, cobertura >=0.3, >=10 reseñas recientes de publicación y un índice de recencia >=1.5 o actividad emergente dentro de la muestra. Consultar §12 para límites, casos NO_CUMPLE y razones de indeterminación. No se exige segunda captura para este índice descriptivo, pero nunca se rotula como crecimiento del mercado. P25 queda pendiente de calibración v2; dispersión de precio, stock ratio y reseñas negativas no son gates v1.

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

## 12. Modelo provisional de muestra y veredictos (Fase 3c)

Los tamaños configurados son objetivos de solicitud, no garantías de representatividad. `sample_sizes` define 20/40/50 resultados solicitados por etapa y sus mínimos efectivos. Reporta por plataforma `N solicitados`, `N obtenidos`, `N únicos`, `N relevantes` y `N con reseñas recientes`. El N efectivo para evaluar reseñas es el número de publicaciones relevantes con resultado de extracción de reseñas verificable, incluidas las que el actor confirmó que no tenían reseñas; la cantidad de publicaciones que sí tienen reseñas recientes es una señal, nunca el denominador. Si el actor no informa resultado por publicación, no supongas cobertura completa. El veredicto lee `n_efectivo_minimo.valor` como umbral único; tras la recalibración autorizada de la Fase 3d, ese valor es 5. `umbrales_v1_estable.muestra_efectiva_minima` solo sirve como fallback legacy con warning si el valor principal es null.

Solo reseñas individuales fechadas, a nivel `publicacion`, `confianza_vinculo >= 0.7` y dentro de 90 días, cuentan como demanda directa de reseñas. Reseñas de catálogo se muestran aparte; nunca se asignan a un vendedor, se suman con las de publicación ni entran al gate o al índice de recencia. El sitio observado `MLC` no demuestra por sí solo la ubicación de quien reseñó; describe la reseña obtenida en el sitio Chile, no ubicación geográfica confirmada del autor.

`indice_recencia_muestra` compara el ritmo de reseñas de publicación de una muestra entre los últimos 30 días y los 60 días anteriores: `(reseñas_actuales/30)/(reseñas_previas/60)`. Es una descripción de la muestra, no una afirmación de crecimiento del mercado. Solo se calcula si el proveedor ofrece cobertura verificable >=0.3 en ambas ventanas. Reseñas de catálogo no entran. Si la ventana previa tiene cero y la actual tiene reseñas, informa `actividad_emergente_en_muestra`; si ambas tienen cero, informa `sin_actividad_observable`; si falta cobertura verificable, `no_calculable`.

Los veredictos de esta etapa son **solo sobre la muestra observada** y siempre incluyen N efectivo, relevancia y cobertura. Nunca los redactes como afirmaciones sobre todo el mercado. Faltan datos, N insuficiente o cobertura insuficiente → `INDETERMINADO`. Los NO_CUMPLE provisionales solo se permiten con al menos 40 publicaciones relevantes cuyo resultado de reseñas esté verificado: menos de 3 reseñas de publicación recientes (`demanda_debil_en_muestra`), más de 20 vendedores distintos con stock y reseñas (`muestra_concentrada`), o índice de recencia <0.5 con cobertura verificada en ambas ventanas (`actividad_declinante_en_muestra`). Esto no demuestra ausencia de demanda fuera de la muestra.

`CUMPLE` provisional en ruta estable requiere superar el umbral efectivo configurado, cobertura >=0.3, al menos 15 reseñas recientes de publicación y como máximo 5 vendedores distintos con stock y reseñas en la muestra. Ruta emergente requiere superar el umbral efectivo configurado, cobertura >=0.3 y al menos 10 reseñas recientes de publicación, junto con índice >=1.5 o `actividad_emergente_en_muestra`. En la configuración vigente, el umbral efectivo es 5; esto hace el gate ejecutable con muestras pequeñas y no implica representatividad. Estas reglas no calculan ventas, rentabilidad ni representatividad poblacional. Umbrales y etiquetas llevan `calibracion=provisional_v1`. No hay gate por dispersión de precio ni por P25 en v1.

Mercado Libre y Falabella se reportan por separado. No se fusionan sus veredictos ni se usa “corroboración” como si sus indicadores fueran equivalentes; se puede describir evidencia de cada fuente en la ficha. El conteo de reseñas de catálogo dividido por reseñas de publicación **no** se interpreta como cobertura. La cobertura de reseñas es publicaciones relevantes con resultado de reseñas verificado / publicaciones relevantes.

## 13. Presupuesto renovable, reservas y reutilización (Fase 3d)

El presupuesto de operación v1 se renueva el primer día de cada mes a las 00:00 UTC. El límite global es USD 100/mes; el límite local es CLP 3.000 por concepto al mes, CLP 3.000 por barrida y CLP 1.500 por actor y operación. El tipo de cambio sirve para convertir topes CLP a USD; se guarda el cargo original USD y el FX usado. Los costos históricos convertidos con FX 900 llevan `fx_aproximado=true` y se muestran separados de los cargos reales. Un override de actor requiere autorización explícita, es puntual y no eleva el tope global ni el tope por concepto.

Antes de lanzar cualquier actor, la reserva de costo se crea bajo un advisory transaction lock y compara gasto finalizado más reservas activas contra todos los límites. Solo una reserva `creada` que aún no fue lanzada puede expirar a los 30 minutos. Tras lanzamiento, `en_curso` y `pendiente_conciliacion` retienen saldo hasta reconciliar; nunca se liberan por timeout. Más de tres pendientes de conciliación bloquean nuevas reservas. Ejecuciones exitosas sin costo final se reportan y no se suman como cero.

La reutilización exige concepto, fuente/plataforma, país, entidad compuesta, alcance, método (`parametros_hash`) y ventana de frescura compatibles. La observación nueva conserva referencia `observacion_origen_id` a la original y usa el snapshot/investigación nuevos; no duplica el dato crudo. `decisiones_reutilizacion` registra una fila por llamada a actor evitada. El porcentaje de filas reutilizadas y el porcentaje de llamadas evitadas son métricas distintas; costo evitado es una estimación, no gasto observado.

Para Hyperbach v1 configura `maxReviewsPerProduct=15`, `sitePools=own`, `dateFrom` a 90 días y lotes de hasta seis publicaciones (90 reseñas solicitadas como límite operativo provisional por llamada). El tamaño de lote es un control del sistema, no un límite confirmado del actor. MLC indica el sitio donde se publicó la reseña; no demuestra ubicación física ni residencia del reseñador.

El mínimo de N efectivo queda pendiente de D4. No se calibra solo porque un actor devuelva cierto número: requiere revisar relevancia, cobertura de reseñas fechadas, variabilidad entre corridas y errores `CAPPED`/`no_reviews`. Hasta entonces, muestra insuficiente continúa como `INDETERMINADO`.

## Fase 3e — definiciones para presentar D6

- `covered`: IDs de publicaciones relevantes con resultado de reseñas `COMPLETE` o `no_reviews`, cuyo `product_id` coincide con el `itemId` de la muestra. Un `no_reviews` de catálogo no prueba que la publicación individual no tenga reseñas.
- `n_efectivo_resenas = len(covered)`. Mide publicaciones con resultado completo identificadas por itemId, incluidas las que tienen cero reseñas.
- `cobertura_muestra = len(covered) / len(relevant)`; si no hay relevantes, es null. Mide cobertura de resultados por publicación, no la del mercado ni la de cada ventana temporal.
- `proporcion_resenas_publicacion_chile_catalogo_chile`: conteo de reseñas recientes de publicación con país declarado Chile y confianza >=0.7 dividido por conteo de reseñas recientes de catálogo con país declarado Chile. Es descriptiva, no es cobertura ni cuota de mercado; si el denominador es cero, es null.
- `publicaciones_viables_gate_resenas`: cantidad de itemId distintos con al menos una reseña de publicación fechada <=90 días, confianza >=0.7 y país declarado Chile. Es un conteo de señal, no una aprobación del gate. No confundirlo con `n_efectivo_resenas`.

```text
publicaciones relevantes ── resultado completo por itemId ──> covered ──> N efectivo y cobertura
reseñas observadas ── publicación + fecha + confianza + país declarado ──> publicaciones viables
reseñas observadas ── conteos de publicación y catálogo con país declarado ──> proporción descriptiva
```

En D6, sobre las cinco publicaciones revisadas manualmente: covered=2, cobertura=2/5=40%, proporción descriptiva=1/26=3.85% y publicaciones viables=1. Sobre los diez resultados, la heurística automática considera ocho relevantes y la cobertura es 2/8=25%. El umbral de decisión automático configurado en `umbrales_v1_estable` sigue en 40 aunque `n_efectivo_minimo.valor` indique 5; resolver esa discrepancia antes de usarlo para una decisión operativa. La cobertura global de publicaciones no verifica por sí sola la cobertura de cada ventana temporal.

Las reseñas de catálogo son señal informativa, no demanda Chile ni entrada al gate. Si no existe evidencia del alcance de `vendidos_texto`, presentarlo como desconocido; la ausencia de catalog_product_id no prueba alcance de publicación.

## Fase 3e — heurística de coincidencia de palabras

`captura._confidence` normaliza tokens y reconoce reemplazos como `slow feeder` → `comedero lento`, `antivoracidad` y `anti ansiedad` → `lento`, y `cuenco`/`cuencos` → `comedero`. No es un filtro semántico estricto ni comprueba exclusividad para perros: puede admitir artículos para perros y gatos y productos genéricos. La revisión estricta de las cinco publicaciones de D4 fue manual.

`bowl antiglotón` no tiene reemplazo reconocido (0.40 para el concepto D6); `plato lento perro` obtiene 0.67 y pasa el corte >=0.67 aunque no se normalice `plato`; `comedero antiansiedad` escrito junto no se reemplaza (0.40; con `para perro`, 0.66). Es sensible a las palabras presentes y conservadora con sinónimos no reconocidos. No aplicar estos valores a otros conceptos sin reevaluarlos.

## Fase 3e-2 — umbral y presentación

`n_efectivo_minimo.valor` es el umbral del veredicto. `umbrales_v1_estable.muestra_efectiva_minima` es legacy y se usa solo con advertencia si el valor principal es null; si faltan ambos, error. Para Fase 4 mostrar por separado el número de publicaciones relevantes según la heurística y, si existe, el número confirmado por revisión manual; nunca inventar un número manual. Advertir que la heurística de coincidencia de palabras puede admitir productos mixtos y requiere revisión manual en casos ambiguos.

Para recencia se informa por separado la fracción de publicaciones relevantes con al menos una reseña de publicación observada y confianza >=0.7 en cada ventana: 0–29 y 30–89 días. Si alguna fracción es menor a 0.3 o no se conoce, el índice es null con razón `no_calculable_cobertura_insuficiente`. Esta fracción es presencia observada, no prueba de extracción exhaustiva para la ventana; no justifica inferir crecimiento del mercado. Reseñas de catálogo quedan fuera.

Recomputación D6 con cinco publicaciones revisadas manualmente: N efectivo=2, cobertura global=40%, fracción observada ventana actual=20%, previa=20%; índice=null y veredicto `INDETERMINADO · muestra_insuficiente · N_efectivo=2 < 5`. Las cifras reemplazan el resultado anterior que pasó la cobertura global a ambas ventanas.

## Fase 4 — presentación en Sheets

`drive_v1.js` publica únicamente en el Sheet separado **Radar v1**. Las seis pestañas usan el prefijo `v1 ·`; el piloto y su Sheet no se modifican. Las tablas de publicaciones conservan orden de búsqueda y no expresan mérito. Las columnas `relevante_automatico` y `enriquecida_d6` son hechos distintos; un número de revisión manual solo se muestra si quedó registrado explícitamente.

El score se calcula con las siete dimensiones configuradas y renormaliza los pesos de las dimensiones presentes. Un valor ausente se excluye, nunca se convierte en cero. Si cobertura de dimensiones <0.6 o no hay demanda local directa suficiente, el score queda null y la hoja muestra `—` con razón. El score es provisional, no es probabilidad de éxito ni rentabilidad.

`v1 · Cómo leer esto` se genera desde `radar/v1/fields_meta.json`. Los nulos se presentan como faltantes, la ficha muestra fecha de captura y advierte que precio/stock vencen después de siete días. Las reseñas de catálogo son informativas y quedan fuera del gate R1–R6. `vendidos_texto_alcance` se marca `desconocido` cuando el payload no demuestra si el contador corresponde al listing o al catálogo.

En la captura D6, la clasificación automática incluye 8 de 10 títulos y la entrada enriquecida por Hyperbach contiene 5 publicaciones. No se presenta la selección de enriquecimiento como una revisión manual del filtro; la discrepancia aparece como advertencia y ambos conteos permanecen separados.


## Operación local y conexiones

La versión de trabajo es `codex/radar-v1-phase5a` del repositorio
`pastaalvuelo2026/radar-oportunidades-chile`. Consultar
`radar/v1/INVENTARIO_RAMAS.md` antes de cambiar de versión.
`main` conserva la versión integrada. Revisar cambios locales antes de actualizar.

Las rutas y comandos están en `radar/v1/FASE5A_LOCAL.md`.
El entorno local carga secretos desde `.secrets/radar.json`, excluido de Git.
Neon usa `DATABASE_URL` para el proyecto `mute-pine-08167549`, rama `main`,
base `neondb`, esquema `radar_v1`. Apify usa `APIFY_TOKEN` en Python y
puede consultarse desde el MCP de Codex con su propia sesión.
Google usa `GOOGLE_APPLICATION_CREDENTIALS` o `GOOGLE_SERVICE_ACCOUNT_JSON`.
La hoja Radar v1 usa `RADAR_V1_SHEET_ID`. Vercel aloja la integración Git
del proyecto en `vuelo` y queda disponible para futuras implementaciones.

La sincronización automática sigue desactivada por defecto. La migración 005
requiere aprobación antes de aplicarse. Toda prueba de escritura debe usar
el Sheet de staging indicado por el usuario. Las escrituras de producción
requieren autorización explícita. No ejecutar actores pagados sin autorización.
