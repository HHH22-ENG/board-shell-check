# -*- coding: utf-8 -*-
"""手工布线 v2：走器件外围通道，45° 斜切，避开焊盘与器件本体。

板框 0~45.7 × 0~28.4 mm。器件紧凑排列，通道规划：
  顶边通道 y≈4mm，底边通道 y≈27.5mm，左边通道 x≈1mm，右边通道 x≈44mm。
"""
import json, os, subprocess, tempfile

exe = r"C:\Users\o'men\AppData\Local\Programs\lceda-pro\lceda-pro.exe"
env = os.environ.copy(); env['ELECTRON_RUN_AS_NODE'] = ''
sid = open(os.path.join(tempfile.gettempdir(), 'sid555.txt')).read().strip()
MM = 39.3701
def pt(x, y): return (round(x*MM, 1), round(y*MM, 1))

# 每条网络: (net, 线宽mil, 路径mm) —— 沿通道走，端点精确到焊盘
ROUTES = [
    # VCC: BT1.1(39.41,12.7) → 顶边通道 → U1.8(25.4,20.32) 和 U1.4(33.02,12.7)、R1.1(2.47,10.16)
    ('VCC', 16, [(39.41,12.7),(39.41,4.0),(25.4,4.0),(25.4,20.32)]),
    ('VCC', 16, [(39.41,4.0),(33.02,4.0),(33.02,12.7)]),
    ('VCC', 16, [(25.4,4.0),(2.47,4.0),(2.47,10.16)]),
    # GND: BT1.2(44.41,12.7) → 底边通道 → U1.1(25.4,12.7)、C1.2(21.59,7.62)、D1.2(15.24,26.67)、R2.1(2.47,16.51)
    ('GND', 16, [(44.41,12.7),(44.41,27.5),(25.4,27.5),(25.4,12.7)]),
    ('GND', 16, [(25.4,27.5),(21.59,27.5),(21.59,7.62)]),
    ('GND', 16, [(21.59,27.5),(15.24,27.5),(15.24,26.67)]),
    ('GND', 16, [(15.24,27.5),(1.0,27.5),(1.0,16.51),(2.47,16.51)]),
    # DIS: R1.2(12.77,10.16) → U1.7(27.94,20.32)
    ('DIS', 12, [(12.77,10.16),(12.77,18.0),(27.94,18.0),(27.94,20.32)]),
    # R2.2(12.77,16.51) → U1.7 同节点
    ('DIS', 12, [(12.77,16.51),(12.77,18.0)]),
    # TRIG: U1.2(27.94,12.7) → U1.6(30.48,20.32)
    ('TRIG', 12, [(27.94,12.7),(27.94,14.5),(30.48,14.5),(30.48,20.32)]),
    # TRIG → C1.1(19.05,7.62): 顶边绕
    ('TRIG', 12, [(27.94,12.7),(27.94,6.0),(19.05,6.0),(19.05,7.62)]),
    # THR: R2.2(12.77,16.51) → U1.6(30.48,20.32)（与 DIS 同 R2.2，走下方通道）
    ('THR', 12, [(12.77,16.51),(12.77,22.0),(30.48,22.0),(30.48,20.32)]),
    # OUT: U1.3(30.48,12.7) → R3.2(12.77,22.86)
    ('OUT', 12, [(30.48,12.7),(30.48,24.5),(12.77,24.5),(12.77,22.86)]),
    # R3.1(2.47,22.86) → D1.1(12.7,26.67)
    ('OUT', 12, [(2.47,22.86),(2.47,26.67),(12.7,26.67)]),
]

lines = []
for net, w, path in ROUTES:
    pts = [pt(x,y) for x,y in path]
    for i in range(len(pts)-1):
        x1,y1=pts[i]; x2,y2=pts[i+1]
        if abs(x1-x2)<0.1 and abs(y1-y2)<0.1: continue
        lines.append([net,1,x1,y1,x2,y2,w])

# 45° 倒角：把每个直角拐点切成两段 45°
def chamfer(path, c=0.6):  # c in mm
    out=[]
    for i,p in enumerate(path):
        out.append(p)
    # 对相邻三点直角做倒角
    res=[path[0]]
    for i in range(1,len(path)-1):
        a,b,cc=path[i-1],path[i],path[i+1]
        dx1,dy1=b[0]-a[0],b[1]-a[1]; dx2,dy2=cc[0]-b[0],cc[1]-b[1]
        if abs(dx1)<1e-6 or abs(dy1)<1e-6:
            if abs(dx2)<1e-6 or abs(dy2)<1e-6:
                if (abs(dx1)<1e-6) != (abs(dx2)<1e-6):  # 直角
                    l1=abs(dy1);l2=abs(dx2)
                    cut=min(l1,l2,c)
                    if cut>0.1:
                        p1=(b[0], b[1]-dy1/l1*cut if l1 else b[1])
                        p2=(b[0]+dx2/l2*cut if l2 else b[0], b[1])
                        res.append(p1);res.append(p2);continue
        res.append(b)
    res.append(path[-1])
    return res

# 应用倒角后重新生成线段
lines=[]
for net,w,path in ROUTES:
    cp=chamfer(path)
    pts=[pt(x,y) for x,y in cp]
    for i in range(len(pts)-1):
        x1,y1=pts[i];x2,y2=pts[i+1]
        if abs(x1-x2)<0.1 and abs(y1-y2)<0.1:continue
        lines.append([net,1,x1,y1,x2,y2,w])

js=["var LINES="+json.dumps(lines)+";"]
js.append("""
var out={lines:0,fail:0};
async function main(){
  var old=await eda.pcb_PrimitiveLine.getAll();
  for(var i=0;i<old.length;i++){if(old[i].layer===11)continue;try{await eda.pcb_PrimitiveLine.delete(old[i].primitiveId);}catch(e){}}
  for(var k=0;k<LINES.length;k++){var L=LINES[k];
    try{await eda.pcb_PrimitiveLine.create(L[0],L[1],L[2],L[3],L[4],L[5],L[6],false);out.lines++;}catch(e){out.fail++;}}
  await eda.pcb_Document.save();return out;
}
return await main();
""")
f=os.path.join(tempfile.gettempdir(),'route555v2.js')
open(f,'w',encoding='utf-8').write('\n'.join(js))
p=subprocess.run([exe,'invoke','--session',sid,'--code-file',f,'--timeout','180000'],capture_output=True,env=env,timeout=200)
for l in p.stdout.decode('utf-8','replace').splitlines():
    l=l.strip().lstrip('\ufeff')
    if l.startswith('{'):print('route:',l[:300]);break
print('segments:',len(lines))
