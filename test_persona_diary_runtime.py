"""人格层运行时：回忆、日结、开关与命令处理的确定性测试。"""
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from pet_persona import Persona
from pet_runtime import PersonaRuntime, handle_command

WALL = datetime(2026, 12, 6, 10, 30).timestamp()      # 上午 10:30，可发回忆
EARLY = datetime(2026, 12, 6, 8, 0).timestamp()       # 9 点前


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.clock = [0.0]
        self.rt = PersonaRuntime(self.dir, now=lambda: self.clock[0], persist=True,
                                 wall=lambda: WALL)

    def tearDown(self):
        self.tmp.cleanup()

    def feed(self, name, t=0.0, **payload):
        self.clock[0] = t
        return self.rt.feed(dict(v=1, event=name, t=t, payload=payload,
                                 interaction_id=payload.get('iid')), t)


class MemoryAndDiary(Base):
    def test_rest_is_remembered_and_recall_works(self):
        self.feed('rest_started', 0, iid='r1')
        self.assertTrue((self.dir / 'memory').is_dir())
        events = self.rt.startup_events()
        self.assertEqual(events[0]['event'], 'persona_recall')
        self.assertIn('休息', events[0]['payload']['text'])
        self.assertEqual(self.rt.startup_events(), [])      # 每天一次

    def test_no_recall_before_nine(self):
        early = PersonaRuntime(self.dir, now=lambda: 0.0, persist=True,
                               wall=lambda: EARLY)
        early.feed(dict(v=1, event='rest_started', t=0, payload={}), 0)
        self.assertEqual(early.startup_events(), [])

    def test_report_reads_logs(self):
        logs = self.dir / 'logs'
        logs.mkdir(parents=True)
        day = '2026-12-06'
        (logs / f'pet-{day}.jsonl').write_text(
            json.dumps({'event': 'focus_segment', 'seconds': 1500}) + '\n', encoding='utf-8')
        events = self.rt.report()
        self.assertEqual(events[0]['event'], 'persona_daily')
        self.assertIn('专注 25 分钟', events[0]['payload']['lines'][0])

    def test_report_without_logs_is_empty_list(self):
        self.assertEqual(self.rt.report()[0]['payload']['lines'], [])


class Switches(Base):
    def test_toggle_persists_and_emits_event(self):
        out = self.rt.set_switch('daily', False, 5)
        self.assertEqual(out[0]['event'], 'persona_switch_changed')
        self.assertFalse(out[0]['payload']['switches']['daily'])
        reloaded = Persona(self.dir / 'persona.json', now=lambda: 0.0)
        self.assertFalse(reloaded.switches['daily'])

    def test_unknown_switch_is_rejected(self):
        out = self.rt.set_switch('nope', True, 0)
        self.assertEqual(out[0]['event'], 'error')

    def test_replay_mode_has_no_diary(self):
        rt = PersonaRuntime(self.dir, now=lambda: 0.0, persist=False,
                            wall=lambda: WALL)
        self.assertEqual(rt.startup_events(), [])
        self.assertEqual(rt.report()[0]['payload']['reason'], 'disabled')


class Commands(Base):
    def test_switch_command(self):
        out = handle_command(self.rt, {'name': 'persona_switch',
                                       'value': {'name': 'recall', 'enabled': False}}, 0)
        self.assertEqual(out[0]['event'], 'persona_switch_changed')
        self.assertFalse(self.rt.persona.switches['recall'])

    def test_invalid_switch_command(self):
        out = handle_command(self.rt, {'name': 'persona_switch', 'value': 'x'}, 0)
        self.assertEqual(out[0]['event'], 'error')

    def test_state_command_returns_switches(self):
        out = handle_command(self.rt, {'name': 'persona_state'}, 0)
        self.assertEqual(out[0]['payload']['switches'],
                         {'recall': True, 'daily': True})

    def test_report_and_recall_commands(self):
        self.feed('rest_started', 0, iid='r1')
        self.assertEqual(handle_command(self.rt, {'name': 'persona_report'}, 1)[0]['event'],
                         'persona_daily')
        self.assertEqual(handle_command(self.rt, {'name': 'persona_recall'}, 2)[0]['event'],
                         'persona_recall')

    def test_no_runtime_returns_empty(self):
        self.assertEqual(handle_command(None, {'name': 'persona_report'}, 0), [])


if __name__ == '__main__':
    unittest.main()
