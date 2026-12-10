---
name: 工作项
about: 协调者派给节点的一项工作（见 docs/coordinator/03-backlog.md）
title: "W-xx <标题>"
labels: []
---

## 目标
<一句话：完成后有什么不同>

## 覆盖用例 / 产出物
- [ ] `test_F_...`
- [ ] …

## 可以修改的文件
- `src/platoon/...`

## 不要做
- 不修改用例预期与 tests/e2e/harness/ 契约
- 不实现本工作项范围外的功能

## 依赖
- 依赖：#<issue>（需已合并）

## 参考
- 设计：docs/DESIGN.md §<章节>
- 场景：docs/specs/mvp-scenarios.md §<章节>
- 已知的坑：docs/coordinator/06-playbook.md P-<xx>

## 完成标准
- 上述用例由 xfail 变为 passed，其余用例无回归
- CI 绿；评审通过
