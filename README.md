# Radar de oportunidades comerciales para Chile

## Piloto real desde Codex

Pide «Ejecuta el piloto del Radar para [producto]». Usa el repositorio como directorio de trabajo. El agente opera con Drive, APIFY_TOKEN y DATABASE_URL de Neon. No se necesita cuenta de servicio en esta modalidad. El comando explore conserva su función local de planificación.

El 15 de diciembre de 2026 se verificó la barrida CL-20261215-28319cda00f3 en Chile. El piloto usa lergassy para MLC e igolaizola para Meta porque los actores originales fallaron. Consulta los parámetros en Ejecuciones. El límite inicial es cinco filas por fuente y un término de Trends. El precio mediano resume publicaciones de distintas variantes. Las señales de búsqueda y redes corresponden a la consulta completa. La puntuación queda pendiente hasta comprobar equivalencia y demanda local.

Productos incluye `señal_compra`, derivada del estado: ENTRAR para candidatos que pasan al Agente 02, OBSERVAR cuando falta validar evidencia y DESCARTAR solo con evidencia desfavorable suficiente. ENTRAR no autoriza compras. El Panel muestra los conteos y distingue señales de nicho de ventas atribuidas a una ficha.

## Lectura del panel

La parte superior contiene la interpretación fechada del piloto. El bloque
de última revisión muestra hasta cinco publicaciones de la última barrida
con prioridades añadidas a Evidencias. Los IDs de Productos son estables.
Una nueva barrida añade observaciones y evidencia por ID sin reemplazar
decisiones manuales. Al interpretar la nueva evidencia, revisar las
decisiones vigentes y actualizar el resumen fechado desde Codex.

La versión revisión-1 usa cinco prioridades. La primera reúne fichas
con reseñas para leer o títulos idénticos entre tiendas y señal favorable.
La segunda agrupa contadores positivos que deben verificarse. La tercera
ordena las fichas con reseñas y nota inferior a 4 de 5. La cuarta reúne
las demás con reseñas. La quinta indica información insuficiente.
Se prioriza revisar textos disponibles y luego contadores positivos,
cantidad de reseñas e ID. Las coincidencias de título son hipótesis.
Cada publicación conserva su propia identidad.

La metodología del piloto admite seguimiento con reseñas o contador
positivo. Para ascender a candidato se requiere evaluación comercial
separada. Con cobertura nula, la puntuación aparece como «no sé».
Se excluyen de la calibración los contadores sin precisión acreditada.
Una consulta de detalle MLC3 archivada se recupera solo con el mismo ID
de publicación, sitio MLC y moneda CLP. Las consultas de detalle tienen
sus propias filas de gasto y se suman al presupuesto de la barrida.

## Reseñas recientes de Mercado Libre Chile

El informe recupera desde Neon las revisiones de detalle MLCReviews del
mismo piloto. Para una verificación puntual se utiliza el actor
hyperbach/mercadolibre-reviews-scraper con fichas chilenas verificadas,
orden cronológico, límite por producto, filtro de fecha y reseñas con texto.
Es una consulta adicional que requiere la comprobación previa de tarifas,
presupuesto y registro en Ejecuciones. No se programa automáticamente.

La versión reseñas-30d-v1 usa días completos de Santiago y dos ventanas
consecutivas de 30 días. Cada ID de reseña cuenta una vez por ventana,
con fecha ISO y sitio de origen MLC. Se requiere coincidencia del producto
y de la publicación. Las opiniones de otras ofertas del catálogo se
informan aparte. Si el actor alcanza el tope, la cifra es un mínimo
observado y no se calcula crecimiento. Una muestra parcial vacía no
demuestra que hubo cero reseñas.

La inspección del catálogo Patilindo MLC67115777 encontró tres ofertas
con diferente itemId y sellerId, y el actor devolvió soldQuantity=500,
119 calificaciones y 68 reseñas para las tres. Google Chile devolvió un
extracto indexado «+500 vendidos» de la página del catálogo. Esto respalda
la posibilidad de un contador común del catálogo, pero no prueba el método
oficial de Mercado Libre ni el reparto de las ventas. Verifica con una fuente
oficial o con ventas descargadas del vendedor antes de atribuir las unidades.

La fecha publicada corresponde a la opinión. Para estudiar una tasa de
unidades por reseña se requieren conteos de ventas fiables, comparables
por período y publicación, considerando el retraso tras la compra.
El indicador de actividad no asigna unidades ni habilita ENTRAR por sí solo.

## Ventas a 30 días

El Panel presenta la sensibilidad para dos ofertas del piloto. La pestaña
Ventas 30 días conserva el detalle por publicación y período. Para cada
hipótesis, Python divide las reseñas con texto observadas por 5 %, 10 %,
15 % o 20 %. Son supuestos de participación. Ninguno representa una tasa
local medida. Estos resultados quedan fuera del puntaje y la señal.

