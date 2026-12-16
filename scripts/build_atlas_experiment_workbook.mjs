import fs from "node:fs/promises";
import path from "node:path";
import { SpreadsheetFile, Workbook } from "@oai/artifact-tool";
const root=process.argv[2];
const book=Workbook.create();
for(const [name,file] of [["Topology","topology.csv"],["Distribution","distributions.csv"],["Deterministic QA","deterministic_metrics.csv"],["QA by hop","deterministic_by_hop.csv"],["Small world","primary_small_world.csv"],["Model interim","model_interim_matched.csv"]]){
  const parsed=await Workbook.fromCSV(await fs.readFile(path.join(root,file),"utf8"),{sheetName:name});
  const source=parsed.worksheets.getItem(name).getUsedRange();
  const sheet=book.worksheets.add(name);
  const values=source.values.map((row,index)=>row.map(value=>index && typeof value==="string" && value.trim() && Number.isFinite(Number(value))?Number(value):value));
  const range=sheet.getRangeByIndexes(0,0,source.rowCount,source.columnCount);
  range.values=values;
  range.format.font={name:"Helvetica Neue",size:10};
  const header=sheet.getRangeByIndexes(0,0,1,source.columnCount);
  header.format.fill="#233B50";
  header.format.font={name:"Helvetica Neue",size:10,color:"#FFFFFF",bold:true};
  range.format.autofitColumns();
}
const output=await SpreadsheetFile.exportXlsx(book);
await output.save(path.join(root,"experiment_results.xlsx"));
