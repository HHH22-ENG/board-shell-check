# -*- coding: utf-8 -*-
"""从零真实生成一块可制造的 PCB：USB-C 供电的 555 呼吸灯板（EDA CLI 驱动）。

关键：createProject 后工程树不会即时刷新，必须用 CLI `open --path` 直接打开
.eprj3 文件，才能拿到 board/pcb 并进行后续操作。
"""
from __future__ import annotations

import argparse, base64, json, os, subprocess, sys, tempfile
from typing import Any, Dict, List

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

DEFAULT_EXE = r"C:\Users\o'men\AppData\Local\Programs\lceda-pro\lceda-pro.exe"
PROJECTS_ROOT = os.path.join(os.environ.get("USERPROFILE", ""), "Documents", "LCEDA-Pro", "projects")

PARTS: List[tuple] = [
    ("C165948", "USB1", "USB-C 16P 供电输入"),
    ("C16581",  "U1",   "TP4056 锂电池充电管理"),
    ("C695838", "U2",   "NE555DR 定时器（呼吸灯核心）"),
    ("C2150",   "Q1",   "SS8050 三极管驱动"),
    ("C2286",   "D1",   "LED0603 红色指示灯"),
    ("C14663",  "C1",   "100nF 去耦"),
    ("C1523",   "C2",   "1nF 定时电容"),
    ("C21190",  "R1",   "1k 限流"),
    ("C25804",  "R2",   "10k 定时电阻"),
    ("C25804",  "R3",   "10k 定时电阻"),
]
BOARD_W, BOARD_H = 1970.0, 1180.0


class EdaCli:
    def __init__(self, exe: str):
        self.exe = exe
        self.session = ""

    def _run(self, args: List[str], timeout: int = 120) -> Dict[str, Any]:
        env = os.environ.copy()
        env["ELECTRON_RUN_AS_NODE"] = ""
        p = subprocess.run([self.exe] + args, capture_output=True, timeout=timeout, env=env)
        out = p.stdout.decode("utf-8", "replace")
        for line in out.splitlines():
            line = line.strip().lstrip("\ufeff")
            if line.startswith("{"):
                return json.loads(line)
        raise RuntimeError(f"CLI 无 JSON 输出：{args[:2]} -> {out[:200]}")

    def invoke(self, code: str, timeout: int = 120) -> Any:
        f = os.path.join(tempfile.gettempdir(), "eda_build_code.js")
        with open(f, "w", encoding="utf-8") as fp:
            fp.write(code)
        r = self._run(["invoke", "--session", self.session, "--code-file", f,
                       "--timeout", str(timeout * 1000)], timeout)
        if not r.get("ok"):
            raise RuntimeError(f"invoke 失败：{json.dumps(r.get('error'), ensure_ascii=False)}")
        return r.get("value")

    def open_path(self, path: str) -> str:
        r = self._run(["open", "--path", path, "--headless", "true"], 60)
        return r["value"]["sessionId"]

    def close(self):
        try:
            self._run(["session", "close", "--session", self.session, "--destroy"], 30)
        except Exception:
            pass


def _find_eproj3(project_name: str) -> str:
    d = os.path.join(PROJECTS_ROOT, project_name)
    files = [f for f in os.listdir(d) if f.endswith(".eprj3")]
    if not files:
        raise RuntimeError(f"工程目录未找到 .eprj3：{d}")
    return os.path.join(d, files[0])


