# 人格层（情感 / 养成）说明

> 机制表、协议增量、反模式清单、验收与回滚。
> 对应长程任务：`--persona` 开关，默认关闭；关闭时与人格层引入前逐事件一致。

## 1. 它是什么

| 层 | 文件 | 作用 | 不做什么 |
|---|---|---|---|
| 情感 | `pet_persona.py` | 四维慢变状态（arousal / valence / energy / focus）→ `tone` / `speed` | 不读情绪、不做健康判断、不进入邀请判定 |
| 台词 | `pet_lines.py` + `persona_lines.json` | 84 条，6 tone × 3 level × 6 事件；缺数据跳过、排除最近 5 条 | 不生成式补全、不编数字、不说教 |
| 养成 | `pet_growth.py` | 饱食度 = 专注时长（每日上限 60）；亲密度七级 | 不掉好感、不饥饿惩罚、不做签到 |
| 回忆/日结 | `pet_diary.py` | 每天 1 条真实事件；日结 ≤5 行事实 | 不评价“努力/效率”、不给建议 |
| 运行时 | `pet_runtime.py` | 把后端事件翻译成 `persona_*` / `growth_changed` | 不改写既有事件字段 |

## 2. 协议增量（只追加）

```jsonl
{"v":1,"event":"persona_mood","t":42.5,"payload":{"arousal":0.62,"valence":0.3,"energy":0.8,"focus":0.9,"reason":"rest_started"}}
{"v":1,"event":"persona_line","t":42.5,"payload":{"tone":"proud","level":"light","text":"这轮 25 分钟没摸鱼","source_event":"focus_completed"}}
{"v":1,"event":"persona_gesture","t":42.5,"payload":{"gesture":"step_back","seconds":3,"reason":"correction"}}
{"v":1,"event":"growth_changed","t":42.5,"payload":{"satiety":30.0,"intimacy":3.0,"level":1,"level_name":"合租室友","reason":"focus_completed"}}
```

- 同一次更新最多一条 `persona_mood`；`persona_line` 每 60 秒最多一条；
- 启用时 `ready.payload` 多一个 `"persona": true`，关闭时不出现该字段。

## 3. 更新规则（可被 `--config` 覆盖）

| 事件 | 变化 | 约束 |
|---|---|---|
| `rest_started` | valence +0.08、energy +0.12 | 按 interaction_id 去重 |
| `ask_corrected` | valence −0.05，发 3 秒退后 | 不累计到 −1 以下 |
| `pet_stroked/spun` | arousal +0.10、valence +0.03 | 每分钟最多 5 次 |
| `focus_completed` | 饱食 +30（25 分钟 ×1.2）、亲密 +1 | 每日饱食上限 +60 |
| `activity_changed` | focus 向 0.85 / 0.55 过渡 | 20 分钟无互动 arousal 缓降，下限 0.1 |
| 离线启动 | valence 每小时向 0 靠 3% | 不会因久未打开而“伤心” |

## 4. 反模式（写死在代码注释里）

❌ 好感度条、心情图标、「你今天很努力」
❌ 饥饿/生病/离开就伤心、久不打开就生气
❌ 连续签到、连续天数、成就弹窗
❌ 用情绪改变询问频率、缩短或延长冷却
❌ 大模型生成台词
❌ 任何网络请求、任何图像/音频落盘

## 5. 开关与回滚

```powershell
# 只开人格（影子：只追加事件，不改变任何邀请）
python -B -X utf8 大肥鱼.py --mode replay --persona --replay replays/nod.jsonl

# 界面同时显示人格面板
python -X utf8 摄像头桌宠.py --persona
```

回滚：去掉 `--persona`；再彻底一点删除 `persona.json`、`growth.json`、`diary.json`、`memory/`。

## 6. 演示与验收

四幕回放（`replays/persona_*.jsonl`）：

| 幕 | 文件 | 看什么 |
|---|---|---|
| 情感可见 | `persona_emotion.jsonl` | valence 连续上升，最终 `valence ≥ 0.45`（proud 条件） |
| 被纠正后退让 | `persona_correction.jsonl` | `persona_gesture` 1 次、valence < 0、之后 `ask_suppressed` |
| 养成不惩罚 | `persona_growth.jsonl` | 两轮后 `satiety = 60`、`intimacy = 2`，只增不减 |
| 回忆真实 | `persona_recall.jsonl` | `persona_line.source_event = rest_started` |

```powershell
python -B -X utf8 -m unittest -q test_persona_replays
python -B -X utf8 验收_人格.py
```

## 6.1 验收实测（2026-12-06）

`python -X utf8 验收_人格.py` 的输出摘要：

```text
关闭开关：5 组回放各跑两次，逐字节一致（nod/cup/gestures/pomodoro/conflicts）
开启开关：5 组均 deterministic=True、equal_after_strip=True，人格事件 1–12 条
关闭开关：未出现任何 persona_/growth_ 事件
回放墙钟开销：+20%～+34%（约 10–20 ms/次，进程启动占主导，抖动较大）
运行时内存：喂 500 条事件峰值 182 KiB
```

**未验证：**空闲 CPU 增量（需要长时间挂机采样，本机未测）；「与人格层引入前逐字节一致」只能以“关闭时状态路径未改动 + 关闭确定性”近似证明。

## 7. 已知偏离与限制

- **界面开关已可用**：人格模式下卡片多出「回忆录·开/关」「日结·开/关」「今日记录」；开关写入 `persona.json.switches`，`persona_state` 用于启动时同步。
- `persona_line` 的 `level` 默认 `normal`；界面接入置信度后才可能变 `light/serious`（`PersonaRuntime(confidence=...)` 已支持）。
- 回忆录在**开启感知时**发一次（每天 1 条、9 点前不发）；日结需要点「今日记录」，不会主动弹。
- 台词池 84 条为手写，未做真人口味测试；替换 `persona_lines.json` 即生效。
- 情绪只影响台词与动作选择，**不改变** `fish_core.py` 的任何判定。
