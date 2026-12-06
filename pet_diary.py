"""回忆录与日结：只引用已记录的事实。

机制：每天从情景记忆里挑一条真实事件说一句；日结从 logs/ 汇总数字。
明确不做：不生成未记录的内容、不评价“努力/效率”、不建议、不追问。
"""
import json
from datetime import date, datetime
from pathlib import Path
from time import time

ROOT = Path(__file__).resolve().parent
RECALL_AFTER_HOUR = 9
KINDS = {
    'rest': '{when} 你答应休息，我陪你安静了一会儿',
    'correction': '{when} 你让我安静一点，我记住了',
    'ask': '{when} 我问过你要不要休息',
    'cheer': '{when} 我们碰了个杯',
    'activity': '{when} 我在旁边看着你',
}
PRIORITY = ('rest', 'correction', 'cheer', 'ask', 'activity')
FORBIDDEN_WORDS = ('建议', '应该', '努力', '效率', '加油', '坚持')


class Diary:
    def __init__(self, memory, log_dir=None, persona=None, path=None, now=time):
        self.memory = memory
        self.log_dir = Path(log_dir) if log_dir else ROOT / 'logs'
        self.persona = persona
        self.path = Path(path) if path else ROOT / 'diary.json'
        self.now = now

    # ---------- 开关 ----------
    def enabled(self, which):
        if self.persona is None:
            return True
        try:
            return bool(self.persona.switches.get(which, True))
        except AttributeError:
            return True

    # ---------- 状态 ----------
    def _load(self):
        if not self.path.is_file():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
            return data if isinstance(data, dict) else {}
        except (ValueError, OSError):
            return {}

    def _save(self, data):
        try:
            self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
        except OSError:
            pass

    # ---------- 回忆录 ----------
    def recall(self, now=None):
        now = float(now if now is not None else self.now())
        stamp = datetime.fromtimestamp(now)
        if not self.enabled('recall') or stamp.hour < RECALL_AFTER_HOUR:
            return None
        state = self._load()
        today = stamp.date().isoformat()
        if state.get('last_recall_day') == today:
            return None
        rows = [r for r in self.memory.recall(seconds=48 * 3600, limit=200)
                if r.get('kind') in KINDS]
        if not rows:
            return None
        rows.sort(key=lambda r: PRIORITY.index(r['kind']))
        row = rows[0]
        record_day = date.fromtimestamp(row['epoch'])
        when = datetime.fromtimestamp(row['epoch']).strftime(
            '%H:%M' if record_day == stamp.date() else '昨天 %H:%M')
        text = KINDS[row['kind']].format(when=when)
        state['last_recall_day'] = today
        state['last_recall_text'] = text
        self._save(state)
        return dict(text=text, source=row['kind'], epoch=row['epoch'])

    # ---------- 日结 ----------
    def daily(self, day=None, now=None):
        now = float(now if now is not None else self.now())
        if not self.enabled('daily'):
            return []
        stamp = day or date.fromtimestamp(now)
        path = self.log_dir / f'pet-{stamp.isoformat()}.jsonl'
        if not path.is_file():
            return []
        rows = []
        for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
        focus = sum(float(r.get('seconds') or 0) for r in rows if r.get('event') == 'focus_segment')
        rounds = sum(1 for r in rows if r.get('event') == 'backend:focus_completed')
        invites = sum(1 for r in rows if r.get('event') == 'backend:ask_rest')
        accepted = sum(1 for r in rows if r.get('event') == 'backend:rest_started')
        corrected = sum(1 for r in rows if r.get('event') == 'backend:ask_corrected')
        quiet = [float(r.get('score')) for r in rows
                 if r.get('event') == 'backend:env_noise' and r.get('score') is not None]
        lines = []
        if focus > 0:
            lines.append(f'专注 {int(focus // 60)} 分钟' + (f'，完成 {rounds} 轮' if rounds else ''))
        if invites:
            lines.append(f'我邀请 {invites} 次，你接受 {accepted} 次')
        if corrected:
            lines.append(f'有 {corrected} 次你说先不打扰')
        if quiet:
            lines.append(f'环境安静度平均 {sum(quiet) / len(quiet):.0f}')
        return lines[:5]
