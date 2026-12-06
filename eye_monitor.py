"""Time-based measurements; no camera, image storage or hardware side effects."""
from collections import deque


class Monitor:
    def __init__(self):
        self.history = deque()
        self.last = self.eye = self.head = None
        self.closed_s = self.down_s = 0.0
        self.latched = False
        self.mode = 'SCREEN'
        self.count = 0

    def toggle(self):
        self.mode = 'READING' if self.mode == 'SCREEN' else 'SCREEN'
        self.head = None
        self.down_s = 0.0

    def update(self, t, closed, down):
        dt = 0 if self.last is None else t - self.last
        continuous = 0 < dt <= 0.5
        if continuous and closed is not None and self.eye is not None:
            self.history.append((self.last, t, self.eye))
        self.closed_s = self.closed_s + dt if continuous and closed is True and self.eye is True else 0.0
        self.down_s = self.down_s + dt if continuous and self.mode == 'SCREEN' and down is True and self.head is True else 0.0
        if closed is False:
            self.latched = False
        if self.closed_s >= 1.5 and not self.latched:
            self.latched = True
            self.count += 1
            print('Long eye closure observed (>=1.5 s)', flush=True)
        self.last, self.eye, self.head = t, closed, down
        cut = t - 60
        while self.history and self.history[0][1] <= cut:
            self.history.popleft()
        valid = shut = 0.0
        for start, end, was_closed in self.history:
            span = end - max(start, cut)
            valid += span
            if was_closed:
                shut += span
        ratio = f'{100 * shut / valid:.0f}%' if valid >= 1 else '--'
        down_target = 2.0  # 屏幕模式的低头提醒秒数
        note = 'LONG EYE CLOSURE' if closed and self.latched else ('Head down' if self.down_s >= down_target else '')
        return [f'Closed now: {self.closed_s:.1f}s   Events: {self.count}  {note}',
                f'Closed (60s): {ratio}   Coverage: {100 * valid / 60:.0f}% ({valid:.1f}s)',
                f'Mode: {self.mode} [M]   Screen head-down: {self.down_s:.1f}/{down_target:.1f}s']
