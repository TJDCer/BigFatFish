"""桌宠的本地设置：窗口位置、折叠、置顶、提醒开关、专注时长预设。

读取时逐项校验，坏文件或越界值一律回退默认，不会让桌宠起不来。只存界面偏好，不存任何画面数据。
"""
import json
from pathlib import Path

from fish_runtime import user_dir
ROOT = user_dir()
PATH = ROOT / 'pet_settings.json'

# 预设：名称 -> (专注, 短休, 长休) 秒。后端按这三项启动，改动需要重启感知后生效。
PRESETS = {
    '经典 25 / 5': (1500, 300, 900),
    '短跑 15 / 3': (900, 180, 600),
    '深度 45 / 10': (2700, 600, 1200),
    '长跑 50 / 10': (3000, 600, 1500),
}

THEMES = ('auto', 'light', 'dark')     # 跟随系统、浅色、深色

DEFAULTS = dict(x=None, y=None, compact=False, pin=True, water=True, water_minutes=45,
                eye=True, preset='经典 25 / 5', theme='auto', skin='classic', free=True, roam=True, micro=True, micro_pointer=True, micro_hover=True, micro_tap=True, micro_drag=True, micro_persona=True)


def _int_in(value, lo, hi, default):
    return value if type(value) is int and lo <= value <= hi else default


def sanitize(data):
    out = dict(DEFAULTS)
    if not isinstance(data, dict):
        return out
    for key in ('x', 'y'):
        out[key] = _int_in(data.get(key), -20000, 20000, None)
    if out['x'] is None or out['y'] is None:
        out['x'] = out['y'] = None
    for key in ('compact', 'pin', 'water', 'eye', 'free', 'roam', 'micro', 'micro_pointer', 'micro_hover', 'micro_tap', 'micro_drag', 'micro_persona'):
        if type(data.get(key)) is bool:
            out[key] = data[key]
    out['water_minutes'] = _int_in(data.get('water_minutes'), 10, 180, DEFAULTS['water_minutes'])
    if data.get('preset') in PRESETS:
        out['preset'] = data['preset']
    if data.get('theme') in THEMES:
        out['theme'] = data['theme']
    if data.get('skin') in __import__('skin_manager').NAMES:
        out['skin'] = data['skin']
    return out


def load(path=PATH):
    try:
        return sanitize(json.loads(Path(path).read_text(encoding='utf-8-sig')))
    except (OSError, ValueError):
        return dict(DEFAULTS)


def save(settings, path=PATH):
    """原子写入：先写临时文件再替换，避免断电或崩溃留下半截 JSON。失败返回 False。"""
    path = Path(path)
    tmp = path.with_suffix('.tmp')
    try:
        tmp.write_text(json.dumps(sanitize(settings), ensure_ascii=False, indent=1), encoding='utf-8')
        tmp.replace(path)
    except OSError:
        return False
    return True


def backend_config(settings):
    """预设对应的后端配置字典，只含后端认识的键。"""
    focus, short, long_ = PRESETS[settings['preset']]
    return dict(focus_seconds=focus, short_break_seconds=short, long_break_seconds=long_)
