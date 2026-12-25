# -*- coding: utf-8 -*-
"""生成终期汇报 PPT 初稿（采用《4.深海金芒-许歆瑶》模板）。

用法：python build-final-deck.py
输入：4.深海金芒-许歆瑶模板 + 仓库图表/截图（docs/images/check-deploy-f09b41e.png）
输出：release/终期汇报/终期汇报PPT_v1.pptx（12 页正文 + 1 页备份）
"""
import os
from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.oxml.ns import qn

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
TEMPLATE = r'D:\前P盘\SJTU\交大PPT模版\交大PPT模版\4.深海金芒-许歆瑶.pptx'
OUT = os.path.join(HERE, '终期汇报PPT_v1.pptx')
CHECK_IMG = os.path.join(ROOT, 'docs', 'images', 'check-deploy-f09b41e.png')

W, H, M = 13.333, 7.5, 0.5
FONT = 'Microsoft YaHei'

RED = RGBColor(0x00, 0x3F, 0x98)
DARKRED = RGBColor(0x00, 0x2A, 0x66)
DARK = RGBColor(0x1B, 0x1C, 0x21)
MUTED = RGBColor(0x59, 0x59, 0x59)
TINT = RGBColor(0xEE, 0xF4, 0xFC)
LINE = RGBColor(0xD7, 0xDE, 0xE9)
BOXLINE = RGBColor(0xC9, 0xD4, 0xE2)
ORANGE = RGBColor(0xB0, 0x86, 0x45)
ORANGE_TINT = RGBColor(0xFB, 0xF5, 0xE9)
ORANGE_DESC = RGBColor(0xFF, 0xF8, 0xEC)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
PINK = RGBColor(0xDC, 0xE8, 0xFA)
GREEN = RGBColor(0x8A, 0x6A, 0x2F)
GREEN_TINT = RGBColor(0xFA, 0xF3, 0xE4)
SHADOW_CLR = '0A2A5E'
TOTAL = 12


def style_run(run, size, bold=False, color=DARK, spc=None):
    f = run.font
    f.size = Pt(size)
    f.bold = bold
    f.color.rgb = color
    f.name = FONT
    rPr = run._r.get_or_add_rPr()
    for tag in ('a:ea', 'a:cs'):
        el = rPr.find(qn(tag))
        if el is None:
            el = etree.SubElement(rPr, qn(tag))
        el.set('typeface', FONT)
    if spc is not None:
        rPr.set('spc', str(int(round(spc * 100))))


def _para(p, align):
    p.alignment = align
    pPr = p._p.get_or_add_pPr()
    pPr.set('marL', '0')
    pPr.set('indent', '0')
    if pPr.find(qn('a:buNone')) is None:
        etree.SubElement(pPr, qn('a:buNone'))


def t(slide, x, y, w, h, text, size, bold=False, color=DARK,
      align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.MIDDLE, spc=None):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    for i, line in enumerate(str(text).split('\n')):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        _para(p, align)
        r = p.add_run()
        r.text = line
        style_run(r, size, bold, color, spc)
    return box


def add_shadow(shape, alpha=16000, blur=88900, dist=25400, direction=3600000):
    spPr = shape._element.spPr
    for e in spPr.findall(qn('a:effectLst')):
        spPr.remove(e)
    xml = (
        '<a:effectLst xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        '<a:outerShdw sx="100000" sy="100000" kx="0" ky="0" algn="bl" rotWithShape="0" '
        'blurRad="%d" dist="%d" dir="%d">'
        '<a:srgbClr val="%s"><a:alpha val="%d"/></a:srgbClr>'
        '</a:outerShdw></a:effectLst>' % (blur, dist, direction, SHADOW_CLR, alpha)
    )
    spPr.append(etree.fromstring(xml))


def rrect(slide, x, y, w, h, fill=None, radius=0.06, line=None, line_w=1.0,
          shadow=False, dashed=False):
    shp = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE,
                                 Inches(x), Inches(y), Inches(w), Inches(h))
    shp.adjustments[0] = radius / min(w, h)
    if fill is None:
        shp.fill.background()
    else:
        shp.fill.solid()
        shp.fill.fore_color.rgb = fill
    if line is None:
        shp.line.fill.background()
    else:
        shp.line.color.rgb = line
        shp.line.width = Pt(line_w)
        if dashed:
            shp.line._get_or_add_ln().append(etree.fromstring(
                '<a:prstDash xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
                ' val="dash"/>'))
    if shadow:
        add_shadow(shp)
    return shp


def card(slide, x, y, w, h, fill=TINT):
    return rrect(slide, x, y, w, h, fill=fill, radius=0.06, shadow=True)


def chip(slide, x, y, w, h, text, fill=RED, size=14, color=WHITE, bold=True,
         radius=0.08):
    shp = rrect(slide, x, y, w, h, fill=fill, radius=radius)
    tf = shp.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    _para(p, PP_ALIGN.CENTER)
    r = p.add_run()
    r.text = text
    style_run(r, size, bold, color)
    return shp


def oval(slide, x, y, w, h, fill):
    shp = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y),
                                 Inches(w), Inches(h))
    shp.fill.solid()
    shp.fill.fore_color.rgb = fill
    shp.line.fill.background()
    return shp


def line_shape(slide, x, y, w, h, flip_v=False, color=RED, width=1.5,
               dashed=False, arrow=True):
    x1, y1 = x, (y + h if flip_v else y)
    x2, y2 = x + w, (y if flip_v else y + h)
    cxn = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,
                                     Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    cxn.line.color.rgb = color
    cxn.line.width = Pt(width)
    ln = cxn.line._get_or_add_ln()
    if dashed:
        ln.append(etree.fromstring(
            '<a:prstDash xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
            ' val="dash"/>'))
    if arrow:
        ln.append(etree.fromstring(
            '<a:tailEnd xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
            ' type="triangle"/>'))
    return cxn


def right_arrow(slide, x, y, w, h, fill):
    shp = slide.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(x), Inches(y),
                                 Inches(w), Inches(h))
    shp.fill.solid()
    shp.fill.fore_color.rgb = fill
    shp.line.fill.background()
    return shp


