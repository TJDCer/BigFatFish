"""偏好学习：单臂上下文 Beta 推断（Thompson 采样），默认只做影子决策。

设计要点（与保守方案一致）：
- 只学“这种情境下主动询问被接受的概率”，不学感知阈值；
- 奖励只有两种：接受=1，明确纠正=0；**超时与离开不算奖励**（沉默≠拒绝）；
- 先验来自现有规则，样本少时行为接近现状；
- 支持 shadow 模式：只记录“本来会怎么做”，不改变真实行为；
- 所有计算注入随机源与时钟，便于确定性测试。
"""
from datetime import datetime
from math import exp
from random import Random

PERIODS = ('清晨', '上午', '下午', '傍晚', '夜间')
ACTIVITIES = ('疑似读书', '疑似看屏幕', '其他')

DEFAULT_PRIOR = (2.0, 3.0)      # Beta(2,3) ≈ 0.40，接近“偶尔可问”
MIN_SAMPLES = 6                  # 少于此数只看规则


def period_of(hour):
    if hour < 6:
        return '夜间'
    if hour < 9:
        return '清晨'
    if hour < 12:
        return '上午'
    if hour < 18:
        return '下午'
    if hour < 22:
        return '傍晚'
    return '夜间'


def bucket_of(hour, activity):
    label = activity if activity in ACTIVITIES else '其他'
    return f'{period_of(int(hour) % 24)}|{label}'


class Policy:
    """每个情境一个 Beta 后验；p = 询问被接受的概率。"""

    def __init__(self, prior=DEFAULT_PRIOR, threshold=0.45, explore=0.12,
                 decay_per_day=0.95, shadow=True, rng=None,
                 daily_update_cap=20, max_delta_p=0.15, min_budget_samples=6):
        self.prior = prior
        self.threshold = threshold
        self.explore = explore
        self.decay_per_day = decay_per_day
        self.shadow = shadow
        self.rng = rng or Random()
        self.counts = {}                  # bucket -> [accept, reject]
        self.last_decay = None
        self.decisions = 0
        self.asks = 0
        # 可塑性预算：防止一天之内被几次事件带偏
        self.daily_update_cap = daily_update_cap
        self.max_delta_p = max_delta_p
        self.min_budget_samples = min_budget_samples
        self.updates_today = 0
        self.frozen = set()
        self.day_start = {}
        self.day = None

    # ---------- 基础 ----------
    def _bucket(self, hour, activity):
        key = bucket_of(hour, activity)
        self.counts.setdefault(key, [0.0, 0.0])
        return key

    def _roll_day(self, now):
        """跨天重置预算，并记录当天起始概率用于 Δp 限制。"""
        day = datetime.fromtimestamp(now).date()
        if self.day == day:
            return
        self.day = day
        self.updates_today = 0
        self.frozen.clear()
        self.day_start = {key: self._mean_of(key) for key in self.counts}

    def _mean_of(self, key):
        a, b = self.counts[key]
        return (self.prior[0] + a) / (self.prior[0] + a + self.prior[1] + b)

    def explore_rate(self, hour, activity):
        """好奇驱动：少见情境多探索；显式 explore=0 表示完全关闭探索。"""
        if self.explore <= 0:
            return 0.0
        n = self.samples(hour, activity)
        if n < 3:
            return max(self.explore, 0.25)
        if n < 6:
            return max(self.explore, 0.12)
        return self.explore

    def _decay(self, now):
        """按天把证据往先验方向收缩，避免几周前的偏好永久生效。"""
        day = datetime.fromtimestamp(now).date()
        if self.last_decay is None:
            self.last_decay = day
            return
        days = (day - self.last_decay).days
        if days <= 0:
            return
        factor = self.decay_per_day ** days
        for key, (a, b) in list(self.counts.items()):
            self.counts[key] = [a * factor, b * factor]
        self.last_decay = day

    def posterior(self, hour, activity, now=None):
        if now is not None:
            self._decay(now)
        a, b = self.counts[self._bucket(hour, activity)]
        return self.prior[0] + a, self.prior[1] + b

    def mean(self, hour, activity, now=None):
        a, b = self.posterior(hour, activity, now)
        return a / (a + b)

    def samples(self, hour, activity):
        a, b = self.counts[self._bucket(hour, activity)]
        return int(a + b)

    # ---------- 决策 ----------
    def decide(self, hour, activity, now, allowed=True):
        """返回 {'action': 'ask'|'wait', 'p', 'reason', 'shadow'}。

        allowed=False 表示被显式偏好/番茄钟/冷却挡住，策略不再干预。
        """
        if now is not None:
            self._roll_day(now)
        a, b = self.posterior(hour, activity, now)
        p_sampled = self.rng.betavariate(a, b)
        self.decisions += 1
        if not allowed:
            return dict(action='wait', p=p_sampled, reason='blocked_by_rule', shadow=self.shadow)
        reason = 'rule_allowed'
        if self.samples(hour, activity) >= MIN_SAMPLES:
            reason = 'policy'
        if p_sampled < self.threshold and self.rng.random() >= self.explore_rate(hour, activity):
            return dict(action='wait', p=p_sampled, reason=reason, shadow=self.shadow)
        if p_sampled < self.threshold:
            reason = 'explore'
        self.asks += 1
        return dict(action='ask', p=p_sampled, reason=reason, shadow=self.shadow)

    # ---------- 反馈 ----------
    def observe(self, hour, activity, reward, now=None):
        """reward: 1=接受, 0=明确纠正, None=超时（忽略，不当作拒绝）。

        受可塑性预算限制：每天最多 daily_update_cap 次更新；
        样本足够后，单日概率变化不得超过 max_delta_p，超过即冻结该情境。
        """
        if reward is None:
            return False
        if now is not None:
            self._decay(now)
            self._roll_day(now)
        key = self._bucket(hour, activity)
        if key in self.frozen or self.updates_today >= self.daily_update_cap:
            return False
        start = self.day_start.get(key)
        if start is None:                      # 当天第一次更新时记下起点概率
            start = self._mean_of(key)
            self.day_start[key] = start
        if reward >= 1:
            self.counts[key][0] += 1.0
        else:
            self.counts[key][1] += 1.0
        self.updates_today += 1
        n = int(sum(self.counts[key]))
        if n >= self.min_budget_samples:
            if abs(self._mean_of(key) - start) >= self.max_delta_p:
                self.frozen.add(key)
        return True

    def update_from_event(self, event, hour, activity, now=None):
        """把后端事件翻译成奖励；超时返回 False 表示不学习。"""
        if event == 'rest_started':
            return self.observe(hour, activity, 1, now)
        if event == 'ask_corrected':
            return self.observe(hour, activity, 0, now)
        return False

    # ---------- 报告 ----------
    def snapshot(self):
        return {
            'shadow': self.shadow,
            'decisions': self.decisions,
            'asks': self.asks,
            'threshold': self.threshold,
            'budget': dict(updates_today=self.updates_today, cap=self.daily_update_cap,
                           frozen=sorted(self.frozen)),
            'buckets': {k: dict(mean=round((self.prior[0] + a) / (self.prior[0] + a + self.prior[1] + b), 3),
                                n=int(a + b))
                        for k, (a, b) in sorted(self.counts.items())},
        }
