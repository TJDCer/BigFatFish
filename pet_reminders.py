"""定时提醒：喝水、护眼（20-20-20）、分心。纯逻辑，时间由外部传入，便于测试。

借鉴思路：Stretchly / SafeEyes 的护眼提醒、desk-ai 的久坐提醒、cv-focus-guard 的分心提醒。
只依据「专注中且未暂停」的累计时间和后端给出的活动标签，不读取任何画面。
"""

EYE_EVERY = 20 * 60        # 20-20-20：每专注 20 分钟，看 20 英尺（约 6 米）外 20 秒
AWAY_AFTER = 45            # 专注中连续这么久没看到人，提醒一次
CLOSED_AFTER = 20          # 专注中连续这么久闭眼，提醒一次
NUDGE_COOLDOWN = 5 * 60    # 同一类分心提醒的最短间隔

AWAY = ('可能离座', '未见人脸')
EYES_CLOSED = ('持续闭眼',)


class Reminders:
    """调用 tick(now, focusing, activity) 取回此刻要说的话；没有就返回 None。"""

    def __init__(self, water=True, water_minutes=45, eye=True, distract=True):
        self.water, self.eye, self.distract = water, eye, distract
        self.water_every = max(1, int(water_minutes)) * 60
        self.reset()

    def reset(self):
        self.last = None
        self.focus_total = 0.0         # 本程序运行期间累计的专注秒数
        self.next_water = self.water_every
        self.next_eye = EYE_EVERY
        self.away_since = self.closed_since = None
        self.last_nudge = {}

    def configure(self, water=None, water_minutes=None, eye=None, distract=None):
        if water is not None:
            self.water = bool(water)
        if eye is not None:
            self.eye = bool(eye)
        if distract is not None:
            self.distract = bool(distract)
        if water_minutes is not None:
            self.water_every = max(1, int(water_minutes)) * 60
            self.next_water = self.focus_total + self.water_every

    def _cooled(self, kind, now):
        return now - self.last_nudge.get(kind, -1e9) >= NUDGE_COOLDOWN

    def tick(self, now, focusing, activity=''):
        """focusing: 番茄钟正处于 focusing 且未暂停。返回 (类别, 文字) 或 None。"""
        dt = 0.0 if self.last is None else max(0.0, min(now - self.last, 5.0))   # 过长间隔视为睡眠或卡顿，不计
        self.last = now
        if not focusing:
            self.away_since = self.closed_since = None
            return None
        self.focus_total += dt
        if self.distract:
            hit = self._distraction(now, activity)
            if hit:
                return hit
        if self.water and self.focus_total >= self.next_water:
            self.next_water = self.focus_total + self.water_every
            return ('water', '专注了一阵啦，喝口水吧。')
        if self.eye and self.focus_total >= self.next_eye:
            self.next_eye = self.focus_total + EYE_EVERY
            return ('eye', '护眼时间：看向 6 米外的地方 20 秒。')
        return None

    def _distraction(self, now, activity):
        if activity in AWAY:
            self.away_since = self.away_since if self.away_since is not None else now
            self.closed_since = None
            if now - self.away_since >= AWAY_AFTER and self._cooled('away', now):
                self.last_nudge['away'] = now
                return ('away', '好一会儿没看到你了。去休息的话，记得暂停计时。')
        elif activity in EYES_CLOSED:
            self.closed_since = self.closed_since if self.closed_since is not None else now
            self.away_since = None
            if now - self.closed_since >= CLOSED_AFTER and self._cooled('closed', now):
                self.last_nudge['closed'] = now
                return ('closed', '闭眼有一阵了。累的话，点「问我休息」。')
        else:
            self.away_since = self.closed_since = None
        return None
