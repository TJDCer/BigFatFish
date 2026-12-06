"""苹果系统风格的绘制基础件：系统色、字体、连续圆角、图标和控件。纯 PIL，不依赖 Tk。

配色取自 iOS / macOS 的系统色，有浅色和深色两套。数字用 Segoe UI Variable（可变字重），
中文用微软雅黑。这里所有尺寸都是物理像素，缩放由调用方负责。
"""
import math
import os
from functools import lru_cache
from types import SimpleNamespace

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

LIGHT = dict(
    dark=False,
    label=(28, 28, 30), secondary=(96, 96, 104), tertiary=(142, 142, 150),
    blue=(0, 122, 255), green=(52, 199, 89), orange=(255, 149, 0), red=(255, 59, 48),
    indigo=(88, 86, 214), gray=(142, 142, 147),
    fill=(118, 118, 128), fill_alpha=(30, 48, 70),       # 灰色填充的常态、悬停、按下
    track=(120, 120, 128, 44), sep=(60, 60, 67, 44),
    card=(247, 247, 250), card_a=232, cell=(255, 255, 255, 238),
    rim=(0, 0, 0, 34), hi=(255, 255, 255, 230), shadow=(20, 24, 40),
)
DARK = dict(
    dark=True,
    label=(245, 245, 247), secondary=(176, 176, 184), tertiary=(122, 122, 130),
    blue=(10, 132, 255), green=(48, 209, 88), orange=(255, 159, 10), red=(255, 69, 58),
    indigo=(94, 92, 230), gray=(152, 152, 157),
    fill=(150, 150, 162), fill_alpha=(46, 66, 90),
    track=(150, 150, 162, 70), sep=(150, 150, 160, 70),
    card=(36, 36, 40), card_a=234, cell=(120, 120, 134, 62),
    rim=(255, 255, 255, 46), hi=(255, 255, 255, 40), shadow=(0, 0, 0),
)
P = SimpleNamespace(**LIGHT)


def use_palette(dark, skin="classic"):
    P.__dict__.update(DARK if dark else LIGHT)
    P.skin = skin
    if isinstance(skin, dict) and skin.get('name') != 'classic':
        def rgb(key): return tuple(bytes.fromhex(skin[key][1:]))
        P.__dict__.update(label=rgb('ink'), secondary=rgb('subink'), tertiary=rgb('subink'),
                          card=rgb('card'), blue=rgb('accent'), fill=rgb('mat'))
        P.skin = skin['name']
        P.skin_data = skin
        P.dark = sum(rgb('card')) < 300
        P.green = (104,225,189) if P.dark else (0,103,82)
        P.orange = (255,199,105) if P.dark else (150,76,0)
        P.red = (255,150,156) if P.dark else (170,36,55)
        P.cell = (*rgb('card'),255)
        P.fill = rgb('subink')
    else:
        P.skin = 'classic'
        P.skin_data = None


def kind_color(kind):
    return {'focus': P.blue, 'break': P.green, 'paused': P.orange, 'idle': P.gray, 'live': P.green,
            'wait': P.orange, 'off': P.gray, 'warn': P.red, 'info': P.blue, 'ok': P.green}.get(kind, P.gray)


def col(c, a=255):
    return (c[0], c[1], c[2], a)


def mix(c, d, t):
    return tuple(int(c[i] + (d[i] - c[i]) * t) for i in range(3))


# ───────────────────────── 字体 ─────────────────────────
_CJK = {'ui': ['msyh.ttc', 'simhei.ttf'], 'bold': ['msyhbd.ttc', 'msyh.ttc'], 'light': ['msyhl.ttc', 'msyh.ttc']}


