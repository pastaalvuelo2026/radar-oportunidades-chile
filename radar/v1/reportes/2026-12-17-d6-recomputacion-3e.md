# Recomputación de D6 — Fase 3e

Datos crudos y observaciones existentes en Neon, runs `IHUpB40V9NyhYqusW` y `A2heIq2WTxwz713Gb`. Se ejecutó `assess_review_sample` con fecha 2026-12-17; no se ejecutaron actores ni se modificaron datos.

## Cinco publicaciones revisadas manualmente

La selección manual de D4 contiene cinco publicaciones; no es el resultado de un filtro automático estricto. Ejecutando la función con esas cinco como entrada, `verified_review_outcome_listing_ids` devuelve `MLC4351520924` y `MLC4759933188`, con estado COMPLETE.

- `n_efectivo_resenas = 2` publicaciones relevantes con resultado completo identificado por itemId.
- `cobertura_muestra = 2/5 = 0.40`.
- Proporción descriptiva: 1 reseña de publicación con país declarado Chile y confianza >=0.7 / 26 reseñas de catálogo con país declarado Chile = 1/26 ≈ 3.85%. No es cobertura; las unidades no son conjuntos equivalentes.
- Publicaciones con al menos una reseña reciente con país declarado Chile y confianza >=0.7: 1. Otra publicación tiene reseña reciente con confianza >=0.7 y país desconocido.
- Veredicto de `decide_sample` con los bloques actuales de `config_v1.json`: `INDETERMINADO · muestra_insuficiente · N_efectivo=2 < 40`. La razón es `muestra_insuficiente_efectiva`, que tiene precedencia sobre cobertura.

`no_reviews` sí cuenta como completo si su product_id coincide con el itemId de la muestra. El `no_reviews` de D6 corresponde al catálogo `MLC79809837`, no al itemId `MLC4545007664`; por eso no se suma. No demuestra que la publicación individual carezca de reseñas.

## Alcance de los resultados y discrepancias

Con los diez listings obtenidos como entrada, sin selección manual previa, la heurística automática considera relevantes ocho: `cobertura_muestra = 2/8 = 0.25`, `n_efectivo_resenas = 2` y el veredicto continúa INDETERMINADO. Por ello 2/5 describe la muestra manual seleccionada, no la salida automática sobre las diez publicaciones. El actor obtuvo 10 de 50; al pasar solo las cinco seleccionadas a la función, `n_obtenidos` de la función resulta 5 y no debe confundirse con los 10 obtenidos por la búsqueda.

El campo `n_efectivo_minimo.valor` está en 5, pero `orquestador.py` pasa `umbrales_v1_estable`, cuyo `muestra_efectiva_minima` sigue en 40, a `decide_sample`. La salida real es `<40`; si se suministrara explícitamente 5 como umbral de decisión, sería `<5`, con el mismo estado. No se modificó lógica ni configuración para ocultar esta discrepancia.

Con entrada manual, la función pasa cobertura global 0.4 como si cubriera ambas ventanas y produce índice 0.0. Esa cobertura no verifica cada ventana temporal; el índice no es evidencia fiable de declive y debe tratarse como no validado. Con los diez listings, cobertura 0.25 y la función devuelve `no_calculable`. La decisión permanece indeterminada por N insuficiente antes de considerar el índice.

En D6 el país declarado `Chile` aparece en 4 de las 8 reseñas de publicación; tres de esas cuatro tienen confianza 0.67. Las otras 4 tienen país null. País declarado o sitio MLC no confirma dónde se realizó la compra. Las 26 reseñas de catálogo son informativas y no entran al gate ni al delta de publicación.
