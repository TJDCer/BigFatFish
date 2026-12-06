"""Experimental webcam gaze estimate; calibration is session-local."""


def eye_features(face):
    if len(face) < 478:
        return None
    values = []
    for a, b, top, bottom, iris in ((33,133,159,145,468),(362,263,386,374,473)):
        p, q = face[a], face[b]
        dx, dy = q.x-p.x, q.y-p.y
        width2 = dx*dx+dy*dy
        if width2 < 1e-6:
            return None
        width = width2**.5
        if abs((face[bottom].x-face[top].x)*(-dy)+(face[bottom].y-face[top].y)*dx)/width2 < .10:
            return None  # blink / closed eye
        rx, ry = face[iris].x-p.x, face[iris].y-p.y
        values.append(((rx*dx+ry*dy)/width2, (rx*(-dy)+ry*dx)/width2))
    # Both eye corner pairs run from image left to image right.
    return [(values[0][0]+values[1][0])/2, (values[0][1]+values[1][1])/2]


def solve(rows, targets):
    matrix = [[sum(r[i]*r[j] for r in rows) for j in range(3)] +
              [sum(r[i]*y for r,y in zip(rows,targets))] for i in range(3)]
    for i in range(3):
        pivot = max(range(i,3),key=lambda k:abs(matrix[k][i]))
        matrix[i],matrix[pivot] = matrix[pivot],matrix[i]
        if abs(matrix[i][i]) < 1e-9:
            raise ValueError('眼部变化不足，请保持头部稳定并注视各个目标后重新校准。')
        scale = matrix[i][i]
        matrix[i] = [v/scale for v in matrix[i]]
        for k in range(3):
            if k != i:
                scale = matrix[k][i]
                matrix[k] = [a-scale*b for a,b in zip(matrix[k],matrix[i])]
    return [matrix[i][3] for i in range(3)]


class GazeMap:
    def fit(self, samples):
        rows = [[1.,*feature] for feature,target in samples]
        self.x = solve(rows,[target[0] for feature,target in samples])
        self.y = solve(rows,[target[1] for feature,target in samples])

    def predict(self, feature):
        row = [1.,*feature]
        return tuple(max(0.,min(1.,sum(a*b for a,b in zip(coeff,row)))) for coeff in (self.x,self.y))


class GazeOverlay:
    def __init__(self, root, clock, bounds, report):
        import tkinter as tk
        self.clock, self.bounds, self.report = clock, bounds, report
        self.window = tk.Toplevel(root)
        self.window.overrideredirect(True)
        self.window.attributes('-topmost', True)
        self.window.configure(bg='#010203')
        try:
            self.window.attributes('-transparentcolor','#010203')
        except tk.TclError:
            pass
        self.canvas = tk.Canvas(self.window,width=280,height=90,bg='#010203',highlightthickness=0)
        self.canvas.pack()
        self.window.bind('<Escape>',lambda e:self.close())
        self.targets = [(.5,.5),(.12,.15),(.88,.15),(.88,.85),(.12,.85)]
        self.samples = []
        self.stage = 0
        self.since = clock()
        self.last = clock()
        self.model = GazeMap()
        self.smooth = None
        self.closed = False
        self.draw(self.targets[0], '请注视圆点，保持头部稳定 1/5')

    def draw(self, point, text=''):
        left,top,right,bottom = self.bounds
        x,y = left+point[0]*(right-left),top+point[1]*(bottom-top)
        wx = min(max(left,int(x)-140),right-280)
        wy = min(max(top,int(y)-15),bottom-90)
        self.window.geometry(f'280x90{wx:+d}{wy:+d}')
        self.canvas.delete('all')
        self.canvas.create_oval(x-wx-9,y-wy-9,x-wx+9,y-wy+9,fill='#36e5df',outline='white',width=2)
        if text:
            self.canvas.create_text(140,55,text=text,fill='white',width=270)

    def feed(self, feature):
        if self.closed:
            return
        now = self.clock()
        if feature is None:
            self.since = now
            self.window.withdraw()
            return
        self.last = now
        self.window.deiconify()
        if self.stage < 5:
            elapsed = now-self.since
            if elapsed > 1:
                self.samples.append((feature,self.targets[self.stage]))
            self.draw(self.targets[self.stage], f'请注视圆点，保持头部稳定 {self.stage+1}/5')
            if elapsed >= 2.5:
                self.stage += 1
                self.since = now
                if self.stage == 5:
                    try:
                        self.model.fit(self.samples)
                    except ValueError as exc:
                        self.report(str(exc)); self.close()
        else:
            p = self.model.predict(feature)
            self.smooth = p if self.smooth is None else tuple(.25*a+.75*b for a,b in zip(p,self.smooth))
            self.draw(self.smooth)

    def tick(self, enabled):
        if not self.closed and (not enabled or self.clock()-self.last > .5):
            self.window.withdraw()
            self.smooth = None
            self.since = self.clock()

    def close(self):
        if not self.closed:
            self.closed = True
            self.window.destroy()
