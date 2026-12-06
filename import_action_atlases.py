"""Crop authored atlas cells without synthesizing motion; preserve declared timing."""
from pathlib import Path
import re,json
from PIL import Image
ROOT=Path(__file__).resolve().parent
OUT=ROOT/'meme_resources/memes'
DSH=ROOT/'action_packs/dsh-fish'

def save(sheet,cols,cell,indices,durations,target):
    frames=[]
    for i in indices:
        x,y=i%cols*cell[0],i//cols*cell[1]
        if x+cell[0]>sheet.width or y+cell[1]>sheet.height:raise ValueError(target)
        frame=sheet.crop((x,y,x+cell[0],y+cell[1])).convert('RGBA')
        if not frame.getchannel('A').getbbox():raise ValueError(f'Empty cell {i}: {target}')
        frames.append(frame)
    target.parent.mkdir(parents=True,exist_ok=True)
    frames[0].save(target,format='PNG',save_all=True,append_images=frames[1:],duration=durations,loop=0,disposal=0,blend=0)
    return len(frames)

def main():
    text=(DSH/'lib/animation/manifest-defaults.mjs').read_text(encoding='utf8')
    dims={'base':('spritesheet.png',8),'idle':('spritesheet-idle.png',6),'work':('spritesheet-work.png',6),'food':('spritesheet-food.png',6),'story':('spritesheet-story.png',9)}
    entries=[]
    # Parse only single-line literal animation records, never execute downloaded JS.
    for line in text.splitlines():
        m=re.search(r"\{ id: '([^']+)', sheet: '([^']+)'",line)
        if not m:continue
        name,sheet=m.groups()
        if name=='gaze':continue  # Direction poses are not a continuous action.
        spec,cols=dims[sheet]
        explicit=re.search(r'frames: \[([^]]+)\]',line)
        if explicit:indices=[int(x) for x in explicit[1].split(',')]
        else:
            row=int(re.search(r'row: (\d+)',line)[1]);n=int(re.search(r'frames: (\d+)',line)[1]);indices=list(range(row*cols,row*cols+n))
        times=re.search(r'frameDurationsMs: \[([^]]+)\]',line)
        durations=[int(v) for v in times[1].split(',')] if times else [round(1000/float(re.search(r'fps: ([\d.]+)',line)[1]))]*len(indices)
        path=OUT/'dsh-actions'/f'{name}.apng'
        with Image.open(DSH/'lib/skins/deepseek-chan'/spec) as im:save(im,cols,(256,256),indices,durations,path)
        entries.append({'file':str(path.relative_to(ROOT)),'source':spec,'indices':indices,'duration_ms':durations,'pack':'dsh-fish'})
    # Codex v2 base rows. Gaze remains separate rather than mislabeled animation.
    counts=[6,8,8,4,5,8,6,6,6]
    names=['idle','runRight','runLeft','wave','jump','failed','waiting','running','review']
    with Image.open(ROOT/'action_packs/blue-whale/spritesheet.webp') as sheet:
        assert sheet.size==(1536,2288)
        for row,(name,n) in enumerate(zip(names,counts)):
            indices=list(range(row*8,row*8+n));durations=[150]*n
            path=OUT/'blue-whale-actions'/f'{name}.apng';save(sheet,8,(192,208),indices,durations,path)
            entries.append({'file':str(path.relative_to(ROOT)),'indices':indices,'duration_ms':durations,'pack':'blue-whale','timing':'preview default, no authored timing in pet.json'})
    p=ROOT/'action_packs/imported_actions.json';p.write_text(json.dumps(entries,ensure_ascii=False,indent=2),encoding='utf8')
    print('Imported',len(entries),'authored action clips as lossless APNG; direction poses excluded')

if __name__=='__main__':main()
