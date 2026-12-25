/* 中期交流 PPT 生成脚本 —— pptxgenjs
 * 用法：在本目录执行  node build-deck.js
 * 素材：assets/（系统截图 + 图表位图），改动后重跑即可重建
 */
const pptxgen = require("pptxgenjs");

const W = 13.33, H = 7.5, M = 0.5;
// 配色：取自系统自身的墨绿主色（内容驱动，而非默认蓝）
const DARK = "0B3B36";   // 封面/收尾深底
const PRIMARY = "0E6B5C"; // 主色（墨绿）
const ACCENT = "E8622C";  // 强调色（安全/证据，仅一处使用）
const TEXT = "1F2937", MUTED = "64748B", TINT = "EEF6F3", LINE = "D7E5E0";
const FONT = "Microsoft YaHei";

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE";
pres.author = "campus-laundry";
pres.title = "校园洗衣房运营与排队系统 · 中期交流";

const shadow = () => ({ type: "outer", color: "0B3B36", blur: 7, offset: 2, angle: 60, opacity: 0.16 });
const t = (s, o) => { s.addText(o.text, Object.assign({ fontFace: FONT, margin: 0 }, o)); };

function pageNum(s, n) {
  t(s, { x: W - 1.0, y: H - 0.42, w: 0.6, h: 0.3, fontSize: 11, color: MUTED, align: "right", text: `${n} / 8` });
}
function sourceLine(s, txt) {
  t(s, { x: M, y: H - 0.46, w: 11.0, h: 0.32, fontSize: 11, color: MUTED, text: txt });
}
function title(s, txt) {
  t(s, { x: M, y: 0.42, w: W - 2 * M, h: 0.62, fontSize: 29, bold: true, color: TEXT, text: txt });
}
function card(s, x, y, w, h, fill = TINT) {
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, fill: { color: fill }, rectRadius: 0.06, line: { type: "none" }, shadow: shadow() });
}

/* ---------- 1 封面 ---------- */
let s = pres.addSlide();
s.background = { color: DARK };
t(s, { x: 0.75, y: 0.85, w: 6.9, h: 0.36, fontSize: 13.5, color: "9FC7BE", charSpacing: 2, text: "NIS3368 安全开发模型及安全编程 · 分组开发中期交流" });
t(s, { x: 0.72, y: 1.55, w: 6.9, h: 1.9, fontSize: 51, bold: true, color: "FFFFFF", text: "校园洗衣房运营\n与排队系统" });
t(s, { x: 0.75, y: 3.62, w: 6.6, h: 0.5, fontSize: 19, color: "7FD1C4", text: "三端协同的校园洗衣房设备管理与排队平台" });
t(s, { x: 0.75, y: 4.35, w: 6.6, h: 0.4, fontSize: 14, color: "9FC7BE", text: "需求分析 · 系统设计 · 编码测试阶段成果与后续规划" });
[["A", "项目经理"], ["B", "需求与设计"], ["C", "开发与部署"], ["D", "测试与安全"]].forEach(([k, v], i) => {
  const x = 0.75 + i * 1.78;
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y: 5.55, w: 1.62, h: 0.66, rectRadius: 0.09, fill: { color: "11504A" }, line: { type: "none" } });
  t(s, { x, y: 5.55, w: 1.62, h: 0.66, align: "center", valign: "middle", fontSize: 14.5, bold: true, color: "FFFFFF", text: `${k} · ${v}` });
});
t(s, { x: 0.75, y: 6.55, w: 6.0, h: 0.35, fontSize: 13, color: "9FC7BE", text: "2026 年 12 月 14 日" });
s.addImage({ path: "assets/student-devices.jpg", x: 8.35, y: 0.95, w: 4.25, h: 4.42, sizing: { type: "cover", w: 4.25, h: 4.42 } });
t(s, { x: 8.35, y: 5.47, w: 4.25, h: 0.32, fontSize: 12, color: "9FC7BE", text: "学生端：叫号确认 / 排位 / 站内通知实时可见" });
s.addNotes("开场 20 秒：一句话定位——校园洗衣房的设备运营与排队系统，三端角色。介绍组内 ABCD 分工，直接进需求。（本页约 0.5 分钟）");