La tasa local exploratoria usa la mediana de reseñas escritas por unidad
neta vendida de al menos cinco publicaciones comparables de MLC, excluida
la ficha objetivo. Se exige el mismo período de 30 días y una referencia
independiente de unidades verificadas. Solo se muestra una estimación
local para ventanas completas con una tasa válida. Revisar el retraso
entre entrega y opinión, la selección de la muestra y el error en otro
período antes de usar la tasa en una decisión.

Para incluir una fuente autorizada de ventas, registrar la evidencia
agregada en Evidencias tras comprobar la identidad, categoría y variante.
B contiene el ID Mer-MLC de la oferta, E y F son Mercado Libre y CL,
G es «Unidades netas verificadas · 30 días», I contiene unidades, J es
«unidades», K el período ISO idéntico al de las reseñas, M el enlace HTTPS
al respaldo y N «Verificada · MLC370457» para esa categoría. El informe
cruza las filas por oferta y período, excluye cantidades contradictorias y
deduplica las observaciones repetidas. Las cifras públicas de vendidos
nunca se consideran prueba de unidades netas del vendedor.

Una oferta de Mercado Libre tiene itemId y puede referenciar un producto
de catálogo mediante catalogProductId. El campo sku de un actor puede
repetir el ID de catálogo. Las reseñas compartidas no demuestran que el
contador de ventas tenga el mismo alcance. Guardar el número original y
mantener la atribución pendiente salvo verificación independiente.

## Operación para Codex

1. Leer drive.js y radar/barrida.py. En functions.exec cargar las funciones de drive.js como JavaScript de la herramienta. Proporcionar tools, ruta absoluta del repositorio y link_id de la cuenta Drive de Federico. Comprobar el nicho piloto en Configuración antes de usarlo y adaptar los filtros por nicho si existen reglas específicas.
2. Llamar a radarCloud(tools, workdir, account, query, 5, "plan"). Revisar plan, límites, filtros y reserva. Si devuelve reuse, usar report. Para una consulta nueva ya autorizada, usar run con el mismo archivo temporal en los próximos 15 minutos.
3. Llamar a radarCloud(tools, workdir, account, query, 5, "run", plan.file). La función registra las tarifas y verifica la fila, ejecuta los actores, archiva cada dataset en Neon y publica los resultados por ID. Considerar la sincronización confirmada solo después de releer la hoja. La revisión comercial y el envío a proveedores son posteriores.
4. Ante interrupciones repetir run con el archivo original. Si falta el ID de Apify tras un envío ambiguo, conciliar actor, fecha e input en la consola antes de asociar el ID en Neon. Si solo falló Drive, usar report con plan.file. Una nueva consulta igual durante 24 horas recupera el informe desde Neon. Los trabajos en curso requieren recuperar su ID antes del cierre. No repetir una extracción para reparar Sheets.
5. El flujo requiere los conectores de Codex. No hay programación periódica. El límite incluye una reserva para lectura de datos y un margen cambiario del 25 %. Los cargos informados corresponden a los trabajos de Apify, sin atribuir consumos generales de la cuenta.

## Inicio rápido

Requiere Python 3.10 o posterior. La sincronización con Google Sheets requiere las dependencias de `requirements.txt`.

```sh
python -m radar init
python -m radar connectors
python -m radar explore "organización de cocina" --limit 5
python -m radar resume <ejecucion_id>
python -m radar export --out exportados
```

`explore` registra el alcance y crea tareas de descubrimiento pendientes. No consulta sitios web ni inicia scrapers. `connectors` comprueba la autenticación de Apify con `APIFY_TOKEN` sin iniciar actores. La barrida real se inicia desde drive.js.

## Lo implementado

- CLI con `init`, `connectors`, `explore`, `resume`, `compare`, `sync` y `export`.
- SQLite persistente con ejecución, productos, evidencias, observaciones, tareas y configuración; IDs estables y transacciones.
- Tareas pendientes con estado, intentos, parámetros y referencia externa para reanudar sin volver a iniciar tareas recuperables.
- Exportación local a CSV.
- Puntuación inicial calculada por código a partir de dimensiones auditables; los datos ausentes no reciben puntos y reducen la cobertura.
- Verificación de que la inspección de conectores no inicia extracciones.

## Datos y recuperación

Por defecto la base se guarda en `data/radar.sqlite3`; `RADAR_DB_PATH` permite elegir una ruta persistente. Conserva esta base para retomar ejecuciones. `python -m radar resume ID` muestra alcance, estado y tareas abiertas. Los cambios del esquema tienen versión y se aplican al inicializar.

## Puntuación inicial

La configuración de `config.json` declara pesos y versión. Una dimensión puntúa solo si se entrega un valor normalizado de 0 a 1 con evidencia registrada; puntuación y máximo evaluable se expresan sobre 100 y cobertura es el peso evaluado dividido por 100. Esta es una regla técnica inicial, no una clasificación de productos: faltan requisitos de muestras y datos reales para calibrar umbrales y confianza.
