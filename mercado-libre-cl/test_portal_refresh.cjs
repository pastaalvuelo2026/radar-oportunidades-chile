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
