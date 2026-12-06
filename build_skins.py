"""Deterministic source collage; never writes source assets."""
import json
import shutil
import hashlib
from pathlib import Path
from PIL import Image, ImageDraw, ImageOps, ImageChops
from skin_manager import CLASSIC,NAMES
ROOT=Path(__file__).resolve().parent
COLORS=[('#F7F7FA','#1C1C1E','#606068','#007AFF'),('#073C57','#EFFBFF','#B1D5E4','#A9B9FF'),('#202D32','#E0F3CB','#B5C8AB','#B5E99A'),('#FFF5EF','#503943','#765B65','#9B4666'),('#071F2B','#E0F9FF','#A7CFD9','#77E2CB'),('#E4FBF6','#173C4B','#3D6874','#7553A2')]
def build(out=ROOT/'skins'):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    portrait=Image.open(ROOT/'原图素材/portrait.png').convert('RGBA')
    source=Image.open(ROOT/'原图素材/085.webp').convert('RGBA')
    # Tight rectangular crops exclude faces and bodies. No recoloring.
    crops=[portrait.crop((88,279,153,337)),source.crop((50,594,248,675)),source.crop((785,365,850,485)),source.crop((713,208,787,250))]
    previews=[]
    for i,name in enumerate(NAMES):
        folder=out/name;folder.mkdir(exist_ok=True)
        card,ink,sub,accent=COLORS[i]
        data=dict(CLASSIC,name=name,card=card,ink=ink,subink=sub,accent=accent,bubble_bg=card,bubble_ink=ink,assets={'panel':'panel.png','preview':'preview.png'})
        external=ROOT/'skin_external'
        textures=['paper_fibers.png','dark_fish_skin.png','dark_mosaic.png','paper_fibers.png','black_scales.png','cubes.png']
        fonts=[None,'tech','pixel','wenkai','tech','tech']
        texture=Image.open(external/textures[i]).convert('RGB')
        tile=Image.new('RGB',(320,760),card)
        for ty in range(0,760,texture.height):
            for tx in range(0,320,texture.width):tile.paste(texture,(tx,ty))
        # Restrained contrast modulation: text always sits on a near-token surface.
        from PIL import ImageEnhance
        tint=ImageOps.colorize(tile.convert('L'),tuple(max(0,x-8) for x in bytes.fromhex(card[1:])),tuple(min(255,x+8) for x in bytes.fromhex(card[1:])))
        tint.save(folder/'texture.png')
        data['texture']='texture.png'
        if fonts[i]:
            shutil.copy2(external/(fonts[i]+'.ttf'),folder/'font.ttf')
            shutil.copy2(external/(fonts[i]+'-OFL.txt'),folder/'FONT-LICENSE.txt')
            data['font_file']='font.ttf';data['font']={'tech':'ZCOOL QingKe HuangYou','pixel':'Fusion Pixel 12px zh-Hans','wenkai':'LXGW WenKai'}[fonts[i]]
        data['external_source']=textures[i]
        panel=Image.new('RGBA',(320,360),card)
        for j,crop in enumerate(crops):
            c=crop.copy();c.thumbnail((46+j*5,46+j*5),Image.Resampling.LANCZOS)
            if (i+j)%2:c=ImageOps.mirror(c)
            c.putalpha(c.getchannel('A').point(lambda a:a*51//255))
            panel.alpha_composite(c,((5 if j%2 else 260),12+j*93))
        mask=Image.new('L',panel.size);ImageDraw.Draw(mask).rounded_rectangle((0,0,319,359),radius=12,fill=255)
        panel.putalpha(ImageChops.multiply(panel.getchannel('A'),mask));panel.save(folder/'panel.png')
        preview=panel.copy();d=ImageDraw.Draw(preview);d.text((70,40),name,fill=ink);d.rounded_rectangle((65,100,255,145),radius=12,fill=accent);d.text((78,115),'18:42',fill='white');preview.save(folder/'preview.png');previews.append(preview)
        if True:
            import glass_ui as U
            render_data=dict(data,_folder=str(folder))
            if fonts[i]:render_data['_font_path']=str(folder/'font.ttf')
            im, _, box = U.render(U.demo_view(), skin=render_data, dark=False)
            character=portrait.copy();character.thumbnail((box[2],box[2]),Image.Resampling.LANCZOS)
            im.alpha_composite(character,(box[0],box[1]));im.save(folder/'preview.png');previews[-1]=im
        (folder/'skin.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    notices="""# External assets / attribution
Textures: Subtle Patterns, curated by Atle Mo, original pattern authors credited by Subtle Patterns.
Source: https://github.com/atlemo/SubtlePatterns
License: CC BY-SA 3.0 https://creativecommons.org/licenses/by-sa/3.0/
Modifications: tiled, converted to grayscale, tinted to low-contrast theme colors. Derived texture.png files are CC BY-SA 3.0.
Fonts: Fusion Pixel by TakWolf and contributors (SIL OFL; bundled FONT-LICENSE.txt), LXGW WenKai by LXGW (OFL), ZCOOL QingKe HuangYou by Zheng Qingke / ZCOOL (OFL).
https://github.com/TakWolf/fusion-pixel-font/releases/tag/2026.11.10
https://github.com/lxgw/LxgwWenKai/releases/tag/v1.530
https://github.com/google/fonts/tree/main/ofl/zcoolqingkehuangyou
Character art remains under its existing license; unchanged.
"""
    (out/'THIRD_PARTY.md').write_text(notices,encoding='utf-8')
    shutil.copy2(ROOT/'skin_external/sources.json',out/'external-sources.json')
    shutil.copy2(ROOT/'skin_external/README.md',out/'TEXTURE-LICENSE.txt')
    manifest={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((ROOT/'skin_external').glob('*')) if p.is_file()}
    (out/'EXTERNAL-SHA256.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    sheet=Image.new('RGBA',(360*len(NAMES),760),'#B9CBD6')
    for i,p in enumerate(previews):sheet.alpha_composite(p,(360*i,0))
    sheet.save(out/'contact_sheet.png')
    (out/'README.md').write_text('# 原图拼贴皮肤\n\n构建：python build_skins.py\n启动：python 摄像头桌宠.py --skin ocean_glass\n菜单：设置 → 界面换肤。状态保存在 skin_state.json。\n\nnotes：仅裁剪、镜像、等比缩放，装饰 alpha 最大 51/255（20%）；无染色。气泡取 portrait (88,279,153,337)，饭碗取 085 (50,594,248,675)，尾巴取 (785,365,850,485)，水花取 (713,208,787,250)。不含角色脸或本体。classic 保留原绘制，panel 仅作为资源交付；现行皮肤：classic、ocean_glass、pixel_console、lace_diary、abyss_radar、seapunk_grid。新增四款使用独立背景构图与布局；旧五款已退出菜单，磁盘遗留文件不加载。设计参考：https://lospec.com/palette-list 、https://kenney.nl/assets 、https://stylogeny.com/styles/seapunk/ 。外部素材：SubtlePatterns 纹理（Atle Mo / 原作者，CC BY-SA 3.0，纹理改编亦按此许可）；Fusion Pixel、LXGW WenKai、ZCOOL QingKe HuangYou 字体（OFL），详见 THIRD_PARTY.md 与字体授权文件，角色原素材保持不变。角色恢复使用原有 GIF/APNG 动画帧，换肤不改变角色素材或颜色。\n',encoding='utf-8')
if __name__=='__main__':build()