def add_pic_natural(slide, path, x, y, w, border=True):
    iw, ih = Image.open(path).size
    h = w * ih / iw
    pic = slide.shapes.add_picture(path, Inches(x), Inches(y), Inches(w), Inches(h))
    if border:
        pic.line.color.rgb = LINE
        pic.line.width = Pt(0.75)
    return pic


def set_cell_borders(cell, color, width_pt=0.75):
    tcPr = cell._tc.get_or_add_tcPr()
    w = str(int(width_pt * 12700))
    for tag in ('a:lnB', 'a:lnT', 'a:lnR', 'a:lnL'):
        for e in tcPr.findall(qn(tag)):
            tcPr.remove(e)
        xml = (
            '<%s xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
            'w="%s" cap="flat" cmpd="sng" algn="ctr">'
            '<a:solidFill><a:srgbClr val="%s"/></a:solidFill>'
            '<a:prstDash val="solid"/><a:round/>'
            '<a:headEnd type="none" w="med" len="med"/>'
            '<a:tailEnd type="none" w="med" len="med"/></%s>'
            % (tag, w, '%02X%02X%02X' % (color[0], color[1], color[2]), tag)
        )
        tcPr.insert(0, etree.fromstring(xml))


def add_table(slide, rows, x, y, col_w, row_h, size=13):
    n_rows, n_cols = len(rows), len(col_w)
    gf = slide.shapes.add_table(n_rows, n_cols, Inches(x), Inches(y),
                                Inches(sum(col_w)), Inches(row_h * n_rows))
    tbl = gf.table
    tblPr = tbl._tbl.find(qn('a:tblPr'))
    if tblPr is not None:
        for k in list(tblPr.attrib):
            del tblPr.attrib[k]
        for child in list(tblPr):
            tblPr.remove(child)
    for i, cw in enumerate(col_w):
        tbl.columns[i].width = Inches(cw)
    for r in range(n_rows):
        tbl.rows[r].height = Inches(row_h)
    for r, row in enumerate(rows):
        for c, (text, bold, color, fill) in enumerate(row):
            cell = tbl.cell(r, c)
            cell.margin_left = cell.margin_right = Inches(0.06)
            cell.margin_top = cell.margin_bottom = Inches(0.045)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            cell.fill.fore_color.rgb = fill
            set_cell_borders(cell, LINE)
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            _para(p, PP_ALIGN.LEFT)
            run = p.add_run()
            run.text = text
            style_run(run, size, bold, color)
    return gf


def page_title(slide, text):
    return t(slide, 1.08, 0.10, 11.15, 0.70, text, 24, bold=True, color=WHITE,
             align=PP_ALIGN.CENTER)


def source_line(slide, txt):
    return t(slide, M, 7.02, 11.0, 0.28, txt, 10, color=MUTED)


def page_num(slide, n):
    return t(slide, W - 1.0, 7.02, 0.6, 0.28, '%d / %d' % (n, TOTAL), 10.5,
             color=MUTED, align=PP_ALIGN.RIGHT)


def set_notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text


def drop_placeholders(slide):
    for sh in list(slide.shapes):
        if sh.is_placeholder:
            sh._element.getparent().remove(sh._element)


def find_shape(container, name):
    for sh in container.shapes:
        if sh.name == name:
            return sh
    raise KeyError(name)


# --------------------------------------------------------------- 模板初始化 --
prs = Presentation(TEMPLATE)
lst = prs.slides._sldIdLst
for el in list(lst):
    prs.part.drop_rel(el.get(qn('r:id')))
    lst.remove(el)
layouts = prs.slide_masters[0].slide_layouts

# ------------------------------------------------------------------ 第 1 页 --
s = prs.slides.add_slide(layouts[0])
t(s, 0.75, 0.78, 11.8, 0.34, 'NIS3368 安全开发模型及安全编程 · 终期项目汇报',
  12.5, color=WHITE, align=PP_ALIGN.CENTER, spc=1.5)
t(s, 0.62, 1.18, 12.1, 1.85, '校园洗衣房运营\n与排队系统', 42, bold=True, color=WHITE,
  align=PP_ALIGN.CENTER)
t(s, 0.75, 3.72, 11.8, 0.45, '三端协同的校园洗衣房设备管理与排队平台', 19, color=RED,
  align=PP_ALIGN.CENTER)
t(s, 0.75, 4.30, 11.8, 0.36, '需求规格 · 系统设计 · 编码测试 · 部署运维', 13.5,
  color=MUTED, align=PP_ALIGN.CENTER)
for i, (k, v) in enumerate([('A', '项目经理'), ('B', '需求与设计'),
                            ('C', '开发与部署'), ('D', '测试与安全')]):
    chip(s, 2.64 + i * 2.02, 4.90, 1.82, 0.62, '%s · %s' % (k, v), fill=RED,
         size=14, radius=0.09)
t(s, 5.55, 5.88, 7.25, 0.32,
  '演示环境：https://116.63.14.96/  ·  代码仓库：github.com/zaca7/campus-laundry',
  12, color=MUTED, align=PP_ALIGN.RIGHT)
t(s, 5.55, 6.28, 7.25, 0.32, '2026 年 12 月 · 终期答辩', 13, color=RED,
  align=PP_ALIGN.RIGHT)
set_notes(s, '开场 20 秒：一句话定位项目；说明本次答辩按「系统演示→安全证据链→总结体会」展开。')

# ------------------------------------------------------------------ 第 2 页 --
s = prs.slides.add_slide(layouts[10])
page_title(s, '背景与范围：三类角色，一条可验证的排队主链')
t(s, M, 1.08, 6.1, 0.32, '三类角色与职责边界', 15, bold=True, color=RED)
roles = [
    ('后勤', '全园区台账建改、楼栋授权、账号管理、营业时段；排队与审计只读查看'),
    ('楼栋管理员', '授权楼栋现场核实、报修/恢复、临时上下线、单机四项参数；两端授权才可调队'),
    ('学生', '查看在线设备、队列容量与时段；入队、排位、取消；到号确认与站内通知'),
]
for i, (name, duty) in enumerate(roles):
    y = 1.52 + i * 1.22
    card(s, M, y, 6.1, 1.02)
    oval(s, M + 0.22, y + 0.29, 0.42, 0.42, RED)
    t(s, M + 0.22, y + 0.29, 0.42, 0.42, name[0], 14, bold=True, color=WHITE,
      align=PP_ALIGN.CENTER)
    t(s, M + 0.82, y + 0.14, 5.0, 0.34, name, 15.5, bold=True, color=DARK)
    t(s, M + 0.82, y + 0.48, 5.0, 0.48, duty, 12.5, color=MUTED)
