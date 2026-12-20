# -*- coding: utf-8 -*-
"""照着 yendiDev 开源 555 板的走线坐标 1:1 复刻。

走线用开源板的全局坐标（mm），板框用开源 bbox，器件按开源 footprint 坐标+旋转放置。
这样走线端点精确落在焊盘上——不自己乱走。
"""
import os, zipfile, re, json, subprocess, tempfile, time, shutil, glob

exe = r"C:\Users\o'men\AppData\Local\Programs\lceda-pro\lceda-pro.exe"
env = os.environ.copy(); env['ELECTRON_RUN_AS_NODE']=''
PROJ_ROOT = os.path.join(os.environ['USERPROFILE'],'Documents','LCEDA-Pro','projects')
FRIENDLY = '555开源复刻板'
MM = 39.3701

def run(a, timeout=120):
    p=subprocess.run([exe]+a,capture_output=True,timeout=timeout,env=env)
    for l in p.stdout.decode('utf-8','replace').splitlines():
        l=l.strip().lstrip('\ufeff')
        if l.startswith('{'): return json.loads(l)
    return {'ok':False,'raw':p.stdout.decode('utf-8','replace')[:300]}
def inv(s,code,timeout=120):
    f=os.path.join(tempfile.gettempdir(),'exact555.js');open(f,'w',encoding='utf-8').write(code)
    return run(['invoke','--session',s,'--code-file',f,'--timeout',str(timeout*1000)],timeout)

# ---- 1. 解析开源板 ----
tmp=os.path.join(os.environ['TEMP'],'gh555')
z=zipfile.ZipFile(os.path.join(tmp,'555-blinker-pcb.zip'))
c=z.read('555-blinker-pcb-main/LED Blinker.kicad_pcb').decode('utf-8','replace')
netnames=dict(re.findall(r'\(net (\d+) "([^"]+)"\)',c))
# 板框：只看 Edge.Cuts 层的 gr_rect / gr_line
def blocks(text,token):
    out=[];pat=re.escape(token)+r'\b'
    for mm in re.finditer(pat,text):
        i=mm.start();dep=0;j=i
        while j<len(text):
            if text[j]=='(':dep+=1
            elif text[j]==')':
                dep-=1
                if dep==0:out.append(text[i:j+1]);break
            j+=1
    return out
edge_pts=[]
for eb in blocks(c,'(gr_rect')+blocks(c,'(gr_line'):
    if 'Edge.Cuts' not in eb: continue
    st=re.search(r'\(start ([-\d.]+) ([-\d.]+)\)',eb)
    en=re.search(r'\(end ([-\d.]+) ([-\d.]+)\)',eb)
    if st: edge_pts.append((float(st.group(1)),float(st.group(2))))
    if en: edge_pts.append((float(en.group(1)),float(en.group(2))))
OX,OY=min(p[0] for p in edge_pts),min(p[1] for p in edge_pts)
BW,BH=max(p[0] for p in edge_pts)-OX,max(p[1] for p in edge_pts)-OY
# 走线（全局坐标）
segs=[]
for m in re.finditer(r'\(segment\s+\(start ([-\d.]+) ([-\d.]+)\)\s+\(end ([-\d.]+) ([-\d.]+)\)\s+\(width ([-\d.]+)\)\s+\(layer "([^"]+)"\)\s+\(net (\d+)',c):
    segs.append({'x1':float(m.group(1)),'y1':float(m.group(2)),'x2':float(m.group(3)),'y2':float(m.group(4)),
                 'w':float(m.group(5)),'layer':1 if m.group(6)=='F.Cu' else 2,'net':netnames.get(m.group(7),'')})
# footprint 全局坐标+旋转（按描述推断位号）
def blocks(text,token):
    out=[];pat=re.escape(token)+r'\b'
    for m in re.finditer(pat,text):
        i=m.start();d=0;j=i
        while j<len(text):
            if text[j]=='(':d+=1
            elif text[j]==')':
                d-=1
                if d==0:out.append(text[i:j+1]);break
            j+=1
    return out
fps=[]
for b in blocks(c,'(footprint'):
    name=re.search(r'\(footprint\s+"([^"]+)"',b)
    at=re.search(r'\(at ([-\d.]+) ([-\d.]+)(?:\s+([-\d.]+))?\)',b)
    if not(name and at):continue
    n=name.group(1)
    if 'DIP-8' in n: ref,uuid='U1','fed8a75991354ce39561c2dbb34a5233'
    elif 'LED_D8' in n: ref,uuid='D1','1eb2c67cdb184a4d9c866e0b61bd0dfb'
    elif 'TerminalBlock' in n: ref,uuid='BT1','41ddecaaf01b4c1aa92ec4bfe22149b7'
    elif 'CP_Axial' in n: ref,uuid='C1','0020a56a1bca4e67ac6f6dfbdfedc6be'
    elif 'R_Axial' in n or 'Resistor' in n:
        idx=len([f for f in fps if f['ref'].startswith('R')])+1
        ref,uuid=f'R{idx}','26ae71dc27bd4385a17b995420c6165c'
    else: continue
    fps.append({'ref':ref,'uuid':uuid,'x':float(at.group(1)),'y':float(at.group(2)),'rot':float(at.group(3)) if at.group(3) else 0.0})

