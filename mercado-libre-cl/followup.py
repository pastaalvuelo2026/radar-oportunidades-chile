"""Seguimiento a partir de capturas reales. Las fechas de prueba se inyectan solo en tests."""
from datetime import datetime, timedelta, timezone
import json
import os
import time
import uuid

UNKNOWN = "no sé"


def scheduled_allowed(now):
    # Tres días de reintentos para una sola aceptación. Nunca ejecutar el año siguiente.
    return now.year == 2026 and now.month == 12 and 26 <= now.day <= 28


def due_at(finished_at):
    if not finished_at or not finished_at.tzinfo:
        raise ValueError("Se requiere fecha de término con zona horaria")
    return finished_at + timedelta(days=7)


def momentum(counts, coverage, threshold=None, minimum=None):
    threshold = float(threshold if threshold is not None else os.getenv("MOMENTUM_THRESHOLD_PCT", "30"))
    minimum = int(minimum if minimum is not None else os.getenv("MIN_CL_REVIEWS_60D", "30"))
    if threshold < 0 or minimum < 1:
        raise ValueError("Umbrales inválidos")
    changes = [((counts[i] / counts[i + 1]) - 1) * 100
               if counts[i] is not None and counts[i + 1] else None for i in (0, 1)]
    direction = ("No evaluable" if changes[0] is None else "Acelerando" if changes[0] > threshold + 1e-9
                 else "Desacelerando" if changes[0] < -threshold - 1e-9 else "Estable")
    valid = bool(coverage and all(x is not None for x in counts) and sum(counts[:2]) >= minimum
                 and all(x is not None for x in changes))
    status = ("validado" if valid else "observado provisional" if changes[0] is not None
              else "no evaluable")
    return {"status": status, "direction": direction, "changes_pct": changes,
            "repeated_acceleration": valid and all(x > threshold for x in changes)}


def compare(old, new):
    same_rank = bool(old.get("rank_scope") and old.get("rank_scope") == new.get("rank_scope"))
    rank = (old["rank"] - new["rank"] if same_rank and isinstance(old.get("rank"), int)
            and isinstance(new.get("rank"), int) else None)
    a, b = old.get("sellers"), new.get("sellers")
    same_sellers = old.get("seller_scope") == new.get("seller_scope")
    sellers = sorted(set(b) - set(a)) if a is not None and b is not None and same_sellers else None
    a_ids, b_ids = old.get("review_ids"), new.get("review_ids")
    reviews = len(set(b_ids) - set(a_ids)) if a_ids is not None and b_ids is not None else None
    p, q = old.get("price"), new.get("price")
    price = ((q / p - 1) * 100 if isinstance(p, (int, float)) and p > 0
             and isinstance(q, (int, float)) and old.get("currency")
             and old["currency"] == new.get("currency")
             and old.get("price_scope") == new.get("price_scope") else None)
    return {"rank_change": rank, "first_observed_sellers": sellers,
            "seller_count_change": len(set(b)) - len(set(a)) if sellers is not None else None,
            "new_review_ids": reviews, "price_change_pct": round(price, 4) if price is not None else None,
            "sold_comparable": bool((old.get("sold_listing") or old.get("listing"))
                                    and (old.get("sold_listing") or old.get("listing")) ==
                                        (new.get("sold_listing") or new.get("listing"))
                                    and old.get("sold_scope") and old.get("sold_scope") == new.get("sold_scope")
                                    and old.get("sold") and new.get("sold")),
            "sold_before": old.get("sold"), "sold_after": new.get("sold"),
            "sold_listing_before": old.get("sold_listing") or old.get("listing"),
            "sold_listing_after": new.get("sold_listing") or new.get("listing")}


