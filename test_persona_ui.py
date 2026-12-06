"""WP7 界面层：人格面板、台词气泡与退后动作（Tk + 假链接，不碰硬件）。"""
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
    running = False
    error = None

    def start(self):
        return True

    def stop(self):
        pass

    def drain(self):
        return []


def run(persona, events):
    tmp = tempfile.mkdtemp(prefix='persona-ui-')
    root = tk.Tk()
    link = FakeLink()
    clock = [DAY]
    pet = ui_mod.Pet(root, link, lambda: clock[0], random.Random(7),
                     log_dir=tmp, mic_factory=FakeMic,
                     calib_path=Path(tmp) / 'c.json', persona=persona)
    trace = []
    try:
        pet.toggle()
        for name, payload in events:
            link.events.append(dict(event=name, t=clock[0], payload=payload,
                                    interaction_id=payload.get('iid')))
            pet.poll_once()
            trace.append((pet.clip, tuple(link.sent)))
        return trace, pet, root, tmp
    finally:
        pass


BASE = [('ready', {}), ('state', dict(sensing=True, phase='idle')),
        ('activity_changed', {'activity': '疑似读书'})]
PERSONA = [('persona_mood', dict(arousal=.7, valence=.5, energy=.9, focus=.8, reason='rest_started')),
           ('growth_changed', dict(satiety=42, intimacy=18, level=3, level_name='饭搭子',
                                   reason='focus_completed')),
           ('persona_line', dict(tone='proud', level='light', text='这轮 25 分钟没摸鱼',
                                 source_event='focus_completed')),
           ('persona_gesture', dict(gesture='step_back', seconds=3))]


class PersonaUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trace_on, cls.pet_on, cls.root_on, cls.tmp_on = run(True, BASE + PERSONA)
        cls.trace_off, cls.pet_off, cls.root_off, cls.tmp_off = run(False, BASE)

    @classmethod
    def tearDownClass(cls):
        for pet, root, tmp in ((cls.pet_on, cls.root_on, cls.tmp_on),
                               (cls.pet_off, cls.root_off, cls.tmp_off)):
            try:
                pet.close()
            except Exception:
                pass
            try:
                root.destroy()
            except tk.TclError:
                pass
            shutil.rmtree(tmp, ignore_errors=True)

    def test_panel_shows_growth_facts(self):
        text = self.pet_on.persona_var.get()
        self.assertIn('饱食 42', text)
        self.assertIn('亲密 18', text)
        self.assertIn('饭搭子', text)

    def test_line_reaches_bubble(self):
        self.assertEqual(self.pet_on.last_message, '这轮 25 分钟没摸鱼')

    def test_gesture_sets_short_retreat(self):
        self.assertEqual(self.pet_on.transient, 'wait')
        self.assertAlmostEqual(self.pet_on.until - DAY, 3.0, places=1)

    def test_persona_events_do_not_change_commands(self):
        # persona 模式会多一个 persona_state 查询；把它过滤掉后，核心命令必须一致。
        def core(cmds):
            return [tuple(x for x in sent if not str(x[0]).startswith('persona_'))
                    for sent in cmds]
        off_cmds = core([s for _, s in self.trace_off])
        on_cmds = core([s for _, s in self.trace_on[:len(self.trace_off)]])
        self.assertEqual(off_cmds, on_cmds)

    def test_off_mode_ignores_persona_display(self):
        self.assertFalse(self.pet_off.persona_on)
        self.assertEqual(self.pet_off.persona_var.get(), '人格：等待事件')


class Controls(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='persona-ctrl-')
        self.root = tk.Tk()
        self.link = FakeLink()
        self.clock = [DAY]
        self.pet = ui_mod.Pet(self.root, self.link, lambda: self.clock[0], random.Random(7),
                              log_dir=self.tmp, mic_factory=FakeMic,
                              calib_path=Path(self.tmp) / 'c.json', persona=True)
        self.pet.toggle()
        self.pet.poll_once()

    def tearDown(self):
        try:
            self.pet.close()
        except Exception:
            pass
        try:
            self.root.destroy()
        except tk.TclError:
            pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def event(self, name, payload):
        self.link.events.append(dict(event=name, t=self.clock[0], payload=payload))
        self.pet.poll_once()

    def test_buttons_send_switch_commands(self):
        self.pet.toggle_recall()
        self.assertEqual(self.link.sent[-1],
                         ('persona_switch', {'name': 'recall', 'enabled': False}))
        self.pet.toggle_daily()
        self.assertEqual(self.link.sent[-1],
                         ('persona_switch', {'name': 'daily', 'enabled': False}))

    def test_daily_event_renders_bubble(self):
        self.event('persona_daily', {'lines': ['专注 50 分钟，完成 2 轮', '我邀请 3 次，你接受 1 次']})
        self.assertIn('专注 50 分钟', self.pet.msg.get())

    def test_recall_event_renders_bubble(self):
        self.event('persona_recall', {'text': '昨天 15:20 你答应休息，我陪你安静了一会儿'})
        self.assertIn('昨天 15:20', self.pet.msg.get())

    def test_switch_event_updates_buttons(self):
        self.event('persona_switch_changed', {'switches': {'recall': False, 'daily': True}})
        self.assertIn('关', self.pet.recall_button.cget('text'))
        self.assertIn('开', self.pet.daily_button.cget('text'))
        self.assertFalse(self.pet.switches['recall'])

    def test_report_requires_sensing(self):
        self.pet.online = False
        self.pet.today_report()
        self.assertIn('先开启本机感知', self.pet.last_message)


if __name__ == '__main__':
    unittest.main()
