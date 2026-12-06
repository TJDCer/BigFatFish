"""生成《大肥鱼》项目介绍 PPT。运行：python make_ppt.py
文字全部手写，数字来自项目本身。图片由 glass_ui 离线渲染，不含任何摄像头画面。
"""
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

HERE = Path(__file__).resolve().parent
IMG = HERE / 'logs' / '_ppt'
OUT = HERE / '大肥鱼项目介绍.pptx'

INK = RGBColor(0x1D, 0x1D, 0x1F)
GRAY = RGBColor(0x6E, 0x6E, 0x73)
LIGHT = RGBColor(0xF5, 0xF5, 0xF7)
BLUE = RGBColor(0x00, 0x7A, 0xFF)
GREEN = RGBColor(0x34, 0xC7, 0x59)
ORANGE = RGBColor(0xFF, 0x95, 0x00)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
FONT = 'Microsoft YaHei UI'

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
BLANK = prs.slide_layouts[6]


def box(slide, x, y, w, h, fill=None, line=None, radius=None, shape=None):
    kind = shape or (MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE)
    s = slide.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
    if radius and kind == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = min(0.5, radius / min(w, h))
    if fill is None:
        s.fill.background()
    else:
        s.fill.solid()
        s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(0.75)
    s.shadow.inherit = False
    return s


def text(slide, x, y, w, h, content, size=18, color=INK, bold=False, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, spacing=1.25):
    """content 是字符串，或字符串列表（每项一段）。"""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    items = content if isinstance(content, list) else [content]
    for i, item in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = spacing
        if i:
            p.space_before = Pt(size * 0.45)
        r = p.add_run()
        r.text = item
        r.font.size = Pt(size)
        r.font.bold = bold
        r.font.color.rgb = color
        r.font.name = FONT
    return tb


def title(slide, head, sub=None):
    text(slide, 0.8, 0.55, 11.7, 0.8, head, size=32, bold=True)
    if sub:
        text(slide, 0.8, 1.3, 11.7, 0.5, sub, size=16, color=GRAY)


def picture(slide, name, x, y, h):
    pic = slide.shapes.add_picture(str(IMG / name), Inches(x), Inches(y), height=Inches(h))
    return pic


def page_no(slide, n):
    text(slide, 12.2, 7.0, 0.8, 0.3, str(n), size=11, color=GRAY, align=PP_ALIGN.RIGHT)


def new(n, bg=WHITE):
    s = prs.slides.add_slide(BLANK)
    s.background.fill.solid()
    s.background.fill.fore_color.rgb = bg
    if n:
        page_no(s, n)
    return s


def card(slide, x, y, w, h, head, body, accent=BLUE):
    box(slide, x, y, w, h, fill=LIGHT, radius=0.18)
    box(slide, x + 0.3, y + 0.32, 0.09, 0.34, fill=accent, radius=0.04)
    text(slide, x + 0.52, y + 0.28, w - 0.8, 0.5, head, size=19, bold=True)
    text(slide, x + 0.3, y + 0.95, w - 0.6, h - 1.1, body, size=15, color=GRAY, spacing=1.35)


# ───────── 1 封面 ─────────
s = new(0, LIGHT)
text(s, 0.9, 2.2, 6.4, 1.2, '大肥鱼', size=60, bold=True)
text(s, 0.9, 3.5, 6.4, 1.2, ['一只趴在桌面上的番茄钟，', '摄像头开着的时候，它还能看出你累没累。'], size=22, color=GRAY, spacing=1.4)
text(s, 0.9, 5.9, 6.4, 0.4, 'Python · Tkinter · MediaPipe · YOLO', size=14, color=GRAY)
picture(s, 'focus.png', 8.1, 0.55, 6.3)

# ───────── 2 起因 ─────────
s = new(2)
title(s, '为什么做这个')
text(s, 0.8, 1.8, 6.2, 4.6, [
    '番茄钟很多，我自己用不下去。',
    '手机上的会被消息打断，网页上的看不见，托盘里的一个小图标，倒数到零才响一下。',
    '我想要一个一直在桌面上的东西。不用管它的时候安静待着，该休息的时候会开口。',
    '于是有了这只鱼。计时只是它的基本功，剩下的是让它「看得见你」。',
], size=19, spacing=1.45)
card(s, 7.7, 1.8, 4.8, 1.5, '不开摄像头也能用', '只当番茄钟、提醒喝水、统计专注时长。', GREEN)
card(s, 7.7, 3.5, 4.8, 1.5, '开了摄像头', '点头确认休息，递一只杯子过去碰杯。', BLUE)
card(s, 7.7, 5.2, 4.8, 1.5, '画面不离开这台电脑', '不上传，不保存，日志里只有事件和时长。', ORANGE)

