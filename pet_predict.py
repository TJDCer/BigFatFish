"""预测编码：用一阶马尔可夫预测下一状态，并报告预测误差（惊讶）。

对应类脑机制：预测处理——大脑不断预测输入，只对偏差作出反应。
本模块只产出“预测/置信/惊讶”，不改变任何识别阈值与邀请规则。
"""
from collections import defaultdict

UNKNOWN = '未知'


class Predictor:
    def __init__(self, alpha=1.0, surprise_conf=0.6):
        self.alpha = alpha                     # 拉普拉斯平滑
        self.surprise_conf = surprise_conf     # 置信度达到多少才算“被推翻”
        self.counts = defaultdict(lambda: defaultdict(float))
        self.states = set()
        self.last = None
        self.hits = 0
        self.misses = 0
        self.surprises = 0

    # ---------- 预测 ----------
    def _row(self, state):
        row = self.counts.get(state)
        if not row:
            return None, 0.0
        total = sum(row.values()) + self.alpha * max(1, len(self.states))
        best = max(row.items(), key=lambda kv: (kv[1], kv[0]))
        conf = (best[1] + self.alpha) / total
        return best[0], min(1.0, conf)

    def predict(self):
        if self.last is None:
            return None, 0.0
        return self._row(self.last)

    # ---------- 观测 ----------
    def observe(self, activity, t=None):
        """记录一次观测，返回本次的预测误差信息。

        activity 为 None 或 '未知' 时只返回当前预测，不更新统计（未知不是证据）。
        """
        predicted, conf = self.predict()
        result = dict(predicted=predicted, conf=round(conf, 3), actual=activity,
                      surprise=False, next_pred=None, next_conf=0.0)
        if activity is None or activity == UNKNOWN:
            result['next_pred'], result['next_conf'] = predicted, round(conf, 3)
            return result
        if predicted is not None:
            if predicted == activity:
                self.hits += 1
            else:
                self.misses += 1
                if conf >= self.surprise_conf:
                    self.surprises += 1
                    result['surprise'] = True
        self.states.add(activity)
        if self.last is not None:
            self.counts[self.last][activity] += 1.0
        self.last = activity
        result['next_pred'], result['next_conf'] = self._row(activity)
        return result

    # ---------- 统计 ----------
    @property
    def accuracy(self):
        total = self.hits + self.misses
        return None if not total else round(self.hits / total, 3)

    def snapshot(self):
        return dict(accuracy=self.accuracy, hits=self.hits, misses=self.misses,
                    surprises=self.surprises, states=sorted(self.states))

    # ---------- 持久化（可选） ----------
    def to_dict(self):
        return dict(alpha=self.alpha, surprise_conf=self.surprise_conf, last=self.last,
                    counts={a: dict(b) for a, b in self.counts.items()})

    @classmethod
    def from_dict(cls, data):
        obj = cls(alpha=data.get('alpha', 1.0), surprise_conf=data.get('surprise_conf', .6))
        obj.last = data.get('last')
        for a, row in (data.get('counts') or {}).items():
            obj.states.add(a)
            obj.states.update(row)
            for b, c in row.items():
                obj.counts[a][b] = float(c)
        return obj
