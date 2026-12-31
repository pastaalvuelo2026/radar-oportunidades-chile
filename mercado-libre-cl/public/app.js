"use strict";
const $ = id => document.getElementById(id);
const pages = ["new","radar","history","chat"];
let products = [], state = {}, conversation = [];
const unknown = "no sé";
function el(tag, text, cls) {
  const n = document.createElement(tag);
  if (text !== undefined && text !== null) n.textContent = String(text);
  if (cls) n.className = cls;
  return n;
}
function fmt(v) {
  if (v === null || v === undefined || v === "") return unknown;
  if (Array.isArray(v)) return v.map(fmt).join(" · ") || unknown;
  if (typeof v === "object") return Object.entries(v).map(([k,x]) => k + ": " + fmt(x)).join(" · ") || unknown;
  return String(v);
}
function decimal(v, suffix="") {
  return typeof v === "number" && Number.isFinite(v)
    ? new Intl.NumberFormat("es-CL",{maximumFractionDigits:1,minimumFractionDigits:1}).format(v)+suffix : unknown;
}
function money(v) {return typeof v === "number" ? new Intl.NumberFormat("es-CL",{style:"currency",currency:"CLP",maximumFractionDigits:0}).format(v) : unknown}
function date(v) {const d = new Date(v); return v && !isNaN(d) ? d.toLocaleString("es-CL",{timeZone:"America/Santiago"}) : unknown}
function safeLink(text, url) {
  const a = el("a",text);
  try {const u = new URL(url); if(u.protocol === "https:" && ["docs.google.com","www.mercadolibre.cl","articulo.mercadolibre.cl"].includes(u.hostname)) a.href=u.href} catch (_) {}
  a.target="_blank"; a.rel="noopener noreferrer"; return a;
}
async function api(action, payload) {
  const opts = payload ? {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action,...payload})} : {};
  const r = await fetch("/api/portal" + (payload ? "" : "?action=" + encodeURIComponent(action)), {...opts,credentials:"same-origin",cache:"no-store"});
  let data; try {data=await r.json()} catch (_) {throw Error("Respuesta inválida del servidor")}
  if (!r.ok) {if(r.status===401 && action!=="login") showLogin(); const e=Error(data.error || "Operación fallida");e.httpStatus=r.status;throw e}
  return data;
}
function notice(s) {$("notice").textContent=s || ""}
function showLogin() {$("app").hidden=true;$("login").hidden=false;conversation=[];$("conversation").replaceChildren();$("password").value=""}
function page(name) {
  pages.forEach(p=>$(p).hidden=p!==name);
  document.querySelectorAll("[data-page]").forEach(b=>{b.classList.toggle("active",b.dataset.page===name);b.setAttribute("aria-current",b.dataset.page===name?"page":"false")});
}
document.querySelectorAll("[data-page]").forEach(b=>b.addEventListener("click",()=>{
  page(b.dataset.page);notice("");
  if(b.dataset.page==="history") loadHistory().catch(e=>notice(e.message));
  if(b.dataset.page==="radar") refresh().catch(e=>notice("No se pudo actualizar el Radar. "+e.message));
}));
document.addEventListener("visibilitychange",()=>{
  if(document.visibilityState==="visible" && !$("app").hidden && !$("radar").hidden)
    refresh().catch(()=>{});
});
async function enter() {
  $("login").hidden=true;$("app").hidden=false;
  await refresh();
  let id;
  try{id=sessionStorage.getItem("radar.pending")}catch(_){}
  if(id && !activeRun){
    activeRun=true;$("run-button").disabled=true;$("run-progress").hidden=false;
    $("progress-phase").textContent="Comprobando investigación "+id;
    try{await reconcileRun("resume",{run_id:id},null,++reconciliationGeneration)}
    finally{activeRun=false;$("run-button").disabled=false;$("progress-motion").hidden=true}
  }
}
async function refresh() {
  const [s,r] = await Promise.all([api("state"),api("radar")]);
  state=s;products=r.products || [];
  const summary=$("summary");summary.replaceChildren(el("span","Apify acumulado: USD "+fmt(s.costs.total)),
    el("span","Mes: USD "+fmt(s.costs.monthly)),el("span","IA mes: USD "+fmt(s.ai_monthly_usd)));
  if(s.sheet) summary.append(safeLink("Abrir Google Sheets",s.sheet));
  $("ai-status").textContent=s.ai_configured?"IA configurada. El modelo se verifica al consultar.": "Chat deshabilitado. "+fmt(s.ai_reason);
  $("send").disabled=!s.ai_configured;$("verify").disabled=!s.ai_configured;
  filters(); renderRadar();
  $("chat-products").replaceChildren(...products.map(p=>{const key=p.subject_key || p.catalog;const o=el("option",fmt(p.title)+" · "+key);o.value=key;return o}));
}
$("login-form").addEventListener("submit",async e=>{
  e.preventDefault();$("login-message").textContent="";try {await api("login",{password:$("password").value});$("password").value="";await enter()} catch(err){$("login-message").textContent=err.message}
});
$("logout").addEventListener("click",async()=>{try{await api("logout",{});showLogin()}catch(e){notice(e.message)}});
function filters() {
  for(const [id,field] of [["filter-category","category"],["filter-momentum","momentum"],["filter-decision","decision"]]) {
    const n=$(id), prev=n.value, first=n.options[0].cloneNode(true);
    const vals=[...new Set(products.map(p=>fmt(p[field])).filter(v=>v!==unknown))].sort();
    n.replaceChildren(first,...vals.map(v=>{const o=el("option",v);o.value=v;return o}));n.value=vals.includes(prev)?prev:"";
  }
}
function lights(signals) {
  const box=el("div");
  for(const k of ["demanda","momentum","competencia","timing"]) {
    const v=signals && signals[k], color=v && ["verde","amarillo","rojo","gris"].includes(v.color)?v.color:"gris";
    const tag=el("span",k,"pill "+color);tag.title=v?fmt(v.evidence)+" · "+fmt(v.confidence):unknown;box.append(tag);
  }
  return box;
}
function renderRadar() {
  let rows=products.filter(p=>
    (!$("filter-category").value || fmt(p.category)===$("filter-category").value) &&
    (!$("filter-momentum").value || fmt(p.momentum)===$("filter-momentum").value) &&
    (!$("filter-decision").value || fmt(p.decision)===$("filter-decision").value) &&
    (!$("filter-date").value || p.date.slice(0,10)>=$("filter-date").value));
  const sort=$("sort").value;
  rows.sort((a,b)=>sort==="price"?(typeof a.price_median_clp==="number"?a.price_median_clp:Infinity)-(typeof b.price_median_clp==="number"?b.price_median_clp:Infinity):sort==="title"?fmt(a.title).localeCompare(fmt(b.title)):b.date.localeCompare(a.date));
  const body=$("products");body.replaceChildren();
  for(const p of rows) {
    const tr=el("tr"), first=el("td"), product=el("div",null,"product");
    if(p.image){const img=el("img");img.src=p.image;img.alt="";img.referrerPolicy="no-referrer";product.append(img)}
    const b=el("button",fmt(p.title)===unknown?p.subject_key:fmt(p.title),"link-button");b.addEventListener("click",()=>showDetail(p.subject_key || p.catalog));product.append(b);first.append(product);tr.append(first);
    const price=typeof p.price_median_clp==="number"?money(p.price_median_clp):p.sample_price_clp?money(p.sample_price_clp)+" (muestra)":unknown;
    const rank=typeof p.ranking_position==="number"?(p.ranking_evidence_source?p.ranking_position+" · "+p.ranking_evidence_source:p.ranking_position):"Sin posición verificada";
    const recent=p.counts_cl_30d?.[0], evidence=p.listing_review_evidence;
    const reviews=typeof recent==="number"?recent:evidence?.accepted_unique===0?"Sin reseñas verificables":"Sin dato de Chile";
    const exact=p.exact_competition;
    const sellers=exact?.unique_sellers ? exact.unique_sellers+(exact.unique_sellers===1?" observado":" observados")+
      (exact.page_offers?" · "+exact.page_offers+" ofertas en página":"") :
      exact?.missing_identity ? "Falta catálogo o GTIN" : "Sin identificar";
    for(const val of [price,rank,reviews,sellers,
      fmt(p.momentum)+" · "+fmt(p.momentum_status)]) tr.append(el("td",val));
    const sig=el("td");sig.append(lights(p.signals));tr.append(sig,el("td",fmt(p.confidence)),el("td",fmt(p.decision)));body.append(tr);
  }
  if(!rows.length){const tr=el("tr"),td=el("td","No hay productos para estos filtros.");td.colSpan=9;tr.append(td);body.append(tr)}
}
for(const id of ["filter-category","filter-momentum","filter-decision","filter-date","sort"]) $(id).addEventListener("change",renderRadar);
function panel(title, pairs) {
  const p=el("div",null,"panel");p.append(el("h3",title));
  for(const [k,v] of pairs) {const line=el("p");line.append(el("strong",k+": "),document.createTextNode(fmt(v)));p.append(line)}
  return p;
}
function reviewPanels(box,q) {
  const w=q.windows_cl_observed||{}, check=q.capture_check;
  const section=el("section",null,"panel review-audit");
  section.append(el("h3","Reseñas chilenas del catálogo"));
  const groups=Object.entries(q.variants||{}).sort((a,b)=>b[1]["30"]-a[1]["30"]);
  if(groups.length) {
    const wrap=el("div",null,"table-wrap"), table=el("table");
    const head=el("thead"), header=el("tr"), body=el("tbody");
    for(const label of ["Variante","7 días","30 días","60 días","90 días"]) header.append(el("th",label));
    head.append(header);
    for(const [label,counts] of groups.concat([["Total del catálogo",w]])) {
      const tr=el("tr");
      const name=el("th",label);name.scope="row";tr.append(name);
      for(const days of ["7","30","60","90"]) tr.append(el("td",fmt(counts[days])));
      body.append(tr);
    }
    table.append(head,body);wrap.append(table);section.append(wrap);
    section.append(el("small","Los períodos se superponen. El total incluye todas las variantes observadas."));
  }
  if(check) {
    const labels={
      date_cutoff:"Las páginas coinciden con lo entregado y se aplicó el filtro de fecha.",
      no_cutoff:"Las páginas coinciden, pero falta constancia de que se alcanzó el inicio del período.",
      limit:"Se alcanzó un límite. Pueden faltar reseñas.",
      inconsistent:"Hay diferencias en el orden, los registros o las páginas. Revisa la muestra.",
      unavailable:"El registro de páginas no está disponible."
    };
    const prefix=Number.isInteger(check.pages)
      ? check.pages+" pág. · "+check.parsed+" leídas · "+check.filtered+" excluidas por fecha · " : "";
    section.append(el("p",prefix+check.received+" recibidas · "+check.valid_cl+" chilenas válidas en esta captura"));
    section.append(el("p",labels[check.state]||labels.unavailable));
    if(!check.matched) section.append(el("p","La última captura por sí sola no reproduce el total de la ficha."));
  }
  if(q.coverage!=="verificada") {
    section.append(el("p","Cobertura sin confirmar. Pueden existir otras valoraciones en Mercado Libre."));
    const minimum=q.minimum_60d??q.current_minimum_60d;
    if(Number.isInteger(w["60"]) && Number.isInteger(minimum) && w["60"]<minimum)
      section.append(el("p","Momentum sin validar. Se observaron "+w["60"]+" reseñas chilenas en 60 días. "+
        (q.minimum_60d?"El mínimo del análisis fue de ":"El mínimo actual es de ")+minimum+"."));
  }
  if(groups.length || check || q.coverage!=="verificada") box.append(section);
}
function sellerPanel(s) {
  const section=el("div",null,"panel direct-sellers");
  section.append(el("h3","Competencia directa"));
  if(s.missing_identity) {
    section.append(el("p","Falta el catálogo vinculado o un código de barras (GTIN) válido de esta presentación. El título por sí solo no identifica el producto."));
    if(s.reference_seller) section.append(el("p","Vendedor de la publicación · "+s.reference_seller));
  } else {
    section.append(el("strong",s.unique_sellers ? "Al menos "+s.unique_sellers+" "+(s.unique_sellers===1?"vendedor identificado":"vendedores identificados") : "Sin vendedores identificados"));
    if(s.catalog) section.append(el("p","Catálogo "+s.catalog+" · Vendedores identificados · "+fmt(s.catalog_sellers)));
    if(s.page_offers) section.append(el("p","Ofertas indicadas por Mercado Libre · "+s.page_offers+
      ". Un vendedor puede tener más de una oferta."),el("small",date(s.page_source.captured_at)+" · "+fmt(s.page_source.run_id)));
    if(s.gtin) section.append(el("p","GTIN "+s.gtin+" · Vendedores adicionales por código · "+fmt(s.additional_gtin_sellers)));
    if(s.other_sellers!=null) section.append(el("p","Otros vendedores observados además del de referencia · "+s.other_sellers));
    if(s.publications) section.append(el("p","En la muestra · "+s.identified+" de "+s.publications+" publicaciones con vendedor identificado"));
    if(s.page_offers>s.identified) section.append(el("p","La muestra identifica menos publicaciones que las ofertas anunciadas. Faltan ofertas por verificar."));
    if(s.min_clp) section.append(el("p","Precios por publicación · Mínimo "+money(s.min_clp)+" · Mediana "+money(s.median_clp)+" · Máximo "+money(s.max_clp)));
    if(s.conflicts) section.append(el("p","Publicaciones excluidas por datos contradictorios · "+s.conflicts));
    if(s.offers?.length) {
      const list=el("details");
      list.append(el("summary",s.offers.length===1?"Ver publicación y fuente":"Ver "+s.offers.length+" publicaciones y sus fuentes"));
      for(const o of s.offers) {
        const line=el("p");
        const seller=o.seller ? (o.name || "Vendedor")+" ("+o.seller+")" : "Vendedor pendiente";
        line.append(safeLink(o.listing,"https://articulo.mercadolibre.cl/MLC-"+o.listing.slice(3)),
          document.createTextNode(" · "+seller+" · "+money(o.price)+" · "+o.match+(o.full===true?" · Full":"")+
          (o.winner===true?" · Oferta destacada":"")+(o.stock===true?" · Con stock en captura":" · Stock sin confirmar")));
        list.append(line,el("small",date(o.captured_at)+" · "+o.source+" · "+fmt(o.run_id)));
        if(o.price_source) list.append(el("small","Precio · "+date(o.price_source.captured_at)+" · "+fmt(o.price_source.run_id)));
      }
      section.append(list);
    }
  }
  if(s.limitation) section.append(el("p",s.limitation));
  section.append(el("p",s.scope),el("small","Corte de la muestra · "+date(s.reference_at)));
  return section;
}
async function showDetail(catalog) {
  try {
    const res=await fetch("/api/portal?action=detail&catalog="+encodeURIComponent(catalog),{credentials:"same-origin",cache:"no-store"});
    const payload=await res.json();if(!res.ok) throw Error(payload.error);const p=payload.product;
    const box=$("detail");box.hidden=false;box.replaceChildren();
    const hero=el("div",null,"hero");
    if(p.image){const img=el("img");img.src=p.image;img.alt="";img.referrerPolicy="no-referrer";hero.append(img)}
    const head=el("div");head.append(el("h2",fmt(p.title)),el("p",p.subject_key || p.catalog),safeLink("Ver producto",p.url));hero.append(head);box.append(hero,lights(p.signals));
    const grid=el("div",null,"grid");
    if(p.exact_competition) grid.append(sellerPanel(p.exact_competition));
    grid.append(panel("Demanda",[["Momentum observado",p.momentum_observed],["Momentum validado",p.momentum_validated],["Vendidos visibles (no mensuales)",p.sold_text],["Alcance",p.sold_scope],["Fuente vendidos",p.sold_source],["Cobertura",p.coverage]]));
    if(p.review_scope_comparison && typeof p.review_scope_comparison==="object"){
      const c=p.review_scope_comparison;
      grid.append(panel("Comparación catálogo y publicación",[
        ["Catálogo",c.catalog],["Valoraciones en la muestra de catálogo (todos los países)",c.catalog_summary?.unique],
        ["Chile en la muestra de catálogo",c.catalog_summary?.chile],
        ["Chile en la muestra de publicación",c.listing_summary?.chile],
        ["Chile 30d catálogo",c.catalog_summary?.windows?.["30"]],
        ["Chile 30d publicación",c.listing_summary?.windows?.["30"]],["Valoraciones compartidas (no se suman)",c.shared_ids],
        ["Captura catálogo",date(c.catalog_captured_at)],["Captura publicación",date(c.listing_captured_at)],
        ["Cobertura",c.coverage],["Alcance",c.aggregation]]));
    }
    if(p.review_quality && typeof p.review_quality==="object"){
      const q=p.review_quality,w=q.windows_cl_observed||{};
      if(p.subject_type!=="listing") reviewPanels(box,q);
      grid.append(panel("Calidad de las valoraciones",[
        ["Estado de evidencia",q.status==="parcial"?"Muestra observada":q.status],["Últimos 7 días (observadas)",w["7"]],
        ["Últimos 30 días (observadas)",w["30"]],["Últimos 60 días (observadas)",w["60"]],
        ["Últimos 90 días (observadas)",w["90"]],["Valoraciones chilenas sin comentario",q.without_comment_cl],
        ["Cobertura temporal",q.coverage]]));
    }
    if(p.listing_review_evidence && typeof p.listing_review_evidence==="object"){
      const e=p.listing_review_evidence;
      grid.append(panel("Evidencia de reseñas de publicación",[
        ["Publicación",e.subject_id],["Primera reseña chilena en la captura",date(e.first_cl)],["Reseñas únicas en captura",e.accepted_unique],
        ["Reseñas con país Chile en captura",e.chile_in_capture],["Cobertura",e.coverage],
        ["Ejecución del actor",e.actor_run_id],["Capturada",date(e.captured_at)],["Adquisición",e.acquisition]]));
    }
    if(p.sample_source) grid.append(panel("Muestra original de categoría",[
      ["Publicación",p.sample_source.listing],["Precio puntual, fuera de la mediana",money(p.sample_price_clp)],
      ["Captura",date(p.sample_source.captured_at)],["Fuente",p.sample_source.run_id]]));
    grid.append(panel("Alcance de los datos",[
      ["Identidad",p.subject_key],["Ranking",typeof p.ranking_position==="number"?(p.ranking_evidence_source?p.ranking_position+" · "+p.ranking_evidence_source+" ("+p.ranking_certainty+")":p.ranking_position):"Sin posición verificada"],
      ["Posición en listado (distinta del ranking)",p.listing_position],
      ...(p.subject_type==="listing"?[["Catálogo vinculado",p.linked_catalog_id]]:[]),
      ...(p.source_issues?.length?[["Limitaciones de fuentes",p.source_issues]]:[])]));
    const m=typeof p.market_context==="object"?p.market_context:{};
    if(p.catalog_activity_evidence && typeof p.catalog_activity_evidence==="object"){
      const a=p.catalog_activity_evidence;
      grid.append(panel("Antigüedad y evidencia histórica",[
        ["Fecha de creación de la publicación",fmt(a.listing_created_at)],
        ["Reseña chilena más antigua de la captura",a.earliest_cl_review_in_capture==="no sé"?"no sé":date(a.earliest_cl_review_in_capture)],
        ["Alcance",a.scope],["Fuente",a.actor_run_id || unknown]]));
    }
    if(m.direct_competition && m.direct_competition!==unknown)
      grid.append(panel("Productos similares por concepto",[["Concepto",m.concept],["Publicaciones",m.direct_competition.publications],["Vendedores observados",m.direct_competition.unique_sellers],["Precio mediano",money(m.direct_competition.median_clp)],["Limitaciones",m.limitations]]));
    grid.append(panel("Tendencia",[["Concepto",m.concept],["Trends Chile",m.trends],["Timing del producto",p.timing],["Alcance",m.comparison_policy]]));
    grid.append(panel("Decisión",[["Evidencia comercial",p.opportunity_evidence_status],["Recomendación",p.decision],["Justificación",p.reason],["Confianza",p.confidence],["Quejas",p.complaints],["Diferenciación",p.differentiation],["Próximo seguimiento",p.next_followup]]));
    box.append(grid);
    if(p.temporal && Array.isArray(p.temporal.periods)) {
      const chart=el("div",null,"panel");chart.append(el("h3","Reseñas chilenas observadas"));
      const t=p.temporal;
      chart.append(el("p","Referencia del análisis: "+date(t.analysis_reference_at)));
      if(t.analysis_reference_at===unknown) chart.append(el("p","Fecha de referencia histórica desconocida. Se muestran períodos relativos."));
      const max=Math.max(1,...t.periods.map(x=>typeof x.chilean_reviews_observed==="number"?x.chilean_reviews_observed:0));
      for(const w of t.periods) {
        chart.append(el("p",w.period+" · "+fmt(w.chilean_reviews_observed)+" reseñas"));
        if(w.start_exclusive_utc!==unknown && w.end_inclusive_utc!==unknown)
          chart.append(el("small","Desde "+date(w.start_exclusive_utc)+" (exclusivo) hasta "+date(w.end_inclusive_utc)));
        chart.append(el("p","Por semana: "+decimal(w.weekly_observed)+" · Variación: "+decimal(w.change_vs_previous_pct," %")));
        if(typeof w.chilean_reviews_observed==="number") {
          const bar=el("div",null,"bar"),fill=el("span");fill.style.width=(w.chilean_reviews_observed/max*100)+"%";bar.append(fill);chart.append(bar);
        }
      }
      chart.append(el("p","Lectura observada: "+fmt(t.observed_description)));
      box.append(chart);
    }
    box.append(panel("Capturas y fuentes",[["Historial",p.history],["Fuentes",p.sources],["Frescura","La fecha de captura corresponde a la obtención del actor; no garantiza la actualización del dato de origen."]]));
    const chat=el("button","Consultar este producto");chat.addEventListener("click",()=>{page("chat");for(const o of $("chat-products").options)o.selected=o.value===catalog});box.append(chat);
    box.scrollIntoView({behavior:"smooth",block:"start"});
  } catch(e){notice(e.message)}
}
function categorySample(summary) {
  if (!summary || typeof summary!=="object") return null;
  const box=panel("Actividad visible de la categoría",[
    ["Alcance",summary.scope],["Publicaciones observadas",summary.publications_observed],
    ["Con contador visible",summary.with_visible_sales],
    ["Ranking oficial",summary.official_ranking_available?"Disponible":"No disponible"],
    ["Fuente",summary.source]]);
  if(summary.selector_version) {
    box.append(el("p","Método de selección: "+summary.selector_version));
    const selected=el("ul");
    for(const x of summary.selection_plan || []) {
      const evidence=x.sales_evidence;
      selected.append(el("li",fmt(x.catalog)+" · "+fmt(x.reason)+(evidence?" · contador informado: "+fmt(evidence.text)+" ("+fmt(evidence.listing)+")":"")));
    }
    box.append(selected);
  }
  const list=el("ul");
  for(const x of summary.highest_reported_counters || []){
    const row=el("li",fmt(x.title)+" · "+fmt(x.sold_text)+(x.finalist?" · finalista":" · fuera de los finalistas"));
    row.append(document.createTextNode(" · posición de listado: "+fmt(x.listing_position)));list.append(row);
  }
    box.append(list);
    if(summary.selection_audit && Array.isArray(summary.selection_audit.rows)) {
      const details=el("details"), entries=el("ul");
      details.append(el("summary","Detalle de selección"));
      for(const row of summary.selection_audit.rows) {
        const id=row.identity || {};
        entries.append(el("li",fmt(row.title)+" · "+fmt(id.listing_id)+" · "+
          (row.selected?(id.subject_type==="listing"?"Publicación seleccionada":"Catálogo seleccionado"):"Fuera de selección")+" · "+fmt(row.reason)));
      }
      details.append(entries);box.append(details);
    }
    return box;
}
async function loadHistory() {
  const r=await api("history"), box=$("runs");box.replaceChildren();
  for(const run of r.runs || []) {
    const item=el("div",null,"run");item.append(el("h3",fmt(run.kind)+" · "+fmt(run.subject_id || run.catalog_id)),
      el("p",date(run.started_at)+" · "+runStatus(run)+" · "+runCost(run)),el("small","ID: "+run.id));
    if(run.kind==="listing" && run.status==="complete") addListingLink(item,run);
    if(run.kind==="category" && run.status==="partial" && String(run.catalog_id).startsWith("url:")){
      const b=el("button","Revisar productos guardados sin costo","secondary");
      b.addEventListener("click",()=>{page("new");searchTitles("",$("run-button"),$("category-options"),run.id)});
      item.append(el("p","La categoría quedó sin confirmar. Puedes revisar la muestra antes de investigar."),b);
    } else if(run.recoverable && !billingOnly(run) && (!run.kind || run.kind==="category" || run.kind==="listing")) {
      const b=el("button","Recuperar investigación","secondary");b.addEventListener("click",()=>resume(run.id,b));item.append(el("br"),b);
    }
    const activity=categorySample(run.category_sample_summary);if(activity)item.append(activity);
    box.append(item);
  }
  if(!box.children.length)box.append(el("p","Sin investigaciones guardadas."));
}
let activeRun=false, reconciliationGeneration=0;
// Una respuesta perdida no confirma que el servidor haya detenido la investigación.
// Esta consulta solo lee el estado y nunca inicia ni recupera una extracción.
async function reconcileRun(action,payload,since,generation) {
  if(action!=="resume" && !since) {
    try {await refresh();await loadHistory()} catch(_) {}
    return;
  }
  let confirmedId=action==="resume"?payload.run_id:null;
  for(let attempt=0;attempt<100 && generation===reconciliationGeneration;attempt++) {
    try {
      const params=new URLSearchParams({action:"progress"});
      if(confirmedId) params.set("run_id",confirmedId);
      else {params.set("url",payload.url);params.set("since",since)}
      const res=await fetch("/api/portal?"+params,{credentials:"same-origin",cache:"no-store"});
      if(res.status===401) {showLogin();return}
      if(res.ok) {
        const {run}=await res.json();
        if(run?.id && generation===reconciliationGeneration){
          confirmedId=run.id;
          if(run.status==="running"){
            try{sessionStorage.setItem("radar.pending",run.id)}catch(_){}
            $("progress-phase").textContent="En curso · "+run.id;
          }
        }
        if(run && run.status!=="running" && generation===reconciliationGeneration) {
          try{sessionStorage.removeItem("radar.pending")}catch(_){}
          const box=$("run-result");
          $("progress-phase").textContent="Estado confirmado: "+runStatus(run);
          displayRun(box,run);
          const b=el("button","Ver Radar actualizado","secondary");
          b.addEventListener("click",()=>{page("radar");refresh().catch(e=>notice(e.message))});
          box.append(b);
          try {await refresh();await loadHistory()} catch(_) {}
          return;
        }
      }
    } catch(_) {}
    await new Promise(resolve=>setTimeout(resolve,3000));
  }
  if(generation===reconciliationGeneration) {
    $("progress-phase").textContent="Estado pendiente · revisa Historial "+(confirmedId||"");
    try {await refresh();await loadHistory()} catch(_) {}
  }
}
const phaseLabels={products:"Identificando producto",competition:"Revisando competencia",
  reviews:"Consultando reseñas",ranking:"Consultando ranking",trends:"Consultando Trends",
  context:"Revisando concepto y tendencias",analysis:"Calculando indicadores",
  discovery:"Descubriendo categoría y finalistas",finalists:"Analizando finalistas",
  sheets:"Publicando en Google Sheets"};
