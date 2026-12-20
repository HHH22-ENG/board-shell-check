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

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
