"""Time-based hints for one local camera user (not gaze or intent recognition)."""
from collections import deque
from math import isfinite


class Activity:
    MAX_GAP = 0.5
    POSE_SECONDS = 0.4       # Acquire a new (or changed) sustained posture.
    POSE_GRACE = 0.4         # Preserve a confirmed label during a brief transition.
    BLINK_GRACE = 0.25       # Only when face, head and yaw are still consistent.
    YAW_THRESHOLD = 0.15
    SHAKE_WINDOW = 1.2

    def __init__(self):
        self.last = None
        self._reset()

    def _reset(self):
        self.absent_since = None
        self._clear_pose()
        self.turns = deque(maxlen=3)
        self.shake_until = float('-inf')

    def _clear_pose(self):
        self.candidate = self.candidate_since = None
        self.confirmed = self.confirmed_at = None

    @staticmethod
    def _label(up):
        return '疑似看屏幕' if up else '疑似读书'

    def update(self, t, face_count, yaw, up, closed_s, meditation=None):
        """meditation is an ignored legacy preference, never an observed activity."""
        if not isfinite(t):
            self.__init__()
            return '未知'
        if self.last is None or not 0 < t - self.last <= self.MAX_GAP:
            self._reset()
        self.last = t
        if face_count != 1:
            absent = self.absent_since if face_count == 0 else None
            self._reset()
            if face_count == 0:
                self.absent_since = t if absent is None else absent
                return '可能离座' if t - self.absent_since >= 3 else '未见人脸'
            return '多人入镜' if face_count > 1 else '未知'
        self.absent_since = None
        if closed_s is None or not isfinite(closed_s) or closed_s < 0:
            self._reset()
            return '眼部未看清'
        valid_head = type(up) is bool and yaw is not None and isfinite(yaw)
        if closed_s > 0:
            self.candidate = self.candidate_since = None
            self.turns.clear()
            self.shake_until = float('-inf')
            if (closed_s <= self.BLINK_GRACE and valid_head and abs(yaw) < self.YAW_THRESHOLD
                    and self.confirmed is up and t-self.confirmed_at <= self.BLINK_GRACE):
                return self._label(up)
            self._clear_pose()
            return '持续闭眼' if closed_s >= 2 else '闭眼'
        if not valid_head:
            self._reset()
            return '头姿未确定'
        while self.turns and t - self.turns[0][0] > self.SHAKE_WINDOW:
            self.turns.popleft()
        side = 1 if yaw >= self.YAW_THRESHOLD else -1 if yaw <= -self.YAW_THRESHOLD else 0
        if side and (not self.turns or self.turns[-1][1] != side):
            self.turns.append((t, side))
            if len(self.turns) == 3:
                self.shake_until = t + 0.45
        if t <= self.shake_until or side:
            self._clear_pose()
            return '摇头' if t <= self.shake_until else '侧头'
        if self.confirmed is up:
            self.confirmed_at = t
            self.candidate = self.candidate_since = None
            return self._label(up)
        if self.candidate is not up:
            self.candidate, self.candidate_since = up, t
        if t-self.candidate_since + 1e-9 >= self.POSE_SECONDS:
            self.confirmed, self.confirmed_at = up, t
            self.candidate = self.candidate_since = None
            return self._label(up)
        if self.confirmed is not None and t-self.confirmed_at <= self.POSE_GRACE:
            return self._label(self.confirmed)
        return '平视中' if up else '低头中'
