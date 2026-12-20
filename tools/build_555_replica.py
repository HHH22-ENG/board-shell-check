# -*- coding: utf-8 -*-
"""在嘉立创 EDA 里手工复刻 yendiDev 的开源 555 LED 闪烁板。

电路（经典 555 无稳态）：
  BT1 9V → U1.NE555 pin8(VCC) / pin4(RST)
  R1 1k: VCC → pin7(DIS)
  R2 470k: pin7(DIS) → pin2(TRIG)/pin6(THR)
  C1 10u: pin2/6 → GND
  U1 pin1 → GND
  U1 pin3(OUT) → R3 1k → LED → GND
布局参考开源板：R1/R2/R3 左侧竖排、C1 电解中上、U1 DIP-8 中间、LED 左下、BT1 端子上右。
"""
import subprocess, json, os, tempfile, time, shutil, glob

exe = r"C:\Users\o'men\AppData\Local\Programs\lceda-pro\lceda-pro.exe"
env = os.environ.copy(); env['ELECTRON_RUN_AS_NODE'] = ''
PROJ_ROOT = os.path.join(os.environ['USERPROFILE'], 'Documents', 'LCEDA-Pro', 'projects')
FRIENDLY = '555开源复刻板'

# uuid from library search
PARTS = [
    ('fed8a75991354ce39561c2dbb34a5233', 'U1', 1700, 1000),   # NE555P DIP-8
    ('1eb2c67cdb184a4d9c866e0b61bd0dfb', 'D1', 700, 1600),    # LED TH
    ('26ae71dc27bd4385a17b995420c6165c', 'R1', 500, 700),     # 1k
    ('26ae71dc27bd4385a17b995420c6165c', 'R2', 500, 1000),    # 470k
    ('26ae71dc27bd4385a17b995420c6165c', 'R3', 500, 1300),    # 1k
    ('0020a56a1bca4e67ac6f6dfbdfedc6be', 'C1', 1100, 500),    # 10u electrolytic
    ('41ddecaaf01b4c1aa92ec4bfe22149b7', 'BT1', 2400, 700),   # 2P terminal
]

def run(a, timeout=120):
    p = subprocess.run([exe]+a, capture_output=True, timeout=timeout, env=env)
    for l in p.stdout.decode('utf-8','replace').splitlines():
        l=l.strip().lstrip('\ufeff')
        if l.startswith('{'): return json.loads(l)
    return {'ok':False,'raw':p.stdout.decode('utf-8','replace')[:300]}

def inv(s, code, timeout=120):
    f = os.path.join(tempfile.gettempdir(), 'build555.js')
    open(f,'w',encoding='utf-8').write(code)
    return run(['invoke','--session',s,'--code-file',f,'--timeout',str(timeout*1000)], timeout)

# 建工程
d = os.path.join(PROJ_ROOT, FRIENDLY)
if os.path.isdir(d): shutil.rmtree(d, ignore_errors=True)
s0 = run(['open','--headless','true'])['value']['sessionId']
time.sleep(4)
uu = inv(s0, "return await eda.dmt_Project.createProject('%s','555-replica',undefined,undefined,'复刻 yendiDev 开源 555 LED 闪烁板',undefined,'eprj3');" % FRIENDLY).get('value')
run(['session','close','--session',s0,'--destroy'])
print('created', uu)
pf = glob.glob(os.path.join(PROJ_ROOT, FRIENDLY, '*.eprj3'))[0]
s = run(['open','--path',pf,'--headless','true'])['value']['sessionId']
time.sleep(3)

# board + pcb
r = inv(s, r"""
const sleep=(ms)=>new Promise(r=>eda.sys_Timer.setTimeoutTimer('x'+Math.random(),ms,r));
let b=null;for(let i=0;i<12;i++){await sleep(300);const bs=await eda.dmt_Board.getAllBoardsInfo().catch(()=>null);b=(bs||[]).find(x=>x&&x.pcb&&x.pcb.uuid);if(b)break;}
if(!b){await eda.dmt_Board.createBoard();await sleep(800);const bs=await eda.dmt_Board.getAllBoardsInfo().catch(()=>null);b=(bs||[]).find(x=>x&&x.pcb&&x.pcb.uuid);}
const tab=await eda.dmt_EditorControl.openDocument(b.pcb.uuid);await eda.dmt_EditorControl.waitForDocumentReady(tab);
await eda.dmt_EditorControl.activateDocument(tab).catch(()=>false);
return {pcb:b.pcb.uuid};
""")
print('board', r.get('value'))

# 放器件
parts_json = json.dumps(PARTS)
r = inv(s, """
const sysLib=await eda.lib_LibrariesList.getSystemLibraryUuid();
const PARTS=__PARTS__;
const out=[];
for(const [uuid,des,x,y] of PARTS){
  try{
    const c=await eda.pcb_PrimitiveComponent.create({libraryUuid:sysLib,uuid:uuid},1,x,y,0,false);
    await c.setState_Designator(des); await c.done();
    out.push({des,id:c.getState_PrimitiveId(),pads:c.getState_Pads().length});
  }catch(e){out.push({des,err:String(e).slice(0,80)});}
}
return out;
""".replace('__PARTS__', parts_json), 180)
print('placed', json.dumps(r.get('value'), ensure_ascii=False)[:600])

# 板框（38.4×25.5mm ≈ 1512×1004 mil，按开源板比例）
r = inv(s, r"""
const poly=eda.pcb_MathPolygon.createPolygon([0,0,'L',1512,0,'L',1512,1004,'L',0,1004,'L',0,0]);
const o=await eda.pcb_PrimitivePolyline.create('',11,poly,10,false);
await eda.pcb_Document.save();
return {outline:o.getState_PrimitiveId()};
""")
print('outline', r.get('value'))
open(os.path.join(tempfile.gettempdir(),'sid555.txt'),'w').write(s)
