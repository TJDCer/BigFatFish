import os
import sys
from pathlib import Path

def user_dir():
    if getattr(sys, 'frozen', False):
        return Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'BigFishPet'
    return Path(__file__).resolve().parent
