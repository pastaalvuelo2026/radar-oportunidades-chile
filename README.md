# Radar de oportunidades comerciales para Chile

Proyecto nuevo para investigar oportunidades comerciales en Chile. El prompt operativo del Agente 01 está en `AGENTS.md`. La primera base utiliza Python y SQLite; la hoja de Google Sheets existe y la sincronización automática desde la CLI sigue pendiente de credenciales.

## Inicio rápido

Requiere Python 3.10 o posterior. La sincronización con Google Sheets requiere las dependencias de `requirements.txt`.

```sh
python -m radar init
python -m radar connectors
python -m radar explore "organización de cocina" --limit 5
python -m radar resume <ejecucion_id>
python -m radar export --out exportados
```

`explore` registra el alcance y crea tareas de descubrimiento pendientes. No consulta sitios web ni inicia scrapers. `connectors` comprueba la autenticación de Apify con `APIFY_TOKEN` sin iniciar actores. No hay fuente de productos verificada aún.

## Lo implementado

- CLI con `init`, `connectors`, `explore`, `resume`, `compare`, `sync` y `export`.
- SQLite persistente con ejecución, productos, evidencias, observaciones, tareas y configuración; IDs estables y transacciones.
- Tareas pendientes con estado, intentos, parámetros y referencia externa para reanudar sin volver a iniciar tareas recuperables.
- Exportación local a CSV.
- Puntuación inicial calculada por código a partir de dimensiones auditables; los datos ausentes no reciben puntos y reducen la cobertura.
- Verificación de que la inspección de conectores no inicia extracciones.

## Pendiente de integración

- Google Sheets: hoja creada en https://docs.google.com/spreadsheets/d/1EQTvKZA6LcUWFQzkV00Tdnd_LNL8ZSHSCgNxuiM1Y/edit y sus seis pestañas verificadas. La conexión Google Drive en la nube ya realizó una escritura y lectura de comprobación. La CLI incluye sincronización REST con upsert por ID, verificación del encabezado, escritura serializada por proceso y reintento seguro ante resultados ambiguos. Para usar `sync` desde un proceso local, falta instalar `requirements.txt`, configurar una cuenta de servicio y compartir la hoja con ese correo. Esa vía local no se ha probado con credenciales reales.
- Mercado Libre Chile, Google Trends, Falabella, TikTok y Meta Ads: ninguno está probado con datos reales. Los conectores están marcados como no configurados. El anterior error 403 del endpoint de Mercado Libre debe mantenerse como antecedente; se requiere validar un método alternativo compatible antes de declarar acceso.
- Apify: autenticación directa confirmada mediante `APIFY_TOKEN`. Se autorizan hasta CLP 3.000 por barrida. Cada actor debe pasar el control de tarifa, cobertura y costo máximo indicado en `AGENTS.md`; no se han ejecutado extracciones en esta configuración del proyecto.
- Sugerencias de nichos con evidencia, extracción real, cruce de variantes, seguimiento, interfaz web y puntuación calibrada esperan las integraciones de datos.

## Datos y recuperación

Por defecto la base se guarda en `data/radar.sqlite3`; `RADAR_DB_PATH` permite elegir una ruta persistente. Conserva esta base para retomar ejecuciones. `python -m radar resume ID` muestra alcance, estado y tareas abiertas. Los cambios del esquema tienen versión y se aplican al inicializar.

## Puntuación inicial

La configuración de `config.json` declara pesos y versión. Una dimensión puntúa solo si se entrega un valor normalizado de 0 a 1 con evidencia registrada; puntuación y máximo evaluable se expresan sobre 100 y cobertura es el peso evaluado dividido por 100. Esta es una regla técnica inicial, no una clasificación de productos: faltan requisitos de muestras y datos reales para calibrar umbrales y confianza.

## Próximos pasos verificables

1. Instalar `requirements.txt`, configurar `GOOGLE_APPLICATION_CREDENTIALS` y compartir la hoja con la cuenta de servicio.
2. Ejecutar `python -m radar sync` y comprobar las filas por ID en la hoja.
3. Documentar cobertura Chile, tarifa/unidad y tope de gasto de cada fuente antes de cualquier extracción pagada.
4. Con presupuesto autorizado, probar una muestra pequeña de Mercado Libre Chile y guardar evidencia original en SQLite antes de sincronizar.
5. Incorporar Trends y contraste local; después implementar cruce de variantes, comparación, seguimiento, interfaz guiada y metodología calibrada.