function billingOnly(r) {
  return (r.technical_status||r.status)==="partial" && r.sheet_published===true &&
    Array.isArray(r.limitations) && r.limitations.length>0 &&
    r.limitations.every(x=>/^(products|competition|reviews|ranking|Ranking|trends): costo pendiente, reserva retenida$/.test(x));
}
function runStatus(r) {
  const status=billingOnly(r)?"complete":r.technical_status||r.status;
  return ({complete:"Investigación completada",partial:"Investigación parcial",
    failed:"Investigación fallida",running:"En curso"})[status]||status;
}
function runCost(r) {
  if(Number(r.reserved_usd)>0) return "Costo pendiente de confirmación"+(Number(r.cost_usd)>0?" · confirmado USD "+r.cost_usd:"");
  return r.cost_usd==null?"Costo sin confirmar":"USD "+r.cost_usd;
}
function addListingLink(box,r) {
  if(!/^MLC[0-9]{1,15}$/.test(r.subject_id)) return;
  const b=el("button","Ver ficha actual","secondary");
  b.addEventListener("click",()=>{page("radar");showDetail("listing:"+r.subject_id)});
  box.append(b);
}
function resultFields(r) {
  const fields=[["ID",r.run_id||r.id],["Estado",runStatus(r)]];
  if(r.momentum_status) fields.push(["Momentum",r.momentum_status]);
  if(r.subject_type==="catalog") {
    fields.push(["Catálogo",r.subject_id],["Producto",r.product_title],
      ["Reseñas chilenas observadas en 30 días",r.review_counts?.[0]],["Cobertura",r.review_coverage]);
  }
  if(r.subject_type==="listing") {
    if(r.product_title) fields.push(["Producto",r.product_title]);
    fields.push(["Publicación",r.subject_id]);
    if(/^MLC[0-9]+$/.test(r.linked_catalog_id)) fields.push(["Catálogo vinculado",r.linked_catalog_id]);
    if(r.sold_text!=null && r.sold_text!=="no sé")
      fields.push(["Vendidos informados (no mensuales)",r.sold_text],["Alcance del contador",r.sold_scope||"Sin verificar"]);
    if(Array.isArray(r.review_counts) && r.review_counts.length===3)
      fields.push(["Reseñas chilenas observadas en 30 días",r.review_counts[0]],
        ["30–59 días atrás",r.review_counts[1]],["60–89 días atrás",r.review_counts[2]]);
    if(r.review_coverage) fields.push(["Cobertura de reseñas",r.review_coverage]);
  }
  fields.push(["Costo del análisis",runCost(r)]);
  if(Number(r.reserved_usd)>0) fields.push(["Reserva pendiente (no es un cobro)","USD "+r.reserved_usd]);
  if(Array.isArray(r.finalists)) fields.push(["Finalistas",r.finalists.length?r.finalists:"Ninguno"]);
  if(r.limitations?.length && !billingOnly(r)) fields.push(["Limitaciones",r.limitations]);
  return fields;
}
function displayRun(box,r) {
  box.replaceChildren(panel("Resultado de la investigación",resultFields(r)));
  if(r.subject_type==="catalog" && /^MLC[0-9]+$/.test(r.subject_id)){
    const b=el("button","Ver ficha del catálogo","secondary");
    b.addEventListener("click",()=>{page("radar");showDetail(r.subject_id)});
    box.append(b);
  }
  if(r.subject_type==="listing" && /^MLC[0-9]{1,15}$/.test(r.linked_catalog_id)){
    const b=el("button","Investigar catálogo vinculado (nueva investigación)","secondary");
    b.addEventListener("click",()=>runAction("run",{url:"https://www.mercadolibre.cl/p/"+r.linked_catalog_id},b));
    box.append(b);
  }
  if(r.subject_type==="listing" && (r.product_title || r.status==="complete")) addListingLink(box,r);
}
function elapsedText(ms) {
  const seconds=Math.max(0,Math.floor(ms/1000)), h=Math.floor(seconds/3600),
    m=Math.floor(seconds/60)%60, s=seconds%60;
  return (h?String(h).padStart(2,"0")+":":"")+String(m).padStart(2,"0")+":"+String(s).padStart(2,"0");
}
async function runAction(action,payload,button) {
  if(activeRun){notice("Ya hay una investigación en curso.");return}
  const generation=++reconciliationGeneration;
  activeRun=true;button.disabled=true;$("run-button").disabled=true;
  $("category-options").hidden=true;
  const box=$("run-result"), started=performance.now(), progress=$("run-progress");
  box.replaceChildren();progress.hidden=false;$("progress-phase").textContent="Preparando investigación";
  $("progress-motion").hidden=false;
  const tick=()=>{$("elapsed").textContent=elapsedText(performance.now()-started)};
  tick();const timer=setInterval(tick,250);
  let polling=true, since=null, pollTimer, knownId=null;
  async function poll() {
    if(!polling) return;
    try {
      const params=new URLSearchParams({action:"progress"});
      if(action==="resume") params.set("run_id",payload.run_id);
      else if(since){params.set("url",payload.url);params.set("since",since)}
      else return;
      const res=await fetch("/api/portal?"+params,{credentials:"same-origin",cache:"no-store"});
      if(res.ok && polling) {
        const {run}=await res.json();
        if(run && polling) {
          if(run.status==="running"){
            knownId=run.id;
            try{sessionStorage.setItem("radar.pending",run.id)}catch(_){}
          }
          const p=run.progress || {}, label=phaseLabels[p.phase] || "Esperando al servidor";
          const count=Number.isInteger(p.total) && p.total>0 ? " · "+p.completed+"/"+p.total+" finalistas" : "";
          $("progress-phase").textContent=(run.status==="running"?label+count:"Estado: "+runStatus(run))+" · "+run.id;
        }
      }
    } catch(_) {}
    if(polling) pollTimer=setTimeout(poll,3000);
  }
  try {
    if(action==="run") {try {since=(await api("clock")).now} catch(_) {}}
    if(action==="resume" || since) poll();
    const r=await api(action,payload);
    polling=false;
    if(r.technical_status==="running" && r.run_id){
      await reconcileRun("resume",{run_id:r.run_id},null,generation);return;
    }
    try{sessionStorage.removeItem("radar.pending")}catch(_){}
    $("progress-phase").textContent=runStatus(r);
    displayRun(box,r);
    const activity=categorySample(r.category_sample_summary);if(activity)box.append(activity);
    try{await refresh();await loadHistory()}catch(_){notice("Resultado recibido. Vuelve a abrir Radar para actualizar.")}
    const b=el("button","Ver historial","secondary");b.addEventListener("click",()=>page("history"));box.append(b);
  } catch(e){
    polling=false;
    if(e.httpStatus && (e.httpStatus<500 || e.message.includes("Faltan credenciales"))) {
      $("progress-phase").textContent="Solicitud rechazada";
      box.replaceChildren(el("p",e.message));
    } else {
      $("progress-phase").textContent="Resultado sin confirmar";
      box.replaceChildren(el("p","Se perdió la respuesta. Estamos consultando el estado guardado; evita repetir la investigación."));
      if(knownId) await reconcileRun("resume",{run_id:knownId},null,generation);
      else await reconcileRun(action,payload,since,generation);
    }
  } finally {
    polling=false;clearTimeout(pollTimer);clearInterval(timer);tick();
    $("progress-motion").hidden=true;activeRun=false;button.disabled=false;$("run-button").disabled=false;
  }
}
$("resume-form").addEventListener("submit",e=>{e.preventDefault();resume($("resume-id").value.trim(),e.currentTarget.querySelector("button"))});
function resume(id,b){page("new");return runAction("resume",{run_id:id},b)}
const originalHelp=$("query-help").textContent;
function adjustSearch(){
  const title=$("search-mode").value==="title", url=/^https?:\/\//i.test($("url").value.trim());
  $("query-label").textContent=title?"Título de publicación o enlace":"Enlace o nombre de categoría";
  $("url").placeholder=title?"Ej. Cadena Cuban Link 8mm":"Ej. mascotas o un enlace";
  $("query-help").textContent=title&&!url?"Buscar hasta 20 publicaciones cuesta como máximo USD 0,25. Elige una para analizarla. Máximo total por búsqueda y un análisis USD 2.":originalHelp;
  $("category-options").hidden=true;
  $("run-button").textContent=url?"Investigar":title?"Buscar publicaciones":"Buscar categoría";
}
$("search-mode").addEventListener("change",adjustSearch);
$("url").addEventListener("input",adjustSearch);
async function searchTitles(value,button,box,savedId){
  activeRun=true;button.disabled=true;box.hidden=false;
  box.replaceChildren(el("p","Buscando publicaciones en Chile…"));
  try{
    const r=savedId?await api("saved_options",{run_id:savedId}):await api("resolve_title",{name:value});
    value=r.name || value;
    box.replaceChildren(el("h3","Elige un producto. Los catálogos aparecen primero"),
      el("p",value+" · "+(r.cached?"Caché":"Consulta nueva")+" · "+date(r.captured_at)+" · USD "+fmt(r.cost)));
    for(const item of r.options || []){
      const catalog=item.catalog_id;
      const label=catalog?"Investigar catálogo "+catalog+" · "+item.listing_ids.length+" oferta(s) en la muestra":
        "Solo publicación "+item.id+" · Sin catálogo confirmado";
      const b=el("button",label+" · "+item.title+" · "+money(item.price),"category-choice");
      b.addEventListener("click",()=>runAction("run",{url:catalog?item.url+"?from=title":item.url},button));
      box.append(b,safeLink("Ver publicación "+item.id,item.listing_url || item.url));
    }
    if(!r.options?.length)box.append(el("p","Sin coincidencias verificables en la muestra. Prueba menos palabras o pega el enlace."));
    refresh().catch(()=>{});
  }catch(e){box.replaceChildren(el("p",e.message+" Puedes usar el enlace directo."))}
  finally{activeRun=false;button.disabled=false}
}
$("run-form").addEventListener("submit",async e=>{
  e.preventDefault();if(activeRun){notice("Ya hay una investigación en curso.");return}
  const value=$("url").value.trim(), button=$("run-button"), box=$("category-options");
  if(/^https?:\/\//i.test(value) && /^https:\/\/listado\.mercadolibre\.cl\/[a-z0-9-]*[0-9][a-z0-9-]*\/?(?:[?#]|$)/i.test(value)){
    const name=new URL(value).pathname.split("/")[1].replace(/-/g," ");
    box.hidden=false;
    const b=el("button","Buscar por título · "+name+" (máximo USD 0,25)","category-choice");
    b.addEventListener("click",()=>searchTitles(name,button,box));
    const c=el("button","Usar como categoría","secondary");
    c.addEventListener("click",()=>runAction("run",{url:value},button));
    box.replaceChildren(el("p","Este enlace parece una búsqueda por modelo. Elige cómo investigarlo."),b,c);
    return;
  }
  if(/^https?:\/\//i.test(value)){runAction("run",{url:value},button);return}
  if($("search-mode").value==="title")return searchTitles(value,button,box);
  button.disabled=true;box.hidden=false;box.replaceChildren(el("p","Buscando categorías en Mercado Libre Chile…"));
  try {
    const r=await api("resolve_category",{name:value});
    box.replaceChildren(el("h3","Selecciona la categoría que quieres investigar"),
      el("p","Las opciones provienen de Mercado Libre Chile. Elegir una inicia la investigación."));
    for(const option of r.options || []) {
      const b=el("button",option.path+" · "+option.id,"category-choice");
      b.addEventListener("click",()=>runAction("run",{url:option.url},button));box.append(b);
    }
    if(!r.options?.length)box.append(el("p","No se encontraron categorías. Prueba otro nombre o pega el enlace."));
  } catch(err){box.replaceChildren(el("p",err.message))}
  finally{button.disabled=false}
});
$("verify").addEventListener("click",async()=>{try{const r=await api("verify_ai",{});$("ai-status").textContent=r.available?"Modelo confirmado: "+r.model:fmt(r.reason)}catch(e){$("ai-status").textContent=e.message}});
$("clear-chat").addEventListener("click",()=>{conversation=[];$("conversation").replaceChildren()});
$("chat-form").addEventListener("submit",async e=>{
  e.preventDefault();const q=$("question").value.trim(), catalogs=[...$("chat-products").selectedOptions].map(o=>o.value);
  if(!q || catalogs.length>5){notice("Selecciona hasta cinco productos.");return}
  $("send").disabled=true;notice("");
  try{
    const r=await api("chat",{question:q,catalogs,history:conversation.slice(-8)});
    const box=$("conversation");box.append(el("div",q,"message user"),el("div",r.answer,"message"),el("small",r.model+" · USD "+r.cost_usd));
    conversation.push({role:"user",text:q.slice(0,1500)},{role:"assistant",text:r.answer.slice(0,1500)});conversation=conversation.slice(-8);$("question").value="";
  }catch(err){notice(err.message)}finally{$("send").disabled=!state.ai_configured}
});
(async()=>{try{const s=await api("session");if(s.authenticated)await enter();else if(!s.configured)$("login-message").textContent="Configura el acceso privado en Vercel."}catch(e){$("login-message").textContent=e.message}})();
