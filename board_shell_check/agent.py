# -*- coding: utf-8 -*-
"""board_shell_check.agent
=========================
一个最小、模型无关的 Agent 循环（OpenAI 兼容 chat/completions 接口）。

* 模型负责：理解中文问题、选择工具、追问缺失尺寸、组织中文结论；
* 工具负责：只读解析 `.eprj3` 工程与几何计算（见 core.py），模型不参与算数；
* 通过环境变量配置宿主：`BSC_BASE_URL`、`BSC_API_KEY`、`BSC_MODEL`。

交互方式::

    python -m board_shell_check.agent --old fixtures/v55_old --new fixtures/v55_new \
        --shell fixtures/shell_constraints.json

缺尺寸时 Agent 会调用 `ask_user` 工具向用户追问；非交互场景可用 `--answers`
传入预设回答列表（JSON 数组），用于自动化测试与多模型兼容性验证。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

from .core import check_shell, load_pcb, render_report

SYSTEM_PROMPT = """你是嘉立创 EDA 板壳配合检查助手，面向 PCB 改版后、送板打样前的板壳配合检查。
你可以使用两个只读工具：
1. inspect_project(project_dir)：列出工程里的器件位号、封装、坐标与焊盘外廓、安装孔、板框。
2. check_shell(old_dir, new_dir, shell)：比较旧版/改版两版 PCB 与旧壳约束。shell 是 JSON 对象：
   {"interface": "USB1", "opening": {"xmin":..,"xmax":..,"ymin":..,"ymax":..}, "clearance_min": 0.3,
    "posts": [{"x":..,"y":..,"radius":..,"tol":..}]}
   opening/posts 坐标单位 mm，板级坐标。
