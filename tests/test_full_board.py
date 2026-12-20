# -*- coding: utf-8 -*-
"""完整画板产物的验证测试：从原理图网表到 PCB 制造文件。"""
import json
import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOARD = os.path.join(ROOT, "fixtures", "breathing_full")


@pytest.fixture(scope="module")
def report():
    p = os.path.join(BOARD, "build_report.json")
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def step(report, name):
    return next(s["value"] for s in report["steps"] if s["step"] == name)


def test_schematic_components_placed(report):
    placed = step(report, "place_schematic")
    assert isinstance(placed, list)
    assert len(placed) == 9
    assert not [p for p in placed if p.get("error")], "所有器件应成功放置"
    des = {p["des"] for p in placed}
    assert {"USB1", "U1", "U2", "D1", "C1", "C2", "R1", "R2", "R3"} <= des


def test_net_labels_all_ok(report):
    labels = step(report, "net_labels")
    assert len(labels) >= 20
    assert all(x.get("ok") for x in labels), "所有网络标签应成功放置"


def test_schematic_netlist_has_all_nets(report):
    nl = step(report, "sch_drc")["netlist"]
    assert len(nl) > 5000, "网表应完整"
    for net in ("GND", "VBUS", "TRIG", "OUT", "DISCH", "VC", "LED_A", "VBAT", "R2R3"):
        assert net in nl, f"网表应包含 {net} 网络"
    # 关键引脚归属：NE555 的 TRIG/THRES 同网络，OUT 接 LED
    assert "U2-2" in nl and "U2-6" in nl and "C2-1" in nl
    assert "U2-3" in nl and "D1-1" in nl


def test_pcb_import_has_9_nets(report):
    imp = step(report, "import_to_pcb")
    assert imp["imp"] is True
    assert imp["compCount"] == 9
    assert imp["netCount"] == 9
    assert set(imp["nets"]) == {"GND", "VC", "TRIG", "OUT", "LED_A", "VBUS", "R2R3", "DISCH", "VBAT"}


def test_all_manufacture_files_present(report):
    mfg = os.path.join(BOARD, "manufacture")
    for fn in ("breathing-555_Gerber.zip", "breathing-555_BOM.xlsx",
               "breathing-555_PnP.csv", "breathing-555_Netlist.txt",
               "schematic_netlist.txt"):
        p = os.path.join(mfg, fn)
        assert os.path.exists(p), f"缺少制造文件 {fn}"
        assert os.path.getsize(p) > 100


def test_project_files_present():
    proj = os.path.join(BOARD, "project")
    assert os.path.isdir(proj)
    assert any(f.endswith(".eprj3") for f in os.listdir(proj))
    sch = os.path.join(proj, "sch", "Schematic1", "P1.esch2")
    assert os.path.exists(sch) and os.path.getsize(sch) > 10000
    pcb = os.path.join(proj, "pcb", "PCB1.epcb2")
    assert os.path.exists(pcb) and os.path.getsize(pcb) > 10000