# ───────── 3 它能做什么 ─────────
s = new(3)
title(s, '它能做什么', '一共五件事，前两件不需要摄像头。')
rows = [
    ('番茄钟', '25 分钟专注、5 分钟短休，每四轮一次长休。另有 15/3、45/10、50/10 三档预设。'),
    ('提醒', '每 45 分钟喝水，每 20 分钟看一次远处。专注中人不见了 45 秒，或闭眼 20 秒，它会提醒一次。'),
    ('统计', '今天、这周、连续几天，加最近七天的柱状图。一天满 1 分钟才算一天。'),
    ('点头休息', '它问「想休息吗」，你 5 秒内点一下头。没点就当没听见，不会自己做主。'),
    ('碰杯', '拿一只杯子、瓶子或高脚杯慢慢靠近镜头，它就举杯。'),
]
y = 2.0
for i, (a, b) in enumerate(rows):
    box(s, 0.8, y, 11.7, 0.88, fill=LIGHT, radius=0.16)
    text(s, 1.15, y + 0.2, 2.2, 0.5, a, size=19, bold=True, color=BLUE if i < 3 else GREEN)
    text(s, 3.3, y + 0.19, 9.0, 0.6, b, size=16, color=INK, anchor=MSO_ANCHOR.TOP)
    y += 1.0

# ───────── 4 界面 ─────────
s = new(4)
title(s, '界面照着苹果的样子做', '圆角卡片、系统色、灰底胶囊按钮、iOS 开关。浅色深色跟着 Windows 走。')
picture(s, 'focus.png', 0.8, 1.9, 4.9)
picture(s, 'focus_dark.png', 4.65, 1.9, 4.9)
picture(s, 'compact.png', 8.7, 2.0, 2.2)
text(s, 8.7, 4.45, 4.0, 2.2, [
    '左上角红点退出，黄点收成一条胶囊。',
    '数字用等宽字体，每秒变化时不会左右抖。',
    '按钮点不了的时候，鼠标放上去会说为什么。',
], size=15, color=GRAY, spacing=1.4)

# ───────── 5 窗口怎么做的 ─────────
s = new(5)
title(s, '一个没有边框的透明窗口')
text(s, 0.8, 1.7, 6.3, 5.2, [
    'Tk 做不出带阴影的半透明窗口，所以绕开了。',
    '界面每次用 PIL 整张画出来，带透明通道，再交给 Windows 的 UpdateLayeredWindow 显示。Tk 只负责收鼠标和键盘。',
    '点哪个按钮，由程序自己算：画图时顺手记下每个按钮的矩形，点击时对一下坐标。',
    '屏幕缩放 125% 的笔记本上，文字和线条也是清楚的。圆角用 4 倍放大再缩小，边缘不会有锯齿。',
    '一帧渲染大约 11 毫秒。界面没变的时候不重画。',
], size=17, spacing=1.45)
picture(s, 'settings.png', 7.7, 1.55, 5.3)

# ───────── 6 摄像头怎么看 ─────────
s = new(6)
title(s, '它是怎么看到你的', '后端是一个独立进程，前端和它只通过一行一条 JSON 说话。')
card(s, 0.8, 2.0, 3.7, 2.45, '看脸', 'MediaPipe 找出脸部关键点，算眼睛睁闭和头抬低的程度。一帧约 10 毫秒。', BLUE)
card(s, 4.8, 2.0, 3.7, 2.45, '看杯子', 'YOLO 只认 cup、bottle、wine glass 三类。在 CPU 上一帧约 50 毫秒。', GREEN)
card(s, 8.8, 2.0, 3.7, 2.45, '看手势', '鼠标在头上来回划是摸头，绕圈是转圈。这个用的是鼠标轨迹，不是摄像头。', ORANGE)
text(s, 0.8, 4.9, 11.7, 1.9, [
    '前端从不自己判断「识别成功了」。动画只由后端发来的事件决定。后端没说，鱼就不会动。',
    '这样做的好处是测试方便：后端可以用录好的 JSON 回放，不接摄像头也能跑完整个流程。',
], size=17, color=INK, spacing=1.45)

