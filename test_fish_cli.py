"""End-to-end JSONL transport tests, no webcam or third-party packages."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parent
ENTRY=ROOT/'大肥鱼.py'


def run_cli(records, *extra):
    raw = records if isinstance(records,bytes) else b''.join((json.dumps(r,ensure_ascii=False)+'\n').encode('utf-8') for r in records)
    p=subprocess.run([sys.executable,'-S',str(ENTRY),'--mode','replay','--replay','-',*extra],input=raw,capture_output=True,timeout=8,cwd=ROOT)
    return p.returncode, [json.loads(line.decode('utf-8')) for line in p.stdout.splitlines()]


class CliTests(unittest.TestCase):
    def test_no_site_packages_real_subprocess_bom_and_eof(self):
        code,events=run_cli(b'\xef\xbb\xbf{"type":"cmd","name":"ask","t":0}\n')
        self.assertEqual(code,0)
        self.assertEqual([e['event'] for e in events],['ready','ask_rest'])
        self.assertTrue(all(set(('v','event','t','payload'))<=e.keys() for e in events))
        self.assertTrue(events[-1]['interaction_id'])

    def test_config_and_deadline_tie_priority(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'配置.json';path.write_text('{"focus_seconds":1}',encoding='utf-8')
            code,ev=run_cli([{'type':'cmd','name':'start','t':0},{'type':'tick','t':1},{'type':'cmd','name':'stop','t':1},{'type':'cmd','name':'get_state','t':1}],'--config',str(path))
        self.assertEqual(code,0)
        self.assertEqual([e['event'] for e in ev],['ready','focus_started','timer_stopped','state'])
        self.assertEqual(ev[1]['session_id'],ev[2]['session_id'])
        self.assertEqual(ev[-1]['payload']['phase'],'idle')

    def test_malformed_protocol(self):
        for raw in (b'[]\n',b'\xff\n',b'{"t":NaN,"type":"tick"}',b'{"t":true,"type":"tick"}', b'{"t":-1,"type":"tick"}',b'{"t":2,"type":"tick"}\n{"t":1,"type":"tick"}',b'{"type":"tick"}',b'{"t":0,"type":"cmd","name":"not_a_command"}'):
            with self.subTest(raw=raw):
                code,ev=run_cli(raw)
                self.assertNotEqual(code,0)
                self.assertEqual(ev[-1]['event'],'error')
                self.assertTrue(ev[-1]['payload']['message'])

    def test_invalid_config(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'bad.json'; f.write_text('{"unknown":42}',encoding='utf-8')
            code,ev=run_cli([], '--config',str(f))
            self.assertEqual(code,2)
            self.assertEqual([e['event'] for e in ev],['error'])

    def test_live_stdin_no_frames_sensor_lifecycle(self):
        # Real CLI and subprocess pipes, fake only the device; no biometric data or Windows UI.
        bootstrap = r'''
import runpy,sys,os,types
from pathlib import Path
module=types.ModuleType('fish_camera')
class Camera:
    def __init__(self,debug=False): print('mock camera log (must go to stderr)',flush=True)
    def record(self,s):
        with open(os.environ['TRACE'],'a',encoding='ascii') as f: f.write(s+'\n')
    def start(self): self.record('start')
    def pause(self): self.record('pause')
    def close(self): self.record('close')
    def calibrate(self,v): self.record('calibrate '+v)
    def want_cup(self,b): pass
    def poll(self): return []
module.Camera=Camera
sys.modules['fish_camera']=module
script=sys.argv.pop(1)
runpy.run_path(script,run_name='__main__')
'''
        import threading, queue, os
        with tempfile.TemporaryDirectory() as d:
            cfg=Path(d)/'config.json'; cfg.write_text('{"focus_seconds":0.08,"short_break_seconds":0.09}',encoding='utf-8')
            trace=Path(d)/'trace.txt'
            with subprocess.Popen([sys.executable,'-S','-c',bootstrap,str(ENTRY),'--mode','camera','--config',str(cfg)],cwd=ROOT,
                    stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env={**os.environ,'TRACE':str(trace)}) as p:
                lines=queue.Queue()
                def listen():
                    for line in p.stdout: lines.put(json.loads(line))
                reader=threading.Thread(target=listen,daemon=True); reader.start()
                def send(obj): p.stdin.write((json.dumps(obj)+'\n').encode()); p.stdin.flush()
                def receive(): return lines.get(timeout=4)['event']
                try:
                    self.assertEqual(receive(),'ready')
                    send({'type':'obs','faces':1}); self.assertEqual(receive(),'error')
                    for cmd in [{'name':'calibrate','value':'straight'},{'name':'pause_sensing'},{'name':'start'}]: send(dict(type='cmd',**cmd))
                    self.assertEqual([receive() for _ in range(6)],['calibration_requested','sensing_changed','focus_started','focus_completed','break_started','break_finished'])
                    send({'type':'cmd','name':'resume_sensing'}); self.assertEqual(receive(),'sensing_changed')
                    send({'type':'cmd','name':'quit'}); self.assertEqual(receive(),'bye')
                    self.assertEqual(p.wait(timeout=4),0)
                finally:
                    if p.poll() is None: p.kill(); p.wait(timeout=4)
                    reader.join(timeout=2)
                self.assertIn(b'mock camera log',p.stderr.read())
            self.assertEqual(trace.read_text().splitlines(),['start','calibrate straight','pause','start','close'])

    def test_file_replay_quit_and_unicode(self):
        with tempfile.TemporaryDirectory() as d:
            file=Path(d)/'回放.jsonl'; file.write_text('{"t":0,"type":"cmd","name":"quit"}\n',encoding='utf-8-sig')
            p=subprocess.run([sys.executable,'-S',str(ENTRY),'--mode','replay','--replay',str(file)],capture_output=True,timeout=8,cwd=d)
            self.assertEqual(p.returncode,0,p.stderr)
            self.assertEqual([json.loads(line)['event'] for line in p.stdout.splitlines()],['ready','bye'])


if __name__=='__main__': unittest.main()
