---
name: board-shell-check
description: 嘉立创 EDA 板壳配合检查。比较两版 .eprj3 工程（A 版/B 版）的 PCB 几何与旧外壳约束，计算接口到外壳开口四边余量、定位孔与定位柱偏差及最小单边间隙，输出可复核的中文报告。当用户问“这次改版后旧壳哪些位置要调整”“接口移位后旧壳还装得下吗”“定位柱对不上吗”时使用。
---

# 板壳配合检查 Agent Skill

面向 PCB 改版后、送板打样前的板壳配合检查。用户用中文提问，Agent 负责理解问题、选择工具、追问缺少的尺寸，几何计算全部由只读 Python 工具完成。

## 工作流程

1. **定位两个工程目录**：旧版（A）与改版（B），都是嘉立创 EDA 专业版导出的 `.eprj3` 文件夹工程。目录里应包含 `pcb/*.epcb2`。
2. **定位壳体约束** `shell.json`（或向用户收集）：
   ```json
   {
     "interface": "USB1",
     "opening": {"xmin": 42.5, "xmax": 54.0, "ymin": 42.2, "ymax": 48.8},
     "clearance_min": 0.3,
     "posts": [
       {"x": 5.08, "y": 5.08, "radius": 1.4, "tol": 0.25}
     ]
   }
   ```
   - `opening`：旧壳开口矩形，板级坐标，单位 mm；
   - `clearance_min`：接口到开口的最小余量要求；
   - `posts`：定位柱中心 `x/y`（mm），可选 `radius`（柱半径）与 `tol`（孔心允许偏差）。
3. **先查看工程内容**（只读）：
   ```bash
   python -m board_shell_check.cli inspect <PROJECT_DIR>
   ```
   确认接口位号存在、安装孔数量和坐标符合预期。
4. **执行检查**：
   ```bash
   python -m board_shell_check.cli check <OLD_DIR> <NEW_DIR> --shell shell.json --md report.md --json report.json
   ```
   退出码：`0`=PASS，`2`=FAIL，`3`=NEEDS_INFO。
5. **缺少尺寸时不要猜**：如果 `missing` 非空，先把已能确定的结果报告给用户，再逐项追问缺失字段（例如“旧壳开口的 X/Y 边界是多少毫米？”）。补齐后重新执行第 4 步。
6. **汇报**：把报告中的关键数值（哪一侧余量为负、差多少、哪些定位柱偏移超差）用中文说明，并给出“需要改壳/可保留”的结论。

## 硬规则

- 工具**只读**工程文件，不修改 `.eprj3`、`.epcb2`。
- 所有数值必须来自工具输出，不编造。
- 单位统一 mm；`.epcb2` 内部为 mil，工具已换算。
- 接口包围盒按器件所有焊盘的外廓计算；壳体开口与板框坐标同为板级坐标。
- 结果以 `overall` 字段为准：`PASS` / `FAIL` / `NEEDS_INFO`。

## 示例对话

用户：“B 版把 USB-C 往右挪了，旧壳还能用吗？壳口 X 42.5~54.0、Y 42.2~48.8，余量至少 0.3mm，四个定位柱在 (5.08,5.08)…（略）”

Agent：先 `inspect` 两版工程 → 写入 `shell.json` → `check` → 汇报：
“旧版 USB1 最小余量 0.415 mm（右侧），通过；B 版 USB1 右侧超出旧壳开口 9.745 mm，FAIL，旧壳需要改口；四个定位柱偏差 0 mm，可保留。”