t(s, 7.05, 1.08, 5.78, 0.32, '首版交付边界', 15, bold=True, color=RED)
card(s, 7.05, 1.52, 5.78, 3.75)
t(s, 7.32, 1.72, 5.25, 0.30, '做：可演示、可审计的完整主链', 14, bold=True, color=DARK)
t(s, 7.32, 2.08, 5.25, 1.15,
  '账号与角色 · 设备台账与查询 · 独立队列与到号确认 · 使用到期自动释放\n'
  '检修保位 · 营业时段与停运清队 · 站内通知 · 人工调队 · 关键操作审计',
  12.5, color=MUTED)
t(s, 7.32, 3.28, 5.25, 0.30, '不做：留待后续版本', 14, bold=True, color=ORANGE)
t(s, 7.32, 3.64, 5.25, 1.25,
  '支付与订阅 · 权益核销 · 远程开机 · 硬件联锁与厂商协议\n'
  '邮件/短信/App 推送 · 小程序端 · 代值守与远程操作确认',
  12.5, color=MUTED)
for i, (n, label) in enumerate([('12', '功能需求 FR-01~12'), ('13', '安全需求 SEC-REQ-01~13'),
                                ('5', '滥用用例 M-01~05'), ('10', '威胁条目 T-01~10')]):
    x = M + i * 3.12
    card(s, x, 5.65, 2.9, 1.08, WHITE)
    t(s, x + 0.18, 5.76, 1.05, 0.72, n, 34, bold=True, color=RED)
    t(s, x + 1.12, 5.82, 1.70, 0.72, label, 12.5, bold=True, color=DARK)
source_line(s, '来源：docs/需求规格说明书.md · docs/章程.md · docs/diagrams/use-cases.puml')
page_num(s, 2)
set_notes(s, '约 45 秒：三类角色一句话带过；范围强调“做/不做”边界；数字条为后文证据链编号铺垫。')

# ------------------------------------------------------------------ 第 3 页 --
s = prs.slides.add_slide(layouts[10])
page_title(s, '核心规则：把业务争议冻结成可测试的数字')
rules = [
    ('R1', '到号确认窗口', '10 分钟（300–1200 秒）', '过期即过号；检修保位保留剩余窗口'),
    ('R2', '预计占用时长', '30 分钟（1–7200 秒）', '到期自动结束、通知取衣并直接释放设备'),
    ('R3', '个人有效记录', '全局 1 条', 'WAITING / CALLED / IN_USE / HELD 均占名额'),
    ('R4', '检修保位阈值', '6 小时（7200–43200 秒）', '等待/到号保位；到期取消并再次通知'),
    ('Q1', '单机队列容量', '15 人（5–30 人）', '容量只计 WAITING+CALLED；展示人数另含 HELD'),
    ('T1', '营业时段', '06:00–23:00（可设全天）', '停运清空等待/到号；使用中记录跨夜保留'),
]
rows = [[('编号', True, WHITE, RED), ('规则', True, WHITE, RED),
         ('默认值（范围）', True, WHITE, RED), ('边界与约束', True, WHITE, RED)]]
for r in rules:
    rows.append([(r[0], True, RED, WHITE), (r[1], False, DARK, WHITE),
                 (r[2], False, DARK, WHITE), (r[3], False, MUTED, WHITE)])
add_table(s, rows, M, 1.32, [0.72, 1.42, 2.02, 3.55], 0.58, size=12.5)
card(s, 8.45, 1.32, 4.38, 2.48)
t(s, 8.68, 1.54, 3.95, 0.32, '角色权限边界', 14.5, bold=True, color=RED)
t(s, 8.68, 1.92, 3.95, 1.60,
  '· 营业时段仅后勤查看与修改\n'
  '· 调队仅楼栋管理员，调出与调入两端均须授权\n'
  '· 后勤排队页只读，不显示调队表单\n'
  '· 临时上下线：后勤（全部）+ 本楼管理员（本楼）\n'
  '· 报修 / 核实 / 恢复：仅授权楼栋管理员',
  12, color=DARK)
card(s, 8.45, 4.05, 4.38, 1.85)
t(s, 8.68, 4.24, 3.95, 0.32, '规则怎么来的', 14.5, bold=True, color=RED)
t(s, 8.68, 4.62, 3.95, 1.10,
  '2026-12-03 组会冻结 R/Q/T 数字；12-24 取消洗完待取；\n'
  '12-25 营业时段仅后勤、调队仅楼栋管理员。\n'
  '变更同步进 SRS、代码、测试与部署手册。',
  12, color=MUTED)
t(s, M, 5.45, 7.6, 0.62,
  '同一组数字贯穿 SRS → 数据库约束 → 服务逻辑 → 自动化测试，避免文档与实现漂移。',
  13, color=DARK)
source_line(s, '来源：docs/会议记录/2026-12-03-首周规则冻结.md · SRS FR-01~12 · 设备权限与状态转换.md')
page_num(s, 3)
set_notes(s, '约 40 秒：规则表只挑 R3、R4、Q1 讲设计意图：防囤号、防无限保位、检修保位不计容量但展示；右侧权限边界为证据链①铺垫。')

# ------------------------------------------------------------------ 第 4 页 --
s = prs.slides.add_slide(layouts[10])
page_title(s, '系统设计：分层架构，安全约束落在代码里')


def box(x, y, w, h, txt, primary=False, dashed=False, size=12.5):
    if dashed:
        rrect(s, x, y, w, h, fill=WHITE, radius=0.05, line=RED, line_w=1.0, dashed=True)
    elif primary:
        rrect(s, x, y, w, h, fill=RED, radius=0.05, line=None)
    else:
        rrect(s, x, y, w, h, fill=WHITE, radius=0.05, line=BOXLINE, line_w=1.25)
    t(s, x + 0.05, y, w - 0.1, h, txt, size, bold=True,
      color=(WHITE if primary else DARK), align=PP_ALIGN.CENTER)


