"""显著性门控：习惯化、敏感化与新颖度，决定“这件事值不值得打扰”。

对应类脑机制：
- 习惯化（habituation）：同一刺激短时间反复出现，反应减弱；
- 敏感化（sensitization）：被用户纠正过的同类刺激，反而更受重视；
- 情境调节：越久没有互动，越倾向于“该看看你了”。

只输出 0–1 的显著性与是否过门控；不改变任何感知判定。
"""
from collections import defaultdict, deque


def _clamp(value, low=0.0, high=1.0):
    return max(low, min(high, value))


class Salience:
    def __init__(self, gate=0.45, window=60.0, novelty_bonus=0.20,
                 gap_full=1800.0, gap_bonus=0.20, habituation_step=0.15,
                 habituation_floor=0.40, sensitization_step=0.25, sensitization_cap=1.6):
        self.gate = gate
        self.window = window
        self.novelty_bonus = novelty_bonus
        self.gap_full = gap_full
        self.gap_bonus = gap_bonus
        self.habituation_step = habituation_step
        self.habituation_floor = habituation_floor
        self.sensitization_step = sensitization_step
        self.sensitization_cap = sensitization_cap
        self.events = defaultdict(lambda: dict(times=deque(maxlen=20), corrections=0))
        self.last_interaction = None

    # ---------- 计分 ----------
    def score(self, kind, now):
        ev = self.events[kind]
        recent = sum(1 for t in ev['times'] if now - t <= self.window)
        habituation = max(self.habituation_floor,
                          1.0 - self.habituation_step * max(0, recent - 1))
        sensitization = min(self.sensitization_cap,
                            1.0 + self.sensitization_step * ev['corrections'])
        novelty = self.novelty_bonus if not ev['times'] else 0.0
        if self.last_interaction is None:
            gap = 0.0
        else:
            gap = min(self.gap_bonus,
                      max(0.0, now - self.last_interaction) / self.gap_full * self.gap_bonus)
        base = 0.50
        value = _clamp((base + novelty + gap) * habituation * sensitization)
        return dict(score=round(value, 3), gate=value >= self.gate,
                    novelty=round(novelty, 3), gap=round(gap, 3),
                    habituation=round(habituation, 3),
                    sensitization=round(sensitization, 3),
                    recent=int(recent), corrections=ev['corrections'])

    # ---------- 更新 ----------
    def note_event(self, kind, now):
        """记录“观察到了这类事件”，不表示已经打扰用户。"""
        self.events[kind]['times'].append(float(now))

    def note_interaction(self, kind=None, now=0.0, corrected=False):
        """用户有回应（接受/纠正/暂停）都算一次互动；纠正会给该类事件敏感化。"""
        self.last_interaction = float(now)
        if corrected and kind:
            self.events[kind]['corrections'] += 1

    def reset(self):
        self.events.clear()
        self.last_interaction = None
