"""Render actual UI states at 100/150/200 percent; validate hit targets and assets."""
from pathlib import Path
from PIL import Image
import skin_manager as S, glass_ui as U, glass_kit as K
from pet_brain import Brain
import pet_settings
OUT=Path('skins/verification');OUT.mkdir(exist_ok=True)
for name in S.NAMES:
    skin,error=S.load(name);assert error is None,error
    assert (Path(skin['_folder'])/skin['texture']).is_file()
    if name!='classic':assert skin.get('_font_path')
    for scale in (1,1.5,2):
        for state in ('focus','ask','settings'):
            v=U.demo_view()
            if state=='ask':
                v.rows=[[U.Btn('confirm','确认休息','success'),U.Btn('not_now','这次不打扰')]]
                v.message='想休息一下吗？点头或选择下面的按钮。'
            if state=='settings':
                b=Brain();b.apply_cfg(dict(pet_settings.DEFAULTS,skin=name));b.open_panel('settings');v=b.view()
            im,hits,box=U.render(v,scale,skin=skin,dark=False)
            for ident,(x0,y0,x1,y1),enabled,tip in hits:
                assert 0<=x0<x1<=im.width and 0<=y0<y1<=im.height,(name,state,scale,ident,im.size,(x0,y0,x1,y1))
            for a,b in [('ink','card'),('bubble_ink','bubble_bg')]:assert S.contrast(skin[a],skin[b])>=4.5
            assert S.contrast(skin['subink'],skin['card'])>=3
            if scale==1:
                im.save(OUT/(name+'-'+state+'.png'))
    print('PASS',name,'font / texture / 3 states / 3 scales / contrast / hit bounds')
# Settings sheet exposes light-on-light bugs directly.
shots=[Image.open(OUT/(n+'-settings.png')).convert('RGBA') for n in S.NAMES]
sheet=Image.new('RGBA',(sum(x.width for x in shots),max(x.height for x in shots)),(125,149,163,255))
x=0
for im in shots:sheet.alpha_composite(im,(x,0));x+=im.width
sheet.save(OUT/'settings-sheet.png')
