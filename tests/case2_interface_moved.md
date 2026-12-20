# 第 2 个测试案例：接口移位

- 输入：`fixtures/v55_old`（A 版）与 `fixtures/v55_new`（B 版，USB1 右移 10.16 mm），`fixtures/shell_constraints.json`
- 命令：`python -m pytest tests -k case2 -q`
- 预期：旧版 PASS；B 版 USB1 右侧超出旧壳开口 9.745 mm → FAIL；4 个定位柱仍 PASS（偏差 0 mm，可保留）。

等价 CLI 复现：

```bash
python -m board_shell_check.cli check fixtures/v55_old fixtures/v55_new \
  --shell fixtures/shell_constraints.json --md fixtures/report_case2.md --json fixtures/report_case2.json
```

退出码应为 `2`。