另外提供三维装配工具（需要用户给出壳体 STL 路径）：
3. check_3d(project_dir, shell_stl, standoff, direction, interface_height, clearance)：用壳体 STL 网格与器件实体做布尔交，检查器件干涉与板边接口插拔通道是否被壳体挡住。
4. fix_shell_3d(project_dir, shell_stl, out_stl, standoff, direction, interface_height, clearance)：针对被挡的接口插拔通道，自动在壳体上切出正确开口，导出修复后 STL 并复检，返回修复前后结论。
规则：
- 所有数值必须来自工具返回结果，绝不自己编造或估算。
- 如果用户给出了壳体 STL 路径，优先调用 check_3d 做三维装配检查；发现接口被挡时，调用 fix_shell_3d 生成修复后 STL 并复检，把前后结论都告诉用户。
- 如果 check_shell 返回 missing 非空，先向用户报告已经能确定的部分，再用 ask_user 逐项追问缺失字段；拿到回答后把回答合并进 shell 再调用 check_shell。
- 最终用中文简洁汇报：总体结论、受影响的位置/方向/尺寸、哪些可以保留、下一步建议。
- 工具只读，不修改任何工程文件。"""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "inspect_project",
            "description": "只读列出 .eprj3 工程中的器件、焊盘外廓、安装孔和板框",
            "parameters": {
                "type": "object",
                "properties": {"project_dir": {"type": "string"}},
                "required": ["project_dir"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_shell",
            "description": "比较旧版/改版两版 PCB 与旧壳约束，返回接口余量与定位柱偏差",
            "parameters": {
                "type": "object",
                "properties": {
                    "old_dir": {"type": "string"},
                    "new_dir": {"type": "string"},
                    "shell": {"type": "object"},
                },
                "required": ["old_dir", "new_dir", "shell"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ask_user",
            "description": "向用户追问缺失的壳体尺寸或确认信息",
            "parameters": {
                "type": "object",
                "properties": {"question": {"type": "string"}},
                "required": ["question"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_3d",
            "description": "三维装配检查：STL 壳体 vs PCB 器件实体，检查器件干涉与板边接口插拔通道是否被壳体挡住",
            "parameters": {
                "type": "object",
                "properties": {
                    "project_dir": {"type": "string"},
                    "shell_stl": {"type": "string"},
                    "standoff": {"type": "number"},
                    "direction": {"type": "string"},
                    "interface_height": {"type": "number"},
                    "clearance": {"type": "number"},
                },
                "required": ["project_dir", "shell_stl"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fix_shell_3d",
            "description": "针对三维检查中被挡的接口插拔通道，自动在壳体上切出正确开口，导出修复后 STL 并复检",
            "parameters": {
                "type": "object",
                "properties": {
                    "project_dir": {"type": "string"},
                    "shell_stl": {"type": "string"},
                    "standoff": {"type": "number"},
                    "direction": {"type": "string"},
                    "interface_height": {"type": "number"},
                    "clearance": {"type": "number"},
                    "out_stl": {"type": "string"},
                },
                "required": ["project_dir", "shell_stl", "out_stl"],
            },
        },
    },
]


class LLMClient:
    """OpenAI 兼容 /chat/completions 客户端（标准库实现）。"""

    def __init__(self, base_url: str, api_key: str, model: str, timeout: int = 180):
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def chat(self, messages: List[Dict[str, Any]], tools: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
        payload: Dict[str, Any] = {"model": self.model, "messages": messages, "temperature": 0}
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        req = urllib.request.Request(
            self.url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": "Bearer " + self.api_key,
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:500]
            raise RuntimeError(f"LLM HTTP {e.code}: {body}") from None


class ShellCheckAgent:
    def __init__(self, client: LLMClient, old_dir: str, new_dir: str, shell: Dict[str, Any],
                 answers: Optional[List[str]] = None, interactive: bool = False, max_turns: int = 10,
                 prompt: Optional[str] = None):
        self.client = client
        self.old_dir = old_dir
        self.new_dir = new_dir
        self.shell = shell
        self.answers = list(answers or [])
        self.interactive = interactive
        self.max_turns = max_turns
        self.prompt = prompt
        self.transcript: List[Dict[str, Any]] = []
        self.tool_log: List[Dict[str, Any]] = []

    # ---- 工具实现 ----
    def _tool_inspect(self, project_dir: str) -> Dict[str, Any]:
        pcb = load_pcb(project_dir)
        from .core import interface_bbox
        return {
            "source": pcb.source,
            "components": [
                {"designator": c.designator, "footprint": c.footprint,
                 "x": round(c.x, 3), "y": round(c.y, 3), "rotation": c.rotation,
                 "pads": len(c.pads), "bbox": interface_bbox(c)}
                for c in pcb.components
            ],
            "holes": [{"x": round(h.x, 3), "y": round(h.y, 3),
                       "hole": [round(h.hole_w, 3), round(h.hole_h, 3)]} for h in pcb.holes],
            "outline": [[round(x, 3), round(y, 3)] for x, y in (pcb.outline or [])],
        }

    def _tool_check(self, old_dir: str, new_dir: str, shell: Dict[str, Any]) -> Dict[str, Any]:
        old = load_pcb(old_dir)
        new = load_pcb(new_dir)
        result = check_shell(old, new, shell)
        result["report_md"] = render_report(result)
        return result

    def _tool_ask(self, question: str) -> str:
        if self.interactive:
            print(f"\n[Agent 追问] {question}\n> ", end="", flush=True)
            return sys.stdin.readline().strip()
        if self.answers:
            return self.answers.pop(0)
        return "（用户未提供）"

    def _tool_check_3d(self, project_dir: str, shell_stl: str, standoff: float = 2.0,
                       direction: str = "+y", interface_height: Optional[float] = None,
                       clearance: float = 0.3) -> Dict[str, Any]:
        from .shell3d import load_shell, check_3d, render_3d_report
        pcb = load_pcb(project_dir)
        shell = load_shell(shell_stl)
        result = check_3d(pcb, shell, standoff=standoff, interface_dir=direction,
                          interface_height=interface_height, clearance_min=clearance)
        result["report_md"] = render_3d_report(result)
        return result

    def _tool_fix_3d(self, project_dir: str, shell_stl: str, out_stl: str,
                     standoff: float = 2.0, direction: str = "+y",
                     interface_height: Optional[float] = None, clearance: float = 0.3) -> Dict[str, Any]:
        from .shell3d import load_shell, check_3d, propose_fix, render_3d_report
        pcb = load_pcb(project_dir)
        shell = load_shell(shell_stl)
        result = check_3d(pcb, shell, standoff=standoff, interface_dir=direction,
                          interface_height=interface_height, clearance_min=clearance)
        fix = propose_fix(pcb, shell, result, standoff=standoff, clearance_min=clearance,
                          interface_dir=direction, interface_height=interface_height)
        fixed = fix["fixed_shell"]
        after = check_3d(pcb, fixed, standoff=standoff, interface_dir=direction,
                         interface_height=interface_height, clearance_min=clearance)
        fixed.export(out_stl)
        return {"proposals": fix["proposals"], "after": after, "out_stl": out_stl,
                "report_md": render_3d_report(after)}

    def _dispatch(self, name: str, args: Dict[str, Any]) -> Any:
        if name == "inspect_project":
            return self._tool_inspect(args["project_dir"])
        if name == "check_shell":
            return self._tool_check(args["old_dir"], args["new_dir"], args["shell"])
        if name == "ask_user":
            return self._tool_ask(args["question"])
        if name == "check_3d":
            return self._tool_check_3d(args["project_dir"], args["shell_stl"],
                                       args.get("standoff", 2.0), args.get("direction", "+y"),
                                       args.get("interface_height"), args.get("clearance", 0.3))
        if name == "fix_shell_3d":
            return self._tool_fix_3d(args["project_dir"], args["shell_stl"], args["out_stl"],
                                     args.get("standoff", 2.0), args.get("direction", "+y"),
                                     args.get("interface_height"), args.get("clearance", 0.3))
        return {"error": f"unknown tool: {name}"}

    # ---- 主循环 ----
    def run(self) -> Dict[str, Any]:
        messages: List[Dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": self.prompt or (
                f"请检查这次改版后旧壳哪些位置需要调整。旧版工程目录：{self.old_dir}；"
                f"改版工程目录：{self.new_dir}；已知壳体约束：{json.dumps(self.shell, ensure_ascii=False)}"
            )},
        ]
        final_text = ""
        for _turn in range(self.max_turns):
            resp = self.client.chat(messages, TOOLS)
            msg = resp["choices"][0]["message"]
            messages.append(msg)
            self.transcript.append({"role": "assistant", "message": msg})
            tool_calls = msg.get("tool_calls") or []
            if not tool_calls:
                final_text = msg.get("content") or ""
                break
            for tc in tool_calls:
                fn = tc["function"]["name"]
                try:
                    args = json.loads(tc["function"].get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}
                try:
                    result = self._dispatch(fn, args)
                    ok = True
                except Exception as e:  # 工具异常返回给模型，让它修正参数
                    result = {"error": str(e)}
                    ok = False
                self.tool_log.append({"tool": fn, "args": args, "ok": ok, "result": result})
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.get("id", ""),
                    "content": json.dumps(result, ensure_ascii=False),
                })
        else:
            final_text = "（达到最大轮次，未得到最终结论）"
        return {"final": final_text, "tool_log": self.tool_log, "transcript": self.transcript}


def _client_from_env(model: Optional[str] = None) -> LLMClient:
    base = os.environ.get("BSC_BASE_URL", "http://127.0.0.1:3425/v1")
    key = os.environ.get("BSC_API_KEY", "")
    mdl = model or os.environ.get("BSC_MODEL", "")
    if not key or not mdl:
        raise SystemExit("需要设置 BSC_BASE_URL / BSC_API_KEY / BSC_MODEL 环境变量")
    return LLMClient(base, key, mdl)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="board-shell-check-agent")
    parser.add_argument("--old", required=True)
    parser.add_argument("--new", required=True)
    parser.add_argument("--shell", required=True, help="壳体约束 JSON 文件路径")
    parser.add_argument("--answers", help="预设回答的 JSON 数组（非交互模式）")
    parser.add_argument("--answers-file", help="预设回答的 JSON 数组文件（非交互模式）")
    parser.add_argument("--prompt", help="覆盖默认用户问题（例如要求做三维检查）")
    parser.add_argument("--model", help="覆盖 BSC_MODEL")
    parser.add_argument("--transcript", help="把完整对话与工具日志写入该 JSON 文件")
    args = parser.parse_args(argv)

    with open(args.shell, encoding="utf-8") as f:
        shell = json.load(f)
    answers = None
    if args.answers_file:
        with open(args.answers_file, encoding="utf-8") as f:
            answers = json.load(f)
    elif args.answers:
        answers = json.loads(args.answers)
    interactive = not (args.answers or args.answers_file)
    agent = ShellCheckAgent(_client_from_env(args.model), args.old, args.new, shell,
                            answers=answers, interactive=interactive, prompt=args.prompt)
    out = agent.run()
    print("\n" + out["final"])
    if args.transcript:
        with open(args.transcript, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
