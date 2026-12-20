# -*- coding: utf-8 -*-
"""
board_shell_check.viz
=====================
把检查结果渲染为 PNG 报告图（2D 俯视 + 3D 装配视图），供 README/演示视频/评审查看。

使用 matplotlib Agg 后端，无需显示环境。
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle, Circle
import numpy as np

from .core import PcbData, interface_bbox


def _font():
    for p in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf"):
        if os.path.exists(p):
            return matplotlib.font_manager.FontProperties(fname=p)
    return None


def plot_plan(pcb: PcbData, shell: Optional[Dict[str, Any]] = None,
              result: Optional[Dict[str, Any]] = None, title: str = "PCB 俯视图",
              out: Optional[str] = None):
    fp = _font()
    fig, ax = plt.subplots(figsize=(11, 6), dpi=140)
    # 板框
    if pcb.outline:
        xs = [p[0] for p in pcb.outline] + [pcb.outline[0][0]]
        ys = [p[1] for p in pcb.outline] + [pcb.outline[0][1]]
        ax.fill(xs, ys, color="#1b5e20", alpha=0.12, zorder=1)
        ax.plot(xs, ys, color="#1b5e20", lw=1.6, zorder=2, label="板框")
    # 器件外廓
    for c in pcb.components:
        bbox = interface_bbox(c)
        if not bbox:
            continue
        ax.add_patch(Rectangle((bbox["xmin"], bbox["ymin"]),
                               bbox["xmax"] - bbox["xmin"], bbox["ymax"] - bbox["ymin"],
                               fill=False, ec="#1565c0", lw=0.8, alpha=0.7, zorder=3))
        if c.designator:
            ax.text((bbox["xmin"] + bbox["xmax"]) / 2, (bbox["ymin"] + bbox["ymax"]) / 2,
                    c.designator, fontsize=6, ha="center", va="center", color="#0d47a1", zorder=4)
    # 旧壳开口
    if shell and shell.get("opening"):
        op = shell["opening"]
        ax.add_patch(Rectangle((op["xmin"], op["ymin"]), op["xmax"] - op["xmin"], op["ymax"] - op["ymin"],
                               fill=False, ec="#e65100", lw=2.0, ls="--", zorder=5, label="旧壳开口"))
    # 定位柱
    if shell:
        for p in shell.get("posts") or []:
            ax.add_patch(Circle((p["x"], p["y"]), p.get("radius", 1.2), fill=False, ec="#6a1b9a",
                                lw=1.4, ls=":", zorder=6))
    # 安装孔
    for h in pcb.holes:
        ax.add_patch(Circle((h.x, h.y), max(h.hole_w, h.hole_h) / 2, fill=False, ec="#4a148c", lw=1.0, zorder=7))
    # 检查结果标注
    if result:
        for chk in result.get("checks", []):
            if chk.get("kind") == "interface" and chk.get("bbox"):
                b = chk["bbox"]
                ok = chk.get("status") == "PASS"
                col = "#2e7d32" if ok else "#c62828"
                ax.add_patch(Rectangle((b["xmin"], b["ymin"]), b["xmax"] - b["xmin"], b["ymax"] - b["ymin"],
                                       fill=False, ec=col, lw=2.2, zorder=8))
                ax.text(b["xmin"], b["ymax"] + 0.6, f"{chk['designator']} {chk['pcb']} {chk['status']} "
                        f"min={chk.get('min_clearance')}", fontsize=7, color=col, zorder=9)
    ax.set_aspect("equal")
    ax.set_xlabel("X (mm)", fontproperties=fp)
    ax.set_ylabel("Y (mm)", fontproperties=fp)
    ax.set_title(title, fontproperties=fp, fontsize=13)
    ax.grid(True, ls=":", alpha=0.35)
    ax.legend(loc="upper right", prop=fp, fontsize=8)
    fig.tight_layout()
    if out:
        fig.savefig(out, bbox_inches="tight")
    return fig


def plot_3d(mesh_path: Optional[str], pcb: PcbData, result3d: Dict[str, Any],
            title: str = "三维板壳装配检查", out: Optional[str] = None):
    """3D 视图：壳体网格半透明 + 器件实体 + 被挡通道标红。"""
    fp = _font()
    fig = plt.figure(figsize=(10, 7), dpi=140)
    ax = fig.add_subplot(111, projection="3d")
    if mesh_path and os.path.exists(mesh_path):
        import trimesh
        mesh = trimesh.load(mesh_path, force="mesh")
        v = np.asarray(mesh.vertices)
        f = np.asarray(mesh.faces)
        # 采样顶点以控制绘图量
        step = max(1, len(f) // 4000)
        f = f[::step]
        ax.plot_trisurf(v[:, 0], v[:, 1], v[:, 2], triangles=f, color="#90caf9", alpha=0.35,
                        linewidth=0, antialiased=True)
    # 器件实体（焊盘外廓 × 高度）
    from .shell3d import component_height, component_solid
    standoff = result3d.get("standoff", 2.0)
    for c in pcb.components:
        if not c.pads:
            continue
        h = component_height(c)
        solid = component_solid(c, h, standoff)
        if solid is None:
            continue
        bb = solid.bounds
        ax.bar3d(bb[0][0], bb[0][1], bb[0][2],
                 bb[1][0] - bb[0][0], bb[1][1] - bb[0][1], bb[1][2] - bb[0][2],
                 color="#1565c0", alpha=0.55, shade=True)
    # 被挡区域
    for c in result3d.get("mating_corridors", []):
        if c.get("status") == "BLOCKED" and c.get("blocked_bbox"):
            bb = c["blocked_bbox"]
            ax.bar3d(bb["xmin"], bb["ymin"], bb["zmin"],
                     bb["xmax"] - bb["xmin"], bb["ymax"] - bb["ymin"], bb["zmax"] - bb["zmin"],
                     color="#c62828", alpha=0.8, shade=True)
    ax.set_xlabel("X (mm)", fontproperties=fp)
    ax.set_ylabel("Y (mm)", fontproperties=fp)
    ax.set_zlabel("Z (mm)", fontproperties=fp)
    ax.set_title(title, fontproperties=fp, fontsize=13)
    fig.tight_layout()
    if out:
        fig.savefig(out, bbox_inches="tight")
    return fig
