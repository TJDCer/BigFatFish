"""WP10 验收：5 组回放确定性、开关等价、性能开销。

全部黑箱执行；不写用户状态文件（回放 persist=False）。
"""
import json
import subprocess
import sys
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENTRY = ROOT / '大肥鱼.py'
REPLAYS = ('nod', 'cup', 'gestures', 'pomodoro', 'conflicts')


def run(name, persona=False, repeat=1):
    cmd = [sys.executable, '-B', '-X', 'utf8', str(ENTRY), '--mode', 'replay']
    if persona:
        cmd.append('--persona')
    cmd += ['--replay', str(ROOT / 'replays' / f'{name}.jsonl')]
    start = time.perf_counter()
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8',
                          cwd=ROOT, timeout=60)
    elapsed = (time.perf_counter() - start) / repeat
    return proc, elapsed


def rows(proc):
    return [json.loads(line) for line in proc.stdout.splitlines()]


def without_persona(data):
    out = []
    for row in data:
        if row['event'].startswith(('persona_', 'growth_')):
            continue
        row = json.loads(json.dumps(row))
        if row['event'] == 'ready':
            row['payload'].pop('persona', None)
        out.append(row)
    return out


def main():
    failures = []
    print('== 1. 关闭开关：5 组回放各跑两次，逐字节一致')
    for name in REPLAYS:
        a, _ = run(name)
        b, _ = run(name)
        same = a.stdout == b.stdout
        print(f'  {name:9s} exit={a.returncode} identical={same} lines={len(rows(a))}')
        if not (a.returncode == 0 and same):
            failures.append(f'{name}: off deterministic')

    print('== 2. 开启开关：确定性与“只追加”')
    for name in REPLAYS:
        on1, _ = run(name, persona=True)
        on2, _ = run(name, persona=True)
        off, _ = run(name)
        data = rows(on1)
        extra = [r for r in data if r['event'].startswith(('persona_', 'growth_'))]
        equal = without_persona(data) == rows(off)
        print(f'  {name:9s} deterministic={on1.stdout == on2.stdout} '
              f'equal_after_strip={equal} persona_events={len(extra)}')
        if not (on1.stdout == on2.stdout and equal):
            failures.append(f'{name}: on determinism/equivalence')

    print('== 3. 关闭开关时不出现人格事件')
    for name in REPLAYS:
        off, _ = run(name)
        bad = [r['event'] for r in rows(off) if r['event'].startswith(('persona_', 'growth_'))]
        if bad:
            failures.append(f'{name}: persona events while off {bad}')
    print('  checked', len(REPLAYS), 'replays')

    print('== 4. 性能：回放墙钟开销（取 3 次最快值）')
    for name in ('nod', 'pomodoro'):
        t_off = min(run(name)[1] for _ in range(3))
        t_on = min(run(name, persona=True)[1] for _ in range(3))
        overhead = (t_on - t_off) / t_off * 100
        print(f'  {name:9s} off={t_off * 1000:.0f} ms on={t_on * 1000:.0f} ms '
              f'overhead={overhead:+.1f}%')

    print('== 5. 内存：运行时喂 500 条事件的峰值')
    sys.path.insert(0, str(ROOT))
    from pet_runtime import PersonaRuntime
    tracemalloc.start()
    rt = PersonaRuntime(ROOT, persist=False, now=lambda: 0.0)
    for i in range(500):
        rt.feed(dict(v=1, event='activity_changed', t=i, payload={'activity': '疑似读书'}), i)
    current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    print(f'  peak={peak / 1024:.0f} KiB')

    print()
    if failures:
        print('FAILED:', failures)
        return 1
    print('PASS: 5 组回放关闭/开启均确定性一致，且开启只追加事件')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
