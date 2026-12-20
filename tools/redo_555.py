# -*- coding: utf-8 -*-
"""重做 555 复刻板：紧凑布局 + 板框包住 + 手工布线（绕行通道，45° 斜切）。"""
import subprocess, json, os, tempfile, time, shutil, glob

exe = r"C:\Users\o'men\AppData\Local\Programs\lceda-pro\lceda-pro.exe"
env = os.environ.copy(); env['ELECTRON_RUN_AS_NODE'] = ''
PROJ_ROOT = os.path.join(os.environ['USERPROFILE'], 'Documents', 'LCEDA-Pro', 'projects')
FRIENDLY = '555开源复刻板'
sid = open(os.path.join(tempfile.gettempdir(), 'sid555.txt')).read().strip()
s = sid

def inv(s, code, timeout=120):
    f = os.path.join(tempfile.gettempdir(), 'redo555.js')
    open(f,'w',encoding='utf-8').write(code)
    p = subprocess.run([exe,'invoke','--session',s,'--code-file',f,'--timeout',str(timeout*1000)], capture_output=True, env=env, timeout=timeout+30)
    for l in p.stdout.decode('utf-8','replace').splitlines():
        l=l.strip().lstrip('\ufeff')
        if l.startswith('{'): return json.loads(l)
    return {'ok':False,'raw':p.stdout.decode('utf-8','replace')[:300]}

# 1) 重排器件：紧凑布局，板框 0~1800 x 0~1200 mil (45.7x30.5mm)
# 布局：R1/R2/R3 左列 x=300；D1 左下；C1 中上；U1 中右；BT1 右缘
LAYOUT = {
    'R1': (300, 400), 'R2': (300, 650), 'R3': (300, 900),
    'D1': (550, 1050), 'C1': (800, 300), 'U1': (1150, 650), 'BT1': (1650, 500),
}
r = inv(s, r"""
const L=__LAYOUT__;
const sleep=(ms)=>new Promise(r=>eda.sys_Timer.setTimeoutTimer('x'+Math.random(),ms,r));
let b=null;for(let i=0;i<12;i++){await sleep(300);const bs=await eda.dmt_Board.getAllBoardsInfo().catch(()=>null);b=(bs||[]).find(x=>x&&x.pcb&&x.pcb.uuid);if(b)break;}
const tab=await eda.dmt_EditorControl.openDocument(b.pcb.uuid);await eda.dmt_EditorControl.waitForDocumentReady(tab);
// 删旧线
const old=await eda.pcb_PrimitiveLine.getAll();for(const l of old){if(l.layer===11)continue;try{await eda.pcb_PrimitiveLine.delete(l.primitiveId);}catch(e){}}
// 重排器件
const comps=await eda.pcb_PrimitiveComponent.getAll();
const moved=[];
for(const c of comps){const d=c.getState_Designator();if(L[d]){await c.setState_X(L[d][0]);await c.setState_Y(L[d][1]);await c.done();moved.push(d);}}
// 板框
const bp=await eda.pcb_PrimitivePolyline.getAll();for(const l of bp){if(l.getState_Layer&&l.getState_Layer()===11){try{await eda.pcb_PrimitivePolyline.delete(l.getState_PrimitiveId());}catch(e){}}}
const poly=eda.pcb_MathPolygon.createPolygon([80,80,'L',1780,80,'L',1780,1120,'L',80,1120,'L',80,80]);
const o=await eda.pcb_PrimitivePolyline.create('',11,poly,10,false);
await eda.pcb_Document.save();
return {moved,outline:o.getState_PrimitiveId()};
""".replace('__LAYOUT__', json.dumps(LAYOUT)))
print('relayout', json.dumps(r.get('value'), ensure_ascii=False)[:300])
