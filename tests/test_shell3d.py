# -*- coding: utf-8 -*-
"""3D 装配检查与自动修复的自动化测试。"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from board_shell_check.core import load_pcb
from board_shell_check.shell3d import load_shell, check_3d, propose_fix, render_3d_report

SHELL3D = os.path.join(ROOT, "fixtures", "shell_3d", "v55_old_shell.stl")
OLD = os.path.join(ROOT, "fixtures", "v55_old")
NEW = os.path.join(ROOT, "fixtures", "v55_new")


@pytest.fixture(scope="module")
def shell():
    return load_shell(SHELL3D)


def kw():
    return dict(standoff=2.0, interface_dir="+y", interface_height=4.5, clearance_min=0.3)


def test_3d_old_board_passes(shell):
    pcb = load_pcb(OLD)
    r = check_3d(pcb, shell, **kw())
    assert r["overall"] == "PASS"
    assert not r["component_interferences"]
    assert all(c["status"] == "CLEAR" for c in r["mating_corridors"])
    assert r["board_fit"]["inside"] is True


def test_3d_new_board_interface_blocked(shell):
    pcb = load_pcb(NEW)
    r = check_3d(pcb, shell, **kw())
    assert r["overall"] == "FAIL"
    usb = [c for c in r["mating_corridors"] if c["designator"] == "USB1"]
    assert usb and usb[0]["status"] == "BLOCKED"
    assert usb[0]["blocked_volume_mm3"] > 50
    # USB1 被挡在 +X 方向（右侧超出旧壳开口）
    assert usb[0]["blocked_bbox"]["xmin"] >= 53.9


def test_3d_auto_fix_and_recheck(shell):
    pcb = load_pcb(NEW)
    r = check_3d(pcb, shell, **kw())
    fix = propose_fix(pcb, shell, r, standoff=2.0, clearance_min=0.3,
                      interface_dir="+y", interface_height=4.5)
    assert fix["proposals"], "应给出修复建议"
    rect = fix["proposals"][0]["opening_after"]
    assert rect["xmax"] >= 63.9          # 覆盖新 USB1 右缘 + 余量
    assert rect["xmin"] <= 52.9
    after = check_3d(pcb, fix["fixed_shell"], **kw())
    assert after["overall"] == "PASS"
    assert all(c["status"] == "CLEAR" for c in after["mating_corridors"])


def test_3d_report_is_utf8(shell):
    pcb = load_pcb(NEW)
    r = check_3d(pcb, shell, **kw())
    md = render_3d_report(r)
    assert "# 三维板壳装配检查报告" in md
    assert "USB1" in md and "被壳体挡住" in md
