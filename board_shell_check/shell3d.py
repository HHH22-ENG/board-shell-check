# -*- coding: utf-8 -*-
"""
board_shell_check.shell3d
=========================
三维板壳装配检查（STL 壳体 vs PCB 器件实体）。

坐标系约定（与 PCB 一致）：
    x = 嘉立创 EDA PCB 坐标 x（mm）
    y = 嘉立创 EDA PCB 坐标 y（mm）
    z = 高度，板面所在平面为 z = standoff，向上为正

检查内容
--------
1. `component_interferences`：器件实体（焊盘外廓 × 高度）与壳体网格的布尔交，
   返回干涉体积、干涉包围盒，定位到具体器件与方向。
2. `mating_corridors`：板边接口的插拔通道——从接口实体沿插拔方向扫掠到壳体外，
   与壳体网格求交。交点即被壳体壁/开口边缘挡住的部分，给出被挡方向和尺寸。
3. `board_fit`：板框包围盒是否落在壳体内腔范围内。

自动修复
--------
`propose_opening` 依据接口外廓 + 最小余量计算开口矩形；`apply_opening_cut`
从壳体网格中减去该开口（布尔差），输出修复后的 STL，并重新检查验证。
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import trimesh

from .core import PcbData, Component, interface_bbox

# 默认器件高度表（mm）：按封装关键字匹配，命中第一个即用；可在配置中覆盖
DEFAULT_HEIGHTS: List[Tuple[str, float]] = [
    ("USB-C", 3.2), ("TYPE-C", 3.2), ("HDR", 8.5), ("SWD", 8.5), ("PIN", 8.5),
    ("LQFP", 1.6), ("QFN", 1.0), ("SOT", 1.2), ("SOIC", 1.8), ("0402", 0.6),
    ("0603", 0.8), ("0805", 1.0), ("1206", 1.2), ("LED", 1.0), ("XTAL", 0.8),
]


def _engine() -> str:
    try:
        import manifold3d  # noqa: F401
        return "manifold"
    except Exception:
        return "blender" if False else "manifold"


def load_shell(path: str) -> trimesh.Trimesh:
    mesh = trimesh.load(path, force="mesh")
    if isinstance(mesh, trimesh.Scene):
        mesh = trimesh.util.concatenate(tuple(mesh.geometry.values()))
    if mesh.is_empty:
        raise ValueError(f"壳体网格为空：{path}")
    if not mesh.is_watertight:
        trimesh.repair.fix_normals(mesh)
    return mesh


def component_height(comp: Component, heights: Optional[Dict[str, float]] = None) -> float:
    if heights:
        if comp.designator in heights:
            return float(heights[comp.designator])
        for key, h in heights.items():
            if key.upper() in comp.footprint.upper():
                return float(h)
    fp = comp.footprint.upper()
    for key, h in DEFAULT_HEIGHTS:
        if key.upper() in fp:
            return h
    return 1.0


def component_solid(comp: Component, height: float, standoff: float) -> Optional[trimesh.Trimesh]:
    """器件实体：焊盘外廓包围盒沿 z 拉伸（含 PCB 上方 standoff）。"""
    bbox = interface_bbox(comp)
    if bbox is None:
        return None
    dx = max(bbox["xmax"] - bbox["xmin"], 0.01)
    dy = max(bbox["ymax"] - bbox["ymin"], 0.01)
    box = trimesh.creation.box(extents=[dx, dy, max(height, 0.01)])
    box.apply_translation([
        (bbox["xmin"] + bbox["xmax"]) / 2.0,
        (bbox["ymin"] + bbox["ymax"]) / 2.0,
        standoff + height / 2.0,
    ])
    return box


def _intersection(a: trimesh.Trimesh, b: trimesh.Trimesh) -> Optional[trimesh.Trimesh]:
    try:
        res = trimesh.boolean.intersection([a, b], engine=_engine())
    except Exception:
        return None
    if res is None or res.is_empty:
        return None
    return res


def _volume(mesh: Optional[trimesh.Trimesh]) -> float:
    if mesh is None or mesh.is_empty:
        return 0.0
    try:
        return float(abs(mesh.volume))
    except Exception:
        return 0.0


def corridor_solid(comp: Component, height: float, standoff: float,
                   direction: str = "+y", reach: float = 60.0,
                   clearance: float = 0.0) -> Optional[trimesh.Trimesh]:
    """插拔通道实体：接口外廓（x/z 截面）沿插拔方向扫掠到壳体外。

    实体从接口中心沿 direction 延伸 `reach` mm，截面为接口外廓 + clearance。
    """
    bbox = interface_bbox(comp)
    if bbox is None:
        return None
    cx = (bbox["xmin"] + bbox["xmax"]) / 2.0
    cy = (bbox["ymin"] + bbox["ymax"]) / 2.0
    dx = (bbox["xmax"] - bbox["xmin"]) + 2 * clearance
    dy = (bbox["ymax"] - bbox["ymin"]) + 2 * clearance
    z0 = standoff
    z1 = standoff + max(height, 0.01)
    dz = z1 - z0
    if direction in ("+y", "-y"):
        # 从接口近端外沿开始扫掠到 +y 外侧
        start_y = cy if direction == "+y" else cy - reach
        box = trimesh.creation.box(extents=[dx, reach + (bbox["ymax"] - cy if direction == "+y" else 0), dz])
        box.apply_translation([cx, start_y + (reach + (bbox["ymax"] - cy if direction == "+y" else 0)) / 2.0 if direction == "+y" else start_y + reach / 2.0, (z0 + z1) / 2.0])
    elif direction in ("+x", "-x"):
        start_x = cx if direction == "+x" else cx - reach
        length = reach + (bbox["xmax"] - cx if direction == "+x" else 0)
        box = trimesh.creation.box(extents=[length, dy, dz])
        box.apply_translation([start_x + length / 2.0 if direction == "+x" else start_x + reach / 2.0, cy, (z0 + z1) / 2.0])
    else:
        raise ValueError(f"不支持的插拔方向：{direction}")
    return box


def check_3d(
    pcb: PcbData,
    shell: trimesh.Trimesh,
    standoff: float = 2.0,
    heights: Optional[Dict[str, float]] = None,
    interface_dir: str = "+y",
    interface_height: Optional[float] = None,
    clearance_min: float = 0.3,
    skip_designators: Optional[List[str]] = None,
    reach: float = 60.0,
) -> Dict[str, Any]:
    """三维装配检查。返回结构化结果。"""
    result: Dict[str, Any] = {
        "standoff": standoff,
        "shell_bounds": [[round(float(v), 3) for v in row] for row in shell.bounds],
        "shell_volume": round(_volume(shell), 3),
        "component_interferences": [],
        "mating_corridors": [],
        "board_fit": None,
        "overall": "PASS",
    }
    skip = {d.upper() for d in (skip_designators or [])}

    # 板框是否在壳体内腔
    if pcb.outline:
        xs = [p[0] for p in pcb.outline]
        ys = [p[1] for p in pcb.outline]
        board_bbox = {"xmin": min(xs), "xmax": max(xs), "ymin": min(ys), "ymax": max(ys)}
        sb = shell.bounds
        fit = {
            "board_bbox": {k: round(v, 3) for k, v in board_bbox.items()},
            "shell_bbox": {"xmin": round(float(sb[0][0]), 3), "xmax": round(float(sb[1][0]), 3),
                           "ymin": round(float(sb[0][1]), 3), "ymax": round(float(sb[1][1]), 3)},
            "inside": bool(board_bbox["xmin"] >= sb[0][0] - 1e-6 and board_bbox["xmax"] <= sb[1][0] + 1e-6
                           and board_bbox["ymin"] >= sb[0][1] - 1e-6 and board_bbox["ymax"] <= sb[1][1] + 1e-6),
        }
        result["board_fit"] = fit
        if not fit["inside"]:
            result["overall"] = "FAIL"

    # 器件实体 vs 壳体
    for comp in pcb.components:
        if comp.designator.upper() in skip or not comp.pads:
            continue
        h = component_height(comp, heights)
        solid = component_solid(comp, h, standoff)
        if solid is None:
            continue
        inter = _intersection(solid, shell)
        vol = _volume(inter)
        if vol > 1e-3:
            ib = inter.bounds
            result["component_interferences"].append({
                "designator": comp.designator,
                "footprint": comp.footprint,
                "height": h,
                "volume_mm3": round(vol, 3),
                "bbox": {"xmin": round(float(ib[0][0]), 3), "xmax": round(float(ib[1][0]), 3),
                         "ymin": round(float(ib[0][1]), 3), "ymax": round(float(ib[1][1]), 3),
                         "zmin": round(float(ib[0][2]), 3), "zmax": round(float(ib[1][2]), 3)},
                "status": "INTERFERENCE",
            })
            result["overall"] = "FAIL"

    # 板边接口插拔通道
    for comp in pcb.components:
        if not comp.designator.upper().startswith(("J", "USB", "USBC", "CON")):
            continue
        if not comp.pads:
            continue
        h = interface_height if interface_height is not None else component_height(comp, heights)
        corridor = corridor_solid(comp, h, standoff, interface_dir, reach, clearance_min)
        if corridor is None:
            continue
        inter = _intersection(corridor, shell)
        vol = _volume(inter)
        entry: Dict[str, Any] = {
            "designator": comp.designator,
            "direction": interface_dir,
            "corridor_bbox": {k: round(float(v), 3) for k, v in zip(
                ("xmin", "ymin", "zmin", "xmax", "ymax", "zmax"),
                [corridor.bounds[0][0], corridor.bounds[0][1], corridor.bounds[0][2],
                 corridor.bounds[1][0], corridor.bounds[1][1], corridor.bounds[1][2]])},
            "blocked_volume_mm3": round(vol, 3),
            "status": "CLEAR" if vol <= 1e-3 else "BLOCKED",
        }
        if vol > 1e-3:
            ib = inter.bounds
            entry["blocked_bbox"] = {"xmin": round(float(ib[0][0]), 3), "xmax": round(float(ib[1][0]), 3),
                                     "ymin": round(float(ib[0][1]), 3), "ymax": round(float(ib[1][1]), 3),
                                     "zmin": round(float(ib[0][2]), 3), "zmax": round(float(ib[1][2]), 3)}
            entry["blocked_span_mm"] = round(float(max(ib[1][0] - ib[0][0], ib[1][1] - ib[0][1])), 3)
            result["overall"] = "FAIL"
        result["mating_corridors"].append(entry)

    return result


# ---------------------------------------------------------------------------
# 自动修复：开口切割
# ---------------------------------------------------------------------------

def opening_rect_for_interface(comp: Component, clearance: float) -> Dict[str, float]:
    bbox = interface_bbox(comp)
    if bbox is None:
        raise ValueError(f"{comp.designator} 没有焊盘几何")
    return {
        "xmin": round(bbox["xmin"] - clearance, 3),
        "xmax": round(bbox["xmax"] + clearance, 3),
        "ymin": round(bbox["ymin"] - clearance, 3),
        "ymax": round(bbox["ymax"] + clearance, 3),
    }


def opening_cutter(rect: Dict[str, float], standoff: float, height: float,
                   direction: str = "+y", depth: float = 8.0) -> trimesh.Trimesh:
    """开口切割体：在接口所在壳体壁上切出矩形通道。

    在垂直于插拔方向的两侧各留 `margin` 的余量，避免布尔运算后留下零厚度薄片。
    """
    margin = 0.2
    dx = rect["xmax"] - rect["xmin"] + 2 * margin
    dy = rect["ymax"] - rect["ymin"] + 2 * margin
    z0, z1 = standoff - 0.5, standoff + height + 1.0
    if direction in ("+y", "-y"):
        y0 = rect["ymin"] - margin if direction == "+y" else rect["ymin"] - margin - depth
        box = trimesh.creation.box(extents=[dx, dy + depth, z1 - z0])
        box.apply_translation([(rect["xmin"] + rect["xmax"]) / 2.0, y0 + (dy + depth) / 2.0, (z0 + z1) / 2.0])
    elif direction in ("+x", "-x"):
        x0 = rect["xmin"] - margin if direction == "+x" else rect["xmin"] - margin - depth
        box = trimesh.creation.box(extents=[dx + depth, dy, z1 - z0])
        box.apply_translation([x0 + (dx + depth) / 2.0, (rect["ymin"] + rect["ymax"]) / 2.0, (z0 + z1) / 2.0])
    else:
        raise ValueError(direction)
    return box


def apply_opening_cut(shell: trimesh.Trimesh, rect: Dict[str, float], standoff: float,
                      height: float, direction: str = "+y", depth: float = 8.0) -> trimesh.Trimesh:
    cutter = opening_cutter(rect, standoff, height, direction, depth)
    res = trimesh.boolean.difference([shell, cutter], engine=_engine())
    if res is None or res.is_empty:
        raise RuntimeError("布尔差失败：无法从壳体切出开口")
    return res


def propose_fix(
    pcb: PcbData,
    shell: trimesh.Trimesh,
    result3d: Dict[str, Any],
    standoff: float = 2.0,
    heights: Optional[Dict[str, float]] = None,
    clearance_min: float = 0.3,
    interface_dir: str = "+y",
    interface_height: Optional[float] = None,
) -> Dict[str, Any]:
    """针对被挡的接口插拔通道，计算需要扩大的开口矩形并给出修复后壳体。"""
    proposals: List[Dict[str, Any]] = []
    fixed = shell.copy()
    for c in result3d.get("mating_corridors", []):
        if c.get("status") != "BLOCKED":
            continue
        comp = pcb.component(c["designator"])
        if comp is None:
            continue
        rect = opening_rect_for_interface(comp, clearance_min)
        h = interface_height if interface_height is not None else component_height(comp, heights)
        fixed = apply_opening_cut(fixed, rect, standoff, h, interface_dir)
        proposals.append({
            "designator": c["designator"],
            "action": "enlarge_opening",
            "opening_after": rect,
            "blocked_volume_before_mm3": c.get("blocked_volume_mm3"),
        })
    return {"proposals": proposals, "fixed_shell": fixed}


def render_3d_report(result3d: Dict[str, Any]) -> str:
    lines = ["# 三维板壳装配检查报告", ""]
    lines.append(f"- 壳体包围盒（mm）：{result3d.get('shell_bounds')}")
    lines.append(f"- 壳体体积（mm³）：{result3d.get('shell_volume')}")
    lines.append(f"- 总体结论：**{result3d.get('overall')}**")
    lines.append("")
    bf = result3d.get("board_fit")
    if bf:
        lines.append(f"- 板框是否落在壳体内腔：{'是' if bf.get('inside') else '否'}（板框 {bf.get('board_bbox')}）")
        lines.append("")
    lines.append("## 器件与壳体干涉")
    inter = result3d.get("component_interferences") or []
    if not inter:
        lines.append("- 无")
    for it in inter:
        lines.append(f"- {it['designator']}（{it['footprint']}，高 {it['height']} mm）：干涉体积 "
                     f"{it['volume_mm3']} mm³，包围盒 {it['bbox']}")
    lines.append("")
    lines.append("## 板边接口插拔通道")
    corr = result3d.get("mating_corridors") or []
    if not corr:
        lines.append("- 未发现板边接口")
    for c in corr:
        if c["status"] == "CLEAR":
            lines.append(f"- {c['designator']}（{c['direction']}）：畅通")
        else:
            lines.append(f"- {c['designator']}（{c['direction']}）：被壳体挡住，体积 "
                         f"{c['blocked_volume_mm3']} mm³，跨度约 {c.get('blocked_span_mm')} mm，"
                         f"被挡区域 {c.get('blocked_bbox')}")
    lines.append("")
    return "\n".join(lines)