/* ---------- 2 需求分析 ---------- */
s = pres.addSlide();
title(s, "需求分析：规则冻结，需求可验收");
t(s, { x: M, y: 1.12, w: 4.7, h: 0.35, fontSize: 15, bold: true, color: PRIMARY, text: "三端角色与职责边界" });
[["后勤", "全园区资产台账、楼栋授权与全局参数"],
 ["楼栋管理员", "授权楼栋的现场状态、报修与腾空确认"],
 ["学生", "仅本人排队记录：入队 / 排位 / 取消"]].forEach(([name, duty], i) => {
  const y = 1.62 + i * 1.06;
  card(s, M, y, 4.7, 0.9);
  s.addShape(pres.shapes.OVAL, { x: M + 0.22, y: y + 0.25, w: 0.4, h: 0.4, fill: { color: PRIMARY }, line: { type: "none" } });
  t(s, { x: M + 0.22, y: y + 0.25, w: 0.4, h: 0.4, align: "center", valign: "middle", fontSize: 14, bold: true, color: "FFFFFF", text: name.slice(0, 1) });
  t(s, { x: M + 0.82, y: y + 0.14, w: 3.7, h: 0.32, fontSize: 15.5, bold: true, color: TEXT, text: name });
  t(s, { x: M + 0.82, y: y + 0.47, w: 3.75, h: 0.32, fontSize: 12.5, color: MUTED, text: duty });
});
t(s, { x: M, y: 4.95, w: 4.7, h: 0.9, fontSize: 13.5, color: TEXT, valign: "middle", text: "五条滥用用例覆盖仿冒、越权、注入三类威胁，每条对策可直接进验收标准。" });
const rules = [["R1", "到号确认窗口", "10 分钟（过期即过号，检修保留剩余窗口）"], ["R2", "预计占用时长", "30 分钟，到期转「洗完待取」"], ["R3", "有效排队上限", "每人全局 1 条（检修保位也占名额）"], ["R4", "检修解散阈值", "6 小时，超时取消等待与到号"], ["Q1", "单机队列容量", "15 人（等待 + 到号计入）"], ["T1", "运营时段", "06:00–23:00，停运清空次日从零"]];
s.addTable(
  [[{ text: "编号", options: { bold: true, color: "FFFFFF", fill: { color: PRIMARY } } }, { text: "规则", options: { bold: true, color: "FFFFFF", fill: { color: PRIMARY } } }, { text: "冻结值（默认值，管理员可设）", options: { bold: true, color: "FFFFFF", fill: { color: PRIMARY } } }]]
    .concat(rules.map(r => [{ text: r[0], options: { bold: true, color: PRIMARY } }, { text: r[1] }, { text: r[2] }])),
  { x: 5.55, y: 1.42, w: 7.28, colW: [0.95, 2.1, 4.23], fontSize: 13, color: TEXT, fontFace: FONT, border: { pt: 0.75, color: LINE }, fill: { color: "FFFFFF" }, rowH: 0.58, valign: "middle", margin: 0.06 });
t(s, { x: 5.55, y: 5.55, w: 7.28, h: 0.75, fontSize: 13.5, color: TEXT, valign: "middle", text: "分歧不靠争论解决：六处争议在组会逐条拍板冻结，此后改动须重议并留痕——需求文档与代码引用同一组数字。" });
[[ "12", "功能需求 FR-01~12" ], ["13", "安全需求 SEC-REQ-01~13"], ["5", "滥用用例 M-01~05"], ["10", "威胁条目 T-01~10"]].forEach(([n, label], i) => {
  const x = M + i * 3.12;
  t(s, { x, y: 6.05, w: 2.9, h: 0.55, fontSize: 32, bold: true, color: PRIMARY, text: n });
  t(s, { x, y: 6.62, w: 2.9, h: 0.3, fontSize: 12, color: MUTED, text: label });
});
sourceLine(s, "来源：组会决议《2026-12-03 首周规则冻结》 · SRS v2（docs/需求规格说明书.md） · 用例图源 docs/diagrams/use-cases.puml");
pageNum(s, 2);
s.addNotes("约 1.5 分钟。讲三端边界一句带过；规则表挑 R3（全局一条）与 R4（6 小时解散）讲为什么——防囤号、防无限保位。强调「冻结机制」：数字有唯一权威来源。");

