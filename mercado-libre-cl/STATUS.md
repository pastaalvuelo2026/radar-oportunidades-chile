# Estado del proyecto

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

Etapa 2 pendiente de autorización. No se implementaron categorías ni interfaz.

Despliegue final Vercel dpl_273P7hihEWYVw36mbgXYApMnJMhD. Estado READY y endpoint sin autorización HTTP 401. La prueba de la versión corregida respondió HTTP 200. La identidad de la hoja se configura mediante SPREADSHEET_ID en Vercel.

**Cierre técnico de Etapa 1 verificado.** Las solicitudes de prueba se iniciaron desde Vercel mediante una tarea temporal de compilación. Esas compilaciones de prueba no generaron salida estática y se restauró el despliegue Python normal. El endpoint respondió HTTP 200 durante la prueba corregida y HTTP 401 sin autorización después de restaurar producción. La publicación de datos en Sheets se hizo desde Python. La configuración inicial de columnas se realizó por separado.
