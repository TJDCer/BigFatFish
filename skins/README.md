# 原图拼贴皮肤

构建：python build_skins.py
启动：python 摄像头桌宠.py --skin ocean_glass
菜单：设置 → 界面换肤。状态保存在 skin_state.json。

notes：仅裁剪、镜像、等比缩放，装饰 alpha 最大 51/255（20%）；无染色。气泡取 portrait (88,279,153,337)，饭碗取 085 (50,594,248,675)，尾巴取 (785,365,850,485)，水花取 (713,208,787,250)。不含角色脸或本体。classic 保留原绘制，panel 仅作为资源交付；现行皮肤：classic、ocean_glass、pixel_console、lace_diary、abyss_radar、seapunk_grid。新增四款使用独立背景构图与布局；旧五款已退出菜单，磁盘遗留文件不加载。设计参考：https://lospec.com/palette-list 、https://kenney.nl/assets 、https://stylogeny.com/styles/seapunk/ 。外部素材：SubtlePatterns 纹理（Atle Mo / 原作者，CC BY-SA 3.0，纹理改编亦按此许可）；Fusion Pixel、LXGW WenKai、ZCOOL QingKe HuangYou 字体（OFL），详见 THIRD_PARTY.md 与字体授权文件，角色原素材保持不变。角色恢复使用原有 GIF/APNG 动画帧，换肤不改变角色素材或颜色。

验证：python -B -m unittest test_skins test_pet_features test_pet_window -q → 51 tests OK。
python verify_skin_visuals.py → 六款 × 三状态 × 三档缩放，共 54 组通过；截图见 verification/。
外部来源与 SHA-256：external-sources.json。纹理许可：TEXTURE-LICENSE.txt（CC BY-SA 3.0，改编纹理同许可）。字体许可：各目录 FONT-LICENSE.txt（OFL）。详见 THIRD_PARTY.md。
像素皮肤使用真实 Fusion Pixel 中文字体、方角按钮与开关、分段进度条；正文与数字分别按风格排版，非像素皮肤正文保持清晰字体，避免装饰字挤占小字号。