# ───────── 7 点头 ─────────
s = new(7)
title(s, '点头怎么判断')
steps = [('1', '先校准', '平视一次，低头一次，记下你自己的两个基准。每个人的脸和坐姿不一样，不能用固定阈值。'),
         ('2', '它提问', '「想休息吗？」同时开始 5 秒倒计时。提示条上有进度条。'),
         ('3', '你点头', '头先低下再抬起，中间不能是在眨眼。眨眼和点头的区别靠时间长短分。'),
         ('4', '确认', '后端认定点头成立，才进入 20 秒微休息。5 秒内没动静就算了，也不会重复追问。')]
x = 0.8
for n, a, b in steps:
    box(s, x, 1.9, 2.8, 4.1, fill=LIGHT, radius=0.2)
    box(s, x + 0.3, 2.2, 0.6, 0.6, fill=BLUE, shape=MSO_SHAPE.OVAL)
    text(s, x + 0.3, 2.2, 0.6, 0.6, n, size=20, bold=True, color=WHITE, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    text(s, x + 0.3, 3.05, 2.3, 0.5, a, size=20, bold=True)
    text(s, x + 0.3, 3.65, 2.25, 2.3, b, size=14, color=GRAY, spacing=1.35)
    x += 3.0
text(s, 0.8, 6.3, 11.7, 0.6, '不方便点头的时候，旁边有个「确认休息」按钮，效果一样。', size=16, color=GRAY)

# ───────── 8 实测 ─────────
s = new(8)
title(s, '在这台电脑上实测过的')
tbl = [('摄像头', '编号 0 的网络摄像头能用。编号 1 是红外摄像头，画面全黑，要避开。'),
       ('人脸', '40 帧里 40 帧都找到了 1 张脸，每帧约 10 毫秒。'),
       ('杯子', '用合成的桌面图测过：能认出杯子，杯子由小变大时 0.8 秒后触发碰杯，杯子不动不会误触发。没有拿真杯子对摄像头试过。'),
       ('校准', '实机上没有成功。当时脸贴在画面上缘，眼睛算不出来。程序现在会告诉你「让整张脸完整出现在画面中央」。'),
       ('测试', '一共 146 项自动测试，全部通过。另有一个不开摄像头的整套流程冒烟测试。')]
y = 1.75
for a, b in tbl:
    text(s, 0.8, y, 1.6, 0.6, a, size=18, bold=True, color=BLUE)
    text(s, 2.5, y + 0.02, 10.0, 0.9, b, size=16, spacing=1.35)
    y += 1.0 if len(b) > 60 else 0.85
    if len(b) > 60:
        y += 0.05

# ───────── 9 找到的问题 ─────────
s = new(9)
title(s, '做的过程里遇到的几个坑')
pits = [
    ('MediaPipe 打不开模型', '项目文件夹名是中文，它按路径读文件会失败。改成自己把文件读进内存再交给它。'),
    ('进度提示来回闪', '画面里没有杯子时，后端每隔半秒在「没看清」和「先让容器稳一下」之间切换。原因是丢失超时后阶段被重置回起点。改成一直保持「没看清」，前端也加了 1.5 秒的防抖。'),
    ('默认摄像头不对', '原来的代码默认连一个 ESP32 的网址。现在由前端明确指定，默认用编号 0。'),
    ('展开时被任务栏挡住', '折叠条放在屏幕底部，展开后变高，按钮压到任务栏下面。现在展开前会先检查，必要时整体上移。'),
]
y = 1.75
for a, b in pits:
    box(s, 0.8, y, 11.7, 1.18, fill=LIGHT, radius=0.16)
    text(s, 1.15, y + 0.2, 3.3, 0.8, a, size=17, bold=True)
    text(s, 4.5, y + 0.2, 7.7, 0.9, b, size=14, color=GRAY, spacing=1.3)
    y += 1.3

# ───────── 10 隐私 ─────────
s = new(10)
title(s, '关于摄像头，和你的画面')
text(s, 0.8, 1.8, 6.0, 5.0, [
    '默认关着。桌宠启动时不碰摄像头，要你自己打开右上角的开关。',
    '画面只在这台电脑里分析，代码里没有往外发数据的地方。',
    '日志是 logs 文件夹里按天分的文本文件。里面只有「几点开始专注、几点休息、专注了多少秒」这类事件，没有画面，没有关键点坐标。',
    '关掉开关，摄像头马上释放。',
], size=18, spacing=1.5)
picture(s, 'off.png', 8.4, 1.5, 5.2)

# ───────── 11 代码 ─────────
s = new(11)
title(s, '代码是怎么分的')
mods = [
    ('摄像头桌宠.py', '窗口：收鼠标键盘，管位置、拖动、折叠，把画好的图交给系统。'),
    ('glass_ui.py / glass_kit.py', '界面绘制：卡片、按钮、开关、图标、字体、深浅色。不依赖 Tk，可以脱离窗口测试。'),
    ('pet_brain.py', '界面逻辑：收到后端事件后，决定显示什么文字、哪些按钮能点、播哪个动作。'),
    ('大肥鱼.py / fish_core.py', '后端：计时、点头判断、邀请与冷却。一个进程，一套状态机。'),
    ('fish_camera.py / he.py', '摄像头：MediaPipe 人脸和 YOLO 杯子，输出观测结果。'),
    ('pet_reminders / stats / settings / log', '提醒、统计、设置、日志。都是不带界面的小模块。'),
]
y = 1.65
for a, b in mods:
    text(s, 0.8, y, 4.3, 0.6, a, size=15, bold=True, color=BLUE)
    text(s, 5.1, y, 7.4, 0.7, b, size=15, color=INK, spacing=1.3)
    y += 0.85
text(s, 0.8, 6.75, 11.5, 0.4, '源码 22 个文件约 4900 行，测试 11 个文件约 1700 行。', size=13, color=GRAY)

# ───────── 12 参考与素材 ─────────
s = new(12)
title(s, '参考了谁，用了谁的素材')
text(s, 0.8, 1.7, 5.6, 5.0, [
    '参考的项目',
    'Stretchly、SafeEyes：护眼提醒的思路，每 20 分钟看远处 20 秒。',
    'desk-ai：久坐提醒。',
    'cv-focus-guard：专注中走神的提醒。',
    '界面样式参考 iOS 和 macOS 的系统设计。',
], size=16, spacing=1.45)
text(s, 7.0, 1.7, 5.6, 5.0, [
    '素材',
    'GIF 动作来自 YunYueSama 的 codex-deepseek-pet，由 wedfkewn 整理成表情包。',
    '另一组 APNG 来自 troodon 的 dsh-big-fat-fish-girl。它的代码许可不包含美术图，公开发布前要先确认授权。',
    '许可文件放在 meme_resources/LICENSES 和 action_packs 下面。',
], size=16, spacing=1.45)

# ───────── 13 还没做完的 ─────────
s = new(13)
title(s, '还没做完的')
todo = [
    ('真杯子', '合成图上能认，没有拿真杯子对着摄像头测。不同光线、玻璃杯、反光杯的表现不清楚。'),
    ('校准', '换一个坐姿、摆正脸，重新测一遍整个流程。'),
    ('通知', '现在提醒只在提示条里显示。人不在屏幕前，或者窗口被盖住时，看不到。可以加系统通知或声音。'),
    ('姿势', '低头、驼背这类坐姿提醒还没做。需要先想清楚怎么判断，才不会乱报。'),
    ('其他电脑', '只在这台 Windows 11 上跑过。别的显示器缩放、多屏、Windows 10 都没试。'),
]
y = 1.65
for a, b in todo:
    box(s, 0.8, y, 0.12, 0.7, fill=ORANGE, radius=0.05)
    text(s, 1.15, y + 0.02, 2.0, 0.5, a, size=18, bold=True)
    text(s, 3.2, y + 0.03, 9.3, 0.9, b, size=16, color=GRAY, spacing=1.3)
    y += 1.0

prs.save(OUT)
print('saved', OUT, 'slides', len(prs.slides))