box(0.50, 1.58, 0.92, 0.90, '浏览器', True, size=11.5)
rrect(s, 1.62, 1.25, 3.35, 2.95, fill=None, radius=0.06, line=RED, line_w=1.1, dashed=True)
t(s, 1.74, 1.31, 2.5, 0.26, 'Django 应用', 12.0, bold=True, color=RED)
box(1.80, 1.66, 1.72, 0.58, 'accounts\n认证 / 角色 / 会话', size=11.0)
box(1.80, 2.38, 1.72, 0.58, 'inventory\n台账 / 现场操作', size=11.0)
box(1.80, 3.10, 1.72, 0.58, 'queues\n排队 / 通知 / 调度', size=11.0)
box(3.72, 2.38, 1.28, 0.62, 'models /\nDjango ORM', True, size=10.8)
box(5.45, 2.38, 1.28, 0.62, 'MySQL\n8.0.46', size=11.5)
line_shape(s, 1.45, 2.03, 0.14, 0)
t(s, 0.50, 2.52, 0.92, 0.24, 'HTTPS 443', 9.5, color=RED, align=PP_ALIGN.CENTER)
for yy in (1.95, 2.67, 3.39):
    line_shape(s, 3.54, yy, 0.15, 2.68 - yy)
line_shape(s, 5.00, 2.69, 0.42, 0)
t(s, 1.62, 4.30, 5.1, 0.62,
  '组件依赖单向：表示 → 业务 → ORM → 数据；\n禁止组件直连数据库，查询全部走 ORM 参数绑定。',
  10.8, color=MUTED)
t(s, 1.62, 4.97, 5.35, 0.62,
  '部署：Nginx 终止 TLS → Gunicorn 2 workers（Unix socket）\n→ Django settings_ecs（DEBUG=False）',
  10.8, color=MUTED)
t(s, 7.22, 1.08, 5.60, 0.32, '技术栈与数据设计', 15, bold=True, color=RED)
stack = [
    ('技术栈', 'Python 3.12 · Django 5.2.19 · MySQL 8.0.46\nNginx 1.24 · Gunicorn 27.0.1 · systemd'),
    ('数据设计', '15 表 117 字段（inventory 11 表 89 / queues 4 表 28）\n数据字典逐字段列出；类图字段/关键方法映射 models.py'),
    ('安全设计五类', '会话管理 · RBAC 与对象级权限 · 输入输出处理\nCSRF 策略 · 配置管理（settings_ecs / 环境文件）'),
    ('部署安全边界', 'HTTPS 仅 443、TLS 1.2/1.3 · MySQL 仅 127.0.0.1 回环\n系统用户 campus-laundry · 数据库账号仅四项 DML'),
]
for i, (h_, d_) in enumerate(stack):
    y = 1.46 + i * 1.20
    card(s, 7.22, y, 5.60, 1.10)
    t(s, 7.43, y + 0.10, 5.18, 0.27, h_, 13.2, bold=True, color=RED)
    t(s, 7.43, y + 0.40, 5.18, 0.62, d_, 10.8, color=DARK)
for label, x, w in [('15 表 117 字段', 0.50, 3.60),
                    ('11 组 UML 图 · 字段/流程可映射', 4.35, 3.65),
                    ('5 类安全设计 · 异常/审计同事务', 8.25, 4.55)]:
    chip(s, x, 6.28, w, 0.44, label, fill=TINT, color=RED, size=11.5, bold=True)
source_line(s, '来源：docs/设计说明书.md · 设备模型数据字典.md · docs/diagrams/components.puml · 部署手册.md')
page_num(s, 4)
set_notes(s, '约 40 秒：讲组件依赖单向、ORM 收口、数据规模与部署安全边界；不逐个展开模块。')

# ------------------------------------------------------------------ 第 5 页 --
s = prs.slides.add_slide(layouts[10])
page_title(s, '系统演示：从登录到使用到期释放的完整闭环')
steps = [
    ('1', '登录与设备列表', '学生登录进入工作台；设备列表展示在线状态、开放时段、排队人数\n5 秒静默轮询更新，不显示轮询状态小字'),
    ('2', '入队与排位', '选择 A 楼目标设备加入队列；第二名学生入队，排位和前方人数变化\n展示「每人全局 1 条有效记录」'),
    ('3', '权限与参数', '管理员窗口展示授权楼栋与「排队时限」；可把演示设备预计占用调短\n（允许下限 1 秒）以便现场看自动到期'),
    ('4', '叫号与确认', '定时推进后学生页弹出站内通知，含设备、地点与截止时刻\n学生在截止前点击确认使用，设备转为使用中'),
    ('5', '使用到期自动释放', '下一次定时推进后自动结束使用，记录 finish-use 审计并通知取衣\n设备直接回到空闲，无需管理员确认腾空'),
    ('6', '下一位自动叫号', '队列下一位自动进入已叫号；通知页未读计数与通知内容同步更新\n必要时展示越楼 403 与后勤只读排队页'),
]
for i, (n, h_, d_) in enumerate(steps):
    col, row = i % 2, i // 2
    x = M + col * 4.18
    y = 1.28 + row * 1.72
    card(s, x, y, 3.95, 1.50, WHITE if i != 3 else TINT)
    chip(s, x + 0.14, y + 0.14, 0.38, 0.38, n, fill=RED, size=13, radius=0.07)
    t(s, x + 0.62, y + 0.12, 3.15, 0.30, h_, 14, bold=True, color=DARK)
    t(s, x + 0.16, y + 0.55, 3.65, 0.80, d_, 10.8, color=MUTED)
card(s, 8.95, 1.28, 3.88, 4.96, TINT)
t(s, 9.18, 1.50, 3.42, 0.32, '演示准备 / 故障备份', 14.5, bold=True, color=RED)
t(s, 9.18, 1.90, 3.42, 3.85,
  '· 三个角色窗口提前登录，避开登录限速\n'
  '· A 楼设备在线、全天开放；目标设备预计占用调为 1 秒\n'
  '· 两名学生无有效排队记录\n'
  '· 演示结束恢复默认参数\n'
  '· 若投屏/网络异常，切备用录屏（同一版本 f09b41e）\n'
  '· 需要立即推进时触发 advance_queues（systemd timer 每分钟运行）',
  11.8, color=DARK)
