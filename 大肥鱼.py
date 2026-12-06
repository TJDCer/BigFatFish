"""大肥鱼桌宠：本地 UTF-8 JSONL 后端。加 --help 查看运行方式。"""
import argparse
import contextlib
import itertools
import json
import math
import os
from pathlib import Path
from queue import Queue, Empty
import sys
import threading
import time


class Clock:
    def __init__(self): self.now = 0.0
    def __call__(self): return self.now


def decode(raw, first=False):
    def reject(token): raise ValueError(f'invalid JSON number: {token}')
    value = json.loads(raw.decode('utf-8-sig' if first else 'utf-8'), parse_constant=reject)
    if not isinstance(value, dict): raise ValueError('record must be an object')
    return value


def priority(r):
    return {'quit': 0, 'stop': 1}.get(r.get('name'), 2) if r.get('type') == 'cmd' and isinstance(r.get('name'), str) else 2


def notice(event, t, **payload):
    return dict(v=1, event=event, t=t, payload=payload)


def replay(engine, clock, stream, emit):
    def records():
        last = -1
        for number, raw in enumerate(stream, 1):
            try:
                rec = decode(raw, number == 1)
                t = rec.get('t')
                if type(t) not in (int, float) or not math.isfinite(t) or t < 0 or t < last:
                    raise ValueError('t must be finite, nonnegative and nondecreasing')
                if rec.get('type') not in ('obs','cmd','pointer','tick'): raise ValueError('unknown record type')
                last = t
                yield rec
            except (ValueError, OverflowError) as exc:
                raise ValueError(f'replay line {number}: {exc}') from exc
    for stamp, batch in itertools.groupby(records(), lambda r:r['t']):
        clock.now = stamp
        for record in sorted(batch, key=priority):
            for event in engine.handle(record):
                emit(event)
                if event['event']=='error' and event['payload'].get('code')=='invalid_record': return 2
            if engine.done: return 0
    return 0


def read_stdin(inbox):
    # Own descriptor and buffer: the daemon never holds Python's shared stdin lock.
    try:
        with os.fdopen(os.dup(sys.stdin.fileno()), 'rb') as stream:
            for i, raw in enumerate(stream):
                try:
                    r = decode(raw, i==0)
                    if 't' in r or r.get('type') not in ('cmd','pointer'):
                        raise ValueError('camera stdin accepts untimestamped cmd or pointer only')
                except ValueError as e:
                    r={'type':'error','message':str(e)}
                inbox.put((time.monotonic(),r))
    except (OSError,ValueError) as e:
        inbox.put((time.monotonic(),{'type':'error','message':str(e)}))
    inbox.put((time.monotonic(),{'type':'cmd','name':'quit','_eof':True}))


def live(engine, clock, emit, debug, cfg):
    from fish_camera import Camera
    adapter = Camera(debug=debug)
    inbox=Queue(maxsize=2048)
    start=time.monotonic()
    threading.Thread(target=read_stdin,args=(inbox,),daemon=True,name='fish-stdin').start()
    def dispatch(record):
        before=engine.sensing
        events=engine.handle(record)
        for e in events:
            emit(e)
            if e['event']=='activity_changed' and hasattr(adapter,'set_status'):
                adapter.set_status(str(e['payload'].get('activity', e['payload'].get('label',''))))
        if not engine.done and before != engine.sensing:
            (adapter.start if engine.sensing else adapter.pause)()
        if record.get('type')=='cmd' and record.get('name')=='calibrate' and not any(e['event']=='error' for e in events):
            adapter.calibrate(record['value'])
        if not engine.done: adapter.want_cup(engine.cup_active)
    try:
        if engine.sensing:
            adapter.start()
        while not engine.done:
            batch=[]
            for _ in range(512):
                try: batch.append(inbox.get_nowait())
                except Empty: break
            for r in adapter.poll():
                arrival=time.monotonic()
                sample=r.pop('captured_at',arrival)
                if r.get('type')=='obs' and arrival-sample > cfg['max_gap_seconds']: continue
                batch.append((sample,r))
            # Use individual timestamps for pointer velocity; never accept client-supplied clocks.
            # Commands read at EOF have no special priority over earlier real inputs.
            for ts,r in sorted(batch,key=lambda item:(max(clock.now,item[0]-start),priority(item[1]))):
                clock.now=max(clock.now,ts-start)
                if r['type']=='error':
                    emit(notice('error',clock.now,message=r.get('message','camera error'),fatal=bool(r.get('fatal'))))
                    if r.get('fatal') and engine.sensing: dispatch({'type':'cmd','name':'pause_sensing','t':clock.now})
                else:
                    r.pop('_eof',None)
                    if r['type']=='obs' and engine.sensing and r.get('camera_stage'):
                        emit(notice('camera_status',clock.now,stage=r['camera_stage']))
                    if r['type']=='obs' and engine.sensing and r.get('wave'):
                        emit(notice('hand_wave',clock.now,direction=r.pop('wave')))
                    if r['type']=='obs':
                        gaze = r.pop('gaze',None)
                        if engine.sensing: emit(notice('gaze_sample',clock.now,point=gaze))
                    dispatch({**r,'t':clock.now})
                if engine.done: break
            if not engine.done:
                clock.now=max(clock.now,time.monotonic()-start)
                dispatch({'type':'tick','t':clock.now})
                time.sleep(.015)
    finally:
        adapter.close()
    return 0


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__, add_help=True)
    p.add_argument('--mode',choices=['camera','replay'],default='camera')
    p.add_argument('--replay',metavar='PATH',help='UTF-8 JSONL 回放文件；填 - 表示从标准输入读取')
    p.add_argument('--config',metavar='JSON_PATH')
    p.add_argument('--debug',action='store_true',help='显示摄像头预览窗口与眼部关键点')
    p.add_argument('--no-sense',action='store_true',help='启动时不开摄像头，只运行计时器；收到 resume_sensing 才开启')
    args=p.parse_args(argv)
    # Preserve a private protocol fd. Python and native extensions can now print logs only to stderr.
    with os.fdopen(os.dup(1),'wb',buffering=0) as output:
        os.dup2(2,1)
        def emit(event):
            output.write((json.dumps(event,ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n').encode('utf-8'))
        clock=Clock()
        try:
            if (args.mode=='replay') != (args.replay is not None): raise ValueError('--replay PATH is required only in replay mode')
            from fish_config import load_config
            from fish_core import Engine
            cfg=load_config(args.config)
            engine=Engine(cfg,clock)
            if args.mode=='camera':
                if args.no_sense: engine.sensing=False
                emit(notice('ready',clock(),mode='camera'))
                return live(engine,clock,emit,args.debug,cfg)
            source = contextlib.nullcontext(sys.stdin.buffer) if args.replay=='-' else Path(args.replay).open('rb')
            with source as stream:
                emit(notice('ready',clock(),mode='replay'))
                return replay(engine,clock,stream,emit)
        except BrokenPipeError: return 0
        except KeyboardInterrupt: return 130
        except Exception as e:
            emit(notice('error',clock(),message=f'{type(e).__name__}: {e}'))
            return 2


if __name__=='__main__':
    raise SystemExit(main())
