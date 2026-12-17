const assert = require("node:assert/strict");
const { publishV1, cellValue } = require("../drive_v1.js");

async function main() {
  const requests = [];
  const data = {
    "v1 · Conceptos": [["concepto_id", "score"], ["c1", null]],
    "v1 · Publicaciones": [["item_id"]],
    "v1 · Detalle concepto": [["Campo", "Valor"]],
    "v1 · Mis barridas": [["investigacion_id"]],
    "v1 · Presupuesto": [["Campo", "Valor"]],
    "v1 · Cómo leer esto": [["Campo"]],
  };
  const published = await publishV1({
    spreadsheetId: "sheet-v1",
    getMetadata: async () => ({ sheets: [{ properties: { sheetId: 7, title: "Sheet1" } }] }),
    batchUpdate: async (_id, batch) => requests.push(...batch),
    data,
  });

  assert.equal(published.tabs.length, 6);
  assert.equal(published.sheetIds["v1 · Conceptos"], 7);
  assert(requests.some((request) => request.updateSheetProperties));
  assert.equal(requests.filter((request) => request.addSheet).length, 5);
  assert(requests.some((request) => request.updateCells));
  const values = requests.find((request) => request.updateCells)?.updateCells.rows;
  assert.equal(values[1].values[1].userEnteredValue.stringValue, "—");
  assert.deepEqual(cellValue(true), { boolValue: true });
}

main().then(() => console.log("drive_v1 mock: OK"));
