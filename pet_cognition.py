"""把类脑组件串成一个对象，供界面以“影子模式”调用。

重要：本模块只观察与记录，**默认不改变任何真实行为**；
`decide()` 返回的策略建议只写日志，除非上层显式启用执行（当前不启用）。
"""
from datetime import datetime
from pathlib import Path
from time import time

from pet_consolidate import Consolidator
from pet_memory import Memory
from pet_metacog import Metacog
from pet_policy import Policy
from pet_predict import Predictor
from pet_salience import Salience


class Brain:
    def __init__(self, base_dir=None, now=time, shadow=True):
        self.now = now
        self.shadow = shadow
        base = Path(base_dir)
        self.memory = Memory(base / 'memory', now=now)
        self.consolidator = Consolidator(self.memory, base / 'prefs', now=now)
        self.predict = Predictor()
        self.salience = Salience()
        self.metacog = Metacog()
        self.policy = Policy(shadow=shadow)
        self.activity = '未知'
        self.last_prediction = None
        self.last_decision = None

    # ---------- 输入 ----------
    def hour(self):
        return datetime.fromtimestamp(self.now()).hour

    def on_activity(self, label):
        if not label:
            return None
        self.activity = label
        out = self.predict.observe(label)
        self.memory.remember('activity', hour=self.hour(), activity=label)
        self.salience.note_event(label, self.now())
        self.last_prediction = out
        return out

    def on_ask(self, iid=None):
        now = self.now()
        decision = self.policy.decide(self.hour(), self.activity, now, allowed=True)
        self.last_decision = decision
        self.memory.remember('ask', iid=iid, hour=self.hour(), activity=self.activity,
                             shadow=bool(decision.get('shadow')))
        self.salience.note_event('ask', now)
        return decision

    def on_rest(self, iid=None):
        self.memory.remember('rest', iid=iid, hour=self.hour(), activity=self.activity)
        self.policy.observe(self.hour(), self.activity, 1, self.now())
        self.salience.note_interaction(self.activity, now=self.now(), corrected=False)

    def on_corrected(self, iid=None):
        self.memory.remember('correction', iid=iid, hour=self.hour(), activity=self.activity)
        self.policy.observe(self.hour(), self.activity, 0, self.now())
        self.salience.note_interaction(self.activity, now=self.now(), corrected=True)

    def on_expired(self, iid=None):
        # 超时不是拒绝：只记录，不学习。
        self.memory.remember('expired', iid=iid, hour=self.hour(), activity=self.activity)
        self.policy.observe(self.hour(), self.activity, None, self.now())

    # ---------- 认知 ----------
    def confidence(self, sensor, calibrated, eyes_known=True):
        pred_conf = (self.last_prediction or {}).get('next_conf')
        return self.metacog.assess(faces=1 if sensor else 0,
                                   eyes=True if eyes_known else None,
                                   calibrated=bool(calibrated),
                                   pred_conf=pred_conf)

    def salience_of(self, kind=None):
        return self.salience.score(kind or self.activity, self.now())

    def line(self, sensor=False, calibrated=False):
        out = self.last_prediction or {}
        pred = out.get('next_pred') or '—'
        conf = out.get('next_conf') or 0.0
        salute = '惊讶' if out.get('surprise') else '平稳'
        sal = self.salience_of()
        meta = self.confidence(sensor, calibrated)
        n = len(self.memory.recall(limit=9999))
        budget = f"{self.policy.updates_today}/{self.policy.daily_update_cap}"
        d = self.last_decision or {}
        action = {'ask': '问', 'wait': '等'}.get(d.get('action'), '—')
        return (f'预测 {pred}({conf:.2f})·{salute}　显著 {sal["score"]:.2f}　'
                f'置信 {meta["confidence"]:.2f}（{Metacog.describe(meta)}）　'
                f'记忆 {n}　预算 {budget}　策略 {action}·影子')

    def snapshot(self):
        return dict(activity=self.activity, prediction=self.last_prediction,
                    salience=self.salience_of(), memory=len(self.memory.ring),
                    policy=self.policy.snapshot(), last_decision=self.last_decision)

    # ---------- 巩固 ----------
    def consolidate(self):
        return self.consolidator.consolidate(self.now())
