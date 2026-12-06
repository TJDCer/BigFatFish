# 大肥鱼本地后端：运行、回放与前端接线

**一个后端进程，一个摄像头所有者，一套状态机。** 前端发送用户指令和桌宠上的原始指针事件，只根据后端事件显示动画。摄像头观测、计时、动作识别、邀请归属、冷却都由后端处理。`rest_*` 指点头同意后的 **20 秒微休息**；`break_*` 指专注周期完成后的 **5 / 15 分钟正式休息**。两者不是同一类倒计时。

## 先跑无摄像头验收（Windows PowerShell）

从项目根目录运行，不要在 `System32` 运行。回放与命令行验收不需要安装 MediaPipe、YOLO、OpenCV 或启动桌宠。

```powershell
cd "$HOME\Desktop\gpt"
python -m unittest discover -v -p 'test_fish*.py'
python -m unittest -v test_fish_acceptance
python '.\大肥鱼.py' --mode replay --replay '.\replays\nod.jsonl'
python '.\大肥鱼.py' --mode replay --replay '.\replays\cup.jsonl'
python '.\大肥鱼.py' --mode replay --replay '.\replays\gestures.jsonl'
python '.\大肥鱼.py' --mode replay --replay '.\replays\pomodoro.jsonl'
python '.\大肥鱼.py' --mode replay --replay '.\replays\conflicts.jsonl'
```

