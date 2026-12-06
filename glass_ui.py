"""苹果系统风格的桌宠界面：纯 PIL 渲染，不依赖 Tk，可离屏测试。

版式参考 iOS / macOS：大圆角材质卡片、系统色、等宽细体数字、灰底胶囊按钮、
inset grouped 设置列表、iOS 开关。基础绘制件在 glass_kit.py。
所有尺寸以「逻辑像素」书写，渲染时乘以 DPI 缩放；返回的点击区域已是物理像素。
旧版玻璃界面保存在 备份_旧版界面/glass_ui_v1.py。
"""
from dataclasses import dataclass, field
from functools import lru_cache

from PIL import Image, ImageDraw, ImageOps

import glass_kit as K
from glass_kit import (P, col, mix, font, fit_text, wrap_text, draw_text, draw_tabular, draw_icon,
                       draw_button, draw_switch, draw_ring, draw_status_dot, smask, paint,
                       kind_color, text_w)

M, CW = 20, 320                    # 阴影边距、卡片宽度
W = CW + 2 * M
PET, STAGE = 176, 188              # 角色框边长、角色区高度
CARD_R = 26                        # 卡片圆角
CARD_H, PILL_H = 330, 44
BTN_H, GAP, MSG_H = 34, 8, 60
H_FULL, H_COMPACT = STAGE + CARD_H + M, STAGE + PILL_H + M


@dataclass
class Btn:
    id: str
    label: str = ''
    style: str = 'secondary'      # primary success accent secondary ghost danger
    icon: str = ''
    enabled: bool = True
    tip: str = ''
    weight: float = 1.0
    done: bool = False


@dataclass
class View:
    compact: bool = False
    status_text: str = ''
    status_kind: str = 'off'
    switch_on: bool = False
    switch_tip: str = ''
    phase_text: str = ''
    time_text: str = ''
    sub_text: str = ''
    ring: object = None            # 0..1 或 None
    ring_kind: str = 'idle'
    message: str = ''
    countdown: object = None       # (比例, 文字, 颜色类别) 或 None
    rows: list = field(default_factory=list)   # 每行是 list[Btn] 或 str（小标题）
    footer: str = ''
    links: list = field(default_factory=list)
    pill_text: str = ''
    pill_btn: object = None        # 折叠状态下仍可点的一个关键按钮
    time_caption: str = ''
    ring_icon: str = ''
    message_kind: str = 'info'     # info ok warn
    panel: str = 'main'            # main stats settings
    stats: object = None           # pet_stats.load_stats 的结果
    srows: list = field(default_factory=list)   # 设置行 (id, 文字, 当前值, 类型)
    tip: str = ''                  # 当前悬停控件的说明，显示在页脚


def set_dark(dark):
    """切换浅色 / 深色配色。窗口在系统外观变化时调用。"""
    K.use_palette(bool(dark))


class _Ctx:
    """一次渲染的共享状态：缩放、坐标换算、命中区域收集。"""

    def __init__(self, img, S, mm, top, hot, down, pulse):
        self.img, self.S, self.mm, self.top = img, S, mm, top
        self.hot, self.down, self.pulse = hot, down, pulse
        self.hits = []

    def sc(self, x):
        return int(round(x * self.S))

    def X(self, x):
        return self.mm + self.sc(x)

    def Y(self, y):
        return self.top + self.sc(y)

    def hit(self, id_, box, enabled=True, tip=''):
        self.hits.append((id_, tuple(int(v) for v in box), bool(enabled), tip))

def pet_rect(S):
    """角色框（物理像素）：(x, y, 边长)。窗口宽度 = 卡片宽 + 两侧阴影边距。"""
    S = round(S, 2)
    s = int(PET * S)
    w = int(round(CW * S)) + 2 * int(M * S)
    return (w - s) // 2, int(round((STAGE - PET + 8) * S)), s


def canvas_size(compact, S):
    S = round(S, 2)
    h = H_COMPACT if compact else H_FULL
    return int(round((CW + 2 * M) * S)), int(round(h * S))


@lru_cache(maxsize=8)
def _foot_shadow(w, h, S, dark):
    """角色脚下的柔和投影，让角色看起来站在卡片上沿。"""
    px, py, ps = pet_rect(S)
    ground = int(STAGE * S)
    return K.soft_shadow(w, h, [px + ps * .22, ground - 7 * S, px + ps * .78, ground + 3 * S], 4 * S, 110)


def _icon_button(c, ident, icon, tip, cx, cy, size=26, isz=14, on=False):
    """圆形图标按钮：悬停时出现浅灰圆底。返回命中框。"""
    r = c.sc(size) // 2
    box = (cx - r, cy - r, cx + r, cy + r)
    hot = c.hot == ident
    if hot:
        K.draw_hover_disc(c.img, box, c.S, 70 if c.down == ident else 40)
    tone = P.blue if on else (P.label if hot else P.secondary)
    draw_icon(c.img, icon, cx, cy, c.sc(isz), col(tone))
    c.hit(ident, box, True, tip)
    return box


