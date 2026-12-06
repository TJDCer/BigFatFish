"""Package reviewable current sources and a verified frozen Windows application."""
import argparse,hashlib,json,zipfile
from pathlib import Path
from skin_manager import NAMES
ROOT=Path(__file__).resolve().parent
OUT=ROOT/'release';TAG='2026-12-06'
REPORT="""BigFishPet latest / 2026-12-06
Included: six skin layouts, independent roaming character, hand waves, micro interactions, persona/growth presentation.
Related tests: 94 PASS; final capture isolation checks: 43 PASS; six skin smoke tests PASS.
Full unittest discovery: 405 tests, 9 failures and 10 errors in pre-existing legacy persona/brain/CLI compatibility. Not a fully green test suite.
Windows minimal edition excludes PyTorch / Ultralytics / automatic YOLO cup recognition.
No developer settings, growth, memories, diaries or runtime logs included.
"""
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def source():
    files=set()
    for pattern in ('*.py','*.md','*.cmd','*.task','requirements-release.txt','README-release.txt','yolo11n.pt'):
        files.update(ROOT.glob(pattern))
    for name in ('meme_resources/memes','meme_resources/LICENSES','replays','release-notices','原图素材','skin_external'):
        files.update(p for p in (ROOT/name).rglob('*') if p.is_file())
    for name in NAMES:
        files.update(p for p in (ROOT/'skins'/name).rglob('*') if p.is_file())
    files.update(p for p in (ROOT/'skins').glob('*') if p.is_file())
    files.add(ROOT/'persona_lines.json')
    for folder in ('meme_resources','action_packs/dsh-fish','action_packs/blue-whale'):
        files.update(p for p in (ROOT/folder).glob('*') if p.is_file() and ('LICENSE' in p.name or p.name in ('source_index.json','sources.json','manifest.json','README.md')))
    target=OUT/f'BigFishPet-{TAG}-source.zip'
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for p in sorted(files):z.write(p,'BigFishPet-source/'+p.relative_to(ROOT).as_posix())
        z.writestr('BigFishPet-source/VALIDATION.txt',REPORT+((OUT/'FROZEN-VALIDATION.txt').read_text(encoding='utf-8') if (OUT/'FROZEN-VALIDATION.txt').exists() else ''))
        z.writestr('BigFishPet-source/SOURCE-SHA256.json',json.dumps({p.relative_to(ROOT).as_posix():sha(p) for p in sorted(files)},ensure_ascii=False,indent=2))
    return target

def app():
    bundle=OUT/'BigFishPet'
    (bundle/'使用说明.txt').write_text((ROOT/'README-release.txt').read_text(encoding='utf-8'),encoding='utf-8')
    (bundle/'FROZEN-VALIDATION.txt').write_text((OUT/'FROZEN-VALIDATION.txt').read_text(encoding='utf-8'),encoding='utf-8')
    (bundle/'VALIDATION.txt').write_text(REPORT+'Frozen validation: six skins GUI smoke PASS, --no-micro smoke PASS, piped offline backend PASS.\n',encoding='utf-8')
    target=OUT/f'BigFishPet-{TAG}-Windows-x64-minimal.zip'
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for p in sorted(bundle.rglob('*')):
            if not p.is_file():continue
            parts=p.relative_to(bundle).parts
            if len(parts)>2 and parts[:2]==('_internal','skins') and parts[2] not in (*NAMES,'README.md','THIRD_PARTY.md','TEXTURE-LICENSE.txt','external-sources.json','EXTERNAL-SHA256.json','contact_sheet.png'):continue
            z.write(p,'BigFishPet/'+p.relative_to(bundle).as_posix())
    return target

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--source-only',action='store_true');args=parser.parse_args();OUT.mkdir(exist_ok=True)
    paths=[source()]
    if not args.source_only:paths.append(app())
    for p in paths:
        with zipfile.ZipFile(p) as z:
            bad=z.testzip()
            if bad:raise ValueError(bad)
        print(f'{p.name}: {p.stat().st_size/1024**2:.1f} MiB, ZIP integrity PASS')
    (OUT/'SHA256SUMS-latest.txt').write_text(''.join(sha(p)+'  '+p.name+'\n' for p in paths),encoding='utf-8')
if __name__=='__main__':main()
