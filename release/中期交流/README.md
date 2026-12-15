# 中期交流材料（12/14 · 每组 5–8 分钟）

## 文件

- `8组中期交流.pptx` —— 最终提交版（交大模板，8 页，附演讲者备注与计时提示）
- `build-deck-sjtu.py` —— 交大模板版脚本：读取 `build-deck.js` 的内容与坐标，套用交大模板（模板路径为本地绝对路径）
- `build-deck.js` —— 绿色原版生成脚本（pptxgenjs），改内容后重建
- `assets/` —— 版面素材：系统截图与图表位图
- `preview/` —— 渲染核对图（本地生成，不入库）

## 重建方法

```bash
npm install -g pptxgenjs   # 一次性
cd release/中期交流 && node build-deck.js   # 生成绿色原版 中期交流PPT.pptx
python build-deck-sjtu.py                    # 套交大模板，生成交大模板版
```

## 素材来源（全部真实、可复现）

| 素材 | 来源 |
|---|---|
| student-devices.jpg / manager-devices.jpg / logistics-devices.jpg | 演示环境 127.0.0.1:8000 实拍（学生 / 楼栋管理员 / 后勤登录态） |
| card-student.png / card-manager.png / logistics-end-crop.png | 第 5 页三端界面卡片裁切 |
| logistics-dashboard.jpg / manager-dashboard.jpg | 同上（后勤与楼栋管理员工作台） |
| use-cases.jpg | docs/diagrams/use-cases.svg 渲染 |
| DFD（第 4 页） | docs/threat/dfd-level1.png（交大模板版改为原生图形重绘） |
| 组件图（第 3 页） | 按 docs/diagrams/components.puml 语义用原生图形重绘（保证投影可读） |

## 状态

- [x] 12/14 中期交流汇报完成；最终稿与 `main@02fcb60` 口径一致（93 条测试 / 43 条矩阵 / 10 条威胁本地通过 / 11 表 84 字段 / 48 个源文件 Bandit 0 告警）
- [x] 12/13：人工调队（PR #47）合并，威胁 10/10 本地通过；PPT 数字同步（93 条 / 43 条 / 10/10）
- [x] 12/12：#14/#9/#11 已合并，演示链含叫号确认；截图与数字已刷新
- [x] 12/11：ZAP 阶段报告已归档（高危 0，CSP 已修复），第 6 页已更新

演示环境账号 demo_logistics / demo_manager / demo_student / demo_student2，口令 demo-123456；`python src/manage.py seed_demo` 一键重建，`advance_queues` 推进叫号。