/* ---------- 3 系统设计 ---------- */
s = pres.addSlide();
title(s, "系统设计：分层架构，安全决策有落点");
// 原生组件图（语义对应 docs/diagrams/components.puml）
const bx = (x, y, w, h, txt, primary, dashed) => {
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.05,
    fill: { color: primary ? PRIMARY : "FFFFFF" },
    line: dashed ? { color: PRIMARY, width: 1, dashType: "dash" } : { color: primary ? PRIMARY : "B9D8D0", width: primary ? 0 : 1.25 } });
  t(s, { x: x + 0.05, y, w: w - 0.1, h, align: "center", valign: "middle", fontSize: 12, bold: true, color: primary ? "FFFFFF" : TEXT, text: txt });
};
const arrow = (x, y, w, h, flipV, dashed) => s.addShape(pres.shapes.LINE, { x, y, w, h, flipV: !!flipV,
  line: Object.assign({ color: PRIMARY, width: 1.5, endArrowType: "triangle" }, dashed ? { dashType: "dash" } : {}) });
s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 2.15, y: 1.5, w: 5.15, h: 3.1, rectRadius: 0.06, fill: { color: "FFFFFF", transparency: 100 }, line: { color: PRIMARY, width: 1.25, dashType: "dash" } });
t(s, { x: 2.32, y: 1.56, w: 3.0, h: 0.3, fontSize: 12, bold: true, color: PRIMARY, text: "Django 应用" });
bx(0.6, 2.45, 1.15, 1.0, "浏览器", true);
bx(2.45, 1.98, 2.35, 0.6, "账号与角色\naccounts");
bx(2.45, 2.78, 2.35, 0.6, "设备与现场操作\ninventory");
bx(2.45, 3.58, 2.35, 0.6, "排队与排位\nqueues");
bx(5.05, 2.78, 2.05, 0.6, "Django ORM\n数据访问收口", true);
bx(5.05, 3.58, 1.95, 0.6, "通知与定时\n目标 #9 #11", false, true);
bx(7.5, 2.78, 1.3, 0.6, "MySQL\n8.0");
arrow(1.75, 2.28, 0.7, 0.67, true);
arrow(1.75, 2.95, 0.7, 0.13);
arrow(1.75, 2.95, 0.7, 0.93);
arrow(3.55, 2.58, 1.65, 0.2);
arrow(4.8, 3.08, 0.25, 0);
arrow(4.8, 3.38, 0.25, 0.5, true);
arrow(6.07, 3.38, 0, 0.2, true, true);
arrow(7.1, 3.08, 0.4, 0);
t(s, { x: M, y: 4.85, w: 8.3, h: 0.32, fontSize: 11.5, color: MUTED, text: "组件图：业务组件依赖 accounts 角色判定，数据访问全部收口 ORM，依赖单向禁止跨层直连" });
t(s, { x: 9.2, y: 1.42, w: 3.63, h: 0.35, fontSize: 15, bold: true, color: PRIMARY, text: "四条公共安全设计决策" });
[["数据访问收口 ORM", "禁止拼 SQL，注入从架构层断掉"],
 ["状态变更只走服务函数", "视图不得直改状态，事务内重检"],
 ["每人全局 1 条有效排队", "生成列 + 唯一约束，数据库兜底"],
 ["关键操作与审计同事务", "操作留痕与业务变更同生共死"]].forEach(([h, d], i) => {
  const y = 1.88 + i * 0.82;
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 9.2, y: y + 0.02, w: 0.38, h: 0.38, rectRadius: 0.08, fill: { color: PRIMARY }, line: { type: "none" } });
  t(s, { x: 9.2, y: y + 0.02, w: 0.38, h: 0.38, align: "center", valign: "middle", fontSize: 14, bold: true, color: "FFFFFF", text: String(i + 1) });
  t(s, { x: 9.72, y, w: 3.15, h: 0.3, fontSize: 14, bold: true, color: TEXT, text: h });
  t(s, { x: 9.72, y: y + 0.32, w: 3.15, h: 0.42, fontSize: 11.5, color: MUTED, text: d });
});
[["类图映射代码", "11 表 82 字段冻结成数据字典，类图与 models.py 一一对应"], ["时序图含安全点", "登录时序含 CSRF / ORM 参数化 / PBKDF2 / 会话轮换 / 统一错误提示"], ["图源码全部入库", "9 组 .puml + svg 入库 docs/diagrams/，改图走 PR 评审"]].forEach(([h, d], i) => {
  const x = M + i * 4.205;
  card(s, x, 5.35, 3.92, 1.25);
  t(s, { x: x + 0.26, y: 5.56, w: 3.45, h: 0.34, fontSize: 14.5, bold: true, color: PRIMARY, text: h });
  t(s, { x: x + 0.26, y: 5.92, w: 3.45, h: 0.6, fontSize: 11.5, color: TEXT, text: d });
});
sourceLine(s, "来源：SDD（docs/设计说明书.md）· 组件图源 docs/diagrams/components.puml · 数据字典（11 表 82 字段）");
pageNum(s, 3);
s.addNotes("约 1 分钟。指组件图讲依赖方向单向、ORM 收口；右侧四条决策各念标题即可，细节留给证据链页。");

