"""工作记忆与情景记忆：只记录已发生的事件，回忆必须可追溯到日志。

对应类脑机制：前额叶短时维持（会话环形缓冲）+ 海马情景编码（按天落盘）+ 睡眠期巩固（剪枝）。
设计原则：`recall()` 只返回记录本身，不生成未记录的内容；台词由界面拼接，保证“说过的话都有出处”。
"""
import json
from datetime import datetime, date
from pathlib import Path
from time import time

ROOT = Path(__file__).resolve().parent
DEFAULT_DIR = ROOT / 'memory'

FORBIDDEN = ('image', 'frame', 'photo', 'landmark', 'audio', 'video', 'waveform')


class Memory:
    def __init__(self, directory=None, now=time, keep_days=14, ring_limit=5000):
        self.dir = Path(directory) if directory else DEFAULT_DIR
        self.now = now
        self.keep_days = keep_days
        self.ring_limit = ring_limit
        self.ring = []

    # ---------- 记录 ----------
    def _path(self, day):
        return self.dir / f'{day.isoformat()}.jsonl'

    def remember(self, kind, **fields):
        """记住一件事。字段里不允许出现图像/音频类键，防止顺手把原始数据写进来。"""
        if not isinstance(kind, str) or not kind:
            raise ValueError('kind must be a non-empty string')
        bad = [k for k in fields if any(word in k.lower() for word in FORBIDDEN)]
        if bad:
            raise ValueError(f'refusing to store raw media fields: {bad}')
        epoch = float(self.now())
        record = {'epoch': round(epoch, 3),
                  'wall': datetime.fromtimestamp(epoch).isoformat(timespec='seconds'),
                  'kind': kind}
        record.update(fields)
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            with self._path(date.fromtimestamp(epoch)).open('a', encoding='utf-8') as stream:
                stream.write(json.dumps(record, ensure_ascii=False) + '\n')
        except OSError:
            record['_file_error'] = True
        self.ring.append(record)
        if len(self.ring) > self.ring_limit:
            del self.ring[: len(self.ring) - self.ring_limit]
        return record

    # ---------- 回忆 ----------
    def recall(self, kind=None, seconds=None, limit=20):
        """返回窗口内的记录（最新在前）。只读，不做推断。"""
        now = float(self.now())
        pool = [r for r in self.ring if kind is None or r.get('kind') == kind]
        if seconds is not None:
            pool = [r for r in pool if now - r['epoch'] <= seconds]
        pool.sort(key=lambda r: r['epoch'], reverse=True)
        return pool[:limit]

    def count(self, kind, seconds, now=None):
        end = float(now if now is not None else self.now())
        return sum(1 for r in self.ring
                   if r.get('kind') == kind and end - r['epoch'] <= seconds)

    def since_last(self, kind, now=None):
        end = float(now if now is not None else self.now())
        stamps = [r['epoch'] for r in self.ring if r.get('kind') == kind and r['epoch'] <= end]
        return None if not stamps else end - max(stamps)

    # ---------- 巩固 ----------
    def consolidate(self, now=None):
        """剪掉超过保留期的情景文件；返回统计。"""
        end = float(now if now is not None else self.now())
        cutoff = date.fromtimestamp(end).toordinal() - self.keep_days
        removed, kept = [], 0
        if not self.dir.is_dir():
            return dict(removed=removed, kept=0)
        for path in sorted(self.dir.glob('*.jsonl')):
            try:
                day = date.fromisoformat(path.stem)
            except ValueError:
                continue
            if day.toordinal() < cutoff:
                try:
                    path.unlink()
                    removed.append(path.name)
                except OSError:
                    pass
            else:
                kept += 1
        self.ring = [r for r in self.ring if r['epoch'] >= end - self.keep_days * 86400]
        return dict(removed=removed, kept=kept)
