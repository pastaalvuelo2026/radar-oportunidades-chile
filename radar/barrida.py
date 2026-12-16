"""Barrida del Radar desde Codex. Drive realiza la lectura y escritura de Sheets."""

import argparse
import concurrent.futures
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import time
import urllib.parse as url
import urllib.request as http
import urllib.error
from zoneinfo import ZoneInfo

from .decision import interest, prioritize, units
from .resenas import evidence as review_evidence
from .ventas_mes import monthly

API = "https://api.apify.com/v2/"
FX = "https://mindicador.cl/api/dolar"
ACTORS = {
    "AyudaMLC": "apify/google-search-scraper",
    "MLCReviews": "hyperbach/mercadolibre-reviews-scraper",
    "MLC3": "sourabhbgp/mercadolibre-scraper",
    "MLC2": "lergassy/mercadolibre-products-scraper",
    "Meta2": "igolaizola/facebook-ad-library-scraper",
    "MLC": "jchame/mercadolibre-chile-scraper",
    "Falabella": "kareninatech/falabella-scraper",
    "Trends": "tenfoldfleet/google-trends-scraper",
    "TikTok": "clockworks/tiktok-scraper",
    "Meta": "rastriq/fb-adlibrary-scraper",
}
PROXY = {
    "useApifyProxy": True,
    "apifyProxyGroups": ["RESIDENTIAL"],
    "apifyProxyCountry": "CL",
}


