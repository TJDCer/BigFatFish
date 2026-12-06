"""轻养成：饱食度 = 专注时长，亲密度 = 互动质量。

机制：把“一起专注/一起休息”换算成两个慢变数值，驱动台词深度与动作池。
明确不做：掉好感、饥饿、连续天数、打卡、奖励弹窗；不因不互动而减少，任何数值都不会下降。
"""
import json
from datetime import date, datetime
from pathlib import Path
from time import time

from fish_config import DEFAULTS

DEFAULT_PATH = Path(__file__).resolve().parent / 'growth.json'
VERSION = 1
LEVELS = ((0, '合租室友'), (8, '点头之交'), (20, '饭搭子'), (35, '老熟人'),
          (52, '搭子'), (72, '知己'), (90, '家人'))


def clamp(v, low, high):
    return max(low, min(high, float(v)))


def level_for(intimacy):
    idx = 0
    for i, (need, _) in enumerate(LEVELS):
        if intimacy >= need:
            idx = i
    return idx, LEVELS[idx][1]


class Growth:
    def __init__(self, path=None, now=time, config=None, persist=True):
        c = dict(DEFAULTS)
        c.update(config or {})
        self.c = c
        self.path = Path(path) if path else DEFAULT_PATH
        self.now = now
        self.satiety = 0.0
        self.intimacy = 0.0
        self.counts = dict(rest=0, focus=0, pet=0, pref=0, feed=0)
        self.day = None
        self.satiety_today = 0.0
        self.last_save = 0.0
        self.load_error = None
        self.persist = bool(persist)
        if self.persist:
            self._load()

    # ---------- 持久化 ----------
    def _load(self):
        if not self.path.is_file():
            return
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
            if not isinstance(data, dict) or data.get('version') != VERSION:
                raise ValueError('版本不匹配')
            self.satiety = clamp(data.get('satiety', 0), 0, 100)
            self.intimacy = clamp(data.get('intimacy', 0), 0, 100)
            self.counts.update({k: int(v) for k, v in (data.get('counts') or {}).items()})
            self.day = data.get('day')
            self.satiety_today = float(data.get('satiety_today') or 0)
        except (ValueError, TypeError, OSError) as exc:
            self.load_error = str(exc)

    def _save(self, now):
        if not self.persist or now - self.last_save < 5:
            return
        self.last_save = now
        data = dict(version=VERSION,
                    updated=datetime.now().astimezone().isoformat(timespec='seconds'),
                    satiety=round(self.satiety, 1), intimacy=round(self.intimacy, 1),
                    counts=self.counts, day=self.day, satiety_today=round(self.satiety_today, 1))
        try:
            self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
        except OSError:
            pass

    def _roll(self, now):
        today = date.fromtimestamp(now).isoformat()
        if self.day != today:
            self.day, self.satiety_today = today, 0.0

    # ---------- 数值 ----------
    def on_focus_minutes(self, minutes, now=None):
        now = float(now if now is not None else self.now())
        self._roll(now)
        gain = max(0.0, float(minutes)) * self.c['growth_satiety_per_min']
        gain = min(gain, max(0.0, self.c['growth_satiety_daily_cap'] - self.satiety_today))
        if gain <= 0:
            return 0.0
        self.satiety_today += gain
        self.satiety = clamp(self.satiety + gain, 0, 100)
        self.counts['focus'] += 1
        self.intimacy = clamp(self.intimacy + self.c['growth_intimacy_focus'], 0, 100)
        self._save(now)
        return gain

    def on_rest(self, now=None):
        now = float(now if now is not None else self.now())
        self.counts['rest'] += 1
        self.intimacy = clamp(self.intimacy + self.c['growth_intimacy_rest'], 0, 100)
        self._save(now)
        return self.intimacy

    def on_pet(self, now=None):
        now = float(now if now is not None else self.now())
        self.counts['pet'] += 1
        gained = 0
        if self.counts['pet'] % self.c['growth_pet_every'] == 0:
            gained = self.c['growth_intimacy_pet']
            self.intimacy = clamp(self.intimacy + gained, 0, 100)
        self._save(now)
        return gained

    def on_preference(self, now=None):
        now = float(now if now is not None else self.now())
        self.counts['pref'] += 1
        self.intimacy = clamp(self.intimacy + self.c['growth_intimacy_pref'], 0, 100)
        self._save(now)
        return self.intimacy

    def feed(self, now=None):
        """喂食只是表演：只记次数，不改变饱食度/亲密度。"""
        now = float(now if now is not None else self.now())
        self.counts['feed'] += 1
        self._save(now)
        return dict(satiety=self.satiety, intimacy=self.intimacy, counts=dict(self.counts))

    # ---------- 输出 ----------
    def level(self):
        return level_for(self.intimacy)

    def snapshot(self):
        idx, name = self.level()
        return dict(satiety=round(self.satiety, 1), intimacy=round(self.intimacy, 1),
                    level=idx + 1, level_name=name, counts=dict(self.counts),
                    satiety_today=round(self.satiety_today, 1), day=self.day,
                    load_error=self.load_error)

    def reset(self, scope='all'):
        if scope in ('all', 'satiety'):
            self.satiety, self.satiety_today = 0.0, 0.0
        if scope in ('all', 'intimacy'):
            self.intimacy = 0.0
        if scope == 'all':
            self.counts = dict(rest=0, focus=0, pet=0, pref=0, feed=0)
        self._save(float(self.now()))

    def clear(self):
        try:
            self.path.unlink()
        except OSError:
            pass
        self.satiety = self.intimacy = self.satiety_today = 0.0
        self.counts = dict(rest=0, focus=0, pet=0, pref=0, feed=0)
        self.day = None
