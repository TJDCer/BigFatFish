"""Validated, local-only skins. No backend commands."""
import json
import re
from pathlib import Path
NAMES = ('classic','ocean_glass','pixel_console','lace_diary','abyss_radar','seapunk_grid')
ROOT = Path(__file__).resolve().parent / 'skins'
CLASSIC = dict(version=1,name='classic',bg='#E8EAF0',card='#F7F7FA',ink='#1C1C1E',subink='#606068',accent='#007AFF',bubble_bg='#F7F7FA',bubble_ink='#1C1C1E',mat='#767680',radius=12,font='Microsoft YaHei',assets={'panel':'panel.png','preview':'preview.png'})
def contrast(a,b):
    def lum(c):
        v=[int(c[i:i+2],16)/255 for i in (1,3,5)]
        v=[x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4 for x in v]
        return sum(x*y for x,y in zip(v,(.2126,.7152,.0722)))
    x,y=sorted((lum(a),lum(b)))
    return (y+.05)/(x+.05)
def load(name, root=ROOT):
    try:
        if name not in NAMES: raise ValueError('非法皮肤名')
        folder=Path(root)/name
        raw=json.loads((folder/'skin.json').read_text(encoding='utf-8'))
        if not isinstance(raw,dict) or raw.get('version')!=1: raise ValueError('皮肤版本不符')
        data=dict(CLASSIC,**raw)
        for k in ('bg','card','ink','subink','accent','bubble_bg','bubble_ink','mat'):
            if not isinstance(data[k],str) or not re.fullmatch(r'#[0-9A-Fa-f]{6}',data[k]): raise ValueError('颜色无效')
        if contrast(data['ink'],data['card'])<4.5 or contrast(data['bubble_ink'],data['bubble_bg'])<4.5 or contrast(data['subink'],data['card'])<3: raise ValueError('对比度不足')
        if type(data['radius']) is not int or not 8<=data['radius']<=16: raise ValueError('圆角无效')
        from PIL import Image
        assets=dict(CLASSIC['assets'],**data['assets'])
        if raw.get('texture'):assets['texture']=raw['texture']
        for key in assets:
            f=(folder/assets[key]).resolve()
            if f.parent!=folder.resolve(): raise ValueError('资源路径无效')
            with Image.open(f) as im: im.verify()
        data['assets']=assets;data['_folder']=str(folder);data['name']=name
        if 'font_file' in raw:
            font_path=(folder/raw['font_file']).resolve()
            if font_path.parent!=folder.resolve() or not font_path.is_file(): raise ValueError('字体缺失')
            data['_font_path']=str(font_path)
        return data,None
    except (OSError,ValueError,TypeError,KeyError) as exc:
        if name!='classic':
            data,_=load('classic',root)
        else: data=dict(CLASSIC)
        return data,'皮肤不可用，已回退 classic：'+str(exc)
def restore(path):
    try: return json.loads(Path(path).read_text(encoding='utf-8'))['skin']
    except (OSError,ValueError,KeyError,TypeError): return 'classic'
def save(name,path):
    p=Path(path);p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps({'skin':name}),encoding='utf-8');tmp.replace(p)