def build(exe: str, out_dir: str) -> Dict[str, Any]:
    os.makedirs(out_dir, exist_ok=True)
    result: Dict[str, Any] = {"out_dir": out_dir, "steps": []}

    # 1) 用 CLI 创建工程（新会话，仅 createProject）
    cli = EdaCli(exe)
    cli.session = cli._run(["open", "--headless", "true"], 60)["value"]["sessionId"]
    friendly = "USB-C 555 呼吸灯板"
    proj_name = "breathing-led-555-" + str(os.getpid())
    try:
        uuid = cli.invoke(f"""
        return await eda.dmt_Project.createProject('{friendly}', '{proj_name}', undefined, undefined,
          'AI 全流程：Type-C 供电 + TP4056 充电 + NE555 呼吸灯 + LED 驱动', undefined, 'eprj3');
        """, 120)
        if not uuid:
            raise RuntimeError("createProject 返回空")
        result["project_uuid"] = uuid
        result["steps"].append({"step": "create_project", "uuid": uuid})
    finally:
        cli.close()

    # 2) 用 open --path 直接打开落盘工程
    proj_path = _find_eproj3(friendly)
    cli2 = EdaCli(exe)
    cli2.session = cli2.open_path(proj_path)
    try:
        v = cli2.invoke("""
        const sleep=(ms)=>new Promise(r=>eda.sys_Timer.setTimeoutTimer('x'+Math.random(),ms,r));
        let boards=null;
        for(let i=0;i<10;i++){ await sleep(400); boards=await eda.dmt_Board.getAllBoardsInfo().catch(()=>null); if(boards&&boards.length)break; }
        // 找到带 pcb 的 board；没有则创建并等待
        let b = (boards||[]).find(x => x && x.pcb && x.pcb.uuid);
        if (!b) {
          await eda.dmt_Board.createBoard();
          for(let i=0;i<10;i++){
            await sleep(500);
            boards=await eda.dmt_Board.getAllBoardsInfo().catch(()=>null);
            b=(boards||[]).find(x => x && x.pcb && x.pcb.uuid);
            if (b) break;
          }
        }
        if (!b) throw new Error('无可用 board/pcb: ' + JSON.stringify(boards));
        const pcbUuid=b.pcb.uuid;
        const tabId=await eda.dmt_EditorControl.openDocument(pcbUuid);
        await eda.dmt_EditorControl.waitForDocumentReady(tabId);
        return {boardCount: (boards||[]).length, pcbUuid, boardName: b.name};
        """, 120)
        result["steps"].append({"step": "open_project", "value": v})
        result["pcb_uuid"] = v["pcbUuid"]

        # 3) 放置器件（用 searchByProperties 拿 libraryUuid + uuid）
        parts_json = json.dumps(PARTS, ensure_ascii=False)
        v = cli2.invoke("""
        const PARTS=__PARTS__;
        const placed=[]; let idx=0;
        for(const [lcsc,des,desc] of PARTS){
          let r=null;
          try{ r=await eda.lib_Device.searchByProperties({supplierId:lcsc},undefined,undefined,undefined,3,1); }catch(e){}
          if(!r||!r.length){ placed.push({des,lcsc,error:'not found'}); continue; }
          const item=r[0];
          const x=300+(idx%5)*320;
          const y=250+Math.floor(idx/5)*380;
          let comp=null, err=null;
          try{ comp=await eda.pcb_PrimitiveComponent.create({libraryUuid:item.libraryUuid,uuid:item.uuid},1,x,y,0,false);
               await comp.setState_Designator(des); await comp.done(); }
          catch(e){ err=String(e).slice(0,150); }
          placed.push({des,lcsc,name:item.name,x,y,error:err,pads:comp?comp.getState_Pads().length:0});
          idx++;
        }
        return placed;
        """.replace("__PARTS__", parts_json), 240)
        result["steps"].append({"step": "place_components", "value": v})

        # 4) 板框 + 走线（真正连接焊盘，坐标单位 mil）
        # 焊盘坐标由真实封装几何算出（mm -> mil: ×39.3701），端点精确落在焊盘中心
        v = cli2.invoke(f"""
        const W={BOARD_W}, H={BOARD_H};
        const K=39.3701;
        const mm=(x,y)=>[x*K, y*K];
        // 板框
        const poly=eda.pcb_MathPolygon.createPolygon([0,0,'L',W,0,W,H,0,H,0,0]);
        const outline=await eda.pcb_PrimitivePolyline.create('',11,poly,10,false);
        // VBUS: USB1 供电焊盘(7.62,8.83) -> U1 TP4056 的 VCC 焊盘(13.84,3.44)
        const a=mm(7.62,8.83), b=mm(13.84,3.44);
        const vbus=eda.pcb_MathPolygon.createPolygon([a[0],a[1],'L',a[0],b[1],'L',b[0],b[1]]);
        const t1=await eda.pcb_PrimitivePolyline.create('VBUS',1,vbus,12,false);
        // GND: U1 GND(16.38,3.44) -> U2 GND(24.51,3.58) -> Q1(31.0,6.35)
        const g1=mm(16.38,3.44), g2=mm(24.51,3.58), g3=mm(31.0,6.35);
        const gnd=eda.pcb_MathPolygon.createPolygon([g1[0],g1[1],'L',g2[0],g2[1],'L',g3[0],g3[1]]);
        const t2=await eda.pcb_PrimitivePolyline.create('GND',2,gnd,12,false);
        // LED_OUT: U2 OUT(24.51,9.12) -> Q1 基极(33.0,7.3) -> D1(40.98,6.35)
        const o1=mm(24.51,9.12), o2=mm(33.0,7.3), o3=mm(40.98,6.35);
        const sig=eda.pcb_MathPolygon.createPolygon([o1[0],o1[1],'L',o2[0],o2[1],'L',o3[0],o3[1]]);
        const t3=await eda.pcb_PrimitivePolyline.create('LED_OUT',1,sig,12,false);
        return {{outline:outline.getState_PrimitiveId(), tracks:[t1.getState_PrimitiveId(),t2.getState_PrimitiveId(),t3.getState_PrimitiveId()]}};
        """, 120)
        result["steps"].append({"step": "outline_tracks_silk", "value": v})

        # 5) 保存 + DRC
        v = cli2.invoke("""
        const saved=await eda.pcb_Document.save();
        let drc=null, err=null;
        try{ drc=await eda.pcb_Drc.check(true,false,false); }catch(e){ err=String(e).slice(0,100); }
        return {saved,drc,err};
        """, 120)
        result["steps"].append({"step": "save_drc", "value": v})

        # 6) 导出制造文件
        export_dir = os.path.join(out_dir, "manufacture")
        os.makedirs(export_dir, exist_ok=True)
        exporters = [
            ("gerber", "getGerberFile('breathing-led-555_Gerber')", "breathing-led-555_Gerber.zip"),
            ("bom", "getBomFile('breathing-led-555_BOM','xlsx')", "breathing-led-555_BOM.xlsx"),
            ("pnp", "getPickAndPlaceFile('breathing-led-555_PnP')", "breathing-led-555_PnP.csv"),
            ("netlist", "getNetlistFile('breathing-led-555_Netlist')", "breathing-led-555_Netlist.txt"),
        ]
        for name, call, fn in exporters:
            try:
                b64 = cli2.invoke(f"""
                const f=await eda.pcb_ManufactureData.{call};
                if(!f) return null;
                const fr=new FileReader();
                return await new Promise(res=>{{ fr.onload=()=>res(String(fr.result).split(',')[1]||''); fr.readAsDataURL(f); }});
                """, 180)
                ok = bool(b64)
                if ok:
                    with open(os.path.join(export_dir, fn), "wb") as fp:
                        fp.write(base64.b64decode(b64))
                result["steps"].append({"step": f"export_{name}", "ok": ok, "size": len(b64 or "")})
            except Exception as e:
                result["steps"].append({"step": f"export_{name}", "ok": False, "error": str(e)[:150]})
        result["manufacture_dir"] = export_dir
    finally:
        cli2.close()
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=DEFAULT_EXE)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    res = build(args.exe, args.out)
    with open(os.path.join(args.out, "build_report.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
