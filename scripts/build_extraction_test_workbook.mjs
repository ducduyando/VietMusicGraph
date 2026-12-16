import fs from "node:fs/promises";
import path from "node:path";
import { SpreadsheetFile, Workbook } from "@oai/artifact-tool";

const [metricsPath, lockPath, output] = process.argv.slice(2);
const metrics = JSON.parse(await fs.readFile(metricsPath, "utf8"));
const lock = JSON.parse(await fs.readFile(lockPath, "utf8"));
const workbook = Workbook.create();
const models = {
  production_hybrid: "Production",
  iter06: "iter06",
  span_025: "Span reranker",
  production_oracle: "Production oracle",
  iter06_oracle: "iter06 oracle",
  span_025_oracle: "Span reranker oracle",
};
const tasks = {
  NER: "NER",
  EL: "Entity Linking",
  RE_MENTION: "RE exact span",
  RE_ENTITY: "RE identity cluster",
};

function sheet(name, title, headers, rows, widths) {
  const tab = workbook.worksheets.add(name);
  const end = String.fromCharCode(65 + headers.length);
  tab.getRange("A:A").format.columnWidth = 2.83203125;
  const content = tab.getRange(`B2:${end}${5 + rows.length}`);
  content.format.font = { name: "Helvetica Neue", size: 10, color: "#233B50" };
  tab.getRange("B2").values = [[title]];
  tab.getRange("B2").format.font = { name: "Helvetica Neue", size: 14, bold: true, color: "#233B50" };
  tab.getRange("B3").values = [[name]];
  tab.getRange(`B5:${end}5`).values = [headers];
  tab.getRange(`B5:${end}5`).format.fill = "#E6EEF2";
  tab.getRange(`B5:${end}5`).format.font = { name: "Helvetica Neue", size: 10, bold: true, color: "#233B50" };
  tab.getRange(`B6:${end}${5 + rows.length}`).values = rows;
  widths.forEach((width, i) => {
    const col = String.fromCharCode(66 + i);
    tab.getRange(`${col}:${col}`).format.columnWidth = width;
  });
  return tab;
}

const summary = [];
const breakdown = [];
for (const [arm, label] of Object.entries(models)) {
  for (const [key, task] of Object.entries(tasks)) {
    if (arm.endsWith("_oracle") && !key.startsWith("RE_")) continue;
    const { micro, per_type: strata } = metrics[arm][key];
    summary.push([label, task, micro.tp, micro.fp, micro.fn, micro.precision, micro.recall, micro.f1]);
    for (const [name, row] of Object.entries(strata)) {
      breakdown.push([label, task, name, row.support, row.tp, row.fp, row.fn, row.precision, row.recall, row.f1]);
    }
  }
}

const overview = sheet(
  "Summary",
  `Independent extraction test (${lock.samples} passages)`,
  ["Pipeline", "Metric", "TP", "FP", "FN", "Precision", "Recall", "F1"],
  summary,
  [25, 22, 10, 10, 10, 13, 13, 13],
);
overview.getRange(`G6:I${5 + summary.length}`).format.numberFormat = "0.00%";
const detail = sheet(
  "By type",
  "Entity and relation breakdown",
  ["Pipeline", "Metric", "Type", "Support", "TP", "FP", "FN", "Precision", "Recall", "F1"],
  breakdown,
  [25, 22, 31, 10, 10, 10, 10, 13, 13, 13],
);
detail.getRange(`I6:K${5 + breakdown.length}`).format.numberFormat = "0.00%";

sheet(
  "Sources",
  "Document provenance",
  ["Document ID", "Event", "Search stratum", "URL"],
  Object.entries(lock.source_documents).map(([id, doc]) => [id, doc.event, doc.group, doc.url]),
  [21, 36, 20, 95],
);
const file = await SpreadsheetFile.exportXlsx(workbook);
await file.save(output);
const preview = await workbook.render({ sheetName: "Summary", range: "A1:I17", scale: 1, format: "png" });
await fs.writeFile(path.join(path.dirname(output), "local_workbook_preview.png"), new Uint8Array(await preview.arrayBuffer()));
