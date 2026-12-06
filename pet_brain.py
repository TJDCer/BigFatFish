"""桌宠的界面逻辑：后端事件 -> 状态 -> 要显示的内容与动画。不依赖 Tk，可无界面测试。

动作只由后端状态决定，这里不会自己编造识别成功或失败。
"""
import random
import re
from math import ceil
from time import monotonic

from glass_ui import Btn, View
from pet_log import fmt_duration
from pet_reminders import Reminders
import pet_settings
import pet_stats

BASE_IDLE = 'reply/001-idle.gif'

# 有明确指标的触发状态：每种状态准备多个等价动作，现场不会每次都一样。
POOLS = {
    'ask': ['dsh-actions/waitingCall.apng', 'dsh-actions/peekAround.apng', 'dsh-actions/waiting.apng'],
    'cup': ['dsh-actions/sushiTray.apng', 'food/002-meal-break-1.gif', 'dsh-actions/walletCheck.apng'],
    'rest': ['sleep/001-sleep.gif', 'dsh-actions/restfulSleep.apng', 'dsh-actions/sleepEnter.apng'],
    'read': ['dsh-actions/reading.apng', 'dsh-actions/readLoop.apng', 'dsh-actions/think.apng'],
    'work': ['dsh-actions/replyTyping.apng', 'dsh-actions/editFile.apng', 'dsh-actions/useTool.apng',
             'dsh-actions/processInput.apng'],
    'yawn': ['dsh-actions/stretchYawn.apng', 'dsh-actions/sleep.apng'],
    'cheer': ['happy/001-jump.gif', 'dsh-actions/celebrate.apng', 'dsh-actions/workComplete.apng'],
    'wait': ['dsh-actions/waiting.apng', 'dsh-actions/lookAround.apng'],
    'peek': ['dsh-actions/peekAround.apng', 'surprised/001-caught-token.gif'],
    # 摸头与转圈只是对手势的反应。素材里没有真正的眩晕动作，用最接近的慌张表情，不假称有眩晕动画。
    'pet': ['affection/001-tail-sway.gif'],
    'dizzy': ['dsh-actions/problem.apng', 'surprised/001-caught-token.gif'],
}

# 没有被任何指标使用的动作：只在开场与闲置时随机出现，制造不可预测感。
IDLE_POOL = [
    'entertainment/001-dance.gif', 'entertainment/002-hum-1.gif', 'greeting/002-walk.gif',
    'money/001-token.gif', 'teasing/001-sneak.gif', 'shy/001-shy-hum.gif',
    'dsh-actions/adjustHeadband.apng', 'dsh-actions/playWithBubble.apng',
    'dsh-actions/tokenWallet.apng', 'dsh-actions/snack.apng',
    'food/003-meal-break-2.gif', 'affection/001-tail-sway.gif', 'greeting/001-wave.gif',
]

IDLE_LINES = [
    '今天也想摸一会儿鱼。', '这碗白饭是我的！', '先看看你在忙什么。', '嗯……有点想唱歌。',
    '偷偷伸个懒腰。', '我不是大肥鱼……', '在忙的话，我就在这儿待着。', '要不要先喝口水？',
    '我刚才是不是有点太吵了？', '来，一起发会儿呆。',
]

ACT = {
    '疑似读书': 'read', '疑似看屏幕': 'work', '持续闭眼': 'yawn',
    '可能离座': 'wait', '未见人脸': 'wait', '摇头': 'peek', '侧头': 'peek',
}

# 后端观测标签 -> 专注时对用户说的话。措辞保持“可能”，不替用户认定意图。
ACT_TEXT = {
    '疑似读书': '你好像低着头在看东西，我安静陪着你。',
    '疑似看屏幕': '在看屏幕呢，我不吵你。',
    '持续闭眼': '闭眼有一会儿了，要不要休息一下？',
    '可能离座': '没看到你，我在这儿等你回来。',
    '未见人脸': '画面里没有人脸，我先不判断。',
    '多人入镜': '有多人入镜，我先不判断。',
    '眼部未看清': '没看清眼睛，试试调亮光线或正对镜头。',
    '头姿未确定': '头姿还不太确定，保持自然姿势就好。',
    '侧头': '你侧着头呢，我先不判断。',
    '摇头': '摇头啦？那我先不打扰。',
}

