# Validación adicional del Bloque 1

- Se creó una hoja separada de prueba con RADAR y CONTROL. Se escribieron dos veces cuatro fichas generadas por Python desde la muestra real de Collares mediante el conector de Google. La lectura confirmó cuatro filas únicas y un registro de control. Esta prueba usa el conector de Google, no las credenciales Python del backend.
- Python no pudo abrir una conexión directa a Neon desde el entorno local por permiso de red (OperationalError). La validación SQL aislada previa sigue vigente. No se completó la prueba integral Python-Neon-Sheets.
- Vercel rechazó configurar variables de preview por rama porque el proyecto no tiene repositorio Git conectado según su API. No se cambiaron variables de producción ni se desplegó una vista previa.
- Pendiente ejecutar el flujo integral en un entorno de prueba con acceso de red y credenciales autorizadas de Neon y Google Sheets. La rama Neon de prueba tiene expiración automática.
- 78 pruebas locales aprobadas. Producción permanece en 4978f807f6a7999adefcabfc3cac67e184888af8. Sin llamadas pagadas a Apify o IA.

## Contexto temporal del asistente — 19 de diciembre de 2026

- Los análisis nuevos guardan el instante exacto utilizado por `analyze` en `analysis_reference_at`. Las fórmulas y listas originales conservan su orden y significado.
- La proyección de lectura presenta ventanas cronológicas, límites exclusivos/inclusivos, fechas UTC y de Chile, velocidades, variaciones, fuentes y cobertura. Para análisis antiguos sin referencia registrada se muestra fecha desconocida.
- El chat consulta Neon por medio de Python. Las muestras de reseñas se limitan por publicación y captura cuando existe referencia histórica. No se reconstruyen resultados históricos.
- La ficha muestra ventanas y cifras redondeadas para visualización. Se conserva el momentum y la decisión originales.
- Se identifican capturas reutilizadas cuando coinciden los IDs de fuente en investigaciones previas disponibles. La ausencia de evidencia deja el origen sin determinar.
- Pruebas locales con fixtures y proveedor IA simulado: 53 aprobadas. `node --check public/app.js` y compilación Python correctos. Sin llamadas pagadas a IA ni Apify.
- Vercel confirmó READY en producción para el commit `42619bed0764508fce3290c5aad89c8ca300012b`, despliegue `dpl_C8yMAiCYr5tDSqYWKRQaTgjJMQC9`, con alias de producción. El portal mostró el acceso privado.
- Pendiente verificar la ficha y una conversación real desde una sesión autenticada. La prueba real del seguimiento del 26 de diciembre permanece pendiente y su programación no se modificó.

# Estado del proyecto

## Mejora del portal — temporizador y búsqueda por nombre

- Producción READY en Vercel, despliegue `dpl_4u47r1TxAndidPoZogvVA6KCtSDt`. Código sincronizado con GitHub.
- En el navegador autenticado, «perfumes» mostró cinco opciones reales con ruta e ID. No se seleccionó ninguna opción para iniciar una extracción paga.
- Se verificaron los recursos publicados y HTTP 401 para consultas anónimas. El reloj y las fases quedaron desplegados. La visualización durante una extracción completa aún requiere una ejecución real.

- El portal muestra tiempo transcurrido en números grandes y fases observadas en Neon. En categorías muestra finalistas completados sobre el total cuando el servidor lo informa.
- La búsqueda admite enlaces y nombres. Mercado Libre propone categorías oficiales con su ruta e ID. La extracción comienza cuando el usuario elige una opción.
- Consulta real de «perfumes» devolvió cinco opciones, incluida Belleza y Cuidado Personal / Perfumes (MLC1271). No se ejecutaron actores pagos en esta comprobación.
- 48 pruebas locales aprobadas con fixtures sintéticos. Sintaxis JavaScript y Python verificada.
- Pendiente verificar el flujo visual autenticado después del despliegue. El seguimiento del 26 de diciembre permanece sin cambios.

## Etapa 4 — 19 de diciembre de 2026

- Despliegue de producción READY dpl_5YudenFGQdKUDQZHwW6sXw6A5gW7. Alias mercado-libre-cl.vercel.app. Recursos estáticos disponibles, instrucciones internas HTTP 404 y datos anónimos HTTP 401.
- La consulta SQL final devolvió ocho catálogos. Una nueva compilación de comprobación autenticada quedó bloqueada por el límite diario de despliegues gratuitos de Vercel. Las pruebas autenticadas descritas abajo corresponden a la versión inmediatamente anterior a los ajustes de recuperación. El acceso temporal de verificación fue revocado.

- Portal privado en Vercel con Nueva investigación, Radar, Historial y Asistente IA. La interfaz utiliza los endpoints protegidos del portal y conserva el motor comercial y las cuatro tablas.
- Sesiones firmadas con cookie Secure, HttpOnly y SameSite Strict. Las mutaciones verifican el origen. Se configuraron secretos de sesión y acceso en Vercel. Para iniciar sesión, establecer un valor propio de al menos 16 caracteres en WEB_ACCESS_PASSWORD y redesplegar. El valor generado es secreto.
- Prueba real de acceso en Vercel con HTTP 401 sin sesión y HTTP 403 para un origen ajeno. Lecturas autenticadas de Radar, detalle e historial correctas.
- Producto MLC80867943: investigación 1e3cfc1d-fb20-4d47-aa44-f7e7a89432a3 completa, Sheets publicado, USD 0,081450. Repetición 683d3297-dab0-4a49-b0ca-a7df8436f0f3 completa, USD 0.
- Categoría MLC434767: investigación a86cffc0-4d5d-4379-88c4-6bd04e52e5d1 inicialmente parcial por tiempo. La recuperación del mismo ID terminó con cinco finalistas y USD 0,112600 acumulados. El primer intento registró USD 0,110600. El segundo añadió USD 0,002000. No se excedió USD 2.
- Google Sheets RADAR verificado con siete catálogos únicos, una fila para MLC80867943. CONTROL conserva el historial. La recuperación por ID reutiliza los datos disponibles.
- Pruebas de producción y regresión ejecutadas. La compilación de pruebas aprobó 38 pruebas con fixtures sintéticos, incluidas 29 pruebas anteriores y 9 nuevas. Las otras 6 pruebas antiguas de validación de actores pasaron en el entorno local antes de la mejora, pero no se reejecutaron en Vercel porque sus módulos auxiliares no estaban versionados allí.
- Chat implementado con proveedor único, validación de modelo, contexto limitado y contabilidad separada. No se configuraron credenciales ni presupuesto de IA. La respuesta real del LLM queda pendiente de autorización y configuración en Vercel. No se incurrió en gasto de IA.
- Diseño adaptable con reglas CSS para móvil. La verificación visual en un dispositivo móvil real queda pendiente.
- La prueba histórica de la Etapa 3 sigue pendiente del 26 de diciembre. Se conservó su programación. No se adelantó la comparación.

## Compatibilidad del enriquecimiento — verificada el 19 de diciembre de 2026

- Revisados `agent.py`, `analysis_product.py` y `schema.sql`. El motor sigue recibiendo únicamente publicaciones de su catálogo. La muestra directa permanece separada en `market_context`; no se incorpora a precios, vendedores, demanda o momentum del producto.
- El motor reutiliza Trends histórico disponible. Las consultas nuevas por concepto quedan separadas, y el contexto de categoría nunca alimenta el timing del producto. La competencia por concepto utiliza claves propias y admite las claves anteriores sin invalidarlas.
- Se creó la línea base metodológica `contexto-concepto-v1` en la investigación `5fb6dc18-19db-4460-b10d-5a8dcf9359d4` para los tres catálogos. El diagnóstico anterior sirve para comparar calidad de fuentes. Sus capturas no son comparables temporalmente con la nueva metodología.
- La última repetición real completó los tres contextos con USD 0 adicionales y cero filas nuevas en raw_results. Evidencia resumida en `evidence/market_compatibility_20261219.json`.
- 35 pruebas aprobadas. Se mantienen el esquema de cuatro tablas y el seguimiento programado del 26 de diciembre sin cambios.

## Mejora puntual — competencia y Trends Chile, 19 de diciembre de 2026

