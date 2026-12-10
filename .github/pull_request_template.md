Closes #<issue>

## 做了什么
<一两句话；对应的工作项 W-xx 与功能点 ID>

## 红灯证据
<每个覆盖用例在实现前的失败输出（最后几行），应能看出是"未实现">

## 绿灯证据
```
pytest -q                       → <汇总行>
PLATOON_PENDING=xfail pytest -q → <汇总行>
```

## 偏离设计
无 / <偏离点与理由>

## 契约、FEATURES、场景的修改
无 / <内容，以及协调者批准的链接>

## 自查
- [ ] 没有修改用例预期和 tests/e2e/harness/
- [ ] 未实现的部分仍抛 NotImplementedError
- [ ] 没有引入非确定性（多线程改状态、uuid 作 ID、时间参与逻辑分支）
- [ ] ruff、mypy、check_trace 通过
- [ ] 没有提交密钥或本地路径