def dump(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def check(ok, message):
    if not ok:
        raise ValueError(message)


def now():
    return dt.datetime.now(ZoneInfo("America/Santiago"))


def request(address, body=None, headers=None, maximum=6000000):
    req = http.Request(
        address,
        None if body is None else dump(body).encode(),
        {"Content-Type": "application/json", **(headers or {})},
    )
    for retry in range(4):
        try:
            with http.urlopen(req, timeout=35) as res:
                raw = res.read(maximum + 1)
                check(len(raw) <= maximum, "Respuesta supera el límite de lectura")
                return json.loads(raw)
        except urllib.error.HTTPError as e:
            if e.code != 429 or retry == 3 or body is not None:
                raise
            time.sleep(2**retry)


def api(path, body=None):
    result = request(
        API + path, body, {"Authorization": "Bearer " + os.environ["APIFY_TOKEN"]}
    )
    return result if isinstance(result, list) else result["data"]


def sql(query, *params):
    dsn = os.environ["DATABASE_URL"]
    host = url.urlparse(dsn).hostname
    check(host and host.endswith(".neon.tech"), "Se requiere Neon")
    return request(
        "https://" + host + "/sql",
        {"query": query, "params": list(params)},
        {"Neon-Connection-String": dsn},
        12000000,
    )["rows"]


def inputs(q, n):
    return {
        "MLC2": dict(
            mode="search",
            searchTerms=[q],
            country="CL",
            maxItems=n,
            proxyConfiguration=PROXY,
        ),
        "Meta2": dict(query=q, country="CL", maxItems=n, fetchDetails=False),
        "MLC": dict(
            searchQueries=[q],
            maxItems=n,
            maxItemsPerQuery=n,
            maxPagesPerQuery=1,
            proxyConfiguration=PROXY,
            htmlRetryCount=0,
            browserRetryCount=0,
        ),
        "Falabella": dict(
            search_terms=[q],
            max_items=n,
            fetch_details=False,
            split_large_searches=False,
            proxyConfiguration={"useApifyProxy": False},
        ),
        "Trends": dict(
            searchTerms=[q],
            geo="CL",
            timeRange="today 3-m",
            maxItems=1,
            includeRegions=False,
            hl="es-CL",
        ),
        "TikTok": dict(
            searchQueries=[q],
            resultsPerPage=n,
            proxyCountryCode="CL",
            commentsPerPost=0,
        ),
        "Meta": dict(keyword=q, country="CL", maxResults=n, proxyConfiguration=PROXY),
    }


def inspect_actor(source, data, tier):
    actor = ACTORS[source]
    path = "acts/" + actor.replace("/", "~")
    meta = api(path)
    build = api(path + "/builds/default")
    definition = build["actorDefinition"]
    props = definition["input"]["properties"]
    doc = definition["readme"].lower()
    check(
        build["status"] == "SUCCEEDED" and set(data) <= props.keys(), "Esquema cambiado"
    )
    for k, v in data.items():
        if props[k].get("enum"):
            check(v in props[k]["enum"], "Valor no admitido " + k)
    check(
        {
            "AyudaMLC": "countrycode" in doc and "chile" in dump(props.get("countryCode", {})).lower()
            and data.get("countryCode") == "cl" and data.get("maxPagesPerQuery") == 1
            and 1 <= len(data.get("queries", "").splitlines()) <= 5
            and all(q.startswith(("site:mercadolibre.cl ", "site:developers.mercadolibre.cl ",
                                  "site:vendedores.mercadolibre.cl "))
                    for q in data.get("queries", "").splitlines()),
            "MLCReviews": "mlc chile" in doc and "review_site" in doc
            and "mlc" in props.get("productUrls", {}).get("description", "").lower()
            and bool(data.get("productUrls"))
            and all(re.fullmatch(r"https://www\.mercadolibre\.cl/[\w-]+/(?:up|p)/MLCU?\d+", u)
                    for u in data["productUrls"]),
            "MLC2": "mercadolibre.cl" in dump(props) and "chile" in doc,
            "MLC3": "mercadolibre.cl" in doc and "chile" in doc
            and "chile" in dump(props.get("country", {})).lower()
            and bool(data.get("productUrls"))
            and all(re.fullmatch(r"https://articulo\.mercadolibre\.cl/MLC-\d+-_JM", u)
                    for u in data["productUrls"]),
            "Meta2": "country" in doc
            and "CL" in props.get("country", {}).get("enum", []),
            "MLC": "mercadolibre.cl" in doc,
            "Falabella": "falabella chile" in doc,
            "Trends": "country" in props.get("geo", {}).get("description", "").lower()
            and "geo" in doc,
            "Meta": "CL" in props.get("country", {}).get("enum", []),
            "TikTok": "CL" in props.get("proxyCountryCode", {}).get("enum", []),
        }[source],
        "Revisar Chile",
    )
    pricing = "https://apify.com/" + actor + "/pricing"
    with http.urlopen(pricing, timeout=25) as response:
        page = re.sub(r"\s+", " ", re.sub("<[^>]+>", " ", response.read().decode()))
    check(
        "Platform costs Included Included Included Included" in page,
        "Costos externos sin validar",
    )
    price = max(
        (
            p
            for p in meta["pricingInfos"]
            if dt.datetime.fromisoformat(p["startedAt"].replace("Z", "+00:00")) <= now()
        ),
        key=lambda p: p["startedAt"],
    )
    check(price["pricingModel"] == "PAY_PER_EVENT", "Revisar modelo")
    events = price["pricingPerEvent"]["actorChargeEvents"]
    rates = {
        k: (
            v["eventPriceUsd"]
            if "eventPriceUsd" in v
            else v["eventTieredPricingUsd"][tier]["tieredEventPriceUsd"]
        )
        for k, v in events.items()
    }
    cap = 0.50 if source == "TikTok" else 0.05
    if source == "AyudaMLC":
        cap = 0.50
    if source == "MLCReviews":
        check(set(rates) == {"start", "review"} and 0 < data["maxItems"] <= 90
              and data["includeStarsOnly"] is False and data["sort"] == "newest"
              and data["sitePools"] == "own" and 0 < data["maxReviewsPerProduct"]
              and data["maxReviewsPerProduct"] * len(data["productUrls"]) <= data["maxItems"],
              "Revisar límites de reseñas")
        cap = 0.40
        check(rates["start"] + rates["review"] * data["maxItems"] <= cap,
              "El costo de reseñas podría superar el límite")
    check(
        (price.get("minimalMaxTotalChargeUsd") or 0) <= cap, "Mínimo superior al tope"
    )
    return dict(
        actor=actor,
        path=path,
        build=build["buildNumber"],
        memory=meta["defaultRunOptions"]["memoryMbytes"],
        rates=rates,
        cap=cap,
        pricing=pricing,
        input=data,
        tier=tier,
        platform="incluida",
    )


def prepare(q, n, sources, budget):
    check(
        1 <= n <= 20 and q.strip() and "," not in q and len(q) < 120,
        "Una consulta y 1–20 resultados",
    )
    fx = request(FX)["serie"][0]
    check(
        0 <= (now().date() - dt.date.fromisoformat(fx["fecha"][:10])).days <= 5
        and fx["valor"] > 0,
        "Tipo de cambio",
    )
    account = api("users/me")
    plan = account["plan"]
    units = plan["planPricing"]["chargeableServiceUnitPricesUsd"]
    fees = {
        k: units[k]
        for k in (
            "ACTOR_COMPUTE_UNITS",
            "PROXY_RESIDENTIAL_TRANSFER_GBYTES",
            "DATASET_READS",
            "DATA_TRANSFER_EXTERNAL_GBYTES",
        )
    }
    jobs = {}
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        pending = {
            s: pool.submit(inspect_actor, s, inputs(q, n)[s], plan["tier"])
            for s in sources
        }
        for s, task in pending.items():
            try:
                jobs[s] = task.result()
            except Exception as exc:
                print(s, type(exc).__name__, str(exc)[:90])
    check(jobs, "Sin actores verificados")
    reserve = round(sum(x["cap"] for x in jobs.values()) + 0.10, 4)
    limits = api("users/me/limits")
    check(
        reserve
        <= limits["limits"]["maxMonthlyUsageUsd"]
        - limits["current"]["monthlyUsageUsd"],
        "Saldo insuficiente",
    )
    check(reserve * fx["valor"] * 1.25 <= min(budget, 3000), "Presupuesto excedido")
    check(
        fees["DATASET_READS"] * 500 + fees["DATA_TRANSFER_EXTERNAL_GBYTES"] * 0.05
        < 0.10,
        "Revisar lectura",
    )
    key = hashlib.sha256(dump([q.casefold(), n]).encode()).hexdigest()[:12]
    batch = "CL-" + now().strftime("%Y%m%d") + "-" + key
    old = sql(
        "select ejecucion_id,estado,actor_run_id from radar.ejecuciones where ejecucion_id like $1",
        batch + "-%",
    )
    if old:
        print("Reanudando", batch, file=__import__("sys").stderr)
    check(len(jobs) == len(sources), "Revisar actores antes de registrar la barrida")
    data = dict(
        id=batch,
        query=q,
        checked=now().isoformat(),
        fx=fx,
        fx_url=FX,
        fees=fees,
        jobs=jobs,
        reserve=reserve,
        budget=budget,
    )
    return data


def run_job(p, source):
    job = p["jobs"][source]
    key = p["id"] + "-" + source
    prior = sql(
        """select ejecucion_id from radar.ejecuciones where actor=$1
        and lower(trim(nicho))=lower(trim($2)) and ejecucion_id<>$3
        and (estado='En curso' or (estado in ('Completa','Parcial') and fecha_inicio>now()-interval '24 hours'))""",
        job["actor"],
        p["query"],
        key,
    )
    check(not prior, "Recuperar investigación anterior en Neon")
    old = sql(
        "select actor_run_id, estado from radar.ejecuciones where ejecucion_id=$1", key
    )
    if old:
        if old[0]["estado"] in ("Completa", "Fallida", "Parcial"):
            return "Reutilizada"
        rid = old[0]["actor_run_id"]
        check(rid, "Inicio ambiguo. Conciliar con Apify antes de repetir")
    else:
        check(
            0
            <= (now() - dt.datetime.fromisoformat(p["checked"])).total_seconds()
            < 900,
            "Actualizar tarifas",
        )
        check(
            job == inspect_actor(source, job["input"], job["tier"]),
            "Tarifas o versión cambiaron",
        )
        saved = sql(
            """insert into radar.ejecuciones(ejecucion_id,modalidad,nicho,fuente,actor,parametros,
          tarifa_vigente,fuente_tarifa,fecha_verificacion_tarifa,costo_maximo_usd)
          values($1,'Piloto técnico',$2,$3,$4,$5::jsonb,$6::jsonb,$7,$8,$9)
          on conflict do nothing returning ejecucion_id""",
            key,
            p["query"],
            source,
            job["actor"],
            dump(job["input"]),
            dump(dict(job=job, fx=p["fx"], fees=p["fees"])),
            job["pricing"],
            p["checked"],
            job["cap"],
        )
        check(saved, "Otra ejecución en curso")
        options = url.urlencode(
            dict(
                maxTotalChargeUsd=job["cap"],
                timeout=120,
                build=job["build"],
                memory=job["memory"],
            )
        )
        run = api(job["path"] + "/runs?" + options, job["input"])
        rid = run["id"]
        sql(
            "update radar.ejecuciones set actor_run_id=$2,dataset_id=$3 where ejecucion_id=$1",
            key,
            rid,
            run["defaultDatasetId"],
        )
        print(source, rid, run["options"].get("maxTotalChargeUsd"), flush=True)
    for attempt in range(32):
        run = api("actor-runs/" + rid)
        if run["status"] in ("SUCCEEDED", "FAILED", "TIMED-OUT", "ABORTED"):
            break
        time.sleep(4)
    else:
        return "Reanudar"
    ds = run["defaultDatasetId"]
    items = api("datasets/" + ds + "/items?limit=100&clean=false")
    check(len(items) < 100, "Revisar paginación")
    usable = any(i.get("type") not in ("error", "notice") for i in items)
    state = (
        "Completa"
        if usable and run["status"] == "SUCCEEDED"
        else "Parcial" if usable else "Fallida"
    )
    cost = None  # conciliación posterior al cierre
    sql(
        """with archivo as (insert into radar.registros_scraper(ejecucion_id,indice_registro,payload_original)
            select $1,ord-1,obj from jsonb_array_elements($2::jsonb) with ordinality as j(obj,ord)
            on conflict(ejecucion_id,indice_registro) do nothing)
            update radar.ejecuciones set fecha_fin=$3,costo_real_usd=$4,estado=$5,error=$6,
            referencia_resultados=$7 where ejecucion_id=$1""",
        key,
        dump(items),
        run["finishedAt"],
        cost,
        state,
        (
            None
            if state == "Completa"
            else run["status"] + " " + str(len(items)) + " filas"
        ),
        "https://console.apify.com/actors/runs/" + rid,
    )
    return [state, len(items), cost, run["options"].get("maxTotalChargeUsd")]


def execute(p, receipt):
    check(receipt == p["id"], "Falta verificar la fila de Ejecuciones")
    check(
        sum(j["cap"] for j in p["jobs"].values()) + 0.09999 <= p["reserve"]
        and p["reserve"] * p["fx"]["valor"] * 1.25 <= min(3000, p["budget"]),
        "Revisar reserva",
    )
    check(
        len(set(k.rstrip("2") for k in p["jobs"])) == len(p["jobs"]),
        "Solo un actor por fuente",
    )
    failures = []
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        jobs = {s: pool.submit(run_job, p, s) for s in p["jobs"]}
        for s, t in jobs.items():
            try:
                result = t.result()
                if result == "Reanudar":
                    failures.append(s)
                print(s, result, flush=True)
            except Exception as exc:
                failures.append(s)
                print(s, type(exc).__name__, str(exc)[:90], flush=True)
    check(not failures, "Revisar o reanudar " + str(failures))


def archive(batch):
    rows = sql(
        """select e.*,coalesce((select jsonb_agg(payload_original order by indice_registro)
        from radar.registros_scraper r where r.ejecucion_id=e.ejecucion_id),'[]') items
        from radar.ejecuciones e where ejecucion_id=$1 || fuente order by fuente""",
        batch + "-",
    )
    for x in rows:
        if isinstance(x["items"], str):
            x["items"] = json.loads(x["items"])
    return rows


def reconcile(x):
    if not x["actor_run_id"] or (
        x["costo_real_usd"] is not None
        and (now() - dt.datetime.fromisoformat(x["fecha_inicio"])).days >= 6
    ):
        if x["costo_real_usd"] is not None:
            x["costo_real_usd"] = float(x["costo_real_usd"])
        return
    try:
        run = api("actor-runs/" + x["actor_run_id"])
    except (urllib.error.URLError, TimeoutError):
        if x["costo_real_usd"] is not None:
            x["costo_real_usd"] = float(x["costo_real_usd"])
        return
    cost = run.get("usageTotalUsd")
    if cost is None or not run.get("finishedAt"):
        return
    error = (
        None
        if x["estado"] == "Completa"
        else (run.get("statusMessage") or run["status"])[:110]
    )
    sql(
        "update radar.ejecuciones set costo_real_usd=$2,error=$3 where ejecucion_id=$1",
        x["ejecucion_id"],
        round(cost, 8),
        error,
    )
    x["charged"] = run.get("chargedEventCounts", {})
    x["costo_real_usd"] = round(cost, 8)
    x["error"] = error


def pilot_rows(p):
    rates = "\n".join(
        j["actor"] + " " + dump(j["rates"]) + " " + j["pricing"]
        for _, j in sorted(p["jobs"].items())
    )
    details = "\n".join(
        s
        + " "
        + dump(j["input"])
        + " límite USD "
        + str(j["cap"])
        + " build "
        + j["build"]
        for s, j in sorted(p["jobs"].items())
    )
    return [
        p["id"],
        "Piloto técnico",
        p["query"],
        p["checked"],
        "",
        ", ".join(sorted(p["jobs"])),
        "",
        "En curso",
        "Pendiente",
        "",
        "",
        "Máximo USD " + str(p["reserve"]),
        "",
        "piloto-1",
        rates,
        "USD por evento",
        "MLC, MLC2 y TikTok residencial CL. Meta residencial. Plataforma incluida",
        p["checked"],
        p["reserve"],
        details,
        p["fx"]["valor"],
        FX + " " + p["fx"]["fecha"],
        dump(p["fees"]),
    ]


def extract_signals(source, items):
    if source == "Trends":
        for i in items:
            if i.get("geo") == "CL" and isinstance(i.get("timeline"), list):
                points = [
                    v["value"]
                    for v in i["timeline"]
                    if not v.get("isPartial")
                    and isinstance(v.get("value"), (int, float))
                ]
                if points:
                    yield [
                        "Interés relativo medio",
                        round(sum(points) / len(points), 2),
                        "índice 0–100",
                        len(points),
                        i.get("trendsUrl", ""),
                        "90 días · Chile · sin períodos parciales",
                    ]
                trend = interest(i["timeline"])
                if trend:
                    yield [
                        "Días con interés detectable", len(trend["active"]), "días de 90",
                        90, i.get("trendsUrl", ""),
                        f'{trend["start"]} a {trend["end"]}. Medias de 30 días {trend["means"]}. '
                        "Un cero puede reflejar volumen insuficiente.",
                    ]
    if source == "TikTok":
        videos = {i["id"]: i for i in items if i.get("id")}
        views = [
            i["playCount"]
            for i in videos.values()
            if isinstance(i.get("playCount"), int)
        ]
        if views:
            yield [
                "Visualizaciones acumuladas",
                sum(views),
                "vistas",
                len(views),
                next(iter(videos.values())).get("webVideoUrl", ""),
                f"El video más visto concentra {max(views)/sum(views):.1%} del total. Audiencia sin verificar"
                if sum(views) else "Proxy CL. País de la audiencia sin verificar",
            ]
    if source.startswith("Meta"):
        ads = {i["ad_archive_id"]: i for i in items if i.get("ad_archive_id")}
        if ads:
            yield [
                "Anuncios distintos",
                len(ads),
                "anuncios",
                len(items),
                "https://www.facebook.com/ads/library/?id=" + str(next(iter(ads))),
                str(len({i["page_id"] for i in ads.values() if i.get("page_id")}))
                + " páginas distintas · filtro CL · sin atribución de ventas",
            ]


def archived_details(batch, observations, evidence):
    """Use only exact Chilean listing matches from completed follow-up jobs."""
    rows = sql(
        """select e.ejecucion_id, e.fecha_fin, r.payload_original
           from radar.ejecuciones e join radar.registros_scraper r using(ejecucion_id)
           where starts_with(e.ejecucion_id,$1) and e.fuente='MLC3'
           and e.estado in ('Completa','Parcial') and e.parametros->>'mode'='product'
           order by e.fecha_fin, r.indice_registro""", batch + "-D"
    )
    ids = {o[2]: o[1] for o in observations if o[4] == "Mercado Libre"}
    details = {}
    for row in rows:
        i = row["payload_original"]
        if isinstance(i, str):
            i = json.loads(i)
        sku = i.get("itemId")
        if (sku not in ids or i.get("similarListing") or i.get("siteId") != "MLC"
                or i.get("currency") != "CLP" or i.get("country") != "CL"):
            continue
        day = str(row["fecha_fin"])[:10]
        details[sku] = dict(i, detail_day=day, detail_id=row["ejecucion_id"])
        key = row["ejecucion_id"]
        catalog = i.get("productId") or i.get("userProductId") or "no sé"
        for field, label, unit in (
            ("ratingCount", "Calificaciones", "calificaciones"),
            ("reviewCount", "Reseñas", "reseñas"),
            ("soldQuantity", "Contador de ventas", "unidades informadas"),
        ):
            value = i.get(field)
            if type(value) not in (float, int):
                continue
            note = f'{i.get("brand")} · catálogo {catalog} · oferta {sku}.'
            if field == "soldQuantity":
                note = (f"Catálogo {catalog} · oferta {sku}. Contador acumulado, atribución "
                        "al vendedor y período sin verificar. Excluir de la tasa mensual.")
            evidence.append([f"{key}-{sku}-{field}", ids[sku], key, day, "Mercado Libre",
                             "CL", label, str(value), value, unit, day, 1, i["url"], note])
    return details


def archived_reviews(batch, details):
    if not details:
        return
    jobs = sql(
        """select e.ejecucion_id, e.parametros->>'dateFrom' as cutoff,
        jsonb_agg(r.payload_original order by r.indice_registro) as items
        from radar.ejecuciones e join radar.registros_scraper r using(ejecucion_id)
        where starts_with(e.ejecucion_id,$1) and e.fuente='MLCReviews'
        and e.actor=$2 and e.estado='Completa'
        group by e.ejecucion_id,e.parametros order by e.ejecucion_id""",
        batch + "-D", ACTORS["MLCReviews"],
    )
    for job in jobs:
        rows = job["items"]
        if isinstance(rows, str):
            rows = json.loads(rows)
        yield from review_evidence(rows, details, job["ejecucion_id"], job["cutoff"])


def report(p, settings, sales_history=()):
    import statistics

    rows = archive(p["id"])
    check(
        rows and all(x["estado"] != "En curso" for x in rows),
        "Reanudar trabajos pendientes antes de informar",
    )
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        list(pool.map(reconcile, rows))
    out = {
        tab: []
        for tab in (
            "Productos",
            "Evidencias",
            "Observaciones",
            "Estimación de ventas",
            "Rendimiento de fuentes",
        )
    }
    prices = []
    seen = set()
    counts = {}
    sales_products = []
    listings = {}
    for x in rows:
        s = x["fuente"]
        source = {"MLC2": "Mercado Libre", "MLC": "Mercado Libre", "Meta2": "Meta"}.get(
            s, s
        )
        key = x["ejecucion_id"]
        day = p["checked"][:10]
        items = [i for i in x["items"] if i.get("type") not in ("notice", "error")]
        used = duplicates = 0
        if source in ("Mercado Libre", "Falabella"):
            for i in items:
                link = i.get("url") or i.get("permalink_canonical") or i.get("permalink_original") or ""
                host = url.urlparse(link).hostname or ""
                if source == "Mercado Libre":
                    if not (
                        host.endswith(".mercadolibre.cl")
                        and i.get("site_id") == "MLC"
                        and (i.get("currency") or i.get("currency_id")) == "CLP"
                    ):
                        continue
                    link = i.get("permalink_canonical") or link
                    price = i.get("price") or i.get("price_clp")
                    title = i.get("title") or i.get("name")
                    sku = i.get("itemId") or i.get("item_id")
                    seller, sponsored, reviews = (
                        i.get("seller") or i.get("seller_name") or i.get("seller_id"),
                        i.get("isSponsored", i.get("is_sponsored")),
                        i.get("reviewCount", i.get("review_count")),
                    )
                else:
                    if host != "www.falabella.com" or "/falabella-cl/" not in link:
                        continue
                    price, title, sku = (
                        i.get("price_clp"),
                        i.get("name"),
                        i.get("sku_id") or i.get("id"),
                    )
                    seller, sponsored, reviews = (
                        i.get("seller_name"),
                        i.get("is_sponsored"),
                        i.get("review_count"),
                    )
                if (
                    not sku
                    or not title
                    or not isinstance(price, (int, float))
                    or price <= 0
                ):
                    continue
                if any(
                    re.search(r"\b" + re.escape(t.strip()) + r"\b", title, re.I)
                    for t in re.split(
                        "[,;]", settings.get("terminos_excluidos_por_nicho", "usado")
                    )
                    if t.strip()
                ):
                    continue
                if settings.get("condicion_por_nicho") == "nuevo" and i.get(
                    "condition"
                ) not in ("new", "nuevo", None):
                    continue
                if (
                    not float(settings.get("precio_minimo_venta_clp") or 0)
                    <= price
                    <= float(settings.get("precio_maximo_venta_clp") or "inf")
                ):
                    continue
                pid = source[:3] + "-" + str(sku)
                if pid in seen:
                    duplicates += 1
                    continue
                used += 1
                seen.add(pid)
                if len(seen) > min(20, int(settings["limite_productos_barrido"])):
                    continue
                prices.append(price)
                ad = {True: "Patrocinado", False: "Orgánico"}.get(
                    sponsored, "Desconocido"
                )
                oid = key + "-" + pid
                listings[pid] = i
                reported_sales = units(i)
                out["Productos"].append(
                    [
                        pid,
                        "",
                        day,
                        day,
                        title,
                        "no sé",
                        "Cocina" if re.search(r"esp[aá]tula|mezquino|cocina", p["query"], re.I)
                        else settings.get("nicho_piloto_recomendado", ""),
                        "Espátulas" if re.search(r"esp[aá]tula|mezquino", p["query"], re.I)
                        else p["query"],
                        source,
                        price,
                        "no sé",
                        0,
                        0,
                        "BAJA",
                        "",
                        "",
                        ("Publicación patrocinada; no usar para ranking orgánico" if sponsored is True
                         else "Publicación orgánica" if sponsored is False else "Patrocinio desconocido"),
                        "",
                        "",
                        "",
                    ]
                )
                out["Observaciones"].append(
                    [
                        oid,
                        pid,
                        str(sku),
                        day,
                        source,
                        seller or "no sé",
                        price,
                        "CLP",
                        "no sé",
                        i.get("soldText") or ("soldQuantity=" + str(reported_sales) if reported_sales is not None else "no sé"),
                        reviews if reviews is not None else "no sé",
                        i.get("rating") or "no sé",
                        i.get("shippingText") or "no sé",
                        str(i.get("availability", "no sé")),
                        link,
                        p["query"],
                    ]
                )
                if source in ("Mercado Libre", "Falabella"):
                    sales_products.append(
                        {
                            "producto_id": pid,
                            "publicacion_id": str(sku),
                            "plataforma": source,
                            "categoria_id": i.get("categoryId") or i.get("domainId") or i.get("category_path"),
                            "producto": title,
                            "resenas": reviews if isinstance(reviews, (int, float)) else None,
                            "ventas_reportadas": reported_sales,
                            "url": link,
                        }
                    )
                note = ad
                if source == "Falabella":
                    note += " · lista / internet / CMR " + " / ".join(
                        str(i.get(k) or "no sé")
                        for k in (
                            "list_price_clp",
                            "internet_price_clp",
                            "cmr_price_clp",
                        )
                    )
                out["Evidencias"].append(
                    [
                        oid,
                        pid,
                        key,
                        day,
                        source,
                        "CL",
                        "Precio publicado",
                        str(price),
                        price,
                        "CLP",
                        day,
                        1,
                        link,
                        note,
                    ]
                )
        else:
            for metric, value, unit, n, link, note in extract_signals(s, items):
                used = n if source != "Trends" else 1
                out["Evidencias"].append(
                    [
                        key if metric != "Días con interés detectable" else key + "-90d",
                        "",
                        key,
                        day,
                        source,
                        "no sé" if source == "TikTok" else "CL",
                        metric,
                        str(value),
                        value,
                        unit,
                        "90 días" if source == "Trends" else day,
                        n,
                        link,
                        note + " · " + p["query"],
                    ]
                )
        cost = x["costo_real_usd"]
        counts[s] = used
        out["Rendimiento de fuentes"].append(
            [
                day,
                x["actor"],
                source,
                key,
                len(x["items"]),
                (
                    sum(
                        x["charged"].get(k, 0)
                        for k in (
                            "keyword",
                            "apify-default-dataset-item",
                            "result",
                            "product",
                        )
                    )
                    if "charged" in x
                    else "no sé"
                ),
                used,
                len(items) - used - duplicates,
                duplicates,
                cost if cost is not None else "no sé",
                cost / used if used and cost is not None else "no sé",
                round(100 * used / len(x["items"]), 2) if x["items"] else "no sé",
                x["error"] or "",
                f'USD · {x["actor_run_id"]} · dataset {x["dataset_id"]}',
            ]
        )
    details = archived_details(p["id"], out["Observaciones"], out["Evidencias"])
    out["Evidencias"].extend(archived_reviews(p["id"], details))
    out["Ventas 30 días"] = monthly(
        out["Evidencias"], details, sales_history,
        int(settings.get("muestra_minima_calibracion_ventas") or 5),
    )
    order = prioritize(out["Productos"], {r[1]: r for r in out["Observaciones"]}, listings, details)
    out["Productos"].sort(key=lambda p: order.index(p[0]))
    for product in out["Productos"]:
        pid = product[0]
        detail = details.get(pid.removeprefix("Mer-"), {}) if pid.startswith("Mer-") else {}
        revision_id = detail.get("detail_id", p["id"])
        out["Evidencias"].append([
            f"{revision_id}-revision-{pid}", pid, p["id"], product[3], product[8],
            "CL", "Prioridad de revisión", product[15], product[20], "orden 1–5",
            day, 1, product[21], f"{product[14]} · {product[17]} · revisión-1",
        ])
    for listing in sales_products:
        if listing["plataforma"] == "Mercado Libre":
            detail = details.get(listing["publicacion_id"], {})
            if detail.get("reviewCount") is not None and listing["resenas"] is None:
                listing["resenas"] = detail["reviewCount"]
                listing["catalogo"] = True
    out["Estimación de ventas"] = estimate_sales(p["id"], sales_products, settings)
    total = (
        round(sum(x["costo_real_usd"] for x in rows), 8)
        if all(isinstance(x["costo_real_usd"], (float, int)) for x in rows)
        else None
    )
    out["resumen"] = dict(
        conteos=counts,
        orden_revision=order,
        usd=total,
        clp=round(total * p["fx"]["valor"], 2) if total is not None else None,
        mediana_listados=statistics.median(prices) if prices else None,
    )
    return out


def estimate_sales(batch, products, settings):
    """Estimate cumulative sales only from paired Chilean listing data."""
    import statistics

    if not products:
        return []
    # Calibration stays within Mercado Libre Chile and the exact listing category.
    history = sql(
        """select r.payload_original from radar.ejecuciones e
        join radar.registros_scraper r on r.ejecucion_id=e.ejecucion_id
        where e.fuente in ('MLC','MLC2') and e.estado in ('Completa','Parcial')
        and e.fecha_inicio >= now()-interval '365 days'
        and e.ejecucion_id not like $1
        and r.payload_original->>'type'='product'
        and r.payload_original->>'siteId'='MLC'
        and r.payload_original->>'itemId' is not null""",
        batch + "-%",
    )
    latest = {}
    for row in history:
        item = row.get("payload_original", row)
        if isinstance(item, str):
            item = json.loads(item)
        if item.get("soldQuantityExact") is not True or item.get("soldText"):
            continue  # Un contador sin precisión documentada no calibra ventas.
        sold, reviews = units(item), item.get("reviewCount")
        category, sku = item.get("categoryId") or item.get("domainId"), item.get("itemId")
        if (category and sku and isinstance(sold, (int, float)) and sold > 0
                and isinstance(reviews, (int, float)) and reviews > 0):
            stamp = item.get("scrapedAt") or ""
            key = (str(category), str(sku))
            if key not in latest or stamp > latest[key][0]:
                latest[key] = (stamp, float(sold) / float(reviews))
    min_sample = max(
        5,
        int(settings.get("muestra_minima_calibracion_ventas")
            or settings.get("sales_calibration_min_sample") or 5),
    )
    result = []
    for item in products:
        reviews = item["resenas"]
        category = str(item["categoria_id"] or "")
        rates = [
            rate for (cal_category, listing), (_, rate) in latest.items()
            if cal_category == category and listing != item["publicacion_id"]
        ] if item["plataforma"] == "Mercado Libre" else []
        n = len(rates)
        ratio = round(statistics.median(rates), 3) if n >= min_sample else ""
        low = median = high = ""
        if item["plataforma"] != "Mercado Libre":
            status = "Sin tasa de calibración propia de esta plataforma"
        elif item.get("catalogo"):
            status = "Reseñas de catálogo. Verificar correspondencia con la publicación"
        elif reviews is None:
            status = "Sin reseñas visibles"
        elif reviews <= 0:
            status = "Sin reseñas suficientes"
        elif n < min_sample:
            status = "Sin calibración chilena suficiente"
        else:
            quartiles = statistics.quantiles(rates, n=4, method="inclusive")
            low = round(max(0, reviews * quartiles[0]))
            median = round(max(0, reviews * statistics.median(rates)))
            high = round(max(0, reviews * quartiles[2]))
            status = "Estimación orientativa"
        result.append(
            [
                batch + "-" + item["producto_id"], batch, item["producto_id"],
                item["plataforma"], category or "no sé", item["producto"],
                item["ventas_reportadas"] if item["ventas_reportadas"] is not None else "",
                reviews if reviews is not None else "no sé", n if category else 0, ratio,
                low, median, high, status,
                "Reseñas visibles × mediana histórica de unidades reportadas por reseña; Chile, misma categoría y Mercado Libre",
                "Estimación acumulada, no ventas mensuales. La fuente puede reportar ventas por tramos; no equivale a unidades verificadas ni corrige el sesgo de reseñas.",
                item["url"],
            ]
        )
    return result


PRIMARY = ("MLC", "Falabella", "Trends", "TikTok", "Meta")


def main():
    parser = argparse.ArgumentParser(description="Piloto desde Codex con Drive")
    parser.add_argument("action", choices=["plan", "run", "report"])
    parser.add_argument("file", type=Path)
    parser.add_argument("--receipt")
    args = parser.parse_args()
    bundle = json.loads(args.file.read_text())
    settings = bundle["settings"]
    if args.action == "plan":
        q = bundle["query"].strip()
        n = int(bundle.get("limit", 5))
        check(
            settings["mercado"] == "CL" and settings["moneda"] == "CLP",
            "Revisar mercado",
        )
        check(
            n <= int(settings["limite_tiktok_videos_por_consulta"]),
            "Revisar límite de TikTok",
        )
        p = prepare(q, n, PRIMARY, int(settings["presupuesto_autorizado_clp"]))
        bundle.update(plan=p, line=pilot_rows(p))
    elif args.action == "run":
        p = bundle["plan"]
        check(bundle["line"] == pilot_rows(p), "Plan alterado")
        check(set(p["jobs"]) <= set(PRIMARY), "Fuente desconocida")
        execute(p, args.receipt)
    else:
        bundle["output"] = report(bundle["plan"], settings, bundle.get("sales_history", []))
    tmp = Path(str(args.file) + ".new")
    tmp.write_text(dump(bundle))
    tmp.replace(args.file)


if __name__ == "__main__":
    main()
