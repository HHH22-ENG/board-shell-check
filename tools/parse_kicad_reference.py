# -*- coding: utf-8 -*-
"""解析开源 KiCad 板（Cyclone-92 TP4056 充电保护板），提取布局布线参数作为对标基准。

来源：https://github.com/Cyclone-92/TP4056-LiPo-charger-with-DW01A-and-FS8205A-MOSFET-protection
用途：AI 驱动的硬件开发工具生态赛——开源对标 + 复刻验证。
"""
from __future__ import annotations

import argparse, collections, json, os, re

DEFAULT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "fixtures", "opensource_reference", "cyclone92_tp4056", "tp4056_battery.kicad_pcb")


def parse(path: str) -> dict:
    c = open(path, encoding="utf-8").read()
    out: dict = {"source": path, "format": "KiCad 8"}

    # 器件
    fps = re.findall(
        r'\(footprint "([^"]+)"\s+\(layer "([^"]+)"\)\s+\(uuid [^)]+\)\s+\(at ([-\d.]+) ([-\d.]+)', c)
    comps = []
    for name, layer, x, y in fps:
        comps.append({"footprint": name, "layer": layer, "x": float(x), "y": float(y)})
    out["component_count"] = len(fps)
    out["components"] = comps

    # 走线：逐段解析（segment 块内独立抓 width / layer，顺序不固定）
    segs = []
    for m in re.finditer(r'\(segment\b', c):
        # 取到下一个顶层括号块（用词法近似：到下一个 (segment 或 (via 或 (gr_ 或 zone 结束）
        start = m.start()
        nxt = re.search(r'\n\s*\(segment\b|\n\s*\(via\b|\n\s*\(gr_|\n\s*\(zone\b', c[start+10:])
        end = start + 10 + (nxt.start() if nxt else 400)
        block = c[start:end]
        pts = re.search(r'\(start ([-\d.]+) ([-\d.]+)\)\s*\(end ([-\d.]+) ([-\d.]+)\)', block)
        w = re.search(r'\(width ([0-9.]+)\)', block)
        lay = re.search(r'\(layer "([^"]+)"\)', block)
        if pts and w and lay:
            segs.append((pts.group(1), pts.group(2), pts.group(3), pts.group(4), w.group(1), lay.group(1)))
    out["segment_count"] = len(segs)
    widths = collections.Counter(float(s[4]) for s in segs)
    out["widths_mm"] = [{"width": w, "count": n} for w, n in sorted(widths.items())]
    layers = collections.Counter(s[5] for s in segs)
    out["segment_layers"] = dict(layers)
    out["segments"] = [
        {"x1": float(s[0]), "y1": float(s[1]), "x2": float(s[2]), "y2": float(s[3]),
         "w": float(s[4]), "layer": s[5]} for s in segs
    ]

    # 过孔
    vias = re.findall(r'\(via\s+\(at ([-\d.]+) ([-\d.]+)\).*?\(size ([0-9.]+)\).*?\(drill ([0-9.]+)\)', c, re.S)
    out["via_count"] = len(vias)
    out["vias"] = [{"x": float(v[0]), "y": float(v[1]), "size": float(v[2]), "drill": float(v[3])} for v in vias]

    # 板框：KiCad 8 用 gr_rect 或 gr_line（Edge.Cuts）
    rects = re.findall(
        r'\(gr_rect\s+\(start ([-\d.]+) ([-\d.]+)\)\s+\(end ([-\d.]+) ([-\d.]+)\).*?\(layer "Edge\.Cuts"\)', c, re.S)
    lines = re.findall(
        r'\(gr_line\s+\(start ([-\d.]+) ([-\d.]+)\)\s+\(end ([-\d.]+) ([-\d.]+)\).*?\(layer "Edge\.Cuts"\)', c, re.S)
    pts = []
    for r in rects:
        pts += [(float(r[0]), float(r[1])), (float(r[2]), float(r[3]))]
    for ln in lines:
        pts += [(float(ln[0]), float(ln[1])), (float(ln[2]), float(ln[3]))]
    if pts:
        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
        out["board_bbox_mm"] = {
            "xmin": min(xs), "xmax": max(xs), "ymin": min(ys), "ymax": max(ys),
            "width": round(max(xs) - min(xs), 3), "height": round(max(ys) - min(ys), 3),
        }

    # 铺铜
    out["zone_count"] = len(re.findall(r'\(zone', c))

    # 丝印文字
    silks = re.findall(r'\(gr_text "([^"]*)"\s+\(at ([-\d.]+) ([-\d.]+)', c)
    out["silkscreen_texts"] = [{"text": t, "x": float(x), "y": float(y)} for t, x, y in silks]
    return out


def report(d: dict) -> str:
    lines = ["# 开源标杆板解析报告：Cyclone-92 TP4056 充电保护板", ""]
    lines.append(f"- 来源：https://github.com/Cyclone-92/TP4056-LiPo-charger-with-DW01A-and-FS8205A-MOSFET-protection")
    lines.append(f"- 格式：{d['format']}，器件 {d['component_count']} 个，走线 {d['segment_count']} 段，过孔 {d['via_count']} 个，铺铜 {d['zone_count']} 区")
    bb = d.get("board_bbox_mm")
    if bb:
        lines.append(f"- 板框：{bb['width']} × {bb['height']} mm")
    lines.append("- 线宽分级（mm → 段数）：" + "、".join(f"{w}→{n}" for w, n in
                                              [(x['width'], x['count']) for x in d['widths_mm']]))
    lines.append(f"- 走线层分布：{d['segment_layers']}")
    lines.append("")
    lines.append("## 设计语言（可复刻要点）")
    for t in [
        "Type-C 在板左缘、TP4056/FS8205A/DW01 居中、BAT/OUT 焊盘在右缘，功能链沿输入→充电→保护→输出方向",
        "信号线 0.0254–0.12mm、电源/电池回路 0.1524–0.2mm，两级线宽拉开层次",
        "45°/135° 斜切转角，正面单面布通，背面近乎全空，5 个过孔",
        "不铺整板实铜遮线，走线直接走在阻焊底上（1 个铺铜区为局部地）",
        "位号 + 参数值 + 网络名（+5V/BAT+/OUT+ 等）就近标注，丝印清晰",
    ]:
        lines.append(f"- {t}")
    lines.append("")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pcb", default=DEFAULT)
    ap.add_argument("--json")
    ap.add_argument("--md")
    a = ap.parse_args()
    d = parse(a.pcb)
    if a.json:
        open(a.json, "w", encoding="utf-8").write(json.dumps(d, ensure_ascii=False, indent=2))
    md = report(d)
    if a.md:
        open(a.md, "w", encoding="utf-8").write(md)
    print(md)


if __name__ == "__main__":
    main()
