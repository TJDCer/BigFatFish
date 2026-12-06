"""巩固与遗忘：剪枝旧情景、把反复出现的纠正整理成“偏好提议”。

对应类脑机制：睡眠期巩固 + 突触稳态——白天积累的证据在低活跃时段被压缩成更少、更稳的结构，
同时旧证据衰减，避免几周前的偏好永久生效。

安全边界：提议**不自动生效**；必须用户确认。拒绝后 7 天内不再提同一情境。
"""
import json
from datetime import date
from pathlib import Path
from time import time

from pet_policy import bucket_of, period_of

ROOT = Path(__file__).resolve().parent
DEFAULT_DIR = ROOT / 'prefs'
DECLINE_DAYS = 7
PROPOSAL_TTL_DAYS = 14


class Consolidator:
    def __init__(self, memory, directory=None, now=time,
                 min_count=3, min_days=2, keep_days=14):
        self.memory = memory
        self.dir = Path(directory) if directory else DEFAULT_DIR
        self.now = now
        self.min_count = min_count
        self.min_days = min_days
        self.keep_days = keep_days

    # ---------- 文件 ----------
    def _load(self, name, default):
        path = self.dir / name
        if not path.is_file():
            return default
        try:
            return json.loads(path.read_text(encoding='utf-8'))
        except (ValueError, OSError):
            return default

    def _save(self, name, data):
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            (self.dir / name).write_text(json.dumps(data, ensure_ascii=False, indent=2),
                                         encoding='utf-8')
            return True
        except OSError:
            return False

    # ---------- 证据 ----------
    def _evidence(self, now):
        window = self.keep_days * 86400
        records = self.memory.recall('correction', seconds=window, limit=5000)
        buckets = {}
        for r in records:
            hour = r.get('hour')
            activity = r.get('activity')
            if hour is None:
                continue
            key = bucket_of(int(hour), activity or '其他')
            item = buckets.setdefault(key, dict(count=0, days=set(), hours=set()))
            item['count'] += 1
            item['days'].add(date.fromtimestamp(r['epoch']).toordinal())
            item['hours'].add(int(hour))
        return buckets

    # ---------- 提议 ----------
    def propose(self, now=None):
        now = float(now if now is not None else self.now())
        proposals = self._load('proposals.json', [])
        declined = self._load('declined.json', {})
        accepted = self._load('accepted.json', {})
        pending = {p['bucket'] for p in proposals if p.get('status') == 'pending'}
        evidence = self._evidence(now)
        created = []
        for bucket, item in sorted(evidence.items()):
            if item['count'] < self.min_count or len(item['days']) < self.min_days:
                continue
            if bucket in pending or bucket in accepted:
                continue
            declined_at = declined.get(bucket)
            if declined_at is not None and now - declined_at < DECLINE_DAYS * 86400:
                continue
            pid = f"p{int(now)}-{len(proposals) + 1}"
            proposal = dict(id=pid, bucket=bucket, count=item['count'],
                            days=len(item['days']),
                            status='pending', created=now,
                            expires=now + PROPOSAL_TTL_DAYS * 86400,
                            text=f'最近 {item["count"]} 次在 {bucket.split("|")[0]}'
                                 f'（{bucket.split("|")[1]}）你都不想被打扰，要不要以后先不问你？')
            proposals.append(proposal)
            created.append(proposal)
        if created:
            self._save('proposals.json', proposals)
        return created

    def pending(self, now=None):
        now = float(now if now is not None else self.now())
        return [p for p in self._load('proposals.json', [])
                if p.get('status') == 'pending' and p.get('expires', 0) > now]

    # ---------- 用户决定 ----------
    def accept(self, proposal_id, now=None):
        now = float(now if now is not None else self.now())
        proposals = self._load('proposals.json', [])
        for p in proposals:
            if p['id'] == proposal_id:
                p['status'] = 'accepted'
                accepted = self._load('accepted.json', {})
                accepted[p['bucket']] = now
                self._save('proposals.json', proposals)
                self._save('accepted.json', accepted)
                return p['bucket']
        return None

    def decline(self, proposal_id, now=None):
        now = float(now if now is not None else self.now())
        proposals = self._load('proposals.json', [])
        declined = self._load('declined.json', {})
        accepted = self._load('accepted.json', {})
        for p in proposals:
            if p['id'] == proposal_id:
                p['status'] = 'declined'
                declined[p['bucket']] = now
                self._save('proposals.json', proposals)
                self._save('declined.json', declined)
                return p['bucket']
        return None

    # ---------- 日巩固 ----------
    def consolidate(self, now=None):
        now = float(now if now is not None else self.now())
        pruned = self.memory.consolidate(now)
        created = self.propose(now)
        return dict(memory=pruned, proposals=len(created), pending=len(self.pending(now)))
