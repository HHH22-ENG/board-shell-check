# -*- coding: utf-8 -*-
"""把 replication_data.json 转成嘉立创 EDA 落盘 JS（板框+走线+过孔+丝印）。"""
import json, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
data = json.load(open(os.path.join(ROOT, "fixtures", "opensource_reference", "replication", "replication_data.json"), encoding="utf-8"))

js = ["var DATA = " + json.dumps({
    "outline": data["outline"],
    "lines": [[l["net"], l["layer"], l["x1"], l["y1"], l["x2"], l["y2"], l["w"]] for l in data["lines"]],
    # create(net, x, y, drill, diameter, ...) —— 注意 drill 在前、diameter 在后
    "vias": [[v["x"], v["y"], v["drill"], v["size"]] for v in data["vias"]],
}, ensure_ascii=False) + ";"]
js.append("""
var out={removed:0,lines:0,lineFail:0,vias:0,viaFail:0,outline:null};
async function main(){
  // 删旧线/过孔（保留板框层 11）
  var old=await eda.pcb_PrimitiveLine.getAll();
  for(var i=0;i<old.length;i++){ if(old[i].layer===11)continue; try{await eda.pcb_PrimitiveLine.delete(old[i].primitiveId);out.removed++;}catch(e){} }
  var ov=await eda.pcb_PrimitiveVia.getAll();
  for(var j=0;j<ov.length;j++){ try{await eda.pcb_PrimitiveVia.delete(ov[j].primitiveId);}catch(e){} }
  // 板框
  try{
    var poly=eda.pcb_MathPolygon.createPolygon(DATA.outline);
    var o=await eda.pcb_PrimitivePolyline.create('',11,poly,10,false);
    out.outline=o.getState_PrimitiveId();
  }catch(e){}
  // 走线
  for(var k=0;k<DATA.lines.length;k++){
    var L=DATA.lines[k];
    try{ await eda.pcb_PrimitiveLine.create(L[0],L[1],L[2],L[3],L[4],L[5],L[6],false); out.lines++; }
    catch(e){ out.lineFail++; }
  }
  // 过孔
  for(var v=0;v<DATA.vias.length;v++){
    var V=DATA.vias[v];
    try{ await eda.pcb_PrimitiveVia.create('GND',V[0],V[1],V[2],V[3],0); out.vias++; }
    catch(e2){ out.viaFail++; }
  }
  await eda.pcb_Document.save();
  return out;
}
return await main();
""")
out = os.path.join(ROOT, "_replicate_draw.js")
open(out, "w", encoding="utf-8").write("\n".join(js))
print("written", out, "lines", len(data["lines"]), "vias", len(data["vias"]))