t(s, M, 6.60, 8.2, 0.30,
  '现场演示约 4 分钟；演示环境：https://116.63.14.96/（f09b41e）',
  11.5, color=MUTED)
source_line(s, '演示主链对应 FR-01 / FR-03~FR-08 / FR-10~FR-12；账号与口令见服务器 /etc/campus-laundry/demo.env')
page_num(s, 5)
set_notes(s, '现场演示约 4 分钟：先学生登录入队，第二名学生入队；管理员展示权限/参数并预先把目标设备预计占用调成 1 秒；等待定时推进，学生收到叫号通知并确认；下一次推进后使用到期、收到取衣通知、设备回空闲、下一位叫号。若等待超过 60 秒，说明 systemd timer 每分钟触发；故障时切备用录屏。')

# ------------------------------------------------------------------ 第 6 页 --
s = prs.slides.add_slide(layouts[10])
page_title(s, '安全证据链①：越权与对象级权限')
t(s, M, 1.06, 12.3, 0.34,
  '以「跨楼栋调队 / 管理操作」为例：滥用用例 → 威胁 → 安全需求 → 代码落点 → 测试验证',
  14, color=DARK)
chain = [
    ('滥用用例 M-02', '越权或未经授权的操作：\n调队 / 营业时段 / 台账 / 账号', RED),
    ('威胁 T-02', '权限提升 · 高风险', RED),
    ('SEC-REQ-03', '每次管理写入核验角色、目标与楼栋；\n越权返回 403，数据变更 0 条', RED),
    ('代码落点', 'inventory/services.py：managed_device、\noperate_device、managed_rooms、update_room_hours\nqueues/services.py：transfer_queue\naccounts/services.py：managed_accounts_queryset', RED),
    ('测试验证', 'S-02 / S-03 / S-09 / S-13\nF-32 / F-35 / S-16 / S-17\n403 后回读字段不变、审计数不增', ORANGE),
]
for i, (tag, body, c) in enumerate(chain):
    x = M + i * 2.47
    w = 2.16
    card(s, x, 1.70, w, 3.45, ORANGE_TINT if i == 4 else WHITE)
    chip(s, x + 0.14, 1.90, w - 0.28, 0.50, tag, fill=c, size=11.5)
    t(s, x + 0.16, 2.52, w - 0.32, 2.40, body, 11.0 if i == 3 else 12.0, color=DARK,
      anchor=MSO_ANCHOR.TOP)
    if i < 4:
        right_arrow(s, x + w + 0.03, 3.15, 0.25, 0.32, LINE)
card(s, M, 5.40, 12.33, 0.92, TINT)
t(s, M + 0.22, 5.53, 11.9, 0.30,
  '设计要点：角色（RBAC）+ 对象（楼栋/本人）双重校验；调队仅楼栋管理员且两端授权；后勤排队页只读；',
  12.5, bold=True, color=DARK)
t(s, M + 0.22, 5.86, 11.9, 0.30,
  '越权请求在服务层被拒，业务字段与审计条数均不变；证据已形成自动化回归并随 f09b41e 云上 MySQL 159/159 复测。',
  12, color=MUTED)
source_line(s, '编号互指：需求规格说明书 §4 / 附录 · threats.csv T-02 · 设计说明书 §5 · 测试报告 §4.4')
page_num(s, 6)
set_notes(s, '约 70 秒：逐节点念编号；重点说明 2026-12-25 权限收敛后的三条边界：营业时段仅后勤、调队仅楼栋管理员两端授权、后勤排队页只读；强调 403 + 数据库回读零变化双断言。')

# ------------------------------------------------------------------ 第 7 页 --
s = prs.slides.add_slide(layouts[10])
page_title(s, '安全证据链②：并发、唯一性与事务边界')
t(s, M, 1.06, 12.3, 0.34,
  'M-05 非法或重复取得资格 → T-05 / T-07 → SEC-REQ-09 / 10 / 13 → 锁 + 约束 → MySQL 独立连接验证',
  13.5, color=DARK)
card(s, M, 1.66, 7.55, 1.62)
t(s, M + 0.22, 1.82, 7.05, 0.30, '事务内复核与锁序（防 TOCTOU / 死锁）', 14.5, bold=True, color=RED)
t(s, M + 0.22, 2.18, 7.10, 0.92,
  '· 先锁学生，再按主键顺序锁原设备与目标设备（固定锁序）\n'
  '· 入队/调队前重查个人名额、营业时段、设备状态与容量\n'
  '· confirm_queue 复核本人、当次资格、服务器截止时刻；call_id 防重放\n'
  '· advance_locked_queue 统一结算叫号、过号、检修保位与使用到期',
  11.7, color=DARK)
card(s, M, 3.48, 7.55, 1.38)
t(s, M + 0.22, 3.63, 7.05, 0.30, '数据库兜底：生成列唯一约束', 14.5, bold=True, color=RED)
t(s, M + 0.22, 3.99, 7.10, 0.72,
  '· uq_queue_active_student：每人全局至多 1 条有效排队记录\n'
  '· uq_queue_reserved_device：同一设备至多 1 个有效到号 / 使用资格\n'
  '· 服务层锁内重检 + 数据库唯一键双保险，杜绝并发超卖',
  11.7, color=DARK)
card(s, M, 5.06, 7.55, 1.32, ORANGE_TINT)
t(s, M + 0.22, 5.20, 7.05, 0.30, '验证：C-01 / C-02 / C-03（部署同款 MySQL 8.0.46）', 14.5, bold=True, color=ORANGE)
t(s, M + 0.22, 5.56, 7.10, 0.70,
  '同学生并发入队 · 同设备同时分配/确认 · 两人争最后名额：独立连接实测仅一方成功\n'
  '12-25 云上隔离 MySQL 159/159、0 跳过；本地 SQLite 因无行锁按设计跳过 7 条',
  11.7, color=DARK)
