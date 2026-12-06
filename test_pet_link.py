"""Tests are local subprocesses, never physical cameras or desktop windows."""
import json
import os
from pathlib import Path
import sys
import tempfile
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from fish_camera import camera_source
from pet_link import BACKEND, Link


class LinkTests(unittest.TestCase):
    def wait_events(self, link, wanted):
        out = []
        deadline = monotonic() + 5
        while not any(e['event']==wanted for e in out):
            out.extend(link.poll())
            if monotonic() >= deadline:
                self.fail(f'waiting for {wanted}: {out}, log={link.diagnostics}')
            sleep(.005)
        return out

    def test_standalone_camera_source_unchanged_until_overridden(self):
        with patch.dict(os.environ):
            os.environ.pop('FISH_CAMERA_SOURCE',None)
            self.assertEqual(camera_source('http://esp/stream'),'http://esp/stream')
            for value, expected in [('0',0), (' 1 ',1), ('', 'http://esp/stream'), ('http://192.168.4.1:81/stream','http://192.168.4.1:81/stream')]:
                os.environ['FISH_CAMERA_SOURCE'] = value
                self.assertEqual(camera_source('http://esp/stream'), expected)
        self.assertEqual(Link()._command(), [sys.executable,'-X','utf8','-u',str(BACKEND),'--mode','camera'])
        self.assertEqual(Link(debug=True)._command()[-1],'--debug')

    def test_spawn_failure_is_an_offline_event(self):
        link = Link()
        self.assertFalse(link.send('start'))
        with patch('pet_link.subprocess.Popen', side_effect=FileNotFoundError('absent')):
            self.assertFalse(link.start())
        self.assertEqual([e['event'] for e in link.poll()],['offline'])
        link.close(); link.close()

    def test_crashing_child_diagnostics_not_mixed_with_events(self):
        link=Link()
        with patch.object(link,'_command',return_value=[sys.executable,'-X','utf8','-c',
                "import sys;print('不是事件');print('日志(测试)',file=sys.stderr);sys.exit(7)"]):
            try:
                self.assertTrue(link.start())
                events=self.wait_events(link,'offline')
                self.assertEqual([e['event'] for e in events],['error','offline'])
            finally: link.close()
        self.assertIn('日志(测试)', link.diagnostics)
        self.assertEqual(link.proc.returncode,7)
        self.assertFalse(link.send('get_state'))

    def test_real_backend_utf8_commands_and_mock_camera(self):
        # Run real 大肥鱼.py. Only its camera adapter is substituted before import.
        # No production environment-variable backdoor is needed.
        bootstrap = '''
import json,os,runpy,sys,types
from pathlib import Path
mod=types.ModuleType('fish_camera')
class Fake:
    def __init__(self,debug=False): self.record(['init',debug,os.getenv('FISH_CAMERA_SOURCE')])
    def record(self,entry):
        with Path(os.environ['LOG_PATH']).open('a',encoding='utf8') as f:
            f.write(json.dumps(entry,ensure_ascii=False)+'\\n')
    def start(self): self.record('start')
    def pause(self): self.record('pause')
    def close(self): self.record('close')
    def calibrate(self,v): self.record(v)
    def poll(self): return []
    def want_cup(self,v): pass
mod.Camera=Fake
sys.modules['fish_camera']=mod
script=sys.argv.pop(1)
runpy.run_path(script,run_name='__main__')
'''
        with tempfile.TemporaryDirectory() as tmp:
            trace=Path(tmp)/'相机状态.txt'; link=Link('1',debug=True)
            argv=link._command(); argv[1:1]=['-S']; idx=argv.index(str(BACKEND)); argv[idx:idx]=['-c',bootstrap]
            with patch.dict(os.environ,LOG_PATH=str(trace)),patch.object(link,'_command',return_value=argv):
                try:
                    self.assertTrue(link.start()); process=link.proc
                    self.assertTrue(link.start()); self.assertIs(link.proc,process)
                    self.assertEqual(self.wait_events(link,'ready')[0]['payload']['mode'],'camera')
                    for name,v in [('calibrate','straight'),('pause_sensing',None),('resume_sensing',None),('不支持',None),('ask',None),('get_state',None)]:
                        self.assertTrue(link.send(name,v))
                    events=self.wait_events(link,'state')
                    self.assertEqual([e['event'] for e in events],['calibration_requested','sensing_changed','sensing_changed','error','ask_rest','state'])
                    self.assertIn('不支持',events[-3]['payload']['message'])
                    self.assertEqual(events[-2]['interaction_id'],events[-1]['payload']['interaction_id'])
                finally: link.close()
            self.assertEqual(link.proc.returncode,0)
            self.assertEqual([json.loads(line) for line in trace.read_text(encoding='utf8').splitlines()],
                             [['init',True,'1'],'start','straight','pause','start','close'])
            self.assertFalse(link.start()); self.assertFalse(link.send('get_state'))


if __name__=='__main__': unittest.main()
