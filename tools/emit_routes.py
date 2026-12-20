# -*- coding: utf-8 -*-
"""把 router.py 的 routes.json 转成 lceda 画线 JS（首尾精确焊盘端点）。"""
import json, io, os
tmp = os.environ['TEMP']
routes = json.load(io.open(os.path.join(tmp, 'routes.json'), encoding='utf-8-sig'))
lines, vias = [], []
for r in routes:
    runs = r['runs']
    if not runs: continue
    runs[0]['pts'][0] = [r['fromXY'][0], r['fromXY'][1]]
    runs[-1]['pts'][-1] = [r['toXY'][0], r['toXY'][1]]
    for run in runs:
        pts = run['pts']
        for k in range(len(pts)-1):
            x1,y1 = pts[k]; x2,y2 = pts[k+1]
            if abs(x1-x2)<0.01 and abs(y1-y2)<0.01: continue
            lines.append([r['net'], run['layer'], round(x1,2),round(y1,2),round(x2,2),round(y2,2), r['w']])
    seen=set()
    for (vx,vy) in r['vias']:
        key=(round(vx,1),round(vy,1))
        if key in seen: continue
        seen.add(key); vias.append([r['net'],round(vx,2),round(vy,2)])
js = ["var LINES = "+json.dumps(lines)+";", "var VIAS = "+json.dumps(vias)+";"]
js.append("""
var out={removed:0,lines:0,lineFail:0,vias:0,viaFail:0,errors:[]};
async function main(){
  var old=await eda.pcb_PrimitiveLine.getAll();
  for(var i=0;i<old.length;i++){ if(old[i].layer===11)continue; try{await eda.pcb_PrimitiveLine.delete(old[i].primitiveId);out.removed++;}catch(e){} }
  var ov=await eda.pcb_PrimitiveVia.getAll();
  for(var j=0;j<ov.length;j++){ try{await eda.pcb_PrimitiveVia.delete(ov[j].primitiveId);}catch(e2){} }
  for(var k=0;k<LINES.length;k++){
    var L=LINES[k];
    try{ await eda.pcb_PrimitiveLine.create(L[0],L[1],L[2],L[3],L[4],L[5],L[6],false); out.lines++; }
    catch(e3){ out.lineFail++; if(out.errors.length<8)out.errors.push('line '+k+': '+String(e3&&e3.message?e3.message:e3)); }
  }
  for(var v=0;v<VIAS.length;v++){
    try{ await eda.pcb_PrimitiveVia.create(VIAS[v][0],VIAS[v][1],VIAS[v][2],12,24,0); out.vias++; }
    catch(e4){ out.viaFail++; if(out.errors.length<10)out.errors.push('via '+v+': '+String(e4&&e4.message?e4.message:e4)); }
  }
  return out;
}
return await main();
""")
out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '_draw_routes.js')
io.open(out,'w',encoding='utf-8').write('\n'.join(js))
print('written',out,'lines',len(lines),'vias',len(vias))
