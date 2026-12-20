# Radar v1 — Cómo usar desde el chat

## Investigar un concepto

Para búsquedas de Mercado Libre, conservar el contador visible de ventas y su alcance. El código admite `soldQuantity` y `sold_quantity`. Un contador de catálogo puede reunir ofertas de varios vendedores y su período suele ser desconocido.

Comparar precios de publicaciones relevantes al concepto. La relevancia automática es léxica y requiere revisión cuando los títulos sean ambiguos. La fecha del run indica cuándo se ejecutó Apify. Si la fuente no informa `scrapedAt`, la frescura de los datos de origen queda sin verificar. Revisar los resultados guardados antes de reutilizarlos y señalar la fecha de captura disponible.

Interpretá la solicitud en lenguaje natural y aclarala si es demasiado amplia. Antes de ejecutar un actor, consultá tarifas y tipo de cambio vigentes, explicá el costo y respetá las autorizaciones y topes acordados con el usuario. Una solicitud expresa de búsqueda autoriza la búsqueda dentro de los límites acordados; una autorización para enriquecer es independiente. Nunca levantes un gate ni apliques un override sin autorización explícita.

El código actual expone `ResearchOrchestrator.run`, no métodos separados de búsqueda y resolución. Desde la raíz del repositorio, con `DATABASE_URL`, `APIFY_TOKEN` y `psycopg` configurados, la construcción y cotización tienen esta forma. Consultar tarifas usa la red; el ejemplo no lanza actores:

```python
from radar.v1.persistencia import PostgresRepository
from radar.v1.orquestador import ResearchOrchestrator
from radar.v1.apify_adapter import ApifyAdapter
from radar.v1.tarifas import quote_run

repo = PostgresRepository()
orquestador = ResearchOrchestrator(repo)
runner = orquestador.make_apify_runner(ApifyAdapter())
plataformas = ["mercadolibre_cl"]
actores = [a for a in orquestador.registry["actores"]
           if a.get("plataforma") in plataformas
           and a.get("principal_o_respaldo") in {"principal", "respaldo"}
           and a.get("rol") in {"principal", "respaldo"}]
quotes = {}
for actor in actores:
    q = quote_run(actor["actor_id"], result_limit=50)
    quotes[actor["actor_id"]] = {
        "vigente": True, "consultado_en": q["consultado_en"],
        "usd_to_clp": q["fx"]["rate"], "event_counts": q["event_counts"],
        "tarifas_usd": [{"evento": k, "precio": v} for k, v in q["tarifas_usd"].items()],
        "costos_plataforma_usd_por_unidad": {},
        "referencia": q["fuente"], "version": q.get("actor_version"),
    }
    print(actor["actor_id"], q["estimated_event_usd"], q["estimated_clp"], q["nota"])
```

La estimación de `quote_run` cubre eventos; proxy puede ser desconocido. Si corresponde, obtené y sumá su costo antes de ejecutar. No declares la cotización completa si falta ese dato. El orquestador exige cotizaciones vigentes también para los respaldos seleccionados, aunque no se utilicen.

Solo después de comprobar autorización, gate y topes, este llamado puede lanzar actores pagados y escribir en Neon:

```python
resultado = orquestador.run(
    "comedero lento para perros", kind="validacion", stage="validacion",
    platforms=plataformas, price_quotes=quotes, runner=runner,
)
print(resultado.get("estado"))
print(resultado.get("ficha"))
print(resultado.get("decision"))
print(resultado.get("cascadas"))
```

No presupongas que el resultado contiene ficha: resolución ambigua, reutilización, presupuesto o un actor bloqueado pueden detener el flujo. Revisá `estado` y `razon`. La primera búsqueda no pide enriquecimiento si se omite `enrichment_requests`. Mostrá cantidad obtenida, relevancia automática y descartes, veredicto y razón, N efectivo, cobertura, score y pendientes cuando estén disponibles. Diferenciá lo observado de lo desconocido. Ofrecé revisar publicaciones, descartar alguna o cotizar reseñas.

No hay una función estándar `formatear_ficha(resultado)`: formateá para el chat los campos disponibles de `ficha` y `decision`. Para ver una ficha existente sin ejecutar una búsqueda, consultá la ficha de Radar v1 en Sheets o leé el concepto, su snapshot y observaciones en Neon. `presentacion.py` ofrece constructores como `build_concept_row` y `build_detail_rows`, que requieren datos ya cargados; no existe `construir_ficha(concepto_id)` que consulte Neon automáticamente. Si no hay suficientes datos para reconstruirla, indicá qué falta y la fecha de la ficha disponible.