def commercial_stage(evidence):
    # Una muestra de publicaciones no demuestra saturación del mercado.
    m = evidence.get("momentum") or {}
    threshold = float(os.getenv("MOMENTUM_THRESHOLD_PCT", "30"))
    if m.get("status") != "validado":
        return "No evaluable"
    changes = m.get("changes_pct") or []
    if len(changes) == 2 and all(x is not None and x < -threshold for x in changes) and evidence.get("rank_worsened") and evidence.get("trends_falling"):
        return "Contracción"
    if m.get("repeated_acceleration") and evidence.get("seller_growth") and evidence.get("trends_rising"):
        return "Expansión"
    if m.get("repeated_acceleration") and evidence.get("rank_improved"):
        return "Aceleración"
    if evidence.get("representative_sample") and evidence.get("seller_growth") and evidence.get("price_falling") and all(
            x is not None and x <= threshold for x in changes) and len(changes) == 2:
        return "Saturación"
    if evidence.get("representative_sample") and evidence.get("seller_count", 0) >= 5 and m.get("direction") == "Estable":
        return "Mercado competitivo"
    if evidence.get("verified_launch_date") and evidence.get("trends_rising") and m.get("repeated_acceleration"):
        return "Emergente"
    return "No evaluable"


def coverage_verified(proof, catalog, captured_at):
    """Requiere una auditoría de las tres ventanas, vinculada a la captura exacta."""
    if not isinstance(proof, dict) or proof.get("catalog") != catalog or not proof.get("method"):
        return False
    if proof.get("contradictions") or proof.get("pagination_complete") is not True:
        return False
    try:
        windows = proof["windows"]
        return len(windows) == 3 and all(
            w.get("complete") is True
            and datetime.fromisoformat(w["start"]) == captured_at - timedelta(days=30 * (i + 1))
            and datetime.fromisoformat(w["end"]) == captured_at - timedelta(days=30 * i)
            for i, w in enumerate(windows))
    except (KeyError, TypeError, ValueError):
        return False


def baseline_info(row):
    if not row or row["status"] not in ("complete", "partial") or not row["finished_at"]:
        raise ValueError("Se requiere una investigación finalizada")
    d = row["details"]
    if d.get("kind") == "category":
        catalogs = list(dict.fromkeys(d.get("finalists") or []))
    elif d.get("kind") == "followup":
        catalogs = list(dict.fromkeys(d.get("catalogs") or []))
    elif d.get("kind") == "listing":
        catalogs = ["listing:" + d["subject_id"]]
    else:
        catalogs = [row["catalog_id"]]
    if any(not isinstance(c, str) or not __import__("re").fullmatch(r"(listing:)?MLC[0-9]+", c) for c in catalogs):
        raise ValueError("Identidad de seguimiento inválida")
    if not catalogs or len(catalogs) > 5:
        raise ValueError("Investigación sin finalistas válidos")
    return {"baseline_id": str(row["id"]), "catalogs": catalogs,
            "next_followup_at": due_at(row["finished_at"]).isoformat()}


def plan_followup(db, baseline_id):
    ident = uuid.UUID(str(baseline_id))
    row = db.execute("SELECT *, now() AS db_now FROM research_runs WHERE id=%s", (ident,)).fetchone()
    info = baseline_info(row)
    return row, dict(info, eligible=row["db_now"] >= due_at(row["finished_at"]),
                     network_extractions=False, max_usd=2, monthly_cap_usd=100)


def read_sources(db, refs):
    data = {}
    for ref in refs or []:
        row = db.execute("SELECT payload FROM raw_results WHERE source=%s AND actor_run_id=%s",
                         (ref["source"], ref["run_id"])).fetchone()
        if row:
            data[ref["source"]] = row["payload"]
    return data


