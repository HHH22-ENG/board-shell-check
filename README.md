# 板壳配合检查 Agent（board-shell-check）

**嘉立创 EDA AI 驱动硬件开发工具生态热身赛 · AI Agent 赛道参赛作品**

`#嘉立创EDA AI生态热身赛`

面向 PCB 改版后、送板打样前的板壳配合检查：用中文问一句“这次改版后，旧壳哪些位置需要调整？”，Agent 调用只读几何工具比较 A/B 两版 `.eprj3` 工程的接口与定位孔位置，算出旧壳开口四边余量、定位柱偏差与最小单边间隙，指出具体受影响的位置、方向和尺寸。

## 它解决什么问题

- 改版时移动了 USB-C 等板边接口，却想沿用已打印/加工的外壳；
- 只知道“接口移动了多少”，无法判断旧壳是否挡住接口，因为原开口两侧余量不同；
- 同一次改版里接口可能要改壳，附近定位柱却能保留；
- 手工在 PCB 编辑器和外壳模型之间对坐标、量尺寸，容易漏、返工要重新打板/打印/试装。

## 功能

1. 解析嘉立创 EDA 专业版 `.eprj3` 文件夹工程中的 `pcb/*.epcb2`：器件位号、封装、板级坐标与旋转角、焊盘外廓、独立安装孔、板框。
2. 读取壳体约束 JSON（旧壳开口矩形、定位柱中心、余量要求），比较旧版/改版两版 PCB。
3. 输出：接口到开口四边余量及最小余量；每个定位柱与最近安装孔的 dx/dy/偏差/最小单边间隙；PASS/FAIL/NEEDS_INFO 结论。
4. 缺少尺寸时不猜测：列出需要追问的字段，已能确定的部分照常计算；补齐后重算。
5. 生成中文 Markdown 报告与结构化 JSON，数值可逐项追溯到工程记录。

## 接入方式

- 以 Codex / Claude Code 等大模型宿主运行本仓库根目录的 `SKILL.md`（Agent Skill）。
- 模型负责理解问题、选择工具、追问缺失尺寸；几何计算全部由 `board_shell_check` 只读 Python 工具完成，不依赖模型算数。
- 工具只需 Python 3.9+ 标准库，无第三方依赖。

## 安装与运行

```bash
# 1. 克隆仓库（或下载 ZIP 解压）
git clone <YOUR_REPO_URL> board-shell-check
cd board-shell-check

# 2. 安装（可选，直接以仓库根目录运行也可以）
pip install -e .

# 3. 查看工程内容（只读）
python -m board_shell_check.cli inspect fixtures/v55_old

# 4. 执行板壳配合检查
python -m board_shell_check.cli check fixtures/v55_old fixtures/v55_new \
  --shell fixtures/shell_constraints.json --md report.md --json report.json
```

退出码：`0` = PASS，`2` = FAIL，`3` = NEEDS_INFO。

### 壳体约束 JSON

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
- `clearance_min`：接口外廓到开口的最小余量要求（mm）；
- `posts[].radius` / `tol`：定位柱半径与允许的孔心偏差（mm）。

## 三个可运行测试案例

测试数据为通过嘉立创 EDA 专业版 4.1.128 CLI（`lceda-pro`）实际创建并保存的两个 `.eprj3` 工程：`fixtures/v55_old`（A 版）与 `fixtures/v55_new`（B 版，USB1 右移 400 mil = 10.16 mm），配同一份旧壳约束 `fixtures/shell_constraints.json`。

| 案例 | 命令 | 预期结果 |
|---|---|---|
| 1 原版对照 | `python -m pytest tests -k case1 -q` | 旧版 vs 旧版：接口最小余量 0.415 mm ≥ 0.3，定位柱偏差 0 mm，**PASS** |
| 2 接口移位 | `python -m pytest tests -k case2 -q` | 旧版 PASS；B 版 USB1 右侧超出旧壳开口 9.745 mm，**FAIL**；四个定位柱仍 PASS、可保留 |
| 3 缺尺寸→追问→补齐 | `python -m pytest tests -k case3 -q` | 缺少 `opening` 时返回 **NEEDS_INFO** 并列出缺失字段；补齐后重算得到旧版 PASS / B 版 FAIL |

全部测试：`python -m pytest tests -q`（9 passed）。

也可直接运行 CLI 复现案例 2：

```bash
python -m board_shell_check.cli check fixtures/v55_old fixtures/v55_new \
  --shell fixtures/shell_constraints.json --md fixtures/report_case2.md --json fixtures/report_case2.json
# 退出码 2，报告：old PASS（0.415 mm），new FAIL（-9.745 mm，right）
```

## 目标验收表

| 编号 | 立项目标 | 验收方式 | 当前状态 |
|---|---|---|---|
| G1 | 从 `.eprj3` 读取器件位号、封装、坐标、旋转角 | `inspect` 输出与 EDA 工程一致（USB1 @ 48.26,45.72 mm，C1 @ 22.86,22.86 mm） | 已实现 |
| G2 | 由封装焊盘计算接口板级外廓 | USB1 20 个焊盘外廓 X[42.93,53.59] Y[42.64,48.35] mm | 已实现 |
| G3 | 接口到旧壳开口四边余量及最小余量 | 案例 1/2/3 数值与独立手算一致 | 已实现 |
| G4 | 定位孔与定位柱偏差、最小单边间隙 | 4 个安装孔偏差 0 mm、min_gap 0.2 mm | 已实现 |
| G5 | 缺尺寸先报可确定结果再追问、补齐后重算 | 案例 3 返回 NEEDS_INFO 与 `missing` 列表 | 已实现 |
| G6 | 只读、不改工程文件 | 工具无写工程路径；检查前后工程文件哈希一致 | 已实现 |
| G7 | 换第二块真实主板复用同一流程 | 需要提供第二块带板边接口和配套壳体的真实 `.eprj3` 工程 | 待真实工程验证 |
| G8 | 多模型兼容验证 | 同一版本、同一组测试样例验证多家厂商模型并记录命令与结果 | 待补充 |

**范围说明**：验收范围为名义几何对位（焊盘外廓 vs 壳体开口、孔心 vs 柱心）；制造公差与实物装配另行验证。

## 仓库结构

```text
board-shell-check/
├── SKILL.md                       # Agent Skill 说明
├── board_shell_check/
│   ├── __init__.py
│   ├── core.py                    # epcb2 解析、几何计算、报告
│   └── cli.py                     # inspect / check 命令
├── fixtures/
│   ├── v55_old/                   # A 版 .eprj3 工程（EDA CLI 实际生成）
│   ├── v55_new/                   # B 版 .eprj3 工程（USB1 右移 10.16 mm）
│   ├── shell_constraints.json     # 旧壳约束
│   └── report_case2.md / .json    # 案例 2 报告
├── tests/
│   └── test_board_shell_check.py
└── README.md
```

## 现有限制

- 只解析 PCB 段几何，不检查原理图/网表；
- 接口外廓按焊盘外接矩形近似（含旋转展开），不含器件本体超出焊盘的部分；
- 壳体约束需由用户提供开口/定位柱尺寸（可来自 STL 量测）；
- 仅支持 `.eprj3` 文件夹工程（嘉立创 EDA 专业版 4.1.x 实测）。

## 许可证

MIT
