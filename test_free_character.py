import importlib,tempfile,tkinter as tk,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from PIL import Image
M=importlib.import_module('摄像头桌宠')
class FreeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=tk.Tk();self.root.withdraw();self.now=[100.]
        self.link=M.FakeLink()
        self.pet=M.Pet(self.root,self.link,clock=lambda:self.now[0],settings_path=str(Path(self.tmp.name)/'settings.json'),log_dir=self.tmp.name,headless=True)
        self.c=self.pet.character
    def tearDown(self):
        self.pet.close();self.tmp.cleanup()
    def event(self,x=30,y=30,state=0):return SimpleNamespace(x=x,y=y,x_root=300+x,y_root=300+y,state=state)
    def test_independent_window(self):self.assertIsNot(self.c.root,self.root)
    def test_wave_moves_only_character(self):
        pos=(self.pet.x,self.pet.y);self.c.place(100,100);self.c.wave(1,0,100)
        self.c.tick(100.05,Image.new('RGBA',(20,20)))
        self.assertGreater(self.c.x,100);self.assertEqual(pos,(self.pet.x,self.pet.y));self.assertEqual(self.link.sent,[])
    def test_full_character_stays_visible(self):
        with patch('free_character.gw.virtual_screen',return_value=(-1000,-100,1200,900)):
            self.c.place(-9000,9000)
            self.assertEqual(self.c.x,-1000);self.assertEqual(self.c.y,900-self.c.size)
    def test_drag_moves_only_character(self):
        pos=(self.pet.x,self.pet.y);self.c.place(100,100);self.c.down(self.event());self.c.move(self.event(80,60));self.c.up(self.event(80,60))
        self.assertEqual((self.c.x,self.c.y),(150,130));self.assertEqual(pos,(self.pet.x,self.pet.y));self.assertEqual(self.link.pointers,[])
    def test_shift_gesture_forwards_real_character_center(self):
        self.pet.brain.online=self.pet.brain.sensor=True
        self.c.place(100,100);self.c.down(self.event(state=1));self.c.move(self.event(40,35,state=1));self.c.up(self.event(40,35,state=1))
        self.assertEqual([r['action'] for r in self.link.pointers],['down','move','up'])
        self.assertEqual(self.link.pointers[0]['center'],[100+self.c.size/2]*2)
        self.assertEqual((self.c.x,self.c.y),(100,100))
    def test_return_and_detach_no_backend(self):
        before=list(self.link.sent);self.pet._setting('set_free');self.assertIsNone(self.pet.character)
        self.pet._setting('set_free');self.assertIsNotNone(self.pet.character);self.assertEqual(before,self.link.sent)
    def test_roam_paused_while_dragging(self):
        self.c.place(100,100);self.c.down(self.event());self.c.wave(1,0,100);self.c.tick(105,Image.new('RGBA',(20,20)))
        self.assertEqual((self.c.x,self.c.y),(100,100))
    def test_hidden_panel_can_be_restored(self):
        self.root.withdraw();self.pet.show_panel();self.root.update();self.assertNotEqual(self.root.state(),'withdrawn');self.assertTrue(self.c.root.winfo_exists())
    def test_close_destroys_both(self):
        char=self.c.root;self.pet.close();self.assertTrue(self.c.closed)
    def test_roam_setting_persists(self):
        self.pet._setting('set_roam');import pet_settings
        self.assertFalse(pet_settings.load(self.pet.settings_path)['roam'])

    def test_native_layer_visible_when_panel_hidden(self):
        import glass_win as gw
        if not gw.IS_WIN:self.skipTest('Windows layered window')
        self.pet._setting('set_free');self.pet.headless=False;self.pet._setting('set_free')
        c=self.pet.character;c.place(120,120);c.tick(100,Image.new('RGBA',(40,40),(100,160,220,255)))
        self.root.update();self.root.withdraw();self.root.update()
        self.assertTrue(gw.u32.IsWindowVisible(c.layer.hwnd))
        self.assertTrue(c.layer.present(Image.new('RGBA',(c.size,c.size),(50,150,200,255)),120,120))