for i, (n, label, sub) in enumerate([
        ('159/159', '云上 MySQL 全量', '0 跳过 · 107.881 秒'),
        ('7', 'SQLite 行锁用例跳过', '说明并发必须真机验证'),
        ('0', 'Bandit 告警', '62 文件 / 3,261 行')]):
    y = 1.66 + i * 1.58
    card(s, 8.30, y, 4.53, 1.38, WHITE if i else TINT)
    t(s, 8.52, y + 0.16, 4.10, 0.62, n, 28, bold=True, color=RED)
    t(s, 8.52, y + 0.76, 4.10, 0.26, label, 13, bold=True, color=DARK)
    t(s, 8.52, y + 1.03, 4.10, 0.24, sub, 11, color=MUTED)
source_line(s, '来源：docs/需求规格说明书.md SEC-REQ-09/10/13 · queues/services.py · docs/threat/threats.csv T-05/T-07 · 测试报告 §4.4')
page_num(s, 7)
set_notes(s, '约 50 秒：强调“SQLite 行锁用例跳过、云上同款 MySQL 实测”是并发证据的关键；C-01/C-02/C-03 分别对应重复入队、同设备分配/确认、最后名额。')

# ------------------------------------------------------------------ 第 8 页 --
s = prs.slides.add_slide(layouts[10])
page_title(s, '安全全景：覆盖面、扫描器与手工验证')
t(s, M, 1.08, 6.1, 0.32, '10 条威胁覆盖 STRIDE 六类', 14.5, bold=True, color=RED)
stride = [('S', '仿冒', 1), ('T', '篡改', 4), ('R', '抵赖', 1),
          ('I', '信息泄露', 2), ('D', '拒绝服务', 1), ('E', '权限提升', 1)]
