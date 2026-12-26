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
  assert.equal(phase.textContent,"Estado confirmado: partial");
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
  assert.equal(get("progress-phase").textContent,"Estado confirmado: partial");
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
