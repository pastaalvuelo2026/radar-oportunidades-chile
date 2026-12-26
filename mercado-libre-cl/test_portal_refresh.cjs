"use strict";
// Pruebas locales con respuestas simuladas. No contactan servicios.
const assert=require("node:assert/strict");
const fs=require("node:fs");
const vm=require("node:vm");
const app=fs.readFileSync(require("node:path").join(__dirname,"public","app.js"),"utf8");
const start=app.indexOf("async function reconcileRun(");
const end=app.indexOf("function elapsedText(",start);
assert(start>=0 && end>start);
const source=app.slice(start,end);
async function check() {
  let requests=[], refreshes=0, histories=0, phase={}, box={replaceChildren(){},append(){}};
  let states=["running","partial"];
  const ctx={
    reconciliationGeneration:1,URLSearchParams,Promise,
    setTimeout:f=>f(),
    fetch:async (url,opts)=>{
      requests.push([url,opts]);
      return {ok:true,status:200,json:async()=>({run:{id:"fixture",status:states.shift()}})};
    },
    $:id=>id==="run-result"?box:phase,
    fmt:String,el:()=>({addEventListener(){}}),panel:()=>({}),
    refresh:async()=>{refreshes++},loadHistory:async()=>{histories++},
    showLogin(){},page(){},notice(){}
  };
  vm.runInNewContext(source,ctx);
  await ctx.reconcileRun("run",{url:"https://www.mercadolibre.cl/categoria"},"2026-12-23T07:00:00Z",1);
  assert.equal(requests.length,2);
  assert(requests[1][0].includes("run_id=fixture"));
  assert(requests.every(([url,opts])=>url.startsWith("/api/portal?") && !opts.method));
  assert.equal(phase.textContent,"Estado confirmado: Investigación parcial");
  assert.equal(refreshes,1);assert.equal(histories,1);
  requests=[];refreshes=0;histories=0;
  await ctx.reconcileRun("run",{url:"fixture"},null,1);
  assert.equal(requests.length,0);assert.equal(refreshes,1);
  ctx.reconciliationGeneration=2;
  await ctx.reconcileRun("resume",{run_id:"fixture"},null,1);
  assert.equal(requests.length,0);
  assert(app.includes('if(b.dataset.page==="radar") refresh()'));
  assert(app.includes("await reconcileRun(action,payload,since,generation)"));
}
check().then(()=>console.log("Pruebas de actualización del portal aprobadas")).catch(e=>{console.error(e);process.exitCode=1});

// Prueba del formulario con DOM y respuestas simuladas, sin red.
async function titleFlow(catalog=false){
  const nodes={}, calls=[];
  let sent;
  function node(){return {
    value:"",children:[],options:[{cloneNode:()=>node()}],
    addEventListener(k,f){this[k]=f},append(...n){this.children.push(...n)},
    replaceChildren(...n){this.children=n}
  }}
  const get=k=>nodes[k]??=node();
  const ctx={URL,URLSearchParams,performance,setInterval,clearInterval,clearTimeout,setTimeout:setImmediate,
    document:{getElementById:get,createElement:node,createTextNode:String,querySelectorAll:()=>[],addEventListener(){}},
    fetch:async(url,opts)=>{
      const a=opts.body?JSON.parse(opts.body).action:new URL(url,"https://fixture.test").searchParams.get("action");
      calls.push(a);
      if(a==="run"){sent=JSON.parse(opts.body).url;throw Error("fixture: pérdida de respuesta");}
      const responses={session:{configured:true},state:{costs:{}},radar:{products:[]},history:{runs:[]},
        resolve_title:{options:[catalog?{catalog_id:"MLC456",listing_ids:["MLC123"],url:"https://www.mercadolibre.cl/p/MLC456"}:{id:"MLC123",title:"Cadena Cuban Link 8mm",url:"https://articulo.mercadolibre.cl/MLC-123"}]},
        clock:{now:"2026-12-23T00:00:00Z"},progress:{run:{id:"fixture",status:calls.filter(x=>x==="progress").length===1?"running":"partial"}}};
      return {ok:true,json:async()=>responses[a]};
    }};
  vm.runInNewContext(app,ctx);
  get("search-mode").value="title";
  get("url").value="Cadena Cuban Link 8mm";
  get("search-mode").change();
  await get("run-form").submit({preventDefault(){}});
  assert(!calls.includes("resolve_category") && !calls.includes("run"));
  await get("category-options").children[2].click();
  assert.equal(calls.filter(x=>x==="run").length,1);
  assert.equal(sent,catalog?"https://www.mercadolibre.cl/p/MLC456?from=title":"https://articulo.mercadolibre.cl/MLC-123");
  assert.equal(get("progress-phase").textContent,"Estado confirmado: Investigación parcial");
  assert.equal(get("run-button").disabled,false);
}
Promise.all([titleFlow(),titleFlow(true)]).catch(e=>{console.error(e);process.exitCode=1});

