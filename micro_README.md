# 大肥鱼表现层微交互

启动：`python 摄像头桌宠.py --micro`（默认开）；`--no-micro` 强制关闭。本地设置的微交互总开关、细项开关同样有效，命令行覆盖本次启动。右键角色/面板可切换总开关；设置 → 微交互细项可单独关闭指针、悬停、点击、拖动和人格表现。不会联网、安装全局钩子或录音录像，不新增素材。

| 功能 | 触发、反馈和边界 |
|---|---|
| M1 原始轨迹 | 窗口内 down 生成独立 ID，锁定 center/size；move/up/cancel 同 ID，结束即作废。Tk 局部 grab，失焦、隐藏、丢失捕获、关闭时取消一次。感知开启且后端已连接才转发。面板内保留原有手势；自由角色按住 Shift 拖动做手势，普通拖动搬角色。关闭原始转发后，点击视觉仍可用。 |
| M2 悬停 | 静止 0.6 秒后复用 peek 动作和一句短台词；同次悬停只说一次，相同台词 60 秒内不重复；移出清除。专注、休息或邀请中不触发。 |
| M3 点击 | 位移不超过 4px 的点击复用 cheer 动作；双击复用 dizzy，保留双击找回面板。前端不会发 pet_stroked/pet_spun；静止点击不能绕过后端的真实往返/转圈判定。 |
| M4 拖动 | 方向复用现有走路素材（向左仅镜像）；释放后按最后采样速度做最多 24px 的短惯性回弹。边界短暂 squash 0.96 → 1.0，不改变逻辑命中框，不发送命令。手势拖动不添加惯性。 |
| M5 进窝 | 暂不实现：自动散步与随机待机已存在，避免静止计时互相抢占或角色失踪。 |
| M6 人格 | persona_mood 活跃度映射至 0.8–1.3 倍速；step_back 复用 wait 和短退让位移；persona_line 沿用已有气泡，不弹新窗口。 |

所有新增计时、轨迹状态与视觉状态在 pet_micro.Micro，时钟可注入。它不调用 send()，不修改 fish_core.py、fish_gestures.py、pet_link.py 或后端协议；不改变邀请、冷却、阈值、询问频率。关闭总开关走原有指针路径，帧倍速为 1、无额外 clip/line/offset，随机动作不消耗额外随机数。切换开关遇到进行中的新增轨迹会先 cancel，防止遗留状态。

验证命令：

```
python -B -m unittest test_pet_micro test_free_character test_pet_window test_pet_features test_skins -q
python -B -m unittest discover -q
```

基线说明：本轮修改前 discover 为 374 tests，9 failures / 22 errors，日志 baseline-tests.log。旧版人格/类脑 UI 构造接口、--persona CLI 兼容问题已存在，本轮不会为了让测试变绿而修改后端或删减现有断言。另修复自由角色 PhotoImage 未显式指定 Tk master 的多窗口错误。

## 本轮结果

- pet_micro.py：137 行，Micro 状态集中；test_pet_micro.py：32 项，全部注入时钟与假链接，无 sleep。
- 联合微交互/自由窗口/原窗口/功能/六皮肤验证：94 tests OK，见 micro-tests.log。末次捕获隔离修复后微交互与自由角色 43 tests OK。
- --micro 与 --no-micro 冒烟均通过；六皮肤冒烟已在联合测试内运行。
- 全量 discover：405 tests，9 failures / 10 errors（final-tests.log），失败项均属于修改前已存在的旧人格/类脑构造接口和 --persona CLI 兼容问题。基线为 374 tests、9 failures / 22 errors；本轮修复了 PhotoImage master 缺失引起的 12 个跨窗口错误。新增第32项捕获关闭测试独立通过，未重跑全量以避免无意义重复。
- 未修改 fish_core.py、fish_gestures.py、pet_link.py；现有断言未删减。不能据本轮结果声称“全量全绿”。
