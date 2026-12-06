"""Run with the project virtualenv Python. Output is a portable directory."""
from pathlib import Path
import PyInstaller.__main__
root = Path(__file__).resolve().parent
args = [str(root/'fish_launcher.py'),'--name=BigFishPet','--onedir','--console','--noconfirm','--clean',
        '--distpath='+str(root/'release'),'--workpath='+str(root/'build'),
        '--collect-all=mediapipe','--exclude-module=torch','--exclude-module=ultralytics',
        '--exclude-module=pandas',
        '--exclude-module=IPython','--exclude-module=pytest']
for f in root.glob('*.py'):
    if not f.name.startswith(('test_','make_','build_','import_')):
        args += ['--add-data='+str(f)+':.']
args += ['--add-data='+str(root/'persona_lines.json')+':.']
for name in ['face_landmarker.task','hand_landmarker.task','meme_resources/memes','meme_resources/LICENSES','skins','原图素材']:
    dest = str(Path(name).parent) if Path(name).is_file() else name
    args += ['--add-data='+str(root/name)+':'+dest]
for name in ['fish_camera','fish_core','fish_config','fish_gestures','fish_wave','fish_gaze','fish_runtime',
             'pet_micro','free_character','skin_manager','pet_cognition','pet_runtime','pet_persona','pet_growth','pet_lines','pet_diary',
             'pet_memory','pet_consolidate','pet_metacog','pet_policy','pet_predict','pet_salience',
             'he','pet_brain','pet_link','pet_log','pet_settings','pet_stats','pet_reminders',
             'glass_ui','glass_kit','glass_win','表情包桌宠','摄像头桌宠','大肥鱼','PIL.ImageTk']:
    args += ['--hidden-import='+name]
PyInstaller.__main__.run(args)