def _traffic(c, y):
    """macOS 红黄圆点：左红为退出，黄为收起。悬停时显示符号。"""
    S = c.S
    group_hot = c.hot in ('close', 'fold')
    for ident, cx, color, glyph, tip in (('close', 22, P.red, 'close', '退出桌宠'),
                                         ('fold', 40, (255, 189, 46), 'min', '收起为小条')):
        r = c.sc(6)
        x = c.X(cx)
        shade = mix(color, (0, 0, 0), .12 if c.down == ident else 0)
        paint(c.img, (x - r, y - r), smask(2 * r, 2 * r, r), col(shade))
        K.ring_outline(c.img, (x - r, y - r), 2 * r, 2 * r, r, (0, 0, 0, 40), 1)
        if group_hot:
            draw_icon(c.img, glyph, x, y, c.sc(9), (0, 0, 0, 150), 2.2)
        pad = c.sc(10)
        c.hit(ident, (x - pad, y - pad, x + pad, y + pad), True, tip)


def _header(c, v):
    """顶栏：左侧红黄圆点，其后是状态，右侧是摄像头开关。"""
    S, img = c.S, c.img
    y = c.Y(22)
    _traffic(c, y)
    draw_status_dot(img, c.X(66), y, v.status_kind, S, c.pulse)
    f = font('ui', 12.4 * S)
    sw_cx = c.X(CW - 16 - 21)
    label_right = sw_cx - c.sc(21 + 8)
    draw_text(img, (c.X(78), y), fit_text(v.status_text, f, label_right - c.sc(34) - c.X(78)), f, P.label, 'lm')
    box = draw_switch(img, sw_cx, y, v.switch_on, S, c.hot == 'sense')
    c.hit('sense', (box[0] - c.sc(34), box[1] - c.sc(5), box[2] + c.sc(4), box[3] + c.sc(5)), True, v.switch_tip)
    draw_text(img, (box[0] - c.sc(8), y), '感知', font('ui', 11.5 * S), P.secondary, 'rm')


def _timer(c, v, y0):
    """计时区：左侧细圆环，右侧细体大数字。返回下一块的 y（逻辑像素）。"""
    S, img = c.S, c.img
    color = kind_color(v.ring_kind)
    cx, cy = c.X(62), c.Y(y0 + 48)
    draw_ring(img, cx, cy, c.sc(36), c.sc(6), v.ring, color, S)
    if v.ring_icon:
        draw_icon(img, v.ring_icon, cx, cy, c.sc(24), col(color), 1.7)
    tx = c.X(118)
    draw_text(img, (tx, c.Y(y0 + 17)), v.phase_text, font('bold', 11.6 * S), color, 'lm')
    draw_tabular_left(img, tx, c.Y(y0 + 52), v.time_text, font('num', 50 * S, 300), P.label)
    draw_text(img, (tx, c.Y(y0 + 86)), fit_text(v.sub_text, font('ui', 11.5 * S), c.sc(190)),
              font('ui', 11.5 * S), P.secondary, 'lm')
    return y0 + 104


def draw_tabular_left(img, x, cy, text, f, fill):
    """左对齐的等宽数字，倒计时每秒变化时整组不抖。"""
    cell = max(text_w(d, f) for d in '0123456789')
    d = ImageDraw.Draw(img)
    for ch in text:
        wd = cell if ch.isdigit() else text_w(ch, f)
        d.text((x + wd / 2, cy), ch, font=f, fill=col(fill), anchor='mm')
        x += wd


