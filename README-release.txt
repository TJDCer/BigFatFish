大肥鱼桌宠 — Windows x64 精简分发版

解压整个文件夹，双击 BigFishPet.exe。无需安装 Python。不要单独移动 exe，_internal 是运行依赖。
打开“感知”启用电脑摄像头；右键可开启实验视线追踪，按五点提示校准。
保留桌宠动画、专注计时、摄像头人脸感知、挥手移动和实验视线追踪。
精简版未包含 PyTorch / Ultralytics 和 YOLO 容器识别；举杯自动识别不可用，其他功能不受影响。
设置与日志保存在 %LOCALAPPDATA%\BigFishPet，不附带开发者个人日志与设置。
建议 Windows 10/11 x64。普通摄像头视线定位为实验估计，需保持头部稳定。

源代码包：安装 Python 3.13，运行 pip install -r requirements-release.txt，运行“摄像头桌宠.py”。
源码包含 yolo11n.pt，安装完整依赖后可使用容器识别。
重新构建精简版：python build_minimal.py。

角色与素材的许可各自独立，详见 LICENSES 和 ASSET_LICENSE.md；分发文件不改变原许可。

2026-12-06 更新：六款风格皮肤、独立透明角色全屏活动、自动散步与挥手移动、微交互（悬停/点击/拖动/边界/人格表现）。双击角色打开面板；右键可隐藏面板或回到界面内。设置可切换皮肤及微交互，--no-micro 可关闭新增微交互。手势成功仍由原后端判定。
验证：94 项相关测试通过，末次捕获隔离修复后43项通过；全量测试仍有既有旧人格/类脑接口和 --persona CLI 兼容问题（9 failures / 10 errors），详见 VALIDATION.txt。
外部纹理与字体来源授权：_internal/skins/THIRD_PARTY.md、TEXTURE-LICENSE.txt、各皮肤 FONT-LICENSE.txt。