def capture_values(catalog, analysis, sources, category_sources):
    listings = {}
    for kind in ("products", "competition"):
        for x in sources.get(kind, []):
            if x.get("product_id") == catalog and x.get("id"):
                listings.setdefault(str(x["id"]), x)
    sample = [x for x in category_sources.get("category_sample", []) if x.get("product_id") == catalog]
    seller_rows = sample if sample else list(listings.values())
    sellers = sorted({str(x["seller_id"]) for x in seller_rows if x.get("seller_id")})
    reviews = sources.get("reviews") or sources.get("review_backup")
    from analysis_product import review_id, country
    ids, cl_ids = set(), set()
    for x in reviews or []:
        if (x.get("productId") or x.get("object_id")) != catalog:
            continue
        from analysis_product import parse_date
        rid = review_id(x.get("id"))
        published = parse_date(x.get("publishedAt"))
        reference = parse_date(analysis.get("analysis_reference_at"))
        if rid and published and reference and published <= reference and country(x.get("authorCountry")) == "Chile confirmado":
            ids.add(rid)
            cl_ids.add(rid)
    def number(value):
        return value if isinstance(value, (float, int)) and not isinstance(value, bool) else None
    rank = analysis.get("ranking_position")
    scope = analysis.get("ranking_category")
    price = number(analysis.get("price_median_clp"))
    listing = analysis.get("listing")
    sold_listing = listing
    sold = listings.get(str(listing), {}).get("sold_quantity")
    if not isinstance(sold, str):
        sold = None
    rank_rows = category_sources.get("category_ranking") or sources.get("ranking") or []
    ranked = next((r for r in rank_rows if r.get("productId") == catalog
                   and r.get("itemId") and isinstance(r.get("soldText"), str)), {})
    if not sold and ranked:
        sold, sold_listing = ranked["soldText"], ranked["itemId"]
    return {"rank": rank if isinstance(rank, int) else None,
            "rank_scope": scope if scope not in (None, UNKNOWN) else None,
            "sellers": sellers or None, "seller_scope": "muestra categoría" if sample else "publicaciones producto",
            "price": price, "currency": "CLP" if price is not None else None,
            "price_scope": "publicaciones producto", "review_ids": sorted(ids) if ids else None,
            "cl_review_ids": sorted(cl_ids) if ids else None,
            "listing": listing if listing not in (None, UNKNOWN) else None,
            "sold": sold, "sold_listing": sold_listing if sold else None,
            "sold_scope": "publicación" if sold else None,
            "decision": analysis.get("decision", "En seguimiento"),
            "trends": analysis.get("trends"), "trend_change": number(analysis.get("trend_change_observed_pct"))}


def trend_comparison(old, new):
    from urllib.parse import urlparse, parse_qs
    def concepts(value):
        out = set()
        for t in value if isinstance(value, list) else []:
            query = parse_qs(urlparse(str(t.get("url") or "")).query)
            if query.get("geo") == ["CL"] and query.get("q") and query.get("date"):
                out.add((query["q"][0].casefold(), query["date"][0]))
        return out
    common = sorted(concepts(old.get("trends")) & concepts(new.get("trends")))
    if not common:
        return {"status": UNKNOWN}
    return {"status": "mismo concepto y período solicitado", "concepts": common,
            "before_within_capture_pct": old.get("trend_change"),
            "after_within_capture_pct": new.get("trend_change"),
            "note": "Índices normalizados por captura; no restar niveles entre capturas."}


