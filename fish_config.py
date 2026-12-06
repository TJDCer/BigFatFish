"""Validated shared configuration."""
import json, math
from pathlib import Path
from fish_gestures import GESTURE_DEFAULTS
CORE_DEFAULTS=dict(focus_seconds=1500,short_break_seconds=300,long_break_seconds=900,long_break_every=4,ask_seconds=5,rest_seconds=20,auto_cooldown_seconds=60,closed_seconds=1.5,max_gap_seconds=.5,nod_stable_seconds=.08,nod_blink_seconds=.3,nod_baseline_seconds=.35,cup_invite_seconds=10,cup_warmup_seconds=30,correction_quiet_seconds=1200)
PERSONA_DEFAULTS=dict(persona_arousal_pet=.10,persona_valence_pet=.03,persona_valence_rest=.08,
 persona_energy_rest=.12,persona_valence_correct=-.05,persona_focus_blend=.35,
 persona_energy_drain=.15,persona_idle_after=1200.0,persona_mood_throttle=30.0,
 persona_offline_valence=.03,persona_pet_cap=5,persona_pet_window=60.0,
 persona_retreat_seconds=3.0,persona_absence_return=600.0,persona_arousal_floor=.10)
GROWTH_DEFAULTS=dict(growth_satiety_per_min=1.2,growth_satiety_daily_cap=60.0,
 growth_intimacy_rest=2,growth_intimacy_focus=1,growth_intimacy_pet=1,
 growth_pet_every=10,growth_intimacy_pref=3)
DEFAULTS={**CORE_DEFAULTS,**GESTURE_DEFAULTS,**PERSONA_DEFAULTS,**GROWTH_DEFAULTS}

def load_config(path=None):
    data={} if path is None else json.loads(Path(path).read_text(encoding='utf-8-sig'))
    if not isinstance(data,dict) or data.keys()-DEFAULTS.keys(): raise ValueError('invalid config object or unknown config key')
    cfg={**DEFAULTS,**data}
    for k,v in cfg.items():
        if type(v) not in (int,float) or not math.isfinite(v): raise ValueError(f'invalid numeric value for {k}')
        if k.startswith('persona_'):
            continue                      # 人格层允许负增量（如 valence 下降）
        if (v<0 if k in ('cup_xmin_frame_frac','cup_ymin_frame_frac') else v<=0): raise ValueError(f'invalid numeric value for {k}')
    if type(cfg['long_break_every']) is not int: raise ValueError('long_break_every must be an integer')
    if cfg['spin_coherence_ratio']>1: raise ValueError('spin_coherence_ratio cannot exceed 1')
    if cfg['cup_grow_frac']<=0 or cfg['cup_move_frac']<=0: raise ValueError('cup grow/move fractions must be positive')
    return cfg
