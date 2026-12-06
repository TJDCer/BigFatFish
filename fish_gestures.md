# 大肥鱼：桌面指针与举杯输入

本模块只吃坐标，不读全局鼠标、键盘或摄像头，不保存图像。回放时间 `t` 是从样例起点计算的单调秒数，不是帧号。真人模式时间遵循主协议；输出包的封装和 ID 由主状态机管理。

## 指针接线

前端把一次按下到抬起用同一个非空字符串 `drag_id` 关联。只在角色上按下后跟踪该指针，使用指针捕获，抬起后释放；窗口失焦或系统取消手势时发 `cancel`。不要拦截桌面全局事件。前端负责计算命中区域与坐标，不直接宣告动作成功。

```jsonl
{"t":0,"type":"pointer","action":"down","drag_id":"demo","screen":[180,150],"local":[0.4,0.25],"hit":"head","center":[200,200],"size":[200,200]}
{"t":0.16,"type":"pointer","action":"move","drag_id":"demo","screen":[210,150],"local":[0.55,0.25],"hit":"head"}
{"t":0.32,"type":"pointer","action":"move","drag_id":"demo","screen":[180,150],"local":[0.4,0.25],"hit":"head"}
{"t":0.48,"type":"pointer","action":"move","drag_id":"demo","screen":[210,150],"local":[0.55,0.25],"hit":"head"}
{"t":0.64,"type":"pointer","action":"up","drag_id":"demo","screen":[210,150],"local":[0.55,0.25],"hit":"head"}
```

- `screen`：固定桌面坐标，单位 px，x 向右、y 向下，支持负屏幕坐标。`center`、`size` 仅在 `down` 上必填，分别是按下瞬间角色的屏幕中心和宽高，必须与 `screen` 使用同一种屏幕坐标/缩放单位。**不要传随窗口移动变化的 clientX/clientY 当 screen 坐标。**
- `local`：指针相对角色矩形左上角的位置除以矩形宽高；命中角色时各轴在 [0,1]，捕获后在角色外时允许越界。`hit` 是 `head`、`body` 或 `outside`。`cancel` 仅需 `action`、`drag_id` 和协议公共字段；`move`、`up` 必须继续携带位置与命中。
- 短距离摸头：持续命中头部，在主移动轴上至少两次有效折返。默认持续 ≥0.45s、单程 ≥0.07 局部单位；拖得太远、离开头部、点击/悬停均不算。收到 `pet_stroked` 时，payload 如 `{"drag_id":"demo","reaction":"happy_tail_wag"}`。
- 快速转圈：按下时锁定屏幕中心与角色短边。默认半径至少短边的 15%，1.2s 内净转角至少 300°、方向一致性 ≥85%，单步角差不能超过 95°。收到 `pet_spun` 时，payload 如 `{"drag_id":"spin","direction":"clockwise","reaction":"dizzy"}`；逆时针为 `counterclockwise`。同一次拖动最多一个反应，触发后需抬起才能开始下一次。专注时是否静默、关联 ID 等由主状态机封装。

## 举杯接线

```jsonl
{"t":0,"type":"cmd","name":"invite_cup"}
{"t":0.1,"type":"obs","faces":1,"up":true,"closed":false,"yaw":0,"cup":[0.5,0.8]}
{"t":0.4,"type":"obs","faces":1,"up":true,"closed":false,"yaw":0,"cup":[0.5,0.8]}
{"t":0.6,"type":"obs","faces":1,"up":true,"closed":false,"yaw":0,"cup":[0.5,0.4]}
{"t":0.9,"type":"obs","faces":1,"up":true,"closed":false,"yaw":0,"cup":[0.5,0.4]}
```

`cup` 是当前杯框中心 `[x/图宽,y/图高]`，从画面左上角归一化，非角度/像素/框四角；无杯设为 `null`。一次邀请只跟一个杯子（建议场景里只放一只杯子）；单点输入不能验证物体身份或是否真在喝水。主程序每次邀请新建 `Cup`，过期/取消后立即丢弃。默认目标区 x=0.3～0.7、y=0.12～0.55。先在目标外稳住至少 0.22s，再进入区域**或**相对基线上移至少 0.15 个画面高度，并稳住至少 0.25s。若杯子原本在目标区，须先移出再返回；丢失杯子或超过 0.5s 无连续观测，重新建立基线。成功只发一次 `cup_cheers`（reaction 建议 `clink_bowl`）；`cup_invited`/`cup_expired` 的 5s 邀请窗口由主状态机处理，不在识别器里设第二个超时。

完整阈值及单位：见 [fish_gestures.py](fish_gestures.py) 中 `GESTURE_DEFAULTS`。执行 `python -B -m unittest -v test_fish_gestures` 验证纯识别器；独立回放文件 [gestures.jsonl](replays/gestures.jsonl) 预期只出现一次摸头、一次顺时针旋转；[cup.jsonl](replays/cup.jsonl) 预期第一次静止无效并超时、第二次碰杯成功。详见主 CLI 文档。
