"""Comparación informativa de capturas por identidad. No mezcla ámbitos ni valida cobertura."""
from datetime import datetime, timezone
from analysis_product import parse_date, review_id, country, UNKNOWN
from selection_audit import mlc

SOURCES = ("reviews", "review_backup", "review_audit_catalog")


def summarize(rows, subject, captured, reference):
    ids = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        identity = row.get("productId") or row.get("object_id")
        published = parse_date(row.get("publishedAt"))
        rid = review_id(row.get("id"))
        if identity != subject or not rid or not published or published > captured or published > reference:
            continue
        ids.setdefault(rid, (published, country(row.get("authorCountry"))))
    ages = [(reference - date).total_seconds()/86400 for date, origin in ids.values()
            if origin == "Chile confirmado"]
    return ids, {"unique": len(ids), "chile": len(ages),
                 "windows": {str(n): sum(0 <= age < n for age in ages) if ages else UNKNOWN
                             for n in (7,30,60,90)}, "coverage": "no demostrada"}


def compare(catalog_raw, catalog, listing_raw, listing, reference):
    if not mlc(catalog) or not mlc(listing):
        return None
    cc = parse_date(catalog_raw.get("captured_at"))
    lc = parse_date(listing_raw.get("captured_at"))
    if not cc or not lc or cc > reference or lc > reference:
        return None
    ci, cs = summarize(catalog_raw["payload"], catalog, cc, reference)
    li, ls = summarize(listing_raw["payload"], listing, lc, reference)
    return {"catalog": catalog, "listing": listing, "catalog_summary": cs, "listing_summary": ls,
            "shared_ids": len(ci.keys() & li.keys()), "coverage": "no demostrada",
            "catalog_run": catalog_raw.get("actor_run_id"), "listing_run": listing_raw.get("actor_run_id"),
            "catalog_captured_at": cc.isoformat(), "listing_captured_at": lc.isoformat(),
            "reference_at": reference.isoformat(), "aggregation": "ámbitos separados"}


def cached_comparison(db, catalog, listing, reference=None):
    reference = reference or datetime.now(timezone.utc)
    if not mlc(catalog) or not mlc(listing):
        return None
    cat = db.execute("""SELECT payload,actor_run_id,captured_at FROM raw_results
        WHERE catalog_id=%s AND source IN ('reviews','review_backup','review_audit_catalog')
        AND captured_at<=%s AND captured_at>%s::timestamptz-interval '14 days'
        ORDER BY captured_at DESC LIMIT 1""", (catalog, reference, reference)).fetchone()
    listing_raw = db.execute("""SELECT payload,actor_run_id,captured_at FROM raw_results
        WHERE catalog_id=%s AND source='listing_reviews' AND captured_at<=%s
        AND captured_at>%s::timestamptz-interval '14 days' ORDER BY captured_at DESC LIMIT 1""",
        ("listing:" + listing, reference, reference)).fetchone()
    return compare(cat, catalog, listing_raw, listing, reference) if cat and listing_raw else None
