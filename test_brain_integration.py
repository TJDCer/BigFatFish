"""WP7 集成测试：开启 --brain 只增加观察，且不改变任何可见行为。"""
import json
import random
import shutil
import tempfile
import tkinter as tk
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parent
spec = spec_from_file_location('pet_ui', ROOT / '摄像头桌宠.py')
ui_mod = module_from_spec(spec)
spec.loader.exec_module(ui_mod)

DAY = 1780000000.0


class FakeLink:
    def __init__(self):
        self.started = False
        self.sent = []
        self.events = []
        self.closed = False

    def start(self):
        self.started = True

    def send(self, name, value=None):
        self.sent.append((name, value))

    def poll(self):
        ev, self.events = self.events, []
        return ev

    def close(self):
        self.closed = True


class FakeMic:
    def __init__(self):
        self.running = False
        self.error = None
        self.pending = []

    def start(self):
        self.running = True
        return True

    def stop(self):
        self.running = False

    def drain(self):
        out, self.pending = self.pending, []
        return out


EVENTS = [
    ('ready', {}, None),
    ('state', dict(sensing=True, phase='idle'), None),
    ('camera_status', {'stage': 'calibrated_down'}, None),
    ('activity_changed', {'activity': '疑似读书'}, None),
    ('ask_rest', {'deadline': 105}, 'i1'),
    ('ask_expired', {'reason': 'timeout'}, 'i1'),
    ('activity_changed', {'activity': '疑似看屏幕'}, None),
    ('ask_rest', {'deadline': 110}, 'i2'),
    ('ask_corrected', {'reason': 'user_says_not_drowsy'}, 'i2'),
    ('ask_rest', {'deadline': 120}, 'i3'),
    ('rest_started', {'deadline': 140}, 'i3'),
    ('rest_finished', {}, 'i3'),
]


def run(brain_enabled):
    tmpdir = tempfile.mkdtemp(prefix='brain-it-')
    tmp = type('T', (), {'name': tmpdir})()
    root = tk.Tk()
    link = FakeLink()
    clock = [DAY]
    brain = None
    if brain_enabled:
        from pet_brain import Brain
        brain = Brain(Path(tmp.name), now=lambda: clock[0])
    pet = ui_mod.Pet(root, link, lambda: clock[0], random.Random(7),
                     log_dir=tmp.name, mic_factory=FakeMic,
                     calib_path=Path(tmp.name) / 'calib.json', brain=brain)
    trace = []
    try:
        pet.toggle()          # 只有开启感知后界面才会消费事件
        for name, payload, iid in EVENTS:
            link.events.append(dict(event=name, t=clock[0], payload=payload, interaction_id=iid))
            pet.poll_once()
            trace.append((name, pet.clip, tuple(link.sent)))
        line = pet.brain_var.get()
    finally:
        pet.close()
        try:
            root.destroy()
        except tk.TclError:
            pass
    logs = []
    for path in Path(tmpdir).glob('*.jsonl'):
        logs += [json.loads(x)['event'] for x in path.read_text(encoding='utf-8').splitlines()]
    shutil.rmtree(tmpdir, ignore_errors=True)
    return trace, line, logs


class Equivalence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.off_trace, _, cls.off_logs = run(False)
        cls.on_trace, cls.on_line, cls.on_logs = run(True)

    def test_visible_behaviour_is_identical(self):
        self.assertEqual([(n, c) for n, c, _ in self.off_trace],
                         [(n, c) for n, c, _ in self.on_trace])
        self.assertEqual([s for _, _, s in self.off_trace],
                         [s for _, _, s in self.on_trace])

    def test_brain_logs_only_when_enabled(self):
        self.assertNotIn('brain_enabled', self.off_logs)
        self.assertNotIn('brain_shadow', self.off_logs)
        self.assertIn('brain_enabled', self.on_logs)
        self.assertIn('brain_shadow', self.on_logs)

    def test_brain_line_is_populated(self):
        self.assertIn('预测', self.on_line)
        self.assertIn('影子', self.on_line)

    def test_brain_does_not_add_commands(self):
        off_cmds = [s for _, _, s in self.off_trace][-1]
        on_cmds = [s for _, _, s in self.on_trace][-1]
        self.assertEqual(off_cmds, on_cmds)


if __name__ == '__main__':
    unittest.main()
