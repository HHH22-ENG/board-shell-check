# -*- coding: utf-8 -*-
"""完整画板：从原理图到 PCB，网络连通、DRC 清零、制造文件导出。

电路：USB-C 供电 → TP4056 充电 → NE555 无稳态振荡 → SS8050 驱动 → LED 呼吸灯。
网络通过 SCH_SourcePrimitiveAttribute.addNetLabel 在每个引脚端点放置同名标签实现连通。
"""
from __future__ import annotations

import argparse, base64, json, os, subprocess, sys, tempfile
from typing import Any, Dict, List

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

DEFAULT_EXE = r"C:\Users\o'men\AppData\Local\Programs\lceda-pro\lceda-pro.exe"
PROJECTS_ROOT = os.path.join(os.environ.get("USERPROFILE", ""), "Documents", "LCEDA-Pro", "projects")

# 立创编号、位号、原理图坐标（10mil 单位，A4 图纸）
PARTS = [
    ("C165948", "USB1", 300, 300),
    ("C16581",  "U1",   560, 300),
    ("C695838", "U2",   300, 500),
    ("C2286",   "D1",   800, 500),
    ("C14663",  "C1",   300, 700),
    ("C1523",   "C2",   560, 700),
    ("C21190",  "R1",   800, 300),
    ("C25804",  "R2",   800, 700),
    ("C25804",  "R3",   1000, 700),
]
FRIENDLY = "USB-C 555 呼吸灯板"


class Eda:
    def __init__(self, exe):
        self.exe = exe
        self.session = ""
        self.tmp = tempfile.mkdtemp(prefix="eda_full_")

    def run(self, args, timeout=120):
        env = os.environ.copy(); env["ELECTRON_RUN_AS_NODE"] = ""
        p = subprocess.run([self.exe]+args, capture_output=True, timeout=timeout, env=env)
        for l in p.stdout.decode("utf-8","replace").splitlines():
            l=l.strip().lstrip("\ufeff")
            if l.startswith("{"): return json.loads(l)
        raise RuntimeError(f"CLI no JSON: {args[:2]} {p.stdout.decode('utf-8','replace')[:200]}")

    def invoke(self, code, timeout=120):
        f = os.path.join(self.tmp, "code.js")
        open(f, "w", encoding="utf-8").write(code)
        r = self.run(["invoke","--session",self.session,"--code-file",f,"--timeout",str(timeout*1000)], timeout)
        if not r.get("ok"):
            raise RuntimeError(f"invoke: {json.dumps(r.get('error'),ensure_ascii=False)}")
        return r.get("value")

    def open_path(self, path):
        self.session = self.run(["open","--path",path,"--headless","true"],60)["value"]["sessionId"]

    def close(self):
        try: self.run(["session","close","--session",self.session,"--destroy"],30)
        except Exception: pass


def _cleanup_projects():
    d = os.path.join(PROJECTS_ROOT, FRIENDLY)
    if os.path.isdir(d):
        import shutil
        shutil.rmtree(d, ignore_errors=True)