def _message(c, v, y0):
    """提示条：固定高度，避免状态切换时窗口跳动。浅色底加图标，iOS 通知横幅的做法。"""
    S, img = c.S, c.img
    x, w = c.X(16), c.sc(CW - 32)
    f = font('ui', 12.2 * S)
    tone = {'ok': P.green, 'warn': P.orange}.get(v.message_kind, P.blue)
    icon = {'ok': 'check', 'warn': 'bell'}.get(v.message_kind, 'info')
    lines = wrap_text(v.message, f, w - c.sc(54), 2) if v.message else []
    h, top = c.sc(MSG_H), c.Y(y0)
    data = getattr(P, 'skin_data', None)
    fill = tuple(bytes.fromhex(data['bubble_bg'][1:])) + (255,) if data else col(tone, 30 if not P.dark else 46)
    paint(img, (x, top), smask(w, h, c.sc(2 if getattr(P,'skin',None)=='pixel_console' else 14)), fill)
    zone = c.sc(MSG_H - (14 if v.countdown else 0))
    ix, iy = x + c.sc(24), top + zone // 2
    paint(img, (ix - c.sc(11), iy - c.sc(11)), smask(c.sc(22), c.sc(22), c.sc(11)), col(tone))
    draw_icon(img, icon, ix, iy, c.sc(14), col((9,27,38) if P.dark else (255,255,255)) if data else (255,255,255,255), 2.0)
    n = max(1, len(lines))
    first = top + (zone - c.sc(17 * n)) / 2
    for i, line in enumerate(lines):
        draw_text(img, (x + c.sc(44), first + c.sc(17 * i + 8.5)), line, f, tuple(bytes.fromhex(data['bubble_ink'][1:])) if data else P.label, 'lm')
    if v.countdown:
        frac, text, kind = v.countdown
        by = top + h - c.sc(13)
        bw = w - c.sc(44) - c.sc(52)
        paint(img, (x + c.sc(44), by), smask(bw, c.sc(4), c.sc(2)), col(P.fill, 56))
        if frac > 0:
            paint(img, (x + c.sc(44), by), smask(max(c.sc(4), int(bw * min(1, frac))), c.sc(4), c.sc(2)),
                  col(kind_color(kind)))
        draw_text(img, (x + w - c.sc(14), by + c.sc(2)), text, font('bold', 11.4 * S), P.secondary, 'rm')
    return y0 + MSG_H + 10


def _rows(c, v, y0):
    """按钮行：每行按 weight 分宽；字符串行当作小标题。返回结束 y。"""
    S, img = c.S, c.img
    x0, total = c.X(16), c.sc(CW - 32)
    y = y0
    for row in v.rows:
        if isinstance(row, str):
            draw_text(img, (x0 + c.sc(4), c.Y(y + 9)), row, font('bold', 10.8 * S), P.tertiary, 'lm')
            y += 20
            continue
        gap = c.sc(GAP)
        wsum = sum(b.weight for b in row)
        usable = total - gap * (len(row) - 1)
        x = x0
        for b in row:
            w = int(usable * b.weight / wsum)
            box = (x, c.Y(y), x + w, c.Y(y) + c.sc(BTN_H))
            draw_button(img, box, b, c.hot == b.id and b.enabled, c.down == b.id and b.enabled, S)
            c.hit(b.id, box, b.enabled, b.tip)
            x += w + gap
        y += BTN_H + GAP
    return y


def _footer(c, v, y0):
    """页脚：细分隔线，左侧是悬停说明或今日专注，右侧是一排图标按钮。"""
    S, img = c.S, c.img
    K.draw_separator(img, c.X(16), c.X(CW - 16), c.Y(y0 + 2), S)
    y = c.Y(y0 + 20)
    f = font('ui', 11 * S)
    room = c.sc(CW - 32 - 28 * len(v.links) - 8)
    draw_text(img, (c.X(18), y), fit_text(v.tip or v.footer, f, room), f, P.secondary, 'lm')
    x = c.X(CW - 16) - c.sc(13)
    for item in reversed(v.links):
        ident, icon, tip = item[:3]
        on = len(item) > 3 and item[3]
        _icon_button(c, ident, icon, tip, x, y, 26, 15, on)
        x -= c.sc(28)
    return y0 + 36