/* ---------- 4 威胁建模 ---------- */
s = pres.addSlide();
title(s, "威胁建模：STRIDE 六类全覆盖，对策落到文件");
s.addImage({ path: "../../docs/threat/dfd-level1.png", x: M, y: 1.4, w: 7.4, h: 3.79 });
t(s, { x: M, y: 5.24, w: 7.4, h: 0.3, fontSize: 11.5, color: MUTED, text: "一层数据流图：3 外部实体 · 8 加工 · 5 存储 · 29 条数据流，红色虚线为服务端信任边界" });
t(s, { x: 8.25, y: 1.45, w: 4.58, h: 0.85, fontSize: 38, bold: true, color: PRIMARY, text: "156 → 10" });
t(s, { x: 8.25, y: 2.32, w: 4.58, h: 0.55, fontSize: 13, color: MUTED, text: "脚本从 DFD 生成候选 → 人工分诊（裁 / 并 / 深）→ 定稿 10 条" });
card(s, 8.25, 3.05, 4.58, 2.0);
t(s, { x: 8.52, y: 3.28, w: 4.0, h: 0.34, fontSize: 14.5, bold: true, color: PRIMARY, text: "状态列 = 编码任务清单" });
t(s, { x: 8.52, y: 3.66, w: 4.0, h: 1.2, fontSize: 12, color: TEXT, text: "每条威胁：场景 → 设计对策 → 代码文件 → 测试状态，全部有落点。10 条中 9 条本地通过，登录限流（T-01）已实现；仅人工调队审计（T-06）待补。" });
[["S", "仿冒", 1], ["T", "篡改", 4], ["R", "抵赖", 1], ["I", "信息泄露", 2], ["D", "拒绝服务", 1], ["E", "权限提升", 1]].forEach(([k, name, n], i) => {
  const x = M + i * 2.055;
  card(s, x, 6.05, 1.93, 0.72, "FFFFFF");
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: x + 0.13, y: 6.2, w: 0.42, h: 0.42, rectRadius: 0.08, fill: { color: PRIMARY }, line: { type: "none" } });
  t(s, { x: x + 0.13, y: 6.2, w: 0.42, h: 0.42, align: "center", valign: "middle", fontSize: 15, bold: true, color: "FFFFFF", text: k });
  t(s, { x: x + 0.66, y: 6.14, w: 1.24, h: 0.3, fontSize: 12.5, bold: true, color: TEXT, text: name });
  t(s, { x: x + 0.66, y: 6.45, w: 1.24, h: 0.26, fontSize: 11, color: MUTED, text: `${n} 条` });
});
sourceLine(s, "来源：docs/threat/（threats.csv 定稿 10 条 · 候选 156 行由 tools/gen_threat_ws.py 从 DFD 生成）");
pageNum(s, 4);
s.addNotes("约 1.5 分钟。DFD 讲「一条数据流就是一个攻击面」；STRIDE 六格证明无漏类；156→10 讲人工分诊方法论。与下一页证据链呼应。");