@lru_cache(maxsize=None)
def _system_font(kind, px, wght=300):
    """kind: ui bold light 用于中文；num 是 Segoe UI Variable，wght 取 300 到 700。"""
    folder = os.path.join(os.environ.get('WINDIR', 'C:/Windows'), 'Fonts')
    px = max(8.0, float(px))
    if kind == 'num':
        try:
            f = ImageFont.truetype(os.path.join(folder, 'SegUIVar.ttf'), px)
            f.set_variation_by_axes([wght, min(36, max(5, px))])
            return f
        except (OSError, AttributeError, ValueError):
            for name in ('segoeuil.ttf', 'segoeui.ttf'):
                try:
                    return ImageFont.truetype(os.path.join(folder, name), px)
                except OSError:
                    continue
    for name in _CJK.get(kind, _CJK['ui']):
        try:
            return ImageFont.truetype(os.path.join(folder, name), px)
        except OSError:
            continue
    return ImageFont.load_default(px)

@lru_cache(maxsize=256)
def _skin_font(path,px):
    from io import BytesIO
    from pathlib import Path
    return ImageFont.truetype(BytesIO(Path(path).read_bytes()),px)


def font(kind, px, wght=300):
    data=getattr(P,'skin_data',None)
    if data and data.get('_font_path'):
        if data['name'] not in ('pixel_console','lace_diary') and kind != 'num' and px < 18:
            return _system_font(kind,max(12,px),wght)
        size=max(14 if data['name']=='lace_diary' else 12,int(round(px)))
        if data['name']=='pixel_console':
            size=12*max(1,round(size/12))
        return _skin_font(data['_font_path'],size)
    return _system_font(kind,px,wght)


# ───────────────────────── 连续圆角（squircle）遮罩 ─────────────────────────
def _squircle_poly(w, h, r, k):
    """苹果式连续圆角：角部用超椭圆代替圆弧，过渡更柔和。胶囊（半径达到半高）退回正圆。"""
    W, H = w * k, h * k
    capsule = r * 2 >= min(w, h) - 1
    n = 2.0 if capsule else 3.6
    e = min(r * (1.0 if capsule else 1.16) * k, W / 2, H / 2)
    pts = []
    for cx, cy, sx, sy, rev in ((e, e, -1, -1, 0), (W - e, e, 1, -1, 1),
                                (W - e, H - e, 1, 1, 0), (e, H - e, -1, 1, 1)):
        for i in range(0, 21):
            t = (math.pi / 2) * (i / 20)
            t = math.pi / 2 - t if rev else t
            c, s = abs(math.cos(t)) ** (2 / n), abs(math.sin(t)) ** (2 / n)
            pts.append((cx + sx * e * c, cy + sy * e * s))
    return pts


@lru_cache(maxsize=256)
def smask(w, h, r):
    """抗锯齿连续圆角遮罩（4 倍超采样）。w、h、r 都是物理像素。"""
    w, h = max(1, int(w)), max(1, int(h))
    k = 4
    m = Image.new('L', (w * k, h * k), 0)
    ImageDraw.Draw(m).polygon(_squircle_poly(w, h, max(0, r), k), fill=255)
    return m.resize((w, h), Image.Resampling.BOX)


