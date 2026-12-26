"""Controles de lectura por captura. El registro operativo no certifica la oferta de Mercado Libre."""
import json
import os
import re
from functools import lru_cache
from http.client import HTTPException
from urllib.request import Request, urlopen

from analysis_product import parse_date, review_id, variant_counts
from review_scope import verified_capture


@lru_cache(maxsize=64)
def _read_summary(run_id):
    req = Request("https://api.apify.com/v2/logs/" + run_id,
                  headers={"Authorization": "Bearer " + os.environ["APIFY_TOKEN"]})
    with urlopen(req, timeout=3) as response:
        body = response.read(131073)
    if len(body) > 131072:
        raise ValueError("Registro demasiado largo")
    # No conservar el registro completo ni exponer su contenido en el portal.
    return "\n".join(line for line in body.decode("utf-8", "replace").splitlines()
                     if "[flow] resumen del run " in line or "[mercadolibre-reviews] MLC" in line)


def read_log(run_id):
    if not re.fullmatch(r"[A-Za-z0-9]{17}", str(run_id)) or not os.getenv("APIFY_TOKEN"):
        return ""
    try:
        return _read_summary(run_id)
    except (OSError, ValueError, KeyError, HTTPException):
        return ""


def check_log(log, catalog, rows):
    """Comprueba continuidad, límites y descartes. Nunca autoriza por sí solo el semáforo verde."""
    missing = {"state": "unavailable"}
    if not log or not isinstance(rows, list):
        return missing
    pages = re.findall(r"\[mercadolibre-reviews\] (MLC\d+) pagina (\d+): (\d+) registro", log)
    summaries = re.findall(r"\[flow\] resumen del run (\{.*\})", log)
    if len(summaries) != 1 or not pages:
        return missing
    try:
        info = json.loads(summaries[0])
        if info["source"] != "mercadolibre-reviews":
            return missing
        stats, emitter = info["stats"], info["emitter"]
        rejected = info.get("extra", {}).get("rejections", {})
        filtered = rejected.get("publishedAfter", 0)
        parsed = stats["parsed"]
        if not all(type(n) is int and n >= 0 for n in (filtered, parsed, emitter["limit"])):
            return missing
        counts = dict(pages=len(pages), received=len(rows), filtered=filtered, parsed=parsed)
        if (emitter["reachedLimit"] or info["billing"]["limitReached"] or
                stats["skippedOverLimit"] or len(rows) >= emitter["limit"]):
            return dict(counts, state="limit")
        dates = [parse_date(r.get("publishedAt")) for r in rows]
        ids = {review_id(r.get("id")) for r in rows}
        if (info["error"] is not None or not rows or None in dates or None in ids or len(ids) != len(rows)
                or any(not (r.get("productId") or r.get("object_id")) or
                       any(r.get(k) and r[k] != catalog for k in ("object_id", "productId")) for r in rows)
                or dates != sorted(dates, reverse=True)
                or any(c != catalog or int(p) != i or int(n) < 1 for i,(c,p,n) in enumerate(pages,1))
                or sum(int(n) for _,_,n in pages) != parsed or stats["requested"] != len(pages)
                or any(stats[k] != 0 for k in ("failed","blocked","skippedDuplicate","skippedIncomplete"))
                or emitter["duplicates"] or emitter["suppressed"]
                or emitter["emitted"] != len(rows) or stats["pushed"] != len(rows)
                or set(rejected) - {"publishedAfter"} or parsed != len(rows) + filtered):
            return dict(counts, state="inconsistent")
        return dict(counts, state="date_cutoff" if filtered else "no_cutoff")
    except (ValueError, TypeError, AttributeError, KeyError):
        return missing


def enrich_detail(db, catalog, analysis, refs, consult_log=False):
    """La vista histórica solo usa la captura original y su fecha de referencia."""
    quality = dict(analysis["review_quality"])
    quality["current_minimum_60d"] = int(os.environ.get("MIN_CL_REVIEWS_60D", "30"))
    if not consult_log and quality.get("variants"):
        return quality
    ref_time = parse_date(analysis.get("analysis_reference_at") or quality.get("reference_at"))
    captures = [s for s in refs if isinstance(s,dict) and s.get("source") in ("reviews","review_backup")]
    if not ref_time or len(captures) != 1 or analysis.get("catalog",catalog) != catalog:
        return quality
    ref = captures[0]
    run_id = ref.get("run_id") or ref.get("actor_run_id")
    if not run_id:
        return quality
    raw = db.execute("""SELECT payload,captured_at FROM raw_results
        WHERE catalog_id=%s AND source=%s AND actor_run_id=%s AND captured_at<=%s LIMIT 1""",
        (catalog, ref["source"], run_id, ref_time)).fetchone()
    if not raw or not isinstance(raw["payload"],list):
        return quality
    captured = parse_date(raw["captured_at"])
    if not captured or (ref.get("captured_at") and captured != parse_date(ref["captured_at"])):
        return quality
    rows = raw["payload"]
    valid = verified_capture(rows,catalog,captured,ref_time,ref["source"])
    variants = variant_counts(valid,ref_time)
    windows = {k:sum(v[k] for v in variants.values()) for k in ("7","30","60","90")}
    same = len(valid) == quality.get("chile_dated") and windows == quality.get("windows_cl_observed")
    if same and variants and "variants" not in quality:
        quality["variants"] = variants
    if consult_log and ref["source"] == "reviews":
        check = ref.get("page_check")
        if not isinstance(check,dict) or check.get("received") != len(rows):
            check = check_log(read_log(run_id),catalog,rows)
        quality["capture_check"] = dict(check, matched=same, valid_cl=len(valid), received=len(rows),
                                         captured_at=captured.isoformat())
    return quality
