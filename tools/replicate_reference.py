# -*- coding: utf-8 -*-
"""把开源标杆板（Cyclone-92 TP4056）的布局布线复刻到嘉立创 EDA。

读取 reference_data.json 的精确坐标，生成：
  1) 板框（22.98×15.64mm）
  2) 走线（133 段，0.2mm=7.87mil，顶/底层）
  3) 过孔（4 个，0.6/0.3mm）
  4) 丝印文字
坐标映射：开源板 mm → EDA mil，整体平移使板框左下角落在 (100,100) mil。

用法：python tools/replicate_reference.py --out replication_data.json
然后按生成的 JS 在 EDA 里落盘。
"""
from __future__ import annotations

import argparse, json, os

MM_TO_MIL = 39.3701
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REF = os.path.join(ROOT, "fixtures", "opensource_reference", "cyclone92_tp4056", "reference_data.json")


def build(out_dir: str) -> dict:
    ref = json.load(open(REF, encoding="utf-8"))
    bb = ref["board_bbox_mm"]
    ox, oy = bb["xmin"], bb["ymin"]   # 开源板左下角

    def tx(x, y):
        return ((x - ox) * MM_TO_MIL + 100, (y - oy) * MM_TO_MIL + 100)

    # 板框（EDA y 轴向下，EDA 的 y = -(...)，与之前一致：用负 y）
    bx0, by0 = tx(ox, oy)
    bx1, by1 = tx(bb["xmax"], bb["ymax"])
    # EDA 画布 y 取负
    outline = [bx0, -by0, "L", bx1, -by0, bx1, -by1, bx0, -by1, bx0, -by0]

    # 走线
    lines = []
    for s in ref["segments"]:
        x1, y1 = tx(s["x1"], s["y1"])
        x2, y2 = tx(s["x2"], s["y2"])
        layer = 1 if s["layer"] == "F.Cu" else 2
        width = round(s["w"] * MM_TO_MIL, 2)   # 0.2mm ≈ 7.87mil
        lines.append({"net": "", "layer": layer,
                      "x1": round(x1, 2), "y1": round(-y1, 2),
                      "x2": round(x2, 2), "y2": round(-y2, 2), "w": width})

    # 过孔
    vias = []
    for v in ref["vias"]:
        x, y = tx(v["x"], v["y"])
        vias.append({"x": round(x, 2), "y": round(-y, 2),
                     "size": round(v["size"] * MM_TO_MIL, 2),
                     "drill": round(v["drill"] * MM_TO_MIL, 2)})

    # 器件（只保留坐标，封装映射由 EDA 侧按类型选立创编号）
    comps = []
    for c in ref["components"]:
        x, y = tx(c["x"], c["y"])
        comps.append({"footprint": c["footprint"], "x": round(x, 2), "y": round(-y, 2)})

    result = {
        "source": "https://github.com/Cyclone-92/TP4056-LiPo-charger-with-DW01A-and-FS8205A-MOSFET-protection",
        "board_size_mm": [bb["width"], bb["height"]],
        "outline": outline,
        "components": comps,
        "lines": lines,
        "vias": vias,
        "segment_count": len(lines),
        "via_count": len(vias),
        "widths_mil": sorted(set(l["w"] for l in lines)),
    }
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "replication_data.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "fixtures", "opensource_reference", "replication"))
    a = ap.parse_args()
    r = build(a.out)
    print(f"replication: {r['segment_count']} lines / {r['via_count']} vias / "
          f"board {r['board_size_mm']}mm / widths {r['widths_mil']}mil")


if __name__ == "__main__":
    main()
