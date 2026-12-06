import hashlib,json,subprocess,sys,tempfile,unittest
from pathlib import Path
import skin_manager as S
from build_skins import build
import glass_ui as U
import glass_kit as K
class Skins(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/'skins';build(self.root)
    def corrupt(self,value):
        (self.root/'abyss_radar/skin.json').write_text(value,encoding='utf-8')
        return S.load('abyss_radar',self.root)
    def test_six_build(self):self.assertEqual(len(list(self.root.glob('*/skin.json'))),len(S.NAMES))
    def test_deterministic(self):
        def hashes():return {str(p.relative_to(self.root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.rglob('*') if p.is_file()}
        before=hashes();build(self.root);self.assertEqual(before,hashes())
    def test_assets(self):
        for n in S.NAMES:
            d,e=S.load(n,self.root);self.assertIsNone(e)
            for f in d['assets'].values():self.assertTrue((self.root/n/f).is_file())
    def test_tokens(self):
        for n in S.NAMES:self.assertTrue(S.CLASSIC.keys()<=S.load(n,self.root)[0].keys())
    def test_classic_constants(self):
        d,_=S.load('classic',self.root)
        for key,target in [('card','card'),('ink','label'),('subink','secondary'),('accent','blue'),('mat','fill')]:self.assertEqual(tuple(bytes.fromhex(d[key][1:])),K.LIGHT[target])
        self.assertTrue((self.root/'classic/texture.png').is_file())
    def test_bad_json(self):self.assertEqual(self.corrupt('{')[0]['name'],'classic')
    def test_bad_version(self):self.assertIsNotNone(self.corrupt('{"version":2}')[1])
    def test_contrast(self):
        d=dict(S.CLASSIC,ink='#F7F7FA');self.assertIsNotNone(self.corrupt(json.dumps(d))[1])
    def test_missing(self):self.assertEqual(S.load('aquarium',self.root/'missing')[0]['name'],'classic')
    def test_invalid_name(self):self.assertEqual(S.load('../outside',self.root)[0]['name'],'classic')
    def test_state(self):
        p=Path(self.tmp.name)/'skin_state.json';self.assertEqual(S.restore(p),'classic');S.save('pixel_console',p);self.assertEqual(S.restore(p),'pixel_console')
    def test_partial(self):
        d,e=self.corrupt(json.dumps(dict(version=1,assets={'panel':'panel.png','preview':'preview.png'})));self.assertIsNone(e);self.assertEqual(d['ink'],S.CLASSIC['ink'])
    def test_switch_no_backend_or_playback(self):
        import tkinter as tk,importlib
        M=importlib.import_module('摄像头桌宠');root=tk.Tk();root.withdraw();link=M.FakeLink()
        pet=M.Pet(root,link,clock=lambda:100,log_dir=self.tmp.name,settings_path=str(Path(self.tmp.name)/'settings.json'),headless=True)
        try:
            before=(list(link.sent),pet.clip,pet.index,pet.next_frame,link.started)
            for _ in S.NAMES:pet._setting('set_skin')
            self.assertEqual(before,(list(link.sent),pet.clip,pet.index,pet.next_frame,link.started))
        finally:pet.close()
    def test_six_smoke(self):
        for n in S.NAMES:
            r=subprocess.run([sys.executable,'摄像头桌宠.py','--skin',n,'--smoke-test'],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=40)
            self.assertEqual(r.returncode,0,r.stderr)

    def test_external_fonts_and_textures_are_loaded(self):
        for name in S.NAMES:
            data,error=S.load(name,self.root);self.assertIsNone(error)
            self.assertIn('texture',data['assets'])
            U.render(U.demo_view(),skin=data,dark=False)
            if name!='classic':
                self.assertTrue(data['_font_path'])
                f=K.font('num',36)
                self.assertNotEqual(type(f),type(None))
                self.assertEqual(K.P.dark,name in ('ocean_glass','pixel_console','abyss_radar'))
    def test_texture_changes_real_render(self):
        for name in S.NAMES:
            data,_=S.load(name,self.root)
            a=U.render(U.demo_view(),skin=data,dark=False)[0]
            clean=dict(data);clean.pop('texture',None)
            b=U.render(U.demo_view(),skin=clean,dark=False)[0]
            self.assertNotEqual(a.tobytes(),b.tobytes(),name)
    def test_missing_external_font_falls_back(self):
        f=self.root/'lace_diary/font.ttf';f.unlink()
        data,error=S.load('lace_diary',self.root)
        self.assertEqual(data['name'],'classic');self.assertIsNotNone(error)
