# 第 1 个测试案例：原版对照

- 输入：`fixtures/v55_old`（A 版）×2，`fixtures/shell_constraints.json`
- 命令：`python -m pytest tests -k case1 -q`
- 预期：`overall == PASS`，USB1 最小余量 0.415 mm（右侧）≥ 0.3 mm；4 个定位柱偏差 0 mm。

等价 CLI 复现：

```bash
python -m board_shell_check.cli check fixtures/v55_old fixtures/v55_old \
  --shell fixtures/shell_constraints.json
```

退出码应为 `0`。
