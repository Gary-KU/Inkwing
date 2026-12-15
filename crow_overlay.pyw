import os,sys,ctypes as C,ctypes.wintypes as W,threading,time,queue,tkinter as tk,requests,re,functools
import crow_shortcut
from pathlib import Path
if '--code' in sys.argv:
 import runpy
 runpy.run_path(str(Path(__file__).with_name('crow_code.pyw')),run_name='__main__')
 sys.exit()
from PIL import Image,ImageTk,ImageFont,ImageGrab,ImageDraw,ImageOps,ImageChops
from crow_style import THEMES, theme_name, save_theme, palette
U=C.windll.user32
U.SetProcessDpiAwarenessContext(C.c_void_p(-4))
B=Path(__file__).resolve().parent
if getattr(sys,'frozen',False):B=Path(sys.executable).parent/'runtime'
elif not (B/'tesseract54.dll').is_file():B=Path(os.environ['LOCALAPPDATA'])/'Programs'/'Crow Translate'/'bin'
os.environ['OMP_THREAD_LIMIT']='2'
dll=os.add_dll_directory(str(B))
lib=C.CDLL(str(B/'tesseract54.dll'))
P=C.c_void_p; I=C.c_int; S=C.c_char_p
def func(name,r,*a):
 f=getattr(lib,'Tess'+name); f.argtypes=a; f.restype=r; return f
api=func('BaseAPICreate',P)()
init=func('BaseAPIInit3',I,P,S,S)
setimg=func('BaseAPISetImage',None,P,S,I,I,I,I)
psm=func('BaseAPISetPageSegMode',None,P,I)
tsv=func('BaseAPIGetTsvText',P,P,I)
free=func('DeleteText',None,P)
@functools.cache
def prepare():
 if init(api,str(B/'tessdata').encode(),b'eng+chi_sim'): raise RuntimeError('OCR')
def read(im):
 prepare()
 w,h=im.size
 gray=im.convert('L')
 if gray.resize((1,1)).getpixel((0,0))<128:gray=ImageOps.invert(gray)
 gray=ImageOps.autocontrast(gray)
 # Find separated ink bands before deciding a short crop is a single line.
 rows=gray.point(lambda n:255 if n<155 else 0).getprojection()[1]
 bands=[];start=None
 for j,inked in enumerate(rows+[0]):
  if inked and start is None:start=j
  if not inked and start is not None:
   if j-start>=4:bands.append(j-start)
   start=None
 single=len(bands)==1 and h<120 and w>h
 scale=min(3.6 if bands and max(bands)<=13 else 2.4,3200/max(w,h))
 mode=7 if single else 3 if h>180 and len(bands)>3 else 6
 def attempt(z,layout):
  a=gray.resize((max(1,round(w*z)),max(1,round(h*z))),Image.Resampling.LANCZOS)
  a=ImageOps.expand(a,16,255)
  psm(api,layout)
  setimg(api,a.tobytes(),a.width,a.height,1,a.width)
  p=tsv(api,0)
  if not p:return [],0
  try:lines=C.string_at(p).decode('utf8','replace').splitlines()
  finally:free(p)
  groups={};scores=[]
  for row in lines:
   v=row.split('\t',11)
   if len(v)!=12 or v[0]!='5' or not v[11].strip() or float(v[10])<22:continue
   x,y,b,d=map(int,v[6:10])
   groups.setdefault(tuple(v[1:4]),[]).append(((x-16)/z,(y-16)/z,(x+b-16)/z,(y+d-16)/z,v[11]))
   scores.append(float(v[10]))
  result=[]
  for g in groups.values():
   txt=re.sub(r'(?<=[一-鿿]) +(?=[一-鿿])','',' '.join(q[4] for q in g))
   if any(c.isalnum() for c in txt):
    result.append((tuple(round(f(q[i] for q in g)) for i,f in enumerate([min,min,max,max])),txt))
  return result,sum(scores)/max(1,len(scores)) if result else 0
 best,confidence=attempt(scale,mode)
 if not best or confidence<74:
  alt,score=attempt(min(3200/max(w,h),2.4 if scale>3 else 3.4),6 if mode!=6 else 11)
  if score>confidence:best=alt
 return best

import crow_translate as tr
translator=tr.Translator()
engine=tr.load_engine()
def translate(text,mode=0,provider=None,active=lambda:True):
 if '--offline' in sys.argv and test:return {'Good morning':'早上好','Hello world':'你好世界'}[text]
 source,target=options[mode][1:] if mode else ('auto','')
 return translator.translate(text,source,target,provider or engine,active)[0]
if '--test' in sys.argv:
 for txt in ['Good morning','Hello world']:
  im=Image.new('RGB',(340,80),'white')
  ImageDraw.Draw(im).text((16,8),txt,font=ImageFont.truetype('arial.ttf',40),fill='black')
  res=read(im); print(res,flush=True); print(ascii(translate(res[0][1])),flush=True)
 func('BaseAPIDelete',None,P)(api);sys.exit()

test='--verify' in sys.argv
root=tk.Tk();root.withdraw()
X,Y,Wd,H=[U.GetSystemMetrics(i) for i in range(76,80)]
key='#ff00fe'; ink='#161826'; mint='#63f5c1'; blue='#335aff'
U.GetParent.restype=W.HWND
def handle(w):return U.GetParent(w.winfo_id())
def window():
 w=tk.Toplevel(root);w.withdraw();w.overrideredirect(True);w.attributes('-topmost',True)
 w.configure(bg=key);w.attributes('-transparentcolor',key)
 return w
def place(w,x,y,width,height):
 if w.winfo_ismapped() and (w.winfo_rootx(),w.winfo_rooty(),w.winfo_width(),w.winfo_height())==(x,y,width,height):return
 w.geometry(f'{width}x{height}+{x}+{y}')
 w.update_idletasks();w.deiconify();w.update_idletasks()
 U.SetWindowPos(handle(w),-1,x,y,width,height,0x50)
def actual(w):
 r=W.RECT();U.GetWindowRect(handle(w),C.byref(r))
 return r.left,r.top,r.right,r.bottom
def exclude(w):
 h=handle(w)
 U.SetWindowDisplayAffinity(h,17)
