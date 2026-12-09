# 中期交流材料（12/14 · 每组 5–8 分钟）

## 文件

- `中期交流PPT.pptx` —— 8 页汇报稿（附演讲者备注与计时提示）
- `build-deck.js` —— 生成脚本，改内容后可一键重建
- `assets/` —— 版面素材：系统截图与图表位图

## 重建方法

```bash
npm install -g pptxgenjs   # 一次性
cd release/中期交流 && node build-deck.js
```

## 素材来源（全部真实、可复现）

| 素材 | 来源 |
|---|---|
| student-devices.jpg / manager-devices.jpg | 演示环境 127.0.0.1:8000 实拍（student1 / manager_a 登录态，1440×1500 视口） |
| logistics-dashboard.jpg / manager-dashboard.jpg | 同上（后勤与楼栋管理员工作台） |
| use-cases.jpg | docs/diagrams/use-cases.svg 渲染 |
| DFD（第 4 页直接引用） | docs/threat/dfd-level1.png |
| 组件图（第 3 页） | 按 docs/diagrams/components.puml 语义用原生图形重绘（保证投影可读） |

## 汇报前待办

- [ ] 全组过一遍演讲者备注（视图 → 备注页），按 6.5–7 分钟排练一轮
- [ ] 第 5 页演示：现场跑业务链或准备录屏兜底（服务：`python src/manage.py runserver`；演示账号 logistics / manager_a / student1，口令 demo-123456）
- [ ] 若 #14 在 12/13 前合并，第 5 页演示链可延长到「叫号 → 确认」，右侧备注卡同步删去
- [ ] ZAP（#35）出结果后，第 6 页「进行中」一行可改为实际扫描结论
- [ ] 12/13 23:59 前确认 Canvas「中期交流PPT」作业是否需要上传（以老师最新通知为准）
