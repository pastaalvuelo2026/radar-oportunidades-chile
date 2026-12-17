// Adaptador puro para publicar el modelo de presentacion v1 en Google Sheets.
// Recibe callbacks de Drive/Sheets; no accede al spreadsheet del piloto.
async function publishV1({createSpreadsheet, getMetadata, batchUpdate,
  spreadsheetId=null, data, title="Radar v1"}) {
  if (!data || !Array.isArray(data["v1 · Conceptos"])) throw Error("Falta payload v1");
  if (!spreadsheetId) {
    if (typeof createSpreadsheet !== "function") throw Error("Falta crear hoja nativa");
    const created = await createSpreadsheet(title);
    spreadsheetId = created.spreadsheetId || created.fileId;
  }
  const metadata = await getMetadata(spreadsheetId);
  const sheets = metadata.sheets || [];
  const requests = [];
  const wanted = Object.keys(data);
  const byTitle = new Map(sheets.map(s => [s.properties.title, s.properties.sheetId]));
  const ids = {};
  const first = sheets[0];
  const summaryName = "v1 · Conceptos";
  if (!byTitle.has(summaryName) && first) {
    requests.push({updateSheetProperties:{properties:{sheetId:first.properties.sheetId,title:summaryName},fields:"title"}});
    ids[summaryName] = first.properties.sheetId;
  }
  for (const name of wanted) {
    if (ids[name]) continue;
    if (byTitle.has(name)) { ids[name] = byTitle.get(name); continue; }
    const sheetId = 410000000 + wanted.indexOf(name);
    requests.push({addSheet:{properties:{sheetId,title:name,gridProperties:{rowCount:1000,columnCount:32,frozenRowCount:name === "v1 · Detalle concepto" || name === "v1 · Presupuesto" || name === "v1 · Cómo leer esto" ? 0 : 1}}}});
    ids[name] = sheetId;
  }
  // Do not remove unrelated sheets. The new Radar v1 spreadsheet normally has
  // only the default tab; retaining it if already renamed is harmless.
  if (requests.length) await batchUpdate(spreadsheetId, requests);

  const valueRequests = [];
  for (const name of wanted) {
    const values = data[name] || [];
    if (!values.length) continue;
    const width = Math.max(...values.map(row => row.length));
    const normalized = values.map(row => Array.from({length:width}, (_,i) => row[i] ?? "—"));
    valueRequests.push({updateCells:{start:{sheetId:ids[name],rowIndex:0,columnIndex:0},
      rows:normalized.map(row=>({values:row.map(value=>({userEnteredValue:cellValue(value)}))})),
      fields:"userEnteredValue"}});
    const tableTab = name === "v1 · Conceptos" || name === "v1 · Publicaciones" || name === "v1 · Mis barridas" || name === "v1 · Cómo leer esto";
    if (tableTab && values.length > 1) {
      valueRequests.push({setBasicFilter:{filter:{range:{sheetId:ids[name],startRowIndex:0,endRowIndex:values.length,startColumnIndex:0,endColumnIndex:width}}}});
    }
    if (values.length) {
      valueRequests.push({repeatCell:{range:{sheetId:ids[name],startRowIndex:0,endRowIndex:1,startColumnIndex:0,endColumnIndex:width},
        cell:{userEnteredFormat:{backgroundColor:{red:0.94,green:0.94,blue:0.94},textFormat:{foregroundColor:{red:0,green:0,blue:0},bold:true},wrapStrategy:"WRAP"}},fields:"userEnteredFormat(backgroundColor,textFormat,wrapStrategy)"}});
    }
    if (name === "v1 · Detalle concepto" || name === "v1 · Presupuesto") {
      valueRequests.push({repeatCell:{range:{sheetId:ids[name],startRowIndex:0,endRowIndex:values.length,startColumnIndex:0,endColumnIndex:1},
        cell:{userEnteredFormat:{textFormat:{bold:true},wrapStrategy:"WRAP"}},fields:"userEnteredFormat(textFormat,wrapStrategy)"}});
    }
    valueRequests.push({autoResizeDimensions:{dimensions:{sheetId:ids[name],dimension:"COLUMNS",startIndex:0,endIndex:Math.min(width,12)}}});
  }
  if (valueRequests.length) await batchUpdate(spreadsheetId, valueRequests);
  return {spreadsheetId, sheetIds:ids, tabs:wanted};
}

function cellValue(value) {
  if (typeof value === "number" && Number.isFinite(value)) return {numberValue:value};
  if (typeof value === "boolean") return {boolValue:value};
  return {stringValue:String(value)};
}

if (typeof module !== "undefined") module.exports = {publishV1, cellValue};
