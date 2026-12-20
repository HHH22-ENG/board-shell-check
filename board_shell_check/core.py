# -*- coding: utf-8 -*-
"""
board_shell_check.core
======================
只读几何检查工具：比较两版嘉立创 EDA `.eprj3` 工程（或直接读 `.epcb2`）的
PCB 几何，判断旧外壳开口/定位柱是否仍然适配新一版主板。

设计要点
--------
* **只读**：不改动任何 `.eprj3` 工程文件。
* **可复核**：每个数值都能追溯到 `pcb/*.epcb2` 中的具体记录。
* **不依赖大模型**：纯 Python + 标准库，模型只负责理解问题和选工具。
* **单位**：`.epcb2` 中 PCB 坐标单位为 mil，本模块对外统一用 mm。

`.epcb2` 结构（4.1.x 实测）
---------------------------
文件是逐行记录流，每条记录 `{"type":...}||{...payload...}|`；
`DOCHEAD` 开启新的文档段：SYMBOL / FOOTPRINT / DEVICE / PCB。

* 焊盘几何（PAD）存在 **FOOTPRINT** 段的封装定义里，坐标是相对封装原点的局部坐标；
* **PCB** 段的 `COMPONENT` 给出器件在板上的位置 `(x, y)` 与旋转角 `angle`；
* PCB 段的 `ATTR`（`parentId`=器件 id, `key="Footprint"`）把器件指向 FOOTPRINT 段 uuid；
* PCB 段的 `PAD` 记录只有独立安装孔（`PCB_PrimitivePad` 创建的，layerId=12）；
* PCB 段 `POLY`（layerId=11）是板框。
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

MIL_TO_MM = 0.0254

LAYER_TOP = 1
LAYER_BOTTOM = 2
LAYER_BOARD_OUTLINE = 11
LAYER_MULTI = 12


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------

@dataclass
class Pad:
    id: str
    num: str
    layer: int
    x: float          # mm, 板级绝对坐标
    y: float          # mm
    shape: str        # RECT / ELLIPSE / OVAL / ...
    width: float      # mm
    height: float     # mm
    rotation: float   # 度（绝对朝向）
    hole_type: Optional[str] = None
    hole_w: Optional[float] = None
    hole_h: Optional[float] = None
    component_id: Optional[str] = None
    designator: Optional[str] = None
    local_x: float = 0.0
    local_y: float = 0.0


@dataclass
class Component:
    id: str
    designator: str
    footprint: str
    layer: int
    x: float          # mm
    y: float
    rotation: float
    pads: List[Pad] = field(default_factory=list)
    attrs: Dict[str, str] = field(default_factory=dict)


@dataclass
class Hole:
    id: str
    x: float
    y: float
    hole_type: str
    hole_w: float
    hole_h: float
    pad_w: float
    pad_h: float
    plated: bool


@dataclass
class PcbData:
    source: str
    components: List[Component] = field(default_factory=list)
    holes: List[Hole] = field(default_factory=list)       # 独立安装孔（不属于器件）
    outline: Optional[List[Tuple[float, float]]] = None    # 板框顶点 mm

    def component(self, designator: str) -> Optional[Component]:
        for c in self.components:
            if c.designator == designator:
                return c
        return None

    def all_holes(self) -> List[Hole]:
        return list(self.holes)


# ---------------------------------------------------------------------------
# 解析 epcb2 文本记录流
# ---------------------------------------------------------------------------

class Epcb2Parser:
    """解析嘉立创 EDA 专业版 `.epcb2` 记录流。"""

    def __init__(self, path: str):
        self.path = path
        self.sections: Dict[str, List[Dict[str, Any]]] = {}   # docType -> records
        self.uuids: Dict[str, Dict[str, str]] = {}             # docType -> {uuid: title}

    @staticmethod
    def _split_record(line: str) -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
        line = line.strip()
        if not line or "||" not in line:
            return None
        head_s, body_s = line.split("||", 1)
        body_s = body_s.rstrip("|").strip()
        try:
            head = json.loads(head_s)
            body = json.loads(body_s) if body_s else {}
        except json.JSONDecodeError:
            return None
        return head, body

    def parse(self) -> "Epcb2Parser":
        doc_type = ""
        cur_uuid = ""
        with open(self.path, "r", encoding="utf-8") as f:
            for line in f:
                rec = self._split_record(line)
                if not rec:
                    continue
                head, body = rec
                t = head.get("type")
                if t == "DOCHEAD":
                    doc_type = body.get("docType", "")
                    cur_uuid = body.get("uuid", "")
                    self.sections.setdefault(doc_type, [])
                    self.uuids.setdefault(doc_type, {})
                    continue
                if not doc_type:
                    continue
                if t == "META":
                    self.uuids[doc_type][cur_uuid] = body.get("title", "")
                    # META 也保留：DEVICE 段的 META.attributes.Footprint 是器件->封装的映射
                    self.sections[doc_type].append({"head": head, "body": body, "doc_uuid": cur_uuid})
                    continue
                self.sections[doc_type].append({"head": head, "body": body, "doc_uuid": cur_uuid})
        return self

    @staticmethod
    def _parse_path(path: List[Any]) -> List[Tuple[float, float]]:
        """解析 POLY 的 path 数组，转为板框顶点列表（mm）。

        支持两种写法：
        * 折线：`[x, y, "L", x, y, ...]`
        * 矩形：`["R", x, y, w, h, rot?, radius?]`（本仓库参考工程 4.1.128 实测）
        """
        pts: List[Tuple[float, float]] = []
        i, n = 0, len(path)
        while i < n:
            v = path[i]
            if isinstance(v, str) and v.upper() == "R" and i + 4 < n:
                x, y, w, h = (float(path[i + 1 + k]) for k in range(4))
                rect = [
                    (x * MIL_TO_MM, y * MIL_TO_MM),
                    ((x + w) * MIL_TO_MM, y * MIL_TO_MM),
                    ((x + w) * MIL_TO_MM, (y + h) * MIL_TO_MM),
                    (x * MIL_TO_MM, (y + h) * MIL_TO_MM),
                ]
                # R 后面可能还有圆角/旋转参数，直接跳过到下一个非数值命令
                j = i + 5
                while j < n and isinstance(path[j], (int, float)):
                    j += 1
                if not pts:
                    pts.extend(rect)
                    pts.append(rect[0])
                else:
                    pts.extend(rect)
                i = j
                continue
            if isinstance(v, (int, float)) and i + 1 < n and isinstance(path[i + 1], (int, float)):
                pts.append((float(v) * MIL_TO_MM, float(path[i + 1]) * MIL_TO_MM))
                i += 2
            else:
                i += 1
        return pts

    def _footprints(self) -> Dict[str, Dict[str, Any]]:
        """uuid -> {name, pads:[{id,num,x,y,layer,shape,w,h,rot,hole...}]}"""
        fps: Dict[str, Dict[str, Any]] = {}
        for r in self.sections.get("FOOTPRINT", []):
            head, body = r["head"], r["body"]
            t = head.get("type")
            u = r["doc_uuid"]
            fp = fps.setdefault(u, {"name": self.uuids.get("FOOTPRINT", {}).get(u, ""), "pads": [], "holes": []})
            if t == "ATTR" and body.get("key") == "Footprint" and body.get("value"):
                fp["name"] = body["value"]
            elif t == "PAD":
                dp = body.get("defaultPad", {}) or {}
                hole = body.get("hole")
                fp["pads"].append({
                    "id": head.get("id", ""),
                    "num": str(body.get("num", "")),
                    "x": float(body.get("centerX", 0)),
                    "y": float(body.get("centerY", 0)),
                    "layer": int(body.get("layerId", 1)),
                    "shape": str(dp.get("padType", "RECT")),
                    "w": float(dp.get("width", 0)),
                    "h": float(dp.get("height", 0)),
                    "rot": float(body.get("relativeAngle", body.get("padAngle", 0)) or 0),
                    "hole_type": str(hole.get("holeType", "")) if hole else None,
                    "hole_w": float(hole.get("width", 0)) if hole else None,
                    "hole_h": float(hole.get("height", 0)) if hole else None,
                })
        return fps

    def to_pcb_data(self) -> PcbData:
        data = PcbData(source=self.path)
        pcb_recs = self.sections.get("PCB", [])
        footprints = self._footprints()
        device_fp: Dict[str, str] = {}
        device_name: Dict[str, str] = {}

        # DEVICE 段：uuid -> 名称；META.attributes.Footprint 指向 FOOTPRINT 段 uuid
        for r in self.sections.get("DEVICE", []):
            body = r["body"]
            u = r["doc_uuid"]
            if body.get("key") == "Footprint" and body.get("value"):
                device_fp[u] = body["value"]
            elif r["head"].get("type") == "META":
                device_name[u] = body.get("title", "")
                attrs = body.get("attributes") or {}
                fp_u = attrs.get("Footprint", "")
                if fp_u:
                    device_fp[u] = fp_u

        comps: Dict[str, Component] = {}
        comp_fp_uuid: Dict[str, str] = {}
        comp_des: Dict[str, str] = {}

        for r in pcb_recs:
            head, body = r["head"], r["body"]
            t = head.get("type")
            if t == "COMPONENT":
                cid = head.get("id", "")
                x = float(body.get("x", 0)) * MIL_TO_MM
                y = float(body.get("y", 0)) * MIL_TO_MM
                attrs = body.get("attrs", {}) or {}
                dev_uuid = ""
                fp_name = ""
                dev_name = attrs.get("DeviceName", "")
                if dev_name:
                    try:
                        j = json.loads(dev_name)
                        dev_uuid = j.get("uuid", "")
                        fp_name = j.get("name", "")
                    except Exception:
                        fp_name = dev_name
                c = Component(
                    id=cid, designator="", footprint=fp_name,
                    layer=int(body.get("layerId", 1)),
                    x=x, y=y, rotation=float(body.get("angle", 0)),
                    attrs=attrs,
                )
                c._dev_uuid = dev_uuid  # type: ignore[attr-defined]
                comps[cid] = c
            elif t == "ATTR":
                pid = body.get("parentId", "")
                key = body.get("key", "")
                val = body.get("value", "")
                if not pid:
                    continue
                if key == "Designator":
                    comp_des[pid] = val
                elif key == "Footprint":
                    comp_fp_uuid[pid] = val

        # 如果 COMPONENT 没直接给出 footprint uuid，尝试从 DEVICE 段查
        for cid, c in comps.items():
            dev_uuid = getattr(c, "_dev_uuid", "")
            fp_u = comp_fp_uuid.get(cid) or device_fp.get(dev_uuid, "")
            fp = footprints.get(fp_u)
            if fp is None and c.footprint:
                # 退路：按名称匹配第一个同名封装
                for f in footprints.values():
                    if f["name"] == c.footprint:
                        fp = f
                        break
            c.designator = comp_des.get(cid, "")
            if fp:
                c.footprint = fp["name"] or c.footprint
                # 局部坐标 -> 板级坐标：p = comp.pos + R(angle) * local
                for p in fp["pads"]:
                    lx, ly = p["x"], p["y"]
                    dx, dy = _rotate(lx, ly, c.rotation)
                    pad = Pad(
                        id=cid + p["id"], num=p["num"], layer=p["layer"],
                        x=c.x + dx * MIL_TO_MM, y=c.y + dy * MIL_TO_MM,
                        shape=p["shape"],
                        width=p["w"] * MIL_TO_MM, height=p["h"] * MIL_TO_MM,
                        rotation=(c.rotation + p["rot"]) % 360,
                        hole_type=p["hole_type"],
                        hole_w=p["hole_w"] * MIL_TO_MM if p["hole_w"] is not None else None,
                        hole_h=p["hole_h"] * MIL_TO_MM if p["hole_h"] is not None else None,
                        component_id=cid, designator=c.designator,
                        local_x=lx, local_y=ly,
                    )
                    c.pads.append(pad)
            data.components.append(c)

        # 独立安装孔（PCB 段的 PAD 记录）
        for r in pcb_recs:
            head, body = r["head"], r["body"]
            if head.get("type") != "PAD":
                continue
            layer = int(body.get("layerId", 1))
            hole = body.get("hole")
            if layer != LAYER_MULTI or not hole:
                continue
            dp = body.get("defaultPad", {}) or {}
            data.holes.append(Hole(
                id=head.get("id", ""),
                x=float(body.get("centerX", 0)) * MIL_TO_MM,
                y=float(body.get("centerY", 0)) * MIL_TO_MM,
                hole_type=str(hole.get("holeType", "")),
                hole_w=float(hole.get("width", 0)) * MIL_TO_MM,
                hole_h=float(hole.get("height", 0)) * MIL_TO_MM,
                pad_w=float(dp.get("width", 0)) * MIL_TO_MM,
                pad_h=float(dp.get("height", 0)) * MIL_TO_MM,
                plated=bool(body.get("plated", True)),
            ))

        # 板框
        for r in pcb_recs:
            head, body = r["head"], r["body"]
            if head.get("type") != "POLY":
                continue
            if int(body.get("layerId", -1)) != LAYER_BOARD_OUTLINE:
                continue
            pts = self._parse_path(body.get("path", []))
            if len(pts) >= 3:
                data.outline = pts
                break

        return data


# ---------------------------------------------------------------------------
# 工程定位与加载
# ---------------------------------------------------------------------------

def find_epcb2_files(project_dir: str) -> List[str]:
    """返回工程目录下所有 `.epcb2` 文件（排除只有 header 的空壳）。"""
    out = []
    for root, _dirs, files in os.walk(project_dir):
        for fn in files:
            if fn.lower().endswith(".epcb2"):
                p = os.path.join(root, fn)
                if os.path.getsize(p) > 1000:
                    out.append(p)
    out.sort(key=lambda p: os.path.getsize(p), reverse=True)
    return out


def load_pcb(project_dir: str) -> PcbData:
    """加载工程中最大的 `.epcb2`（即含实际 PCB 几何的文档）。"""
    files = find_epcb2_files(project_dir)
    if not files:
        raise FileNotFoundError(f"未在工程目录找到有效的 .epcb2：{project_dir}")
    parser = Epcb2Parser(files[0]).parse()
    data = parser.to_pcb_data()
    if not data.components and not data.holes:
        raise ValueError(f"{files[0]} 中没有可识别的 PCB 器件或安装孔")
    return data


# ---------------------------------------------------------------------------
# 几何计算
# ---------------------------------------------------------------------------

def _rotate(dx: float, dy: float, deg: float) -> Tuple[float, float]:
    """绕原点逆时针旋转（PCB 坐标 Y 轴向上，与 EDA 角度一致）。"""
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return dx * c - dy * s, dx * s + dy * c


def interface_bbox(comp: Component) -> Optional[Dict[str, float]]:
    """计算器件所有焊盘在板级坐标下的轴对齐包围盒（mm）。"""
    if not comp.pads:
        return None
    xs, ys = [], []
    for p in comp.pads:
        hx = abs(p.width / 2 * math.cos(math.radians(p.rotation))) + abs(p.height / 2 * math.sin(math.radians(p.rotation)))
        hy = abs(p.width / 2 * math.sin(math.radians(p.rotation))) + abs(p.height / 2 * math.cos(math.radians(p.rotation)))
        xs.extend([p.x - hx, p.x + hx])
        ys.extend([p.y - hy, p.y + hy])
    return {"xmin": min(xs), "xmax": max(xs), "ymin": min(ys), "ymax": max(ys)}


def opening_clearances(comp_bbox: Dict[str, float], opening: Dict[str, float]) -> Dict[str, float]:
    """开口矩形（壳体）相对器件包围盒四边的余量，正=有余量，负=干涉。"""
    return {
        "left": comp_bbox["xmin"] - opening["xmin"],
        "right": opening["xmax"] - comp_bbox["xmax"],
        "bottom": comp_bbox["ymin"] - opening["ymin"],
        "top": opening["ymax"] - comp_bbox["ymax"],
    }


def nearest_hole(pcb: PcbData, target: Tuple[float, float]) -> Optional[Hole]:
    best = None
    best_d = float("inf")
    for h in pcb.holes:
        d = math.hypot(h.x - target[0], h.y - target[1])
        if d < best_d:
            best_d, best = d, h
    return best


def missing_fields(shell: Dict[str, Any]) -> List[str]:
    """列出壳体约束中缺失、需要向用户追问的字段。"""
    missing: List[str] = []
    if not shell.get("interface"):
        missing.append("interface（需要检查的接口位号，例如 USB1）")
    opening = shell.get("opening")
    if not opening:
        missing.append("opening（旧壳开口矩形 xmin/xmax/ymin/ymax，单位 mm）")
    else:
        for k in ("xmin", "xmax", "ymin", "ymax"):
            if opening.get(k) is None:
                missing.append(f"opening.{k}（旧壳开口边界，单位 mm）")
    for i, post in enumerate(shell.get("posts") or []):
        if post.get("x") is None or post.get("y") is None:
            missing.append(f"posts[{i}].x / posts[{i}].y（定位柱中心，单位 mm）")
    return missing


def check_shell(old: PcbData, new: PcbData, shell: Dict[str, Any]) -> Dict[str, Any]:
    """执行板壳配合检查。返回结构化结果。

    缺少壳体约束时不会猜测数值：对应项标记 NEEDS_INFO，并在
    `missing` 中列出需要向用户追问的字段；已能确定的部分照常计算。
    """
    results: Dict[str, Any] = {
        "interface": shell.get("interface"),
        "opening": shell.get("opening"),
        "clearance_min": shell.get("clearance_min", 0.0),
        "missing": missing_fields(shell),
        "checks": [],
        "overall": "PASS",
    }

    # ---- 接口与开口 ----
    iface = shell.get("interface")
    opening = shell.get("opening")
    if iface and not opening:
        results["checks"].append({
            "kind": "interface", "pcb": "both", "designator": iface,
            "status": "NEEDS_INFO",
            "message": "缺少旧壳开口尺寸，补齐 opening 后重新计算",
        })
        results["overall"] = "NEEDS_INFO"
    elif iface and opening:
        for label, pcb in (("old", old), ("new", new)):
            comp = pcb.component(iface)
            if comp is None:
                results["checks"].append({
                    "kind": "interface", "pcb": label, "designator": iface,
                    "status": "MISSING", "message": f"{label} 版工程中未找到器件 {iface}",
                })
                results["overall"] = "FAIL"
                continue
            bbox = interface_bbox(comp)
            if bbox is None:
                results["checks"].append({
                    "kind": "interface", "pcb": label, "designator": iface,
                    "status": "NO_PADS", "message": f"{iface} 没有焊盘几何，无法计算",
                })
                results["overall"] = "FAIL"
                continue
            clr = opening_clearances(bbox, opening)
            min_side = min(clr, key=clr.get)
            status = "PASS" if clr[min_side] >= shell.get("clearance_min", 0.0) else "FAIL"
            if status == "FAIL":
                results["overall"] = "FAIL"
            results["checks"].append({
                "kind": "interface", "pcb": label, "designator": iface,
                "status": status,
                "bbox": {k: round(v, 3) for k, v in bbox.items()},
                "clearance": {k: round(v, 3) for k, v in clr.items()},
                "min_clearance": round(clr[min_side], 3),
                "min_side": min_side,
            })

    # ---- 定位柱与安装孔 ----
    for i, post in enumerate(shell.get("posts") or []):
        px, py = float(post["x"]), float(post["y"])
        entry: Dict[str, Any] = {"kind": "post", "index": i, "post": [px, py]}
        for label, pcb in (("old", old), ("new", new)):
            h = nearest_hole(pcb, (px, py))
            if h is None:
                entry[label] = {"status": "MISSING", "message": "无安装孔"}
                results["overall"] = "FAIL"
                continue
            dx, dy = h.x - px, h.y - py
            dist = math.hypot(dx, dy)
            hole_r = max(h.hole_w, h.hole_h) / 2.0
            post_r = float(post.get("radius", 0.0))
            min_gap = hole_r - post_r - dist
            entry[label] = {
                "hole_id": h.id,
                "hole_center": [round(h.x, 3), round(h.y, 3)],
                "hole_d": [round(h.hole_w, 3), round(h.hole_h, 3)],
                "dx": round(dx, 3), "dy": round(dy, 3),
                "offset": round(dist, 3),
                "min_gap": round(min_gap, 3),
                "status": "PASS" if dist <= float(post.get("tol", 0.25)) else "FAIL",
            }
            if entry[label]["status"] == "FAIL":
                results["overall"] = "FAIL"
        results["checks"].append(entry)

    return results


# ---------------------------------------------------------------------------
# 报告
# ---------------------------------------------------------------------------

def render_report(result: Dict[str, Any]) -> str:
    lines = ["# 板壳配合检查报告", ""]
    lines.append(f"- 接口位号：`{result.get('interface')}`")
    op = result.get("opening") or {}
    if op:
        lines.append(f"- 旧壳开口：X[{op['xmin']}, {op['xmax']}] Y[{op['ymin']}, {op['ymax']}] mm")
    lines.append(f"- 最小余量要求：{result.get('clearance_min')} mm")
    lines.append(f"- 总体结论：**{result.get('overall')}**")
    missing = result.get("missing") or []
    if missing:
        lines.append("")
        lines.append("## 待补充信息")
        for m in missing:
            lines.append(f"- {m}")
    lines.append("")
    lines.append("| 类型 | 对象 | 版本 | 结论 | 关键数值 |")
    lines.append("|---|---|---|---|---|")
    for c in result.get("checks", []):
        if c["kind"] == "interface":
            key = (f"min_clearance={c.get('min_clearance')} ({c.get('min_side')})"
                   if "min_clearance" in c else c.get("message", ""))
            lines.append(f"| 接口-开口 | {c.get('designator')} | {c.get('pcb')} | {c.get('status')} | {key} |")
        else:
            for label in ("old", "new"):
                e = c.get(label)
                if not e:
                    continue
                lines.append(
                    f"| 定位柱-安装孔 | #{c['index']} @ {c['post']} | {label} | {e.get('status')} | "
                    f"offset={e.get('offset')} mm, min_gap={e.get('min_gap')} mm |"
                )
    lines.append("")
    return "\n".join(lines)


def result_to_json(result: Dict[str, Any]) -> str:
    return json.dumps(result, ensure_ascii=False, indent=2)


__all__ = [
    "Epcb2Parser", "PcbData", "Component", "Pad", "Hole",
    "load_pcb", "find_epcb2_files", "missing_fields", "check_shell",
    "interface_bbox", "opening_clearances", "nearest_hole",
    "render_report", "result_to_json",
]