bar=window();cv=tk.Canvas(bar,bg=key,highlightthickness=0);cv.pack(fill='both',expand=True)
overlay=window();pane=tk.Label(overlay,bg=key,bd=0);pane.pack(fill='both',expand=True)
sel=window();sel.attributes('-transparentcolor','');sel.attributes('-alpha',.29)
sc=tk.Canvas(sel,bg='#0c1833',cursor='crosshair',highlightthickness=0);sc.pack(fill='both',expand=True)
jobs=queue.Queue();done=queue.Queue()
epoch=0;region=None;live=False;pause=False;show=True;busy=False;last=None;answer='';phase='idle'
bw=554;bh=62;gap=16
# Pixel edges shared by drawing, hover and click dispatch.
home_tools=(('bird',65),('single',174),('live',319),('code',427),('history',469),('menu',509),('close',bw))
run_tools=(('bird',60),('lang',196),('swap',239),('retry',310),('pin',367),('code',427),*home_tools[-3:])
def tool_at(x):
 if not 0<=x<bw:return ''
 if phase=='pick':return 'close' if x>=509 else ''
 return next(tool for tool,right in (home_tools if phase=='idle' else run_tools) if x<right)

card=window()
card.attributes('-transparentcolor','')
card.attributes('-alpha',.98)
box=tk.Frame(card);box.pack(fill='both',expand=True,padx=1,pady=1)
cap=tk.Frame(box);cap.pack(fill='x',padx=15,pady=(9,7))
title=tk.Label(cap,text='译文',font=('Microsoft YaHei UI',-16,'bold'),bd=0,padx=3)
title.pack(side='left')
divider=tk.Frame(box,height=1);divider.pack(fill='x',padx=15)
preview=tk.Label(box,font=('Microsoft YaHei UI',-15),anchor='w',bd=0,padx=13,pady=7)
foot=tk.Frame(box);foot.pack(side='bottom',fill='x',padx=14,pady=(6,8))
metric=tk.Label(foot,font=('Microsoft YaHei UI',-12))
metric.pack(side='right',padx=4)
panel=tk.Frame(box);panel.pack(fill='both',expand=True,padx=13,pady=(9,0))
body=tk.Text(panel,font=('Microsoft YaHei UI',-19,'bold'),bd=0,highlightthickness=0,wrap='char',
             spacing3=3,padx=13,pady=7,cursor='xterm',width=1,height=1)
body.pack(fill='both',expand=True)

pinned=None;dragging=None;cover=False;cached=None;direction=0
options=[('中英互译','auto',''),('英文 → 中文','en','zh-CN'),('中文 → 英文','zh-CN','en'),('自动 → 中文','auto','zh-CN'),('自动 → 英文','auto','en')]
class MI(C.Structure):
 _fields_=[('size',W.DWORD),('screen',W.RECT),('work',W.RECT),('flags',W.DWORD)]
U.MonitorFromRect.restype=P
def workarea(rect):
 mi=MI();mi.size=C.sizeof(mi)
 h=U.MonitorFromRect(C.byref(W.RECT(*rect)),2)
 if U.GetMonitorInfoW(P(h),C.byref(mi)):
  r=mi.work;return r.left,r.top,r.right,r.bottom
 return X,Y,X+Wd,Y+H
def dock(rect,w,h,area):
 x,y,r,b=rect;l,t,e,d=area
 def clamp(a,b):return max(l,min(a,e-w)),max(t,min(b,d-h))
 if pinned:return clamp(*pinned)
 pts=[(x,b+10),(x,y-h-10),(r+10,y),(x-w-10,y),(e-w,d-h),(l,t),(e-w,t),(l,d-h)]
 def overlap(pt):
  a,c=pt;return max(0,min(a+w,r)-max(a,x))*max(0,min(c+h,b)-max(c,y))
 return min([clamp(*pt) for pt in pts],key=overlap)
def grab(e):
 global dragging
 if e.widget in buttons or e.widget in icon_buttons.values():return
 if phase!='run' or (e.widget==body and e.state & 1):return
 if dragging:release(None)
 dragging=[e.widget,e.x_root,e.y_root,*actual(bar)[:2],False,e.x]
 e.widget.grab_set()
 if e.widget==body:body.focus_set()
 root.after(15,follow,dragging)
 return 'break'
def shift(x,y):
 global pinned
 if not dragging or not region:return
 owner,x0,y0,left,top,moved,_=dragging
 dx=x-x0;dy=y-y0
 if not moved and max(abs(dx),abs(dy))<5:return
 dragging[5]=True
 pinned=left+dx,top+dy
 visible=card.winfo_ismapped()
 w=actual(card)[2]-actual(card)[0] if visible else bw
 h=actual(card)[3]-actual(card)[1]+bh+gap if visible else bh
 a,b=dock(region,w,h,workarea((x,y,x+1,y+1)))
 pinned=(a,b)
 for win,yy in ((bar,b),(card,b+bh+gap)):
  if win==card and not visible:continue
  win.geometry(f'+{a}+{yy}')
  U.SetWindowPos(handle(win),-1,a,yy,0,0,0x11)
def follow(state):
 if dragging is not state:return
 if not U.GetAsyncKeyState(1)&32768:
  if state[5]:release(None)
  return
 shift(*root.winfo_pointerxy())
 root.after(15,follow,state)
def move(e):
 if dragging:
  shift(e.x_root,e.y_root)
  return 'break'
def release(e):
 global dragging,mouseWas
 if not dragging:return
 if e:shift(e.x_root,e.y_root)
 owner,_,_,_,_,moved,x=dragging
 dragging=None;mouseWas=True
 if owner.grab_current()==owner:owner.grab_release()
 if not moved and e and owner==cv:
  e.x=x;click(e)
 return 'break'
def barpress(e):
 if phase=='run':return grab(e)
 click(e)
 return 'break'
for widget in (cap,title,metric,cv,body,box,card,preview,panel,divider,foot):
 widget.bind('<ButtonPress-1>',barpress if widget==cv else grab)
 widget.bind('<B1-Motion>',move);widget.bind('<ButtonRelease-1>',release)
 if widget not in (cv,card):widget.configure(cursor='fleur')
def drawlayer():
 if not cover or not show or not answer or not region:
  overlay.withdraw();return
 x,y,r,b=region
 place(overlay,x,y,r-x,b-y);exclude(overlay)
 h=handle(overlay);U.SetWindowLongW(h,-20,U.GetWindowLongW(h,-20)|32|0x8000000)
 bar.lift();card.lift()