**管道 smoke test：** 下面的引号内是发送到后端的实际输入，不是伪代码。PowerShell 5.1 的默认管道不保证 UTF-8，显式设置输出编码。末尾 tick 是推进虚拟时间，不需要 sleep。标准输入 EOF 不会替你推进 5 秒或者补发 `ask_expired`。

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
@(
  '{"t":0,"type":"cmd","name":"ask"}'
  '{"t":5.1,"type":"tick"}'
  '{"t":5.2,"type":"cmd","name":"get_state"}'
) | python -X utf8 '.\大肥鱼.py' --mode replay --replay -
```

该命令的实测 stdout（2026-12-05 本地回放）如下。注意：输入 tick 为 5.1，而超时事件标记原始截止时刻 5；**超时表示没有观察到有效确认，不是拒绝。**

```jsonl
{"v":1,"event":"ready","t":0.0,"payload":{"mode":"replay"}}
{"v":1,"event":"ask_rest","t":0,"payload":{"source":"manual","deadline":5,"reaction":"ask_rest"},"interaction_id":"i1"}
{"v":1,"event":"ask_expired","t":5,"payload":{"reason":"timeout"},"interaction_id":"i1"}
{"v":1,"event":"state","t":5.2,"payload":{"phase":"idle","paused":false,"remaining":0,"deadline":null,"completed":0,"session_id":null,"interaction":null,"interaction_id":null,"interaction_deadline":null,"nod_step":null,"cooldown_until":65,"sensing":true,"activity":"未知","done":false}}
```

## 真人接入（现场验收）

```powershell
python '.\大肥鱼.py' --mode camera --debug
# 只做后端，不开可视调试窗口：
python '.\大肥鱼.py' --mode camera
```

请先关闭其他占用相机的程序，使用现有视觉环境（OpenCV、MediaPipe，开启界面时还需其 GUI 依赖）和项目中的 `face_landmarker.task`。调试面板保留实时画面、黄色眼部关键点和状态。按 C 平视校准，再按 D 自然低头校准；两段各需约 0.6 秒且有足够有效帧。R 手动提问，Q/Esc 退出。前端命令也可校准、暂停和恢复感知。暂停释放相机；恢复后按面板提示重新校准。未感知时番茄钟仍在走，不把“无画面”当作“用户低头/闭眼”。一台摄像头不应同时运行旧调试程序和新后端。

YOLO 仅在杯子邀请窗口内用于检测 `cup`；本地需要兼容的 `ultralytics` 和 `yolo11n.pt`。权重缺失不能据此推断其他功能失效。启动成功 `ready` 也不证明摄像头像素已读到、眼部校准已完成或权重可用；前端还要消费 `error` 和状态。默认不记录摄像头图像或原始关键点。

## 协议：每行一个 JSON 对象

编码 UTF-8，发送后换行并 flush；不要发送缩进的多行 JSON 或把 stderr 合并进 stdout。`--mode replay` 需指定 `--replay 文件路径` 或 `--replay -`。每条回放记录携带非负、不倒退的相对时间 `t`（秒）；`tick` 只推进虚拟时钟。真人 stdin 只接受命令或指针输入；**不发送 t，不注入 obs，保持输入流打开**。退出用 `quit`；摄像头模式输入 EOF 用于终止进程，不适合作为“本轮输入完成”。

输入类型：

| type | 关键字段 | 含义 |
|---|---|---|
| `cmd` | `name`、按需 `value` | 语义命令，不替后端宣布动作成功 |
| `pointer` | `action`、`drag_id`、`screen`、`local`、`hit`；down 还需 `center`,`size` | 来自桌宠窗口的单次指针流，见下节 |
| `obs`（仅回放） | `faces` 人脸数、`up` 平视/低头、`closed` 双眼闭合、`yaw` 鼻部横向偏移（眼宽归一化）、`cup` | 不可判定的测量用 JSON `null`，不要把未知写成 `false`；`cup` 为 `[x,y]` 或 `null`，单位为整帧比例 |
| `tick`（仅回放） | `t` | 无观测也推进到期任务 |

真人命令示例（**每行独立**）：

```jsonl
{"type":"cmd","name":"calibrate","value":"straight"}
{"type":"cmd","name":"calibrate","value":"down"}
{"type":"cmd","name":"ask"}
{"type":"cmd","name":"invite_cup"}
{"type":"cmd","name":"confirm_rest","value":"i1"}
{"type":"cmd","name":"start"}
{"type":"cmd","name":"get_state"}
{"type":"cmd","name":"pause_sensing"}
{"type":"cmd","name":"resume_sensing"}
```

`start/pause/resume/skip/stop` 针对番茄钟，`pause_sensing/resume_sensing` 针对摄像头，`quit` 针对整个进程。不要把停止番茄钟解释成关闭桌宠。`get_state` 供渲染层刷新/重建时使用：若**后端进程仍在**，可恢复画面；它不是进程重启后的持久化存档。

输出共同字段：`v:1`、`event`、相对秒 `t`、对象 `payload`；顶层 `interaction_id` 串起同一邀请，`session_id` 串起同一专注/正式休息周期。不要硬编码 ID 具体值，不要用墙钟解释相对秒；用状态快照中的 `remaining` 校准前端显示。只依据业务终止事件决定结束动画，局部动画不能反向改变状态机。

| 事件 | 前端行为 |
|---|---|
| `ready` / `error` | 接通 / 提示可理解的错误；不要把错误当角色对白 |
| `state` | 用 `phase, paused, remaining, deadline, completed, session_id, interaction, interaction_id, interaction_deadline, nod_step, cooldown_until, sensing, activity, done` 等字段同步当前界面 |
| `ask_rest` / `ask_expired` | 发起点头提问 / 收回同 ID 气泡；已有过期气泡不能重播 |
| `rest_started` / `rest_finished` | 显示/结束 20 秒微休息，不增加番茄完成数 |
| `cup_invited` / `cup_cheers` / `cup_expired` | 捧碗等候 / `clink_bowl` 碰碗动画 / 默默收碗 |
| `cup_preparing` / `cup_progress` | 正在加载容器识别（不算倒计时）/ 基线、递近、放大、漏检等阶段提示 |
| `pet_stroked` / `pet_spun` | 根据 `payload.reaction` 播放 `happy_tail_wag` / `dizzy`；`payload.drag_id` 对应输入。转圈还带顺逆时针方向 |
| `focus_started` / `focus_completed` | 放下气泡、安静陪伴 / 完成次数按后端为准 |
| `break_started` / `break_finished` | 显示正式休息 / 结束后等待用户开启下一轮。不能由前端自动启动下一轮 |
| `timer_paused` / `timer_resumed` / `timer_skipped` / `timer_stopped` | 同一 session 内更新计时展示；跳过不算完成 |
| `activity_changed` | 只在标签变化时更新状态；“疑似读书”不是对用户意图的认定 |

### 三种互动的真实输入

**指针：**仅采集桌宠元素捕获的主指针，不安装全局钩子。`local:[x,y]` 用角色当前边界框归一化，左上为 `[0,0]`，右下为 `[1,1]`；`hit` 为 `head/body/outside`。`screen` 为屏幕坐标；`center`、`size` 在 down 时锁定，分别是当时角色的屏幕中心、宽高。三者必须用同一桌面坐标单位，不能混用物理像素、DIP 和 CSS 像素，更不能每收到 `win.setPosition` 后重新计算旋转中心。每次 down 分配新的 `drag_id`，后续 move/up/cancel 复用；捕获丢失发 cancel，结束后不重复发。

```jsonl
{"type":"pointer","action":"down","drag_id":"d17","local":[0.4,0.25],"screen":[480,220],"hit":"head","center":[500,270],"size":[200,200]}
{"type":"pointer","action":"move","drag_id":"d17","local":[0.5,0.25],"screen":[500,220],"hit":"head"}
{"type":"pointer","action":"up","drag_id":"d17","local":[0.5,0.25],"screen":[500,220],"hit":"head"}
```

上例**不应**触发抚摸：只有一次单向运动。前端转发测量而非 `pet_stroked`；阈值、往返、同向旋转、去抖和冷却由后端拥有。成功和静默负例见手势回放。

**碰杯：**点 `invite_cup` 后先发 `cup_preparing` 加载识别模型，就绪后发 `cup_invited`（默认 10 秒）。检测 `cup`、`bottle`、`wine glass`，置信度阈值 0.15。规则：先让同一容器在正常距离建立基线，再把它递近镜头（检测框面积增大至少 8%）并保持约 0.25 秒即成功。允许短暂漏检但不计入保持时间；换类别、跳变或连续看不到会重建基线。这不等于识别“喝水”或“双手捧杯”，也不等于识别到某个固定区域。**点头：**提问时可沿用刚观察到的平视；轻点一下头并抬起即可确认，或使用 confirm_rest 携带当前互动 ID 确认；未知、长断帧应断开序列。手动提问可跳过自动冷却，不抢其他邀请及休息。

## 给现有 Electron 桌宠的接线清单（当前未改前端）

现在 [main.js](<fish-pet/main.js>) 创建 260×310 透明窗口，`pet:move` 会立即移动它；[preload.js](<fish-pet/preload.js>) 只桥接 move、menu、onAction；[renderer.js](<fish-pet/renderer.js>) 已有主指针捕获、局部动作与定时待机。**它们目前并没有自动启动或订阅这个 Python 服务。**

1. 由主进程用绝对路径启动单个 `python -X utf8 大肥鱼.py --mode camera` 子进程（参数数组，不拼 shell）。管道 stdout 分行 JSON、stderr 独立记录。IPC 校验发送者与允许的命令；保留现有 `contextIsolation`、禁用 Node 的设置，不向 renderer 暴露任意进程或命令执行。
2. 渲染层在 `pointerdown` 保存独立拖动 ID、角色的初始屏幕中心/尺寸。接入后不要一移动超过现有 4px 阈值就无条件移动窗口——这样角色局部坐标可能几乎不变，抚摸会被吞掉。建议头部手势时固定窗口，身体或专用把手拖动时才调用 move。`#bowl` 和头部命中需作明确区域映射；不应把整张透明窗口都算“头”。
3. 把 `say()` / `state()` 绑定到后端事件；对后端管理的动作停用原有 click 立即 `pat` 与自动 3.3/8.5 秒抢占式退场。专注或有邀请时抑制 `scheduleIdle()` 的随机进食/睡眠。前端可以按截止时间画剩余数字，但不能发 `rest_finished` 或自作主张恢复专注。
4. UI 重建时 `get_state`；关闭桌宠时先发 `quit`，等待进程结束、释放摄像头。后端进程退出应显示离线，不把末条成功事件当永久状态。

