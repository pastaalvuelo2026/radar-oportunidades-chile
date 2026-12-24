"""Comparación informativa de capturas por identidad. No mezcla ámbitos ni valida cobertura."""
from datetime import datetime, timezone
from analysis_product import parse_date, review_id, country, UNKNOWN
from selection_audit import mlc

SOURCES = ("reviews", "review_backup", "review_audit_catalog")
COMMERCIAL_SOURCES = ("reviews", "listing_reviews", "review_backup")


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


def verified_review(row, subject, captured, reference, source):
    """Admisión comercial. El país del sitio nunca sustituye al del autor."""
    if not isinstance(row, dict) or source not in COMMERCIAL_SOURCES or not captured or not reference:
        return None
    identities = [row[k] for k in ("productId", "object_id") if row.get(k)]
    rid = review_id(row.get("id"))
    published = parse_date(row.get("publishedAt"))
    captured = parse_date(captured)
    reference = parse_date(reference)
    if (not identities or any(x != subject for x in identities) or not rid
            or not captured or not reference or not published
            or not published <= captured <= reference
            or country(row.get("authorCountry")) != "Chile confirmado"):
        return None
    return dict(row, id=rid, productId=subject)


def verified_capture(rows, subject, captured, reference, source):
    unique = {}
    for row in rows if isinstance(rows, list) else []:
        valid = verified_review(row, subject, captured, reference, source)
        if valid:
            unique.setdefault(valid["id"], valid)
    return list(unique.values())


def load_commercial_reviews(db, subject, refs, reference):
    """Lee únicamente las capturas que sustentan este análisis, sin mezclar históricos."""
    unique = {}
    for ref in refs or []:
        if ref.get("source") not in ("reviews", "review_backup") or not ref.get("run_id"):
            continue
        raw = db.execute("""SELECT payload,captured_at,source FROM raw_results
            WHERE catalog_id=%s AND source=%s AND actor_run_id=%s AND captured_at<=%s""",
            (subject, ref["source"], ref["run_id"], reference)).fetchone()
        if not raw:
            continue
        for row in verified_capture(raw["payload"], subject, raw["captured_at"], reference, raw["source"]):
            unique.setdefault(row["id"], row)
    return list(unique.values())


def backup_has_verified_evidence(db, reference):
    """Exige una muestra histórica de Omkar con autor chileno verificable."""
    rows = db.execute("""SELECT catalog_id,data,captured_at,source FROM review_events
        WHERE source='review_backup' AND lower(trim(author_country)) IN ('cl','chile')
        AND published_at IS NOT NULL AND captured_at<=%s
        ORDER BY captured_at DESC LIMIT 100""", (reference,)).fetchall()
    return any(verified_review(r["data"], r["catalog_id"], r["captured_at"], reference,
                               r["source"]) for r in rows)


def commercial_history(db, subject, refs, reference):
    """Para análisis nuevos, conserva eventos chilenos previos si la entrega es incremental."""
    pinned = load_commercial_reviews(db, subject, refs, reference)
    unique = {r["id"]: r for r in pinned}
    rows = db.execute("""SELECT data,captured_at,source FROM review_events
        WHERE catalog_id=%s AND source IN ('reviews','review_backup')
        AND captured_at<=%s AND published_at<=captured_at
        AND published_at>%s::timestamptz-interval '90 days'
        AND lower(trim(author_country)) IN ('cl','chile')""",
        (subject, reference, reference)).fetchall()
    for event in rows:
        row = verified_review(event["data"], subject, event["captured_at"], reference, event["source"])
        if row:
            unique.setdefault(row["id"], row)
    return list(unique.values()), bool(pinned and len(pinned) == len(unique))