# 校准阶段看不到脸或眼睛时，告诉用户怎么调整取景，而不是只显示一个标签。
FRAMING = {
    '眼部未看清': '没看清眼睛：让整张脸完整出现在画面中央，正对镜头，光线亮一些，再点「① 平视」。',
    '头姿未确定': '头部姿态还不确定：脸转正、离镜头近一点，保持不动。',
    '未见人脸': '画面里没有人脸：请坐到摄像头前。',
    '可能离座': '画面里没有人脸：请坐到摄像头前。',
    '多人入镜': '画面里有多个人，请只留一个人在镜头前。',
}

# 摄像头子进程在 stderr 打印的加载阶段，提示用户“没卡死”。
STAGE_RE = re.compile(r'\[摄像头 (\d)/4\]\s*(.*?)(?:……)?\s*$')


def friendly_error(msg, fatal=False):
    """把后端和摄像头的技术性报错翻译成用户能照做的一句话。"""
    m = str(msg or '')
    table = [
        ('无法打开摄像头', '打不开摄像头：检查是否被其他软件占用、隐私设置里是否允许桌面应用使用摄像头。'),
        ('摄像头中断', '摄像头断开了：重新插拔或关掉占用它的程序，再打开右上角开关。'),
        ('摄像头进程已退出', '摄像头进程退出了：请重新打开感知开关。'),
        ('No module named', '缺少视觉组件：在项目目录运行 pip install opencv-python mediapipe。'),
        ('容器识别不可用', '碰杯识别暂不可用，其他功能不受影响。需要 ultralytics 和 yolo11n.pt。'),
        ('Interaction unavailable', '现在不能发起互动：正式休息中、已有互动进行中，或感知未开启。'),
        ('Cannot start another focus', '已经在专注中了。要重新开始请先点「结束」。'),
        ('No matching active rest', '这次询问已经结束了。'),
        ('请先完成平视校准', '请先做平视校准。'),
        ('Sensing is paused', '感知已暂停，先打开右上角开关。'),
        ('后端输入队列已满', '操作太快了，稍等一下再试。'),
    ]
    for key, text in table:
        if key in m:
            return text
    return ('出错了：' if fatal else '提示：') + m[:80]


def fmt_clock(seconds):
    """倒计时显示：不足一小时用 mm:ss，否则 h:mm:ss。向上取整，避免 00:00 还没结束。"""
    seconds = max(0, int(ceil(seconds - 1e-6)))
    h, rest = divmod(seconds, 3600)
    m, sec = divmod(rest, 60)
    return f'{h}:{m:02d}:{sec:02d}' if h else f'{m:02d}:{sec:02d}'


