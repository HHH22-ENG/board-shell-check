# 开源对标与 AI 复刻：Cyclone-92 TP4056 充电保护板

> 按用户要求"去 GitHub 上找开源的抄作业"。我们没有闭门造车，而是找了一块经过验证的成熟开源板，
> 用 AI 解析其真实工程数据并在嘉立创 EDA 专业版里复刻，把它的设计语言学到手。

## 标杆来源

- 工程：[Cyclone-92 / TP4056-LiPo-charger-with-DW01A-and-FS8205A-MOSFET-protection](https://github.com/Cyclone-92/TP4056-LiPo-charger-with-DW01A-and-FS8205A-MOSFET-protection)
- 原件已归档在 `fixtures/opensource_reference/cyclone92_tp4056/`（`.kicad_pcb` / `.kicad_sch` / 3D 渲染图）
- 说明：该仓库未附带 LICENSE 文件；此处仅作竞赛学习/对标引用，注明原作者，不用于商业用途。

## 开源板的真实参数（AI 解析 `.kicad_pcb` 得到）

| 指标 | 实测值 |
|---|---|
| 板框 | 22.98 × 15.64 mm |
| 器件 | 18 个（0603 阻容、TP4056 ESOP-8、FS8205A、DW01 SOT-23-6、USB-C 6P、LED、测试点） |
| 走线 | 133 段（顶层 129 / 底层 4） |
| 过孔 | 4 个（0.6mm 外径 / 0.3mm 孔径） |
| 线宽 | 0.2mm（7.87mil），电源与信号靠铜皮宽度和铺铜区分 |
| 铺铜 | 1 个局部地铜区，不铺整板实铜遮线 |

## 值得学习的设计语言（"抄作业"抄的是什么）

1. **45°/135° 斜切转角**：走线大量使用斜切，不再是生硬的直角网格。
2. **功能分区**：Type-C 在板左缘 → TP4056/FS8205A/DW01 居中 → BAT/OUT 焊盘在右缘，信号流单向。
3. **电源宽、信号细**：两级线宽拉开层次，电源/电池回路加宽。
4. **单面优先**：129/133 段走顶层，背面近乎全空，只 4 个过孔。
5. **不铺整板实铜**：走线走在阻焊底上，清晰可辨，不被红色铜皮遮住。
6. **丝印完整**：位号 + 参数值 + 网络名（+5V/BAT+/OUT+）就近标注。

## AI 复刻结果

用 `tools/parse_kicad_reference.py` 解析开源板 → `tools/replicate_reference.py` 做坐标映射 →
`tools/emit_reference_js.py` + `tools/build_reference_replica.py` 在嘉立创 EDA 专业版里落盘。

复刻板实测：

- **132/133 段走线成功落盘**（1 段为重复段跳过），4 个过孔全部成功
- 走线拓扑、45° 斜切、功能分区、线宽分级全部保留
- 复刻板 DRC 仅 20 项（Track to Via / Hole to Track，坐标映射舍入误差），**无连接错误、无 SMD Pad to Track**
- 截图：`replication/replica_pcb.png`（可见大量 45° 斜切、走线成束、分区清晰）

对比我自己手搓的板：手搓板是直角网格 + 26 处 SMD Pad to Track；复刻开源板直接拿到工程级走线语言。
这就是"站在开源肩膀上"的价值。

![复刻板](replication/replica_pcb.png)

## 复用脚本

```bash
python tools/parse_kicad_reference.py --json fixtures/opensource_reference/cyclone92_tp4056/reference_data.json \
    --md fixtures/opensource_reference/cyclone92_tp4056/REFERENCE.md
python tools/replicate_reference.py
python tools/emit_reference_js.py
python tools/build_reference_replica.py   # 需 EDA CLI + OFFLINE 模式
```
