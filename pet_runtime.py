"""人格层运行时：把后端事件翻译成 persona_* / growth_* 事件。

只追加事件、不改写既有字段；不参与任何邀请判定。
回放时 persist=False：不写用户文件、不产生依赖墙钟的事件，保证逐字节确定性。
"""
from datetime import datetime
from pathlib import Path
from random import Random
from time import time

from fish_config import DEFAULTS
from pet_diary import Diary
from pet_growth import Growth
from pet_lines import Lines
from pet_memory import Memory
from pet_persona import Persona

LINE_EVENTS = {
    'rest_started': 'rest_started',
    'ask_corrected': 'correction',
    'correction': 'correction',
    'focus_completed': 'focus_completed',
    'focus_started': 'focus_started',
    'break_started': 'break_started',
    'pet_stroked': 'pet',
    'pet_spun': 'pet',
}
MEMORY_KINDS = {
    'rest_started': 'rest',
    'ask_corrected': 'correction',
    'correction': 'correction',
    'pet_stroked': 'pet',
    'pet_spun': 'pet',
    'cup_cheers': 'cheer',
}


class PersonaRuntime:
    def __init__(self, base_dir=None, now=None, persist=True, config=None,
                 rng=None, line_gap=60.0, confidence=None, wall=None):
        base = Path(base_dir) if base_dir else Path(__file__).resolve().parent
        cfg = dict(DEFAULTS)
        cfg.update(config or {})
        self.c = cfg
        self.persona = Persona(base / 'persona.json', now=now, config=cfg,
                               persist=persist)
        self.growth = Growth(base / 'growth.json', now=now, config=cfg,
                             persist=persist)
        self.lines = Lines(rng=rng or Random(0))
        self.wall = wall or time
        self.memory = Memory(base / 'memory', now=self.wall) if persist else None
        self.diary = (Diary(self.memory, base / 'logs', persona=self.persona,
                            path=base / 'diary.json', now=self.wall)
                      if persist and self.memory else None)
        self.confidence = confidence
        self.line_gap = line_gap
        self.last_line = None

    # ---------- 事件 ----------
    def feed(self, event, t):
        out = list(self.persona.observe(event, t))
        name = event.get('event') or event.get('name')
        payload = event.get('payload') or {}
        before = self.growth.snapshot()
        if name == 'focus_completed':
            self.growth.on_focus_minutes(self.c['focus_seconds'] / 60.0, t)
        elif name == 'rest_started':
            self.growth.on_rest(t)
        elif name in ('pet_stroked', 'pet_spun'):
            self.growth.on_pet(t)
        after = self.growth.snapshot()
        if (after['satiety'], after['intimacy'], after['level']) != \
                (before['satiety'], before['intimacy'], before['level']):
            out.append(dict(v=1, event='growth_changed', t=round(float(t), 3),
                            payload=dict(satiety=after['satiety'],
                                         intimacy=after['intimacy'],
                                         level=after['level'],
                                         level_name=after['level_name'],
                                         reason=name)))
        if self.memory is not None:
            kind = MEMORY_KINDS.get(name)
            if kind is None and name == 'activity_changed':
                kind = 'activity'
            if kind:
                self.memory.remember(kind, hour=datetime.now().hour,
                                     activity=payload.get('activity'),
                                     iid=event.get('interaction_id'))
        line_event = LINE_EVENTS.get(name)
        if line_event and (self.last_line is None or t - self.last_line >= self.line_gap):
            picked = self.lines.pick(line_event, tone=self.persona.tone(),
                                     level=self._level(t), data=self._data(event))
            if picked:
                self.last_line = t
                out.append(dict(v=1, event='persona_line', t=round(float(t), 3),
                                payload=dict(tone=picked['tone'], level=picked['level'],
                                             text=picked['text'], source_event=name)))
        return out

    def _level(self, t):
        conf = None
        if callable(self.confidence):
            conf = self.confidence(t)
        elif isinstance(self.confidence, (int, float)):
            conf = self.confidence
        if conf is None:
            return 'normal'
        return 'light' if conf >= 0.8 else 'serious' if conf < 0.5 else 'normal'

    def _data(self, event):
        payload = event.get('payload') or {}
        name = event.get('event')
        seconds = (int(self.c['persona_retreat_seconds']) if name in ('ask_corrected', 'correction')
                   else int(self.c['rest_seconds']))
        return dict(minutes=int(self.c['focus_seconds'] // 60),
                    seconds=seconds, count=payload.get('completed'))

    # ---------- 回忆与日结 ----------
    def startup_events(self, force=False):
        if self.diary is None:
            return []
        got = self.diary.recall()
        if not got:
            return []
        return [dict(v=1, event='persona_recall', t=round(float(self.wall()), 3),
                     payload=dict(text=got['text'], source=got['source']))]

    def report(self):
        if self.diary is None:
            return [dict(v=1, event='persona_daily', t=round(float(self.wall()), 3),
                         payload=dict(lines=[], reason='disabled'))]
        lines = self.diary.daily()
        return [dict(v=1, event='persona_daily', t=round(float(self.wall()), 3),
                     payload=dict(lines=lines))]

    def set_switch(self, name, enabled, t=None):
        try:
            switches = self.persona.set_switch(name, enabled, self.wall())
        except ValueError as exc:
            return [dict(v=1, event='error', t=round(float(t or 0), 3),
                         payload=dict(code='invalid_record', message=str(exc)))]
        return [dict(v=1, event='persona_switch_changed', t=round(float(t or 0), 3),
                     payload=dict(switches=switches))]

    def snapshot(self):
        return dict(mood=self.persona.mood().as_dict(), tone=self.persona.tone(),
                    speed=self.persona.speed(), growth=self.growth.snapshot(),
                    switches=dict(self.persona.switches))


def handle_command(runtime, record, t):
    """处理界面发来的 persona_* 命令；不进入核心状态机。"""
    if runtime is None:
        return []
    name = record.get('name')
    value = record.get('value')
    if name == 'persona_switch':
        if not isinstance(value, dict) or value.get('name') not in ('recall', 'daily'):
            return [dict(v=1, event='error', t=round(float(t or 0), 3),
                         payload=dict(code='invalid_record',
                                      message='persona_switch 需要 {"name":"recall|daily","enabled":bool}'))]
        return runtime.set_switch(value['name'], bool(value.get('enabled')), t)
    if name == 'persona_state':
        return [dict(v=1, event='persona_switch_changed', t=round(float(t or 0), 3),
                     payload=dict(switches=dict(runtime.persona.switches)))]
    if name == 'persona_report':
        return runtime.report()
    if name == 'persona_recall':
        return runtime.startup_events(force=True)
    return []