- Desplegada en Vercel `dpl_Dd9PPTcfTZqEkbnp954JC84hMXC8`. Se conservan las cuatro tablas, RADAR/CONTROL y el disparador del 26 de diciembre.
- La validación reutilizó la categoría de peluquería y los catálogos MLC27236999 (Petpal), MLC49040540 (KOBA) y MLC59015271 (USB). Comparten el concepto cortadora de pelo para mascotas. Sus publicaciones y muestras de catálogo permanecen separadas.
- Antes, las búsquedas filtradas aportaban 7, 3 y 10 publicaciones comparables respectivamente, sin IDs de vendedor en esos resultados. Después, una muestra compartida de 43 publicaciones únicas permitió identificar 37 vendedores. Concentración observada del primero 6,98% y de los tres primeros 16,28%, sobre publicaciones identificadas. No representa el mercado completo.
- Precio mínimo/mediano/máximo de la muestra directa: CLP 5.640 / 17.565 / 89.990. Full 16,67% de 42 con dato. Patrocinio 0% de 43 con dato. En cada catálogo se observó una publicación, información insuficiente para inferir concentración del catálogo.
- Tres términos naturales en Chile, 90 días y 12 meses. Ninguna serie específica tuvo cobertura suficiente. Como contexto de categoría, “peluquería canina” fue estable en 12 meses con 52/53 puntos informados. A 90 días, 16/92 puntos y resultado no evaluable. Los índices son relativos.
- Costos reales de validación: `2e1df6e8-2dc6-4778-8dcd-a3fb4fa0642b` USD 0,000150, `72159129-7d83-4e51-acfb-08ae57c356ee` USD 0,093650, `e0b7e0be-c53e-4149-9910-4276953bec8a` y `d5680c9e-fc46-4ff1-92f3-00898bdd3c1c` USD 0. Total adicional USD 0,093800. Acumulado mensual observado USD 0,944300.
- Repetición verificada sin nuevas extracciones ni reservas. RADAR contiene una fila por cada uno de los tres catálogos. Evidencia resumida en `evidence/market_context_20261219.json`; originales en `raw_results`.
- 34 pruebas unitarias y de regresión aprobadas. Los conceptos no reconocidos por el vocabulario controlado quedan sin evaluar. No se modificaron los cálculos de demanda, reseñas, momentum, selección ni seguimiento histórico.

## Etapa 3 — seguimiento histórico preparado, 19 de diciembre de 2026

- Base real de los cinco finalistas: investigación `036bb135-cd51-4256-8bad-c707bbb79c37`, categoría MLC434767. Neon informó término `2026-12-19T04:41:22.272Z` y elegibilidad `2026-12-26T04:41:22.272Z` (26 de diciembre, 01:41 en Chile).
- Catálogos preparados: MLC27236999, MLC22659863, MLC49040540, MLC59015271 y MLC29769407.
- Seguimiento por ID mediante `POST /api/research` con `{"followup_of":"036bb135-cd51-4256-8bad-c707bbb79c37"}`. `dry_run:true` consulta el plan sin extraer. CLI equivalente `python agent.py --followup ID [--dry-run]`.
- Antes del plazo se devuelve `not_due` sin crear investigación ni ejecutar actores. El ID de seguimiento es determinista para la base y permite reintentar una ejecución parcial. Se conservan originales y capturas; la segunda solicitud completa reutiliza el resultado.
- Se comparan muestras de ranking, vendedores y precios con alcance compatible. Las reseñas nuevas son IDs observados en la captura actual y ausentes de la anterior, aunque pueden haber sido publicadas antes. Los vendedores observados por primera vez no son necesariamente nuevos.
- Se conserva el texto de vendidos por publicación cuando su alcance es verificable. Trends compara concepto y período de Chile, sin restar índices normalizados independientemente.
- Los actores disponibles no han demostrado cobertura exhaustiva de las tres ventanas. Sin auditoría vinculada a la captura y al menos 30 reseñas chilenas en 60 días, el momentum queda provisional o no evaluable. La etapa comercial permanece como hipótesis y puede ser no evaluable.
- Umbrales configurables mediante `MOMENTUM_THRESHOLD_PCT` y `MIN_CL_REVIEWS_60D`. El límite compartido es USD 2 y el mensual USD 100.
- Pruebas locales con fixtures sintéticos y regresión aprobadas. No se han adelantado fechas ni efectuado la comparación real de siete días. El gasto mensual observado en Neon a las 10:04 UTC fue USD 0,850500, incluidas reservas.
- El backend Vercel READY `dpl_2P23yZi6LPRQPwq9Eqbpa6BVdej3` respondió al plan autenticado con los cinco catálogos, `eligible:false` y `network_extractions:false`. La prueba se ejecutó desde una compilación temporal que terminó deliberadamente sin promoverse.
- Neon confirmó cero investigaciones y USD 0 adicionales para el seguimiento de esa base tras el dry-run.
- Se preparó un disparador protegido en Vercel para el 26 de diciembre a partir de las 05:00 UTC, con reintentos limitados al 27 y 28. El código bloquea ejecuciones fuera de esos días de 2026. La ejecución completa se reutiliza sin extracciones nuevas. Tras esa fecha la configuración queda inactiva hasta retirarla del proyecto.
- Despliegue de producción READY `dpl_6p9unysRnauvpJsVnkqjRPaikEkK`. El disparador respondió HTTP 401 sin autorización y `outside_schedule` con autorización antes del plazo. La ejecución programada todavía no se ha observado.
- 28 pruebas unitarias y de regresión aprobadas con datos sintéticos. La prueba real de comparación, deduplicación y publicación queda pendiente del plazo de siete días.

### Pendiente de aceptación real

Ejecutar el seguimiento después del plazo indicado y verificar en Neon y Sheets las capturas, la repetición sin duplicados y el costo real. Documentar el resultado efectivo antes de cerrar la etapa. No avanzar a una etapa posterior.

## Etapa 2 — validación técnica, 19 de diciembre de 2026

