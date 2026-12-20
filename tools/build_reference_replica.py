import subprocess, json, os, tempfile, glob
exe = r"C:\Users\o'men\AppData\Local\Programs\lceda-pro\lceda-pro.exe"
env = os.environ.copy(); env['ELECTRON_RUN_AS_NODE'] = ''
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJ_ROOT = os.path.join(os.environ['USERPROFILE'], 'Documents', 'LCEDA-Pro', 'projects')
FRIENDLY = 'TP4056开源复刻板'

def run(a, timeout=120):
    p = subprocess.run([exe]+a, capture_output=True, timeout=timeout, env=env)
    for l in p.stdout.decode('utf-8','replace').splitlines():
        l=l.strip().lstrip('\ufeff')
        if l.startswith('{'): return json.loads(l)
    return {'ok':False,'raw':p.stdout.decode('utf-8','replace')[:200]}

def inv(s, code, timeout=120):
    f=os.path.join(tempfile.gettempdir(),'rep_code.js')
    open(f,'w',encoding='utf-8').write(code)
    return run(['invoke','--session',s,'--code-file',f,'--timeout',str(timeout*1000)],timeout)

# 清理旧工程
import shutil
d=os.path.join(PROJ_ROOT,FRIENDLY)
if os.path.isdir(d): shutil.rmtree(d,ignore_errors=True)

# 建工程
s0=run(['open','--headless','true'])['value']['sessionId']
uu=inv(s0,"return await eda.dmt_Project.createProject('%s','tp4056-replica',undefined,undefined,'复刻 Cyclone-92 开源 TP4056 充电保护板',undefined,'eprj3');" % FRIENDLY).get('value')
run(['session','close','--session',s0,'--destroy'])
print('created',uu)

# 打开
pf=glob.glob(os.path.join(PROJ_ROOT,FRIENDLY,'*.eprj3'))[0]
s=run(['open','--path',pf,'--headless','true'])['value']['sessionId']
# 建 board + 打开 pcb
r=inv(s,r"""
const sleep=(ms)=>new Promise(r=>eda.sys_Timer.setTimeoutTimer('x'+Math.random(),ms,r));
let b=null;for(let i=0;i<12;i++){await sleep(300);const bs=await eda.dmt_Board.getAllBoardsInfo().catch(()=>null);b=(bs||[]).find(x=>x&&x.pcb&&x.pcb.uuid);if(b)break;}
if(!b){await eda.dmt_Board.createBoard();await sleep(800);const bs=await eda.dmt_Board.getAllBoardsInfo().catch(()=>null);b=(bs||[]).find(x=>x&&x.pcb&&x.pcb.uuid);}
const tab=await eda.dmt_EditorControl.openDocument(b.pcb.uuid);await eda.dmt_EditorControl.waitForDocumentReady(tab);
await eda.dmt_EditorControl.activateDocument(tab).catch(()=>false);
return {pcb:b.pcb.uuid};
""")
print('board',r.get('value'))
# 落盘走线（用生成的 JS）
code=open(os.path.join(ROOT,'_replicate_draw.js'),encoding='utf-8').read()
r2=inv(s,code,180)
print('draw',json.dumps(r2.get('value') or r2.get('error'),ensure_ascii=False)[:300])
open(os.path.join(tempfile.gettempdir(),'rep_sid.txt'),'w').write(s)