def paint(img, xy, mask, fill):
    """用 mask 把 fill（RGBA 元组，或同尺寸 RGBA 图）合成到 img。"""
    w, h = mask.size
    if isinstance(fill, Image.Image):
        layer = fill.copy()
        alpha = ImageChops.multiply(layer.getchannel('A'), mask)
    else:
        layer = Image.new('RGBA', (w, h), tuple(fill[:3]) + (255,))
        a = fill[3] if len(fill) > 3 else 255
        alpha = mask if a >= 255 else mask.point(lambda v, f=a: v * f // 255)
    layer.putalpha(alpha)
    img.alpha_composite(layer, (int(xy[0]), int(xy[1])))


def ring_outline(img, xy, w, h, r, color, width=1):
    """贴着遮罩边缘的细描边，用来做发丝线边框。"""
    layer = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    inner = smask(max(1, w - 2 * width), max(1, h - 2 * width), max(0, r - width))
    outer = smask(w, h, r)
    hole = Image.new('L', (w, h), 0)
    hole.paste(inner, (width, width))
    edge = ImageChops.subtract(outer, hole)
    layer.paste(Image.new('RGBA', (w, h), tuple(color[:3]) + (255,)), (0, 0), edge.point(
        lambda v, a=(color[3] if len(color) > 3 else 255): v * a // 255))
    img.alpha_composite(layer, (int(xy[0]), int(xy[1])))


# ───────────────────────── 文字 ─────────────────────────
def draw_text(img, xy, text, f, fill, anchor='la'):
    ImageDraw.Draw(img).text(xy, text, font=f, fill=col(fill) if len(fill) == 3 else fill, anchor=anchor)


def text_w(text, f):
    return ImageDraw.Draw(Image.new('L', (1, 1))).textlength(text, font=f)


def fit_text(text, f, max_w):
    """单行截断，超宽时以省略号结尾。"""
    if text_w(text, f) <= max_w:
        return text
    while text and text_w(text + '…', f) > max_w:
        text = text[:-1]
    return text + '…'


def wrap_text(text, f, max_w, lines):
    """按像素宽度折行（中文逐字），超出行数时末行加省略号。"""
    out, cur = [], ''
    for ch in text:
        if ch == '\n':
            out.append(cur)
            cur = ''
            continue
        if text_w(cur + ch, f) > max_w and cur:
            out.append(cur)
            cur = ch.lstrip()
        else:
            cur += ch
    if cur:
        out.append(cur)
    if len(out) > lines:
        out = out[:lines]
        out[-1] = fit_text(out[-1] + '…', f, max_w)
    return out


def draw_tabular(img, cx, cy, text, f, fill):
    """等宽数字：每个数字占同样宽度，倒计时变化时整组不左右抖动。以 (cx, cy) 为中心。"""
    cell = max(text_w(d, f) for d in '0123456789')
    widths = [cell if ch.isdigit() else text_w(ch, f) for ch in text]
    x = cx - sum(widths) / 2
    d = ImageDraw.Draw(img)
    for ch, wd in zip(text, widths):
        d.text((x + wd / 2, cy), ch, font=f, fill=col(fill) if len(fill) == 3 else fill, anchor='mm')
        x += wd

# ───────────────────────── 图标：SF Symbols 风格，圆头细线 ─────────────────────────
class _Pen:
    """在 4 倍画布上画圆头线条的小工具，坐标是 24x24 网格。"""

    def __init__(self, s, weight):
        self.k = 4
        self.big = Image.new('L', (s * self.k, s * self.k), 0)
        self.d = ImageDraw.Draw(self.big)
        self.u = s * self.k / 24.0
        self.w = max(2, int(weight * self.u))

    def p(self, x, y):
        return (x * self.u, y * self.u)

    def dot(self, x, y, r=None):
        r = (r * self.u) if r else self.w / 2
        cx, cy = self.p(x, y)
        self.d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)

    def line(self, *pts):
        self.d.line([self.p(*q) for q in pts], fill=255, width=self.w, joint='curve')
        self.dot(*pts[0])
        self.dot(*pts[-1])

    def arc(self, box, a0, a1):
        self.d.arc([*self.p(box[0], box[1]), *self.p(box[2], box[3])], a0, a1, fill=255, width=self.w)
        for a in (a0, a1):
            cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
            rx, ry = (box[2] - box[0]) / 2, (box[3] - box[1]) / 2
            self.dot(cx + rx * math.cos(math.radians(a)), cy + ry * math.sin(math.radians(a)))

    def ring(self, box):
        self.d.ellipse([*self.p(box[0], box[1]), *self.p(box[2], box[3])], outline=255, width=self.w)

    def disc(self, box):
        self.d.ellipse([*self.p(box[0], box[1]), *self.p(box[2], box[3])], fill=255)

    def box(self, box, r, fill=True):
        self.d.rounded_rectangle([*self.p(box[0], box[1]), *self.p(box[2], box[3])], radius=r * self.u,
                                 fill=255 if fill else None, outline=None if fill else 255, width=self.w)

    def solid(self, pts):
        """圆角实心多边形：填充再沿边画圆头线，顶点自然变圆。"""
        q = [self.p(*t) for t in pts]
        self.d.polygon(q, fill=255)
        self.d.line(q + [q[0]], fill=255, width=self.w, joint='curve')
        for t in pts:
            self.dot(*t)

def draw_icon(img, name, cx, cy, size, color, weight=1.8):
    """在 (cx, cy) 居中绘制图标。实心图标（播放、暂停等）用 solid，其余是圆头细线。"""
    s = max(8, int(size))
    p = _Pen(s, weight)
    if name == 'play':
        p.solid([(8.2, 5.6), (18.6, 12), (8.2, 18.4)])
    elif name == 'pause':
        p.box((6.6, 5.2, 10.4, 18.8), 1.4)
        p.box((13.6, 5.2, 17.4, 18.8), 1.4)
    elif name == 'stop':
        p.box((6.2, 6.2, 17.8, 17.8), 2.6)
    elif name == 'skip':
        p.solid([(5.2, 6), (13.4, 12), (5.2, 18)])
        p.box((15.4, 5.6, 18.8, 18.4), 1.4)
    elif name == 'check':
        p.line((5.5, 12.8), (10, 17.2), (18.6, 7))
    elif name == 'close':
        p.line((6.5, 6.5), (17.5, 17.5))
        p.line((17.5, 6.5), (6.5, 17.5))
    elif name == 'min':
        p.line((6, 12), (18, 12))
    elif name == 'expand':
        p.line((6.5, 9.5), (12, 15), (17.5, 9.5))
    elif name == 'chevron':
        p.line((9.5, 6), (15.5, 12), (9.5, 18))
    elif name == 'back':
        p.line((14.5, 5.5), (8, 12), (14.5, 18.5))
    elif name == 'eye':
        p.arc((2.5, 6, 21.5, 18), 200, 340)
        p.arc((2.5, 6, 21.5, 18), 20, 160)
        p.ring((9, 9, 15, 15))
    elif name == 'cup':
        p.box((5, 7, 16, 19), 3, fill=False)
        p.arc((12, 9.4, 20, 16.6), 270, 90)
        p.line((8, 3.6), (8, 5)); p.line((12, 3.6), (12, 5))
    elif name == 'chat':
        p.box((3.5, 5, 20.5, 16.6), 4.6, fill=False)
        p.line((8.4, 16.6), (8.4, 20.2), (12.4, 16.6))
    elif name == 'cal':
        p.ring((4, 4, 20, 20))
        p.disc((9.8, 9.8, 14.2, 14.2))
    elif name == 'folder':
        p.box((3.5, 9, 20.5, 19.4), 2.8, fill=False)
        p.line((3.5, 11), (3.5, 7.6), (8.6, 7.6), (10.8, 9))
    elif name == 'info':
        p.ring((3.8, 3.8, 20.2, 20.2))
        p.dot(12, 8, 1.1)
        p.line((12, 11), (12, 16.2))
    elif name == 'sparkle':
        p.solid([(12, 3.5), (14.2, 9.8), (20.5, 12), (14.2, 14.2), (12, 20.5), (9.8, 14.2), (3.5, 12), (9.8, 9.8)])
    elif name == 'pin':
        p.solid([(9, 3.6), (15, 3.6), (14.2, 10), (17.2, 13.2), (6.8, 13.2), (9.8, 10)])
        p.line((12, 13.4), (12, 20.4))
    elif name == 'chart':
        for x0, top in ((4.4, 13), (10.2, 5.4), (16, 9.4)):
            p.box((x0, top, x0 + 3.6, 19.6), 1.5)
    elif name == 'gear':
        p.line((4, 8), (20, 8))
        p.line((4, 16), (20, 16))
        p.disc((6.4, 5.4, 11.6, 10.6))
        p.disc((12.4, 13.4, 17.6, 18.6))
    elif name == 'moon':
        p.disc((4.2, 4.2, 19.8, 19.8))
        p.d.ellipse([*p.p(9.4, 1.6), *p.p(26, 18.2)], fill=0)
    elif name == 'bolt':
        p.solid([(13.4, 3.4), (6, 13.4), (11.6, 13.4), (10.4, 20.6), (18, 10.4), (12.4, 10.4)])
    elif name == 'drop':
        p.solid([(12, 3.8), (17.6, 11.6), (17.6, 14.6), (12, 20.2), (6.4, 14.6), (6.4, 11.6)])
        p.disc((6.6, 10.6, 17.4, 21.4))
    elif name == 'bell':
        p.solid([(6.6, 17), (7.8, 14.8), (7.8, 10.4), (12, 5.4), (16.2, 10.4), (16.2, 14.8), (17.4, 17)])
        p.line((10.2, 19.6), (13.8, 19.6))
    small = p.big.resize((s, s), Image.Resampling.LANCZOS)
    a = color[3] if len(color) > 3 else 255
    layer = Image.new('RGBA', (s, s), tuple(color[:3]) + (255,))
    layer.putalpha(small.point(lambda v: v * a // 255))
    img.alpha_composite(layer, (int(round(cx - s / 2)), int(round(cy - s / 2))))
# ───────────────────────── 材质卡片 ─────────────────────────
@lru_cache(maxsize=24)
def _card_cached(w, h, r, m, dark, skin):
    """卡片底图：双层投影（近处紧、远处散）+ 半透明材质 + 内侧高光线 + 发丝边框。"""
    img = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    cw, ch = w - 2 * m, h - 2 * m
    body = smask(cw, ch, r)
    for dy, blur, a in ((m * .10, m * .16, 70), (m * .42, m * .50, 62)):
        sh = Image.new('L', (w, h), 0)
        sh.paste(body, (m, m + int(dy)))
        sh = sh.filter(ImageFilter.GaussianBlur(max(1, blur))).point(lambda v, a=a: v * a // 255)
        layer = Image.new('RGBA', (w, h), col(P.shadow))
        layer.putalpha(sh)
        img.alpha_composite(layer)
    # 材质主体：上缘略亮，向下渐暗，整体 90% 左右不透明
    grad = Image.new('RGBA', (cw, ch))
    gd = ImageDraw.Draw(grad)
    top, bot = P.card, mix(P.card, (0, 0, 0) if dark else (232, 234, 240), .35 if dark else .55)
    for y in range(ch):
        t = y / max(1, ch - 1)
        gd.line([(0, y), (cw, y)], fill=col(mix(top, bot, t * .8), P.card_a - int(8 * t)))
    data = getattr(P, 'skin_data', None)
    if data and data.get('_folder'):
        from pathlib import Path
        from PIL import ImageOps
        with Image.open(Path(data['_folder']) / data['assets']['panel']) as texture:
            grad = ImageOps.fit(texture.convert('RGBA'), (cw, ch), method=Image.Resampling.LANCZOS)
    paint(img, (m, m), body, grad)
    # 内侧顶部高光线，玻璃边缘的反光
    hi = Image.new('RGBA', (cw, ch), (0, 0, 0, 0))
    hs = Image.new('L', (cw, ch), 0)
    hs.paste(smask(cw, ch, r), (0, 0))
    hs = ImageChops.subtract(hs, Image.new('L', (cw, ch), 0).copy())
    shifted = Image.new('L', (cw, ch), 0)
    shifted.paste(smask(cw, ch, r), (0, max(1, int(m * .08))))
    line = ImageChops.subtract(hs, shifted)
    hi.paste(Image.new('RGBA', (cw, ch), (255, 255, 255, 255)), (0, 0), line.point(lambda v: v * P.hi[3] // 255))
    img.alpha_composite(hi, (m, m))
    ring_outline(img, (m, m), cw, ch, r, P.rim, 1)
    return img


def card(w, h, r, m, dark=False):
    return _card_cached(int(w), int(h), int(r), int(m), bool(dark), (getattr(P, 'skin', 'classic'), repr(getattr(P, 'skin_data', None)))).copy()


def soft_shadow(w, h, box_ellipse, blur, alpha):
    """椭圆形软阴影，用于角色脚下。"""
    m = Image.new('L', (w, h), 0)
    ImageDraw.Draw(m).ellipse(box_ellipse, fill=255)
    m = m.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: v * alpha // 255)
    layer = Image.new('RGBA', (w, h), col(P.shadow))
    layer.putalpha(m)
    return layer


# ───────────────────────── 控件 ─────────────────────────
GRAY_STYLE = ('secondary', 'gray')
FILLED = {'primary': 'blue', 'success': 'green', 'accent': 'indigo', 'danger': 'red'}


def draw_button(img, box, b, hot, down, S):
    """按钮三层：filled（实心）、gray（灰底蓝字）、plain（只有文字）。悬停提亮，按下压暗并轻微缩小。"""
    x0, y0, x1, y1 = [int(v) for v in box]
    if down and b.enabled:                              # 按下：向内收 1.5%，模拟按压
        dx, dy = int((x1 - x0) * .015), int((y1 - y0) * .04)
        x0, x1, y0, y1 = x0 + dx, x1 - dx, y0 + dy, y1 - dy
    w, h = x1 - x0, y1 - y0
    en = b.enabled
    pixel = getattr(P,'skin',None)=='pixel_console'
    radius = max(1,int(2*S)) if pixel else h//2
    style = b.style
    if style in FILLED:
        base = getattr(P, FILLED[style])
        c = base
        if not en:
            c = mix(base, (255, 255, 255) if not P.dark else (60, 60, 66), .62)
        elif down:
            c = mix(base, (0, 0, 0), .16)
        elif hot:
            c = mix(base, (255, 255, 255), .10)
        paint(img, (x0, y0), smask(w, h, radius), col(c))
        if getattr(P,'skin_data',None):
            from skin_manager import contrast
            bg='#'+''.join(f'{x:02x}' for x in c)
            fg=ic=col((9,27,38) if contrast('#091B26',bg)>contrast('#FFFFFF',bg) else (255,255,255))
        else:
            fg, ic = (255, 255, 255, 255 if en else 190), (255, 255, 255, 255 if en else 190)
    elif style == 'ghost':
        if hot and en:
            paint(img, (x0, y0), smask(w, h, radius), col(P.fill, 40 if not down else 64))
        fg = ic = col(P.secondary if en else P.tertiary)
        if hot and en:
            fg = ic = col(P.label)
    else:                                               # secondary：灰底
        a = 34 if not (hot and en) else 52
        if down and en:
            a = 76
        if not en:
            a = 18
        paint(img, (x0, y0), smask(w, h, radius), col(P.fill, a))
        fg = col(P.blue if en else P.tertiary)
        ic = fg
    if pixel:
        ring_outline(img,(x0,y0),w,h,radius,col(P.secondary),max(1,int(S)))
    f = font('bold', 12.6 * S)
    isz = int(15 * S)
    label = fit_text(b.label, f, w - int(16 * S) - (isz + int(5 * S) if b.icon else 0))
    tw = text_w(label, f) if label else 0
    gap = int(5 * S) if (b.icon and label) else 0
    total = (isz if b.icon else 0) + gap + tw
    cx, cy = x0 + (w - total) / 2, y0 + h / 2
    if b.icon:
        draw_icon(img, 'check' if b.done else b.icon, cx + isz / 2, cy, isz, ic)
        cx += isz + gap
    if label:
        draw_text(img, (cx, cy + 0.5 * S), label, f, fg, 'lm')


def draw_switch(img, cx, cy, on, S, hot=False):
    """iOS 开关：40x24，白色旋钮带投影，开为绿色，关为灰色。"""
    w, h = int(42 * S), int(25 * S)
    x0, y0 = int(cx - w / 2), int(cy - h / 2)
    track = P.green if on else mix(P.fill, (255, 255, 255) if not P.dark else (70, 70, 78), .38 if not P.dark else .1)
    if hot:
        track = mix(track, (0, 0, 0), .04)
    paint(img, (x0, y0), smask(w, h, max(1,int(S)) if getattr(P,'skin',None)=='pixel_console' else h//2), col(track))
    inset = max(2, int(2 * S))
    knob = h - 2 * inset
    kx = x0 + (w - knob - inset if on else inset)
    ky = y0 + inset
    pad = int(5 * S)
    sh = Image.new('L', (knob + 2 * pad, knob + 2 * pad), 0)
    sh.paste(smask(knob, knob, max(1,int(S)) if getattr(P,'skin',None)=='pixel_console' else knob//2), (pad, pad + int(1.5 * S)))
    layer = Image.new('RGBA', sh.size, col(P.shadow))
    layer.putalpha(sh.filter(ImageFilter.GaussianBlur(1.6 * S)).point(lambda v: v * 95 // 255))
    img.alpha_composite(layer, (kx - pad, ky - pad))
    paint(img, (kx, ky), smask(knob, knob, max(1,int(S)) if getattr(P,'skin',None)=='pixel_console' else knob//2), (255, 255, 255, 255))
    return (x0, y0, x0 + w, y0 + h)


def draw_ring(img, cx, cy, radius, thick, frac, color, S):
    """圆环进度：细线、圆头，起点在正上方顺时针。"""
    k = 4
    size = int((radius + thick) * 2 + 6)
    big = Image.new('RGBA', (size * k, size * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    c = size * k / 2
    r = radius * k
    box = [c - r, c - r, c + r, c + r]
    d.ellipse(box, outline=P.track, width=int(thick * k))
    if frac is not None and frac > 0.002:
        frac = min(1.0, frac)
        d.arc(box, -90, -90 + 360 * frac, fill=col(color), width=int(thick * k))
        for ang in ([-90] if frac < 0.999 else []) + ([-90 + 360 * frac] if frac < 0.999 else []):
            a = math.radians(ang)
            ex, ey = c + r * math.cos(a), c + r * math.sin(a)
            rr = thick * k / 2
            d.ellipse([ex - rr, ey - rr, ex + rr, ey + rr], fill=col(color))
    small = big.resize((size, size), Image.Resampling.LANCZOS)
    img.alpha_composite(small, (int(cx - size / 2), int(cy - size / 2)))


def draw_status_dot(img, cx, cy, kind, S, pulse=0.0):
    c = kind_color(kind)
    r = int(4 * S)
    if kind in ('live', 'wait', 'warn') and pulse > 0:
        gr = int(r + 5 * S * pulse)
        halo = Image.new('RGBA', (gr * 2 + 2, gr * 2 + 2), (0, 0, 0, 0))
        ImageDraw.Draw(halo).ellipse([1, 1, gr * 2, gr * 2], fill=col(c, int(64 * (1 - pulse))))
        img.alpha_composite(halo, (int(cx - gr - 1), int(cy - gr - 1)))
    paint(img, (cx - r, cy - r), smask(r * 2, r * 2, r), col(c))


def draw_hover_disc(img, box, S, alpha=40):
    """图标按钮悬停时的圆形底色。"""
    w, h = int(box[2] - box[0]), int(box[3] - box[1])
    paint(img, box[:2], smask(w, h, min(w, h) // 2), col(P.fill, alpha))


def draw_cell_group(img, x, y, w, h, r):
    """inset grouped 容器：整块圆角白底，行与行之间由调用方画分隔线。"""
    paint(img, (x, y), smask(w, h, r), P.cell)
    if not P.dark:
        ring_outline(img, (x, y), w, h, r, (0, 0, 0, 14), 1)


def draw_separator(img, x0, x1, y, S):
    ImageDraw.Draw(img).line([(x0, y), (x1, y)], fill=P.sep, width=1)

