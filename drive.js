// Adaptador para la herramienta de Drive en Codex. Solo escribe campos del Radar.
async function publish({read, write, plan, output}) {
  const tabs = {
    Productos:[2002187118,0,"producto_id"],
    Evidencias:[1381999040,0,"evidencia_id"],
    Observaciones:[169834688,0,"observacion_id"],
    "Estimación de ventas":[1666439512,0,"estimacion_id"],
    "Rendimiento de fuentes":[1795823637,3,"ejecucion_id"],
    Ejecuciones:[64254373,0,"ejecucion_id"]
  }
  if(output?.["Ventas 30 días"]?.length) tabs["Ventas 30 días"]=[1630287013,0,"analisis_id"]
  const formulas = new WeakSet()
  function calculated(formula) {
    const field={formula}
    formulas.add(field)
    return field
  }
  function cells(sheetId,rowIndex,columnIndex,line) {
    const values=line.map(v=>({userEnteredValue:formulas.has(v)?{formulaValue:v.formula}:typeof v==="number"?{numberValue:v}:{stringValue:String(v??"")}}))
    return {updateCells:{start:{sheetId,rowIndex,columnIndex},rows:[{values}],fields:"userEnteredValue"}}
  }
  const names=output?Object.keys(tabs):["Ejecuciones"]
  async function snapshot(){
    const lastColumn={"Ventas 30 días":"P",Productos:"X","Rendimiento de fuentes":"N","Estimación de ventas":"Q"}
    const results=await Promise.allSettled(names.map(name=>read(name,"A1:"+(lastColumn[name]||"W"))))
    return Object.fromEntries(results.map((x,i)=>{
      const name=names[i], [,key,header]=tabs[name]
      if(x.status!=="fulfilled"||x.value?.[0]?.[key]!==header) throw Error("Revisar encabezado "+name)
      return [name,x.value]
    }))
  }
  const data=await snapshot(), requests=[], added={}
  const runs=data.Ejecuciones
  let pos=runs.findIndex(r=>r[0]===plan[0])
  if(!output){
    if(pos<0) requests.push(cells(tabs.Ejecuciones[0],runs.length,0,plan))
    else if(runs[pos][19]!==plan[19]||runs[pos][14]!==plan[14]) throw Error("Revisar plan existente")
  }else{
    if(pos<1) throw Error("Falta plan")
    for(const name of names.filter(n=>n!=="Ejecuciones")){
      const [id,key]=tabs[name],existing=new Set(data[name].map(r=>r[key]))
      let idx=data[name].length
      for(const line of output[name]){
        if(existing.has(line[key]))continue
        const targetRow=idx++
        if(name==="Productos"&&line.length>19){
          const rowNumber=targetRow+1
          line[19]=calculated(`=IF(O${rowNumber}="DESCARTADO";"DESCARTAR";IF(OR(O${rowNumber}="CANDIDATO";O${rowNumber}="CANDIDATO PRIORITARIO");"ENTRAR";"OBSERVAR"))`)
          if(line.length>=24){
            line[22]=calculated(`=IF(AND(ISNUMBER(K${rowNumber});L${rowNumber}>0);ROUND(100*K${rowNumber}/L${rowNumber};1);"no sé")`)
            line[23]=calculated(`=IF(T${rowNumber}="ENTRAR";"SI";"NO")`)
          }
        }
        requests.push(cells(id,targetRow,0,line))
        existing.add(line[key])
      }
      added[name]=idx-data[name].length
    }
    if(runs[pos][8]!=="Confirmada"){
      const {conteos,usd,clp}=output.resumen
      const sources=[...new Set(Object.keys(conteos).filter(k=>conteos[k]).map(k=>k.replace(/2$/,"")))]
      const errors=output["Rendimiento de fuentes"].filter(r=>r[12]).map(r=>r[1]+" "+r[12])
      requests.push(cells(64254373,pos,4,[new Date().toISOString()]),
        cells(64254373,pos,6,[sources.join(", "),sources.length===5?"Completa":"Parcial","Pendiente",JSON.stringify(conteos),errors.join("\n")]),
        cells(64254373,pos,12,[usd==null?"no sé":"USD "+usd+" · CLP "+clp]))
    }
  }
  if(requests.length)await write(requests)
  const after=await snapshot()
  pos=after.Ejecuciones.findIndex(r=>r[0]===plan[0])
  if(pos<1||after.Ejecuciones[pos][19]!==plan[19]||after.Ejecuciones[pos][14]!==plan[14])throw Error("Plan no verificado")
  if(output){
    for(const name of names.filter(n=>n!=="Ejecuciones")){
      const key=tabs[name][1]
      for(const line of output[name]){
        if(after[name].filter(r=>r[key]===line[key]).length!==1)throw Error("Revisar "+name)
      }
    }
    if(after.Ejecuciones[pos][8]!=="Confirmada")await write([cells(64254373,pos,8,["Confirmada"])])
    if((await read("Ejecuciones","I"+(pos+1)))[0][0]!=="Confirmada")throw Error("Verificar cierre")
  }
  return {id:plan[0],added}
}