## 时序、配置和验证边界

默认专注 1500 秒、短休 300 秒、长休 900 秒；每完成 4 个完整专注周期进入长休。暂停不耗时，跳过无完成记分；正式休息中不再询问微休息。同刻优先停止/退出，正式到点优先处理过期邀请，不遗留交互。微休息只恢复自己暂停的同一轮；手动暂停或停止意味着不应擅自恢复。手势、动作、计时默认配置见 `fish_config.py` 与 `fish_gestures.py`；用 `--config 文件.json` 覆盖所列键，例如 `{"focus_seconds":10,"short_break_seconds":3,"long_break_seconds":7,"long_break_every":2}` 用于现场演示。

**本次实测：**`python -B -m unittest -v test_fish_acceptance` 返回 `Ran 11 tests in 0.947s / OK`。覆盖模拟长闭眼、确认与多种不确认、杯子与鼠标轨迹正负例、完整四轮番茄、暂停与跳过、同刻停止优先、正式休息取消邀请、微休息期间手动停止不复活。

[test_fish_acceptance.py](<test_fish_acceptance.py>) 不导入后端内部实现，而以子进程喂独立合成轨迹并读取每一行 JSON，检查事件序列、计数、未交互的负例、关联 ID 和快照。**回放只能验证给定观测下的业务行为**；仍须真人验证眼镜反光/弱光时眼部识别、低头点头的幅度、举杯的遮挡与误检、鼠标手感与多显示器缩放、关闭恢复感知后的实际摄像头占用，以及 Electron 集成后的计时视觉效果。没有完成真人或桌宠联调时，不得据回放通过声称“识别率达标”或“前端已接入”。
