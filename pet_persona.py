"""人格层：慢变情感状态 → 表达风格（语气 / 倍速 / 动作权重）。

对应机制：慢变“表达状态”（arousal / valence / energy / focus）+ 离线温和衰减。
明确不做：不读情绪、不做健康判断、不进入任何邀请或识别判定；只影响说什么、怎么动。
"""
import json
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from time import time

from fish_config import DEFAULTS

DEFAULT_PATH = Path(__file__).resolve().parent / 'persona.json'
VERSION = 1


def clamp(value, low, high):
    return max(low, min(high, float(value)))


@dataclass(frozen=True)
class Mood:
    arousal: float = 0.50     # 0..1 活跃度
    valence: float = 0.00     # -1..1 心情
    energy: float = 0.80      # 0..1 精力
    focus: float = 0.50       # 0..1 专注镜像

    def clamped(self):
        return Mood(clamp(self.arousal, 0.05, 1.0), clamp(self.valence, -1.0, 1.0),
                    clamp(self.energy, 0.0, 1.0), clamp(self.focus, 0.0, 1.0))

    def as_dict(self):
        m = self.clamped()
        return dict(arousal=round(m.arousal, 3), valence=round(m.valence, 3),
                    energy=round(m.energy, 3), focus=round(m.focus, 3))


