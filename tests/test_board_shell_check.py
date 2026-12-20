# -*- coding: utf-8 -*-
"""三个可运行测试案例 + 基础单元测试。

运行： python -m pytest tests -q
案例：
  case1_original_board     旧版工程 vs 旧版工程 + 旧壳 → 全部 PASS
  case2_interface_moved    旧版 vs 改版（USB1 右移 10.16mm）→ 接口 FAIL、定位柱 PASS
  case3_missing_opening    缺少开口尺寸 → NEEDS_INFO，补齐后重新计算得到结论
"""

from __future__ import annotations

import copy
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from board_shell_check.core import (  # noqa: E402
    load_pcb, check_shell, interface_bbox, opening_clearances,
    missing_fields, render_report,
)

OLD_DIR = os.path.join(ROOT, "fixtures", "v55_old")
NEW_DIR = os.path.join(ROOT, "fixtures", "v55_new")
SHELL_PATH = os.path.join(ROOT, "fixtures", "shell_constraints.json")


@pytest.fixture(scope="module")
def old_pcb():
    return load_pcb(OLD_DIR)


@pytest.fixture(scope="module")
def new_pcb():
    return load_pcb(NEW_DIR)


@pytest.fixture()
def shell():
    with open(SHELL_PATH, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# 解析器
# ---------------------------------------------------------------------------

def test_parse_components_and_footprints(old_pcb):
    assert {c.designator for c in old_pcb.components} == {"USB1", "C1"}
    usb = old_pcb.component("USB1")
    assert usb is not None
    assert usb.footprint == "USB-C_SMD-TYPE-C-31-M-12"
    assert len(usb.pads) == 20
    assert abs(usb.x - 48.26) < 1e-6 and abs(usb.y - 45.72) < 1e-6


def test_parse_holes_and_outline(old_pcb):
    assert len(old_pcb.holes) == 4
    assert all(abs(h.hole_w - 3.2004) < 1e-3 for h in old_pcb.holes)
    assert old_pcb.outline and len(old_pcb.outline) >= 4
    xs = [p[0] for p in old_pcb.outline]
    ys = [p[1] for p in old_pcb.outline]
    assert abs(max(xs) - 96.52) < 1e-6 and abs(max(ys) - 49.53) < 1e-6


def test_interface_bbox(old_pcb, new_pcb):
    old_bbox = interface_bbox(old_pcb.component("USB1"))
    new_bbox = interface_bbox(new_pcb.component("USB1"))
    assert old_bbox is not None and new_bbox is not None
    # 新版 USB1 右移 10.16 mm（400 mil），Y 方向不变
    assert abs((new_bbox["xmin"] - old_bbox["xmin"]) - 10.16) < 1e-3
    assert abs(new_bbox["ymin"] - old_bbox["ymin"]) < 1e-6


def test_opening_clearances_math():
    bbox = {"xmin": 0.0, "xmax": 10.0, "ymin": 0.0, "ymax": 5.0}
    opening = {"xmin": -1.0, "xmax": 11.0, "ymin": -0.5, "ymax": 5.2}
    clr = opening_clearances(bbox, opening)
    assert clr["left"] == pytest.approx(1.0)
    assert clr["right"] == pytest.approx(1.0)
    assert clr["bottom"] == pytest.approx(0.5)
    assert clr["top"] == pytest.approx(0.2)


# ---------------------------------------------------------------------------
# 案例 1：原版对照
# ---------------------------------------------------------------------------

def test_case1_original_board_all_pass(old_pcb, shell):
    result = check_shell(old_pcb, old_pcb, shell)
    assert result["overall"] == "PASS"
    assert result["missing"] == []
    iface_checks = [c for c in result["checks"] if c["kind"] == "interface"]
    assert len(iface_checks) == 2
    for c in iface_checks:
        assert c["status"] == "PASS"
        assert c["min_clearance"] >= shell["clearance_min"]


# ---------------------------------------------------------------------------
# 案例 2：接口移位
# ---------------------------------------------------------------------------

def test_case2_interface_moved_old_pass_new_fail(old_pcb, new_pcb, shell):
    result = check_shell(old_pcb, new_pcb, shell)
    assert result["overall"] == "FAIL"
    iface = {c["pcb"]: c for c in result["checks"] if c["kind"] == "interface"}
    assert iface["old"]["status"] == "PASS"
    assert iface["new"]["status"] == "FAIL"
    assert iface["new"]["min_clearance"] < 0          # 新版接口超出旧壳开口
    assert iface["new"]["min_side"] == "right"
    # 定位柱位置没变，仍应 PASS
    posts = [c for c in result["checks"] if c["kind"] == "post"]
    assert len(posts) == len(shell["posts"])
    for p in posts:
        assert p["old"]["status"] == "PASS"
        assert p["new"]["status"] == "PASS"
        assert p["new"]["offset"] == 0.0


# ---------------------------------------------------------------------------
# 案例 3：缺尺寸 → 追问 → 补齐后重算
# ---------------------------------------------------------------------------

def test_case3_missing_opening_then_fill(old_pcb, new_pcb, shell):
    partial = copy.deepcopy(shell)
    del partial["opening"]
    result = check_shell(old_pcb, new_pcb, partial)
    assert result["overall"] == "NEEDS_INFO"
    assert any("opening" in m for m in result["missing"])
    iface = [c for c in result["checks"] if c["kind"] == "interface"]
    assert iface and iface[0]["status"] == "NEEDS_INFO"
    # 定位柱不受影响，照常计算
    posts = [c for c in result["checks"] if c["kind"] == "post"]
    assert len(posts) == len(shell["posts"])

    # 补齐开口后重新计算：旧版 PASS、新版 FAIL
    filled = copy.deepcopy(partial)
    filled["opening"] = shell["opening"]
    result2 = check_shell(old_pcb, new_pcb, filled)
    assert result2["overall"] == "FAIL"
    iface2 = {c["pcb"]: c for c in result2["checks"] if c["kind"] == "interface"}
    assert iface2["old"]["status"] == "PASS"
    assert iface2["new"]["status"] == "FAIL"


def test_missing_fields_lists_posts(shell):
    partial = copy.deepcopy(shell)
    partial["posts"] = [{"x": 5.08}]
    fields = missing_fields(partial)
    assert any("posts[0]" in m for m in fields)


def test_rotation_transform():
    from board_shell_check.core import Component, Pad, _rotate
    dx, dy = _rotate(10.0, 0.0, 90)
    assert dx == pytest.approx(0.0, abs=1e-9)
    assert dy == pytest.approx(10.0, abs=1e-9)
    comp = Component(id="c", designator="U1", footprint="fp", layer=1,
                     x=100.0, y=50.0, rotation=90)
    comp.pads.append(Pad(id="p", num="1", layer=1, x=100.0, y=60.0,
                         shape="RECT", width=2.0, height=4.0, rotation=90))
    bbox = interface_bbox(comp)
    # 焊盘旋转 90° 后：X 方向半高 2.0mm，Y 方向半宽 1.0mm
    assert bbox["xmin"] == pytest.approx(98.0)
    assert bbox["xmax"] == pytest.approx(102.0)
    assert bbox["ymin"] == pytest.approx(59.0)
    assert bbox["ymax"] == pytest.approx(61.0)


def test_report_renders_utf8(old_pcb, new_pcb, shell):
    result = check_shell(old_pcb, new_pcb, shell)
    md = render_report(result)
    assert "# 板壳配合检查报告" in md
    assert "总体结论：**FAIL**" in md
    assert "接口-开口" in md and "定位柱-安装孔" in md
