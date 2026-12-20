# -*- coding: utf-8 -*-
"""
生成可复现的三维样例：V5.5 主板的旧外壳 STL（带 USB-C 开口与四个定位柱）。

用 trimesh 参数化建模：
- 外壳尺寸：比 96.52 × 49.53 mm 的板大一圈，内腔留 1.5 mm 间隙；
- 壁厚 2.5 mm，底板厚 2.5 mm，顶部敞开；
- 四个定位柱（内径匹配 M3 安装孔 3.2 mm，柱径 3.0 mm，高 4.0 mm）；
- 后侧壁（+Y 方向）开 USB-C 开口：X[42.5, 54.0]，Z 从板面 standoff 到接口顶；
- standoff = 2.0 mm。

运行：python tools/make_shell_fixture.py
"""

from __future__ import annotations

import os
import sys

import trimesh
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

BOARD_W, BOARD_H = 96.52, 49.53
MARGIN = 1.5
WALL = 2.5
FLOOR = 2.5
STANDOFF = 2.0
HEIGHT = 14.0
POST_R = 1.5
POST_H = 4.0

# 旧壳 USB-C 开口（与 fixtures/shell_constraints.json 一致）
OPENING = {"xmin": 42.5, "xmax": 54.0, "ymin": 42.2, "ymax": 48.8}
# 旧壳板边（+Y 侧）外壁所在 y：板边 49.53 + 间隙 1.5
WALL_Y = BOARD_H + MARGIN


def build_shell() -> trimesh.Trimesh:
    inner_w = BOARD_W + 2 * MARGIN
    inner_h = BOARD_H + 2 * MARGIN
    outer_w = inner_w + 2 * WALL
    outer_h = inner_h + 2 * WALL
    # 外框：从 -WALL 到 inner+WALL
    outer = trimesh.creation.box(extents=[outer_w, outer_h, FLOOR + HEIGHT])
    outer.apply_translation([(BOARD_W) / 2.0, (BOARD_H) / 2.0, (FLOOR + HEIGHT) / 2.0 - FLOOR])
    # 内腔：从 -MARGIN 到 inner+MARGIN，高度从 0 到 HEIGHT
    cavity = trimesh.creation.box(extents=[inner_w, inner_h, HEIGHT + 1.0])
    cavity.apply_translation([BOARD_W / 2.0, BOARD_H / 2.0, (HEIGHT + 1.0) / 2.0])
    shell = trimesh.boolean.difference([outer, cavity], engine="manifold")

    # 定位柱：对应 PCB 四个安装孔 (5.08,5.08) (91.44,5.08) (5.08,44.45) (91.44,44.45)
    posts = [(5.08, 5.08), (91.44, 5.08), (5.08, 44.45), (91.44, 44.45)]
    for (px, py) in posts:
        post = trimesh.creation.cylinder(radius=POST_R, height=POST_H, sections=48)
        post.apply_translation([px, py, POST_H / 2.0])
        shell = trimesh.boolean.union([shell, post], engine="manifold")

    # USB-C 开口：在 +Y 侧壁上切出 X[42.5,54.0] × Z[STANDOFF, STANDOFF+4.5]
    # 侧壁位于 y ∈ [WALL_Y, WALL_Y+WALL]
    ox0, ox1 = OPENING["xmin"], OPENING["xmax"]
    oz0, oz1 = STANDOFF, STANDOFF + 4.5
    cut = trimesh.creation.box(extents=[ox1 - ox0, WALL + 4.0, oz1 - oz0])
    cut.apply_translation([(ox0 + ox1) / 2.0, WALL_Y + WALL / 2.0, (oz0 + oz1) / 2.0])
    shell = trimesh.boolean.difference([shell, cut], engine="manifold")
    return shell


if __name__ == "__main__":
    out_dir = os.path.join(ROOT, "fixtures", "shell_3d")
    os.makedirs(out_dir, exist_ok=True)
    shell = build_shell()
    path = os.path.join(out_dir, "v55_old_shell.stl")
    shell.export(path)
    print("wrote", path, "bounds", np.round(shell.bounds, 3).tolist(), "volume", round(abs(shell.volume), 2))
