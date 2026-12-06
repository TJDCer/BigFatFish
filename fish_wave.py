"""Camera palm movement in mirrored screen coordinates."""
from collections import deque

class Wave:
    def __init__(self):
        self.points = deque()
        self.ready = 0

    def feed(self, palm, t):
        if palm is None or (self.points and (t-self.points[-1][0] > .25 or t < self.points[-1][0])):
            self.points.clear()
        if palm is None:
            return None
        while self.points and t-self.points[0][0] > .45:
            self.points.popleft()
        self.points.append((t, palm))
        if t < self.ready or len(self.points) < 3:
            return None
        start, p = self.points[0]
        dx, dy = palm[0]-p[0], palm[1]-p[1]
        if t-start < .10 or max(abs(dx),abs(dy)) < .18:
            return None
        self.ready = t+.65
        self.points.clear()
        return ('right' if dx > 0 else 'left') if abs(dx) >= abs(dy) else ('down' if dy > 0 else 'up')
