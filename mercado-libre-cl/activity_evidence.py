"""Evidencia temporal informativa, no altera demanda ni momentum.

No sustituye la fecha de creación de la publicación con una fecha de reseña.
Solo usa la captura de reseñas ya recuperada en esta investigación.
"""
from analysis_product import UNKNOWN, parse_date, country, review_id
from datetime import timezone


def catalog_activity(catalog, data, refs, reference):
    result = {"listing_created_at": UNKNOWN, "listing_age": "no evaluable",
              "earliest_cl_review_in_capture": UNKNOWN,
              "scope": "reseñas chilenas observadas del catálogo, no fecha de publicación",
              "coverage": "no demostrada"}
    ref = next((x for x in refs if x.get("source") in ("reviews", "review_backup")), {})
    captured_at = parse_date(ref.get("captured_at"))
    analysis_at = parse_date(reference)
    if not captured_at or not analysis_at or captured_at > analysis_at:
        return result
    observed = {}
    for row in data.get("reviews", []):
        if not isinstance(row, dict) or (row.get("productId") or row.get("object_id")) != catalog:
            continue
        ident = review_id(row.get("id"))
        published = parse_date(row.get("publishedAt"))
        if ident and published and published <= captured_at and country(row.get("authorCountry")) == "Chile confirmado":
            observed.setdefault(ident, published)
    result.update(source=ref.get("source"), actor_run_id=ref.get("run_id"),
                  captured_at=ref.get("captured_at"), acquisition=ref.get("acquisition", UNKNOWN))
    if observed:
        result["earliest_cl_review_in_capture"] = min(observed.values()).astimezone(timezone.utc).isoformat()
        result["observed_cl_reviews_in_capture"] = len(observed)
    return result
