"""环境噪声测量：只算电平与时长，不录音、不落盘、不做语音识别。

NoiseMeter 是纯计算，可用合成 dB 序列测试；MicNoise 才接触麦克风。
"""
import json
from collections import deque
from datetime import datetime
from math import isfinite, log10, floor, sqrt
from pathlib import Path
from statistics import median
from threading import Lock
from time import monotonic

WINDOW_S = 300.0          # 五分钟滚动窗口
BASELINE_S = 30.0         # 个人安静基线时长
BURST_DB = 8.0            # 高出基线的突发事件阈值
MIN_COVERAGE = 0.8        # 低于此覆盖率不给分
QUIET_ANCHOR_DB = 32.0    # 安静房间的粗略锚点：基线时段按 32 dB(A) 估
ROOT = Path(__file__).resolve().parent
CALIBRATION_FILE = ROOT / 'noise_calibration.json'


# 学习环境分级：以 dB(A) 近似值为准，参考 WHO 教室 35 dB(A) 与 ANSI S12.60。
BANDS = (
    (35, '很安静', '图书馆 / 深夜卧室', '适合深度阅读与记忆'),
    (40, '安静', '安静办公室 / 冰箱低鸣', '适合大多数学习任务'),
    (45, '略高于教室标准', '图书馆轻声交谈 / 安静住宅区', '一般：连续一小时以上容易疲劳'),
    (55, '中等', '普通交谈 / 临街房间', '容易分心，建议耳塞或稳定白噪音'),
    (65, '偏吵', '吸尘器 / 繁忙街道', '明显干扰阅读与记忆，建议换地方'),
    (75, '吵', '地铁进站 / 闹市', '不适合需要专注的学习'),
    (999, '很吵', '拖拉机 / 飞机起飞附近（100+）', '难以持续专注'),
)


def load_calibration(path=None):
    target = Path(path) if path else CALIBRATION_FILE
    if not target.is_file():
        return None
    try:
        info = json.loads(target.read_text(encoding='utf-8'))
    except (ValueError, OSError):
        return None
    if not isinstance(info, dict) or 'offset' not in info:
        return None
    return info


def save_calibration(offset, anchor=QUIET_ANCHOR_DB, path=None, allow_overwrite=False):
    """一次性校准：默认不允许覆盖，避免实际使用中反复“重测”而失真。"""
    target = Path(path) if path else CALIBRATION_FILE
    if target.exists() and not allow_overwrite:
        raise FileExistsError('环境校准已完成，不能重复校准')
    info = dict(offset=round(float(offset), 3), anchor_db=float(anchor),
                done_at=datetime.now().astimezone().isoformat(timespec='seconds'))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding='utf-8')
    return info


def describe_spl(db):
    """把近似 dB(A) 映射到档位、类比与学习建议；超出范围按最高档处理。"""
    for limit, label, analogy, verdict in BANDS:
        if db <= limit:
            return dict(label=label, analogy=analogy, verdict=verdict, limit=limit)
    return dict(label=BANDS[-1][1], analogy=BANDS[-1][2], verdict=BANDS[-1][3], limit=999)


def describe_relative(diff):
    """未校准时只能和基线比，不能冒充绝对分贝。"""
    if diff <= 3:
        return '与基线相当'
    if diff <= 8:
        return '略高于基线'
    if diff <= 15:
        return '明显高于基线'
    return '远高于基线'


def db_to_power(db):
    return 10 ** (db / 10.0)


def power_to_db(power):
    return 10.0 * log10(max(power, 1e-18))