## Relevancia de publicaciones

La heurística automática puede aceptar productos mixtos y omitir sinónimos. Identificá cada publicación por `item_id` al revisarla. **No cambies `observaciones.confianza_vinculo` para registrar relevancia**: ese campo expresa confianza del vínculo de una observación y afecta el gate de reseñas. No existe aún una persistencia dedicada de decisiones de relevancia por ID; informá esa limitación. Una decisión conversacional no modifica por sí sola el veredicto persistido. Los cinco descartes históricos de D6 no se recuperan de forma fiable como decisiones registradas solo por reconstruir títulos.

## Consultar el Sheet

Usá el conector de Google Drive/Sheets disponible en la sesión para abrir **Radar v1** y leer `v1 · Conceptos`, `v1 · Publicaciones`, `v1 · Detalle concepto`, `v1 · Mis barridas`, `v1 · Presupuesto` o `v1 · Cómo leer esto`. Elegí la cuenta autorizada y verificá el nombre e ID del archivo antes de leer. El adaptador `drive_v1.js` necesita callbacks; no constituye una conexión automática de Google. El Sheet es una captura: indicá su fecha y no supongas que se actualizó después de una investigación nueva.

## Enriquecimiento de reseñas

Cotizá Hyperbach con `quote_run(actor_id, result_limit=...)`, incluyendo eventos de inicio y el máximo de resultados del lote. El código usa lotes de hasta seis publicaciones con 15 reseñas por publicación y un límite provisional de 90 filas por llamada; no afirma que ese límite sea del actor. Mostrá costo estimado en USD y CLP, proxy cuando corresponda y cantidad de lotes. Pedí autorización explícita para esa ejecución; una respuesta afirmativa en el chat basta. Respetá reutilización, gate, reserva atómica y topes antes de cada llamada.

El `run()` actual construye objetivos de enriquecimiento a partir de los resultados de búsqueda de la misma ejecución. No garantiza enriquecer solamente una selección manual anterior ni reusar sus IDs. Para enriquecer una selección anterior, primero verificá que el flujo existente pueda recibir exactamente esos IDs; si no puede, explicá la limitación y no afirmes que se ejecutó esa selección.

`presupuesto_decisiones` registra cambios de presupuesto, no dispone de columna `monto` ni de tipo de autorización ordinaria. **No registres un permiso de ejecución como `override_puntual`**: eso confundiría una autorización normal con una ampliación del tope. Para un override real, autorizado explícitamente, el esquema existente admite, por ejemplo, esta sentencia parametrizada:

```sql
INSERT INTO radar_v1.presupuesto_decisiones
  (tipo, alcance, concepto_id, actor_id, valor_anterior, valor_nuevo, motivo, autorizado_por)
VALUES ('override_puntual', 'actor', %s, %s, %s, %s, %s, 'usuario_chat');
```

Los valores son concepto, actor, tope anterior, tope autorizado y motivo. Un override de actor no eleva los topes global o por concepto. Para autorización ordinaria no hay registro específico en esta tabla: conservá la evidencia del chat y no inventes un tipo o columna.

## Presupuesto

Consultá en Neon `radar_v1.v_presupuesto_mensual_actual`, `radar_v1.v_presupuesto_mensual_por_concepto` y `radar_v1.v_reservas_pendientes`. Usá también los datos por actor y alertas del dashboard si están disponibles. Explicá gasto del mes, saldo y reservas; distinguí USD reales de backfill aproximado. No trates costos pendientes como cero.

## Reglas de honestidad

- Si el veredicto es `INDETERMINADO`, explicá la razón y N efectivo.
- Un dato faltante se presenta como `—`; un cero observado sigue siendo cero.
- Score o índice de recencia nulos: «no calculable», con razón.
- No prometas rentabilidad ni interpretes la muestra como el mercado completo.
- Una solicitud de más filas puede requerir cambiar el plan o el actor; confirmá el límite vigente. Cambiar el plan no recaptura datos automáticamente.
- Mantené separadas reseñas de publicación y de catálogo; R1–R6 excluyen catálogo del gate y delta.
- La cobertura temporal mide presencia observada, no extracción exhaustiva. `CAPPED` puede sesgar ventanas.
