"""台词选择器：按事件 / 语气 / 等级挑一句，并保证“不重复、不编数”。

规则：
- 同一事件候选 ≥3 条；先按 tone 过滤，再按 level 过滤，缺了就逐级放宽；
- `needs` 缺数据 → 跳过该句（绝不拿默认值凑数）；
- 排除最近 5 条用过的；若全被排除，至少避开最近一条；
- 文本里的 {minutes}/{seconds}/{count} 必须用真实数据渲染。
"""
import json
import re
from collections import deque
from pathlib import Path
from random import Random

DEFAULT_PATH = Path(__file__).resolve().parent / 'persona_lines.json'
PLACEHOLDER = re.compile(r'\{(\w+)\}')


class Lines:
    def __init__(self, path=None, rng=None, recent=5):
        self.path = Path(path) if path else DEFAULT_PATH
        self.rng = rng or Random()
        self.recent = deque(maxlen=max(1, recent))
        self.error = None
        self.items = []
        self._load()

    def _load(self):
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
            if not isinstance(data, list):
                raise ValueError('台词资源必须是数组')
            self.items = [r for r in data if isinstance(r, dict)
                          and {'tone', 'level', 'event', 'text'} <= set(r)]
        except (ValueError, OSError) as exc:
            self.error = str(exc)
            self.items = []

    # ---------- 选择 ----------
    def candidates(self, event, tone=None, level=None, data=None):
        rows = [r for r in self.items if r['event'] == event]
        if tone:
            narrowed = [r for r in rows if r['tone'] == tone]
            rows = narrowed or rows
        if level:
            narrowed = [r for r in rows if r['level'] == level]
            rows = narrowed or rows
        if data is not None or any(r.get('needs') for r in rows):
            rows = [r for r in rows if all(data and data.get(k) is not None
                                           for k in (r.get('needs') or []))]
        return rows

    def pick(self, event, tone=None, level=None, data=None):
        rows = self.candidates(event, tone, level, data)
        if not rows:
            return None
        fresh = [r for r in rows if r['text'] not in self.recent]
        if fresh:
            rows = fresh
        elif len(rows) > 1:
            rows = [r for r in rows if r['text'] != self.recent[-1]]
        row = self.rng.choice(rows)
        self.recent.append(row['text'])
        text = row['text']
        if data:
            try:
                text = text.format(**{k: data[k] for k in PLACEHOLDER.findall(text)})
            except (KeyError, ValueError):
                return None
        return dict(tone=row['tone'], level=row['level'], event=event,
                    text=text, needs=list(row.get('needs') or []))

    def count(self, event=None):
        return sum(1 for r in self.items if event is None or r['event'] == event)