// Reproducción del estado contable y de la ficha de una publicación.
const resultContext={};
vm.runInNewContext(source,resultContext);
const fields=Object.fromEntries(resultContext.resultFields({subject_type:"listing",subject_id:"MLC2348118716",
  technical_status:"complete",cost_usd:"0.000000",reserved_usd:"0.450000",limitations:[],review_counts:[4,8,5]}));
assert.equal(fields["Reseñas chilenas observadas en 30 días"],4);
assert.match(fields["Costo del análisis"],/pendiente/);
assert(!("Finalistas" in fields || "Limitaciones" in fields));
assert.equal(resultContext.runCost({cost_usd:0,reserved_usd:0}),"USD 0");
assert.equal(Object.fromEntries(resultContext.resultFields({finalists:[]})).Finalistas,"Ninguno");
const costsOnly={technical_status:"partial",subject_type:"catalog",sheet_published:true,
  review_counts:[11,1,9],review_coverage:"no demostrada",momentum_status:"observado provisional",
  reserved_usd:"0.45",limitations:["reviews: costo pendiente, reserva retenida"]};
const pendingFields=Object.fromEntries(resultContext.resultFields(costsOnly));
assert.equal(pendingFields.Estado,"Investigación completada");
assert.match(pendingFields["Costo del análisis"],/pendiente/);
assert.equal(pendingFields.Momentum,"observado provisional");
assert(!("Limitaciones" in pendingFields));
assert.equal(resultContext.runStatus({...costsOnly,limitations:[...costsOnly.limitations,"reviews: TimeoutError"]}),"Investigación parcial");
assert.equal(resultContext.runStatus({...costsOnly,sheet_published:false}),"Investigación parcial");
assert.equal(resultContext.runStatus({...costsOnly,technical_status:"failed"}),"Investigación fallida");
const auditContext={
  el:(tag,label)=>({tag,label,children:[],append(...nodes){this.children.push(...nodes)}}),
  fmt:String
};
vm.runInNewContext(app.slice(app.indexOf("function reviewPanels("),app.indexOf("async function showDetail(")),auditContext);
const wrapper=auditContext.el("div");
auditContext.reviewPanels(wrapper,{coverage:"no demostrada",current_minimum_60d:30,
  windows_cl_observed:{7:2,30:11,60:12,90:21},
  variants:{Excelente:{7:0,30:6,60:7,90:12},Bueno:{7:1,30:3,60:3,90:4},Aceptable:{7:1,30:2,60:2,90:5}},
  capture_check:{state:"date_cutoff",pages:2,filtered:9,parsed:30,received:21,valid_cl:21,matched:true}});
const display=JSON.stringify(wrapper);
assert.match(display,/Excelente.*Bueno.*Aceptable.*Total del catálogo/);
assert.match(display,/30 leídas.*9 excluidas.*21 recibidas/);
assert.match(display,/12 reseñas chilenas.*30/);
assert.match(display,/Cobertura sin confirmar/);
