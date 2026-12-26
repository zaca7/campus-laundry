# -*- coding: utf-8 -*-
"""按四部分结构生成终期汇报 PPT（《4.深海金芒-许歆瑶》模板）。

用法：python release/终期汇报/build-final-deck.py
输出：release/终期汇报/终期汇报PPT_v1.pptx（14 页）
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
COMPONENTS_IMG = os.path.join(HERE, 'assets', 'components.png')

W, H, M = 13.333, 7.5, 0.5
FONT = 'Microsoft YaHei'
RED = RGBColor(0x00, 0x3F, 0x98)
DARKRED = RGBColor(0x00, 0x2A, 0x66)
DARK = RGBColor(0x1B, 0x24, 0x32)
BODY = RGBColor(0x35, 0x40, 0x50)
MUTED = RGBColor(0x66, 0x70, 0x7E)
TINT = RGBColor(0xEE, 0xF4, 0xFC)
LINE = RGBColor(0xD7, 0xDE, 0xE9)
BOXLINE = RGBColor(0xC9, 0xD4, 0xE2)
ORANGE = RGBColor(0xB0, 0x86, 0x45)
ORANGE_TINT = RGBColor(0xFB, 0xF5, 0xE9)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
GREEN_TINT = RGBColor(0xFA, 0xF3, 0xE4)
SHADOW_CLR = '0A2A5E'
TOTAL = 14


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


def _para(p, align, para_after=0, line_spacing=1.0):
    p.alignment = align
    p.space_after = Pt(para_after)
    p.line_spacing = line_spacing
    pPr = p._p.get_or_add_pPr()
    pPr.set('marL', '0')
    pPr.set('indent', '0')
    if pPr.find(qn('a:buNone')) is None:
        etree.SubElement(pPr, qn('a:buNone'))


def t(slide, x, y, w, h, text, size, bold=False, color=DARK,
      align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.MIDDLE, spc=None,
      para_after=0, line_spacing=1.0):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    for i, line in enumerate(str(text).split('\n')):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        _para(p, align, para_after, line_spacing)
        r = p.add_run()
        r.text = line
        style_run(r, size, bold, color, spc)
    return box


def add_shadow(shape, alpha=14000, blur=88900, dist=25400, direction=3600000):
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
          shadow=False):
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
    if shadow:
        add_shadow(shp)
    return shp


def card(slide, x, y, w, h, fill=WHITE):
    return rrect(slide, x, y, w, h, fill=fill, radius=0.06,
                 line=BOXLINE, line_w=0.65, shadow=True)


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


def right_arrow(slide, x, y, w, h, fill):
    shp = slide.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(x), Inches(y),
                                 Inches(w), Inches(h))
    shp.fill.solid()
    shp.fill.fore_color.rgb = fill
    shp.line.fill.background()
    return shp


def add_pic_natural(slide, path, x, y, w, border=False):
    iw, ih = Image.open(path).size
    h = w * ih / iw
    pic = slide.shapes.add_picture(path, Inches(x), Inches(y), Inches(w), Inches(h))
    if border:
        pic.line.color.rgb = LINE
        pic.line.width = Pt(0.75)
    return pic


def set_cell_borders(cell, color, width_pt=0.65):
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
            cell.margin_left = cell.margin_right = Inches(0.07)
            cell.margin_top = cell.margin_bottom = Inches(0.035)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            cell.fill.fore_color.rgb = fill
            set_cell_borders(cell, LINE)
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            _para(p, PP_ALIGN.LEFT, line_spacing=1.0)
            run = p.add_run()
            run.text = text
            style_run(run, size, bold, color)
    return gf


def page_title(slide, text):
    return t(slide, 1.08, 0.10, 11.15, 0.70, text, 24, bold=True, color=WHITE,
             align=PP_ALIGN.CENTER)


def source_line(slide, txt):
    return t(slide, M, 7.00, 11.4, 0.28, txt, 11, color=MUTED)


def page_num(slide, n):
    return t(slide, W - 1.0, 7.00, 0.6, 0.28, '%d / %d' % (n, TOTAL), 11,
             color=MUTED, align=PP_ALIGN.RIGHT)


def set_notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text


def content_slide(prs, layouts, title, n=None, source=None):
    slide = prs.slides.add_slide(layouts[10])
    page_title(slide, title)
    if source:
        source_line(slide, source)
    if n is not None:
        page_num(slide, n)
    return slide


def chain_slide(prs, layouts, title, subtitle, nodes, n, source, notes):
    s = content_slide(prs, layouts, title, n, source)
    t(s, M, 1.02, 12.3, 0.36, subtitle, 14.5, bold=True, color=DARKRED)
    for i, (tag, body, is_code) in enumerate(nodes):
        x = M + i * 2.50
        w = 2.30
        card(s, x, 1.55, w, 4.98, ORANGE_TINT if i == 4 else WHITE)
        chip(s, x + 0.13, 1.73, w - 0.26, 0.58, tag,
             fill=ORANGE if i == 4 else RED, size=12.5)
        t(s, x + 0.16, 2.48, w - 0.32, 3.80, body,
          11.5 if is_code else 12.8, color=BODY, anchor=MSO_ANCHOR.TOP,
          para_after=3 if is_code else 7, line_spacing=1.08)
        if i < 4:
            right_arrow(s, x + w + 0.04, 3.75, 0.12, 0.28, LINE)
    set_notes(s, notes)
    return s


# --------------------------------------------------------------- 模板初始化 --
prs = Presentation(TEMPLATE)
lst = prs.slides._sldIdLst
for el in list(lst):
    prs.part.drop_rel(el.get(qn('r:id')))
    lst.remove(el)
layouts = prs.slide_masters[0].slide_layouts

# ------------------------------------------------------------------ 第 1 页 --
s = prs.slides.add_slide(layouts[0])
t(s, 0.62, 1.18, 12.1, 1.85, '校园洗衣房运营\n与排队系统', 42, bold=True, color=WHITE,
  align=PP_ALIGN.CENTER)
t(s, 0.75, 3.72, 11.8, 0.45, '三端协同的校园洗衣房设备管理与排队平台', 19, color=RED,
  align=PP_ALIGN.CENTER)
for i, (k, v) in enumerate([('A', '项目经理'), ('B', '需求与设计'),
                            ('C', '开发与部署'), ('D', '测试与安全')]):
    chip(s, 2.64 + i * 2.02, 4.78, 1.82, 0.62, '%s · %s' % (k, v), fill=RED,
         size=14, radius=0.09)
t(s, 0.75, 5.72, 11.8, 0.36, '2026 年 12 月 · 终期项目汇报', 15, bold=True,
  color=RED, align=PP_ALIGN.CENTER)
t(s, 0.75, 6.22, 11.8, 0.32, '演示环境：https://116.63.14.96/', 12,
  color=MUTED, align=PP_ALIGN.CENTER)
set_notes(s, '开场约 15 秒：说明项目面向校园洗衣房，服务后勤、楼栋管理员和学生三类角色；本次汇报分为项目概述、系统演示、安全实践专述、总结与体会四部分。')

# ------------------------------------------------------------------ 第 2 页 --
s = content_slide(prs, layouts, '项目概述 · 三类角色与职责', 2,
                  '来源：需求规格说明书 §2.1–2.2 · 设备权限与状态转换')
roles = [
    ('后勤', '全局管理', '园区、楼栋、洗衣房与设备台账\n楼栋授权、账号与全局默认参数\n设置营业时段，管理全部设备上下线\n查看排队与审计，排队页只读'),
    ('楼栋管理员', '现场处置', '授权楼栋内现场核实、报修与恢复\n本楼设备临时上下线与单机参数调整\n调出、调入两端均获授权时调队\n查看本楼相关台账历史与审计'),
    ('学生', '本人排队', '查看在线设备、容量与营业时段\n入队、查看排位、取消等待记录\n到号后确认使用，接收站内通知\n通过账号管理修改本人密码'),
]
for i, (name, tag, duty) in enumerate(roles):
    x = M + i * 4.15
    card(s, x, 1.35, 3.85, 4.95, TINT if i == 1 else WHITE)
    oval(s, x + 0.25, 1.65, 0.56, 0.56, RED)
    t(s, x + 0.25, 1.65, 0.56, 0.56, name[0], 18, bold=True, color=WHITE,
      align=PP_ALIGN.CENTER)
    t(s, x + 0.98, 1.61, 2.55, 0.40, name, 20, bold=True, color=DARKRED)
    chip(s, x + 0.98, 2.10, 1.35, 0.40, tag, fill=ORANGE, size=11.5)
    t(s, x + 0.28, 2.85, 3.28, 2.85, duty, 15.5, color=BODY,
      anchor=MSO_ANCHOR.TOP, para_after=14, line_spacing=1.12)
set_notes(s, '约 30 秒：三类角色各讲一句。重点说清后勤管全局、楼栋管理员管现场、学生只操作本人排队；权限细节不在这页展开。')

# ------------------------------------------------------------------ 第 3 页 --
s = content_slide(prs, layouts, '项目概述 · 四类需求', 3,
                  '来源：需求规格说明书 §2.4、§3–§5')
reqs = [
    ('功能需求', '12 条', '账号与改密；设备台账与查询；独立队列、到号确认与自动释放；调队、通知与营业时段'),
    ('安全需求', '13 条', '登录失败锁定；越权返回 403 且数据不变；POST + CSRF；参数绑定与输出转义；口令哈希与审计'),
    ('非功能需求', '3 类目标', '可靠性：重复处理不重复产生资格或通知\n可用性：状态与提示一致，设备列表 5 秒静默更新\n可复验性：隔离库可迁移，并在 MySQL 上验证并发'),
    ('约束', '运行与范围', '账号由后勤分配，不开放自助注册；设备现场状态人工核实\n首版仅站内通知；单机 ECS 部署；规则数字由组会冻结'),
]
for i, (name, count, examples) in enumerate(reqs):
    y = 1.20 + i * 1.34
    rrect(s, M, y, 12.33, 1.10, fill=TINT if i % 2 == 0 else WHITE,
          line=BOXLINE, line_w=0.6)
    t(s, 0.75, y + 0.16, 1.70, 0.36, name, 17, bold=True, color=DARKRED)
    t(s, 0.75, y + 0.60, 1.70, 0.26, count, 12.5, bold=True, color=ORANGE)
    t(s, 2.65, y + 0.13, 9.85, 0.82, examples, 14.5, color=BODY,
      anchor=MSO_ANCHOR.MIDDLE, para_after=3, line_spacing=1.05)
set_notes(s, '约 35 秒：功能需求只点主链；安全需求强调可验收；非功能需求讲可靠、可用、可复验；最后说明账号分配、人工核实和站内通知等首版约束。')

# ------------------------------------------------------------------ 第 4 页 --
s = content_slide(prs, layouts, '项目概述 · 核心规则', 4,
                  '来源：2026-12-03 首周规则冻结及后续决议 · 需求规格说明书')
rules = [
    ('R1', '到号确认窗口', '10 分钟（300–1200 秒）', '到期未确认即过号；检修保位保留剩余确认时间'),
    ('R2', '预计占用时长', '30 分钟（1–7200 秒）', '到期自动结束使用、通知取衣并释放设备'),
    ('R3', '个人有效记录', '全局 1 条', '等待、已叫号、使用中、检修保位均占本人名额'),
    ('R4', '检修保位阈值', '6 小时（7200–43200 秒）', '等待与到号保位；达到阈值后取消并再次通知'),
    ('Q1', '单机队列容量', '15 人（5–30 人）', '容量只计等待与已叫号；展示人数另含检修保位'),
    ('T1', '营业时段', '06:00–23:00（可设全天）', '停运清空等待与到号；使用中记录跨夜保留'),
]
rows = [[('编号', True, WHITE, RED), ('规则', True, WHITE, RED),
         ('默认值与范围', True, WHITE, RED), ('边界', True, WHITE, RED)]]
for code, name, value, boundary in rules:
    rows.append([(code, True, RED, WHITE), (name, True, DARK, WHITE),
                 (value, False, BODY, WHITE), (boundary, False, BODY, WHITE)])
add_table(s, rows, M, 1.28, [0.80, 1.70, 2.65, 7.18], 0.70, size=14)
set_notes(s, '约 30 秒：不逐条念表。重点讲三条设计意图：每人一条有效记录防止囤号；检修保位有时限；容量计算与页面展示分开，避免检修保位挤占可排队容量。')

# ------------------------------------------------------------------ 第 5 页 --
s = content_slide(prs, layouts, '项目概述 · 系统设计', 5,
                  '图源：设计说明书 图 1 · docs/diagrams/components.puml')
if not os.path.exists(COMPONENTS_IMG):
    raise FileNotFoundError('缺少组件图：%s' % COMPONENTS_IMG)
add_pic_natural(s, COMPONENTS_IMG, 0.60, 1.30, 12.10)
t(s, 0.85, 5.65, 11.65, 0.62,
  '依赖方向保持单向：表示层 → 业务服务 → models / Django ORM → 数据库；业务组件不绕过 ORM 直连数据库。',
  15.5, bold=True, color=DARKRED, align=PP_ALIGN.CENTER)
set_notes(s, '约 30 秒：按图讲依赖关系。accounts 提供角色，inventory 管理设备与现场操作，queues 负责排队、通知和定时推进；所有数据访问集中走 models / Django ORM。')

# ------------------------------------------------------------------ 第 6 页 --
s = content_slide(prs, layouts, '项目概述 · 技术栈与数据设计', 6,
                  '来源：设计说明书 §2.2、§3 · 设备与排队模型数据字典')
t(s, M, 1.10, 5.15, 0.36, '技术栈', 17, bold=True, color=DARKRED)
stack = [
    ('语言', 'Python 3.12'),
    ('应用框架', 'Django 5.2.19 · 模板与原生 JavaScript'),
    ('数据库', 'MySQL 8.0.46 · 本地功能检查可用 SQLite'),
    ('服务入口', 'Nginx + Gunicorn'),
    ('运行管理', 'systemd 服务与定时推进'),
]
for i, (label, value) in enumerate(stack):
    y = 1.62 + i * 0.88
    rrect(s, M, y, 5.15, 0.70, fill=TINT if i % 2 == 0 else WHITE,
          line=BOXLINE, line_w=0.6)
    t(s, 0.72, y + 0.10, 1.10, 0.48, label, 14, bold=True, color=RED)
    t(s, 1.88, y + 0.10, 3.55, 0.48, value, 13.5, color=BODY)
t(s, 6.15, 1.10, 6.68, 0.36, '数据设计', 17, bold=True, color=DARKRED)
t(s, 6.15, 1.58, 6.68, 0.70, '15 表 · 117 字段', 30, bold=True, color=RED)
t(s, 6.15, 2.38, 6.68, 0.34, 'inventory 11 表 89 字段 · queues 4 表 28 字段', 13.5, color=BODY)
card(s, 6.15, 2.95, 6.68, 1.25, TINT)
t(s, 6.40, 3.12, 6.18, 0.32, '核心对象关系', 15, bold=True, color=DARKRED)
t(s, 6.40, 3.52, 6.18, 0.50,
  '园区 → 楼栋 → 洗衣房 → 设备\n排队记录 → 操作 → 通知 → 已读回执',
  14.5, color=BODY, para_after=4)
card(s, 6.15, 4.45, 6.68, 1.65, WHITE)
t(s, 6.40, 4.62, 6.18, 0.32, '敏感字段保护', 15, bold=True, color=DARKRED)
t(s, 6.40, 5.02, 6.18, 0.88,
  '口令只保存带盐哈希，页面与审计均不回显\n审计不记录口令或会话令牌\n密钥和数据库口令从环境读取，部署文件仅 root 可读',
  13.5, color=BODY, anchor=MSO_ANCHOR.TOP, para_after=5)
set_notes(s, '约 30 秒：技术栈一行带过；数据设计强调 15 张表围绕两条主线展开，敏感信息只保存业务必需内容，口令和凭据不进入页面、审计或仓库。')

# ------------------------------------------------------------------ 第 7 页 --
s = content_slide(prs, layouts, '项目概述 · 测试与质量', 7,
                  '来源：测试计划 · 测试报告 · 全量验收矩阵')
metrics = [
    ('159', '自动化测试', '覆盖功能与安全回归'),
    ('159/159', '云上 MySQL 复测', '0 跳过'),
    ('52', '验收用例矩阵', '34 功能 · 15 安全 · 3 并发'),
    ('4', '缺陷闭环', '均有修复与回归记录'),
]
for i, (number, label, sub) in enumerate(metrics):
    x = M + i * 3.12
    card(s, x, 1.25, 2.90, 1.60, TINT if i == 1 else WHITE)
    t(s, x + 0.20, 1.42, 2.50, 0.64, number, 29 if len(number) > 3 else 32,
      bold=True, color=RED)
    t(s, x + 0.20, 2.08, 2.50, 0.28, label, 14, bold=True, color=DARK)
    t(s, x + 0.20, 2.42, 2.50, 0.26, sub, 11.5, color=BODY)
for i, (title, body) in enumerate([
    ('本地功能回归｜SQLite',
     '152 条通过，7 条行锁用例按设计跳过。跳过不代表未通过，而是 SQLite 无法验证部署所依赖的行级锁。'),
    ('部署同型数据库复测｜MySQL 8.0.46',
     '云上隔离测试库 159/159 通过、0 跳过；测试库独立创建并在用后删除，不触碰线上运行数据。'),
]):
    y = 3.30 + i * 1.48
    rrect(s, M, y, 12.33, 1.20, fill=TINT if i == 1 else WHITE,
          line=BOXLINE, line_w=0.65)
    t(s, 0.78, y + 0.16, 4.05, 0.36, title, 16, bold=True, color=DARKRED)
    t(s, 4.95, y + 0.14, 7.55, 0.84, body, 14, color=BODY,
      anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.08)
set_notes(s, '约 25 秒：先讲测试规模，再解释本地 7 条跳过和云上 0 跳过的关系。重点不是数字本身，而是并发结论来自与部署相同的 MySQL，而不是 SQLite 推测。')

# ------------------------------------------------------------------ 第 8 页 --
s = prs.slides.add_slide(layouts[15])
t(s, M, 1.45, 12.33, 1.20, '系统演示', 44, bold=True, color=WHITE,
  align=PP_ALIGN.CENTER)
set_notes(s, '现场演示。演示结束后回到下一页安全实践专述。')

# ------------------------------------------------------------------ 第 9 页 --
s = content_slide(prs, layouts, '安全实践专述 · 安全全景', 9,
                  '来源：威胁建模报告 · threats.csv · Bandit / ZAP / 部署检查记录')
threats = [
    ('S 仿冒', 'T-01', '冒用账号、继续使用失效会话或借会话改密', '高'),
    ('T 篡改', 'T-04', '筛选值扩大结果，或设备名被解释为页面标记', '中'),
    ('T 篡改', 'T-05', '过期或重复确认造成同机双占', '高'),
    ('T 篡改', 'T-08', '借已有会话发起未经同意的写入', '中'),
    ('T 篡改', 'T-10', '停运旧记录占名额，补清误取消新调入记录', '中'),
    ('R 抵赖', 'T-06', '否认现场变更、调队、授权、台账或账号操作', '中'),
    ('I 信息泄露', 'T-03', '列表或操作反馈暴露他人排队记录', '高'),
    ('I 信息泄露', 'T-09', '叫号或调队通知错投，泄露设备与排位', '高'),
    ('D 拒绝服务', 'T-07', '重复占位或并发调入挤占最后名额', '中'),
    ('E 权限提升', 'T-02', '越权建号、改台账或设备、调队、改营业时段', '高'),
]
rows = [[('类别', True, WHITE, RED), ('编号', True, WHITE, RED),
         ('威胁场景', True, WHITE, RED), ('风险', True, WHITE, RED)]]
for kind, code, scene, risk in threats:
    rows.append([(kind, True, DARKRED, WHITE), (code, True, RED, WHITE),
                 (scene, False, BODY, WHITE), (risk, True, ORANGE if risk == '高' else BODY, WHITE)])
add_table(s, rows, M, 1.22, [1.30, 0.75, 5.20, 0.55], 0.47, size=11.8)
for i, (big, label, sub) in enumerate([
    ('0 告警', 'Bandit 静态扫描', 'Python 代码全量扫描'),
    ('高 0 · 中 0', 'ZAP 被动复扫', '实际 HTTPS 入口'),
    ('0 告警', 'check --deploy', '发布前部署配置检查'),
]):
    y = 1.22 + i * 1.72
    card(s, 8.65, y, 4.18, 1.48, TINT if i == 1 else WHITE)
    t(s, 8.90, y + 0.16, 3.68, 0.56, big, 27, bold=True, color=RED)
    t(s, 8.90, y + 0.76, 3.68, 0.28, label, 14.5, bold=True, color=DARK)
    t(s, 8.90, y + 1.08, 3.68, 0.24, sub, 11.5, color=BODY)
set_notes(s, '约 30 秒：先说明十条威胁覆盖 STRIDE 六类，再点出本次展开的两条链：T-02 权限提升和 T-04 篡改。右侧三项结果只讲结论，不展开版本和扫描过程。')

# ----------------------------------------------------------------- 第 10 页 --
chain_slide(
    prs, layouts, '安全实践专述 · 证据链① 越权',
    '滥用用例 → 威胁 → 安全需求 → 真实代码落点 → 自动化验证',
    [
        ('滥用用例 M-02',
         '· 不依赖页面入口，直接改 URL 或构造 POST\n'
         '· 越权调队、越楼操作设备\n'
         '· 越权建号、改台账、改营业时段\n'
         '· 页面隐藏只是易用性，不是权限控制\n'
         '· 覆盖垂直越权与跨楼水平越权', False),
        ('威胁 T-02',
         '· E 权限提升 · 高风险\n'
         '· 涉及账号、设备、检修、审计与调队\n'
         '· 服务端一旦漏检，攻击者就能越过角色与楼栋边界\n'
         '· 直接破坏设备状态与排队公平性\n'
         '· 对策对应 SEC-REQ-03', False),
        ('SEC-REQ-03',
         '· 每次管理写入核验角色、目标和楼栋\n'
         '· 越权返回 403，数据变更 0 条\n'
         '· 调队仅楼栋管理员，调出与调入两端均须授权\n'
         '· 营业时段仅后勤；后勤排队页只读', False),
        ('代码落点',
         'managed_device()\n按角色与当前楼栋授权取设备\n'
         'operate_device()\n现场动作再次校验\n'
         'update_room_hours()\n仅后勤可改时段\n'
         'transfer_queue()\n锁内复核两端授权\n'
         'create_managed_account\n仅后勤建号', True),
        ('测试验证',
         '· S-02 / S-03：越楼或学生操作被拒，设备字段不变\n'
         '· S-09：越权调队 403，记录与审计不增加\n'
         '· S-13：管理页与越楼 UUID 均返回 403\n'
         '· 拒绝后回读数据库，确认业务数据 0 变更\n'
         '· 云上 MySQL 全量回归通过', False),
    ],
    10,
    '编号互指：SRS §4 / 附录 · threats.csv T-02 · 设计说明书 §5 · 全量验收矩阵',
    '约 60 秒：按五个节点讲。越权页要特别强调，测试不是点页面按钮，而是直接构造越权请求；服务端返回 403 后还要回读数据库，证明业务数据和审计都没有变化。'
)

# ----------------------------------------------------------------- 第 11 页 --
chain_slide(
    prs, layouts, '安全实践专述 · 证据链② 注入与 XSS',
    '滥用用例 → 威胁 → 安全需求 → 真实代码落点 → 自动化验证',
    [
        ('滥用用例 M-04',
         '· 篡改 building / room 筛选值，试图扩大查询结果\n'
         '· 在设备名称中写入 <script> 等载荷\n'
         '· 让输入在列表、通知或审计页被当成 HTML / JS\n'
         '· 目标是越界读取或执行脚本', False),
        ('威胁 T-04',
         '· T 篡改 · 中风险\n'
         '· 数据流：设备上架与查询 → 学生\n'
         '· 两类后果：查询边界被改变，或浏览器解释恶意标记\n'
         '· 影响的不只是当前用户，还包括其他查看者\n'
         '· 对策对应 SEC-REQ-05、06', False),
        ('SEC-REQ-05 / 06',
         '· 05：服务端校验类型、取值与归属，查询使用 ORM 或绑定参数\n'
         '· 无效筛选不扩大结果\n'
         '· 06：可控文字按上下文转义，不产生额外页面节点\n'
         '· 配套严格 CSP，禁止内联与外部脚本', False),
        ('代码落点',
         'DeviceFilterForm\n限定选项范围并校验归属\n'
         'device_list()\ncleaned_data + ORM 过滤\n'
         'device_list.html\n自动转义，不使用 |safe\n'
         'business_content_security_policy\n业务页与错误页统一策略', True),
        ('测试验证',
         '· S-05：捕获 SQL，UUID 只在参数列表\n'
         '· 非法筛选返回 400 / 403，数据库不变\n'
         '· S-06：<快洗> 输出为 &lt;快洗&gt;\n'
         '· S-12：列表、通知、审计、排队页均无原始标签\n'
         '· CSP 回归与 ZAP 复扫结果作为补充', False),
    ],
    11,
    '编号互指：SRS §4 / 附录 · threats.csv T-04 · 设计说明书 §5 · 全量验收矩阵',
    '约 60 秒：这条链分两层讲。输入侧用表单校验和 ORM 参数绑定，输出侧用模板转义和 CSP；测试既有 SQL 参数捕获，也有多页面 XSS 回归，不是只依赖扫描器结论。'
)

# ----------------------------------------------------------------- 第 12 页 --
s = content_slide(prs, layouts, '总结与体会', 12)
t(s, M, 1.06, 5.95, 0.34, '我们做对了什么', 16, bold=True, color=DARKRED)
left = [
    ('规则先冻结', 'R/Q/T 数字与角色边界进入 SRS、FR 和 SEC-REQ，变更有决议与记录'),
    ('威胁驱动设计', '10 条威胁覆盖 STRIDE 六类，逐条落到安全需求、代码和自动化验证'),
    ('证据链可复核', 'M → T → SEC-REQ → code → test 编号互指，测试、扫描与部署结果均可回查'),
    ('一致性与复核', '文档↔实现复核发现并修正检修保位容量口径，发布与回滚流程可操作'),
]
for i, (head, body) in enumerate(left):
    y = 1.50 + i * 1.25
    card(s, M, y, 5.95, 1.08, TINT if i % 2 == 0 else WHITE)
    chip(s, M + 0.16, y + 0.16, 0.36, 0.36, str(i + 1), fill=RED, size=12)
    t(s, M + 0.66, y + 0.10, 5.05, 0.30, head, 14.5, bold=True, color=DARK)
    t(s, M + 0.66, y + 0.44, 5.05, 0.50, body, 11.8, color=BODY,
      anchor=MSO_ANCHOR.TOP, line_spacing=1.05)
t(s, 6.85, 1.06, 5.98, 0.34, '踩过的坑与边界', 16, bold=True, color=DARKRED)
right = [
    ('权限不能重叠', '营业时段仅后勤、调队仅楼栋管理员；后勤排队页只读'),
    ('并发要真机验证', 'SQLite 跳过的行锁用例，在部署同款 MySQL 上全部通过'),
    ('边界要说清楚', '单机部署、自签证书、首版仅站内通知；ZAP 为被动扫描，覆盖范围有限'),
]
for i, (head, body) in enumerate(right):
    y = 1.50 + i * 1.66
    card(s, 6.85, y, 5.98, 1.45, GREEN_TINT if i == 2 else WHITE)
    chip(s, 7.02, y + 0.18, 0.36, 0.36, str(i + 1), fill=ORANGE, size=12)
    t(s, 7.52, y + 0.14, 5.05, 0.30, head, 14.5, bold=True, color=DARK)
    t(s, 7.52, y + 0.50, 5.05, 0.72, body, 12.2, color=BODY,
      anchor=MSO_ANCHOR.TOP, line_spacing=1.06)
set_notes(s, '约 45 秒：沿用项目过程中的真实收获。规则先冻结、威胁驱动、证据链和一致性复核各一句；右侧说明权限收敛、并发验证和首版边界。最后进入 AI 使用清单。')

# ----------------------------------------------------------------- 第 13 页 --
s = content_slide(prs, layouts, 'AI 使用清单')
ai_rows = [
    [('用途', True, WHITE, RED), ('范围', True, WHITE, RED), ('工具', True, WHITE, RED)],
    [('需求与文档整理', True, DARKRED, WHITE),
     ('资料检索、结构对齐、措辞与一致性检查；需求和结论由组内评审确定', False, BODY, WHITE),
     ('待组内填写', False, BODY, WHITE)],
    [('系统设计与图表', True, DARKRED, WHITE),
     ('PlantUML / SVG 修订与渲染、威胁清单查漏；设计与分析由组员复核', False, BODY, WHITE),
     ('待组内填写', False, BODY, WHITE)],
    [('编码实现', True, DARKRED, WHITE),
     ('功能代码初稿、重构与审查提示；由组员复核并运行测试后采用', False, BODY, WHITE),
     ('待组内填写', False, BODY, WHITE)],
    [('测试与部署', True, DARKRED, WHITE),
     ('测试用例与脚本辅助、部署命令核对；结果以实际执行记录为准', False, BODY, WHITE),
     ('待组内填写', False, BODY, WHITE)],
    [('汇报材料', True, DARKRED, WHITE),
     ('PPT 结构、文案草稿与排版；由组员改写、核对并主讲', False, BODY, WHITE),
     ('待组内填写', False, BODY, WHITE)],
]
add_table(s, ai_rows, 0.65, 1.35, [2.05, 7.05, 2.93], 0.84, size=14)
set_notes(s, '本页只展示 AI 使用清单。工具列需按四位组员实际使用补全；范围按真实情况修订，不编造审批或人工审查记录。')

# ----------------------------------------------------------------- 第 14 页 --
s = prs.slides.add_slide(layouts[15])
t(s, M, 1.45, 12.33, 1.20, '谢谢', 46, bold=True, color=WHITE,
  align=PP_ALIGN.CENTER)
set_notes(s, '结束汇报，进入答辩。')

prs.save(OUT)
print('saved %s | slides = %d' % (OUT, len(prs.slides)))
