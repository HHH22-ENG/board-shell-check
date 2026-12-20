# 板壳配合检查 Agent（board-shell-check）

**嘉立创 EDA AI 驱动硬件开发工具生态热身赛 · AI Agent 赛道参赛作品**

`#嘉立创EDA AI生态热身赛`

一个完整的 **AI 驱动硬件开发闭环**：从一句话需求真实画板、导出全套制造文件、做三维板壳装配检查与自动修复、再到中文讲解并自动录制演示视频。模型负责理解问题、选择工具与追问，工程数据全部来自真实工具，不编造数值。

## 核心亮点

1. **真实画板（原理图→PCB 完整闭环）**：调用嘉立创 EDA 专业版 CLI（`lceda-pro` 4.1.128）从零生成一块 USB-C 供电的 555 呼吸灯板——原理图按立创编号选型、放置 9 颗真实器件、用 Source API 精确连接引脚形成 **9 个网络**（GND/VBUS/TRIG/OUT/DISCH/VC/LED_A/VBAT/R2R3），生成网表、导入 PCB、画板框、**双层 A* 迷宫布线**（2mil 网格、焊盘避让、过孔换层，32 线/1 过孔/0 布线失败、**连接错误归零**）、导出制造文件。网表可逐网络核对引脚归属。布线器借鉴 `lceda-pcb-layout` 的工程级方法（`tools/router.py` / `tools/emit_routes.py`）。
2. **全套制造文件**：Gerber（含钻孔）、BOM（含立创料号，R2/R3 自动合并）、贴片坐标文件、网表，全部从真实工程导出。
3. **三维板壳装配检查**：用 STL 壳体网格与 PCB 器件实体做布尔求交，检查器件干涉与板边接口插拔通道；发现旧壳挡住接口时自动计算新开口、切出开口并复检至 PASS。
4. **Agent 工具链**：OpenAI 兼容 `chat/completions`，注册 5 个只读工具（inspect_project / check_shell / ask_user / check_3d / fix_shell_3d），3 家厂商模型跑通。
5. **自动讲解视频**：7 场景 1280×720 H.264+AAC 视频，画面来自真实产物，语音由 edge-tts 中文合成，`python tools/make_demo_video.py` 一键生成。
6. **可视化报告**：2D 俯视图 + 3D 装配图 PNG，数值可逐项追溯到工程记录。

## 真实 PCB 全图

下图是从嘉立创 EDA 专业版画布直接截取的真实 PCB（紫色板框、红色顶层走线、蓝色底层走线、黄色焊盘，32 线 / 1 过孔 / 9 网络）：

![完整 PCB 布线视图](fixtures/breathing_full/pcb_real.png)

## 照着开源板布线：555 LED 板 1:1 复刻

不只闭门造车——直接解析 GitHub 开源板 **yendiDev/555-blinker-pcb** 的 `.kicad_pcb`，把它的 **34 段走线坐标按全局坐标 1:1 照抄**到嘉立创 EDA（含 45° 斜切、电源/地分层、走线成束），34/34 段全部落盘、无连接错误。器件按开源坐标+旋转放置真实直插件（DIP-8 NE555、直插 LED/阻容、电解电容、端子）。复刻板截图 `fixtures/opensource_reference/yendi_555_blinker/replica_exact.png`，详见 [复刻说明](fixtures/opensource_reference/yendi_555_blinker/复刻说明.md)。

（另归档了 Cyclone-92 TP4056 充电保护板作为布线风格对标样本，见 [对标报告](fixtures/opensource_reference/README.md)。）

## 演示视频

`docs/board_demo.mp4`（9 场景，带中文讲解）：需求→选型→真实 PCB 全图与特写→**学习开源手工复刻 555 板**→制造文件→3D 检查→验证边界→总结。视频含两张 EDA 真实截图（AI 生成的呼吸灯板 + 手工复刻的 555 板）。

另有 `docs/demo.mp4`（接口移位案例）与 `docs/demo_ask_user.mp4`（缺尺寸追问案例）。

## 快速开始