def run_followup(baseline_id, deadline=None, dry_run=False):
    import agent
    import category_agent as category
    from analysis_product import analyze
    with agent.connect() as db:
        baseline, plan = plan_followup(db, baseline_id)
        if dry_run or not plan["eligible"]:
            return dict(plan, technical_status="planned" if dry_run else "not_due")
        cutoff = due_at(baseline["finished_at"])
        parent = baseline["details"]
        catalogs = plan["catalogs"]
        cat = baseline["catalog_id"] if parent.get("kind") == "category" else parent.get("category")
        is_category = bool(cat and len(catalogs) > 0 and cat != catalogs[0])
        # Un ID determinista impide crear investigaciones duplicadas al repetir la solicitud.
        run_id = uuid.uuid5(uuid.NAMESPACE_URL, "mercado-libre-cl:followup:" + plan["baseline_id"])
        initial = {"kind": "followup", "parent_run_id": plan["baseline_id"], "catalogs": catalogs,
                   "category": cat if is_category else None, "results": {}, "sources": []}
        if baseline["catalog_id"] is None and len(catalogs) == 1 and catalogs[0].startswith("listing:"):
            db.execute("""INSERT INTO research_runs(id,catalog_id,subject_type,subject_id,url,status,details)
                VALUES (%s,NULL,'listing',%s,%s,'pending',%s::jsonb) ON CONFLICT (id) DO NOTHING""",
                (run_id, catalogs[0].split(":", 1)[1], baseline["url"], json.dumps(initial)))
        else:
            db.execute("""INSERT INTO research_runs(id,catalog_id,url,status,details)
                VALUES (%s,%s,%s,'pending',%s::jsonb) ON CONFLICT (id) DO NOTHING""",
                (run_id, baseline["catalog_id"], baseline["url"], json.dumps(initial)))
        current = db.execute("SELECT * FROM research_runs WHERE id=%s", (run_id,)).fetchone()
        if current["status"] == "complete":
            return {"run_id": str(run_id), "technical_status": "complete", "reused": True,
                    "cost_usd": str(current["cost_usd"]), "catalogs": catalogs}
        claim = db.execute("""UPDATE research_runs SET status='running',
            details=jsonb_set(details,'{lease_until}',to_jsonb((now()+interval '300 seconds')::text))
            WHERE id=%s AND (status <> 'running' OR
            coalesce((details->>'lease_until')::timestamptz,'epoch') < now()) RETURNING id""",
            (run_id,)).fetchone()
        if not claim:
            return {"run_id": str(run_id), "technical_status": "running", "retry": True}
        details = current["details"]
        limitations = []
        try:
            details["receipts"] = details.get("receipts", []) + category.reconcile_failed_runs(
                db, run_id, details.get("results", {}))
            cat_data, cat_used = {}, []
            if is_category:
                cat_data, issues, cat_used = category.collect_category(
                    db, run_id, cat, baseline["url"], deadline, details.get("sources", []), cutoff)
                limitations.extend(issues)
            old_cat = read_sources(db, parent.get("sources", [])) if is_category else {}
            # Se siguen los catálogos originales aunque ya no estén entre los primeros cinco.
            ranking_rows = cat_data.get("category_ranking", [])
            for catalog_id in catalogs:
                if details.get("results", {}).get(catalog_id, {}).get("done"):
                    continue
                if deadline and time.monotonic() > deadline - 40:
                    limitations.append("Tiempo insuficiente; repetir la solicitud para recuperar")
                    break
                old_item = (parent.get("results") or {}).get(catalog_id, {})
                old_analysis = old_item.get("analysis") or parent.get("analysis") or {}
                old_refs = old_item.get("sources") or parent.get("sources", [])
                if not old_analysis:
                    limitations.append(catalog_id + ": falta análisis base")
                    continue
                if catalog_id.startswith("listing:"):
                    from selection_audit import listing_analysis
                    listing = catalog_id.split(":", 1)[1]
                    sample = next((x for x in cat_data.get("category_sample", []) if x.get("id") == listing), None)
                    ref = next((x for x in cat_used if x["source"] == "category_sample"), None)
                    if not is_category:
                        from listing_agent import find_capture
                        capture = find_capture(db, listing, cutoff)
                        if capture:
                            sample = next((x for x in capture["payload"] if x.get("id") == listing), None)
                            ref = {"source": "category_sample", "run_id": capture["actor_run_id"],
                                   "captured_at": str(capture["captured_at"]), "acquisition": "reutilizada"}
                    if not sample or not ref:
                        limitations.append(catalog_id + ": falta captura posterior comparable")
                        continue
                    ident = __import__("selection_audit").identity(sample)
                    if not ident or ident["catalog_id"]:
                        limitations.append(catalog_id + ": identidad cambió; requiere revisión")
                        continue
                    result = listing_analysis({**ident, "rows": [sample]}, ref)
                    result["category"] = cat
                    old_price, new_price = old_analysis.get("price_median_clp"), result.get("price_median_clp")
                    delta = (new_price / old_price - 1) * 100 if isinstance(old_price, (int, float)) and old_price > 0 and isinstance(new_price, (int, float)) else None
                    changes = {"price_change_pct": delta, "sold_before": old_analysis.get("sold_text"),
                               "sold_after": result.get("sold_text"), "sold_comparable": False,
                               "sold_listing_after": listing, "new_review_ids": None,
                               "first_observed_sellers": None, "rank_change": None, "seller_count_change": None,
                               "trends": None}
                    comparison = {"date": datetime.now(timezone.utc).isoformat(), "changes": changes,
                                  "commercial_stage": "No evaluable", "previous_decision": old_analysis.get("decision"),
                                  "decision_changed": False}
                    details.setdefault("results", {})[catalog_id] = {"analysis": result, "comparison": comparison,
                        "sources": [ref], "limitations": ["Reseñas de publicación no verificadas"], "done": True}
                    db.execute("UPDATE research_runs SET details=(%s::jsonb || jsonb_build_object('capture_claims',coalesce(details->'capture_claims','{}'::jsonb))) WHERE id=%s", (json.dumps(details, ensure_ascii=False), run_id))
                    limitations.append(catalog_id + ": reseñas de publicación no verificadas")
                    continue
                entry = next((x for x in ranking_rows if x.get("productId") == catalog_id), None)
                override = [dict(entry, rankingCategoryId=cat)] if entry else []
                resolved, sources, issues, used = agent.collect(
                    db, run_id, catalog_id, "https://www.mercadolibre.cl/p/" + catalog_id,
                    deadline, ranking_override=override if is_category else None, min_captured_at=cutoff)
                if resolved != catalog_id:
                    issues.append("Identidad de catálogo distinta de la base")
                from review_scope import load_commercial_reviews
                analysis_reference = datetime.now(timezone.utc)
                review_data = load_commercial_reviews(db, catalog_id, used, analysis_reference)
                listings = {}
                for kind in ("products", "competition"):
                    for x in sources.get(kind, []):
                        if x.get("product_id") == catalog_id and x.get("id"):
                            listings.setdefault(str(x["id"]), x)
                from analysis_product import parse_date
                review_ref = next((x for x in used if x["source"] in ("reviews", "review_backup")), {})
                analysis_at = parse_date(review_ref.get("captured_at")) or datetime.now(timezone.utc)
                proof = (details.get("coverage_audits") or {}).get(catalog_id)
                if proof and proof.get("actor_run_id") != review_ref.get("run_id"):
                    proof = None
                verified = coverage_verified(proof, catalog_id, analysis_at)
                result = analyze(catalog_id, list(listings.values()), review_data, sources.get("ranking"),
                                 sources.get("trends"), now=analysis_at,
                                 coverage_evidence=proof if verified else None,
                                 observed_comparable=False)
                result["category"] = cat if is_category else old_analysis.get("category", UNKNOWN)
                old = capture_values(catalog_id, old_analysis, read_sources(db, old_refs), old_cat)
                new = capture_values(catalog_id, result, sources, cat_data)
                change = compare(old, new)
                change["new_chilean_review_ids"] = (len(set(new["cl_review_ids"]) - set(old["cl_review_ids"]))
                    if old["cl_review_ids"] is not None and new["cl_review_ids"] is not None else None)
                change["trends"] = trend_comparison(old, new)
                counts = [v if isinstance(v, int) else None for v in result["counts_cl_30d"]]
                # Los actores actuales no acreditan por sí solos paginación exhaustiva.
                m = momentum(counts, verified)
                trend = change["trends"]
                trend_after = trend.get("after_within_capture_pct")
                stage = commercial_stage({"momentum": m,
                    "rank_improved": change["rank_change"] is not None and change["rank_change"] > 0,
                    "rank_worsened": change["rank_change"] is not None and change["rank_change"] < 0,
                    "seller_growth": change["seller_count_change"] is not None and change["seller_count_change"] > 0,
                    "price_falling": change["price_change_pct"] is not None and change["price_change_pct"] < 0,
                    "trends_rising": isinstance(trend_after, (int, float)) and trend_after > 30,
                    "trends_falling": isinstance(trend_after, (int, float)) and trend_after < -30})
                previous = old["decision"]
                # Sin cobertura demostrada, una variación de muestra no cambia la decisión.
                result["decision"] = (result["decision"] if m["status"] == "validado" else
                    previous if previous in ("Candidato", "En seguimiento", "Descartado") else "En seguimiento")
                result["momentum_status"] = m["status"]
                result["momentum"] = m["direction"] + " (" + m["status"] + ")"
                result["momentum_observed"] = m["direction"] if m["status"] != "no evaluable" else "no evaluable"
                result["momentum_validated"] = m["direction"] if m["status"] == "validado" else "no evaluable"
                result["signals"]["momentum"] = {
                    "color": ("verde" if m["direction"] == "Acelerando" else "rojo"
                              if m["direction"] == "Desacelerando" else "amarillo")
                              if m["status"] == "validado" else "amarillo" if m["status"] != "no evaluable" else "gris",
                    "evidence": proof["method"] if verified else "Variación observada; cobertura sin demostrar",
                    "confidence": "media" if m["status"] == "validado" else "baja"}
                result["variation_observed_pct"] = [x if x is not None else UNKNOWN for x in m["changes_pct"]]
                result["reason"] += (" Decisión reevaluada con evidencia validada." if m["status"] == "validado"
                                     else " Decisión anterior conservada por falta de cobertura demostrada.")
                comparison = {"date": datetime.now(timezone.utc).isoformat(), "changes": change,
                              "momentum": m, "commercial_stage": stage, "previous_decision": previous,
                              "decision_changed": result["decision"] != previous}
                details.setdefault("results", {})[catalog_id] = {"analysis": result, "comparison": comparison,
                    "sources": used, "limitations": issues, "done": not issues}
                details["sources"] = cat_used
                db.execute("UPDATE research_runs SET details=(%s::jsonb || jsonb_build_object('capture_claims',coalesce(details->'capture_claims','{}'::jsonb))) WHERE id=%s",
                           (json.dumps(details, ensure_ascii=False), run_id))
                limitations.extend(catalog_id + ": " + issue for issue in issues)
            cost = db.execute("SELECT cost_usd,reserved_usd FROM research_runs WHERE id=%s", (run_id,)).fetchone()
            results = details.get("results", {})
            complete = len(results) == len(catalogs) and all(x.get("done") for x in results.values()) and not limitations
            status = "complete" if complete else "partial"
            next_time = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
            control = [str(run_id), datetime.now(timezone.utc).isoformat(),
                       json.dumps(cat_used), float(cost["cost_usd"]), status, "; ".join(limitations), next_time]
            try:
                for catalog_id, item in results.items():
                    result, comparison = item["analysis"], item["comparison"]
                    change = comparison["changes"]
                    product_url = ("https://articulo.mercadolibre.cl/MLC-" + catalog_id.split(":", 1)[1][3:]
                                   if catalog_id.startswith("listing:") else "https://www.mercadolibre.cl/p/" + catalog_id)
                    radar, _ = agent.sheet_rows(catalog_id, product_url,
                        {}, result, run_id, item["sources"], item["limitations"], 0)
                    radar += [cat or UNKNOWN, UNKNOWN, UNKNOWN, UNKNOWN, UNKNOWN, UNKNOWN, UNKNOWN,
                              result.get("momentum_observed", UNKNOWN), "no evaluable",
                              json.dumps(result.get("daily_observed")), json.dumps(result.get("weekly_observed"))]
                    def show(v):
                        return UNKNOWN if v is None else json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v
                    radar += [comparison["date"], show(change["new_review_ids"]),
                              show(change["first_observed_sellers"]), show(change["rank_change"]),
                              show(change["seller_count_change"]), show(change["price_change_pct"]),
                              show({"antes": change["sold_before"], "después": change["sold_after"],
                                    "publicación": change["sold_listing_after"]}) if change["sold_comparable"] else UNKNOWN,
                              show(change["trends"]), comparison["commercial_stage"], comparison["previous_decision"],
                              result["reason"], next_time]
                    agent.publish(radar, control)
                if not results:
                    agent.publish(None, control)
            except Exception as exc:
                limitations.append("Google Sheets: " + type(exc).__name__)
                status = "partial"
            details["limitations"] = limitations
            db.execute("""UPDATE research_runs SET status=%s,finished_at=now(),details=(%s::jsonb || jsonb_build_object('capture_claims',coalesce(details->'capture_claims','{}'::jsonb))) WHERE id=%s""",
                       (status, json.dumps(details, ensure_ascii=False), run_id))
            return {"run_id": str(run_id), "technical_status": status, "catalogs": list(results),
                    "cost_usd": str(cost["cost_usd"]), "reserved_usd": str(cost["reserved_usd"]),
                    "limitations": limitations, "next_followup_at": next_time}
        except Exception as exc:
            db.execute("UPDATE research_runs SET status='partial',finished_at=now() WHERE id=%s", (run_id,))
            return {"run_id": str(run_id), "technical_status": "partial", "error": type(exc).__name__}
