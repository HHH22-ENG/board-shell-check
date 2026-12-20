# -*- coding: utf-8 -*-
"""board_shell_check 命令行入口（只读）。

用法::

    python -m board_shell_check.cli inspect PROJECT_DIR
    python -m board_shell_check.cli check OLD_DIR NEW_DIR --shell shell.json [--json out.json] [--md out.md]

`check` 只读两个工程目录，输出中文 Markdown 报告或 JSON；不修改任何工程文件。
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from .core import (
    load_pcb, check_shell, render_report, result_to_json,
    interface_bbox, missing_fields,
)


def _load_json(path: str):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def cmd_inspect(args: argparse.Namespace) -> int:
    pcb = load_pcb(args.project_dir)
    out = {
        "source": pcb.source,
        "components": [
            {
                "designator": c.designator,
                "footprint": c.footprint,
                "x": round(c.x, 3), "y": round(c.y, 3),
                "rotation": c.rotation,
                "pads": len(c.pads),
                "bbox": interface_bbox(c),
            }
            for c in pcb.components
        ],
        "holes": [
            {"id": h.id, "x": round(h.x, 3), "y": round(h.y, 3),
             "hole": [round(h.hole_w, 3), round(h.hole_h, 3)], "type": h.hole_type}
            for h in pcb.holes
        ],
        "outline": [[round(x, 3), round(y, 3)] for x, y in (pcb.outline or [])],
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    shell = _load_json(args.shell)
    old = load_pcb(args.old_dir)
    new = load_pcb(args.new_dir)
    result = check_shell(old, new, shell)

    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            f.write(result_to_json(result))
    if args.md:
        with open(args.md, "w", encoding="utf-8") as f:
            f.write(render_report(result))
    print(render_report(result))
    # 退出码：0=PASS，2=FAIL，3=需要补充信息
    if result["overall"] == "PASS":
        return 0
    if result["overall"] == "NEEDS_INFO":
        return 3
    return 2


def _run_3d(pcb, shell, args, heights):
    """执行一次三维检查并返回 (result, report)。"""
    from .shell3d import check_3d, render_3d_report
    result = check_3d(
        pcb, shell, standoff=args.standoff, heights=heights,
        interface_dir=args.direction, interface_height=args.interface_height,
        clearance_min=args.clearance,
        skip_designators=[s for s in (args.skip or "").split(",") if s],
        reach=args.reach,
    )
    return result, render_3d_report(result)


def cmd_3d(args: argparse.Namespace) -> int:
    """三维装配检查：STL 壳体 vs PCB 器件实体，可选自动修复并导出修复后 STL。"""
    import json as _json
    from .shell3d import load_shell, propose_fix

    pcb = load_pcb(args.project_dir)
    shell = load_shell(args.shell)
    heights = _json.loads(args.heights) if args.heights else None
    result, report = _run_3d(pcb, shell, args, heights)

    fixed_path = None
    if args.fix and result["overall"] != "PASS":
        fix = propose_fix(pcb, shell, result, standoff=args.standoff, heights=heights,
                          clearance_min=args.clearance, interface_dir=args.direction,
                          interface_height=args.interface_height)
        fixed = fix["fixed_shell"]
        result_after, _report_after = _run_3d(pcb, fixed, args, heights)
        report += "\n## 自动修复建议\n\n"
        for p in fix["proposals"]:
            report += (f"- {p['designator']}：{p['action']}，修复后开口 {p['opening_after']}，"
                       f"原阻挡体积 {p['blocked_volume_before_mm3']} mm³\n")
        report += f"\n修复后复检结论：**{result_after['overall']}**\n"
        result["fix"] = {"proposals": fix["proposals"], "after": result_after}
        fixed_path = args.out_shell or os.path.join(os.path.dirname(args.shell), "fixed_shell.stl")
        fixed.export(fixed_path)
        report += f"\n修复后壳体已导出：`{fixed_path}`\n"

    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
    if args.md:
        with open(args.md, "w", encoding="utf-8") as f:
            f.write(report)
    print(report)
    if args.png:
        from .viz import plot_3d
        plot_3d(args.shell, pcb, result, "三维板壳装配检查", args.png)
    # 若已自动修复并复检通过，按修复后的结论返回
    if args.fix and result.get("fix", {}).get("after", {}).get("overall") == "PASS":
        return 0
    return 0 if result["overall"] == "PASS" else 2


def cmd_visual(args: argparse.Namespace) -> int:
    """把检查结果画成 2D 俯视图 / 3D 装配图。"""
    from .viz import plot_plan, plot_3d
    pcb = load_pcb(args.project_dir)
    shell = _load_json(args.shell) if args.shell else None
    result = _load_json(args.result) if args.result else None
    if args.plan:
        plot_plan(pcb, shell, result, "PCB 俯视图", args.plan)
    if args.three_d:
        plot_3d(args.shell_stl, pcb, result or {"standoff": 2.0, "mating_corridors": []},
                "三维板壳装配检查", args.three_d)
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="board_shell_check")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_inspect = sub.add_parser("inspect", help="列出工程中的器件、焊盘包围盒、安装孔与板框")
    p_inspect.add_argument("project_dir")
    p_inspect.set_defaults(func=cmd_inspect)

    p_check = sub.add_parser("check", help="比较旧版/新版 PCB 与旧壳约束")
    p_check.add_argument("old_dir")
    p_check.add_argument("new_dir")
    p_check.add_argument("--shell", required=True, help="壳体约束 JSON")
    p_check.add_argument("--json", help="把结构化结果写入该 JSON 文件")
    p_check.add_argument("--md", help="把 Markdown 报告写入该文件")
    p_check.set_defaults(func=cmd_check)

    p_3d = sub.add_parser("check3d", help="三维板壳装配检查（STL 壳体 vs PCB 器件实体）")
    p_3d.add_argument("project_dir")
    p_3d.add_argument("--shell", required=True, help="壳体 STL 文件")
    p_3d.add_argument("--standoff", type=float, default=2.0, help="板面距壳体内底高度（mm）")
    p_3d.add_argument("--direction", default="+y", help="板边接口插拔方向：+y/-y/+x/-x")
    p_3d.add_argument("--interface-height", type=float, default=None, help="接口高度（mm）")
    p_3d.add_argument("--clearance", type=float, default=0.3, help="开口最小余量（mm）")
    p_3d.add_argument("--reach", type=float, default=60.0, help="插拔通道扫掠长度（mm）")
    p_3d.add_argument("--heights", help="器件高度表 JSON，如 {\"USB1\": 3.2}")
    p_3d.add_argument("--skip", help="跳过的位号，逗号分隔")
    p_3d.add_argument("--fix", action="store_true", help="自动生成修复后的壳体 STL 并复检")
    p_3d.add_argument("--out-shell", help="修复后 STL 输出路径")
    p_3d.add_argument("--json", help="结构化结果 JSON")
    p_3d.add_argument("--md", help="Markdown 报告")
    p_3d.add_argument("--png", help="3D 渲染图输出路径")
    p_3d.set_defaults(func=cmd_3d)

    p_vis = sub.add_parser("visual", help="渲染 2D 俯视图 / 3D 装配图")
    p_vis.add_argument("project_dir")
    p_vis.add_argument("--shell", help="壳体约束 JSON（2D 图用）")
    p_vis.add_argument("--result", help="检查结果 JSON")
    p_vis.add_argument("--shell-stl", help="壳体 STL（3D 图用）")
    p_vis.add_argument("--plan", help="输出 2D 俯视图 PNG")
    p_vis.add_argument("--three-d", help="输出 3D 装配图 PNG")
    p_vis.set_defaults(func=cmd_visual)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