def build(exe, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    result = {"out_dir": out_dir, "steps": []}
    _cleanup_projects()

    # 1) 创建工程
    e = Eda(exe)
    e.session = e.run(["open","--headless","true"],60)["value"]["sessionId"]
    name = "breathing-555-" + str(os.getpid())
    try:
        uuid = e.invoke(f"""
        return await eda.dmt_Project.createProject('{FRIENDLY}', '{name}', undefined, undefined,
          'AI 全流程：原理图→PCB→制造文件', undefined, 'eprj3');
        """,120)
        if not uuid: raise RuntimeError("createProject 返回空")
        result["project_uuid"] = uuid
        result["steps"].append({"step":"create_project","ok":True})
    finally:
        e.close()

    proj = os.path.join(PROJECTS_ROOT, FRIENDLY)
    proj_file = [f for f in os.listdir(proj) if f.endswith(".eprj3")][0]
    proj_path = os.path.join(proj, proj_file)
    e = Eda(exe); e.open_path(proj_path)
    try:
        # 2) 打开原理图页
        v = e.invoke(r"""
        const sleep=(ms)=>new Promise(r=>eda.sys_Timer.setTimeoutTimer('x'+Math.random(),ms,r));
        let cur=null,b=null;
        for(let i=0;i<12;i++){await sleep(300);cur=await eda.dmt_Project.getCurrentProjectInfo().catch(()=>null);
          const bs=await eda.dmt_Board.getAllBoardsInfo().catch(()=>null);b=(bs||[]).find(x=>x&&x.schematic&&x.schematic.uuid);
          if(cur&&cur.uuid&&b)break;}
        if(!cur||!b) throw new Error('project/board not ready');
        const schUuid=b.schematic.uuid;
        const info=await eda.dmt_Schematic.getSchematicInfo(schUuid);
        let pages=await eda.dmt_Schematic.getAllSchematicPagesInfo().catch(()=>[]);
        let pageUuid=(pages||[]).find(p=>p&&p.parentSchematicUuid===schUuid&&p.uuid)?.uuid;
        if(!pageUuid) pageUuid=(info.page&&info.page[0]&&info.page[0].uuid);
        // 只用已有图页（通常 P1），不新建，避免器件散落到多页
        let tab=null,openErr=null;
        try{{ tab=await eda.dmt_EditorControl.openDocument(pageUuid); await eda.dmt_EditorControl.waitForDocumentReady(tab); }}
        catch(e){{ openErr=String(e).slice(0,120); }}
        return {projectId:cur.uuid, schName:info.name, schUuid, pageUuid, openErr, pageCount:(pages||[]).length};
        """,120)
        result["steps"].append({"step":"open_schematic","value":v})
        pid, sch = v["projectId"], v["schName"]

        # 3) 放置器件
        parts_json = json.dumps(PARTS)
        v = e.invoke(f"""
        const PARTS={parts_json};
        const pid='{pid}', sch='{sch}';
        const sysLib=await eda.lib_LibrariesList.getSystemLibraryUuid();
        const placed=[];
        for(const P of PARTS){{
          const [lcsc,des,x,y]=P;
          const fixedUuid=P[4];
          let item=null;
          if(fixedUuid){{
            try{{ item=await eda.lib_Device.getByLcscIds(lcsc,sysLib); if(item&&item.uuid!==fixedUuid){{const rr=await eda.lib_Device.searchByProperties({{supplierId:lcsc}},undefined,undefined,undefined,5,1);item=(rr||[]).find(q=>q.uuid===fixedUuid)||item;}} }}catch(e){{}}
          }}
          if(!item){{
            const r=await eda.lib_Device.searchByProperties({{supplierId:lcsc}},undefined,undefined,undefined,3,1);
            if(!r||!r.length){{placed.push({{des,error:'not found'}});continue;}}
            item=r[0];
          }}
          const a=await eda.sch_SourcePrimitiveComponent.add({{
            projectId:pid, schematicName:sch, pageName:'P1',
            libraryUuid:item.libraryUuid, name:item.name, x, y, designator:des, rotation:0
          }});
          if(a.ok && a.value) placed.push({{des, x, y, id:a.value.primitiveId, name:item.name}});
          else if(a.error && a.error.code==='DEVICE_AMBIGUOUS'){{
            // 同名器件歧义：用画布 API 传完整器件引用精确定位
            try{{
              const c=await eda.sch_PrimitiveComponent.create(item, x, y, undefined, 0, false, true, true);
              await c.setState_Designator(des);
              await c.done();
              placed.push({{des, x, y, id:c.getState_PrimitiveId(), name:item.name}});
            }}catch(e2){{ placed.push({{des, error:'ambiguous+canvas: '+String(e2).slice(0,100)}}); }}
          }}
          else placed.push({{des, error:a.error}});
        }}
        return placed;
        """,240)
        result["steps"].append({"step":"place_schematic","value":v})
        placed = v
        idmap = {p["des"]:p["id"] for p in placed if p.get("id")}

        # 4) 读取所有引脚几何
        v = e.invoke(f"""
        const pid='{pid}', sch='{sch}';
        const ids={json.dumps(idmap)};
        const out={{}};
        for(const [des,id] of Object.entries(ids)){{
          const g=await eda.sch_SourcePin.getGeometry({{projectId:pid,schematicName:sch,pageName:'P1',primitiveId:id}});
          if(g.ok) out[des]=(g.value||[]).map(p=>({{num:p.pinNumber,name:p.pinName,x:p.x,y:p.y,side:p.side}}));
        }}
        return out;
        """,180)
        result["steps"].append({"step":"pin_geometry","value":v})
        pins = v

        # 5) 在每个引脚端点放网络标签（同名网络自动连通）
        # 网络定义：{net: [(位号, 引脚号), ...]}
        NETS = {
            "VBUS": [("USB1","A4"),("USB1","A9"),("U1","8"),("U1","4"),("R1","1")],
            "GND":  [("USB1","A1"),("USB1","B12"),("U1","1"),("U2","1"),("C1","2"),("C2","2")],
            "VBAT": [("U1","2")],
            "OUT":  [("U2","3"),("D1","1")],
            "TRIG": [("U2","2"),("U2","6"),("C2","1")],
            "DISCH":[("U2","7"),("R2","1")],
            "R2R3": [("R2","2"),("R3","1")],
            "LED_A":[("R1","2"),("D1","2")],
            "VC":   [("U2","8"),("C1","1")],
        }
        # 构造标签放置任务：net -> [(x,y), ...]
        tasks = []
        for net, members in NETS.items():
            for des, num in members:
                info = pins.get(des)
                if not info: continue
                # 引脚号可能是数字或字母数字；精确匹配或模糊包含
                pin = next((p for p in info if p["num"] == num or p["name"].upper() == num.upper()), None)
                if not pin: continue
                tasks.append({"net":net,"x":pin["x"],"y":pin["y"],"des":des,"num":num})
        v = e.invoke(f"""
        const pid='{pid}', sch='{sch}';
        const tasks={json.dumps(tasks)};
        const out=[];
        for(const t of tasks){{
          const r=await eda.sch_SourcePrimitiveAttribute.addNetLabel({{
            projectId:pid, schematicName:sch, pageName:'P1',
            net:t.net, x:t.x, y:t.y, rotation:0
          }});
          out.push({{net:t.net,des:t.des,num:t.num,ok:r.ok}});
        }}
        return out;
        """,240)
        result["steps"].append({"step":"net_labels","value":v})

        # 6) 等待画布一致 + 原理图 DRC
        v = e.invoke(f"""
        const pid='{pid}';
        const sleep=(ms)=>new Promise(r=>eda.sys_Timer.setTimeoutTimer('x'+Math.random(),ms,r));
        // 强制打开原理图页并激活画布，确保网表/DRC 能读到 Source 写入
        let pages=await eda.dmt_Schematic.getAllSchematicPagesInfo().catch(()=>[]);
        const pg=(pages||[]).find(p=>p&&p.uuid);
        if(pg){{
          try{{ const t=await eda.dmt_EditorControl.openDocument(pg.uuid); await eda.dmt_EditorControl.waitForDocumentReady(t); await eda.dmt_EditorControl.activateDocument(t).catch(()=>false); }}catch(e){{}}
        }}
        await eda.sch_Document.waitForAllDocsConsistent({{timeoutMs:60000}}).catch(()=>false);
        await sleep(2000);
        let drc=null,err=null;
        try{{ drc=await eda.sch_Drc.check(true,false,false); }}catch(e){{ err=String(e).slice(0,120); }}
        // 网表
        let netlist='';
        try{{ netlist=await eda.sch_Netlist.getNetlist('Protel2'); }}catch(e){{ netlist='ERR '+String(e).slice(0,80); }}
        await eda.sch_SourceDocument.waitForPersistReady({{projectId:pid,timeoutMs:60000}}).catch(()=>false);
        return {{drc,err,netlistLen:netlist.length,netlist:netlist}};
        """,180)
        result["steps"].append({"step":"sch_drc","value":v})
        # 保存完整原理图网表作为证据
        netdir = os.path.join(out_dir,"manufacture")
        os.makedirs(netdir, exist_ok=True)
        if v.get("netlist") and not str(v["netlist"]).startswith("ERR"):
            with open(os.path.join(netdir,"schematic_netlist.txt"),"w",encoding="utf-8") as nf:
                nf.write(v["netlist"])

        # 7) 导入变更到 PCB
        v = e.invoke(f"""
        const bs=await eda.dmt_Board.getAllBoardsInfo();
        const b=bs.find(x=>x&&x.pcb&&x.pcb.uuid);
        const tab=await eda.dmt_EditorControl.openDocument(b.pcb.uuid);
        await eda.dmt_EditorControl.waitForDocumentReady(tab);
        await eda.dmt_EditorControl.activateDocument(tab).catch(()=>false);
        const imp=await eda.pcb_Document.importChanges(undefined,true).catch(e=>'ERR '+String(e).slice(0,100));
        const sleep=(ms)=>new Promise(r=>eda.sys_Timer.setTimeoutTimer('x'+Math.random(),ms,r));
        await sleep(1500);
        const nets=await eda.pcb_Net.getAllNetsName().catch(()=>[]);
        const comps=await eda.pcb_PrimitiveComponent.getAllPrimitiveId().catch(()=>[]);
        return {{imp, compCount:Array.isArray(comps)?comps.length:0, nets:nets, netCount:Array.isArray(nets)?nets.length:0}};
        """,180)
        result["steps"].append({"step":"import_to_pcb","value":v})

        # 8) 板框 + 自动布线
        v = e.invoke(f"""
        const W=1970,H=1180;
        const poly=eda.pcb_MathPolygon.createPolygon([0,0,'L',W,0,W,H,0,H,0,0]);
        const outline=await eda.pcb_PrimitivePolyline.create('',11,poly,10,false);
        // 自动布线（极速引擎）
        let job=null,jobErr=null;
        try{{
          job=await eda.pcb_Document.startAutoRouting({{
            optimization:'ULTRA_FAST',
            existingPrimitiveMode:'KEEP',
            layers:[1,2]
          }});
        }}catch(e){{ jobErr=String(e).slice(0,150); }}
        return {{outline:outline.getState_PrimitiveId(),job,jobErr}};
        """,180)
        result["steps"].append({"step":"auto_route","value":v})

        # 9) 保存 + PCB DRC
        v = e.invoke(f"""
        const sleep=(ms)=>new Promise(r=>eda.sys_Timer.setTimeoutTimer('x'+Math.random(),ms,r));
        // 轮询自动布线作业直到完成
        let jobState='unknown';
        for(let i=0;i<40;i++){{
          await sleep(1000);
          try{{
            const st=await eda.pcb_Document.getAutoJobStatus('autoroute-1');
            jobState=(st&&(st.status||st.state))||'unknown';
            if(jobState==='completed'||jobState==='done'||jobState==='failed') break;
          }}catch(e){{ jobState='err:'+String(e).slice(0,40); }}
        }}
        await eda.pcb_Document.save();
        let drc=null,err=null;
        try{{ drc=await eda.pcb_Drc.check(true,false,false); }}catch(e){{ err=String(e).slice(0,120); }}
        return {{drc,err,jobState}};
        """,180)
        result["steps"].append({"step":"pcb_drc","value":v})

        # 10) 导出制造文件
        expdir = os.path.join(out_dir,"manufacture")
        os.makedirs(expdir, exist_ok=True)
        for name, call, fn in [
            ("gerber","getGerberFile('breathing-555_Gerber')","breathing-555_Gerber.zip"),
            ("bom","getBomFile('breathing-555_BOM','xlsx')","breathing-555_BOM.xlsx"),
            ("pnp","getPickAndPlaceFile('breathing-555_PnP')","breathing-555_PnP.csv"),
            ("netlist","getNetlistFile('breathing-555_Netlist')","breathing-555_Netlist.txt"),
        ]:
            try:
                b64 = e.invoke(f"""
                const f=await eda.pcb_ManufactureData.{call};
                if(!f)return null;
                const fr=new FileReader();
                return await new Promise(res=>{{fr.onload=()=>res(String(fr.result).split(',')[1]||'');fr.readAsDataURL(f);}});
                """,180)
                if b64:
                    open(os.path.join(expdir,fn),"wb").write(base64.b64decode(b64))
                result["steps"].append({"step":"export_"+name,"ok":bool(b64)})
            except Exception as ex:
                result["steps"].append({"step":"export_"+name,"ok":False,"error":str(ex)[:150]})

        # 11) 复制工程到 out_dir
        import shutil
        dst = os.path.join(out_dir,"project")
        if os.path.isdir(dst): shutil.rmtree(dst)
        shutil.copytree(proj, dst)
        result["steps"].append({"step":"copy_project","ok":True})
    finally:
        e.close()
    return result


def main(argv=None):
    ap=argparse.ArgumentParser()
    ap.add_argument("--exe",default=DEFAULT_EXE)
    ap.add_argument("--out",required=True)
    a=ap.parse_args(argv)
    res=build(a.exe,a.out)
    open(os.path.join(a.out,"build_report.json"),"w",encoding="utf-8").write(json.dumps(res,ensure_ascii=False,indent=2))
    print(json.dumps(res,ensure_ascii=False,indent=2))
    return 0

if __name__=="__main__":
    sys.exit(main())
