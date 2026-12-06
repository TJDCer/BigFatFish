import unittest
from pet_brain import Brain
from pet_runtime import PersonaRuntime

class CompanionIntegration(unittest.TestCase):
    def test_correction_button_and_feedback(self):
        b = Brain(clock=lambda: 10)
        b.kind, b.iid, b.activity = 'ask', 'i1', '疑似读书'
        self.assertEqual(b.action('not_now'), ('cmd', 'not_now', '疑似读书'))
        self.assertIn('not_now', [x.id for r in b._buttons() if isinstance(r, list) for x in r])
        b.on_event({'event':'ask_corrected', 't':10, 'payload':{}})
        self.assertIsNone(b.kind)
        self.assertIsNone(b.action('not_now'))

    def test_growth_and_persona_share_backend_events(self):
        r = PersonaRuntime(now=lambda:1000, persist=False)
        before = r.snapshot()['growth']
        events = r.feed({'event':'focus_completed', 'payload':{}}, 1000)
        after = r.snapshot()['growth']
        self.assertGreater(after['satiety'], before['satiety'])
        self.assertIn('growth_changed', [e['event'] for e in events])
        events = r.feed({'event':'ask_corrected', 'payload':{}}, 1100)
        self.assertIn('persona_line', [e['event'] for e in events])
