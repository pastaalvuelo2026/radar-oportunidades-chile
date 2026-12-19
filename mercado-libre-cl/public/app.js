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
function money(v) {return typeof v === "number" ? new Intl.NumberFormat("es-CL",{style:"currency",currency:"CLP",maximumFractionDigits:0}).format(v) : unknown}
function date(v) {const d = new Date(v); return v && !isNaN(d) ? d.toLocaleString("es-CL",{timeZone:"America/Santiago"}) : unknown}
function safeLink(text, url) {
  const a = el("a",text);
  try {const u = new URL(url); if(u.protocol === "https:" && ["docs.google.com","www.mercadolibre.cl"].includes(u.hostname)) a.href=u.href} catch (_) {}
  a.target="_blank"; a.rel="noopener noreferrer"; return a;
}
async function api(action, payload) {
  const opts = payload ? {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action,...payload})} : {};
  const r = await fetch("/api/portal" + (payload ? "" : "?action=" + encodeURIComponent(action)), {...opts,credentials:"same-origin",cache:"no-store"});
  let data; try {data=await r.json()} catch (_) {throw Error("Respuesta inválida del servidor")}
  if (!r.ok) {if(r.status===401 && action!=="login") showLogin(); throw Error(data.error || "Operación fallida")}
  return data;
}
function notice(s) {$("notice").textContent=s || ""}
function showLogin() {$("app").hidden=true;$("login").hidden=false;conversation=[];$("conversation").replaceChildren();$("password").value=""}
function page(name) {
  pages.forEach(p=>$(p).hidden=p!==name);
  document.querySelectorAll("[data-page]").forEach(b=>{b.classList.toggle("active",b.dataset.page===name);b.setAttribute("aria-current",b.dataset.page===name?"page":"false")});
}
document.querySelectorAll("[data-page]").forEach(b=>b.addEventListener("click",()=>{page(b.dataset.page);notice("");if(b.dataset.page==="history") loadHistory().catch(e=>notice(e.message))}));
async function enter() {
  $("login").hidden=true;$("app").hidden=false;
  await refresh();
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
  $("chat-products").replaceChildren(...products.map(p=>{const o=el("option",fmt(p.title)+" · "+p.catalog);o.value=p.catalog;return o}));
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
    const b=el("button",fmt(p.title),"link-button");b.addEventListener("click",()=>showDetail(p.catalog));product.append(b);first.append(product);tr.append(first);
    for(const val of [money(p.price_median_clp),fmt(p.ranking_position),fmt(Array.isArray(p.counts_cl_30d)?p.counts_cl_30d[0]:null),
      fmt(p.momentum)+" · "+fmt(p.momentum_status)]) tr.append(el("td",val));
    const sig=el("td");sig.append(lights(p.signals));tr.append(sig,el("td",fmt(p.confidence)),el("td",fmt(p.decision)));body.append(tr);
  }
  if(!rows.length){const tr=el("tr"),td=el("td","No hay productos para estos filtros.");td.colSpan=8;tr.append(td);body.append(tr)}
}
for(const id of ["filter-category","filter-momentum","filter-decision","filter-date","sort"]) $(id).addEventListener("change",renderRadar);
function panel(title, pairs) {
  const p=el("div",null,"panel");p.append(el("h3",title));
  for(const [k,v] of pairs) {const line=el("p");line.append(el("strong",k+": "),document.createTextNode(fmt(v)));p.append(line)}
  return p;
}
async function showDetail(catalog) {
  try {
    const res=await fetch("/api/portal?action=detail&catalog="+encodeURIComponent(catalog),{credentials:"same-origin",cache:"no-store"});
    const payload=await res.json();if(!res.ok) throw Error(payload.error);const p=payload.product;
    const box=$("detail");box.hidden=false;box.replaceChildren();
    const hero=el("div",null,"hero");
    if(p.image){const img=el("img");img.src=p.image;img.alt="";img.referrerPolicy="no-referrer";hero.append(img)}
    const head=el("div");head.append(el("h2",fmt(p.title)),el("p",p.catalog+" · "+date(p.date)),safeLink("Ver producto",p.url));hero.append(head);box.append(hero,lights(p.signals));
    const grid=el("div",null,"grid");
    grid.append(panel("Demanda",[["Reseñas por períodos de 30 días (reciente primero)",p.counts_cl_30d],["Velocidad semanal",p.weekly_observed],["Momentum observado",p.momentum_observed],["Momentum validado",p.momentum_validated],["Variación %",p.variation_observed_pct],["Vendidos",p.sold_text],["Alcance",p.sold_scope],["Cobertura",p.coverage]]));
    const m=typeof p.market_context==="object"?p.market_context:{};
    grid.append(panel("Competencia",[["Precio mediano CLP",money(p.price_median_clp)],["Catálogo",m.catalog_competition],["Concepto",m.direct_competition],["Metodología",m.methodology],["Limitaciones",m.limitations]]));
    grid.append(panel("Tendencia",[["Concepto",m.concept],["Trends Chile",m.trends],["Timing del producto",p.timing],["Alcance",m.comparison_policy]]));
    grid.append(panel("Decisión",[["Recomendación",p.decision],["Justificación",p.reason],["Confianza",p.confidence],["Quejas",p.complaints],["Diferenciación",p.differentiation],["Próximo seguimiento",p.next_followup]]));
    box.append(grid);
    if(Array.isArray(p.counts_cl_30d)) {
      const chart=el("div",null,"panel");chart.append(el("h3","Reseñas chilenas observadas"));
      const max=Math.max(1,...p.counts_cl_30d.filter(x=>typeof x==="number"));
      p.counts_cl_30d.forEach((v,i)=>{chart.append(el("p",["0–30 días","30–60 días","60–90 días"][i]+": "+fmt(v)));if(typeof v==="number"){const bar=el("div",null,"bar"),fill=el("span");fill.style.width=(v/max*100)+"%";bar.append(fill);chart.append(bar)}});box.append(chart);
    }
    box.append(panel("Capturas y fuentes",[["Historial",p.history],["Fuentes",p.sources]]));
    const chat=el("button","Consultar este producto");chat.addEventListener("click",()=>{page("chat");for(const o of $("chat-products").options)o.selected=o.value===catalog});box.append(chat);
    box.scrollIntoView({behavior:"smooth",block:"start"});
  } catch(e){notice(e.message)}
}
async function loadHistory() {
  const r=await api("history"), box=$("runs");box.replaceChildren();
  for(const run of r.runs || []) {
    const item=el("div",null,"run");item.append(el("h3",fmt(run.kind)+" · "+fmt(run.catalog_id)),
      el("p",date(run.started_at)+" · "+run.status+" · USD "+fmt(run.cost_usd)),el("small","ID: "+run.id));
    if(run.recoverable && (!run.kind || run.kind==="category")) {
      const b=el("button","Recuperar investigación","secondary");b.addEventListener("click",()=>resume(run.id,b));item.append(el("br"),b);
    }
    box.append(item);
  }
  if(!box.children.length)box.append(el("p","Sin investigaciones guardadas."));
}
async function runAction(action,payload,button) {
  button.disabled=true;const box=$("run-result");box.replaceChildren(el("p","Investigación en curso. El servidor puede tardar varios minutos."));
  try {
    const r=await api(action,payload);box.replaceChildren(panel("Resultado técnico",[["ID",r.run_id],["Estado",r.technical_status],["Costo USD",r.cost_usd],["Reservado USD",r.reserved_usd],["Finalistas",r.finalists],["Limitaciones",r.limitations]]));
    await refresh();await loadHistory();const b=el("button","Ver historial","secondary");b.addEventListener("click",()=>page("history"));box.append(b);
  } catch(e){box.replaceChildren(el("p",e.message+" Revisa Historial antes de repetir."))}
  finally{button.disabled=false}
}
$("resume-form").addEventListener("submit",e=>{e.preventDefault();resume($("resume-id").value.trim(),e.currentTarget.querySelector("button"))});
function resume(id,b){page("new");return runAction("resume",{run_id:id},b)}
$("run-form").addEventListener("submit",e=>{e.preventDefault();runAction("run",{url:$("url").value.trim()},$("run-button"))});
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
