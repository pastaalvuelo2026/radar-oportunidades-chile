# D6 — Enriquecimiento Hyperbach (2026-12-17)

> **Corrección Fase 3e:** el veredicto y la cobertura de este reporte original contienen errores de denominador. Consultar [recomputación D6](2026-12-17-d6-recomputacion-3e.md) para el cálculo actualizado y las discrepancias de configuración.

## Ejecución

- Concepto canónico: Comedero lento para perros.
- Publicaciones enviadas: 5; se conservó la selección estricta de D4.
- Input: `maxReviewsPerProduct=15`, `sitePools=own`, `dateFrom=2026-09-18` (90 días), `maxItems=80`.
- Run Apify: `A2heIq2WTxwz713Gb`, actor `hyperbach/mercadolibre-reviews-scraper` versión 0.1.12.
- Estado: `SUCCEEDED`; 34 reseñas individuales fechadas + 5 filas de estado.
- Coste real: USD 0.1468 / CLP 149.63; coste cotizado USD 0.32105 / CLP 327.23.
- Reserva: USD 0.4816; estado final `conciliada`.
- El input de API pidió `maxTotalChargeUsd=0.4816`; la metadata final de Apify informa un límite efectivo de USD 0.275178. El cargo final quedó por debajo de ambos.
- Apify reportó dos resultados `CAPPED` a 15, dos `COMPLETE` y una publicación sin reseñas. En las entradas de catálogo hubo deduplicación de reseñas compartidas.

## Atribución y resumen

Las reseñas se clasificaron como publicación solo cuando `review_item_id` coincidió exactamente con uno de los cinco `itemId` enviados. El resto con catálogo presente quedó como catálogo y confianza cero.

- Total: 34 reseñas, todas con fecha dentro de la ventana solicitada.
- Publicación exacta: 8; de estas, 2 con confianza de vínculo 1.0 y 6 con 0.67.
- Catálogo: 26, confianza de vínculo 0.
- Campo `reviewer_country`: Chile en 30 reseñas (4 publicación, 26 catálogo); ausente en 4 reseñas de publicación.
- `N_efectivo=2`: dos publicaciones tuvieron reseña fechada reciente con coincidencia de publicación y confianza ≥0.7. Una tiene `reviewer_country=Chile`.
- Catálogo nunca se usó para el gate ni para el índice de recencia.

| itemId | Reseñas coincidentes con publicación | Confianza | Estado de salida |
|---|---:|---:|---|
| MLC4351520924 | 1 | 1.00 | COMPLETE |
| MLC4759933188 | 3 | 0.67 | COMPLETE |
| MLC2861570064 | 1 | 1.00 | CAPPED en salida de catálogo compartida |
| MLC4545007664 | 0 | — | sin reseñas |
| MLC4671093270 | 3 | 0.67 | CAPPED en salida de catálogo compartida |

## Veredicto

`INDETERMINADO · en_muestra_N_efectivo=2 < 5 · cobertura_muestra=1/26=3.85% < 30%`

- Reseñas de publicación atribuibles con confianza ≥0.7 y geografía Chile: 1.
- Reseñas de catálogo con país declarado Chile: 26 (informativas; excluidas del gate).
- Índice de recencia: no calculable porque la cobertura observada no alcanza 0.3.
- Pendiente: evidencia de reseñas directas suficientes y cobertura verificable por ventana. El país declarado por la reseña y el sitio MLC no prueban ubicación física de la compra.

## Persistencia

Después de D6: 24 ejecuciones, 6 snapshots, 202 registros crudos, 443 observaciones y 20 validaciones. La ejecución y reserva quedaron conciliadas. El piloto permanece en 22 ejecuciones / 195 registros.