def toggle():
 global cover
 cover=not cover;drawlayer();paint()
def choose(i):
 global direction,epoch,answer,busy,began,show
 direction=i;paint()
 if phase!='run' or not cached:return
 epoch+=1;busy=True;answer='';show=True;began=time.perf_counter()
 overlay.withdraw();jobs.put((epoch,*cached,direction,engine));paint('翻译中…')
langs=tk.Menu(root,tearoff=0,font=('Microsoft YaHei UI',11))
def language_menu():
 langs.delete(0,'end')
 for i,(name,_,_) in enumerate(options):
  langs.add_command(label=('✓  ' if i==direction else '    ')+name,command=lambda i=i:choose(i))
 langs.tk_popup(bar.winfo_rootx()+45,bar.winfo_rooty()+bh)


import subprocess
locked=False;expanded=False;hover='';peeking=False;history=[];speech=None;mouseWas=False;notice='';tipjob=None
dark=None;hint='';popup=None
appearance=None
theme_choice=tk.StringVar(root)
def apply_theme(name):
 global appearance,dark,fg,bg,plate,accent,soft,muted,colors
 appearance=name;theme_choice.set(name)
 colors=palette(name);dark=name==THEMES[1]
 fg,bg,plate,accent,soft,muted=(colors[k] for k in ('ink','bg','paper','accent','hover','mute'))
 glass=name==THEMES[0]
 card.configure(bg='#ffffff' if glass else colors['line'])
 bar.attributes('-alpha',.965 if glass else .99)
 if card.winfo_ismapped():card.attributes('-alpha',.965 if glass else .99)
 for w in (box,cap,metric,title,foot):w.configure(bg=bg)
 divider.configure(bg='#f7fbff' if glass else colors['line'])
 title.configure(fg=fg);metric.configure(fg=muted)
 preview.configure(fg=fg,bg=colors['hint'] if glass or dark else '#f8e9e2')
 paper='#d0e2ff' if glass else plate if dark else '#dcefd8'
 panel.configure(bg=paper)
 body.configure(bg=paper,fg=accent if glass else fg,selectbackground=colors['active'],
                selectforeground=colors['on_primary'])
 for w in buttons:w.configure(bg=bg,fg=accent)
 for w in (menu,langs,style_menu,engine_menu):
  w.configure(bg=plate,fg=fg,activebackground=soft,activeforeground=fg)
 for name,w in icon_buttons.items():paint_icon(w,name)
 paint()

def choose_theme(name):
 try:save_theme(name)
 except OSError:
  from tkinter import messagebox
  messagebox.showwarning('小乌鸦','无法保存外观设置。',parent=bar)
  theme_choice.set(appearance);return
 apply_theme(name)

def theme():
 if not dragging and phase!='pick':
  name=theme_name()
  if appearance!=name:apply_theme(name)
 root.after(1400,theme)

def clip_panel(e):
 if e.width<2 or e.height<2:return
 g=C.windll.gdi32;g.CreateRoundRectRgn.restype=P
 d=20 if appearance!=THEMES[1] else 12
 if getattr(e.widget,'clip_size',None)==(e.width,e.height,d):return
 e.widget.clip_size=(e.width,e.height,d)
 shape=g.CreateRoundRectRgn(0,0,e.width+1,e.height+1,d,d)
 if not U.SetWindowRgn(W.HWND(e.widget.winfo_id()),P(shape),True):g.DeleteObject(P(shape))
for w in (preview,panel):w.bind('<Configure>',clip_panel)
def roundcard(w,h):
 g=C.windll.gdi32
 g.CreateRoundRectRgn.restype=P
 shape=g.CreateRoundRectRgn(0,0,w+1,h+1,32,32)
 if not U.SetWindowRgn(handle(card),P(shape),True):g.DeleteObject(P(shape))
 corner=I(2)
 C.windll.dwmapi.DwmSetWindowAttribute(handle(card),33,C.byref(corner),4)
def fade(n=0):
 if not card.winfo_ismapped():return
 card.attributes('-alpha',(.76,.86,.94,.965 if appearance==THEMES[0] else .99)[n])
 if n<3:root.after(22,fade,n+1)
def saytip(text=''):
 global tipjob,notice
 if tipjob:root.after_cancel(tipjob)
 notice=text;metric.configure(text=notice or f'{elapsed:.2f} s')
 tipjob=root.after(1300,saytip) if text else None
def copytext(txt=None):
 value=txt if txt is not None else body.get('1.0','end-1c')
 if value:
  root.clipboard_clear();root.clipboard_append(value);saytip('已复制 ✓')
 return 'break'
def quiet():
 global speech
 if speech and speech.poll() is None:speech.terminate()
 speech=None
