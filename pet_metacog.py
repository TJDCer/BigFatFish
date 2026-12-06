"""元认知：对“自己现在看得有多清楚”给出置信度，并据此决定能不能邀请。

对应类脑机制：元认知监控——不确定时说“不知道”，而不是硬猜。
本模块只做门控：低置信度时不允许发起邀请，也不改变任何视觉判定。
"""

def _clamp(v, low=0.0, high=1.0):
    return max(low, min(high, v))


class Metacog:
    def __init__(self, ask_threshold=0.70, base=0.75, pred_weight=0.20, ceiling=0.95):
        self.ask_threshold = ask_threshold
        self.base = base
        self.pred_weight = pred_weight
        self.ceiling = ceiling

    def assess(self, faces=None, eyes=None, calibrated=False, gap=None, pred_conf=None):
        """返回 {'confidence', 'reason', 'allow_ask', 'hint'}。

        faces：画面中的人脸数；eyes：双眼是否可判（True/False/None）；
        calibrated：是否完成 C/D 校准；gap：距上次有效观测的秒数；
        pred_conf：预测模块的确定性，用作弱证据。
        """
        if faces is not None and faces != 1:
            reason = 'no_face' if faces == 0 else 'multiple_faces'
            return self._result(0.10, reason, '画面里没有一张清楚的正脸')
        if not calibrated:
            return self._result(0.20, 'not_calibrated', '还没完成 C/D 校准')
        if eyes is None:
            return self._result(0.35, 'eyes_unknown', '眼睛没看清')
        if gap is not None and gap > 0.5:
            return self._result(0.30, 'stale', '画面断了，数据过时')
        conf = _clamp(self.base + self.pred_weight * float(pred_conf or 0.0),
                      high=self.ceiling)
        return self._result(conf, 'ok', '')

    def _result(self, conf, reason, hint):
        conf = round(_clamp(conf), 3)
        return dict(confidence=conf, reason=reason, allow_ask=conf >= self.ask_threshold,
                    hint=hint)

    @staticmethod
    def describe(result):
        """给界面用的中文短语。"""
        return {
            'no_face': '没看到你',
            'multiple_faces': '画面里不止一个人',
            'not_calibrated': '还没校准',
            'eyes_unknown': '看不清眼睛',
            'stale': '画面断了',
            'ok': '看得清',
        }.get(result.get('reason', 'ok'), '状态不明')
