"""从本地日志汇总专注统计。只读 logs/pet-YYYY-MM-DD.jsonl，不接触画面或关键点。

专注秒数沿用 pet_log 的定义：番茄钟处于 focusing 且未暂停的累计时间（focus_segment 事件）。
完成轮数取后端的 focus_completed 事件条数。
"""
import json
from datetime import date, timedelta
from pathlib import Path

from pet_log import DEFAULT_DIR

STREAK_MIN_SECONDS = 60       # 当天至少专注一分钟才算“打卡”


def _parse_day(path):
    try:
        return date.fromisoformat(path.stem.removeprefix('pet-'))
    except ValueError:
        return None


def _scan(path):
    seconds, rounds = 0.0, 0
    try:
        lines = path.read_text(encoding='utf-8', errors='replace').splitlines()
    except OSError:
        return 0.0, 0
    for line in lines:
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict):
            continue
        kind = rec.get('event')
        if kind == 'focus_segment':
            try:
                seconds += max(0.0, float(rec.get('seconds') or 0))
            except (TypeError, ValueError):
                pass
        elif kind == 'backend:focus_completed':
            rounds += 1
    return seconds, rounds


def load_stats(log_dir=None, today=None, days=7):
    """返回最近 days 天（旧到新，含今天）的汇总，以及连续打卡天数。"""
    folder = Path(log_dir) if log_dir else DEFAULT_DIR
    today = today or date.today()
    per_day = {}
    if folder.is_dir():
        for path in folder.glob('pet-*.jsonl'):
            day = _parse_day(path)
            if day is not None:
                per_day[day] = _scan(path)
    series = []
    for i in range(days - 1, -1, -1):
        day = today - timedelta(days=i)
        sec, rounds = per_day.get(day, (0.0, 0))
        series.append((day, sec, rounds))
    # 连续天数：从今天往回数；今天还没达标不打断（还有时间），昨天起算
    streak, day = 0, today
    if per_day.get(day, (0.0, 0))[0] < STREAK_MIN_SECONDS:
        day -= timedelta(days=1)
    while per_day.get(day, (0.0, 0))[0] >= STREAK_MIN_SECONDS:
        streak += 1
        day -= timedelta(days=1)
    week = sum(s for _, s, _ in series)
    return dict(days=series, today_seconds=series[-1][1], today_rounds=series[-1][2],
                week_seconds=week, week_avg=week / days, streak=streak,
                best=max(series, key=lambda r: r[1]) if series else None)
