"""Threaded UTF-8 JSONL bridge between the Tk desktop pet and its local backend.

Use from one UI thread: start once, send commands, poll periodically, close on exit.
The bridge never opens a camera itself. GUI calls do not wait for JSON or device I/O.
"""
from collections import deque
import json
import math
import os
from pathlib import Path
from queue import Empty, Full, Queue, SimpleQueue
import subprocess
import sys
from threading import Event, Lock, Thread
from time import monotonic

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / '大肥鱼.py'


class Link:
    def __init__(self, source='0', debug=False, config=None, sense=True):
        self.source = str(source)
        self.debug = bool(debug)
        self.config = str(config) if config else None
        self.sense = bool(sense)
        self.proc = None
        self._closed = False
        self._out = SimpleQueue()
        self._in = Queue(maxsize=256)
        self._writers_done = Event()
        self._offline = Event()
        self._threads = []
        self._started_at = monotonic()
        self._log = deque(maxlen=12)
        self._log_lock = Lock()

    def _command(self):
        argv = ([sys.executable, '--backend', '--mode', 'camera'] if getattr(sys, 'frozen', False)
                else [sys.executable, '-X', 'utf8', '-u', str(BACKEND), '--mode', 'camera'])
        if self.config:
            argv += ['--config', self.config]
        if not self.sense:
            argv.append('--no-sense')
        return argv + (['--debug'] if self.debug else [])

    @property
    def diagnostics(self):
        """Last few stderr lines only, for a local debug panel. Never protocol events."""
        with self._log_lock:
            return tuple(self._log)

    def _local(self, name, message, code):
        self._out.put(dict(v=1, event=name, t=monotonic()-self._started_at,
                           payload=dict(code=code, message=message)))

    def start(self):
        if self._closed or self._offline.is_set():
            return False
        if self.proc is not None:
            return self.proc.poll() is None
        self._started_at = monotonic()
        try:
            self.proc = subprocess.Popen(self._command(), cwd=ROOT, env={**os.environ, 'FISH_CAMERA_SOURCE': self.source},
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                         shell=False, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except (OSError, ValueError) as exc:
            self._offline.set()
            self._local('offline', f'本地后端未能启动：{exc}', 'spawn_failed')
            return False
        for fn in (self._read_events, self._read_stderr, self._write_commands):
            thread = Thread(target=fn, daemon=True, name='fish-link-'+fn.__name__)
            self._threads.append(thread)
            thread.start()
        return True

    def _read_events(self):
        proc = self.proc
        saw_bye = False
        try:
            with proc.stdout as stream:
                for line in stream:
                    try:
                        e = json.loads(line.decode('utf-8'))
                        if not (isinstance(e, dict) and type(e.get('v')) is int and e['v']==1 and
                                isinstance(e.get('event'), str) and isinstance(e.get('payload'), dict) and
                                type(e.get('t')) in (int,float) and math.isfinite(e['t'])):
                            raise ValueError('不是 v1 事件')
                        self._out.put(e)
                        saw_bye |= e['event']=='bye'
                    except (UnicodeError, ValueError, OverflowError) as exc:
                        self._local('error', f'无效后端消息：{exc}', 'protocol_error')
        except (OSError, ValueError):
            pass
        finally:
            self._offline.set()
            self._writers_done.set()
            if not self._closed and not saw_bye:
                self._local('offline', '与本地后端断开，请查看诊断或重新启动联动版。', 'backend_disconnected')

    def _read_stderr(self):
        try:
            with self.proc.stderr as stream:
                for line in stream:
                    with self._log_lock:
                        self._log.append(line.decode('utf-8', errors='replace').strip()[-500:])
        except (OSError, ValueError):
            pass

    def _write_commands(self):
        try:
            with self.proc.stdin as stream:
                while not self._writers_done.is_set():
                    try:
                        data = self._in.get(timeout=.1)
                    except Empty:
                        continue
                    if data is None:
                        break
                    stream.write(data)
                    stream.flush()
        except (ValueError, OSError) as exc:
            if not self._closed:
                self._local('error', f'后端输入已关闭：{exc}', 'write_failed')

    def send(self, name, value=None):
        if not isinstance(name, str) or not name:
            raise ValueError('command name must be a nonempty string')
        obj = {'type':'cmd', 'name':name}
        if value is not None:
            obj['value'] = value
        return self._send_record(obj)

    def pointer(self, **fields):
        """Optional raw pointer input from the pet window (no global mouse hook)."""
        return self._send_record({**fields, 'type':'pointer'})

    def _send_record(self, obj):
        if self._closed or self.proc is None or self._offline.is_set() or self.proc.poll() is not None:
            return False
        line = (json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(',',':'))+'\n').encode('utf-8')
        try:
            self._in.put_nowait(line)
            return True
        except Full:
            self._local('error', '后端输入队列已满，本次输入未发送。', 'link_busy')
            return False

    def poll(self):
        events = []
        while True:
            try:
                events.append(self._out.get_nowait())
            except Empty:
                return events

    def close(self):
        if self._closed:
            return
        self._closed = True
        proc = self.proc
        if proc is None:
            return
        if proc.poll() is None:
            # Discard pending UI gestures on shutdown; quit asks backend to reap its camera.
            try:
                while True: self._in.get_nowait()
            except Empty:
                pass
            self._in.put_nowait(b'{"type":"cmd","name":"quit"}\n')
            self._in.put_nowait(None)
            try:
                proc.wait(timeout=2.5)
            except subprocess.TimeoutExpired:
                if os.name == 'nt':
                    # Only our still-running backend and its camera worker, never all Python.
                    try:
                        subprocess.run(['taskkill','/PID',str(proc.pid),'/T','/F'], capture_output=True,
                                       timeout=2, creationflags=subprocess.CREATE_NO_WINDOW, shell=False)
                    except (subprocess.TimeoutExpired, OSError):
                        pass
                if proc.poll() is None:
                    proc.kill()
                proc.wait(timeout=2)
        self._writers_done.set()
        for thread in self._threads:
            thread.join(timeout=.4)
