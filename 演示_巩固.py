"""演示用：生成 3 天合成的“纠正”记录，跑一次巩固，打印偏好提议。

所有数据都是脚本现造的合成数据，写在本目录的 demo_data/ 下，不碰真实日志。
"""
from datetime import datetime, timedelta
from pathlib import Path

from pet_brain import Brain

ROOT = Path(__file__).resolve().parent
DEMO = ROOT / 'demo_data'


def main():
    day = datetime.now().replace(hour=15, minute=0, second=0, microsecond=0)
    clock = [day.timestamp()]
    brain = Brain(DEMO, now=lambda: clock[0])
    for days_ago in (0, 1, 2):
        clock[0] = (day - timedelta(days=days_ago)).timestamp()
        brain.now = lambda: clock[0]
        brain.memory.now = brain.now
        brain.on_activity('疑似读书')
        brain.on_corrected('demo-1')
    clock[0] = day.timestamp()
    brain.now = lambda: clock[0]
    brain.consolidator.now = brain.now
    brain.memory.now = brain.now
    stats = brain.consolidate()
    print('巩固结果：', stats)
    for p in brain.consolidator.pending(clock[0]):
        print('提议：', p['text'], '｜证据', p['count'], '次 /', p['days'], '天')


if __name__ == '__main__':
    main()