for i, (k, name, n) in enumerate(stride):
    x = M + (i % 3) * 2.02
    y = 1.50 + (i // 3) * 0.94
    card(s, x, y, 1.88, 0.78, WHITE)
    chip(s, x + 0.12, y + 0.16, 0.38, 0.42, k, fill=RED, size=13)
    t(s, x + 0.60, y + 0.12, 1.18, 0.28, name, 12.5, bold=True, color=DARK)
    t(s, x + 0.60, y + 0.43, 1.18, 0.24, '%d 条' % n, 11, color=MUTED)
card(s, M, 3.55, 6.08, 1.32)
t(s, M + 0.20, 3.68, 5.65, 0.30, '13 条安全需求 SEC-REQ-01~13（五类 · 可度量）', 13.5, bold=True, color=RED)
t(s, M + 0.20, 4.02, 5.65, 0.70,
  '身份认证 2 · 访问控制 6 · 输入输出安全 3 · 数据保护 1 · 审计日志 1\n'
  '每条标注来源（滥用用例 M-xx / ASVS 4.0.3），并映射到验收矩阵用例编号',
  11.5, color=DARK)
card(s, M, 5.08, 6.08, 1.32, GREEN_TINT)
t(s, M + 0.20, 5.20, 5.65, 0.30, '手工验证五类必测项：全部通过', 13.5, bold=True, color=GREEN)
t(s, M + 0.20, 5.55, 5.65, 0.70,
  '注入回归 · XSS 回归 · 水平越权 · 垂直越权 · 非法状态迁移\n'
  '证据：测试报告 §4.5（每类列自动化证据与结论）',
  11.5, color=DARK)
for i, (n, label, sub) in enumerate([
        ('62 / 3,261 / 0', 'Bandit 1.9.4', '文件 / 行 / 告警（高、中、低全 0）'),
        ('高 0 · 中 0', 'ZAP 2.17.1 被动复扫', '28d4f62；其后无新增路由'),
        ('0 告警', 'check --deploy', '发布检查单与截图见部署手册')]):
    y = 1.08 + i * 1.58
    card(s, 6.95, y, 5.88, 1.38, WHITE if i != 0 else TINT)
    t(s, 7.18, y + 0.14, 5.42, 0.56, n, 25 if i == 0 else 28, bold=True, color=RED)
    t(s, 7.18, y + 0.72, 5.42, 0.28, label, 13.5, bold=True, color=DARK)
    t(s, 7.18, y + 1.02, 5.42, 0.24, sub, 11, color=MUTED)
source_line(s, '来源：docs/threat/threats.csv · SRS §4 · test/测试报告.md §4.3/§4.5 · release/ecs/record-2026-12-25.md')
page_num(s, 8)
set_notes(s, '约 40 秒：左侧展示 STRIDE 六类、13 条安全需求和五类手工验证；右侧三个大数字讲扫描器与部署检查；说明 10 项部署态发现均已关闭或有书面接受记录。')

# ------------------------------------------------------------------ 第 9 页 --
s = prs.slides.add_slide(layouts[10])
page_title(s, '测试与质量：159 条自动化 + 部署同款 MySQL 复测')
metrics = [
    ('159', '自动化测试', '本地 SQLite：152 通过 + 7 行锁跳过'),
    ('159/159', '云上隔离 MySQL', '8.0.46；0 跳过（107.881 秒）'),
    ('52', '验收用例矩阵', '34 功能 · 15 安全 · 3 并发（另台账专项）'),
    ('4', '缺陷闭环', '无未关闭阻断项；10 项安全发现均处置'),
]
for i, (n, label, sub) in enumerate(metrics):
    x = M + i * 3.12
    card(s, x, 1.16, 2.90, 1.55, TINT if i == 1 else WHITE)
    t(s, x + 0.20, 1.34, 2.50, 0.66, n, 30 if len(n) <= 3 else 25, bold=True, color=RED)
    t(s, x + 0.20, 1.98, 2.50, 0.26, label, 13, bold=True, color=DARK)
    t(s, x + 0.20, 2.27, 2.50, 0.30, sub, 10.8, color=MUTED)
defects = [
    ('CSP 缺失', 'PR #44 补齐业务页 CSP 与响应头', 'CSP 回归 / S-15'),
    ('#71 停运漏跑后跨设备入队', '7827d1b：入队前补清原设备', 'F-22 / 通知测试'),
    ('楼栋新建/编辑页 500', '0e0fff4：修正园区字段类型', '全页面渲染回归'),
    ('HELD 检修保位计入容量', 'f09b41e：改用 queued_count', '队列/调队容量回归'),
]
rows = [[('缺陷 / 问题', True, WHITE, RED), ('修复落点', True, WHITE, RED),
         ('回归证据', True, WHITE, RED)]]
for a, b, c in defects:
    rows.append([(a, True, DARK, WHITE), (b, False, DARK, WHITE), (c, False, MUTED, WHITE)])
add_table(s, rows, M, 3.00, [3.15, 5.65, 3.50], 0.57, size=12.0)
t(s, M, 6.18, 12.3, 0.34,
  '测试、缺陷与复测逐条可查：测试计划 → 全量验收矩阵 → 测试报告 §3/§5；云上回归使用隔离测试库，不触碰运行库。',
  12, color=MUTED)
source_line(s, '来源：test/测试计划.md · test/测试报告.md · test/全量验收矩阵.md · release/ecs/record-2026-12-25.md')
page_num(s, 9)
set_notes(s, '约 30 秒：四个数字 + 缺陷表四行；强调缺陷不是被隐藏的，而是都有修复提交与回归证据。')

# ------------------------------------------------------------------ 第 10 页 --
s = prs.slides.add_slide(layouts[10])
page_title(s, '部署与运维：单机拓扑，安全边界清晰')
# 简化部署链
deploy = [
    ('浏览器', 0.55, 1.42, 1.02, 0.78, False),
    ('Nginx\n443 · TLS 1.2/1.3', 1.95, 1.42, 1.62, 0.78, True),
    ('Gunicorn 2 workers\nUnix socket', 3.92, 1.42, 1.90, 0.78, False),
    ('Django\nsettings_ecs · DEBUG=False', 6.12, 1.42, 2.02, 0.78, False),
    ('MySQL 8.0.46\n127.0.0.1 回环 · 最小 DML', 8.50, 1.42, 2.10, 0.78, False),
]
for txt, x, y, w, h, primary in deploy:
    rrect(s, x, y, w, h, fill=(RED if primary else WHITE), radius=0.05,
          line=None if primary else BOXLINE, line_w=1.25)
    t(s, x + 0.05, y, w - 0.1, h, txt, 10.8, bold=True,
      color=(WHITE if primary else DARK), align=PP_ALIGN.CENTER)
for x1, x2 in [(1.57, 1.95), (3.57, 3.92), (5.82, 6.12), (8.14, 8.50)]:
    line_shape(s, x1, 1.81, x2 - x1 - 0.04, 0)
t(s, 1.95, 2.28, 3.45, 0.26, 'HTTPS 443', 10, color=RED, align=PP_ALIGN.CENTER)
t(s, 3.92, 2.28, 1.90, 0.26, 'HTTP 内部', 10, color=RED, align=PP_ALIGN.CENTER)
t(s, 6.12, 2.28, 2.02, 0.26, 'WSGI', 10, color=RED, align=PP_ALIGN.CENTER)
t(s, 8.50, 2.28, 2.10, 0.26, 'ORM · 本机回环', 10, color=RED, align=PP_ALIGN.CENTER)
card(s, M, 2.72, 6.05, 1.42)
t(s, 0.72, 2.88, 5.60, 0.30, '主机与边界', 13.5, bold=True, color=RED)
t(s, 0.72, 3.24, 5.60, 0.78,
  '华为云 ECS ecs-0728 · Ubuntu 24.04 · 公网仅 22/443\n'
  'campus-laundry 系统用户运行；SSH 仅公钥；证书/环境文件 0700 root',
  11.2, color=DARK)
card(s, M, 4.32, 6.05, 1.42)
t(s, 0.72, 4.46, 5.60, 0.30, '发布与回滚', 13.5, bold=True, color=RED)
t(s, 0.72, 4.82, 5.60, 0.80,
  '打包 release → 建 venv → 迁移（DDL 临时授/收）→ 切换 current 软链 → 重启与冒烟\n'
  '回滚：切回上一 release 软链（分钟级）；迁移异常先 mysqldump 再迁移与软链回切',
  11.0, color=DARK)
t(s, 0.55, 5.95, 6.0, 0.26, '部署拓扑定稿（A.6 规范）与配置示例：docs/部署手册.md',
  10.8, color=MUTED)
card(s, 6.85, 2.72, 5.98, 1.42)
t(s, 7.08, 2.88, 5.50, 0.30, '发布检查单（f09b41e）', 13.5, bold=True, color=RED)
t(s, 7.08, 3.24, 5.50, 0.78,
  '✓ check --deploy --fail-level WARNING 0 告警\n'
  '✓ migrate --check 干净 · 136 静态文件 · systemd 服务与 timer active',
  11.2, color=DARK)
if os.path.exists(CHECK_IMG):
    add_pic_natural(s, CHECK_IMG, 6.95, 4.38, 5.75)
source_line(s, '来源：docs/部署手册.md（B.5 六节骨架）· release/ecs/record-2026-12-25.md · docs/images/check-deploy-f09b41e.png')
page_num(s, 10)
set_notes(s, '约 35 秒：指部署链讲 HTTPS 终止、Unix socket、DEBUG=False、MySQL 只监听回环；讲一键软链回滚与 check --deploy 截图。')

# ------------------------------------------------------------------ 第 11 页 --
s = prs.slides.add_slide(layouts[10])
page_title(s, '总结与体会')
t(s, M, 1.10, 5.95, 0.32, '我们做对了什么', 15, bold=True, color=RED)
left = [
    ('规则先冻结', 'R/Q/T 数字与角色边界进入 SRS/FR/SEC-REQ，变更有决议与记录'),
    ('威胁驱动设计', '10 条威胁 / STRIDE 六类 → 13 条可度量 SEC-REQ → 代码落点 → 自动化验证'),
    ('证据链可复核', 'M → T → SEC-REQ → code → test 编号互指；云上 MySQL 159/159、Bandit 0、ZAP 高/中危 0'),
    ('一致性与复核', '文档↔实现复核发现并修复 HELD 容量口径（f09b41e），发布/回滚可操作'),
]
for i, (h_, d_) in enumerate(left):
    y = 1.52 + i * 1.12
    card(s, M, y, 5.95, 0.98, WHITE if i % 2 else TINT)
    chip(s, M + 0.16, y + 0.14, 0.36, 0.36, str(i + 1), fill=RED, size=12, color=WHITE)
    t(s, M + 0.66, y + 0.10, 5.05, 0.30, h_, 14.5, bold=True, color=DARK)
    t(s, M + 0.66, y + 0.43, 5.05, 0.48, d_, 10.8, color=MUTED)
t(s, 6.85, 1.10, 5.98, 0.32, '踩过的坑与边界', 15, bold=True, color=RED)
right = [
    ('权限不能重叠', '营业时段仅后勤、调队仅楼栋管理员；后勤排队页只读'),
    ('并发要真机验证', 'SQLite 跳过的 7 条行锁用例，在部署同款 MySQL 8.0.46 全部通过'),
    ('边界要说清楚', '单机部署、自签证书、ZAP 被动扫描覆盖 28d4f62（其后无新增路由）'),
]
for i, (h_, d_) in enumerate(right):
    y = 1.52 + i * 1.48
    card(s, 6.85, y, 5.98, 1.30, GREEN_TINT if i == 2 else WHITE)
    chip(s, 7.02, y + 0.18, 0.36, 0.36, str(i + 1), fill=ORANGE, size=12, color=WHITE)
    t(s, 7.52, y + 0.12, 5.05, 0.30, h_, 14.5, bold=True, color=DARK)
    t(s, 7.52, y + 0.46, 5.05, 0.72, d_, 10.8, color=MUTED)
card(s, M, 6.05, 12.33, 0.72, TINT)
t(s, M + 0.20, 6.13, 11.95, 0.55,
  'AI 使用声明：AI 用于辅助文档结构/一致性检查、图表重绘建议与代码/测试复核提示；AI 输出仅作候选，均经组员人工核对、评审，以仓库提交与测试/部署证据为准。具体工具、用途与范围见备份页（按组内实际使用补全）。',
  10.2, color=MUTED)
page_num(s, 11)
set_notes(s, '约 50 秒：左侧四点收束；右侧坦诚说明权限重叠和并发验证的教训，并主动交代现有边界；最后指 AI 使用声明，所有材料仓库可查，欢迎提问。')

# ------------------------------------------------------------------ 第 12 页 --
s = prs.slides.add_slide(layouts[15])
t(s, M, 1.40, 12.33, 1.05, '谢谢大家', 42, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
t(s, M, 2.62, 12.33, 0.45, '欢迎提问 · 校园洗衣房运营与排队系统', 18, color=WHITE,
  align=PP_ALIGN.CENTER)
t(s, M, 5.18, 12.33, 0.36,
  '演示环境：https://116.63.14.96/  ·  代码仓库：github.com/zaca7/campus-laundry',
  12.5, color=RED, align=PP_ALIGN.CENTER)
t(s, M, 5.64, 12.33, 0.34, '2026 年 12 月 · 终期答辩', 12.5, color=MUTED,
  align=PP_ALIGN.CENTER)
set_notes(s, '结束页：感谢评委，进入 4 分钟答辩；需要时翻到下一页备份页展示 AI 使用清单与证据索引。')

# ------------------------------------------------------------------ 备份页 --
s = prs.slides.add_slide(layouts[10])
page_title(s, '备份：AI 使用清单与答辩证据索引')
t(s, M, 1.10, 6.0, 0.32, 'AI 使用清单（按组内实际使用补全工具与范围）', 14, bold=True, color=RED)
ai_rows = [[('环节', True, WHITE, RED), ('用途与范围', True, WHITE, RED), ('人工核验方式', True, WHITE, RED)]]
ai_rows += [
    [('文档整理', True, DARK, WHITE), ('结构/模板对齐检查、图注与文案整理建议', False, DARK, WHITE), ('组员逐项核对、提交记录留痕', False, MUTED, WHITE)],
    [('图表重绘', True, DARK, WHITE), ('PlantUML/SVG 重绘与排版建议', False, DARK, WHITE), ('以源码与渲染结果复核', False, MUTED, WHITE)],
    [('代码/测试', True, DARK, WHITE), ('复核提示与测试建议；不编造结果', False, DARK, WHITE), ('以仓库代码、测试/扫描证据为准', False, MUTED, WHITE)],
    [('工具名称', True, DARK, WHITE), ('由组员按实际使用补充（工具、用途、范围）', False, DARK, WHITE), ('填写后答辩前组内确认', False, MUTED, WHITE)],
]
add_table(s, ai_rows, M, 1.48, [1.30, 2.95, 1.95], 0.58, size=11.0)
t(s, M, 4.72, 6.0, 0.70,
  '课程红线：不编造安全证据链、不编造测试/扫描结果；安全证据链编号真实可追溯，答辩能当面讲解。',
  11.5, color=ORANGE)
t(s, 7.05, 1.10, 5.78, 0.32, '答辩时可按编号快速定位的仓库证据', 14, bold=True, color=RED)
card(s, 7.05, 1.48, 5.78, 4.95)
t(s, 7.30, 1.68, 5.30, 4.55,
  '需求：docs/需求规格说明书.md · diagrams/\n'
  '设计：docs/设计说明书.md · 设备模型数据字典.md（15 表 117 字段）\n'
  '威胁：docs/threat/威胁建模报告.md · threats.csv（10 条）\n'
  '测试：test/测试计划.md · test/测试报告.md · 全量验收矩阵.md\n'
  '扫描：test/bandit.md · ZAP阶段报告.md\n'
  '部署：docs/部署手册.md · release/ecs/record-2026-12-25.md\n'
  '演示：https://116.63.14.96/（f09b41e）· 账号口令见服务器 demo.env',
  11.8, color=DARK, anchor=MSO_ANCHOR.TOP)
source_line(s, '备份页不计入正文时间；答辩时可跳转本页展示 AI 清单与证据索引。')
t(s, W - 1.2, 7.02, 0.8, 0.28, '备份页', 10.5, color=MUTED, align=PP_ALIGN.RIGHT)
set_notes(s, '备份页：不主动讲；答辩被问 AI 使用或证据位置时跳转。具体 AI 工具/用途按四位组员实际使用补全。')

# ------------------------------------------------------------------ 收尾 --
for sl in prs.slides:
    drop_placeholders(sl)
cp = prs.core_properties
cp.author = 'campus-laundry'
cp.title = '校园洗衣房运营与排队系统 · 终期汇报'
prs.save(OUT)
print('saved', OUT, '| slides =', len(prs.slides))