print('parsed: segs',len(segs),'fps',len(fps),'board',round(BW,2),round(BH,2))

# ---- 2. 建工程 ----
d=os.path.join(PROJ_ROOT,FRIENDLY)
if os.path.isdir(d):shutil.rmtree(d,ignore_errors=True)
s0=run(['open','--headless','true'],60)['value']['sessionId'];time.sleep(4)
inv(s0,"return await eda.dmt_Project.createProject('%s','555-exact',undefined,undefined,'按 yendiDev 开源 555 板走线 1:1 复刻',undefined,'eprj3');"%FRIENDLY)
run(['session','close','--session',s0,'--destroy'])
pf=glob.glob(os.path.join(PROJ_ROOT,FRIENDLY,'*.eprj3'))[0]
s=run(['open','--path',pf,'--headless','true'],60)['value']['sessionId'];time.sleep(3)
r=inv(s,r"""
const sleep=(ms)=>new Promise(r=>eda.sys_Timer.setTimeoutTimer('x'+Math.random(),ms,r));
let b=null;for(let i=0;i<12;i++){await sleep(300);const bs=await eda.dmt_Board.getAllBoardsInfo().catch(()=>null);b=(bs||[]).find(x=>x&&x.pcb&&x.pcb.uuid);if(b)break;}
if(!b){await eda.dmt_Board.createBoard();await sleep(800);const bs=await eda.dmt_Board.getAllBoardsInfo().catch(()=>null);b=(bs||[]).find(x=>x&&x.pcb&&x.pcb.uuid);}
const tab=await eda.dmt_EditorControl.openDocument(b.pcb.uuid);await eda.dmt_EditorControl.waitForDocumentReady(tab);
await eda.dmt_EditorControl.activateDocument(tab).catch(()=>false);
return {pcb:b.pcb.uuid};""")
print('board',r.get('value'))

# ---- 3. 放器件（按开源坐标+旋转，映射到 100mil 原点）----
fps_js=[]
for f in fps:
    x=(f['x']-OX)*MM+100; y=(f['y']-OY)*MM+100
    fps_js.append({'ref':f['ref'],'uuid':f['uuid'],'x':round(x,2),'y':round(y,2),'rot':f['rot']})
r=inv(s,"""
const sysLib=await eda.lib_LibrariesList.getSystemLibraryUuid();
const FPS=__FPS__;const out=[];
for(const f of FPS){
  try{const c=await eda.pcb_PrimitiveComponent.create({libraryUuid:sysLib,uuid:f.uuid},1,f.x,f.y,f.rot,false);
    await c.setState_Designator(f.ref);await c.done();out.push({ref:f.ref,ok:true});}
  catch(e){out.push({ref:f.ref,err:String(e).slice(0,80)});}
}
return out;""".replace('__FPS__',json.dumps(fps_js)),180)
print('placed',json.dumps(r.get('value'),ensure_ascii=False)[:400])

# ---- 4. 板框 + 走线（开源全局坐标 1:1）----
lines=[]
for sg in segs:
    x1=(sg['x1']-OX)*MM+100;y1=(sg['y1']-OY)*MM+100
    x2=(sg['x2']-OX)*MM+100;y2=(sg['y2']-OY)*MM+100
    lines.append([sg['net'],sg['layer'],round(x1,2),round(y1,2),round(x2,2),round(y2,2),round(sg['w']*MM,2)])
bw,bh=round(BW*MM,1),round(BH*MM,1)
r=inv(s,"""
const LINES=__LINES__;const BW=__BW__,BH=__BH__;
// 用显式折线画板框（与器件/走线同一坐标系，避免 R 矩形 y 方向问题）
const poly=eda.pcb_MathPolygon.createPolygon([100,100,'L',100+BW,100,'L',100+BW,100+BH,'L',100,100+BH,'L',100,100]);
const o=await eda.pcb_PrimitivePolyline.create('',11,poly,10,false);
const old=await eda.pcb_PrimitiveLine.getAll();
for(const l of old){if(l.layer===11)continue;try{await eda.pcb_PrimitiveLine.delete(l.primitiveId);}catch(e){}}
let ok=0,fail=0;
for(const L of LINES){try{await eda.pcb_PrimitiveLine.create(L[0],L[1],L[2],L[3],L[4],L[5],L[6],false);ok++;}catch(e){fail++;}}
await eda.pcb_Document.save();
return {outline:o.getState_PrimitiveId(),lines:ok,fail:fail};
""".replace('__LINES__',json.dumps(lines)).replace('__BW__',str(bw)).replace('__BH__',str(bh)),180)
print('draw',json.dumps(r.get('value'),ensure_ascii=False)[:300])
open(os.path.join(tempfile.gettempdir(),'sid555.txt'),'w').write(s)