/* ---------- 5 编码成果 ---------- */
s = pres.addSlide();
title(s, "编码实现：三端可运行，现场可演示");
s.addImage({ path: "assets/student-devices.jpg", x: M, y: 1.4, w: 3.95, h: 4.11, sizing: { type: "cover", w: 3.95, h: 4.11 } });
t(s, { x: M, y: 5.62, w: 3.95, h: 0.32, fontSize: 12.5, bold: true, color: TEXT, text: "学生端：已叫号待确认，10 分钟窗口倒计时" });
t(s, { x: M, y: 5.95, w: 3.95, h: 0.55, fontSize: 11.5, color: MUTED, text: "「确认使用」取得使用权；过期自动顺延下一位，不占他人资格" });
s.addImage({ path: "assets/manager-devices.jpg", x: 4.7, y: 1.4, w: 3.95, h: 4.11, sizing: { type: "cover", w: 3.95, h: 4.11 } });
t(s, { x: 4.7, y: 5.62, w: 3.95, h: 0.32, fontSize: 12.5, bold: true, color: TEXT, text: "管理员端：仅授权楼栋设备" });
t(s, { x: 4.7, y: 5.95, w: 3.95, h: 0.55, fontSize: 11.5, color: MUTED, text: "检修机可「核实恢复」；越楼请求 403、数据零变化（有断言）" });
t(s, { x: 8.9, y: 1.42, w: 3.93, h: 0.34, fontSize: 14.5, bold: true, color: PRIMARY, text: "演示业务链" });
[["后勤建台账","登记页 + 园区→楼栋→洗衣房→设备"], ["管理员运维","报修 / 恢复 / 上下线 / 腾空"], ["学生入队","全局唯一名额"], ["叫号与确认","10 分钟窗口内取得使用权"], ["跨楼请求 403","越权当场拦截"]].forEach(([h, d], i) => {
  const y = 1.9 + i * 0.84;
  const isLast = i === 4;
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 8.9, y, w: 3.93, h: 0.7, rectRadius: 0.07, fill: { color: isLast ? ACCENT : TINT }, line: { type: "none" }, shadow: shadow() });
  t(s, { x: 9.1, y: y + 0.07, w: 3.6, h: 0.28, fontSize: 12.5, bold: true, color: isLast ? "FFFFFF" : TEXT, text: h });
  t(s, { x: 9.1, y: y + 0.37, w: 3.6, h: 0.26, fontSize: 10.5, color: isLast ? "FFE3D3" : MUTED, text: d });
});
t(s, { x: 8.9, y: 6.2, w: 3.93, h: 0.7, fontSize: 11.5, color: MUTED, text: "叫号、确认、站内通知、营业时段已全部上线（#14 / #9 / #11）" });
sourceLine(s, "运行环境：Django 5.2 · Bootstrap · SQLite 开发 / MySQL 8.0 验收");
pageNum(s, 5);
s.addNotes("约 1 分钟。现场按业务链走一遍（或播录屏）；重点停在最后一步：拿管理员会话请求他楼设备，页面 403——为下一页证据链做铺垫。");

/* ---------- 6 测试成果 ---------- */
s = pres.addSlide();
title(s, "测试与质量：83 条自动化测试全绿");
[[ "83", "自动化测试", "SQLite 下 79 过 + 4 条并发转真机"], ["78/78", "MySQL 8.0 真机", "双连接并发场景全部通过"], ["0", "Bandit 高危告警", "静态扫描 39 个源文件"], ["38", "验收用例矩阵", "28 功能 + 8 安全 + 2 并发"]].forEach(([n, label, sub], i) => {
  const x = M + i * 3.12;
  card(s, x, 1.45, 2.9, 2.05, i === 1 ? TINT : "FFFFFF");
  t(s, { x: x + 0.25, y: 1.72, w: 2.45, h: 0.85, fontSize: 44, bold: true, color: i === 1 ? ACCENT : PRIMARY, text: n });
  t(s, { x: x + 0.25, y: 2.62, w: 2.45, h: 0.32, fontSize: 14, bold: true, color: TEXT, text: label });
  t(s, { x: x + 0.25, y: 2.95, w: 2.45, h: 0.45, fontSize: 11, color: MUTED, text: sub });
});
t(s, { x: M, y: 3.95, w: 7.0, h: 0.4, fontSize: 15, bold: true, color: PRIMARY, text: "并发与安全：真机证据" });
[["并发双连接实测", "同一学生并发入队仅 1 条成功；两人争最后名额仅 1 人入队（C-01 / F-19）；叫号分配与确认并发 C-02 亦通过——SQLite 不支持的行锁在 MySQL 8.0 上逐条验证"],
 ["登录与输入输出回归", "会话轮换 · CSRF 强制 · 统一错误提示 · 5 次失败锁定 10 分钟 · 筛选值 ORM 绑定实证（S-05）· 名称转义断言（S-06）· 越权 403 同时断言数据库零变化"]].forEach(([h, d], i) => {
  const y = 4.45 + i * 1.12;
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: M, y: y + 0.06, w: 0.34, h: 0.34, rectRadius: 0.07, fill: { color: PRIMARY }, line: { type: "none" } });
  t(s, { x: M, y: y + 0.06, w: 0.34, h: 0.34, align: "center", valign: "middle", fontSize: 12, bold: true, color: "FFFFFF", text: String(i + 1) });
  t(s, { x: M + 0.52, y, w: 12.0, h: 0.34, fontSize: 14.5, bold: true, color: TEXT, text: h });
  t(s, { x: M + 0.52, y: y + 0.36, w: 12.0, h: 0.62, fontSize: 12.5, color: MUTED, text: d });
});
t(s, { x: M, y: 6.6, w: 12.3, h: 0.34, fontSize: 12.5, color: MUTED, text: "进行中：ZAP 候选版 HTTPS 复扫（#35，阶段报告高危 0）；云上按最新提交复跑候选验收（#19）" });
sourceLine(s, "来源：test/中期交流测试素材.md · test/bandit.html · 排队验收记录（MySQL 8.0.46 容器实测）");
pageNum(s, 6);
s.addNotes("约 1 分钟。念四个数字即可，重点讲「为什么 40/40 要真机」：SQLite 没有行锁，并发正确性必须在部署同款数据库验证。");

