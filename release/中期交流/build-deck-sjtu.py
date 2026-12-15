# -*- coding: utf-8 -*-
"""把已定稿的《中期交流PPT.pptx》套上上海交通大学通用模板，产出新文件。

用法：python build-deck-sjtu.py
输入：0.上海交通大学通用PPT模板.pptx（模板）+ build-deck.js（内容与坐标参照，只读）
输出：中期交流PPT_交大模板_v2.pptx

v2 相对 v1 的改动（2026-12-13）：
- 封面去掉整页截图，改为纯排版；
- 第 4 页弃用投影不可读的 DFD 位图，改画原生「攻击面」示意图；
- 第 5 页整页截图换成两张界面卡片裁切（assets/card-*.png），不再承诺现场演示；
- 全册删掉「来源：…」「运行环境」「进行中」等 11pt 小字页脚（仅第 7 页保留一行）；
- 各页正文压短、字号抬高；第 2 页去掉四个大数字，规则表字号 14。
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
TEMPLATE = r'D:\前P盘\SJTU\交大PPT模版\交大PPT模版\0.上海交通大学通用PPT模板.pptx'
OUT = os.path.join(HERE, '中期交流PPT_交大模板_v2.pptx')
ASSETS = os.path.join(HERE, 'assets')

W, H, M = 13.333, 7.5, 0.5
FONT = 'Microsoft YaHei'

# ---- 配色：交大红系（模板 accent1 = C8161E）----
RED = RGBColor(0xC8, 0x16, 0x1E)        # 主色 / 交大红
DARKRED = RGBColor(0x8E, 0x10, 0x16)    # 红底上的深红块
DARK = RGBColor(0x1B, 0x1C, 0x21)       # 正文深灰（模板 dk2）
MUTED = RGBColor(0x59, 0x59, 0x59)      # 次要文字
TINT = RGBColor(0xFC, 0xEC, 0xEA)       # 浅红底（替换原浅绿）
LINE = RGBColor(0xD8, 0xD8, 0xD8)       # 分隔线浅灰
BOXLINE = RGBColor(0xD0, 0xD0, 0xD0)    # 组件图白框描边
ORANGE = RGBColor(0xC2, 0x41, 0x0C)     # 强调橙（加深以满足对比度）
ORANGE_TINT = RGBColor(0xFD, 0xF1, 0xEA)
ORANGE_DESC = RGBColor(0xFF, 0xF0, 0xE6)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
PINK = RGBColor(0xFF, 0xD9, 0xDB)       # 红底上的浅色文字
SHADOW_CLR = '1B1C21'


# ----------------------------------------------------------------- helpers --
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
    """对应 build-deck.js 的 t()：margin 0、默认垂直居中、\n 拆成多段。"""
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
    """原生直线（cxnSp），与 build-deck.js 的 arrow() 等价。"""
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
    """按原比例放置（只给宽度，高度由图片比例决定）。"""
    iw, ih = Image.open(path).size
    h = w * ih / iw
    pic = slide.shapes.add_picture(path, Inches(x), Inches(y), Inches(w), Inches(h))
    if border:
        pic.line.color.rgb = LINE
        pic.line.width = Pt(0.75)
    pic._element.nvPicPr.cNvPr.set('descr', os.path.relpath(path, HERE).replace('\\', '/'))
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
    """rows: [[(text, bold, color, fill), ...], ...]；保持为真正的 table 对象。"""
    n_rows, n_cols = len(rows), len(col_w)
    gf = slide.shapes.add_table(n_rows, n_cols, Inches(x), Inches(y),
                                Inches(sum(col_w)), Inches(row_h * n_rows))
    tbl = gf.table
    tblPr = tbl._tbl.find(qn('a:tblPr'))
    if tblPr is not None:                      # 去掉主题表格样式与条纹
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
            cell.margin_top = cell.margin_bottom = Inches(0.06)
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
    """内容页标题：落在模板红色标题条内，白色加粗。"""
    return t(slide, 1.18, 0.06, 10.60, 0.63, text, 27, bold=True, color=WHITE)


def source_line(slide, txt):
    return t(slide, M, H - 0.46, 11.0, 0.32, txt, 11, color=MUTED)


def page_num(slide, n):
    return t(slide, W - 1.0, H - 0.42, 0.6, 0.3, '%d / 8' % n, 11, color=MUTED,
             align=PP_ALIGN.RIGHT)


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


# --------------------------------------------------------------- 模板改造 --
prs = Presentation(TEMPLATE)

# 清空模板自带的 25 页示例
lst = prs.slides._sldIdLst
for el in list(lst):
    prs.part.drop_rel(el.get(qn('r:id')))
    lst.remove(el)

layouts = prs.slide_masters[0].slide_layouts

# 封面版式：两条装饰横线左对齐到文字栏
for nm, yy in (('直接连接符 11', 1.42), ('直接连接符 12', 3.52)):
    sh = find_shape(layouts[0], nm)
    sh.left, sh.top, sh.width = Inches(0.72), Inches(yy), Inches(7.48)

# 仅标题版式：删掉底部装饰条（与来源行/页码冲突）
band = find_shape(layouts[7], '图片 3')
band._element.getparent().remove(band._element)

# 封底版式：删掉两条短横线（横穿两栏正文），校徽移到右上角
for nm in ('直接连接符 12', '直接连接符 13'):
    sh = find_shape(layouts[10], nm)
    sh._element.getparent().remove(sh._element)
logo = find_shape(layouts[10], '图片 18')
logo.left, logo.top = Inches(11.75), Inches(0.28)
logo.width = logo.height = Inches(1.15)

# ------------------------------------------------------------------ 第 1 页 --
s = prs.slides.add_slide(layouts[0])          # 封面
t(s, 0.75, 0.85, 6.9, 0.36, 'NIS3368 安全开发模型及安全编程 · 分组开发中期交流',
  13.5, color=MUTED, spc=2)
t(s, 0.72, 1.55, 6.9, 1.9, '校园洗衣房运营\n与排队系统', 51, bold=True, color=RED)
t(s, 0.75, 3.62, 6.6, 0.5, '三端协同的校园洗衣房设备管理与排队平台', 19, color=DARK)
t(s, 0.75, 4.35, 6.6, 0.4, '需求分析 · 系统设计 · 编码测试阶段成果与后续规划', 14, color=MUTED)
for i, (k, v) in enumerate([('A', '项目经理'), ('B', '需求与设计'),
                            ('C', '开发与部署'), ('D', '测试与安全')]):
    x = 0.75 + i * 1.78
    chip(s, x, 5.35, 1.62, 0.66, '%s · %s' % (k, v), fill=RED, size=14.5, radius=0.09)
t(s, 0.75, 6.25, 6.0, 0.35, '2026 年 12 月 14 日', 13, color=MUTED)
set_notes(s, '开场 20 秒：一句话定位——校园洗衣房的设备运营与排队系统，三端角色。'
             '介绍组内 ABCD 分工，直接进需求。（本页约 0.5 分钟）')

# ------------------------------------------------------------------ 第 2 页 --
s = prs.slides.add_slide(layouts[7])
page_title(s, '需求分析：规则冻结，需求可验收')
t(s, M, 1.12, 4.7, 0.35, '三端角色与职责边界', 15, bold=True, color=RED)
for i, (name, duty) in enumerate([
        ('后勤', '全园区资产台账、楼栋授权与全局参数'),
        ('楼栋管理员', '授权楼栋的现场状态、报修与腾空确认'),
        ('学生', '仅本人排队记录：入队 / 排位 / 取消')]):
    y = 1.62 + i * 1.06
    card(s, M, y, 4.7, 0.9)
    oval(s, M + 0.22, y + 0.25, 0.4, 0.4, RED)
    t(s, M + 0.22, y + 0.25, 0.4, 0.4, name[0], 14, bold=True, color=WHITE,
      align=PP_ALIGN.CENTER)
    t(s, M + 0.82, y + 0.14, 3.7, 0.32, name, 15.5, bold=True, color=DARK)
    t(s, M + 0.82, y + 0.47, 3.75, 0.32, duty, 13, color=MUTED)
t(s, M, 4.95, 4.7, 0.9,
  '五条滥用用例覆盖仿冒、越权、注入三类威胁，每条对策可直接进验收标准。',
  13.5, color=DARK)
rules = [('R1', '到号确认窗口', '10 分钟 · 过号顺延'),
         ('R2', '预计占用时长', '30 分钟 · 转待取'),
         ('R3', '有效排队上限', '全局 1 条 · 含检修保位'),
         ('R4', '检修解散阈值', '6 小时 · 超时解散'),
         ('Q1', '单机队列容量', '15 人 · 含到号'),
         ('T1', '运营时段', '06:00–23:00 · 停运清空')]
rows = [[('编号', True, WHITE, RED), ('规则', True, WHITE, RED),
         ('冻结值（默认，可配置）', True, WHITE, RED)]]
for r in rules:
    rows.append([(r[0], True, RED, WHITE), (r[1], False, DARK, WHITE),
                 (r[2], False, DARK, WHITE)])
add_table(s, rows, 5.55, 1.42, [0.95, 2.1, 4.23], 0.60, size=14)
t(s, 5.55, 5.80, 7.28, 0.34,
  '六处争议组会逐条拍板冻结，改动须重议留痕', 14, color=DARK)
t(s, 5.55, 6.32, 7.28, 0.32,
  '12 功能需求 · 13 安全需求 · 5 滥用用例 · 10 条威胁', 14, color=MUTED)
page_num(s, 2)
set_notes(s, '约 1.2 分钟。讲三端边界一句带过；规则表挑 R3（全局一条）与 R4（6 小时解散）'
             '讲为什么——防囤号、防无限保位。强调冻结机制：数字有唯一权威来源。')

# ------------------------------------------------------------------ 第 3 页 --
s = prs.slides.add_slide(layouts[7])
page_title(s, '系统设计：分层架构，安全决策有落点')

SF = 1.10
OX, OY = 0.5, 1.42


def sx(x):
    return OX + (x - 0.6) * SF


def sy(y):
    return OY + (y - 1.5) * SF


def bx(x, y, w, h, txt, primary=False, dashed=False):
    X, Y, Wd, Hd = sx(x), sy(y), w * SF, h * SF
    if dashed:
        rrect(s, X, Y, Wd, Hd, fill=WHITE, radius=0.05, line=RED, line_w=1.0,
              dashed=True)
    elif primary:
        rrect(s, X, Y, Wd, Hd, fill=RED, radius=0.05, line=None)
    else:
        rrect(s, X, Y, Wd, Hd, fill=WHITE, radius=0.05, line=BOXLINE, line_w=1.25)
    t(s, X + 0.05, Y, Wd - 0.1, Hd, txt, 13.5, bold=True,
      color=(WHITE if primary else DARK), align=PP_ALIGN.CENTER)


rrect(s, sx(2.15), sy(1.5), 5.15 * SF, 3.1 * SF, fill=None, radius=0.06,
      line=RED, line_w=1.25, dashed=True)
t(s, sx(2.32), sy(1.56) - 0.04, 3.0, 0.30, 'Django 应用', 13, bold=True, color=RED)
bx(0.6, 2.45, 1.15, 1.0, '浏览器', True)
bx(2.45, 1.98, 2.35, 0.6, '账号与角色\naccounts')
bx(2.45, 2.78, 2.35, 0.6, '设备与现场操作\ninventory')
bx(2.45, 3.58, 2.35, 0.6, '排队与排位\nqueues')
bx(5.05, 2.78, 2.05, 0.6, 'Django ORM\n数据访问收口', True)
bx(5.05, 3.58, 1.95, 0.6, '通知与定时', False, True)
bx(7.5, 2.78, 1.3, 0.6, 'MySQL\n8.0')
line_shape(s, sx(1.75), sy(2.28), 0.7 * SF, 0.67 * SF, flip_v=True)
line_shape(s, sx(1.75), sy(2.95), 0.7 * SF, 0.13 * SF)
line_shape(s, sx(1.75), sy(2.95), 0.7 * SF, 0.93 * SF)
line_shape(s, sx(3.55), sy(2.58), 1.65 * SF, 0.2 * SF)
line_shape(s, sx(4.8), sy(3.08), 0.25 * SF, 0)
line_shape(s, sx(4.8), sy(3.38), 0.25 * SF, 0.5 * SF, flip_v=True)
line_shape(s, sx(6.07), sy(3.38), 0, 0.2 * SF, flip_v=True, dashed=True)
line_shape(s, sx(7.1), sy(3.08), 0.4 * SF, 0)
t(s, 0.5, 4.95, 9.0, 0.30,
  '组件依赖单向，数据访问统一收口 ORM', 13, color=MUTED)
for i, (h_, d_) in enumerate([
        ('访问收口 ORM', '禁止拼 SQL，注入断在架构层'),
        ('状态只走服务函数', '视图不直改状态，事务内重检'),
        ('全局 1 条排队', '生成列 + 唯一约束兜底'),
        ('审计同事务', '留痕与变更同生共死')]):
    x = 0.5 + i * 3.1
    card(s, x, 5.40, 2.95, 1.32)
    chip(s, x + 0.18, 5.55, 0.36, 0.36, str(i + 1), fill=RED, size=13)
    t(s, x + 0.62, 5.50, 2.20, 0.32, h_, 14, bold=True, color=DARK)
    t(s, x + 0.20, 5.96, 2.58, 0.60, d_, 12.5, color=MUTED)
page_num(s, 3)
set_notes(s, '约 0.8 分钟。指组件图讲依赖单向、ORM 收口；底部四条决策各念标题即可，'
             '细节留给证据链页。')

# ------------------------------------------------------------------ 第 4 页 --
s = prs.slides.add_slide(layouts[7])
page_title(s, '威胁建模：STRIDE 六类全覆盖，对策落到文件')

# 左：原生攻击面示意（替代投影不可读的 DFD 位图）
for i, name in enumerate(['学生', '楼栋管理员', '后勤']):
    rrect(s, 0.55, 2.2 + i * 1.15, 1.55, 0.72, fill=RED, radius=0.06)
    t(s, 0.6, 2.2 + i * 1.15, 1.45, 0.72, name, 13.5, bold=True, color=WHITE,
      align=PP_ALIGN.CENTER)
    line_shape(s, 2.15, 2.56 + i * 1.15, 0.78, 0)
rrect(s, 2.95, 1.55, 3.5, 4.75, fill=None, radius=0.06, line=RED, line_w=1.25,
      dashed=True)
t(s, 3.12, 1.62, 2.6, 0.30, '服务端信任边界', 13, bold=True, color=RED)
for i, name in enumerate(['会话与角色', '排队与分配', '设备操作', '通知与审计']):
    rrect(s, 3.15, 2.3 + i * 0.85, 3.1, 0.66, fill=WHITE, radius=0.05,
          line=BOXLINE, line_w=1.25)
    t(s, 3.2, 2.3 + i * 0.85, 3.0, 0.66, name, 13.5, bold=True, color=DARK,
      align=PP_ALIGN.CENTER)
for i, (name, yy) in enumerate([('MySQL\n业务库', 2.28), ('审计\n记录', 4.83)]):
    rrect(s, 6.9, yy, 1.4, 0.72, fill=WHITE, radius=0.05, line=BOXLINE, line_w=1.25)
    t(s, 6.95, yy, 1.3, 0.72, name, 13, bold=True, color=DARK, align=PP_ALIGN.CENTER)
    line_shape(s, 6.47, yy + 0.36, 0.4, 0)
t(s, 0.5, 6.42, 8.0, 0.30,
  '外部实体 → 4 个服务入口 → 业务库 / 审计记录；写入全部经 ORM 参数化', 12.5,
  color=MUTED)

t(s, 8.55, 1.42, 4.3, 0.80, '156 → 10', 40, bold=True, color=RED)
t(s, 8.55, 2.30, 4.3, 0.60,
  'DFD 生成 156 条候选 → 人工分诊 → 定稿 10 条', 13.5, color=MUTED)
t(s, 8.55, 3.12, 4.3, 0.32, 'STRIDE 六类 · 10 条威胁', 14, bold=True, color=RED)
for i, (k, name, n) in enumerate([('S', '仿冒', 1), ('T', '篡改', 4), ('R', '抵赖', 1),
                                  ('I', '信息泄露', 2), ('D', '拒绝服务', 1),
                                  ('E', '权限提升', 1)]):
    x = 8.55 + (i % 2) * 2.2
    y = 3.55 + (i // 2) * 0.60
    card(s, x, y, 2.0, 0.50, WHITE)
    chip(s, x + 0.09, y + 0.08, 0.34, 0.34, k, fill=RED, size=12.5)
    t(s, x + 0.52, y, 1.4, 0.5, '%s %d' % (name, n), 12.5, bold=True, color=DARK)
t(s, 8.55, 5.55, 4.3, 0.34, '10 条中 9 条本地验证通过', 13.5, color=MUTED)
page_num(s, 4)
set_notes(s, '约 1.2 分钟。左图讲一条数据流就是一个攻击面；156→10 讲人工分诊方法论；'
             'STRIDE 六格证明无漏类。与下一页证据链呼应。')

# ------------------------------------------------------------------ 第 5 页 --
s = prs.slides.add_slide(layouts[7])
page_title(s, '编码实现：三端可运行，主链已贯通')
t(s, M, 1.45, 5.9, 0.32, '学生端 · 已叫号待确认', 14, bold=True, color=RED)
add_pic_natural(s, os.path.join(ASSETS, 'card-student.png'), M, 1.82, 6.2)
t(s, M, 3.02, 6.2, 0.32,
  '截止时刻由服务器判定，过期自动顺延下一位', 12.5, color=MUTED)
t(s, M, 3.55, 5.9, 0.32, '管理员端 · 仅授权楼栋设备', 14, bold=True, color=RED)
add_pic_natural(s, os.path.join(ASSETS, 'card-manager.png'), M, 3.92, 6.2)
t(s, M, 5.12, 6.2, 0.32,
  '越楼请求 403，目标设备数据零变化（有断言）', 12.5, color=MUTED)
t(s, 7.15, 1.42, 5.6, 0.34, '主链已贯通', 14.5, bold=True, color=RED)
for i, (h_, d_) in enumerate([
        ('后勤建台账', '登记页：园区 → 楼栋 → 洗衣房 → 设备'),
        ('学生入队', '看设备、加入队列、排位可见'),
        ('叫号与确认', '队首限时确认，过期顺延'),
        ('跨楼请求 403', '越权当场拦截，数据零变化')]):
    y = 1.85 + i * 1.22
    is_last = (i == 3)
    rrect(s, 7.15, y, 5.65, 1.05, fill=(ORANGE if is_last else TINT), radius=0.07,
          shadow=True)
    t(s, 7.38, y + 0.16, 5.2, 0.30, h_, 14.5, bold=True,
      color=(WHITE if is_last else DARK))
    t(s, 7.38, y + 0.56, 5.2, 0.28, d_, 12,
      color=(ORANGE_DESC if is_last else MUTED))
page_num(s, 5)
set_notes(s, '约 1 分钟。对着两张界面截图讲主链：叫号、确认、排位、通知；'
             '最后一步停在 403——为下一页证据链铺垫。')

# ------------------------------------------------------------------ 第 6 页 --
s = prs.slides.add_slide(layouts[7])
page_title(s, '测试与质量：83 条自动化测试全绿')
for i, (n, label, sub) in enumerate([
        ('83', '自动化测试', '79 过 + 4 并发转真机'),
        ('78/78', 'MySQL 8.0 真机', '双连接并发全通过'),
        ('0', 'Bandit 高危告警', '扫描 39 个源文件'),
        ('38', '验收用例矩阵', '28 功能 · 8 安全 · 2 并发')]):
    x = M + i * 3.12
    card(s, x, 1.45, 2.9, 2.05, TINT if i == 1 else WHITE)
    t(s, x + 0.25, 1.72, 2.45, 0.85, n, 44, bold=True, color=RED)
    t(s, x + 0.25, 2.62, 2.45, 0.32, label, 14, bold=True, color=DARK)
    t(s, x + 0.25, 2.95, 2.45, 0.40, sub, 12.5, color=MUTED)
t(s, M, 3.95, 7.0, 0.4, '并发与安全：真机证据', 15, bold=True, color=RED)
for i, (h_, d_) in enumerate([
        ('并发双连接实测',
         '同一学生并发入队仅 1 条成功 · 争最后名额仅 1 人入队 · C-02 在 MySQL 通过'),
        ('登录与输入输出回归',
         '会话轮换 · CSRF · 5 次失败锁 10 分钟 · 筛选 ORM 绑定 · 403 双断言')]):
    y = 4.50 + i * 1.10
    chip(s, M, y + 0.06, 0.34, 0.34, str(i + 1), fill=RED, size=12, radius=0.07)
    t(s, M + 0.52, y, 12.0, 0.34, h_, 14.5, bold=True, color=DARK)
    t(s, M + 0.52, y + 0.38, 12.3, 0.40, d_, 13, color=MUTED)
page_num(s, 6)
set_notes(s, '约 0.8 分钟。念四个数字即可，重点讲为什么 83 条里那 4 条必须真机：'
             'SQLite 没有行锁，并发正确性只能在部署同款数据库验证。')

# ------------------------------------------------------------------ 第 7 页 --
s = prs.slides.add_slide(layouts[7])
page_title(s, '安全证据链：一条编号走到底')
t(s, M, 1.15, 12.3, 0.38,
  '以「跨楼栋越权」为例——从需求阶段的攻击假设，到可复现的测试结论：', 15, color=DARK)
for i, (tag, body, c) in enumerate([
        ('滥用用例 M-02', '操作非授权\n楼栋设备', RED),
        ('威胁 T-02', '越权 · 高风险', RED),
        ('SEC-REQ-03', '校验角色、目标、\n楼栋归属', RED),
        ('代码落点', 'services.py\noperate_device()', RED),
        ('测试 F-05 / S-02', '本楼成功留审计；\n跨楼 403 零变化', ORANGE)]):
    x = M + i * 2.47
    w = 2.16
    card(s, x, 2.0, w, 3.0, ORANGE_TINT if i == 4 else WHITE)
    chip(s, x + 0.17, 2.22, w - 0.34, 0.52, tag, fill=c, size=12.5)
    t(s, x + 0.2, 2.95, w - 0.4, 1.9, body, 14, color=DARK)
    if i < 4:
        right_arrow(s, x + w + 0.03, 3.35, 0.25, 0.34, LINE)
t(s, M, 5.35, 12.3, 0.42,
  '编号从需求追到测试报告，可回溯、可重放', 18, bold=True, color=DARK)
t(s, M, 5.98, 12.3, 0.34,
  'SRS v2 → threats.csv → SDD → 代码落点 → 测试结论', 14, color=MUTED)
source_line(s, '来源：SRS v2 §4 / 附录 · threats.csv T-02 · src/inventory/services.py '
               '· test/test_device_views.py')
page_num(s, 7)
set_notes(s, '约 1 分钟，本页是安全课程的「方法论名片」。逐节点念编号，'
             '最后指最右橙卡：结论已自动化回归，每次提交防倒退。')

# ------------------------------------------------------------------ 第 8 页 --
s = prs.slides.add_slide(layouts[10])         # 封底（交大红底）
t(s, M, 0.5, 12.3, 0.7, '总结与后续规划', 33, bold=True, color=WHITE)
t(s, M, 1.5, 5.9, 0.36, '中期已达成的四个基线', 15, bold=True, color=PINK)
for i, (h_, d_) in enumerate([
        ('规则基线', 'R/Q/T 规则组会冻结，唯一权威来源'),
        ('文档基线', 'SRS v2 · SDD · 威胁建模 · 图源码入库'),
        ('代码基线', '三端主链已贯通 · 83 条自动化测试'),
        ('质量基线', 'Bandit 0 高危 · 403 有断言 · 审计留痕')]):
    y = 2.05 + i * 1.08
    chip(s, M, y + 0.03, 0.36, 0.36, str(i + 1), fill=DARKRED, size=12, color=PINK)
    t(s, M + 0.55, y, 5.3, 0.34, h_, 15.5, bold=True, color=WHITE)
    t(s, M + 0.55, y + 0.37, 5.3, 0.55, d_, 12.5, color=PINK)
t(s, 6.9, 1.5, 5.9, 0.36, '里程碑', 15, bold=True, color=PINK)
for i, (d_, h_, sub) in enumerate([
        ('12/14', '中期汇报（本报告）', '8 页 / 约 7 分钟'),
        ('至 12/24', '功能与部署收尾',
         '云上复跑 · ZAP 复扫 · 人工调队 · 终版文档'),
        ('12/28–31', '终期汇报',
         '可运行系统 · 测试报告 · 部署基线 · 答辩演示')]):
    y = 2.05 + i * 1.42
    if i == 2:
        chip(s, 6.9, y + 0.08, 1.25, 0.5, d_, fill=WHITE, size=13, color=RED,
             radius=0.09)
    else:
        chip(s, 6.9, y + 0.08, 1.25, 0.5, d_, fill=DARKRED, size=13, color=WHITE,
             radius=0.09)
    t(s, 8.35, y, 4.45, 0.34, h_, 15.5, bold=True, color=WHITE)
    t(s, 8.35, y + 0.37, 4.45, 0.9, sub, 12.5, color=PINK)
    if i < 2:
        line_shape(s, 7.5, y + 0.62, 0, 0.86, color=DARKRED, width=1.5, arrow=False)
line_shape(s, M, 6.35, 12.33, 0, color=DARKRED, width=1.0, arrow=False)
t(s, M, 6.40, 12.3, 0.30,
  'AI 产出仅作候选，人工评审定稿，编号全程可追溯', 12.5, color=PINK)
set_notes(s, '约 0.8 分钟。左侧四基线收束全场；右侧三个节点念日期与交付物。'
             '结尾一句：所有材料在仓库 docs/ 可查，欢迎提问。')

# ------------------------------------------------------------------ 收尾 ----
for sl in prs.slides:
    drop_placeholders(sl)

cp = prs.core_properties
cp.author = 'campus-laundry'
cp.title = '校园洗衣房运营与排队系统 · 中期交流'

prs.save(OUT)
print('saved', OUT, '| slides =', len(prs.slides))