// Ejecutar dentro de functions.exec con los conectores autorizados del usuario.
async function radarCloud(tools, workdir, account, query, limit=5, action="plan", file=null) {
  async function shell(cmd){
    let result=await tools.exec_command({cmd,workdir,yield_time_ms:1000,max_output_tokens:50000})
    let value=result.output
    while(result.session_id){
      result=await tools.write_stdin({session_id:result.session_id,chars:"",yield_time_ms:5000,max_output_tokens:50000})
      value+=result.output
    }
    if(result.exit_code!==0)throw Error(value.slice(-400))
    return value
  }
  const spreadsheet_id=JSON.parse(await shell("cat config.json")).google_sheet_id
  const args={link_id:account,spreadsheet_id}
  async function read(sheet_name,range){
    const response=await tools.mcp__codex_apps__google_drive_get_spreadsheet_range({...args,sheet_name,range,value_render_option:"UNFORMATTED_VALUE"})
    const rows=response.structuredContent?.values
    if(!rows)throw Error("Error de lectura "+sheet_name)
    return rows
  }
  async function write(requests){
    const r=await tools.mcp__codex_apps__google_drive_batch_update_spreadsheet({...args,requests})
    if(!r.structuredContent?.replies)throw Error("Comprobar escritura antes de repetir")
  }
  if(action==="plan"){
    const settings=Object.fromEntries((await read("Configuración","A2:B")).filter(r=>r[0]).map(([k,v])=>[k,v??""]))
    if(settings.google_sheet_id!==spreadsheet_id) throw Error("Revisar ID de hoja")
    file=(await shell("mktemp /tmp/radar.XXXXXXXXXX")).trim()
    if(!/^\/tmp\/radar\.[A-Za-z0-9]+$/.test(file))throw Error("Ruta inválida")
    const body=JSON.stringify({settings,query,limit}).replaceAll("'","'\\''")
    await shell("printf '%s' '"+body+"' > "+file)
    const history=await read("Ejecuciones","A1:W")
    const previous=history.slice(1).reverse().find(row=>row[1]==="Piloto técnico"&&
      String(row[2]).trim().toLowerCase()===query.trim().toLowerCase()&&
      (row[7]==="En curso"||Date.now()-Date.parse(row[3])<86400000))
    if(previous){
      const [id,,,checked]=previous
      if(!/^CL-\d{8}-[a-f0-9]{12}$/.test(id))throw Error("Revisar historial")
      const cached=JSON.stringify({settings,query,limit,line:previous,archived:true,
        plan:{id,query,checked,fx:{valor:Number(previous[20])}}}).replaceAll("'","'\\''")
      await shell("printf '%s' '"+cached+"' > "+file)
      return {file,reuse:id,plan:previous}
    }
    await shell("python -m radar.barrida plan "+file)
  }
  if(!/^\/tmp\/radar\.[A-Za-z0-9]+$/.test(file))throw Error("Ruta inválida")
  const load=async()=>JSON.parse(await shell("cat "+file))
  const b=await load()
  if(action==="plan")return {file,plan:b.line}
  if(b.archived)action="report"
  if(action==="run"){
    const receipt=await publish({read,write,plan:b.line})
    if(!/^CL-\d{8}-[a-f0-9]{12}$/.test(receipt.id))throw Error("ID inválido")
    await shell("python -m radar.barrida run "+file+" --receipt "+receipt.id)
  }else if(action!=="report")throw Error("Acción inválida")
  const history=(await read("Evidencias","A2:N")).filter(r=>
    r[4]==="Mercado Libre" && r[5]==="CL" &&
    (r[6]==="Unidades netas verificadas · 30 días" ||
     r[6]==="Reseñas de la publicación · últimos 30 días"))
  if(history.some(r=>r[6]==="Unidades netas verificadas · 30 días")){
    const body=JSON.stringify({...b,sales_history:history}).replaceAll("'","'\\''")
    await shell("printf '%s' '"+body+"' > "+file)
  }
  await shell("python -m radar.barrida report "+file)
  const {output}=await load()
  return {...await publish({read,write,plan:b.line,output}),resumen:output.resumen}
}
