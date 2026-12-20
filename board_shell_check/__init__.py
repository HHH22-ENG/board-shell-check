# -*- coding: utf-8 -*-
"""board_shell_check —— 嘉立创 EDA 板壳配合检查工具（只读）。"""

from .core import (
    Epcb2Parser, PcbData, Component, Pad, Hole,
    load_pcb, find_epcb2_files, missing_fields, check_shell,
    interface_bbox, opening_clearances, nearest_hole,
    render_report, result_to_json,
)

__version__ = "0.1.0"

__all__ = [
    "Epcb2Parser", "PcbData", "Component", "Pad", "Hole",
    "load_pcb", "find_epcb2_files", "missing_fields", "check_shell",
    "interface_bbox", "opening_clearances", "nearest_hole",
    "render_report", "result_to_json", "__version__",
]
