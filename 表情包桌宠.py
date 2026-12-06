"""播放资源包原有 GIF 动作帧，不生成旋转/缩放伪动作。"""
from pathlib import Path
import argparse
import tkinter as tk
from tkinter import messagebox
from PIL import Image, ImageTk

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / 'meme_resources' / 'memes'
LABELS = {'affection':'亲近','entertainment':'娱乐','food':'吃饭','greeting':'招呼', 'happy':'开心','money':'Token','reply':'待机','shy':'害羞','sleep':'睡觉','surprised':'惊讶','teasing':'搞怪'}


def load_clip(path, size=256):
    frames, times = [], []
    with Image.open(path) as gif:
        for i in range(getattr(gif, 'n_frames', 1)):
            gif.seek(i)
            # Pillow 的 seek/convert 保留 GIF disposal 后的完整画面。
            frame = gif.convert('RGBA')
            frame.thumbnail((size, size), Image.Resampling.LANCZOS)
            canvas = Image.new('RGBA', (size,size), '#ff00ff')
            canvas.alpha_composite(frame, ((size-frame.width)//2,(size-frame.height)//2))
            frames.append(canvas.convert('RGB'))
            times.append(max(20, int(gif.info.get('duration', 100))))
    return frames, times


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--smoke-test', action='store_true')
    args = parser.parse_args()
    root = tk.Tk()
    root.title('蓝色大肥鱼 · 表情包真帧版')
    root.overrideredirect(True)
    root.attributes('-topmost', True)
    root.configure(bg='#ff00ff')
    root.wm_attributes('-transparentcolor', '#ff00ff')
    root.geometry(f'290x320+{max(0,root.winfo_screenwidth()-320)}+{max(0,root.winfo_screenheight()-390)}')
    bubble = tk.Label(root,bg='#edf5ff',fg='#234568',font=('Microsoft YaHei',10),wraplength=280)
    bubble.pack(pady=4)
    portrait = tk.Label(root,bg='#ff00ff',bd=0)
    portrait.pack(expand=True)
    clips = {}
    current = None
    index = loops = 0
    task = None
    drag = {}
    always = tk.BooleanVar(value=True)
    idle = 'reply/001-idle.gif'

    def ensure(name):
        if name not in clips:
            images,times = load_clip(ASSETS/name)
            clips[name] = ([ImageTk.PhotoImage(im,master=root) for im in images], times)
        return clips[name]

    def tick():
        nonlocal index, loops, task
        seq,times = ensure(current)
        portrait.configure(image=seq[index])
        duration = times[index]
        index += 1
        if index == len(seq):
            index = 0
            if loops:
                loops -= 1
                if loops == 0:
                    task = root.after(duration,lambda:play(idle,'陪你待机。右键选择全部动作。',0))
                    return
        task = root.after(duration,tick)

    def play(name, words=None, count=2):
        nonlocal current,index,loops,task
        try:
            ensure(name)
        except Exception as exc:
            messagebox.showerror('资源无法播放',str(exc),parent=root)
            return
        if task is not None:
            root.after_cancel(task)
        current,index,loops = name,0,count
        bubble.configure(text=words or Path(name).stem)
        tick()

    def about():
        messagebox.showinfo('素材来源与署名','作者：YunYueSama\nhttps://github.com/YunYueSama/codex-deepseek-pet\n\n整理：wedfkewn/blue-fat-fish-meme-pack\n使用资源包原有GIF的动作帧及原始帧时长，未补画。\n完整许可见 meme_resources/LICENSES。\n后续资源放入 memes 子目录后，右键刷新即可。',parent=root)

    menu = tk.Menu(root,tearoff=False)
    def rebuild():
        menu.delete(0,'end')
        menu.add_command(label='待机',command=lambda:play(idle,'陪你待机。',0))
        menu.add_command(label='喂饭',command=lambda:play('food/001-eat.gif','开饭啦！'))
        menu.add_command(label='摸摸头',command=lambda:play('affection/001-tail-sway.gif','摇摇尾巴。'))
        menu.add_command(label='睡觉',command=lambda:play('sleep/001-sleep.gif','眯一会儿……',0))
        all_actions=tk.Menu(menu,tearoff=False)
        groups = {}
        for path in sorted(p for p in ASSETS.rglob('*') if p.suffix.lower() in ('.gif', '.apng')):
            name=path.relative_to(ASSETS).as_posix()
            group = path.parent.name
            if group not in groups:
                groups[group] = tk.Menu(all_actions,tearoff=False)
                all_actions.add_cascade(label=LABELS.get(group,group),menu=groups[group])
            groups[group].add_command(label=path.stem,command=lambda n=name:play(n))
        menu.add_cascade(label='全部真实动作帧',menu=all_actions)
        def refresh():
            clips.clear();rebuild();play(idle,'资源列表已刷新。',0)
        menu.add_command(label='刷新新增资源',command=refresh)
        menu.add_checkbutton(label='置顶',variable=always,command=lambda:root.attributes('-topmost',always.get()))
        menu.add_command(label='关于与素材署名',command=about)
        menu.add_command(label='退出',command=root.destroy)
    rebuild()

    def down(e):
        drag.update(x=e.x_root,y=e.y_root,wx=root.winfo_x(),wy=root.winfo_y(),moved=False)
    def move(e):
        if not drag:return
        dx,dy=e.x_root-drag['x'],e.y_root-drag['y']
        if abs(dx)+abs(dy)>5:
            drag['moved']=True
            root.geometry(f"+{max(0,drag['wx']+dx)}+{max(0,drag['wy']+dy)}")
    def up(e):
        if drag and not drag['moved']:play('affection/001-tail-sway.gif','这次真的是角色在动。')
        drag.clear()
    def popup(e):
        try:menu.tk_popup(e.x_root,e.y_root)
        finally:menu.grab_release()
    for w in (portrait,bubble):
        w.bind('<ButtonPress-1>',down);w.bind('<B1-Motion>',move);w.bind('<ButtonRelease-1>',up);w.bind('<Button-3>',popup)
    root.bind('<Escape>',lambda e:root.destroy())
    play('greeting/001-wave.gif','你好，先和你打个招呼。',1)
    if args.smoke_test:
        names=[p.relative_to(ASSETS).as_posix() for p in sorted(p for p in ASSETS.rglob('*') if p.suffix.lower() in ('.gif', '.apng'))]
        for i,name in enumerate(names):root.after(100+i*100,lambda n=name:play(n))
        root.after(3000,root.destroy)
    root.mainloop()


if __name__=='__main__':
    main()