class Persona:
    """吃后端事件 → 返回 persona_mood / persona_gesture（可能为空）。

    30 秒节流只影响“发不发 mood 事件”，内部数值仍会更新；这样表情不抽搐，但状态不丢。
    """

    def __init__(self, path=None, now=time, config=None, shadow=True, persist=True):
        c = dict(DEFAULTS)
        c.update(config or {})
        self.c = c
        self.path = Path(path) if path else DEFAULT_PATH
        self.now = now
        self.shadow = shadow
        self.mood_state = Mood()
        self.sources = []
        self.switches = {'recall': True, 'daily': True}
        self.last_mood_emit = None
        self.pending_reason = None
        self.focus_since = None
        self.focus_drained = 0.0
        self.last_tick = None
        self.last_interaction = None
        self.absence_since = None
        self.retreat_until = 0.0
        self.pet_times = []
        self.rest_seen = []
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
            m = data.get('mood') or {}
            self.mood_state = Mood(**{k: m.get(k, 0) for k in
                                      ('arousal', 'valence', 'energy', 'focus')}).clamped()
            self.switches.update(data.get('switches') or {})
            self.sources = list(data.get('sources') or [])[-20:]
            self.last_interaction = data.get('last_interaction')
            self.focus_since = data.get('focus_since')
            self.absence_since = data.get('absence_since')
            self._offline_decay(data.get('last_update'))
        except (ValueError, TypeError, OSError) as exc:
            self.load_error = str(exc)
            self.mood_state = Mood()

    def _offline_decay(self, last_update):
        if not last_update:
            return
        hours = max(0.0, (float(self.now()) - float(last_update)) / 3600.0)
        if hours <= 0:
            return
        m = self.mood_state
        keep = (1 - self.c['persona_offline_valence']) ** hours
        self.mood_state = Mood(
            arousal=0.25 + (m.arousal - 0.25) * (1 - 0.02) ** hours,
            valence=m.valence * keep,
            energy=0.80 + (m.energy - 0.80) * (1 - 0.03) ** hours,
            focus=0.50 + (m.focus - 0.50) * (1 - 0.05) ** hours,
        ).clamped()

    def _save(self, now):
        if not self.persist or now - self.last_save < 5:
            return
        self.last_save = now
        data = dict(version=VERSION, updated=datetime.now().astimezone().isoformat(timespec='seconds'),
                    mood=self.mood_state.as_dict(), switches=self.switches,
                    sources=self.sources[-20:], last_update=now,
                    last_interaction=self.last_interaction, focus_since=self.focus_since,
                    absence_since=self.absence_since)
        try:
            self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
        except OSError:
            pass

    # ---------- 事件 ----------
    def observe(self, event, now=None):
        now = float(now if now is not None else self.now())
        name = event.get('event') or event.get('name')
        payload = dict(event.get('payload') or {})
        if event.get('interaction_id'):
            payload.setdefault('iid', event['interaction_id'])
        out = []
        reason = self._apply(name, payload, now)
        if reason:
            self.pending_reason = reason
            self.sources = (self.sources + [dict(t=round(now, 1), event=name, reason=reason)])[-20:]
        if name in ('ask_corrected', 'correction'):
            out.append(self._gesture(now))
        if self.pending_reason and self._can_emit(now):
            out.append(self._mood_event(now))
            self._save(now)
        if name == 'activity_changed':
            self._tick(now, emit=False)
        return out

    def tick(self, now=None):
        now = float(now if now is not None else self.now())
        self._tick(now, emit=True)
        out = []
        if self.pending_reason and self._can_emit(now):
            out.append(self._mood_event(now))
            self._save(now)
        return out

    def _can_emit(self, now):
        return (self.last_mood_emit is None
                or now - self.last_mood_emit >= self.c['persona_mood_throttle'])

    def _apply(self, name, payload, now):
        m = self.mood_state
        c = self.c
        changed = None
        if name == 'rest_started':
            iid = payload.get('iid')
            if iid is not None and iid in self.rest_seen:
                return None
            if iid is not None:
                self.rest_seen = (self.rest_seen + [iid])[-50:]
            m = replace(m, valence=m.valence + c['persona_valence_rest'],
                        energy=m.energy + c['persona_energy_rest'],
                        arousal=m.arousal + 0.05)
            changed = 'rest_started'
        elif name in ('ask_corrected', 'correction'):
            m = replace(m, valence=m.valence + c['persona_valence_correct'],
                        arousal=m.arousal - 0.05)
            self.retreat_until = now + c['persona_retreat_seconds']
            changed = 'correction'
        elif name in ('pet_stroked', 'pet_spun'):
            recent = [t for t in self.pet_times if now - t <= c['persona_pet_window']]
            self.pet_times = recent
            if len(recent) < c['persona_pet_cap']:
                self.pet_times.append(now)
                m = replace(m, arousal=m.arousal + c['persona_arousal_pet'],
                            valence=m.valence + c['persona_valence_pet'])
                changed = 'pet'
        elif name == 'focus_started':
            self.focus_since, self.focus_drained = now, 0.0
            m = replace(m, focus=0.85)
            changed = 'focus_started'
        elif name == 'focus_completed':
            self.focus_since = None
            changed = 'focus_completed'
        elif name in ('break_started', 'break_finished'):
            m = replace(m, energy=m.energy + 0.20, arousal=m.arousal - 0.10)
            changed = 'break'
        elif name == 'activity_changed':
            label = payload.get('activity')
            if label == '可能离座':
                self.absence_since = now if self.absence_since is None else self.absence_since
            else:
                if self.absence_since is not None and now - self.absence_since >= c['persona_absence_return']:
                    m = replace(m, arousal=m.arousal + 0.15)
                    changed = 'return'
                self.absence_since = None
                target = 0.85 if label in ('疑似读书', '疑似看屏幕') else 0.55
                blend = c['persona_focus_blend']
                m = replace(m, focus=m.focus + (target - m.focus) * blend)
                changed = changed or 'activity'
        else:
            return None
        self.mood_state = m.clamped()
        self.last_interaction = now if name in ('rest_started', 'pet_stroked', 'pet_spun',
                                                'ask_corrected', 'correction') else self.last_interaction
        return changed

    def _tick(self, now, emit=True):
        dt = 0 if self.last_tick is None else max(0.0, now - self.last_tick)
        self.last_tick = now
        if dt <= 0:
            return
        m = self.mood_state
        c = self.c
        idle = (self.last_interaction is not None
                and now - self.last_interaction > c['persona_idle_after'])
        if idle:
            m = replace(m, arousal=m.arousal - 0.02 * dt / 60.0)
        if self.focus_since is not None and self.focus_drained < c['persona_energy_drain']:
            drain = min(c['persona_energy_drain'] - self.focus_drained,
                        c['persona_energy_drain'] * dt / 1500.0)
            self.focus_drained += drain
            m = replace(m, energy=m.energy - drain)
        else:
            m = replace(m, energy=0.80 + (m.energy - 0.80) * (1 - 0.03) ** (dt / 3600.0))
        m = replace(m, valence=m.valence * (1 - 0.03) ** (dt / 3600.0))
        before = self.mood_state.as_dict()
        self.mood_state = m.clamped()
        if emit and self.mood_state.as_dict() != before:
            self.pending_reason = self.pending_reason or 'drift'

    # ---------- 输出 ----------
    def _mood_event(self, now):
        self.last_mood_emit = now
        reason, self.pending_reason = self.pending_reason, None
        return dict(v=1, event='persona_mood', t=round(now, 3),
                    payload=dict(self.mood_state.as_dict(), reason=reason or 'drift'))

    def _gesture(self, now):
        return dict(v=1, event='persona_gesture', t=round(now, 3),
                    payload=dict(gesture='step_back', seconds=self.c['persona_retreat_seconds'],
                                 reason='correction'))

    # ---------- 表达 ----------
    def mood(self):
        return self.mood_state.clamped()

    def tone(self):
        m = self.mood()
        if m.energy < 0.35:
            return 'sleepy'
        if m.valence < -0.20:
            return 'deadpan'
        if m.valence >= 0.45 and m.arousal >= 0.60:
            return 'proud'
        if m.valence >= 0.20 and m.arousal < 0.35:
            return 'shy'
        if m.arousal < 0.30:
            return 'sleepy'
        if 0.20 <= m.valence < 0.45:
            return 'sweet'
        return 'bratty' if m.arousal > 0.60 else 'deadpan'

    def speed(self):
        return round(clamp(0.8 + 0.5 * self.mood().arousal, 0.8, 1.3), 2)

    def snapshot(self):
        return dict(mood=self.mood_state.as_dict(), tone=self.tone(), speed=self.speed(),
                    switches=dict(self.switches), sources=list(self.sources[-20:]),
                    load_error=self.load_error, retreating=self.retreat_until > float(self.now()))

    # ---------- 维护 ----------
    def set_switch(self, name, enabled, now=None):
        if name not in self.switches:
            raise ValueError(f'unknown switch: {name}')
        self.switches[name] = bool(enabled)
        self.last_save = -1e9          # 允许立即落盘
        self._save(float(now if now is not None else self.now()))
        return dict(self.switches)

    def reset(self, scope='all'):
        if scope in ('all', 'mood'):
            self.mood_state = Mood()
            self.sources = []
            self.pending_reason = None
            self.focus_since = None
        if scope in ('all', 'switches'):
            self.switches = {'recall': True, 'daily': True}
        self._save(float(self.now()))

    def clear(self):
        try:
            self.path.unlink()
        except OSError:
            pass
        self.reset('all')