class Brain:
    """持有全部界面状态。事件进、View 出；时间由外部 clock 提供，便于测试。"""

    CAL_NEED = 'straight'

    def __init__(self, clock=monotonic, rng=None, focus=None, focus_seconds=1500):
        self.clock = clock
        self.rng = rng or random.Random()
        self.focus = focus
        self.focus_seconds = focus_seconds
        self.online = False
        self.sensor = False
        self.starting = False
        self.disconnected = False
        self.stage_note = ''
        self.stream_ok = False
        self.calibrated = {'straight': False, 'down': False}
        self.activity = '未知'
        self.phase = 'idle'
        self.paused = False
        self.remaining = None
        self.snap_at = 0.0
        self.completed = 0
        self.session = None
        self.iid = None
        self.kind = None
        self.limit = None
        self.limit_total = None
        self.transient = None
        self.until = 0.0
        self.logical = None
        self.last_pick = None
        self.message = ''
        self.message_kind = 'info'
        self.message_until = 0.0
        self.pin = True
        self.compact = False
        self.next_idle = clock() + self.rng.uniform(8, 16)
        self.cup_stage = None
        self.cup_line, self.cup_note_at, self.cup_pending = None, -1e9, None   # 杯子进度提示及其防抖状态
        self.last_activity_hint = ''
        self.panel = 'main'
        self.cfg = dict(pet_settings.DEFAULTS)
        self.reminders = Reminders()
        self.stats_cache = None
        self.stats_dir = None

    # ───── 消息与动画选择 ─────
    CUP_NOTES = {'baseline': '先让容器在画面里稳一下。', 'tracking': '看见容器了，朝镜头递近一点。',
                 'enlarged': '很好，保持这个距离。', 'missing': '暂时没看清容器，请保持在画面内。'}
    CUP_NOISY = ('baseline', 'missing')       # 没有杯子时这两个阶段会来回切换
    CUP_HOLD = 1.5                            # 噪声阶段的最短更新间隔（秒）

    def cup_note(self, stage, now):
        """杯子进度提示防抖：有进展的阶段立刻换字；来回切换的两个阶段至少隔 1.5 秒才换字。"""
        text = self.CUP_NOTES.get(stage, '正在观察容器。')
        if stage not in self.CUP_NOISY or now - self.cup_note_at >= self.CUP_HOLD:
            self.cup_pending = None
            self.cup_line, self.cup_note_at = text, now
        else:
            self.cup_pending = (text, self.cup_note_at + self.CUP_HOLD)

    def _flush_cup_note(self, now):
        if self.cup_pending and now >= self.cup_pending[1]:
            self.cup_line, self.cup_note_at = self.cup_pending[0], now
            self.cup_pending = None

    def say(self, text, kind='info', seconds=6.0):
        self.message, self.message_kind = text, kind
        self.message_until = self.clock() + seconds if seconds else float('inf')

    def pick(self, key, allow_same=False, exists=lambda p: True):
        pool = [p for p in POOLS.get(key, [BASE_IDLE]) if exists(p)] or [BASE_IDLE]
        if len(pool) > 1 and not allow_same and self.last_pick in pool:
            pool = [p for p in pool if p != self.last_pick]
        self.last_pick = self.rng.choice(pool)
        return self.last_pick

    def pick_idle(self, exists=lambda p: True):
        pool = [p for p in IDLE_POOL if exists(p)] or [BASE_IDLE]
        if len(pool) > 1 and self.last_pick in pool:
            pool = [p for p in pool if p != self.last_pick]
        self.last_pick = self.rng.choice(pool)
        return self.last_pick

    def play_once(self, key, seconds, exists=lambda p: True):
        self.transient = self.pick(key, exists=exists)
        self.until = self.clock() + seconds

    # ───── 后端事件 ─────
    def reset_link(self, note=''):
        self.online = self.sensor = self.starting = self.stream_ok = False
        self.iid = self.kind = self.limit = self.limit_total = None
        self.phase, self.paused, self.remaining, self.total = 'idle', False, None, None
        self.activity = '未知'
        self.calibrated = {'straight': False, 'down': False}
        self.stage_note = note

    def on_event(self, e, send=lambda *a: None, exists=lambda p: True):
        """处理一条后端事件。send(name, value) 用于 ready 后主动拉取状态。"""
        n, p = e.get('event'), e.get('payload') or {}
        iid, t, now = e.get('interaction_id'), e.get('t', 0), self.clock()
        if e.get('session_id'):
            self.session = e['session_id']
        if n == 'ready':
            send('get_state', None)
        elif n == 'state':
            self._on_state(p, t, now)
        elif n == 'camera_status':
            self._on_camera(p.get('stage'))
        elif n == 'sensing_changed':
            self.sensor = bool(p.get('enabled'))
            self.calibrated = {'straight': False, 'down': False}
            self.stream_ok = False
            self.activity = '未知'
            self.say('感知已打开，先做两步校准。' if self.sensor else '摄像头已暂停并释放。', 'info')
        elif n == 'activity_changed':
            self.activity = p.get('activity', '未知')
        elif n == 'calibration_requested':
            self.say('保持自然平视约 0.6 秒。' if p.get('pose') == 'straight'
                     else '自然低头像看键盘，保持约 0.6 秒。', 'info', 8)
        elif n == 'cup_preparing':
            self.iid, self.kind = iid, 'cup_preparing'
            self.limit_total = max(1.0, p.get('deadline', t) - t)
            self.limit = now + self.limit_total
            self.say('正在加载容器识别，第一次会久一点。', 'info', 8)
        elif n == 'cup_progress' and iid == self.iid:
            self.cup_note(p.get('stage'), now)
        elif n in ('ask_rest', 'cup_invited', 'rest_started'):
            if n == 'rest_started' and self.iid not in (None, iid):
                return
            self.iid = iid
            self.kind = {'ask_rest': 'ask', 'cup_invited': 'cup', 'rest_started': 'rest'}[n]
            self.cup_line = self.cup_pending = None
            self.limit_total = max(1.0, p.get('deadline', t) - t)
            self.limit = now + self.limit_total
            self.transient = None
        elif n == 'ask_corrected':
            self.kind = self.iid = self.limit = None
            self.say('记住啦，这次判断错了。接下来安静陪你 20 分钟。', 'ok', 8)
        elif n in ('ask_expired', 'cup_expired', 'rest_finished', 'cup_cheers'):
            if iid != self.iid:
                return
            was = self.kind
            self.iid = self.kind = self.limit = self.limit_total = None
            if n == 'cup_cheers':
                self.play_once('cheer', 2, exists)
                self.say('干杯！', 'ok', 4)
            elif n == 'rest_finished':
                self.say('休息结束，状态回来了吗？', 'ok', 6)
            elif n == 'ask_expired':
                self.say('没等到点头，我先不打扰。需要时点「问我休息」。', 'info', 6)
            elif was in ('cup', 'cup_preparing'):
                self.say('这次没认出举杯。让杯子先在画面里稳一下，再慢慢递近。', 'warn', 8)
        else:
            self._on_misc(n, p, e, exists)

    def _on_state(self, p, t, now):
        self.sensor = bool(p.get('sensing'))
        self.phase = p.get('phase', 'idle')
        self.paused = bool(p.get('paused'))
        self.activity = p.get('activity', '未知')
        self.kind = p.get('interaction')
        self.iid = p.get('interaction_id')
        self.completed = p.get('completed', self.completed) or 0
        self.session = p.get('session_id') or self.session
        self.remaining = p.get('remaining') if self.phase != 'idle' else None
        self.snap_at = now
        if self.kind:
            left = max(0, (p.get('interaction_deadline') or t) - t)
            self.limit = now + left
            self.limit_total = self.limit_total or max(left, 1.0)
        else:
            self.limit = self.limit_total = None

    def _on_camera(self, stage):
        if stage == 'streaming':
            self.stream_ok = True
            self.starting = False
            self.stage_note = ''
            if not self.calibrated['straight']:
                self.say('摄像头出帧了。平视屏幕，点「① 平视」。', 'ok', 12)
        elif stage == 'calibrated_straight':
            self.calibrated['straight'] = True
            self.calibrated['down'] = False
            self.say('平视已保存。现在自然低头像看键盘，点「② 低头」。', 'ok', 15)
        elif stage == 'calibrated_down':
            self.calibrated['down'] = True
            self.say('校准完成，现在可以开始专注，也可以点「问我休息」试试点头。', 'ok', 10)
        elif stage == 'calibration_retry':
            self.say('两个姿势太接近，请低头幅度再大一点，重新点「② 低头」。', 'warn', 10)

    def _on_misc(self, n, p, e, exists):
        now = self.clock()
        if n == 'focus_started':
            self.phase, self.paused = 'focusing', False
            self._set_deadline(p.get('deadline'), e.get('t'), new_phase=True)
            self.say('进入专注，安静陪你。', 'ok', 5)
        elif n == 'focus_completed':
            self.completed = p.get('completed', self.completed + 1)
            self.play_once('cheer', 3, exists)
            self.say(f'完成第 {self.completed} 轮专注，辛苦啦！', 'ok', 8)
        elif n == 'break_started':
            self.phase, self.paused = p.get('phase', 'short_break'), False
            self._set_deadline(p.get('deadline'), e.get('t'), new_phase=True)
            self.say('正式休息开始，离开屏幕活动一下。', 'ok', 8)
        elif n in ('break_finished', 'timer_stopped', 'timer_skipped'):
            was_break = self.phase in ('short_break', 'long_break')
            self.phase, self.paused, self.remaining, self.total = 'idle', False, None, None
            if n == 'break_finished' or was_break:
                self.say('休息结束，准备好了再点「开始专注」。', 'info', 8)
        elif n in ('timer_paused', 'timer_resumed'):
            self.paused = n == 'timer_paused'
            if n == 'timer_paused':
                self.remaining, self.snap_at = p.get('remaining', self.remaining), now
            else:
                self._set_deadline(p.get('deadline'), e.get('t'))
        elif n == 'pet_stroked':
            self.play_once('pet', 2.5, exists)
            if p.get('quiet'):
                self.transient = None
            else:
                self.say('嘿嘿，摸到头啦。', 'ok', 3)
        elif n == 'pet_spun':
            self.play_once('dizzy', 2.5, exists)
            if not p.get('quiet'):
                self.say('转得我头晕……', 'info', 3)
        elif n == 'error':
            fatal = bool(p.get('fatal'))
            self.say(friendly_error(p.get('message'), fatal), 'warn', 10)
            if fatal:
                self.sensor = self.stream_ok = self.starting = False
        elif n in ('bye', 'offline', 'backend_disconnected', 'disconnected'):
            self.reset_link('后端已断开')
            self.disconnected = True
            self.say('后端断开了。点右上角「感知」可以重新连接，离线试动作不受影响。', 'warn', 30)

    # ───── 动画选择 ─────
    def logical_state(self, now):
        if self.kind:
            return 'cup' if self.kind == 'cup_preparing' else self.kind
        if self.transient and now < self.until:
            return 'transient:' + self.transient
        if self.phase in ('short_break', 'long_break'):
            return 'break'
        if self.phase == 'focusing' and not self.paused and self.activity not in ACT:
            return 'work'
        return ACT.get(self.activity, 'idle')

    def choose_clip(self, exists=lambda p: True):
        """返回当前应播放的动画路径；同一逻辑状态内保持不变，状态变化才重新抽取。"""
        now = self.clock()
        logical = self.logical_state(now)
        if logical == 'idle':
            clip = BASE_IDLE
        elif logical.startswith('transient:'):
            clip = logical.split(':', 1)[1]
        elif logical != self.logical or self.current is None:
            clip = self.pick('yawn' if logical == 'break' else logical, exists=exists)
        else:
            clip = self.current
        self.logical, self.current = logical, clip
        return clip

    current = None

    def maybe_idle_act(self, exists=lambda p: True):
        now = self.clock()
        if self.kind or self.phase != 'idle' or (self.transient and now < self.until):
            return
        if self.activity in ACT or now < self.next_idle:
            return
        self.transient = self.pick_idle(exists)
        self.until = now + 3
        self.say(self.rng.choice(IDLE_LINES), 'info', 5)
        self.next_idle = now + self.rng.uniform(14, 32)

    def opening(self, exists=lambda p: True):
        self.transient = self.pick_idle(exists)
        self.until = self.clock() + 4
        self.say(self.rng.choice(IDLE_LINES), 'info', 5)
        self.next_idle = self.clock() + self.rng.uniform(14, 26)

    # ───── 计时读数 ─────
    def timer_left(self, now):
        """当前阶段剩余秒数。运行中按快照推算，暂停时冻结，不依赖后端每秒推送。"""
        if self.remaining is None:
            return None
        if self.paused:
            return self.remaining
        return max(0.0, self.remaining - (now - self.snap_at))

    def _set_deadline(self, deadline, t, new_phase=False):
        if type(deadline) not in (int, float) or type(t) not in (int, float):
            return
        self.remaining, self.snap_at = max(0.0, deadline - t), self.clock()
        if new_phase:
            self.total = max(1.0, self.remaining)

    total = None

    def phase_total(self):
        """本阶段总长：优先用阶段开始时记下的值，其次默认配置。"""
        if self.total:
            return self.total
        return {'focusing': self.focus_seconds, **getattr(self, 'break_seconds', {'short_break': 300, 'long_break': 900})}.get(self.phase)


    # ───── 设置、统计、提醒 ─────
    def apply_cfg(self, cfg):
        self.cfg = dict(cfg)
        self.pin, self.compact = cfg['pin'], cfg['compact']
        self.focus_seconds, short, long_ = pet_settings.PRESETS[cfg['preset']]
        self.break_seconds = {'short_break': short, 'long_break': long_}
        self.reminders.configure(water=cfg['water'], water_minutes=cfg['water_minutes'], eye=cfg['eye'])

    WATER_STEPS = (30, 45, 60, 90)
    THEME_NAMES = {'auto': '跟随系统', 'light': '浅色', 'dark': '深色'}

    def settings_rows(self):
        c = self.cfg
        return [('', '提醒', None, 'head'),
                ('set_water', '喝水提醒', c['water'], 'switch'),
                ('set_water_minutes', '喝水间隔', f"{c['water_minutes']} 分钟", 'choice'),
                ('set_eye', '护眼提醒（20-20-20）', c['eye'], 'switch'),
                ('', '番茄钟', None, 'head'),
                ('set_preset', '时长预设', c['preset'], 'choice'),
                ('', '窗口', None, 'head'),
                ('set_free', '角色自由活动', c.get('free', True), 'switch'),
                ('set_roam', '闲时自动散步', c.get('roam', True), 'switch'),
                ('set_skin', '界面换肤', {'classic':'经典玻璃','ocean_glass':'深蓝陪伴','pixel_console':'像素掌机','lace_diary':'蕾丝手帐','abyss_radar':'深海观测站','seapunk_grid':'海朋克冲浪'}.get(c.get('skin'), '经典玻璃'), 'choice'),
                ('set_theme', '外观', self.THEME_NAMES[c.get('theme', 'auto')], 'choice'),
                ('set_pin', '始终置顶', c['pin'], 'switch'),
                ('set_micro', '微交互总开关', c.get('micro',True), 'switch'),
                ('set_micro_options', '微交互细项', '打开', 'choice')]

    def micro_rows(self):
        return [('', '微交互（仅表现层）',None,'head')] + [('set_micro_'+key,label,self.cfg.get('micro_'+key,True),'switch') for key,label in [('pointer','原始指针转发'),('hover','悬停回应'),('tap','点击与双击反馈'),('drag','拖动惯性与回弹'),('persona','人格表现联动')]]

    def change_setting(self, ident):
        """点击设置行：开关取反，选项循环。返回需要保存并通知窗口的键，或 None。"""
        c = self.cfg
        if ident in ('set_micro','set_micro_pointer','set_micro_hover','set_micro_tap','set_micro_drag','set_micro_persona'):
            c[ident[4:]] = not c.get(ident[4:],True)
        elif ident in ('set_free', 'set_roam'):
            c[ident[4:]] = not c.get(ident[4:], True)
        elif ident in ('set_water', 'set_eye', 'set_pin'):
            key = {'set_water': 'water', 'set_eye': 'eye', 'set_pin': 'pin'}[ident]
            c[key] = not c[key]
        elif ident == 'set_water_minutes':
            steps = self.WATER_STEPS
            c['water_minutes'] = steps[(steps.index(c['water_minutes']) + 1) % len(steps)]                 if c['water_minutes'] in steps else steps[0]
        elif ident == 'set_skin':
            from skin_manager import NAMES
            c['skin'] = NAMES[(NAMES.index(c.get('skin', 'classic')) + 1) % len(NAMES)]
            self.say('已切换皮肤：' + c['skin'], 'ok', 5)
        elif ident == 'set_theme':
            order = list(self.THEME_NAMES)
            c['theme'] = order[(order.index(c.get('theme', 'auto')) + 1) % len(order)]
        elif ident == 'set_preset':
            names = list(pet_settings.PRESETS)
            c['preset'] = names[(names.index(c['preset']) + 1) % len(names)]
            self.say('时长预设会在下次打开感知或重启桌宠后生效。', 'info', 6)
        else:
            return None
        self.apply_cfg(c)
        return ident

    def stats(self):
        """统计结果缓存十秒，避免每帧读日志。"""
        now = self.clock()
        if self.stats_cache is None or now - self.stats_cache[0] > 10:
            self.stats_cache = (now, pet_stats.load_stats(self.stats_dir))
        return self.stats_cache[1]

    def open_panel(self, name):
        self.panel = name
        if name == 'stats':
            self.stats_cache = None

    def remind(self, now):
        """每个节拍调用一次：到点就弹一句话，并尊重正在进行的互动。"""
        focusing = self.phase == 'focusing' and not self.paused
        got = self.reminders.tick(now, focusing, self.activity if self.sensor else '')
        if got and not self.kind:
            self.say(got[1], 'warn' if got[0] in ('away', 'closed') else 'info', 10)
            return got
        return None

    # ───── 生成界面内容 ─────
    def _status(self):
        if self.disconnected and not self.online:
            return '后端已断开', 'warn'
        if not self.online:
            return '摄像头未开启', 'off'
        if self.starting and not self.stream_ok:
            return (self.stage_note or '正在启动感知……'), 'wait'
        if not self.sensor:
            return '感知已暂停', 'off'
        if not self.stream_ok:
            return '等待画面', 'wait'
        if self.activity in ('眼部未看清', '头姿未确定', '多人入镜', '未见人脸', '可能离座'):
            return self.activity, 'wait'
        return '摄像头出帧中', 'live'

    def _hint(self):
        """没有临时提示时，给出“下一步该做什么”或当前观测，而不是留白。"""
        if self.disconnected and not self.online:
            return '后端断开了。点右上角「感知」重新连接。', 'warn'
        if not self.online:
            return '默认完全离线。打开右上角「感知」开关才会启动摄像头。', 'info'
        if self.starting and not self.stream_ok:
            return '第一次启动要加载视觉模型，通常需要十几秒。', 'info'
        if not self.sensor and self.phase == 'idle':
            return '摄像头没开，计时器可以单独用。想要点头确认、碰杯，再打开「感知」。', 'info'
        if self.sensor and self.stream_ok and self.activity in FRAMING and not self.calibrated['straight']:
            return FRAMING[self.activity], 'warn'
        if self.sensor and self.stream_ok and not self.calibrated['straight']:
            return '平视屏幕并保持不动，点「① 平视」。', 'info'
        if self.sensor and self.stream_ok and not self.calibrated['down']:
            return '自然低头像看键盘并保持，点「② 低头」。', 'info'
        if self.phase in ('short_break', 'long_break'):
            return '正式休息中，起来活动一下。', 'ok'
        if self.phase == 'focusing' and self.paused:
            return '专注已暂停，计时不走。', 'info'
        if self.sensor and self.activity in ACT_TEXT:
            return ACT_TEXT[self.activity], 'info'
        if self.phase == 'focusing':
            return '进入专注，安静陪你。', 'info'
        return '点「开始专注」开始一轮。', 'info'

    def current_message(self, now):
        if self.kind != 'cup':
            self.cup_line = self.cup_pending = None  # 杯子环节结束，进度提示作废
        self._flush_cup_note(now)
        if self.kind:
            text = {'ask': '想休息吗？轻点一下头再抬起，或点下面的按钮。',
                    'cup': self.cup_line or '把杯子、瓶子或高脚杯递近镜头，保持半秒。',
                    'cup_preparing': '正在加载容器识别，第一次会久一点。',
                    'rest': '好，陪你休息，离开屏幕放松眼睛。'}[self.kind]
            return text, {'ask': 'warn', 'cup': 'info', 'cup_preparing': 'info', 'rest': 'ok'}[self.kind]
        if self.message and now < self.message_until:
            return self.message, self.message_kind
        return self._hint()

    def countdown(self, now):
        if not self.kind or self.limit is None:
            return None
        left = max(0.0, self.limit - now)
        kind = {'ask': 'wait', 'cup': 'wait', 'cup_preparing': 'idle', 'rest': 'break'}[self.kind]
        return (left / (self.limit_total or max(left, 1.0)), f'{int(ceil(left - 1e-6))} 秒', kind)

    def _timer_block(self, now):
        left = self.timer_left(now)
        total = self.phase_total()
        if self.phase == 'idle' or left is None:
            return ('待命', fmt_clock(self.focus_seconds), '点「开始专注」开始一轮', 0, 'idle', 'moon')
        names = {'focusing': '专注中', 'short_break': '短休中', 'long_break': '长休中'}
        kind = 'focus' if self.phase == 'focusing' else 'break'
        label = names[self.phase]
        if self.paused:
            label, kind = label.replace('中', '已暂停'), 'paused'
        frac = 1 - left / total if total else 0
        sub = f'第 {self.completed + 1} 轮' if self.phase == 'focusing' else '离开屏幕活动一下'
        if self.phase == 'focusing' and self.completed:
            sub += f' · 已完成 {self.completed} 轮'
        icon = 'pause' if self.paused else ('moon' if kind == 'break' else '')
        return label, fmt_clock(left), sub, frac, kind, icon

    def _buttons(self):
        """按状态给出此刻有意义的按钮；不能点的写明原因，而不是悄悄变灰。"""
        on, sense = self.online, self.online and self.sensor
        need_cal = sense and not self.calibrated['straight']
        rows = []
        if self.kind == 'ask':
            rows.append([Btn('confirm', '确认休息', 'success', 'check', tip='不方便点头时，点这里直接确认'), Btn('not_now', '这次不打扰', tip='纠正误提醒，接下来安静陪伴 20 分钟')])
        elif self.kind == 'rest':
            rows.append([Btn('end_rest', '提前结束休息', 'secondary', 'play', tip='结束微休息，继续专注')])
        elif self.phase == 'idle':
            rows.append([Btn('start', '开始专注', 'primary', 'play', tip='开始一轮番茄专注', weight=2)])
        else:
            if self.paused:
                first = Btn('resume', '继续', 'primary', 'play', tip='继续计时', weight=1.2)
            else:
                first = Btn('pause', '暂停', 'secondary', 'pause', tip='暂停计时，暂停期间不算专注', weight=1.2)
            rows.append([first, Btn('stop', '结束', 'ghost', 'stop', tip='结束并回到待命'),
                         Btn('skip', '跳过', 'ghost', 'skip', tip='跳过当前阶段，不计入完成')])
        if sense and not self.kind and self.phase not in ('short_break', 'long_break'):
            rows.append('互动')
            rows.append([Btn('ask', '问我休息', 'secondary', 'chat', enabled=not need_cal,
                             tip='先完成校准再试' if need_cal else '5 秒内点头或点按钮确认'),
                         Btn('cup', '邀碰杯', 'secondary', 'cup', enabled=not need_cal,
                             tip='先完成校准再试' if need_cal else '把杯子递近镜头')])
        # 校准只在需要时占位：没校准完就显示；校准完且不在专注中，也保留一行方便重做。
        if sense and self.stream_ok and not self.kind and                 (not (self.calibrated['straight'] and self.calibrated['down']) or self.phase == 'idle'):
            rows.insert(0, '校准')
            done = self.calibrated
            rows.insert(1, [Btn('cal_straight', '① 平视', 'accent' if not done['straight'] else 'secondary',
                                'eye', done=done['straight'], tip='平视屏幕保持约 0.6 秒'),
                            Btn('cal_down', '② 低头', 'accent' if done['straight'] and not done['down'] else 'secondary',
                                'cal', enabled=done['straight'], done=done['down'],
                                tip='先做①' if not done['straight'] else '自然低头像看键盘')])
        return rows

    def view(self, tip='', links_extra=None):
        now = self.clock()
        status, skind = self._status()
        label, clock_text, sub, frac, rkind, ricon = self._timer_block(now)
        msg, mkind = self.current_message(now)
        today = '今日专注 ' + fmt_duration(self.focus.today(now)) if self.focus else ''
        v = View(compact=self.compact, status_text=status, status_kind=skind, switch_on=self.online and self.sensor,
                 switch_tip='暂停感知并释放摄像头（画面只在本机分析）' if self.online and self.sensor else
                 ('恢复感知' if self.online else '开启摄像头感知（本地分析，不上传）'),
                 phase_text=label, time_text=clock_text, sub_text=sub, ring=frac, ring_kind=rkind,
                 ring_icon=ricon, message=msg, message_kind=mkind, countdown=self.countdown(now),
                 rows=self._buttons(), footer=today, tip=tip,
                 links=[('stats', 'chart', '专注统计'), ('settings', 'gear', '设置'), ('log', 'folder', '打开专注记录'), ('pin', 'pin', '取消置顶' if self.pin else '保持置顶', self.pin),
                        ('credit', 'info', '素材与来源')])
        v.panel = self.panel
        if self.panel == 'stats':
            v.stats = self.stats()
        elif self.panel in ('settings','micro'):
            v.panel='settings'
            v.srows = self.micro_rows() if self.panel=='micro' else self.settings_rows()
        v.pill_text = (f'{label} {clock_text}' if self.phase != 'idle' else status)
        if self.kind == 'ask':
            v.pill_btn = Btn('confirm', '确认休息', 'success', tip='确认休息')
        elif self.phase == 'idle':
            v.pill_btn = Btn('start', '开始', 'primary', tip='开始专注')
        elif self.phase == 'focusing':
            v.pill_btn = (Btn('resume', '继续', 'primary', tip='继续计时') if self.paused
                          else Btn('pause', '暂停', 'secondary', tip='暂停计时'))
        return v

    # ───── 点击分发：返回要发给后端的 (name, value)，或本地动作名 ─────
    def action(self, ident):
        """把按钮 id 翻译成 ('cmd', name, value) 或 ('local', name)；无效返回 None。"""
        table = {
            'start': ('cmd', 'start', None), 'stop': ('cmd', 'stop', None), 'skip': ('cmd', 'skip', None),
            'pause': ('cmd', 'pause', None), 'resume': ('cmd', 'resume', None), 'end_rest': ('cmd', 'resume', None),
            'ask': ('cmd', 'ask', None), 'cup': ('cmd', 'invite_cup', None),
            'cal_straight': ('cmd', 'calibrate', 'straight'), 'cal_down': ('cmd', 'calibrate', 'down'),
        }
        if ident == 'not_now':
            return ('cmd', 'not_now', self.activity) if self.kind == 'ask' else None
        if ident == 'timer':
            ident = 'start' if self.phase == 'idle' else ('resume' if self.paused else 'pause')
        if ident == 'confirm':
            return ('cmd', 'confirm_rest', self.iid) if self.kind == 'ask' and self.iid else None
        if ident in table:
            return table[ident]
        if ident in ('stats', 'settings'):
            return ('local', 'panel_' + ident)
        if ident == 'back':
            return ('local', 'panel_main')
        if ident.startswith('set_'):
            return ('local', ident)
        if ident in ('sense', 'close', 'fold', 'log', 'pin', 'credit'):
            return ('local', ident)
        return None