def _pill(c, v, W_, top_y):
    """折叠小条：状态点 + 一句话 + 可选的一个关键按钮 + 展开。"""
    S, img = c.S, c.img
    w, h = c.sc(CW), c.sc(PILL_H)
    img.alpha_composite(K.card(w + 2 * c.mm, h + 2 * c.mm, h // 2, c.mm, P.dark), (0, top_y - c.mm))
    y = top_y + h // 2
    draw_status_dot(img, c.X(24), y, v.status_kind, S, c.pulse)
    f = font('bold', 12.4 * S)
    right = c.mm + w - c.sc(12)
    box = _icon_button(c, 'fold', 'expand', '展开面板', right - c.sc(13), y, 28, 15)
    right = box[0] - c.sc(4)
    if v.pill_btn is not None:
        b = v.pill_btn
        bw = max(c.sc(66), int(text_w(b.label, font('bold', 12.6 * S))) + c.sc(30))
        bh = c.sc(28)
        bb = (right - bw, y - bh // 2, right, y - bh // 2 + bh)
        draw_button(img, bb, b, c.hot == b.id and b.enabled, c.down == b.id and b.enabled, S)
        c.hit(b.id, bb, b.enabled, b.tip)
        right = bb[0] - c.sc(8)
    draw_text(img, (c.X(38), y), fit_text(v.pill_text, f, right - c.X(38)), f, P.label, 'lm')


def _sub_header(c, title):
    """子页面顶栏：返回键 + 居中大标题，和 iOS 导航栏一致。"""
    S, img = c.S, c.img
    y = c.Y(24)
    _icon_button(c, 'back', 'back', '返回', c.X(28), y, 30, 17, on=True)
    draw_text(img, (c.X(CW / 2), y), title, font('bold', 14 * S), P.label, 'mm')


def _fmt_h(seconds):
    m = int(round(seconds / 60))
    return f'{m // 60} 小时 {m % 60} 分' if m >= 60 else f'{m} 分钟'


def _stats_panel(c, v):
    """最近七天的专注柱状图，加上今天、本周、连续天数三个数字。"""
    S, img = c.S, c.img
    st = v.stats
    _sub_header(c, '专注统计')
    x0, w = c.X(16), c.sc(CW - 32)
    cards = (('今天', _fmt_h(st['today_seconds']), P.blue), ('本周', _fmt_h(st['week_seconds']), P.green),
             ('连续', f"{st['streak']} 天", P.orange))
    gap = c.sc(8)
    cw = (w - 2 * gap) // 3
    for i, (label, value, tone) in enumerate(cards):
        bx = x0 + i * (cw + gap)
        K.draw_cell_group(img, bx, c.Y(50), cw, c.sc(58), c.sc(14))
        draw_text(img, (bx + c.sc(12), c.Y(50 + 15)), label, font('bold', 10.6 * S), tone, 'lm')
        vf = font('bold', 12.6 * S)
        draw_text(img, (bx + c.sc(12), c.Y(50 + 38)), fit_text(value, vf, cw - c.sc(18)), vf, P.label, 'lm')
    top, bottom = c.Y(150), c.Y(226)
    series = st['days']
    peak = max([s for _, s, _ in series] + [1800.0])          # 至少按 30 分钟作满格，避免一点点就顶格
    K.draw_cell_group(img, x0, c.Y(124), w, c.sc(138), c.sc(16))
    draw_text(img, (x0 + c.sc(14), c.Y(124 + 15)), '最近七天', font('bold', 10.8 * S), P.secondary, 'lm')
    bw = (w - c.sc(20)) // len(series)
    for i, (day, sec, rounds) in enumerate(series):
        cx = x0 + c.sc(10) + i * bw + bw // 2
        h = max(c.sc(4), int((bottom - top) * sec / peak)) if sec > 0 else c.sc(4)
        today = i == len(series) - 1
        color = col(P.blue) if today else col(P.blue, 110)
        if sec <= 0:
            color = col(P.fill, 56)
        paint(img, (cx - c.sc(8), bottom - h), smask(c.sc(16), h, c.sc(8)), color)
        label = '今' if today else '一二三四五六日'[day.weekday()]
        draw_text(img, (cx, bottom + c.sc(14)), label, font('bold' if today else 'ui', 10.6 * S),
                  P.label if today else P.secondary, 'mm')
        if sec >= 60:
            draw_text(img, (cx, bottom - h - c.sc(8)), f'{int(sec // 60)}', font('num', 10.5 * S, 500), P.secondary, 'mm')
    best = st.get('best')
    note = '本周还没有专注记录，开始第一轮吧。' if st['week_seconds'] < 60 else (
        f"最长的一天是周{'一二三四五六日'[best[0].weekday()]}，专注 {_fmt_h(best[1])}。")
    f = font('ui', 11.2 * S)
    draw_text(img, (x0 + c.sc(4), c.Y(278)), fit_text(note, f, w), f, P.secondary, 'lm')
    draw_text(img, (x0 + c.sc(4), c.Y(297)), '只统计「专注中且未暂停」的时间，数据留在本机。',
              font('ui', 10.4 * S), P.tertiary, 'lm')
    return 314


def _settings_panel(c, v):
    """设置页：inset grouped 列表。开关直接点，选项点一下换下一项。"""
    S, img = c.S, c.img
    _sub_header(c, '设置')
    x0, w = c.X(16), c.sc(CW - 32)
    groups, cur = [], None
    for item in v.srows:
        if item[3] == 'head':
            cur = (item[1], [])
            groups.append(cur)
        elif cur is not None:
            cur[1].append(item)
    y = 52
    row_h = 40
    for title, items in groups:
        draw_text(img, (x0 + c.sc(6), c.Y(y + 8)), title, font('bold', 10.6 * S), P.tertiary, 'lm')
        y += 20
        K.draw_cell_group(img, x0, c.Y(y), w, c.sc(row_h * len(items)), c.sc(14))
        for i, (ident, label, value, kind) in enumerate(items):
            ry = y + i * row_h
            box = (x0, c.Y(ry), x0 + w, c.Y(ry) + c.sc(row_h))
            if c.hot == ident:
                paint(img, box[:2], smask(w, c.sc(row_h), c.sc(14)), col(P.fill, 26))
            if i:
                K.draw_separator(img, x0 + c.sc(14), x0 + w, c.Y(ry), S)
            draw_text(img, (x0 + c.sc(14), c.Y(ry + row_h / 2)), label, font('ui', 12.4 * S), P.label, 'lm')
            if kind == 'switch':
                draw_switch(img, x0 + w - c.sc(14 + 21), c.Y(ry + row_h / 2), bool(value), S, c.hot == ident)
            else:
                draw_icon(img, 'chevron', x0 + w - c.sc(20), c.Y(ry + row_h / 2), c.sc(13), col(P.tertiary), 2.0)
                draw_text(img, (x0 + w - c.sc(32), c.Y(ry + row_h / 2)), str(value), font('ui', 12 * S),
                          P.secondary, 'rm')
            c.hit(ident, box, True, '')
        y += row_h * len(items) + 10
    return y


def _panel_footer(c, y, text):
    f = font('ui', 10.8 * c.S)
    draw_text(c.img, (c.X(22), c.Y(y + 8)), fit_text(text, f, c.sc(CW - 44)), f, P.secondary, 'lm')
    return y + 24


@lru_cache(maxsize=32)
def _texture_image(path):
    with Image.open(path) as im:return im.convert('RGBA')

def _apply_texture(img,skin,box,alpha=255):
    if not skin.get('_folder') or not skin.get('texture'):return
    from pathlib import Path
    x,y,w,h=box
    tex=_texture_image(str(Path(skin['_folder'])/skin['texture']))
    tex=ImageOps.fit(tex,(w,h),method=Image.Resampling.NEAREST if skin['name']=='pixel_console' else Image.Resampling.LANCZOS)
    if alpha<255:tex.putalpha(alpha)
    paint(img,(x,y),smask(w,h,max(2,int(16*w/320))),tex)


def _ocean_glass(v, S, hot, down, pulse, skin):
    """Deep blue editorial layout: hero, timer glass, actions, navigation dock."""
    import math
    from PIL import ImageFilter
    mm, w = int(M*S), int(W*S)
    # Measure the action area so calibration and invitation controls never overlap.
    count = sum(20 if isinstance(row,str) else BTN_H+GAP for row in v.rows)
    height = int((534 + count)*S)
    img = Image.new('RGBA',(w,height),(0,0,0,0))
    body_w, body_h = w-2*mm, height-2*mm
    bg = Image.new('RGBA',(body_w,body_h))
    d = ImageDraw.Draw(bg)
    for y in range(body_h):
        d.line((0,y,body_w,y),fill=col(mix((3,91,120),(3,25,51),y/max(1,body_h-1))))
    glow=Image.new('RGBA',bg.size)
    gd=ImageDraw.Draw(glow)
    gd.ellipse((-90,int(100*S),int(160*S),int(380*S)),fill=(53,207,219,75))
    gd.ellipse((int(140*S),int(220*S),int(360*S),int(480*S)),fill=(165,82,151,65))
    _apply_texture(bg,skin,(0,0,body_w,body_h),80)
    bg.alpha_composite(glow.filter(ImageFilter.GaussianBlur(35*S)))
    paint(img,(mm,mm),smask(body_w,body_h,int(32*S)),bg)
    K.ring_outline(img,(mm,mm),body_w,body_h,int(32*S),(156,235,255,110),max(1,int(S)))
    c=_Ctx(img,S,mm,mm,hot,down,pulse)
    def glass(y,h):
        box=(c.X(12),c.Y(y),c.X(CW-12),c.Y(y+h))
        paint(img,(box[0],box[1]),smask(box[2]-box[0],box[3]-box[1],c.sc(22)),(123,203,228,25))
        K.ring_outline(img,(box[0],box[1]),box[2]-box[0],box[3]-box[1],c.sc(22),(195,244,255,105),max(1,c.sc(1)))
    draw_text(img,(c.X(20),c.Y(24)),'DEEPSEEK / COMPANION',font('bold',11*S),P.secondary,'lm')
    _icon_button(c,'fold','min','收起',c.X(264),c.Y(24))
    _icon_button(c,'close','close','退出',c.X(296),c.Y(24))
    draw_text(img,(c.X(20),c.Y(65)),'深蓝陪伴',font('bold',25*S),P.label,'lm')
    draw_text(img,(c.X(20),c.Y(94)),fit_text(v.status_text,font('ui',11*S),c.sc(130)),font('ui',11*S),P.secondary,'lm')
    box=draw_switch(img,c.X(42),c.Y(132),v.switch_on,S,hot=='sense')
    c.hit('sense',box,True,v.switch_tip)
    draw_text(img,(c.X(20),c.Y(164)),'本地感知',font('ui',11*S),P.secondary,'lm')
    # Character is supplied by the unchanged animation player, never baked into a panel.
    hero=(c.X(136),c.Y(46),c.sc(174))
    glass(220,100)
    draw_text(img,(c.X(28),c.Y(244)),v.phase_text,font('bold',12*S),P.secondary,'lm')
    draw_tabular_left(img,c.X(28),c.Y(280),v.time_text or 'READY',font('num',43*S),P.label)
    draw_ring(img,c.X(265),c.Y(272),c.sc(25),c.sc(3),v.ring,P.blue,S)
    y=_message(c,v,328)
    y=_rows(c,v,y+8)
    y+=6
    glass(y,48)
    nav=[('back','chat','主面板'),('stats','chart','专注统计'),('settings','gear','设置与换肤'),('log','folder','打开记录'),('companion','info','陪伴与成长')]
    for i,(ident,icon,tip) in enumerate(nav):
        _icon_button(c,ident,icon,tip,c.X(42+i*59),c.Y(y+24),36,18,on=ident=='back')
    draw_text(img,(c.X(160),c.Y(y+64)),fit_text(v.tip or v.footer,font('ui',10*S),c.sc(280)),font('ui',10*S),P.secondary,'mm')
    return img,c.hits,hero


def _styled_shell(v,S,hot,down,pulse,skin):
    """Distinct framing and ordering, shared action semantics and hit testing."""
    import math
    name=skin['name']; mm=int(M*S); w=int(W*S)
    count=sum(20 if isinstance(r,str) else BTN_H+GAP for r in v.rows)
    h=int((585+count)*S)
    img=Image.new('RGBA',(w,h),(0,0,0,0));c=_Ctx(img,S,mm,mm,hot,down,pulse)
    pixel=name=='pixel_console';lace=name=='lace_diary';radar=name=='abyss_radar'
    radius=2 if pixel else (18 if lace else 28)
    paint(img,(mm,mm),smask(c.sc(CW),h-2*mm,c.sc(radius)),col(P.card))
    _apply_texture(img,skin,(mm,mm,c.sc(CW),h-2*mm))
    d=ImageDraw.Draw(img)
    if pixel:
        for y in range(mm+4,h-mm,4):d.line((mm+3,y,w-mm-3,y),fill=(35,49,53,255))
        K.ring_outline(img,(mm,mm),c.sc(CW),h-2*mm,c.sc(2),col(P.blue),c.sc(3))
        title='DEEPSEEK / POCKET 01';subtitle='像素掌机'
    elif lace:
        for y in range(35,int(h/S)-30,14):
            for x in (7,313):
                d.ellipse((c.X(x-4),c.Y(y-4),c.X(x+4),c.Y(y+4)),outline=(202,150,166,255),width=max(1,c.sc(1)))
        for y in range(190,int(h/S)-35,24):d.line((c.X(20),c.Y(y),c.X(300),c.Y(y)),fill=(239,218,218,255))
        title='DEEPSEEK / DAILY NOTES';subtitle='蕾丝手帐'
    elif radar:
        for r in (30,58,86,110):
            d.ellipse((c.X(160-r),c.Y(122-r),c.X(160+r),c.Y(122+r)),outline=(27,75,77,255),width=max(1,c.sc(1)))
        d.line((c.X(20),c.Y(122),c.X(300),c.Y(122)),fill=(27,75,77,255))
        title='DEEPSEEK / OBSERVATORY';subtitle='深海观测站'
    else:
        for y in range(90,245,18):d.line((c.X(12),c.Y(y),c.X(308),c.Y(y)),fill=(190,204,217,255))
        for x in range(15,310,26):d.line((c.X(160),c.Y(82),c.X(x),c.Y(242)),fill=(190,204,217,255))
        title='DEEPSEEK / NET SURF';subtitle='海朋克冲浪'
    draw_text(img,(c.X(22),c.Y(24)),title,font('bold',10*S),P.secondary,'lm')
    _icon_button(c,'fold','min','折叠',c.X(267),c.Y(24))
    _icon_button(c,'close','close','退出',c.X(297),c.Y(24))
    draw_text(img,(c.X(22),c.Y(57)),subtitle,font('bold',19*S),P.label,'lm')
    if radar:
        hero=(c.X(89),c.Y(64),c.sc(142))
    elif lace:
        hero=(c.X(157),c.Y(60),c.sc(145))
        draw_text(img,(c.X(25),c.Y(112)),'今天也一起',font('ui',14*S),P.secondary,'lm')
        draw_text(img,(c.X(25),c.Y(141)),'慢慢来。',font('bold',21*S),P.label,'lm')
    elif pixel:
        paint(img,(c.X(22),c.Y(80)),smask(c.sc(276),c.sc(146),c.sc(2)),(12,28,25,255))
        hero=(c.X(89),c.Y(82),c.sc(140))
    else:
        hero=(c.X(88),c.Y(72),c.sc(155))
    # Sense control is a separate rail, not mixed with window buttons.
    draw_text(img,(c.X(23),c.Y(245)),fit_text(v.status_text,font('ui',11*S),c.sc(205)),font('ui',11*S),P.secondary,'lm')
    box=draw_switch(img,c.X(274),c.Y(245),v.switch_on,S,hot=='sense');c.hit('sense',box,True,v.switch_tip)
    if lace:
        y=_message(c,v,270); y=_timer(c,v,y+4); y=_rows(c,v,y+8)
    elif pixel:
        draw_text(img,(c.X(25),c.Y(283)),v.phase_text,font('ui',12*S),P.secondary,'lm')
        draw_tabular_left(img,c.X(25),c.Y(323),v.time_text or '00:00',font('num',36*S),P.label)
        for i in range(12):
            color=P.blue if i < int((v.ring or 0)*12) else mix(P.card,P.secondary,.2)
            paint(img,(c.X(25+i*23),c.Y(352)),smask(c.sc(17),c.sc(8),0),col(color))
        y=_rows(c,v,382);y=_message(c,v,y+8)
    else:
        y=_timer(c,v,270);y=_message(c,v,y+4);y=_rows(c,v,y+8)
    y+=8
    nav=[('back','chat','主面板'),('stats','chart','统计'),('settings','gear','设置与换肤'),('log','folder','日志'),('companion','info','陪伴')]
    K.draw_separator(img,c.X(20),c.X(300),c.Y(y),S)
    for i,(ident,icon,tip) in enumerate(nav):_icon_button(c,ident,icon,tip,c.X(42+i*59),c.Y(y+25),34,17)
    draw_text(img,(c.X(160),c.Y(y+53)),fit_text(v.tip or v.footer,font('ui',10*S),c.sc(280)),font('ui',10*S),P.secondary,'mm')
    return img,c.hits,hero


def render(v, scale=1.0, hot=None, down=None, pulse=0.0, dark=None, skin="classic"):
    """画出整张窗口位图。返回 (RGBA 图, 命中区域列表, 角色框)。

    命中区域为 (id, (x0,y0,x1,y1), enabled, tip)，坐标是位图物理像素；
    角色框是 (x, y, 边长)，由调用方把当前动画帧贴进去。展开状态的卡片高度随内容变化。
    """
    if dark is not None:
        K.use_palette(bool(dark), skin)
    S = round(scale, 2)
    if isinstance(skin,dict) and skin.get('name') in ('pixel_console','lace_diary','abyss_radar','seapunk_grid') and not v.compact and v.panel == 'main':
        return _styled_shell(v,S,hot,down,pulse,skin)
    if isinstance(skin,dict) and skin.get('name') == 'ocean_glass' and not v.compact and v.panel == 'main':
        return _ocean_glass(v,S,hot,down,pulse,skin)
    mm = int(M * S)
    w = int(round((CW + 2 * M) * S))
    top = int(STAGE * S)
    if v.compact:
        img = Image.new('RGBA', canvas_size(True, S), (0, 0, 0, 0))
        img.alpha_composite(_foot_shadow(img.width, img.height, S, P.dark))
        c = _Ctx(img, S, mm, top, hot, down, pulse)
        _pill(c, v, w, top)
        return img, c.hits, pet_rect(S)
    layer = Image.new('RGBA', (w, top + int(720 * S)), (0, 0, 0, 0))
    c = _Ctx(layer, S, mm, top, hot, down, pulse)
    if v.panel == 'stats' and v.stats:
        end = _stats_panel(c, v)
    elif v.panel == 'settings':
        end = _panel_footer(c, _settings_panel(c, v), v.tip or '改动会立即保存。')
    else:
        _header(c, v)
        y = _timer(c, v, 40)
        y = _message(c, v, y)
        y = _rows(c, v, y)
        end = _footer(c, v, y)
    card_h = int((end + 6) * S)
    img = Image.new('RGBA', (w, top + card_h + mm), (0, 0, 0, 0))
    img.alpha_composite(_foot_shadow(w, img.height, S, P.dark))
    img.alpha_composite(K.card(w, card_h + 2 * mm, int((skin.get('radius', CARD_R) if isinstance(skin, dict) and skin.get('name') != 'classic' else CARD_R) * S), mm, P.dark), (0, top - mm))
    if isinstance(skin,dict):_apply_texture(img,skin,(mm,top,w-2*mm,card_h),45)
    img.alpha_composite(layer.crop((0, 0, img.width, img.height)))
    return img, c.hits, pet_rect(S)


def hit_test(hits, x, y):
    for ident, (x0, y0, x1, y1), enabled, tip in reversed(hits):
        if x0 <= x < x1 and y0 <= y < y1:
            return ident, enabled, tip
    return None, False, ''


def demo_view(kind='focus', compact=False):
    """离屏预览用的示例数据，覆盖主要界面状态。"""
    base = View(compact=compact, status_text='摄像头正在出帧', status_kind='live', switch_on=True,
                switch_tip='暂停感知并释放摄像头', footer='今日专注 42:10',
                links=[('stats', 'chart', '专注统计'), ('settings', 'gear', '设置'),
                       ('log', 'folder', '打开记录'), ('pin', 'pin', '置顶', True), ('credit', 'info', '素材与来源')])
    if kind == 'focus':
        base.phase_text, base.time_text, base.sub_text = '专注中', '18:42', '第 2 轮 · 已完成 1 轮'
        base.ring, base.ring_kind, base.ring_icon = .26, 'focus', ''
        base.message, base.message_kind = '读书中，我安静陪着你。', 'info'
        base.pill_text, base.pill_btn = '专注中 18:42', Btn('pause', '暂停', 'secondary')
        base.rows = ['专注', [Btn('pause', '暂停', 'secondary', 'pause', weight=1.2), Btn('stop', '结束', 'ghost', 'stop'),
                              Btn('skip', '跳过', 'ghost', 'skip')],
                     '互动', [Btn('ask', '问我休息', 'secondary', 'chat'), Btn('cup', '邀碰杯', 'secondary', 'cup')]]
    elif kind == 'ask':
        base.status_kind = 'wait'
        base.phase_text, base.time_text, base.sub_text = '专注中', '09:07', '第 1 轮'
        base.ring, base.ring_kind = .64, 'focus'
        base.message, base.message_kind = '想休息吗？轻点一下头再抬起，或点下面的按钮。', 'warn'
        base.countdown = (.6, '3 秒', 'wait')
        base.rows = [[Btn('confirm', '确认休息', 'success', 'check', weight=2), Btn('pause', '暂停', 'secondary', 'pause')]]
    elif kind == 'off':
        base.status_text, base.status_kind, base.switch_on = '摄像头未开启', 'off', False
        base.phase_text, base.time_text, base.sub_text = '待命', '25:00', '点「开始专注」开始一轮'
        base.ring, base.ring_kind, base.ring_icon = 0, 'idle', 'moon'
        base.message = '感知默认关闭，打开右上角开关才会启动摄像头。'
        base.rows = [[Btn('start', '开始专注', 'primary', 'play', weight=2), Btn('ask', '问我休息', 'secondary', 'chat')]]
    elif kind == 'break':
        base.phase_text, base.time_text, base.sub_text = '短休中', '03:12', '离开屏幕活动一下'
        base.ring, base.ring_kind, base.ring_icon = .36, 'break', 'moon'
        base.message, base.message_kind = '休息一下，看看窗外。', 'ok'
        base.rows = [[Btn('pause', '暂停', 'secondary', 'pause', weight=1.2), Btn('stop', '结束', 'ghost', 'stop'),
                      Btn('skip', '跳过', 'ghost', 'skip')]]
    return base


def demo_panels():
    import datetime as dt
    today = dt.date(2026, 12, 6)
    days = [(today - dt.timedelta(days=6 - i), s, 0) for i, s in enumerate((0, 1500, 2700, 900, 0, 3000, 1260))]
    stats = dict(today_seconds=1260, week_seconds=sum(d[1] for d in days), today_rounds=1, streak=2, days=days,
                 best=(days[5][0], 3000))
    v = demo_view('focus')
    v.panel, v.stats = 'stats', stats
    s = demo_view('focus')
    s.panel = 'settings'
    s.srows = [('', '提醒', None, 'head'), ('set_water', '喝水提醒', True, 'switch'),
               ('set_water_minutes', '喝水间隔', '45 分钟', 'choice'),
               ('set_eye', '护眼提醒（20-20-20）', False, 'switch'),
               ('', '番茄钟', None, 'head'), ('set_preset', '时长预设', '经典 25 / 5', 'choice'),
               ('', '窗口', None, 'head'), ('set_pin', '始终置顶', True, 'switch')]
    return v, s


if __name__ == '__main__':
    import sys
    sc = float(sys.argv[1]) if len(sys.argv) > 1 else 1.0
    dark = len(sys.argv) > 2 and sys.argv[2] == 'dark'
    stats_v, set_v = demo_panels()
    jobs = [(k, demo_view(k, comp), 'c' if comp else '') for k in ('focus', 'ask', 'off', 'break') for comp in (False, True)]
    jobs += [('stats', stats_v, ''), ('settings', set_v, '')]
    for kind, view, suffix in jobs:
        im, hits, _ = render(view, sc, hot='pause', dark=dark)
        bg = Image.new('RGBA', im.size, (60, 66, 84, 255) if dark else (168, 190, 214, 255))
        bg.alpha_composite(im)
        bg.convert('RGB').save(f'logs/_preview_{kind}{suffix}.png')
        print(kind, suffix, im.size, len(hits), 'hits')

