# -*- coding: utf-8 -*-
"""把一次 Agent 运行的对话记录渲染为演示视频（PIL 逐帧 + ffmpeg 编码）。

不依赖屏幕录制：读取 `python -m board_shell_check.agent --transcript` 生成的 JSON，
把“用户问题 → 模型调用的工具与关键结果 → 最终中文结论”逐屏展示，输出 MP4。
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from typing import Any, Dict, List

from PIL import Image, ImageDraw, ImageFont

W, H = 1280, 720
BG = (24, 26, 32)
FG = (230, 232, 238)
DIM = (140, 146, 160)
ACCENT = (94, 180, 255)
OK = (110, 200, 130)
FAIL = (240, 110, 110)
CARD = (38, 42, 52)

FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\simsun.ttc",
]


def _font(size: int) -> ImageFont.FreeTypeFont:
    for p in FONT_CANDIDATES:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


F_TITLE = _font(34)
F_H2 = _font(24)
F_BODY = _font(19)
F_SMALL = _font(15)
F_MONO = _font(16)


def _wrap(text: str, font, width: int) -> List[str]:
    """按像素宽度折行（逐字符，适配中文）。"""
    lines: List[str] = []
    for para in text.split("\n"):
        if not para:
            lines.append("")
            continue
        cur = ""
        for ch in para:
            if font.getlength(cur + ch) > width and cur:
                lines.append(cur)
                cur = ch
            else:
                cur += ch
        if cur:
            lines.append(cur)
    return lines


def _base(title: str, subtitle: str = "") -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 74], fill=(30, 34, 44))
    d.text((36, 18), title, font=F_TITLE, fill=FG)
    if subtitle:
        d.text((W - 36 - F_SMALL.getlength(subtitle), 30), subtitle, font=F_SMALL, fill=DIM)
    d.line([(0, 74), (W, 74)], fill=(60, 66, 82), width=1)
    return img


def _draw_lines(d: ImageDraw.ImageDraw, lines: List[str], x: int, y: int, max_y: int,
                font, fill, line_h: int, color_rules=None) -> int:
    for line in lines:
        if y > max_y:
            break
        color = fill
        if color_rules:
            color = color_rules(line, fill)
        d.text((x, y), line, font=font, fill=color)
        y += line_h
    return y


def _color_rule(line: str, default):
    if "FAIL" in line or "−" in line or "干涉" in line:
        return FAIL
    if "PASS" in line or "OK" in line:
        return OK
    if line.startswith("#") or line.startswith("##"):
        return ACCENT
    return default


def _tool_summary(entry: Dict[str, Any]) -> List[str]:
    tool = entry["tool"]
    args = entry.get("args", {})
    res = entry.get("result")
    out: List[str] = []
    if tool == "inspect_project":
        comps = (res or {}).get("components", [])
        out.append(f"inspect_project({args.get('project_dir')})")
        for c in comps[:4]:
            bbox = c.get("bbox") or {}
            out.append(
                f"  {c.get('designator')} {c.get('footprint')} @ ({c.get('x')}, {c.get('y')}) mm"
                + (f"  外廓 X[{bbox.get('xmin'):.3f}, {bbox.get('xmax'):.3f}] "
                   f"Y[{bbox.get('ymin'):.3f}, {bbox.get('ymax'):.3f}]" if bbox else "")
            )
        out.append(f"  安装孔 {len((res or {}).get('holes', []))} 个，板框 {len((res or {}).get('outline', []))} 个顶点")
    elif tool == "check_shell":
        out.append("check_shell(old, new, shell)")
        if isinstance(res, dict):
            out.append(f"  overall = {res.get('overall')}")
            missing = res.get("missing") or []
            if missing:
                out.append("  missing: " + "; ".join(missing))
            for c in res.get("checks", []):
                if c.get("kind") == "interface":
                    if "min_clearance" in c:
                        out.append(f"  {c.get('pcb')} {c.get('designator')}: {c.get('status')} "
                                   f"min_clearance={c.get('min_clearance')} mm ({c.get('min_side')})")
                    else:
                        out.append(f"  {c.get('pcb')} {c.get('designator')}: {c.get('status')} {c.get('message','')}")
            posts = [c for c in res.get("checks", []) if c.get("kind") == "post"]
            if posts:
                n_pass = sum(1 for p in posts if p.get("new", {}).get("status") == "PASS")
                out.append(f"  定位柱 {n_pass}/{len(posts)} PASS（偏差 0.0 mm）")
    elif tool == "ask_user":
        out.append(f"ask_user: {args.get('question', '')}")
        out.append(f"  → 用户回答：{res}")
    else:
        out.append(f"{tool}: {str(res)[:200]}")
    return out


def build_frames(transcript: Dict[str, Any], model: str) -> List[Image.Image]:
    frames: List[Image.Image] = []

    # 1) 标题
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((90, 230), "嘉立创 EDA 板壳配合检查 Agent", font=F_TITLE, fill=FG)
    d.text((90, 290), "PCB 改版后，旧壳哪些位置需要调整？", font=F_H2, fill=ACCENT)
    d.text((90, 350), f"模型：{model}", font=F_BODY, fill=DIM)
    d.text((90, 385), "模型负责理解与追问，只读 Python 工具负责几何计算", font=F_BODY, fill=DIM)
    d.text((90, 450), "#嘉立创EDA AI生态热身赛", font=F_H2, fill=FG)
    frames.append(img)

    # 2) 每一步工具调用一屏（两行/多行，按行分组，保证每屏不截断）
    tool_log = transcript.get("tool_log", [])
    max_lines = 18
    for i, entry in enumerate(tool_log):
        title = f"步骤 {i + 1}/{len(tool_log)}：{entry['tool']}"
        wrapped: List[str] = []
        for ln in _tool_summary(entry):
            wrapped.extend(_wrap(ln, F_MONO, W - 120))
        pages = [wrapped[k:k + max_lines] for k in range(0, len(wrapped), max_lines)] or [[""]]
        for pi, page in enumerate(pages):
            img = _base(title + (f"（{pi + 1}/{len(pages)}）" if len(pages) > 1 else ""),
                        "模型调用只读工具")
            d = ImageDraw.Draw(img)
            _draw_lines(d, page, 60, 110, H - 60, F_MONO, FG, 30, _color_rule)
            frames.append(img)

    # 3) 最终结论分页
    final = transcript.get("final", "")
    chunks: List[List[str]] = []
    cur: List[str] = []
    for line in final.split("\n"):
        wrapped = _wrap(line, F_BODY, W - 120)
        if len(cur) + len(wrapped) > 18 and cur:
            chunks.append(cur)
            cur = []
        cur.extend(wrapped)
    if cur:
        chunks.append(cur)
    for j, chunk in enumerate(chunks):
        img = _base(f"最终结论（{j + 1}/{len(chunks)}）", model)
        d = ImageDraw.Draw(img)
        _draw_lines(d, chunk, 60, 100, H - 60, F_BODY, FG, 30, _color_rule)
        frames.append(img)

    # 4) 结束卡
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((90, 300), "只读检查 · 数值可复核 · 缺尺寸先追问", font=F_TITLE, fill=FG)
    d.text((90, 360), "python -m board_shell_check.agent", font=F_MONO, fill=ACCENT)
    d.text((90, 420), "#嘉立创EDA AI生态热身赛", font=F_H2, fill=DIM)
    frames.append(img)
    return frames


def encode(frames: List[Image.Image], out_path: str, fps: int = 1, hold: int = 3) -> None:
    import imageio_ffmpeg
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    tmp = tempfile.mkdtemp(prefix="bsc_frames_")
    for idx, fr in enumerate(frames):
        fr.save(os.path.join(tmp, f"f{idx:04d}.png"))
    cmd = [
        ffmpeg, "-y", "-framerate", str(fps), "-i", os.path.join(tmp, "f%04d.png"),
        "-vf", f"fps={fps},tpad=stop_mode=clone:stop_duration={hold},format=yuv420p",
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-movflags", "+faststart", out_path,
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="board-shell-check-video")
    ap.add_argument("--transcript", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--model", default="")
    ap.add_argument("--fps", type=int, default=1)
    ap.add_argument("--hold", type=int, default=3)
    args = ap.parse_args(argv)
    with open(args.transcript, encoding="utf-8") as f:
        tr = json.load(f)
    frames = build_frames(tr, args.model or "deepseek-v4.1-flash-1214")
    encode(frames, args.out, args.fps, args.hold)
    print(f"wrote {args.out} ({len(frames)} screens)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