class NoiseMeter:
    def __init__(self, baseline_s=BASELINE_S, burst_db=BURST_DB,
                 min_coverage=MIN_COVERAGE, window_s=WINDOW_S, spl_offset=None):
        self.baseline_s = baseline_s
        self.burst_db = burst_db
        self.min_coverage = min_coverage
        self.window_s = window_s
        self.samples = deque()          # (t, db) 1 Hz
        self.baseline = None
        self._baseline = []             # (t, db)
        self._baseline_from = None
        self.started_at = None
        self.spl_offset = spl_offset

    # ---------- 采样 ----------
    def begin_baseline(self, t):
        self.baseline = None
        self._baseline = []
        self._baseline_from = t
        self.started_at = t
        self.samples.clear()

    def reset(self):
        self.baseline = None
        self._baseline = []
        self._baseline_from = None
        self.started_at = None
        self.spl_offset = spl_offset
        self.samples.clear()

    def feed(self, t, db):
        if not isfinite(t) or not isfinite(db) or db > 0:
            return False
        if self.started_at is None:
            self.started_at = t
        if self._baseline_from is not None and self.baseline is None:
            self._baseline.append((t, db))
            if (t - self._baseline_from >= self.baseline_s and len(self._baseline) >= 10):
                self.baseline = median(v for _, v in self._baseline)
        self.samples.append((t, db))
        cutoff = t - self.window_s
        while self.samples and self.samples[0][0] < cutoff:
            self.samples.popleft()
        return True

    @property
    def baseline_ready(self):
        return self.baseline is not None

    def spl_estimate(self, t):
        """返回 (均值, 峰值, 来源)。

        已用手机校准：'calibrated'，误差取决于摆放与频响（约 ±3–5 dB）。
        未校准：'anchored'，把自己校准时的安静房间当作 32 dB(A) 锚点，
        再用同一会话内的相对差值推算；麦克风增益不变时较稳，换房间/改增益要重测。
        用差值而不是固定 dBFS 偏移，是因为后者依赖每个麦克风的灵敏度与系统增益。
        """
        s = self.stats(t)
        if s['leq'] is None:
            return None, None, 'none'
        if self.spl_offset is not None:
            return (s['leq'] + self.spl_offset, s['lmax'] + self.spl_offset, 'calibrated')
        if not self.baseline_ready:
            return None, None, 'anchored'
        base = QUIET_ANCHOR_DB
        return (base + (s['leq'] - self.baseline),
                base + (s['lmax'] - self.baseline), 'anchored')

    @property
    def last_db(self):
        return self.samples[-1][1] if self.samples else None

    @property
    def baseline_verdict(self):
        """基线是否可用于评分：过低（无输入）或过高（增益大/环境吵）都要提示。"""
        if not self.baseline_ready:
            return None
        if self.baseline < -85:
            return 'low'
        if self.baseline > -30:
            return 'loud'
        return 'ok'

    def baseline_progress(self, t):
        if self._baseline_from is None or self.baseline_ready:
            return 1.0
        return min(1.0, max(0.0, (t - self._baseline_from) / self.baseline_s))

    # ---------- 统计 ----------
    def _window(self, t):
        limit = t - self.window_s
        return [(s, v) for s, v in self.samples if s >= limit]

    def _per_second(self, t):
        """按整秒取最大值，用于统计突发；缺口不补值。"""
        buckets = {}
        for s, v in self._window(t):
            key = floor(s)
            if key not in buckets or v > buckets[key]:
                buckets[key] = v
        return buckets

    def _bursts(self, t):
        if not self.baseline_ready:
            return 0
        limit = self.baseline + self.burst_db
        buckets = self._per_second(t)
        count, run = 0, 0
        last = None
        for key in sorted(buckets):
            loud = buckets[key] >= limit
            contiguous = last is not None and key - last == 1
            if loud:
                if not contiguous:
                    run = 0
                run += 1
            else:
                if run >= 1:
                    count += 1
                run = 0
            last = key
        if run >= 1:
            count += 1
        return count

    def stats(self, t):
        window = self._window(t)
        elapsed = max(1.0, min(self.window_s, t - self.started_at)) if self.started_at is not None else 1.0
        values = [v for _, v in window]
        if window:
            leq = power_to_db(sum(db_to_power(v) for v in values) / len(values))
            lmax = max(values)
            l50 = median(values)
            ordered = sorted(values)
            q1 = ordered[len(ordered) // 4]
            q3 = ordered[(len(ordered) * 3) // 4]
            iqr = max(0.0, q3 - q1)
        else:
            l50, iqr, leq, lmax = None, 0.0, None, None
        seconds = len({floor(s) for s, _ in window})
        coverage = min(1.0, seconds / elapsed)
        return dict(l50=l50, leq=leq, lmax=lmax, iqr=iqr, bursts=self._bursts(t),
                    coverage=coverage, seconds=seconds, elapsed=elapsed)

    def score(self, t):
        s = self.stats(t)
        if not self.baseline_ready or s['leq'] is None or s['coverage'] < self.min_coverage:
            return dict(ok=False, reason='baseline' if not self.baseline_ready else
                        'coverage' if s['coverage'] < self.min_coverage else 'data', **s)
        # 平均（能量平均）决定底噪水平；峰值只对“明显突起”扣分，避免一声关门毁掉整段。
        level = max(0.0, min(100.0, 100.0 - (s['leq'] - self.baseline) * 5.0))
        steady = max(0.0, min(100.0, 100.0 - s['iqr'] * 20.0))
        peak = max(0.0, min(100.0, 100.0 - max(0.0, s['lmax'] - self.baseline - 20.0) * 4.0))
        per_minute = s['bursts'] / max(s['elapsed'] / 60.0, 1e-6)
        burst = max(0.0, min(100.0, 100.0 - 25.0 * per_minute))
        value = round(0.45 * level + 0.25 * steady + 0.15 * peak + 0.15 * burst)
        return dict(ok=True, score=int(value), level=round(level), steady=round(steady),
                    peak=round(peak), burst=round(burst), per_minute=round(per_minute, 2), **s)


class MicNoise:
    """懒加载 sounddevice；只把 1 秒平均电平交给 NoiseMeter。"""

    def __init__(self, samplerate=16000, blocksize=1600):
        self.samplerate = samplerate
        self.blocksize = blocksize
        self.stream = None
        self.error = None
        self._lock = Lock()
        self._pending = deque()       # (t, power)
        self._running = False

    @property
    def running(self):
        return self._running and self.stream is not None

    def start(self):
        if self._running:
            return True
        try:
            import sounddevice as sd
        except Exception as exc:                      # 缺库或没有 PortAudio
            self.error = f'缺少音频组件：{exc}'
            return False
        self._lock and self._pending.clear()
        try:
            self.stream = sd.InputStream(
                samplerate=self.samplerate, channels=1, blocksize=self.blocksize,
                dtype='float32', callback=self._callback)
            self.stream.start()
        except Exception as exc:
            self.error = f'无法打开麦克风：{exc}'
            self.stream = None
            self._running = False
            return False
        self.error = None
        self._running = True
        return True

    def _callback(self, indata, frames, time_info, status):
        try:
            total = 0.0
            for frame in indata:
                total += float(frame[0]) ** 2
            power = total / max(1, len(indata))
            with self._lock:
                self._pending.append((monotonic(), power))
        except Exception:
            pass

    def drain(self):
        """把这一批块聚合成 1 秒一个的电平值，返回 [(t, db)]。"""
        with self._lock:
            items, self._pending = list(self._pending), deque()
        if not items:
            return []
        total, count, start = 0.0, 0, items[0][0]
        out = []
        for t, power in items:
            total += power
            count += 1
            if t - start >= 1.0:
                out.append((t, power_to_db(total / max(1, count))))
                total, count, start = 0.0, 0, t
        if count:
            out.append((t, power_to_db(total / count)))
        return out

    def stop(self):
        self._running = False
        stream, self.stream = self.stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
        with self._lock:
            self._pending.clear()

    def level_now(self):
        with self._lock:
            return None if not self._pending else power_to_db(
                sum(p for _, p in self._pending) / len(self._pending))