/* ---------- 7 证据链 ---------- */
s = pres.addSlide();
title(s, "安全证据链：一条编号走到底");
t(s, { x: M, y: 1.15, w: 12.3, h: 0.38, fontSize: 15, color: TEXT, text: "以「跨楼栋越权」为例——从需求阶段的攻击假设，到可复现的测试结论：" });
[["滥用用例 M-02", "楼栋管理员尝试操作非授权楼栋的设备", PRIMARY],
 ["威胁 T-02", "权限提升 · 高风险（越楼操作影响他人）", PRIMARY],
 ["SEC-REQ-03", "每次管理写入校验角色 + 目标 + 楼栋归属", PRIMARY],
 ["代码落点", "inventory/services.py · operate_device()", PRIMARY],
 ["测试 F-05 / S-02", "本楼成功且留审计；跨楼 403、数据零变化", ACCENT]].forEach(([tag, body, c], i) => {
  const x = M + i * 2.47, w = 2.16;
  card(s, x, 2.05, w, 2.75, i === 4 ? "FDF1EA" : "FFFFFF");
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: x + 0.17, y: 2.28, w: w - 0.34, h: 0.5, rectRadius: 0.08, fill: { color: c }, line: { type: "none" } });
  t(s, { x: x + 0.17, y: 2.28, w: w - 0.34, h: 0.5, align: "center", valign: "middle", fontSize: 12.5, bold: true, color: "FFFFFF", text: tag });
  t(s, { x: x + 0.2, y: 2.98, w: w - 0.4, h: 1.65, fontSize: 12, color: TEXT, text: body });
  if (i < 4) s.addShape(pres.shapes.RIGHT_ARROW, { x: x + w + 0.03, y: 3.15, w: 0.25, h: 0.34, fill: { color: LINE }, line: { type: "none" } });
});
t(s, { x: M, y: 5.05, w: 12.3, h: 0.4, fontSize: 16, bold: true, color: TEXT, text: "同一编号贯穿 SRS → 威胁表 → SDD → 代码 → 测试报告，任一环节可回溯、可重放" });
[["SRS v2 附录", "FR ↔ SEC-REQ ↔ M/T ↔ 用例 四向追踪表"], ["threats.csv", "T-02 行含场景、对策与落点"], ["test_device_views.py", "同账号正反双路径断言"], ["设备模型验收记录", "403 与审计计数执行留痕"]].forEach(([h, d], i) => {
  const x = M + i * 3.12;
  t(s, { x, y: 5.7, w: 2.95, h: 0.32, fontSize: 13, bold: true, color: PRIMARY, text: h });
  t(s, { x, y: 6.03, w: 2.95, h: 0.55, fontSize: 11.5, color: MUTED, text: d });
});
sourceLine(s, "来源：SRS v2 §4 / 附录 · threats.csv T-02 · src/inventory/services.py · test/test_device_views.py");
pageNum(s, 7);
s.addNotes("约 1 分钟，本页是安全课程的「方法论名片」。逐节点念编号，最后指最右橙卡：结论已自动化回归，每次提交防倒退。");