def speak():
 global speech
 if speech and speech.poll() is None:quiet();saytip('朗读已停止');return
 txt=body.get('1.0','end-1c')
 if not txt:return
 code="""[Console]::InputEncoding=[Text.Encoding]::UTF8;$t=[Console]::In.ReadToEnd();$v=New-Object -ComObject SAPI.SpVoice;$lang=if($t -match '[一-鿿]'){'804'}else{'409'};$voices=$v.GetVoices("Language=$lang");if($voices.Count){$v.Voice=$voices.Item(0)};[void]$v.Speak($t,16)"""
 speech=subprocess.Popen([str(Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'),'-NoProfile','-NonInteractive','-Command',code],stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
 proc=speech
 threading.Thread(target=lambda:proc.communicate(txt.encode('utf8')),daemon=True).start()
 saytip('再点一次停止')
def remember():
 if not answer:return
 item=(original,answer)
 if item in history:history.remove(item)
 history.insert(0,item);del history[20:]
def recent():
 global popup
 if popup and popup.winfo_exists():popup.lift();return
 popup=tk.Toplevel(root);popup.title('小乌鸦  ·  本次翻译');popup.geometry('480x390');popup.configure(bg=bg);popup.attributes('-topmost',True)
 head=tk.Frame(popup,bg=bg);head.pack(fill='x',padx=18,pady=14)
 tk.Label(head,text='最近翻译',bg=bg,fg=fg,font=('Microsoft YaHei UI',13,'bold')).pack(side='left')
 tk.Button(head,text='清空',command=lambda:(history.clear(),popup.destroy()),relief='flat',fg=accent,bg=soft).pack(side='right')
 items=list(history)
 ls=tk.Listbox(popup,font=('Microsoft YaHei UI',11),bg=bg,fg=fg,selectbackground=soft,selectforeground=fg,highlightthickness=0,bd=0,activestyle='none')
 ls.pack(fill='both',expand=True,padx=18)
 for _,v in items:ls.insert('end','  '+v.replace('\n',' ')[:48])
 preview=tk.Text(popup,height=6,bg=plate,fg=fg,wrap='char',font=('Microsoft YaHei UI',10),relief='flat',padx=10,pady=6)
 preview.pack(fill='x',padx=18,pady=12)
 def select(e=None):
  preview.config(state='normal');preview.delete('1.0','end')
  preview.insert('1.0','\n\n'.join(items[ls.curselection()[0]]) if ls.curselection() else '暂无记录')
  preview.config(state='disabled')
 ls.bind('<<ListboxSelect>>',select)
 ls.bind('<Double-1>',lambda e:copytext(items[ls.curselection()[0]][1]) if ls.curselection() else None)
 if items:ls.selection_set(0)
 select()
 tk.Label(popup,text='双击复制译文   ·   仅保留最近 20 条，退出后清空',fg=muted,bg=bg).pack(pady=(0,10))
 popup.bind('<Escape>',lambda e:popup.destroy())
def pin():
 global pinned,locked
 locked=not locked
 pinned=actual(bar)[:2] if locked else None
 if answer:display()
 paint();saytip('位置已固定' if locked else '自动避让')
def swap():
 i={1:2,2:1,3:4,4:3}.get(direction)
 if not i:i=1 if re.search('[一-鿿]',original) else 2
 choose(i)
def compare():
 global show
 if not answer:return
 show=not show;display();drawlayer();paint()
def peek(on):
 global peeking
 if on and not peeking and show and answer:peeking=True;compare()
 elif not on and peeking:
  peeking=False
  if not show:compare()
 return 'break'
buttons=[]
for text,cmd in [('原文',compare),('覆盖',toggle),('最近翻译',recent),('引擎 · '+engine,lambda:engine_popup())]:
 w=tk.Label(foot,text=text,font=('Microsoft YaHei UI',-13,'bold'),cursor='hand2',padx=8,pady=4,bd=0)
 w.pack(side='left',padx=2);buttons.append(w)
 w.bind('<Button-1>',lambda e,c=cmd:c())
 w.bind('<Enter>',lambda e:e.widget.configure(bg=soft));w.bind('<Leave>',lambda e:e.widget.configure(bg=bg))

@functools.lru_cache(36)
def card_icon(name,color,fill):
 im=Image.new('RGB',(96,90),fill);d=ImageDraw.Draw(im)
 def line(*points):
  d.line([(x*3,y*3) for x,y in points],fill=color,width=5,joint='curve')
 if name=='voice':
  line((6,12),(10,12),(15,7),(15,23),(10,18),(6,18),(6,12))
  for r in (6,10):d.arc(((15-r)*3,(15-r)*3,(15+r)*3,(15+r)*3),-43,43,fill=color,width=5)
 elif name=='pin':
  line((18,6),(25,13),(22,14),(17,19),(16,23),(8,15),(12,14),(17,9),(18,6))
  line((12,19),(6,25))
 elif name=='copy':
  line((10,18),(7,18),(7,7),(18,7),(18,10))
  d.rounded_rectangle((34,33,71,70),radius=7,outline=color,width=5)
 else:
  line((10,9),(22,21));line((22,9),(10,21))
 return ImageTk.PhotoImage(im.resize((32,30),Image.Resampling.LANCZOS))

def paint_icon(w,name,over=False):
 selected=name=='pin' and locked
 fill=soft if over or selected else bg
 color=accent if selected or over else fg
 if name=='close' and over:color='#b63748';fill='#ffe0e3'
 w.photo=card_icon(name,color,fill);w.configure(image=w.photo,bg=fill)

icon_buttons={}
for name,cmd in [('close',lambda:stop()),('copy',copytext),('pin',pin),('voice',speak)]:
 w=tk.Label(cap,bd=0,padx=0,pady=0,cursor='hand2');w.pack(side='right',padx=3)
 icon_buttons[name]=w
 w.bind('<Button-1>',lambda e,c=cmd:c())
 w.bind('<Enter>',lambda e,n=name:paint_icon(e.widget,n,True))
 w.bind('<Leave>',lambda e,n=name:paint_icon(e.widget,n))

body.bind('<Double-Button-1>',lambda e:copytext())
for w in (bar,card):
 w.bind('<KeyPress-space>',lambda e:peek(True));w.bind('<KeyRelease-space>',lambda e:peek(False))
 w.bind('<FocusOut>',lambda e:peek(False))
def inside(w,x,y):
 if not w.winfo_ismapped():return False
 a,b,r,d=actual(w);return a<=x<r and b<=y<d
def interaction():
 global expanded,mouseWas,hover
 if phase=='run':
  x,y=root.winfo_pointerxy();down=bool(U.GetAsyncKeyState(1)&32768)
  around=inside(bar,x,y) or inside(card,x,y)
  if card.winfo_ismapped() and actual(bar)[0]<=x<actual(bar)[2] and actual(bar)[3]<=y<actual(card)[1]:around=True
  over=inside(bar,x,y)
  h=tool_at(x-actual(bar)[0]) if over else ''
  if (expanded,hover)!=(around,h):
   expanded=around;hover=h;paint()
  if down and not mouseWas and not around and not dragging and not live and not locked and not test and not menu.winfo_ismapped() and not langs.winfo_ismapped() and not style_menu.winfo_ismapped() and not engine_menu.winfo_ismapped() and not (popup and popup.winfo_exists()):
   stop()
  mouseWas=down
 root.after(45 if phase=='run' else 140,interaction)

def drawcard(text,heading):
 if not region or not text:
  card.withdraw();return
 x,y,r,b=region
 width=max(bw,min(672,r-x))
 size=22 if len(text)<=42 and '\n' not in text else 18
 f=font(size);count=sum(max(1,int(f.getlength(s)/(width-58))+1) for s in text.splitlines())
 # Show a short source preview without sacrificing the full original view.
 compact='  '.join(original.splitlines()).strip() if show and answer and original and engine!=tr.LOCAL else ''
 if compact:
  available=width-58
  if font(15).getlength(compact[:140])>available or len(compact)>140:
   lo,hi=0,min(140,len(compact))
   while lo<hi:
    mid=(lo+hi+1)//2
    if font(15).getlength(compact[:mid]+'…')<=available:lo=mid
    else:hi=mid-1
   compact=compact[:lo].rstrip()+'…'
  preview.configure(text=compact)
  preview.pack(before=panel,fill='x',padx=13,pady=(9,0))
 else:preview.pack_forget()
 height=min(356,125+(46 if compact else 0)+count*(size+11))
 area=workarea(region)
 left,top=dock(region,width,height+bh+gap,area)
 position(left,top)
 direction_text=options[direction][0]
 if not direction:
  direction_text='中文 → 英文' if len(re.findall('[一-鿿]',original))>len(re.findall('[A-Za-z]',original)) else '自动 → 中文'
 title.configure(text=('离线识别' if engine==tr.LOCAL else direction_text) if heading=='译文' else heading)
 metric.configure(text=notice or ('滚动查看更多    ' if height>=356 else '')+f'{elapsed:.2f} s')
 body.configure(state='normal',font=('Microsoft YaHei UI',-size,'bold'))
 body.delete('1.0','end');body.insert('1.0',text);body.configure(state='disabled')
 fresh=not card.winfo_ismapped()
 if fresh:card.attributes('-alpha',.76)
 place(card,left,actual(bar)[3]+gap,width,height);roundcard(width,height);card.lift();bar.lift()
 if fresh:fade()
 if fresh and not live and not test:body.focus_force()
def display():
 drawcard(answer if show else original,'译文' if show else '原文')
def hideall():
 card.withdraw();overlay.withdraw()

elapsed=0;original='';began=0
@functools.lru_cache(18)
def barface(size,bold):
 return ImageFont.truetype('msyhbd.ttc' if bold else 'msyh.ttc',size*3)

@functools.lru_cache(40)
def toolbar_image(name,state,hot,over,lang,is_live,paused,fixed,status,available):
 # Paint at 3x for crisp shortcut caps and strokes on the transparent toolbar.
 p=palette(name);glass=name==THEMES[0];editor=name==THEMES[1];warm=name==THEMES[2]
 ink=p['ink'];mark=p['accent'];muted=p['mute']
 w,h=bw*3,bh*3
 light,shade=('#eef6ff','#c9dfff') if glass else (('#252c30','#171d21') if editor else ('#fffdf9','#fff3e9'))
 im=ImageOps.colorize(Image.linear_gradient('L').resize((w,h)),light,shade)
 d=ImageDraw.Draw(im)
 def box(a,b,c,e,r,fill,edge=None):
  d.rounded_rectangle((a*3,b*3,c*3,e*3),r*3,fill=fill,outline=edge,width=3)
 def stroke(points,color,width=5):
  d.line([(x*3,y*3) for x,y in points],fill=color,width=width,joint='curve')
 def text(x,y,s,size=14,color=ink,bold=True):
  face=barface(size,bold);a,b,c,e=d.textbbox((0,0),s,font=face)
  d.text((round(x*3-(a+c)/2),round(y*3-(b+e)/2)),s,fill=color,font=face)
 radius=17 if editor else 30
 box(.5,.5,bw-1,bh-1,radius,None,'#ffffff' if glass else '#68777c' if editor else '#eddfd5')
 if editor:box(11,10,53,52,12,'#6ee5a1')
 if hot=='bird' and not editor:box(9,8,55,54,22,p['hover'])
 tools=home_tools if state=='idle' else run_tools
 bounds={k:(a,b) for (_,a),(k,b) in zip((('',0),*tools),tools)}
 if state=='idle':
  if glass:box(64,10,427,52,14,'#eaf2ff','#f9fdff')
  for idx,(tool,label,keys) in enumerate((('single','单次','Alt X'),('live','实时','Alt Shift X'),('code','代码','Alt C'))):
   a,b=bounds[tool];center=(a+b)/2
   if warm:box(a+3,11,b-3,51,14,('#deecdd','#ffdfce','#e8e2fa')[idx])
   if hot==tool:box(a+3,11,b-3,51,12,p['hover'])
   if not warm and idx:
    stroke([(a,20),(a,42)],p['line'],3)
   if tool=='code' and not available:
    text(center,31,'代码解读',14,muted);continue
   caps=keys.split() if warm else [keys]
   cap_widths=[round(barface(12 if warm else 13,False).getlength(key)/3)+ (9 if warm else 14) for key in caps]
   x=center-(39+sum(cap_widths)+3*(len(caps)-1))/2
   text(x+15,31,label,15)
   x+=39
   for key,size in zip(caps,cap_widths):
    box(x,19,x+size,44,6,'#30383d' if editor else '#fffdf9' if warm else '#d8e7ff',
        '#657076' if editor else '#dfd5cf' if warm else '#ffffff')
    text(x+size/2,31,key,12 if warm else 13,ink,False);x+=size+3
 elif state=='pick':
  text(bw/2,31,('实时' if is_live else '单次')+'   ·   框住文字，松手开译',15)
 else:
  for tool in ('lang','swap','retry','pin','code'):
   a,b=bounds[tool]
   if hot==tool or tool=='lang' or (tool=='pin' and fixed and over):
    box(a+2,12,b-2,50,11,p['hover'] if hot==tool else p['tile'])
  text(119,31,lang,14,mark)
  stroke([(172,29),(176,33),(180,29)],mark)
  for dy,sign in ((-4,1),(4,-1)):
   end=217+sign*9
   stroke([(217-sign*9,31+dy),(end,31+dy),(end-sign*4,31+dy-sign*4)],mark)
  if over:
   text(275,31,('继续' if paused else '暂停') if is_live else '重译',14)
   text(339,31,'已固定' if fixed else '固定',13,mark if fixed else ink)
  elif status:text(303,31,status,13,muted,False)
  else:
   d.ellipse((784,82,808,106),fill='#efab49' if paused else '#18b785')
   text(310,31,'已固定' if fixed else '已暂停' if paused else '实时' if is_live else '单次',13,muted)
  text(397,31,'代码',14,ink if available else muted)
 for tool in ('history','menu','close'):
  if state=='pick' and tool!='close':continue
  a,b=bounds[tool];x=round((a+b)/2)
  color=ink
  if hot==tool:
   box(x-17,14,x+17,48,17,'#ffdbdf' if tool=='close' else p['hover'])
   if tool=='close':color='#ad2c3b'
  elif warm:box(x-16,15,x+16,47,16,'#eef1e7' if tool=='history' else '#f6ece5')
  if tool=='history':
   d.ellipse(((x-9)*3,66,(x+9)*3,120),outline=color,width=5)
   stroke([(x,25),(x,31),(x+5,34)],color)
  elif tool=='menu':
   for dx in (-6,0,6):d.ellipse(((x+dx)*3-5,88,(x+dx)*3+5,98),fill=color)
  else:
   stroke([(x-6,25),(x+6,37)],color,6);stroke([(x+6,25),(x-6,37)],color,6)
 im=im.resize((bw,bh),Image.Resampling.LANCZOS)
 mask=Image.new('1',(bw,bh))
 ImageDraw.Draw(mask).rounded_rectangle((0,0,bw-1,bh-1),radius,fill=1)
 im.putalpha(mask.convert('L'))
 return im

@functools.lru_cache(18)
def mascot(name,blink,mood):
 im=Image.new('RGBA',(174,174));d=ImageDraw.Draw(im)
 fur='#36302f' if name==THEMES[2] else '#252635'
 def oval(a,b,c,e,fill):d.ellipse((3*a,3*b,3*c,3*e),fill=fill)
 oval(19,6,25,17,fur);oval(24,5,31,16,fur)
 oval(8,11,50,50,fur);oval(6,29,15,43,'#343442')
 oval(11,32,47,50,fur)
 for x in (23,39):
  if blink:d.line(((x-4)*3,85,(x+4)*3,85),fill='white',width=5)
  else:
   oval(x-5,22,x+5,33,'#fffefa')
   y=23 if mood=='busy' else 26
   oval(x-1,y,x+4,y+6,'#10111a')
 oval(16,34,21,37,'#f4979c');oval(42,33,47,36,'#f4979c')
 oval(28,30,35,36,'#ffb73d')
 d.polygon([(84,99),(108,101),(94,109)],fill='#ea9224')
 if mood=='busy':oval(41,8,50,17,'#21bc86')
 if mood=='error':
  oval(41,5,53,17,'#ffbd57')
  d.text((141,32),'?',font=barface(11,True),anchor='mm',fill='#402701')
 return im.resize((54,54),Image.Resampling.LANCZOS)

def bird(blink=False):
 cv.delete('bird')
 mood='busy' if busy else 'error' if phase=='run' and any(s in hint for s in ('失败','没看清','小差')) else ''
 cv.bird=ImageTk.PhotoImage(mascot(appearance,blink,mood))
 cv.create_image(5,4,image=cv.bird,anchor='nw',tags='bird')
def wink():
 bird(True);root.after(130,bird);root.after(4100,wink)
def paint(msg=None):
 global hint
 if msg is not None:hint=msg
 cv.delete('all')
 image=toolbar_image(appearance,phase,hover,expanded,options[direction][0],live,pause,locked,hint,code_ready)
 cv.toolbar=ImageTk.PhotoImage(image)
 cv.create_image(0,0,image=cv.toolbar,anchor='nw')
 bird()
 buttons[0].configure(text='原文' if show else '译文')
 buttons[1].configure(text='取消覆盖' if cover else '覆盖')
 paint_icon(icon_buttons['pin'],'pin')

def over_toolbar(e):
 global hover
 if phase=='run':return
 target=tool_at(e.x) if e.type!=tk.EventType.Leave else ''
 if hover!=target:
  hover=target;paint()
cv.bind('<Motion>',over_toolbar);cv.bind('<Leave>',over_toolbar)
def position(x,y):
 place(bar,max(X,min(x,X+Wd-bw)),max(Y,min(y,Y+H-bh)),bw,bh);exclude(bar)
def stop(idle=False):
 global epoch,region,phase,busy,answer,cached,original
 global peeking,expanded,hover
 if dragging:release(None)
 peeking=False;expanded=False;hover='';quiet();cached=None;original=''
 epoch+=1;region=None;busy=False;phase='idle';answer=''
 sel.withdraw();hideall();bar.withdraw()
 if idle:home()
def home():
 position((U.GetSystemMetrics(0)-bw)//2,60);paint()
def begin(mode):
 global live,phase,anchor
 stop();live=mode;phase='pick';anchor=None
 sc.delete('all');place(sel,X,Y,Wd,H);sel.focus_force()
 position((U.GetSystemMetrics(0)-bw)//2,38);paint()
def down(e):
 global anchor
 anchor=(e.x_root,e.y_root);bar.withdraw()
def drag(e):
 if not anchor:return
 sc.delete('all');sc.create_rectangle(anchor[0]-X,anchor[1]-Y,e.x_root-X,e.y_root-Y,outline='#00ffcb',fill='white',width=5)
def up(e):
 if not anchor:return
 a,b=anchor;x,y=e.x_root,e.y_root
 if abs(a-x)<24 or abs(b-y)<12:stop();return
 start((min(a,x),min(b,y),max(a,x),max(b,y)))
def start(box):
 global region,phase,pause,show,last,pinned,cached,cover,original
 pinned=pinned if locked else None;cached=None;cover=False;original=""
 sel.withdraw();region=box;phase='run';pause=False;show=True;last=None
 x,y,r,b=box
 position(*dock(region,bw,bh,workarea(region)));paint('读字中…')
 root.after(55,scan,epoch)
sc.bind('<ButtonPress-1>',down);sc.bind('<B1-Motion>',drag);sc.bind('<ButtonRelease-1>',up)
for w in (sel,bar,overlay,card):w.bind('<Button-3>',lambda e:stop())
def click(e):
 global pause,last,epoch,busy
 tool=tool_at(e.x)
 if tool=='close':
  if phase=='idle':bar.withdraw()
  else:stop()
 elif tool in ('bird','menu'):menu.tk_popup(e.x_root,e.y_root)
 elif tool=='history':recent()
 elif tool=='code' and code_ready:
  if phase=='idle':bar.withdraw()
  open_code(True)
 elif tool in ('single','live'):begin(tool=='live')
 elif tool=='lang':language_menu()
 elif tool=='swap':swap()
 elif tool=='retry':
  if not live and cached:choose(direction);return
  pause=not pause if live else False
  epoch+=1;busy=False;last=None;paint('')
  if not pause:scan(epoch)
 elif tool=='pin':pin()

cv.configure(cursor='hand2')
code_app=Path(__file__).with_name('crow_code.pyw')
code_ready=code_app.is_file() or getattr(sys,'frozen',False)
def open_code(capture=False):
 # The reader owns its own Tk loop, OCR instance and model process.
 try:
  if capture:
   K.OpenEventW.restype=P
   request=K.OpenEventW(2,False,r'Local\CrowCodeReaderCapture')
   if request:
    sent=K.SetEvent(P(request))
    K.CloseHandle(P(request))
    if sent:return
  pythonw=Path(sys.executable).with_name('pythonw.exe')
  args=[sys.executable,'--code'] if getattr(sys,'frozen',False) else [str(pythonw if pythonw.exists() else sys.executable),'-B',str(code_app)]
  if capture:args.append('--capture')
  subprocess.Popen(args,creationflags=subprocess.CREATE_NO_WINDOW)
 except OSError:
  from tkinter import messagebox
  messagebox.showerror('小乌鸦','无法启动代码解读，请检查安装目录。',parent=bar)
menu=tk.Menu(root,tearoff=0,font=('Microsoft YaHei UI',10))
menu.add_command(label='单次翻译     Alt + X',command=lambda:begin(False))
menu.add_command(label='实时翻译     Alt + Shift + X',command=lambda:begin(True))
engine_choice=tk.StringVar(value=engine)
def change_engine(name):
 global engine,epoch,busy,last,mouseWas
 mouseWas=True
 if name==engine:
  if phase=='run' and cached and not busy:choose(direction)
  return
 try:tr.save_engine(name)
 except OSError:
  engine_choice.set(engine);saytip('无法保存引擎设置');return
 engine=name
 engine_choice.set(name)
 buttons[3].configure(text='引擎 · '+name)
 if phase=='run':
  if cached:choose(direction)
  else:
   epoch+=1;busy=False;last=None;scan(epoch)
def engine_popup():
 w=buttons[3]
 engine_menu.tk_popup(w.winfo_rootx(),w.winfo_rooty()+w.winfo_height())
engine_menu=tk.Menu(menu,tearoff=0,font=('Microsoft YaHei UI',10))
for name in tr.ENGINES:
 label={'增强自动':'增强自动（另含 MyMemory）','自动切换':'自动切换（Google / Mozhi）','MyMemory':'MyMemory（第三方在线）','仅识别文字':'仅识别文字（离线）'}.get(name,name)
 engine_menu.add_radiobutton(label=label,variable=engine_choice,value=name,command=lambda n=name:change_engine(n))
menu.add_cascade(label='翻译引擎',menu=engine_menu)
menu.add_command(label='最近翻译',command=recent)
if code_ready:menu.add_command(label='代码解读…',command=open_code)
style_menu=tk.Menu(menu,tearoff=0,font=('Microsoft YaHei UI',10))
for name in THEMES:
 style_menu.add_radiobutton(label=name,variable=theme_choice,value=name,command=lambda n=name:choose_theme(n))
menu.add_cascade(label='外观',menu=style_menu)
menu.add_separator()
menu.add_command(label='结束本次     Esc',command=stop)
menu.add_command(label='退出小乌鸦',command=root.quit)
cv.bind('<Button-3>',lambda e:(menu.tk_popup(e.x_root,e.y_root),'break')[1])
def scan(token):
 global busy,last,began
 if token!=epoch or not region or pause or busy:return
 try:
  im=ImageGrab.grab(bbox=region,all_screens=True,include_layered_windows=False)
  thumb=im.convert('L');thumb.thumbnail((640,400))
  if last is not None and ImageChops.difference(thumb,last).getextrema()[1]<22:
   if live:root.after(650,scan,token)
   return
  last=thumb;busy=True;began=time.perf_counter();jobs.put((token,im,None,direction,engine))
 except Exception:
  paint('截图失败');last=None
  if live:root.after(2000,scan,token)
@functools.lru_cache(50)
def font(n):return ImageFont.truetype('msyhbd.ttc',n)
def render(im,blocks):
 w,h=im.size;layer=Image.new('RGB',(w,h),key);d=ImageDraw.Draw(layer)
 for (a,b,c,e),text in blocks:
  x=max(0,a-5);y=max(0,b-4);r=min(w,c+6);bot=min(h,e+5)
  if r-x<6 or bot-y<6:continue
  for size in range(min(34,max(12,bot-y-7)),9,-1):
   f=font(size);lines=[];line='';width=0
   for ch in text:
    cw=f.getlength(ch)
    if ch=='\n' or (width+cw>r-x-6 and line):
     lines.append(line);line='';width=0
    if ch!='\n':line+=ch;width+=cw
   if line:lines.append(line)
   if len(lines)*(size+3)<=bot-y:break
  if len(lines)*(size+3)>bot-y:
   bot=min(h,y+len(lines)*(size+3)+3)
  avg=im.crop((x,y,r,bot)).resize((1,1)).getpixel((0,0))
  light=sum(avg)>385
  d.rounded_rectangle((x,y,r-1,bot-1),radius=5,fill='#f5f7fc' if light else '#171923')
  for j,s in enumerate(lines):
   d.text((x+3,y+1+j*(size+3)),s,font=f,anchor='lt',fill=ink if light else '#fafbff')
 return layer
def worker():
 try:prepare()
 except Exception:pass
 while True:
  t,im,data,mode,provider=jobs.get()
  if t!=epoch:continue
  try:
   if data is None:data=read(im)
   if t!=epoch:continue
   if test and [s for _,s in data] not in (['Hello world'],['Good morning']):raise RuntimeError('unexpected test image')
   if not data:done.put((t,None,'','没看清，再框大点'));continue
   done.put((t,None,None,'翻译中…','\n'.join(s for _,s in data),(im,data)))
   out=[];used=[]
   def convert(text):
    if test and '--offline' in sys.argv:return translate(text,mode)
    value,backend=translator.translate(text,*options[mode][1:],provider,lambda:t==epoch)
    if backend not in used:used.append(backend)
    return value
   for i in range(0,len(data),8):
    if t!=epoch:break
    group=data[i:i+8]
    translated=convert('\n'.join(s for _,s in group)).splitlines()
    if len(translated)!=len(group):
     translated=[convert(s) for _,s in group if t==epoch]
    out.extend((p,z) for (p,_),z in zip(group,translated))
   if t==epoch:done.put((t,render(im,out),'\n'.join(s for _,s in out),'',used))
  except InterruptedError:continue
  except tr.Unavailable as ex:
   done.put((t,None,'','网络 · '+str(ex)))
  except Exception as ex:
   if test:print(repr(ex),flush=True)
   done.put((t,None,'','网络开小差了' if isinstance(ex,(requests.RequestException,KeyError,ValueError)) else '识别失败'))

def poll():
 global answer,busy,last,elapsed,original,cached
 while not keys.empty():
  k=keys.get()
  if k==3:stop()
  elif k in (1,2):begin(k==2)
  elif k==4 and phase!='pick':open_code(True)
 while not done.empty():
  t,layer,txt,note,*src=done.get()
  if t!=epoch or not region:continue
  paint(note)
  if txt is None:
   original,cached=src
   buttons[3].configure(text='引擎 · '+engine)
   if not answer:
    elapsed=time.perf_counter()-began;drawcard(original,'离线识别' if engine==tr.LOCAL else '原文  ·  正在翻译')
   continue
  busy=False;answer=txt;elapsed=time.perf_counter()-began
  if layer is not None:
   pane.image=ImageTk.PhotoImage(layer);pane.configure(image=pane.image)
   if src and src[0] and engine in (tr.AUTO,tr.ENHANCED):buttons[3].configure(text='引擎 · '+src[0][-1])
   remember();display();drawlayer();bird(True);root.after(145,bird)
  else:
   hideall()
   if note.startswith('没看清'):cached=None
   if note.startswith('网络') and original:drawcard(original,note+'  ·  可切换引擎')
   if note.startswith('网络'):last=None
  if test:
   print('rects',region,actual(bar),actual(card),'layer',overlay.winfo_ismapped(),flush=True)
   print('card',card.winfo_ismapped(),body.get('1.0','end-1c')==txt,round(elapsed,2),flush=True)
   if card.winfo_ismapped() and body.get('1.0','end-1c')==txt:root.after(170,verify,txt,note)
  if live:root.after(430 if last else 4000,scan,t)
 root.after(25 if region or phase=='pick' else 60,poll)
def verify(txt,note):
 global stage
 print(stage,ascii(txt),ascii(note),flush=True)
 if stage==0 and txt=='早上好':
  assert actual(card)[1]-actual(bar)[3]==gap
  print('card gap',actual(card)[1]-actual(bar)[3],flush=True)
  assert not overlay.winfo_ismapped() and actual(bar)[1]>=290 and actual(card)[1]==actual(bar)[3]+gap
  toggle();assert overlay.winfo_ismapped();toggle()
  root.update_idletasks();print('sizes',body.winfo_height(),foot.winfo_height(),flush=True)
  assert body.winfo_height()>25 and foot.winfo_height()>15
  peek(True);assert body.get('1.0','end-1c')=='Good morning'
  peek(False);assert show
  pin();assert locked;pin();assert not locked
  recent();assert popup.winfo_exists();popup.destroy()
  print('ux',dark,actual(card),foot.winfo_height(),len(history),flush=True)
  stage=-1;choose(1);return
 if stage==-1 and txt=='早上好':
  stage=1;root.after(200,lambda:sample.configure(text='Hello world'))
  if not live:root.after(400,scan,epoch)
 elif stage==1 and txt=='你好世界':
  stage=2;stop();root.after(100,root.quit)
def demo():
 global sample,live,stage
 stage=0;live='--single' not in sys.argv
 win=tk.Toplevel(root);win.overrideredirect(True);win.attributes('-topmost',True)
 win.geometry('420x110+180+180')
 sample=tk.Label(win,text='Good morning',font=('Arial',-40),bg='white',fg='black');sample.pack(fill='both',expand=True)
 root.after(900,start,(180,180,600,290));root.after(14000,root.quit)
keys=queue.Queue();ready=threading.Event()
def listen():
 global registered
 registered=U.RegisterHotKey(None,1,0x4001,88) and U.RegisterHotKey(None,2,0x4005,88)
 ready.set()
 msg=W.MSG();esc=False
 while registered:
  if not esc and phase!='idle':esc=bool(U.RegisterHotKey(None,3,0x4000,27))
  elif esc and phase=='idle':U.UnregisterHotKey(None,3);esc=False
  while U.PeekMessageW(C.byref(msg),None,0x312,0x312,1):keys.put(msg.wParam)
  U.MsgWaitForMultipleObjects(0,None,False,45,0xFF)
theme();interaction()
if test:demo()
else:
 K=C.windll.kernel32
 K.CreateEventW.restype=P
 event=K.CreateEventW(None,False,False,'Local\\CrowOverlayAppShow')
 if K.GetLastError()==183:
  K.SetEvent(P(event));os._exit(0)
 def check_event():
  if K.WaitForSingleObject(P(event),0)==0 and phase=='idle':home()
  root.after(500,check_event)
 check_event()
 threading.Thread(target=listen,daemon=True).start();ready.wait()
 if not registered:
  from tkinter import messagebox
  messagebox.showerror("小乌鸦","快捷键被占用，请检查 Alt + X 和 Alt + Shift + X。")
  os._exit(2)
 code_key=crow_shortcut.Shortcut(lambda:keys.put(4))
 code_key.start()
 home()
 def hidehome():
  if phase=='idle':bar.withdraw()
 root.after(6500,hidehome)
threading.Thread(target=worker,daemon=True).start()
root.after(2400,wink);root.after(35,poll);root.mainloop();quiet()
if not test:code_key.close()
if test and not busy:func('BaseAPIDelete',None,P)(api)
os._exit(0 if not test or stage==2 else 1)