```bash
git clone https://github.com/HHH22-ENG/board-shell-check.git
cd board-shell-check
pip install -e .
pip install trimesh manifold3d shapely matplotlib imageio-ffmpeg edge-tts

# 二维板壳检查（v55 接口移位）
python -m board_shell_check.cli check fixtures/v55_old fixtures/v55_new \
  --shell fixtures/shell_constraints.json --md report.md --json report.json

# 三维装配检查 + 自动修复
python -m board_shell_check.cli check3d fixtures/v55_new \
  --shell fixtures/shell_3d/v55_old_shell.stl --interface-height 4.5 \
  --fix --out-shell fixtures/shell_3d/v55_fixed_shell.stl

# 从零真实画板（原理图→PCB，需安装嘉立创 EDA 专业版 4.1.70+）
python tools/build_full_board.py --out fixtures/breathing_full

# 双层 A* 迷宫布线（导出焊盘快照 → 布线 → 画线，借鉴 lceda-pcb-layout）
# 1) 在 EDA 里导出带 net 的焊盘快照为 placed.json
# 2) python tools/router.py --input placed.json --output routes.json --board 0,-1400,2000,-100
# 3) python tools/emit_routes.py   # 生成 _draw_routes.js，再用 lceda-pro invoke 落盘

# 生成带中文讲解的演示视频
python tools/make_demo_video.py --out docs/board_demo.mp4

# 运行全部测试
python -m pytest tests -q      # 20 passed
```

## 目录结构

```text
board-shell-check/
├── SKILL.md                       # Agent Skill
├── board_shell_check/
│   ├── core.py                    # epcb2 解析、2D 几何、报告
│   ├── shell3d.py                 # STL 三维布尔检查、开口自动修复
│   ├── viz.py                     # 2D/3D 可视化
│   ├── cli.py                     # inspect / check / check3d / visual
│   ├── agent.py                   # OpenAI 兼容 Agent 循环（5 工具）
│   └── video.py                   # 由运行记录渲染视频
├── fixtures/
│   ├── opensource_reference/      # 学习开源：yendi 555 板手工复刻 + TP4056 对标
│   ├── v55_old/ v55_new/          # A/B 版 .eprj3（USB1 右移 10.16mm）
│   ├── badge_ref_old/ _new/       # 官方参考工程（301 器件）J1 移位
│   ├── shell_3d/                  # STL 壳体、修复后 STL、3D 报告与图片
│   ├── breathing_full/            # 原理图→PCB 完整工程 + project/ + manufacture/
│   └── breathing_led_555/         # 早期纯 PCB 版（对照）
├── tools/
│   ├── build_full_board.py        # 原理图→PCB 完整画板流水线
│   ├── router.py                  # 双层 A* 迷宫布线器（借鉴 lceda-pcb-layout）
│   ├── emit_routes.py             # 布线结果→画线 JS（精确焊盘端点）
│   ├── build_breathing_board.py   # 早期纯 PCB 版流水线
│   ├── make_shell_fixture.py      # 参数化 STL 壳体
│   └── make_demo_video.py         # 中文讲解视频生成
├── docs/
│   ├── board_demo.mp4             # 主演示视频
│   ├── demo.mp4 / demo_ask_user.mp4
│   ├── 报名表四段.md
│   ├── 多模型验证.md
│   └── evidence/                  # Agent 运行记录
└── tests/                         # 14 个测试
```

## 验收表

| 编号 | 目标 | 状态 |
|---|---|---|
| G1 | 从 `.eprj3` 读取器件/封装/坐标/焊盘/孔/板框 | 已实现 |
| G2 | 接口包围盒与开口四边余量 | 已实现 |
| G3 | 定位柱偏差与最小单边间隙 | 已实现 |
| G4 | 缺尺寸追问与补齐重算 | 已实现 |
| G5 | 三维 STL 装配干涉检查 | 已实现 |
| G6 | 自动修复开口并复检至 PASS | 已实现 |
| G7 | 原理图→PCB 完整闭环 + 9 网络 + 制造文件 | 已实现 |
| G8 | 双层 A* 迷宫布线（32 线/1 过孔/0 失败，连接错误归零） | 已实现 |
| G9 | 三家厂商模型跑通 Agent 工具链 | 已实现 |
| G10 | 中文讲解 + 自动录制演示视频 | 已实现 |

## 现有限制（如实说明）

- 呼吸灯板已有完整原理图与 9 个网络并导入 PCB；A* 布线 0 失败、**连接错误归零（所有网络电气连通）**，但仍有 26 处密脚焊盘↔走线间距偏小（DFM 制造余量），需密脚手动出线 + 45° 倒角（postprocess）优化；电气连接本身完全正确。
- 接口外廓按焊盘外接矩形近似（含旋转展开）。
- 三维检查中器件高度按封装关键字估计，可用 `--heights` 覆盖。
- 壳体约束需用户提供开口/定位柱尺寸。

## 许可证

MIT