/* ---------- 8 总结与规划 ---------- */
s = pres.addSlide();
s.background = { color: DARK };
t(s, { x: M, y: 0.5, w: 12.3, h: 0.7, fontSize: 33, bold: true, color: "FFFFFF", text: "总结与后续规划" });
t(s, { x: M, y: 1.5, w: 5.9, h: 0.36, fontSize: 15, bold: true, color: "7FD1C4", text: "中期已达成的四个基线" });
[["规则基线", "R/Q/T 十二项规则组会冻结，唯一权威来源"],
 ["文档基线", "SRS v2 · SDD · 威胁建模报告 · 9 组图源码入库"],
 ["代码基线", "三端主链可演示 · 40 条自动化测试全绿"],
 ["质量基线", "Bandit 0 高危 · 越权 403 有断言 · 审计留痕"]].forEach(([h, d], i) => {
  const y = 2.05 + i * 1.08;
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: M, y: y + 0.03, w: 0.36, h: 0.36, rectRadius: 0.08, fill: { color: "11504A" }, line: { type: "none" } });
  t(s, { x: M, y: y + 0.03, w: 0.36, h: 0.36, align: "center", valign: "middle", fontSize: 12, bold: true, color: "7FD1C4", text: String(i + 1) });
  t(s, { x: M + 0.55, y, w: 5.3, h: 0.34, fontSize: 15.5, bold: true, color: "FFFFFF", text: h });
  t(s, { x: M + 0.55, y: y + 0.37, w: 5.3, h: 0.55, fontSize: 12, color: "BFE0D8", text: d });
});
t(s, { x: 6.9, y: 1.5, w: 5.9, h: 0.36, fontSize: 15, bold: true, color: "7FD1C4", text: "里程碑" });
[["12/14", "中期交流（本报告）", "5–8 分钟 · 三端演示 + 证据链"],
 ["至 12/24", "功能与部署收尾", "云上候选版复跑（#19）· HTTPS 复扫（#35）· 人工调队补齐 · 终版文档组装"],
 ["12/28–31", "终期汇报", "可运行系统 · 测试报告 · Bandit / ZAP 高危清零 · 部署基线与应急演练 · 上线演示"]].forEach(([d, h, sub], i) => {
  const y = 2.05 + i * 1.42;
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 6.9, y: y + 0.08, w: 1.25, h: 0.5, rectRadius: 0.09, fill: { color: i === 2 ? ACCENT : "11504A" }, line: { type: "none" } });
  t(s, { x: 6.9, y: y + 0.08, w: 1.25, h: 0.5, align: "center", valign: "middle", fontSize: 13, bold: true, color: "FFFFFF", text: d });
  t(s, { x: 8.35, y, w: 4.45, h: 0.34, fontSize: 15.5, bold: true, color: "FFFFFF", text: h });
  t(s, { x: 8.35, y: y + 0.37, w: 4.45, h: 0.9, fontSize: 12, color: "BFE0D8", text: sub });
  if (i < 2) s.addShape(pres.shapes.LINE, { x: 7.5, y: y + 0.62, w: 0, h: 0.86, line: { color: "2C6B60", width: 1.5 } });
});
s.addShape(pres.shapes.LINE, { x: M, y: 6.55, w: 12.33, h: 0, line: { color: "1E5750", width: 1 } });
t(s, { x: M, y: 6.75, w: 12.3, h: 0.35, fontSize: 12, color: "BFE0D8", text: "AI 使用说明：本项目中 AI 辅助产出一律作为候选，经人工评审定稿，编号全程可追溯（课程 AI 使用声明）" });
s.addNotes("约 1 分钟。左侧四基线收束全场；右侧三个节点念日期与交付物。结尾一句：所有材料在仓库 docs/ 可查，欢迎提问。");

pres.writeFile({ fileName: "中期交流PPT.pptx" }).then(() => console.log("OK -> 中期交流PPT.pptx"));
