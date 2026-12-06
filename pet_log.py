"""本地运行日志与专注时间统计。只记录事件与时长，不保存图像、视频或关键点。"""
import json
from datetime import datetime
from pathlib import Path

from fish_runtime import user_dir
ROOT = user_dir()
DEFAULT_DIR = ROOT / 'logs'


def fmt_duration(seconds):
    seconds = max(0, int(round(float(seconds or 0))))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f'{hours}:{minutes:02d}:{secs:02d}'
    return f'{minutes:02d}:{secs:02d}'


class SessionLog:
    """按天追加 JSONL。若日志写入失败，只返回 False，不影响桌宠运行。"""

    KEEP = ('source', 'reason', 'stage', 'activity', 'phase', 'enabled',
            'pose', 'code', 'message', 'mode', 'seconds')

    def __init__(self, directory=None, clock=None):
        self.dir = Path(directory) if directory else DEFAULT_DIR
        self.clock = clock
        self.day = datetime.now().date()
        self.path = self._path(self.day)
        self.focus_total = 0.0
        self._load_today()

    def _path(self, day):
        return self.dir / f'pet-{day.isoformat()}.jsonl'

    def _load_today(self):
        total = 0.0
        if not self.path.is_file():
            self.focus_total = 0.0
            return
        for line in self.path.read_text(encoding='utf-8', errors='replace').splitlines():
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if rec.get('event') == 'focus_segment':
                try:
                    total += float(rec.get('seconds') or 0)
                except (TypeError, ValueError):
                    continue
        self.focus_total = total

    def _roll(self):
        today = datetime.now().date()
        if today == self.day:
            return
        self.day, self.path = today, self._path(today)
        self.focus_total = 0.0
        self._load_today()

    def event(self, kind, t=None, **fields):
        self._roll()
        safe = {k: v for k, v in fields.items() if k in self.KEEP or k in ('iid', 'sid', 'name', 'value')}
        rec = {'wall': datetime.now().astimezone().isoformat(timespec='seconds'), 'event': kind}
        if t is not None:
            try:
                rec['t'] = round(float(t), 3)
            except (TypeError, ValueError):
                pass
        rec.update(safe)
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            with self.path.open('a', encoding='utf-8') as stream:
                stream.write(json.dumps(rec, ensure_ascii=False) + '\n')
        except OSError:
            return False
        return True

    def add_focus(self, seconds, reason='', t=None, session=None):
        seconds = max(0.0, float(seconds))
        if seconds <= 0:
            return 0.0
        self.focus_total += seconds
        self.event('focus_segment', t=t, seconds=round(seconds, 1),
                   reason=reason, sid=session)
        return seconds


class FocusTracker:
    """专注时间 = 番茄钟处于 focusing 且未暂停的累计秒数。

    微休息会暂停番茄钟，所以这段不计入专注；正式休息与待机也不计入。
    页面重建或后端重连只影响显示，不影响已在日志中结算的时长。
    """

    def __init__(self, log, clock):
        self.log, self.clock = log, clock
        self.phase = 'idle'
        self.paused = False
        self.session = None
        self.since = None

    def _close(self, now, reason):
        if self.since is None:
            return 0.0
        seconds = max(0.0, now - self.since)
        self.since = None
        return self.log.add_focus(seconds, reason=reason, t=now, session=self.session)

    def update(self, phase, paused, session, now):
        """Only focusing-without-pause accrues time; any other state closes the segment."""
        active = phase == 'focusing' and not paused
        changed = phase != self.phase or bool(paused) != self.paused or session != self.session
        if not changed:
            self.phase, self.paused, self.session = phase, bool(paused), session
            return
        if not active:
            if paused and phase == 'focusing':
                reason = 'paused'
            elif phase in ('short_break', 'long_break'):
                reason = 'break'
            elif phase == 'idle':
                reason = 'stop'
            else:
                reason = 'paused'
            self._close(now, reason)          # closes the previous session before reassignment
            self.phase, self.paused, self.session = phase, bool(paused), session
            return
        if self.since is not None and session != self.session:
            self._close(now, 'session_changed')
        elif self.since is not None:
            self.phase, self.paused, self.session = phase, bool(paused), session
            return
        self.phase, self.paused, self.session = phase, bool(paused), session
        if self.since is None:
            self.since = now
            self.log.event('focus_started_log', t=now, sid=session)

    def running(self, now):
        return 0.0 if self.since is None else max(0.0, now - self.since)

    def today(self, now):
        return self.log.focus_total + self.running(now)

    def close(self, now, reason='app_close'):
        self._close(now, reason)