- Se amplió el backend existente para categorías, con selección determinista de hasta cinco catálogos.
- Descubrimiento Gangary y muestra Omkar de hasta 50 publicaciones. Ranking y posición de listado se conservan por separado.
- Una investigación comparte el límite USD 2 entre descubrimiento y finalistas. Límite mensual USD 100.
- Recuperación por ID mediante POST con run_id o CLI con --resume. Los originales permanecen en las cuatro tablas existentes.
- Seis pruebas unitarias con fixtures sintéticos aprobadas. Sintaxis de cinco módulos verificada.
- Prueba real con [Artículos de Peluquería](https://listado.mercadolibre.cl/animales-mascotas/perros/estetica-cuidado/articulos-peluqueria), categoría MLC434767. Gangary devolvió 20 entradas y Omkar 50 publicaciones. La muestra inicial Omkar por ID devolvió cero; se corrigió para utilizar el enlace de listado y se conservaron ambas capturas.
- La investigación inicial eb3dfe24-3065-4629-b84a-4e85c03456c2 quedó parcial por tiempo. La reserva de Trends se liquidó con el costo informado de su ejecución fallida. La recuperación por ID completó los cinco finalistas.
- Costo inicial USD 0,050800, recuperación USD 0,000050. Total categoría USD 0,050850. Las repeticiones completas no generaron gasto adicional. Reservas pendientes USD 0.
- Investigación corregida dd95194b-4e89-498a-af3d-693416f27bbc. Repeticiones con enlace de listado 116d2d93-2735-4102-8b19-76ff2c9a9698, 0ea6e13d-1ebe-43da-bf14-f44f069efc0c y 036bb135-cd51-4256-8bad-c707bbb79c37. Todas completas y USD 0.
- Cinco catálogos distintos en RADAR, todos En seguimiento. Momentum observado provisional cuando hay ventanas comparables. Momentum validado no evaluable por cobertura histórica no demostrada.
- Regresión individual MLC80867943 completada y publicada desde Vercel, investigación 21a7fbd3-6dc1-470c-8095-142ea2fb18f0, costo USD 0.
- Acumulado conocido USD 0,850500. Neon informó USD 0,850500 en el mes con reservas incluidas. Los costos son los registrados por la API de Apify.
- Pruebas autenticadas iniciadas desde Vercel mediante compilaciones temporales. Estas compilaciones de prueba no produjeron salida estática; se restauró el backend Python normal.

## Etapa 1 — 19 de diciembre de 2026

Vercel mercado-libre-cl y Neon dedicado lucky-mud-58034422 conservados. Backend Python sin interfaz. Tablas existentes: research_runs, raw_results, listing_snapshots y review_events.

### Prueba directa desde Vercel

Producto [MLC80867943](https://www.mercadolibre.cl/p/MLC80867943), ausente en Neon antes de la prueba. El endpoint /api/research sin autorización respondió HTTP 401. Las dos solicitudes autenticadas se ejecutaron en Vercel contra el backend desplegado. Apify y Google Sheets fueron llamados por Python.

| Investigación | Estado | Costo adicional USD | Sheets |
|---|---|---:|---|
| a8cbff4f-f988-4784-b1c0-68f58fca4dad | parcial | 0,031150 | Falló por cuadrícula de 26 columnas |
| c7c0b002-23e1-4867-8578-20af5f4df5fd | completa | 0,000000 | Publicada por Python |
| c723b715-0d1d-4304-b12e-4ed88a836c09 | completa | 0,000000 | Repetición con código corregido |

Se amplió la cuadrícula de RADAR y CONTROL a 52 columnas como configuración inicial. El código comprueba y amplía cuadrículas insuficientes antes de escribir. Las ejecuciones posteriores reutilizaron los cinco resultados originales, sin nuevos actores. Se verificaron 5 raw_results, 3 listing_snapshots (2 publicaciones de fuentes distintas y 1 variante), 4 review_events con 4 IDs distintos y una sola fila del catálogo en RADAR. CONTROL contiene las ejecuciones completas.

| Fuente | ID Apify |
|---|---|
| Producto | 7pevkZ3RRgzch3Na5 |
| Competencia | Aw8ffeqV7bC9h3Uqh |
| Reseñas | m2bvcsvHtasgJAQ8M |
| Ranking | Fm7rDMsO6EduVVGiC |
| Trends | jdZYlWfXaZqurFGBA |

Costo nuevo USD 0,031150. Acumulado conocido USD 0,799650 sobre USD 0,768500 previamente documentados. Límites configurados USD 2 por investigación y USD 100 mensuales. Sin contratación adicional.

### Calidad comercial

Reseñas chilenas observadas 4, 0 y 0 en los tres períodos de 30 días. Cobertura no demostrada. Momentum observado y validado no evaluables. Demanda amarilla con confianza baja, competencia y timing no evaluables. Decisión En seguimiento. No se infieren ventas exactas. Trends sin puntos útiles y vendedores incompletos.

### Antecedentes

Las etapas 0 y 0B validaron actores con limitaciones de cobertura. El piloto MLC29340570 quedó En seguimiento. Para MLC24434232 se verificó conexión Neon y reutilización de cinco capturas; inicialmente faltaban credenciales de escritura autónoma.

Etapa 1 cerrada. Etapa 2 autorizada y validada en la prueba descrita arriba. No se implementó interfaz.

Despliegue final Vercel dpl_273P7hihEWYVw36mbgXYApMnJMhD. Estado READY y endpoint sin autorización HTTP 401. La prueba de la versión corregida respondió HTTP 200. La identidad de la hoja se configura mediante SPREADSHEET_ID en Vercel.

**Cierre técnico de Etapa 1 verificado.** Las solicitudes de prueba se iniciaron desde Vercel mediante una tarea temporal de compilación. Esas compilaciones de prueba no generaron salida estática y se restauró el despliegue Python normal. El endpoint respondió HTTP 200 durante la prueba corregida y HTTP 401 sin autorización después de restaurar producción. La publicación de datos en Sheets se hizo desde Python. La configuración inicial de columnas se realizó por separado.
## Corrección preparada para ventas visibles

- El análisis reconoce el subtítulo visible y el contador numérico de Apify. El alcance se indica como catálogo cuando la fuente identifica el catálogo. El contador no representa ventas mensuales.
- El motor solo normaliza publicaciones del catálogo investigado. Las filas ajenas de la búsqueda de competencia quedan en el registro original y no forman parte de la mediana del producto.
- Las fuentes pueden reutilizar capturas vigentes. La fecha del run de Apify no acredita por sí sola la frescura de origen.


## Auditoría de Squishys y corrección de trazabilidad — 20-12-2026

- Lectura exclusiva en Neon dedicado `lucky-mud-58034422`, sin modificar capturas ni ejecutar actores. Producto MLC2097460530: `4qWEssmJaGaM6NH6z` (19:48:17 UTC), publicación MLC2104369723, subtítulo «Nuevo | +50 vendidos», sold_quantity=50, seller_sales=+1000 (vendedor, NO producto), precio CLP 40.657.
- Competencia `vSSvAefjNiiltQu61` (19:48:22.968 UTC): 10 resultados, solo uno del catálogo exacto, misma publicación, CLP 40.656, sin subtítulo ni vendedor. Las otras nueve filas (incluidas brocas y ramen) no se normalizaron. En listing_snapshots hay dos capturas de la misma publicación; la posterior ocultaba el subtítulo y el vendedor de la primera. La mediana original CLP 40.656 no fue contaminada. Se conserva la mediana y se recupera evidencia de ventas y vendedor únicamente de fuentes utilizadas con identidad exacta. Alcance «publicación observada (catálogo identificado)», no agregado del catálogo.
- Reseñas `EGhh0qprQuAqHRdXR` (19:48:28.383 UTC): cinco IDs únicos, país CL, fechas publicadas entre 27-09 y 12-11-2026. Resultado original [0,1,4] (reciente primero); cobertura no demostrada; momentum no evaluable. No convertir vendidos en ventas mensuales.
- Categoría MLC433036: ranking `kC5miwGX7HOjyCKED` devolvió `ok:false,error:blocked`, sin posiciones oficiales. Muestra `afbSSXw6lxubNA7BS`: 50 publicaciones, 29 con contador visible. Barra mantequilla MLC76069720/MLC4601882094: 5000 informado, posición de listado 15; pack 10 MLC75244427: 1000 informado, posición de listado 2; ambos fuera de los cinco finalistas. No se altera selección determinística; se añade resumen de actividad de la muestra y se marca el ranking no disponible. Los contadores numéricos se etiquetan como valores de fuente, sin inferir exactitud ni período.
- Investigaciones reales anteriores fb3c8417-cdd2-412a-a752-f1aed3ca6a19 (USD 0,0234) y e82fb947-7c9a-41e9-941b-05a118d2a477 (USD 0) reutilizaron los mismos IDs de fuente. Captura de categoría no equivale a ranking oficial. El concepto del título inglés del catálogo no se identifica con confianza; competencia directa sigue no evaluable. Competencia exacta: una publicación y un vendedor observado, no cobertura completa ni monopolio.
- Se distingue extracción nueva de caché en nuevas referencias de fuente y se conservan fechas. La fecha de obtención del actor no garantiza frescura del dato original. Para fuentes históricas sin marca, adquisición desconocida. No se reescriben resultados históricos.
- Pruebas en copia aislada de la rama (se preservó el proyecto local): 54 pruebas base y 56 tras las correcciones, todas aprobadas; sintaxis JavaScript aprobada. Replay de proyecciones JSON de los cinco runs reales leídos de Neon: +50 vendidos, CLP 40.656, 1 vendedor, [0,1,4], momentum no evaluable, 50/29 publicaciones y ranking bloqueado. Costo adicional Apify/IA USD 0. Verificación autenticada de investigación nueva pendiente a petición del usuario; no se simuló una ejecución de producción. Se conservan programación de seguimiento del 26-12-2026, fórmulas de reseñas/momentum, cuatro tablas, autenticación, presupuesto y Sheets.


## Descubrimiento v2 y evidencia temporal auxiliar — 20-12-2026

- Política versionada `ranking-ventas-resenas-v2`: respeta ranking oficial válido; cuando faltan plazas, reserva hasta tres para contadores positivos observados de publicaciones con catálogo identificado y completa con reseñas, valoraciones y orden de listado. No suma vendedores/variantes, no usa seller_sales, no excluye por falta de información, no interpreta vendidos como ventas recientes. Los desempates se mantienen determinísticos. Se preserva el método v1 para recuperar investigaciones antiguas; cada ejecución registra el plan y sus fuentes antes de enriquecer. No se altera el seguimiento.
- Reproducción offline con las respuestas originales leídas en Neon: ranking `kC5miwGX7HOjyCKED` bloqueado; muestra `afbSSXw6lxubNA7BS` de 50 publicaciones. V1 coincide exactamente con los cinco catálogos históricos: MLC2100277169, MLC2097460530, MLC63098567, MLC86631432, MLC75982967. V2 elige MLC76069720 (barra mantequilla, 5000 informado), MLC78450738 (manteca viral, 1000), MLC75244427 (pack 10, 1000), MLC2100277169 y MLC2097460530. En la captura no se informa número de reseñas, de modo que los dos últimos entran por valoración y orden disponible. Esto es selección para investigar, no recomendación validada.
- Evidencia temporal auxiliar: solo sobre las reseñas chilenas fechadas de la captura ya utilizada y con identidad del catálogo comprobada. La fecha de creación de publicación continúa desconocida; no se deduce de la fecha de reseña ni del actor. Replay real del run EGhh0qprQuAqHRdXR para MLC2097460530: reseña chilena más antigua observada 2026-09-27T01:45:32Z, 5 reseñas CL en la captura, sin cobertura demostrada. No se recalculan análisis históricos.
- Actor candidato `khadinakbar/mercadolibre-all-in-one-scraper`: esquema https://apify.com/khadinakbar/mercadolibre-all-in-one-scraper/output-schema declara dateCreated y lastUpdated opcionales; ejemplo del desarrollador contiene dateCreated=null. Precio https://apify.com/khadinakbar/mercadolibre-all-in-one-scraper/pricing: USD 0,005/detalle en Free, más infraestructura y proxies. `agent.verify_pricing` rechaza PPE con uso de plataforma cobrado al usuario; no se retiró esta protección. No existe token Apify local y no se exportaron secretos de Vercel. No se ejecutó, no se aprobó ni se incorporó el actor. Pendiente: confirmar un modelo de cobro que cumpla el tope efectivo, consultar metadatos autenticados sin exponer credenciales y probar hasta tres publicaciones MLC (p. ej. MLC4601882094, MLC2104369723 y una publicación consolidada), sin reseñas complementarias. Si devuelve fecha nula o ID incorrecto, no usarla. 
- 56 pruebas previas y 8 nuevas (64 aprobadas), sintaxis JS válida, replay de capturas reales sin nuevas extracciones ni escrituras a Neon, costo adicional Apify/IA USD 0. Pendiente una investigación autenticada real con la nueva versión. Sin cambios en fórmulas de demanda, momentum, reglas de decisión, Neon/Sheets, configuración de proveedores, presupuestos, autenticación o seguimiento 26-12.

## Prueba aislada del actor alternativo para antigüedad de publicación — 20 de diciembre de 2026

- Actor `khadinakbar/mercadolibre-all-in-one-scraper` (ID `CHDGZanvPaNCXqkc9`). Se probó directamente en Apify Console, fuera del motor y de Neon/Sheets, con `mode=product`, Chile, máximo un resultado, sin reseñas ni monitor, 1 GB, timeout de 90 s y máximo USD 0,10 por ejecución. La ficha del actor declara que el máximo por ejecución incluye consumo de plataforma; la tarifa combina eventos y uso de plataforma. No se cambia la protección presupuestaria existente del agente.
- Publicación `MLC4601882094`: run [fjH4RXDo00a6Caa3B](https://console.apify.com/actors/CHDGZanvPaNCXqkc9/runs/fjH4RXDo00a6Caa3B#log), 18:51 Chile, duró 9 s según consola, `UPSTREAM_FAILED`, 0 registros; costo mostrado USD 0,001 (redondeado).
- Catálogo `MLC76069720` (URL directa y proxy residencial Chile): run [s2FraeTz5NAc8gQ5Z](https://console.apify.com/actors/CHDGZanvPaNCXqkc9/runs/s2FraeTz5NAc8gQ5Z#log), 18:52 Chile, duró 1 s, `UPSTREAM_FAILED`, 0 registros; costo mostrado USD 0,000 (redondeado). Ambas ejecuciones registraron el evento de inicio USD 0,00005 cada una más consumo de plataforma; no se cobraron filas de resultados. Total mostrado aproximadamente USD 0,001; precisión exacta no disponible en la consola.
- Ambos logs indican que ninguna ruta obtuvo una página de producto genuina, incluso con reintentos. El actor no aportó `dateCreated`, `lastUpdated` ni otros datos nuevos verificables. No implica que tales campos nunca existan; el actor queda no validado para este propósito. Los logs y entradas originales permanecen en Apify en los IDs mencionados.
- No se integra el actor ni se cambia código, capturas anteriores, fórmulas, caché, presupuesto o seguimiento del 26 de diciembre. La fecha de la reseña más antigua observada sigue siendo solo evidencia temporal parcial, no fecha de creación de la publicación.

## Corrección de rutas de categoría — 20-12-2026

- Investigación `93f36bc3-5e48-49f0-b2da-716ea2838a34`: 50 publicaciones guardadas, error ValueError durante la resolución de categoría. Costo registrado USD 0,000050.
- La ruta oficial contiene «e» en «Juguetes Antiestrés e Ingenio». La URL omite la conjunción. Se normaliza también «e» al comparar rutas y se conserva la verificación contra el árbol oficial.
- Prueba de lectura del árbol oficial con MLC433036: la URL investigada resuelve a MLC12037, la categoría padre. El enlace no identifica exclusivamente la hoja Squishys. Las muestras pueden contener otras subcategorías.
- 66 pruebas locales aprobadas, incluyendo dos casos nuevos con fixtures. Sin llamadas pagadas ni cambios en fórmulas, presupuestos o seguimiento del 26 de diciembre.
- Pendiente recuperar la investigación real desde el portal después del despliegue y verificar selección y publicación en Sheets.
# Evaluación local del Bloque 1 — ampliación de selección

- Base verificada `4978f807f6a7999adefcabfc3cac67e184888af8`, rama `codex/radar-commercial-intelligence-extension`.
- Auditoría opcional de selección integrada en el resumen y portal mediante `FEATURE_SELECTION_AUDIT=true`. Por defecto permanece desactivada. No cambia la selección V2.
- `selection_audit.py` incorpora identidad tipada y una previsualización V3 en memoria. La previsualización no inicia investigaciones ni escribe en Neon.
- Muestra real de Collares `128957dd-b27f-4a50-a3f3-7005f83bea54`, leída de Neon. Con las columnas de identidad y contador de la muestra y ranking bloqueado, V2 seleccionó dos catálogos y la previsualización V3 cinco identidades, cuatro publicaciones y un catálogo. No son resultados de investigaciones nuevas.
- 72 pruebas locales aprobadas y sintaxis JavaScript verificada. En Windows fue necesario usar `tzdata`, ya disponible en las dependencias locales. Sin llamadas pagadas.
- Pendiente del Bloque 1: conectar la identidad de publicación al motor de investigación, recuperación, caché, portal, Sheets y seguimiento. La previsualización aún no habilita análisis por publicación en producción. Los identificadores de catálogo obligatorios y las consultas actuales necesitan un diseño de persistencia compatible antes de activar V3.
- Propuesta de persistencia: conservar las cuatro tablas y agregar campos tipados de identidad donde sea necesario. Evaluar nulabilidad de `catalog_id`, claves de reseñas por alcance e índices separados. Validar compatibilidad con el código anterior en una base aislada antes de cualquier migración autorizada. No reutilizar un ID de publicación como catálogo.
- Reversión de la auditoría mediante la bandera o reversión del código. No se modificaron datos, configuración, despliegues ni el seguimiento programado.
# Continuación del Bloque 1 — integración local

- `FEATURE_LISTING_ANALYSIS=true` habilita V3 para investigaciones nuevas de categoría y fichas parciales de publicación basadas en la muestra. Desactivada por defecto. Los planes anteriores permanecen fijados.
- Las fichas distinguen `listing:MLC...` de catálogos. El portal y Sheets usan esa clave para evitar colisiones. Las reseñas de publicación siguen sin verificar y su momentum queda no evaluable.
- El enlace directo reutiliza exclusivamente una muestra de categoría vigente con ID exacto. Si falta, informa el bloqueo. No hay actor de reseñas por publicación validado.
- Se agregó recuperación por ID y seguimiento parcial desde una muestra posterior comparable, cuando exista. Las comparaciones de publicaciones conservan alcance y no estiman ventas mensuales.
- La migración propuesta `migrations/001_listing_subject.sql` permite investigaciones directas sin catálogo. No se ejecutó. Requiere validación en una rama Neon aislada y autorización antes de producción. El flujo de categoría guarda sus fichas en el JSON de la investigación existente.
- Pendiente verificar la migración, integración real con Neon/Sheets y seguimiento con una captura posterior. No se realizaron llamadas pagadas. Mantener ambas banderas desactivadas hasta completar esas verificaciones.
- Reversión mediante desactivación de `FEATURE_LISTING_ANALYSIS` y `FEATURE_SELECTION_AUDIT`. Si se aplica la migración posteriormente, conservar las columnas y datos para mantener trazabilidad.

# Pruebas del Bloque 1 en Neon aislado

- Comprobación adicional con Google Sheets simulado mediante un servicio local de pruebas. Dos publicaciones con la misma clave conservaron una fila en RADAR y CONTROL, usando `RAW`. Batería actualizada a 78 pruebas aprobadas. La integración real de Google Sheets sigue pendiente.

- Se creó `test-radar-pr12-20261222` desde `main` en el proyecto `mercado-libre-cl`. La migración se aplicó únicamente a esa rama de prueba.
- Se verificaron inserciones de catálogo y publicación y el rechazo de identidad inválida mediante transacciones con reversión de fixtures. La rama conservó 44 investigaciones y cero filas de prueba persistidas.
- Se ejecutó la consulta de proyección del portal sobre un fixture transitorio en Neon. Correcta. El fixture fue revertido.
- Con las columnas de la muestra real de Collares, V2 seleccionó 2 catálogos y V3 4 publicaciones y 1 catálogo. Las fichas de publicación mantuvieron momentum no evaluable.
- 77 pruebas locales aprobadas, compilación Python y sintaxis JavaScript correctas. No se ejecutaron actores ni llamadas pagadas de IA.
- La rama Neon de prueba tiene expiración automática. Se intentó configurar suspensión a 60 segundos y el plan rechazó ese ajuste; se creó con la configuración permitida.
- Pendientes: prueba del flujo Python completo contra Neon aislado y Google Sheets de prueba, recuperación y seguimiento con una captura posterior real. No se escribió en Sheets de producción.
- Vercel producción seguía en `4978f807f6a7999adefcabfc3cac67e184888af8` en el momento de la verificación. No se fusionó ni desplegó el PR.


## Publicación por fases del PR 12

- Primera fase con FEATURE_LISTING_ANALYSIS y FEATURE_SELECTION_AUDIT desactivadas por defecto. Se conserva el enrutamiento anterior con las funciones apagadas. No se aplica la migración en esta fase.
- Preview aislada de validación con Python y Neon probó la ficha parcial, el mismo ID al repetir, la consulta de detalle y la planificación de seguimiento con reversión. La publicación en Sheets estuvo simulada. La rama temporal de Neon expiró.
- La integración de producción con Sheets se reutiliza sin reconfigurar credenciales. Quedan pendientes la activación de publicaciones, su escritura real desde Python y la comparación histórica del 26 de diciembre.
- Reversión de la primera fase mediante el despliegue anterior de mercado-libre-cl, commit 4978f807. Sin nuevas consultas pagadas.

## Activación por fases de identidad de publicación

- Auditoría habilitada en mercado-libre-cl, despliegue dpl_GKyv4yPBtpJyF5n6TtYgjtv6Ez9w. Portal y sesión HTTP 200, radar privado HTTP 401 sin sesión. La primera fase pasó 81 pruebas.
- Migración 001_listing_subject.sql autorizada y aplicada en main de Neon dentro de una transacción. Se conservaron las 44 investigaciones previas con catálogo. Siguen las cuatro tablas.
- Se incluye la identidad de publicación en Historial y en el detalle de selección. La consulta de Historial se verificó en Neon con 26 registros visibles. Sintaxis de app.js verificada.
- La selección V3 se controla mediante FEATURE_LISTING_ANALYSIS. Desactivar esa variable y redesplegar detiene la selección nueva, manteniendo el esquema y los planes guardados. FEATURE_SELECTION_AUDIT controla el detalle.
- La publicación MLC2843366478 no aparecía en las muestras de categoría guardadas al comprobarla. El flujo directo requiere una muestra vigente sin catálogo. Prueba integral de una nueva categoría en producción, escritura de las nuevas fichas en Sheets y seguimiento posterior pendientes. No se alteró el calendario del 26 de diciembre.

## Ampliación de reseñas por publicación — 22-12-2026

- Se reutiliza Juanoox por ID exacto de publicación. Las claves internas `listing:MLC...` separan las reseñas de los catálogos en las cuatro tablas existentes. No se modifican capturas históricas.
- La muestra de Apify VXyVtU6vvl2aXY8ne contenía 10 reseñas con productId MLC1483561375, fecha e identificador. El límite de la prueba no demuestra cobertura. La prueba 1XnW0HfdoZvOKCURZ de MLCU5169663077 no autoriza mezclar sus reseñas con las de una publicación.
- El enriquecimiento opcional usa FEATURE_LISTING_REVIEWS, caché de 6 horas, reserva del presupuesto compartido y límite de cobro del actor. Las fichas y el portal distinguen fuente, captura y alcance. No se valida momentum sin prueba de cobertura.
- Pruebas locales con fixtures y dobles de servicios, sin llamadas pagadas durante esta implementación. La verificación integral en producción queda pendiente de una investigación explícita.
- La selección, fórmulas de catálogo, esquema, Google Sheets y seguimiento del 26 de diciembre se conservan.

### Publicación de la ampliación de reseñas

- PR 15 integrado en main mediante 6231d349b8791b35d3f885b8fd0c369e53d41c20. Preview dpl_F7PkZtoVLPsUZH91bkitGoYQFk3W: 90 pruebas aprobadas. Se corrigió una regresión de la prueba de identidad antes de integrar.
- Vercel producción dpl_33sQNjH3cZ7UAUzrnatMKVWaU4Mm en estado READY, dominio mercado-libre-cl.vercel.app. FEATURE_LISTING_REVIEWS activada en producción.
- No se ejecutó una investigación pagada adicional en producción durante el despliegue. Queda pendiente comprobar una investigación iniciada por el usuario, publicación en Sheets y reutilización de caché. El ranking depende de la respuesta del actor y permanece desconocido si no identifica la publicación.

### Actualización del Radar tras pérdida de respuesta

- El portal vuelve a consultar las fichas al abrir Radar o regresar a esa pestaña. Ante pérdida de respuesta consulta el estado existente por GET y actualiza la vista al finalizar, sin repetir extracciones.
- Caso Collares be44e538-e64a-4718-a40a-fa217cc74350: Neon contiene cinco fichas con reseñas por publicación, con cobertura no demostrada. El ranking sigue sin evidencia verificable.
- Prueba local de interfaz con respuestas simuladas y comprobación de sintaxis JavaScript. Sin llamadas pagadas ni cambios de esquema.

### 23 de diciembre de 2026 · Recuperación y título de publicación

- Modo explícito por título con Omkar Chile, hasta 20 resultados, confirmación por ID, caché 24 h y tope USD 0,25 para buscar. Las opciones no inician análisis por sí solas. Los enlaces y el predictor de categoría conservan el flujo anterior. Los intentos idénticos sin captura se bloquean el resto del día UTC para evitar cobros repetidos.
- Consultas GET de recuperación tras pérdida de respuesta. Se bloquea el envío mientras se verifica, se conserva el ID observado en la pestaña y se guardan resultados por publicación finalista. La recuperación automática solo consulta el estado. Una ejecución parcial puede necesitar recuperación manual en Historial.
- Lectura real de Neon, investigación 083d1714-2122-4821-a130-8d7097284c05. El catálogo MLC2120936103 recupera de la muestra cBOLkOU7FdxPLAa2t la publicación MLC3309033274, Pack 10 Cadenas De 2mm Acero Plateado, CLP 5480. Precio puntual separado de mediana. Collar Luna y Sol MLC4480640948 conserva [2,6,1]. Sin escrituras sobre esas investigaciones.
- Pruebas en Vercel de la rama bcb9391, 95 Python aprobadas, sintaxis JS y recuperación simulada aprobadas. Localmente falta la dependencia Google para una prueba y no está disponible el binario de Chromium. Se añadió otra prueba con DOM simulado para el flujo título / elección / corte de red, y un control adicional de sitio MLC.
- Pendientes prueba real del nuevo modo con Apify y validación en Safari móvil. Sin llamadas pagadas a Apify o IA. Sin migraciones ni cambios de Sheets, fórmulas o seguimiento del 26.


### 23 de diciembre de 2026 — Pruebas reales de publicación y título (05:54–05:57 Chile)

Autorización USD 1 total. Ocho ejecuciones reales, costo acumulado USD 0,036750; saldo USD 0,963250. Se ejecutaron tres tandas: primera máximo USD 0,80; segunda máximo USD 0,50 después de liquidar la primera; tercera máximo USD 0,20 tras liquidar ambas. Todos los runs confirmaron maxTotalChargeUsd y estado SUCCEEDED; cero filas no implica éxito comercial. Gasto registrado separadamente en Neon research_runs 62819c3e-3c5a-4f3d-89f4-886dfd71c8d5, kind=actor_validation, reserva 0. Sin actualización de capturas originales ni de hojas comerciales. Datasets originales en Apify sujetos a retención del servicio.

| Prueba | Run | Dataset | Filas | USD |
|---|---|---|---:|---:|
| Juanoox: Collar y cadena galvanizada | dZt8LV2M5zZjeKDO6 | z7ercr2hVafPwkcCm | 9 | 0.00550 |
| Omkar reseñas: Collar y cadena galvanizada | 8ezNkjgbstIuKIHdU | bqeTDuMW2eMVNb1st | 0 | 0.00005 |
| Omkar búsqueda Cuban Link | rsORzs3Mr6UqBg3NH | D9choAPDoNPt86vWS | 20 | 0.01805 |
| Omkar detalle: Collar y cadena galvanizada | kunOnTVr3F9twfdr1 | qO9MTefwyqGVLKKv9 | 0 | 0.00005 |
| Juanoox: Cuban Link URL completa | UJVrLqtwRopHfhGRo | PRddPwFhF78A2kPdY | 11 | 0.00650 |
| Omkar reseñas: Cuban Link | wqLZTAZjXFDL7OPJy | 3Atm4OkVeueKben1e | 0 | 0.00005 |
| Omkar detalle: Cuban Link | KJudv60sUshbpY6wF | ToUx1VyeeSDFl3cxI | 0 | 0.00005 |
| Juanoox: Cuban Link URL corta y MLCU | ASe8j2xMbACo1hpdN | Nb8mRtJESdLQenCzE | 11 | 0.00650 |

- Juanoox: publicación MLC4480640948 (Collar Luna y Sol), 9 IDs únicos con país de autor CL y fechas exactas. Neon ya conserva 9 IDs únicos. Ventanas recientes primero [2,6,1], variaciones -66,7% y +500%, momentum observado desfavorable, validado no evaluable. El log indica AR a nivel global; la identidad MLC y país del autor de cada fila sí se comprobaron. Página 2 vacía.
- Cadena Cuban Link 8mm, MLC2843366478, sin catálogo informado en Omkar, precio observado CLP 31.199. La búsqueda devolvió 20 filas, el filtro por título seleccionó tres opciones incluyendo coincidencia exacta. Juanoox con URL completa y abreviada devolvió los mismos 11 IDs únicos y país CL; fechas 1 oct–17 dic, ventanas recientes primero [4,2,5], variaciones +100% y -60%; recuperación reciente provisional, no momentum validado. El log informa 15 registros y 4 descartes temporales; no demostrar cobertura total únicamente por ello. Cadena galvanizada MLC1069861945 y su enlace MLCU22241317 devolvieron cero reseñas; no se atribuye ausencia de actividad.
- Omkar reseñas y productos por publicación devolvieron cero filas debido a challenge wall / servicio de detalle pausado (logs de actores). La búsqueda por texto sí funciona. No activar Omkar reseñas como respaldo automático de publicaciones sin evidencia de identidad, ya que su esquema declara que un item devuelve las reseñas de su catálogo. La respuesta vacía no equivale a cero reseñas.
- Branch codex/radar-validacion-publicaciones: recuperación acotada por título extraído de slug cuando detalle no entrega la publicación. Solo ID exacto, sitio Chile, sin patrocinados ni IDs contradictorios. Reutiliza clave y caché por título, reserva en la misma investigación y conserva la limitación de detalle. No cambia análisis_product.py, selección, esquema, Sheets o cron. Se agregó prueba con fixtures de coincidencia exacta, rechazo de mezcla y reutilización. No se ha fusionado esa corrección.
- Verificación en Neon de ejecución 083d1714-2122-4821-a130-8d7097284c05: estado partial, cinco finalistas guardados, costo 0,024100, reserva cero. GET sin sesión a /api/portal?action=radar devuelve HTTP 401. Recuperación de red y título con DOM simulado y sintaxis JS pasan. Suite local 96 pruebas, 95 pasan, una no ejecutable por dependencia google ausente en entorno local (la prueba de Sheets simulada pasó en compilación previa de Vercel junto a las otras 94). No se realizó escritura de prueba real a Sheets ni prueba real desde iPhone.
- Vercel producción READY en ef001be0d2cc0c2dd5b8cd54b999f3de8108146b. PR 17 integrado en main pero no en producción. Nuevo build de pruebas rechazado HTTP 402 api-deployments-free-per-day, retryAfter 86400. Pendiente construir rama y desplegar después de pruebas completas, sin contratar planes. Mientras tanto no afirmar validación integral del portal. Seguimiento del 26 intacto.

#### Prueba adicional del ranking (06:01 Chile)

- Gangary guardado: Collares MLC457383 run M4JiZRHbc9TcT0bFq error blocked; Cadenas MLC455695 run 2M3vuzeyAGy4NQiTz error no-data.
- Omkar bestSellerCategories (Chile, dos categorías, hasta 20 cada una), run 4kW006JOW3PjsKE2v, dataset xxBjf0bQhY3swACzb, tope USD 0,15. Costo real final USD 0,018050, 20 filas. Collares: ranking 1–20, fuente best_sellers, categoría input MLC457383, sitio MLC. Collar Luna y Sol MLC4480640948 puesto 6. Cadenas MLC455695: not found en log. No hay posición oficial verificable en esa categoría. La primera lectura del costo justo al cierre estaba incompleta; se volvió a consultar y se contabilizó el importe final.
- Costo total nueve runs USD 0,054800, saldo USD 0,945200 del dólar autorizado. Neon validación ranking fe3fdacf-3c6c-4f14-8d14-47376301912a. Sin actualización histórica.
- PR 18 añade enriquecimiento de ranking de publicaciones finalistas ya seleccionadas si falta el ranking principal. Se valida estrictamente categoría, fuente best_sellers, sitio e ID de publicación y posición única. Caché separada y reserva USD 0,20 dentro del mismo presupuesto. No cambia finalistas ni seguimiento. Prueba Python con filas reales confirmó puesto 6; fixture rechaza posición de búsqueda, categoría incorrecta e identidad ambigua. 96 de 97 pruebas locales pasan, una no ejecutable por módulo google; JavaScript aprobado. PR 18 sin fusionar hasta build completo. Producción no modificada; Vercel mantiene bloqueo diario.


#### Publicación controlada — 23 de diciembre de 2026

- Compilación de pruebas Vercel `dpl_HsX826mgQXQAVnbv6ne6vqWZBmRZ` (commit `91804157f08acdcc07919da58a0ef8a50028c4c3`) READY: 97 pruebas Python y pruebas JavaScript aprobadas en el entorno de Vercel. PR 18 fusionado a `main`, commit `cde30c6b4376811ca27ce4a06878261ccf506d10`.
- Solicitud de despliegue de producción con el equipo `vuelo` explícito: HTTP 402, `api-deployments-free-per-day`, `retryAfter=86400`. No hubo solicitud de segundo factor. La lista consultada muestra 18 despliegues visibles del equipo en las 24 horas anteriores al último registro; no acredita el contador interno de Vercel. El panel autenticado confirma que el último despliegue de producción mostrado sigue siendo `ef001be0d2cc0c2dd5b8cd54b999f3de8108146b` READY. No declarar PR 18 publicado hasta verificar el dominio de producción.
- Sin nuevas extracciones pagadas ni cambios de Neon, Sheets o cron durante esta comprobación. Gasto acumulado de las pruebas reales USD 0,054800. Pendiente publicación de la versión aprobada y comprobación del flujo real en el portal de producción.

## 2026-12-23 — auditoría de fiabilidad, fase 1
- Base GitHub main y alias Vercel de producción verificados: 6bfabd00b141364e84c1aaa4f37ccd86bb0683a3; despliegue anterior dpl_AWLiYyVetaNaohZirTJAxuoMnGSA READY. Archivos contrastados por SHA Git; dependencias instaladas en entorno local aislado. Línea base: 97 pruebas Python y prueba JS aprobadas.
- Selector V4 para nuevas categorías cuando análisis de publicaciones está activo; FEATURE_EVIDENCE_SELECTOR=false devuelve V3 sin migración. Ranking oficial o al menos una valoración cuantificada o contador acumulado visible desde 10 (umbral provisional de descubrimiento). Rating sin cantidad, posición de listado, seller_sales y 2 ventas aisladas no bastan. Hasta cinco finalistas; no completar plazas sin evidencia. Plan previo conservado incluso vacío, sin reconstruir históricos. Auditoría V4 siempre disponible.
- Reproducción de datos reales almacenados, sin nueva extracción: actor cBOLkOU7FdxPLAa2t, 50 publicaciones de cadenas, MLC2120936103 / MLC3309033274 sin rating, cantidad de reseñas ni contador, posición de listado 1. V3 lo seleccionaba; V4 lo excluye y encuentra otros finalistas con contador. Es una reproducción de selección en memoria, no ejecución real del flujo.
- Espátula: investigación f658a909-7cd2-57ea-a4f9-4984b818efb2, publicación MLC2348118716 vinculada al catálogo MLC2082263725 por producto_id y URL de Omkar (captura DfdfbEqzyL6ZY8JPz). Juanoox tTJxlS7vhQrgcnPb2: 17 filas, 17 IDs únicos, 17 CL, una sin texto, fechas 28 sep a 17 dic; 17 almacenadas, cuatro recientes y ventanas [4,8,5] en resultado. No se perdió ninguna fila en transformación. No hay captura de reseñas del catálogo vinculado en Neon. No se demuestra que incluya todas las valoraciones de la app; falta validar catálogo frente a publicación y paginación/valoraciones sin texto en la fuente. No agregar ni deduplicar entre ámbitos sin evidencia.
- Nuevos análisis incluyen calidad informativa, recuentos observados 7/30/60/90, número de reseñas chilenas fechadas y sin comentario; conservan fórmulas, listas y recomendaciones. Contexto temporal incorpora la fuente listing_reviews y adquisición. La interfaz muestra el alcance y calidad, y el prompt distingue finalista de oportunidad y caída parcial de caída confirmada.
- 102 pruebas Python y prueba JS de recuperación aprobadas; verificación de sintaxis JS aprobada. USD 0 adicionales (Neon lectura, fixtures y replay local). Sin migración, cambios de cron, escrituras en Neon o Sheets ni llamadas IA. 
- Pendiente: validar nuevas extracciones del catálogo de la espátula, identidad de valoraciones compartidas, cobertura exhaustiva/paginación y posibles diferencias de fuente; decidir enriquecimiento dual únicamente tras evidencia. No se declara validación comercial ni histórica de Etapa 3. Reversión: commit anterior o FEATURE_EVIDENCE_SELECTOR=false para selector.

## 2026-12-23 — contraste de reseñas por identidad
- Consulta real Juanoox del catálogo MLC2082263725: B6ee0xHxq6AaIwBvn, USD 0,001, 100 filas únicas ordenadas por fecha. País informado CL 30, MX 62, BR 8. Observadas CL 7/30/60/90 días al 23 dic: 1/4/12/17. Una reseña CL sin texto. Las 17 IDs de la captura previa de publicación MLC2348118716 aparecen también en catálogo. Son muestras distintas y no deben sumarse.
- Omkar 4VGLPxelV6OGQea9F terminó TIMED-OUT, cero eventos de reseña, USD 0,00005. Gasto total confirmado USD 0,00105. No permite comparar cobertura de Omkar. No hay denominador verificable ni garantía de cobertura.
- Se guardó la captura Juanoox original como nuevo raw_results de auditoría y una nueva research_run parcial. No se sobrescribieron históricos. El costo Omkar fallido consta en research_run. Dataset original https://console.apify.com/view/runs/B6ee0xHxq6AaIwBvn
- Nueva comparación informativa de capturas vigentes por catálogo y publicación con IDs compartidos. Utiliza solo caché existente, sin sumar ni modificar decisiones. Vence a 14 días. No dispara actores adicionales. Si falta alguna captura no muestra comparación. Incluye estado de evidencia comercial separado de recomendación.
- 103 pruebas Python, prueba JS de recuperación y sintaxis JS aprobadas. Pendiente demostrar cobertura con denominador o paginación verificable y ejecutar flujo completo de producción. Momentum validado sigue no evaluable sin evidencia suficiente. Cron del 26 de diciembre sin cambios.

## 2026-12-24 — consolidación de calidad y ranking, fase de validación

- Base de producción y main contrastadas mediante Vercel y comparación GitHub. Ambos apuntaban a fdb272e692f814ad5740607c56099d09fe14fc44, despliegue dpl_2CEtJkgzi8qQdaKMVDjGLX7osBdN READY. PR 21 abierto sin fusionar, Neuro excluido. PR 22 abierto sin fusionar, base fdb272e, cabeza 874088869bca99194a6a4f69af1a1fdabd743e80.
- Se revisaron los módulos de extracción, análisis, selección, seguimiento, portal, IA y esquema. Línea base 103 pruebas Python y prueba JS aprobadas.
- Se adapta la propuesta Sleepmode en una rama independiente. La posición se valida por categoría, país e identidad. Un resultado principal parcial permite buscar la posición faltante después de fijar finalistas. La posición declarada por el actor conserva su alcance. Sleepmode permanece desactivado por defecto. No cambia el selector ni las fórmulas.
- Las nuevas capturas comerciales de reseñas requieren identidad, ID, fechas y país del autor Chile. Omkar reseñas queda como respaldo condicionado a evidencia histórica chilena verificable y ausencia de una captura útil de Juanoox. Neuro no se activa. Las valoraciones sin comentario se admiten cuando cumplen requisitos. Las respuestas originales e históricos permanecen intactos.
- Se añade reserva por fuente e identidad con vencimiento de cinco minutos y bloqueo transaccional, además de los límites USD 2 y USD 100 mensuales. Los cargos pendientes conservan su reserva hasta confirmar eventos; se intenta conciliación de capturas pendientes antes de reservar.
- Pruebas locales 131 Python aprobadas, sintaxis JS y prueba de recuperación del portal aprobadas. Incluyen fixtures de identidad, país, deduplicación, respaldo parcial, caché, costos pendientes y presupuesto. No equivalen a una prueba real de escritura o despliegue.
- Reproducción local de captura original Juanoox B6ee0xHxq6AaIwBvn de MLC2082263725, 100 filas, 30 Chile verificables, una sin texto. Ventanas observadas 7/30/60/90 días al instante de captura 1/4/12/17. No demuestra cobertura exhaustiva.
- Lectura Neon del 24 dic, suma registrada de todas las investigaciones USD 1,947800 y reservas USD 0. No identifica por sí sola el gasto acumulado específico del presupuesto de validación USD 1. No se ejecutaron nuevos actores ni llamadas IA en esta fase. Gasto adicional USD 0.
- Vercel tiene las variables de motor y Sheets configuradas para producción únicamente. No se copiaron secretos de producción a Preview. Pendiente un entorno aislado con credenciales autorizadas, saldo de validación confirmado y prueba real de extremo a extremo y repetición. No se verificó escritura real de Sheets, concurrencia SQL ni costo real de Sleepmode en esta versión.
- No se modificaron datos de producción, cron, esquema ni hoja. Antes de publicar, validar en entorno aislado y solicitar autorización expresa. Reversión propuesta desactivar FEATURE_SLEEPMODE_RANKING o restaurar fdb272e; la política estricta de reseñas requiere revertir código si fuera necesario.

- Preview inicial cb9de74, dpl_9ReTWKsvtGjg1HYsWL9CLoktxgLG READY. GET sin sesión a /api/portal y /api/research devolvió 401. Es una verificación de acceso, sin prueba integral autenticada. La revisión posterior conserva reservas cuando solo se informa el cargo de inicio de un conjunto no vacío.

- Ajuste solicitado: se conserva Omkar reseñas como respaldo condicionado. La consulta de solo lectura de Neon no encontró capturas `review_backup` ni demostró aportes chilenos previos de Omkar. La prueba documentada 4VGLPxelV6OGQea9 terminó sin filas. Por tanto, todavía no se habilita una nueva extracción de Omkar por defecto. Una captura existente válida se reutiliza y las nuevas requieren evidencia histórica verificable, presupuesto y deduplicación.

## 24 de diciembre de 2026 · preparación de producción del PR 23

- Autorización del propietario para publicar. Base main y producción fdb272e, reversión mediante el despliegue dpl_2CEtJkgzi8qQdaKMVDjGLX7osBdN. Sin migración ni modificación del horario.
- 133 pruebas Python, sintaxis y recuperación JS aprobadas. Corregida la atribución del ranking complementario en portal y ficha para Sheets. Los análisis nuevos conservan eventos históricos chilenos válidos y limitan la comparación si provienen de capturas distintas. No se modifican resultados almacenados.
- Prueba aislada con PostgreSQL embebido, datos sintéticos y proyección real de Sleepmode en Collares. Dos ejecuciones de categoría con ranking principal bloqueado, mismo finalista y posición 1 informada por Sleepmode, estado parcial, cuatro capturas conservadas, un único evento y cero llamadas Apify. Publicación Sheets simulada. Se comprobó el rechazo de una segunda reserva consecutiva para la misma necesidad. No prueba concurrencia simultánea.
- Sleepmode permanece apagado por defecto hasta la prueba conectada. Omkar reseñas queda condicionado a evidencia chilena y Neuro excluido. Pendientes prueba autenticada con servicios reales, conciliación con cargos reales y comparación del 26. USD 0 adicionales de Apify e IA.

## 24 diciembre 2026 — Recibo de publicación y comparación de muestras
Lectura Neon 4bab1845-36af-54b9-8525-805195d1b3c1. Omkar dKembKmB2z7pt4f0Q vinculó MLC2348118716 a MLC2082263725 y entregó 1000 numérico sin subtítulo. La captura del usuario muestra +1000 vendidos. El valor numérico no demuestra el tramo ni ventas mensuales.
Juanoox B6ee0xHxq6AaIwBvn contiene 100 valoraciones (30 CL), LgRk9RNBm2JeiLyoX contiene 17 CL, 17 compartidas. Ambas muestras tienen 4 CL en 30 días. Cobertura no demostrada.
Búsqueda USD 0,01805. Cargo de reseñas pendiente al revisar, reserva USD 0,45. El portal distingue reserva de cobro y muestra ficha y muestras separadas. Conciliación al finalizar la publicación limitada a esa investigación.
Base 133 pruebas. Pasaron 134 Python y comprobaciones JS locales con simulaciones. Sin nuevos actores ni escrituras de validación en Neon o Sheets. Pendientes comprobación autenticada móvil y liquidación real. Reversión al despliegue de 7270cf2 sin migraciones.

## 26 diciembre 2026 · Recuperación por catálogo
La búsqueda por título agrupa ofertas por catálogo explícito y conserva publicaciones sueltas cuando falta un vínculo inequívoco. Los enlaces /p/ con nombre usan el motor de catálogo. Se mantienen las recuperaciones históricas. El marcador ?from=title deja USD 0,25 de margen para búsqueda dentro de USD 2. Las muestras de categoría sin resolver se pueden consultar en modo lectura.
Reproducción con campos de identidad, título y publicidad de tres capturas guardadas. iPhone 11 mostró 6 catálogos en cada muestra tras los filtros y la espátula mostró MLC2082263725. Pruebas locales 138 Python con módulos de Google simulados y recuperación JS. Sin actores ni escrituras de datos para validar. Pendientes prueba autenticada y cobertura de reseñas. Base 61d23b5.
## 26 diciembre 2026 · Control de reseñas, variantes y costos

El portal diferencia estado técnico, reserva de gasto y calidad de evidencia. Las reservas siguen el mecanismo de conciliación de Apify. Los errores de fuente, tiempo o publicación permanecen visibles.

El control de Juanoox contrasta páginas, filtros por fecha, identificadores, orden y límites. Guarda el resumen junto a la referencia de la captura cuando está disponible. La ficha puede consultar el registro original en modo lectura. El chat no realiza esa consulta. Los límites e inconsistencias detectados en el análisis impiden clasificar el momentum provisional. Una paginación consistente no certifica por sí sola la cobertura exhaustiva.

Reproducción local del catálogo MLC2000074285 con campos de la captura original y su registro. Dos páginas, 30 filas, 9 descartes por fecha y 21 observadas en Chile. Ventanas acumuladas de 2, 11, 12 y 21. En 30 días se observaron 6 de estado excelente, 3 bueno y 2 aceptable. Sin nueva extracción, migraciones ni cambios en históricos. Base 9dffc96.

## Competencia directa por producto · 31 de diciembre de 2026

- Implementación local en codex/competencia-producto. El portal y el asistente leen exact_competition. Los análisis anteriores se proyectan al cierre de cada investigación sin reescribir históricos. Los nuevos guardan la medición y exportan el conteo y su alcance en las columnas existentes de RADAR. Los similares por concepto se presentan aparte.
- Ventana de siete días. Se cruza producto, publicación, búsqueda, detalle, categoría y ofertas por catálogo o GTIN válido y unívoco. Se separan publicaciones y cuentas de vendedor. Se excluyen identidades contradictorias, bajas e indicaciones explícitas de falta de stock. La muestra puede contener variantes. El alcance no acredita actividad actual ni exhaustividad. La cobertura mide identificación dentro de la muestra.
- En investigación explícita se incorporó topapi/mercadolibre-scraper en modo offers para Chile. Tope de USD 0,10 por llamada, caché de 24 h. Si la página indica más ofertas, pueden consultarse hasta veinte vendedores históricos del catálogo de los 23 días anteriores a la ventana. Solo se cuentan ofertas observadas dentro de los siete días. Omkar market_details completa hasta veinte publicaciones con vendedor pendiente, con su límite existente. Las consultas respetan reservas y topes comunes. Los finalistas de categoría sin catálogo aprovechan las capturas existentes. Las lecturas del portal y chat no ejecutan actores.
- Validación de solo lectura en Neon. Para MLC51869713, las capturas del 19 de diciembre identificaron dos cuentas (Yauras y ULTRAPREMIUM). Para listing:MLC971664092, la captura del día 28 identifica a PATOLINSTORE SPA pero carece de producto de catálogo y GTIN.
- Prueba independiente de Apify ErIZDjcTOtgFyjk4N, dataset WAs8bm6bYOtvf3K0J, 31 de diciembre, tope USD 0,10. El actor indicó 55 ofertas para MLC51869713 y devolvió solo la oferta de Yauras. No resolvió la publicación de medias. Dos filas verificadas en Mercado Libre CL (17 y 18). Costo final sin confirmar. Esta ejecución de prueba queda fuera de las investigaciones de producción y de su contador de Neon.
- 162 pruebas Python aprobadas, node --check public/app.js y node test_portal_refresh.cjs aprobados. Playwright a 1360 y 390 px sobre portal local con respuestas simuladas a partir de capturas reales. La consulta dirigida de vendedores anteriores se probó con datos simulados. No se probó el flujo integral en Vercel ni se desplegó.
