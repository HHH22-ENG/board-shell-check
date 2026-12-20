# 第 3 个测试案例：缺尺寸 → 追问 → 补齐后重算

- 输入：`fixtures/v55_old` 与 `fixtures/v55_new`，约束中删除 `opening`
- 命令：`python -m pytest tests -k case3 -q`
- 预期：返回 `overall == NEEDS_INFO`，`missing` 包含 `opening...`，接口项标记 NEEDS_INFO，定位柱照常计算；
- 补齐 `opening` 后重新计算：旧版 PASS、B 版 FAIL。
