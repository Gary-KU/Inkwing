import os,sys,ctypes as C,ctypes.wintypes as W,threading,time,queue,tkinter as tk,requests,re,functools
from crow_overlay_app.platform import shortcut as crow_shortcut
from crow_overlay_app.ui.menu import Menu
from pathlib import Path
from PIL import Image,ImageTk,ImageFont,ImageGrab,ImageDraw,ImageOps,ImageChops
from crow_overlay_app.ui.theme import THEMES, theme_name, save_theme, palette
U=C.windll.user32
U.SetProcessDpiAwarenessContext(C.c_void_p(-4))
from crow_overlay_app.paths import ROOT, CODE_ENTRY
B=ROOT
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
   groups.setdefault(tuple(v[1:5]),[]).append(((x-16)/z,(y-16)/z,(x+b-16)/z,(y+d-16)/z,v[11]))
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

from crow_overlay_app.ui import projection as pr
from crow_overlay_app.ui import layout as geo
from crow_overlay_app.platform import focus as focus
from crow_overlay_app.translate import paragraph as paragraph
from concurrent.futures import ThreadPoolExecutor
import hashlib
from crow_overlay_app.translate import engine as tr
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
if test and '--offline' in sys.argv:engine=tr.AUTO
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
capture_choice=tk.BooleanVar(root,value=pr.capture_enabled())

def apply_capture(w):
 include=capture_choice.get() and phase=='run'
 return U.SetWindowDisplayAffinity(handle(w),0 if include else 0x11)

def capture_windows():
 return [w for w in (overlay,bar,card,veil,rim) if w.winfo_ismapped()]

def change_capture():
 global mouseWas
 mouseWas=True
 active=capture_windows()
 try:
  if not all(apply_capture(w) for w in active):raise OSError('affinity')
  if not test:pr.save_capture(capture_choice.get())
 except OSError:
  capture_choice.set(not capture_choice.get())
  for w in active:apply_capture(w)
  from tkinter import messagebox
  messagebox.showwarning('小乌鸦','无法更改截图选项，已恢复之前的设置。',parent=bar)
 paint()

def grab_source(box):
 # On Windows even SRCCOPY can include layered windows. Change only the
 # capture affinity, never the visible stacking order or keyboard focus.
 changed=[]
 try:
  if capture_choice.get():
   x,y,r,b=box
   for w in capture_windows():
    if w is veil and getattr(w,'opening',None)==box:continue
    l,t,e,d=actual(w)
    if r<=l or x>=e or b<=t or y>=d:continue
    if not U.SetWindowDisplayAffinity(handle(w),0x11):raise OSError('affinity')
    changed.append(w)
   if changed:C.windll.dwmapi.DwmFlush()
  return ImageGrab.grab(bbox=box,all_screens=True,include_layered_windows=False)
 finally:
  for w in changed:apply_capture(w)
bar=window();cv=tk.Canvas(bar,bg=key,highlightthickness=0);cv.pack(fill='both',expand=True)
overlay=window();pane=tk.Label(overlay,bg=key,bd=0);pane.pack(fill='both',expand=True)
veil=window();veil.attributes('-transparentcolor','')
rim=window()
outline=tk.Canvas(rim,bg=key,highlightthickness=0,bd=0,cursor='fleur')
outline.pack(fill='both',expand=True)
adjusting=None
focus_dark=None
allow_shade=True
scroll_lock=focus.WheelLock()
scroll_enabled=focus.preference(focus.LOCK)
immersive=focus.preference(focus.IMMERSIVE)
bar_fade=focus.Fade(bar)
overlay_fade=focus.Fade(overlay)
autohide=focus.AutoHide()

def bar_opacity():
 return .965 if appearance==THEMES[0] else .99

def reset_bar():
 autohide.reset()
 if bar_fade.target!=bar_opacity() or bar_fade.job is not None:
  bar_fade.set(bar_opacity())

def replacing():
 return bool(compact and viewmode==pr.REPLACE and answer and layers and
             layers[0] is not None and overlay.winfo_ismapped())

def hide_layer():
 global focus_dark
 focus_dark=None
 veil.withdraw();rim.withdraw()
 overlay.withdraw()
 if overlay_fade.target!=1 or overlay_fade.job is not None:overlay_fade.set(1.)
 reset_bar()

def shade(area,dark,opening=None):
 a,b,r,d=area
 veil.configure(bg='#05070c' if dark else '#fbfcff')
 veil.attributes('-alpha',.56 if dark else .58)
 h=handle(veil)
 U.SetWindowLongW(h,-20,U.GetWindowLongW(h,-20)|32|0x8000000)
 # A real hole keeps the source sharp, live and selectable under the dimmer.
 g=C.windll.gdi32;g.CreateRectRgn.restype=P
 shape=None
 if opening:
  x,y,right,bottom=opening
  shape=P(g.CreateRectRgn(0,0,r-a,d-b))
  hole=P(g.CreateRectRgn(x-a,y-b,right-a,bottom-b))
  g.CombineRgn(shape,shape,hole,4)
  g.DeleteObject(hole)
 if not U.SetWindowRgn(h,shape,True) and shape:g.DeleteObject(shape)
 veil.opening=opening
 place(veil,a,b,r-a,d-b);apply_capture(veil)

def draw_rim(box,dark):
 x,y,r,b=box
 w,h=r-x,b-y
 accent='#70ebc1' if dark else '#008563'
 outline.delete('all')
 outline.create_rectangle(5,5,w+7,h+7,outline=accent,width=2,tags='move')
 for col,xx in zip(('w','','e'),(5,w//2+6,w+7)):
  for row,yy in zip(('n','','s'),(5,h//2+6,h+7)):
   if col or row:
    outline.create_oval(xx-4,yy-4,xx+4,yy+4,fill='#f9fffd',outline=accent,width=2,tags=row+col)
 place(rim,x-6,y-6,w+12,h+12);apply_capture(rim);rim.lift()

def rim_edge(e):
 hit=outline.find_closest(e.x,e.y)
 return outline.gettags(hit[0])[0] if hit else 'move'

def rim_hover(e):
 if adjusting:return
 edge=rim_edge(e)
 cursor={'n':'sb_v_double_arrow','s':'sb_v_double_arrow','e':'sb_h_double_arrow','w':'sb_h_double_arrow',
         'nw':'size_nw_se','se':'size_nw_se','ne':'size_ne_sw','sw':'size_ne_sw'}
 outline.configure(cursor=cursor.get(edge,'fleur'))

def rim_down(e):
 global adjusting,mouseWas
 if phase!='run' or not region:return
 mouseWas=True
 adjusting=(region,workarea(region),rim_edge(e),e.x_root,e.y_root,focus_dark)
 outline.grab_set()

def rim_drag(e):
 global region,epoch,busy
 if not adjusting:return
 initial,area,edge,x,y,dark=adjusting
 box=geo.resize(initial,area,edge,e.x_root-x,e.y_root-y)
 if box==region:return
 if overlay.winfo_ismapped():
  epoch+=1;busy=False
  overlay.withdraw();bar.withdraw()
 region=box
 shade(area,dark,box);draw_rim(box,dark)

def rim_up(e):
 global adjusting,mouseWas
 if not adjusting:return
 rim_drag(e)
 adjusting=None;mouseWas=True
 if outline.grab_current()==outline:outline.grab_release()
 if not overlay.winfo_ismapped():
  box=region;stop(keep_capture=True);start(box)

outline.bind('<Motion>',rim_hover)
outline.bind('<ButtonPress-1>',rim_down)
outline.bind('<B1-Motion>',rim_drag)
outline.bind('<ButtonRelease-1>',rim_up)

# The picker accepts input across every pixel, unlike the result HUD.
sel=tk.Toplevel(root);sel.withdraw();sel.overrideredirect(True)
sel.configure(bg='#0c1833');sel.attributes('-topmost',True);sel.attributes('-alpha',.29)
sc=tk.Canvas(sel,bg='#0c1833',cursor='crosshair',highlightthickness=0);sc.pack(fill='both',expand=True)
anchor=None
U.WindowFromPoint.argtypes=[W.POINT]
U.WindowFromPoint.restype=W.HWND
jobs=queue.Queue();done=queue.Queue()
epoch=0;region=None;live=False;pause=False;show=True;busy=False;last=None;answer='';phase='idle'
captures=crow_shortcut.captures
capture_ticket=None
bw=554;bh=62;gap=9
# Pixel edges shared by drawing, hover and click dispatch.
home_tools=(('bird',65),('single',174),('live',319),('code',427),('history',469),('menu',509),('close',bw))
run_tools=(('bird',60),('lang',196),('swap',239),('retry',310),('pin',367),('code',427),*home_tools[-3:])
def page_controls():
 if compact and viewmode==pr.REPLACE and answer and layers and len(layers)>3 and layers[3].count>1:
  return layers[3]

def result_width():
 return pr.WIDTH+(pr.PAGER_WIDTH if page_controls() else 0)

def tool_at(x):
 if compact:
  if page_controls():
   if 0<=x<pr.PAGER_WIDTH-6:return 'prev' if x<pr.PAGER_WIDTH//2 else 'next'
   x-=pr.PAGER_WIDTH
  return next((tool for tool,right in pr.TOOLS if 0<=x<right),"")
 if not 0<=x<bw:return ''
 if phase=='pick':return 'close' if x>=509 else ''
 return next(tool for tool,right in (home_tools if phase=='idle' else run_tools) if x<right)

card=window()
card.attributes('-transparentcolor','')
card.attributes('-alpha',.98)
box=tk.Frame(card);box.pack(fill='both',expand=True,padx=1,pady=1)
cap=tk.Frame(box);cap.pack(fill='x',padx=11,pady=(4,3))
title=tk.Label(cap,text='译文',font=('Microsoft YaHei UI',-14,'bold'),bd=0,padx=3)
title.pack(side='left')
divider=tk.Frame(box,height=1);divider.pack(fill='x',padx=15)
preview=tk.Label(box,font=('Microsoft YaHei UI',-13),anchor='w',bd=0,padx=11,pady=1)
foot=tk.Frame(box);foot.pack(side='bottom',fill='x',padx=9,pady=(3,4))
metric=tk.Label(foot,font=('Microsoft YaHei UI',-12))
metric.pack(side='right',padx=4)
panel=tk.Frame(box);panel.pack(fill='both',expand=True,padx=10,pady=(5,0))
body=tk.Text(panel,font=('Microsoft YaHei UI',-19,'bold'),bd=0,highlightthickness=0,wrap='char',
             spacing3=3,padx=11,pady=5,cursor='xterm',width=1,height=1)
body.pack(fill='both',expand=True)

pinned=None;dragging=None;cached=None;direction=0
viewmode=pr.CARD if test else pr.preferred()
compact=False;layers=None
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
def dock(rect,w,h,area,center=False):
 x,y,r,b=rect;l,t,e,d=area
 def clamp(a,b):return max(l,min(a,e-w)),max(t,min(b,d-h))
 if pinned:return clamp(*pinned)
 start=(x+r-w)//2 if center else x
 pts=[(start,b+12),(start,y-h-12),(r+10,y),(x-w-10,y),(e-w,d-h),(l,t),(e-w,t),(l,d-h)]
 def overlap(pt):
  a,c=pt;return max(0,min(a+w,r)-max(a,x))*max(0,min(c+h,b)-max(c,y))
 return min([clamp(*pt) for pt in pts],key=overlap)
def grab(e):
 global dragging
 if e.widget in buttons or e.widget in icon_buttons.values():return
 if phase!='run' or (e.widget==body and e.state & 1):return
 if dragging:release(None)
 dragging=[e.widget,e.x_root,e.y_root,actual(card if card.winfo_ismapped() else bar)[0],actual(bar)[1],False,e.x]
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
 bar_w,bar_h=(result_width(),pr.HEIGHT) if compact else (bw,bh)
 w=actual(card)[2]-actual(card)[0] if visible else bar_w
 h=actual(card)[3]-actual(card)[1]+bar_h+gap if visible else bar_h
 a,b=dock(region,w,h,workarea((x,y,x+1,y+1)))
 pinned=(a,b)
 for win,xx,yy in ((bar,a+(w-bar_w)//2,b),(card,a,b+bar_h+gap)):
  if win==card and not visible:continue
  win.geometry(f'+{xx}+{yy}')
  U.SetWindowPos(handle(win),-1,xx,yy,0,0,0x11)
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
def drawlayer(status=''):
 global focus_dark
 if not compact or not show or not region or not (status or (answer and layers)):
  hide_layer();return
 x,y,r,b=region
 image=None if status else layers[0 if viewmode==pr.REPLACE else 1]
 work=workarea(region)
 panel=positions=None
 focus_dark=None
 if (viewmode==pr.DUAL or status) and cached:
  a,c,e,f=work
  space=(e-a,f-c)
  panel=pr.focus_panel(cached[0],original,status or answer,space,separate=True,waiting=bool(status and busy))
  if panel:positions=geo.layout(region,work,panel[0].size,(pr.WIDTH,pr.HEIGHT),pinned)
  if positions:
   (x,y),bar_pos=positions
  else:
   # A near-full-screen crop may have no exterior space. Stack the texts.
   bounds=pr.text_bounds(*cached)
   panel=pr.focus_panel(cached[0].crop(bounds),original,status or answer,space)
   if panel:
    x=max(a,min(x+bounds[0]-20,e-panel[0].width))
    y=max(c,min(y+(bounds[1]+bounds[3]-panel[0].height)//2,f-panel[0].height))
  if panel:image,focus_dark=panel
 if not positions or not allow_shade or viewmode!=pr.DUAL:rim.withdraw()
 if not panel or not allow_shade or viewmode!=pr.DUAL:veil.withdraw()
 if image is None:
  if status:return False
  image=layers[2]
  if image is None or image.width>work[2]-work[0]:return False
  x=min(max(work[0],x),work[2]-image.width)
  if y-image.height-6>=work[1]:y-=image.height+6
  elif b+image.height+6<=work[3]:y=b+6
  else:return False
 inline=viewmode==pr.REPLACE and not status and image is layers[0]
 if inline and cached:
  focus_dark=cached[0].convert('L').resize((1,1)).getpixel((0,0))<128
 reset_bar()
 if inline and not overlay.winfo_ismapped():
  overlay_fade.set(.01)
 elif not inline:overlay_fade.set(1.)
 pane.progress=bool(positions and status and busy);pane.frame=0
 pane.image=ImageTk.PhotoImage(image);pane.configure(image=pane.image)
 place(overlay,x,y,image.width,image.height);apply_capture(overlay)
 if inline:overlay_fade.set(1.,.15)
 if panel and allow_shade and viewmode==pr.DUAL:
  shade(work,focus_dark,region if positions else None)
  if positions:draw_rim(region,focus_dark)
  overlay.lift()
 h=handle(overlay);U.SetWindowLongW(h,-20,U.GetWindowLongW(h,-20)|32|0x8000000)
 if not positions:
  bounds=(min(x,region[0]),min(y,region[1]),max(x+image.width,r),max(y+image.height,b))
  bar_pos=dock(bounds,result_width(),pr.HEIGHT,work,center=True)
 place(bar,*bar_pos,result_width(),pr.HEIGHT);apply_capture(bar);bar.lift()
 return True

def wait_view():
 global compact
 hide_layer()
 compact=engine!=tr.LOCAL
 if compact:
  card.withdraw()
  x,y=dock(region,pr.WIDTH,pr.HEIGHT,workarea(region),center=True)
  place(bar,x,y,pr.WIDTH,pr.HEIGHT);apply_capture(bar)
 else:position(*dock(region,bw,bh,workarea(region)))

def switch_view(name):
 global viewmode,show,peeking,mouseWas,allow_shade
 allow_shade=True
 mouseWas=True
 if not test:
  try:pr.save(name)
  except OSError:
   return
 viewmode=name;show=True;peeking=False
 if answer and layers:display()
 elif phase=='run' and pending_note() and (viewmode!=pr.REPLACE or not busy):display()
 elif phase=='run' and busy:wait_view()
 paint()

def toggle():
 switch_view(pr.CARD if viewmode!=pr.CARD else pr.REPLACE)

def view_menu():
 w=buttons[1]
 menu.open(view_rows(),appearance,w.winfo_rootx(),w.winfo_rooty()+w.winfo_height()+5)

def choose(i):
 global direction,epoch,answer,busy,began,show,compact,layers
 direction=i;paint()
 if phase!='run' or not cached:return
 epoch+=1;busy=True;answer='';show=True;began=time.perf_counter()
 compact=False;layers=None;card.withdraw();wait_view()
 jobs.put((epoch,*cached,direction,engine));paint('翻译中…')
 if viewmode==pr.DUAL and pending_note():display()
def language_menu():
 menu.open(language_rows(),appearance,bar.winfo_rootx()+45,bar.winfo_rooty()+bar.winfo_height()+5)


import subprocess
locked=False;expanded=False;hover='';peeking=False;history=[];speech=None;mouseWas=False;notice='';tipjob=None
dark=None;hint='';popup=None
appearance=None
menu=Menu(root)
def apply_theme(name):
 global appearance,dark,fg,bg,plate,accent,soft,muted,colors
 appearance=name
 colors=palette(name);dark=name==THEMES[1]
 fg,bg,plate,accent,soft,muted=(colors[k] for k in ('ink','bg','paper','accent','hover','mute'))
 glass=name==THEMES[0]
 card.configure(bg='#ffffff' if glass else colors['line'])
 bar_fade.set(bar_opacity())
 if card.winfo_ismapped():card.attributes('-alpha',.965 if glass else .99)
 for w in (box,cap,metric,title,foot):w.configure(bg=bg)
 divider.configure(bg='#f7fbff' if glass else colors['line'])
 title.configure(fg=fg);metric.configure(fg=muted)
 preview.configure(fg=muted,bg=bg)
 panel.configure(bg=plate)
 body.configure(bg=plate,fg=fg,selectbackground=colors['active'],
                selectforeground=colors['on_primary'])
 for w in buttons:w.configure(bg=bg,fg=accent)
 for name,w in icon_buttons.items():paint_icon(w,name)
 paint()

def choose_theme(name):
 try:save_theme(name)
 except OSError:
  from tkinter import messagebox
  messagebox.showwarning('小乌鸦','无法保存外观设置。',parent=bar)
  return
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
 if compact:paint()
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
def pending_note():
 if answer or not original or not cached or engine==tr.LOCAL:return ''
 if hint.startswith('网络'):
  return hint+('  ·  稍后自动重试' if live and not pause else '  ·  可切换引擎')
 if busy and hint=='翻译中…':return '正在翻译…'
 return ''

def compare():
 global show
 if not answer and not (compact and pending_note()):return
 show=not show;display()
def peek(on):
 global peeking,show
 if on and not peeking and show and (answer or (compact and pending_note())):
  peeking=True
  if replacing():
   show=False;overlay_fade.set(0.,.15)
  else:compare()
 elif not on and peeking:
  peeking=False
  if not show:
   show=True
   if replacing():overlay_fade.set(1.,.15)
   elif answer or pending_note():display()
 return 'break'
def turn_page(delta):
 pages=page_controls()
 if not pages or not replacing() or not show:return
 if pages.turn(delta):
  pane.image=ImageTk.PhotoImage(pages.image);pane.configure(image=pane.image)
  reset_bar();paint()
 return 'break'

bar.bind('<Left>',lambda e:turn_page(-1))
bar.bind('<Right>',lambda e:turn_page(1))
cv.bind('<MouseWheel>',lambda e:turn_page(-1 if e.delta>0 else 1))
buttons=[]
for text,cmd in [('原文',compare),('显示模式',view_menu),('最近翻译',recent),('引擎 · '+engine,lambda:engine_popup())]:
 w=tk.Label(foot,text=text,font=('Microsoft YaHei UI',-12),cursor='hand2',padx=5,pady=4,bd=0)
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
# Non-activating hint window outside the pointer path. Keep it out of OCR.
tip=window()
tip_label=tk.Label(tip,borderwidth=0)
tip_label.pack()
tip_target=None
tip_since=0
def tool_hint(tool=''):
 global tip_target,tip_since
 target=None
 if tool and compact and not dragging and not adjusting and not menu.visible():
  label=pr.tool_label(tool,live,pause,capture_choice.get(),notice=='已复制 ✓',busy)
  if tool in ('prev','next'):label='上一页  ←' if tool=='prev' else '下一页  →'
  target=(tool,label,actual(bar),focus_dark if focus_dark is not None else dark)
 if tip_target!=target:
  tip.withdraw();tip_target=target;tip_since=time.monotonic()
 if not target or tip.winfo_ismapped() or time.monotonic()-tip_since<.38:return
 tool,label,rect,is_dark=target
 a,b,r,d=rect
 l,t,e,f=workarea(rect)
 first=0
 for name,last in pr.TOOLS:
  if name==tool:break
  first=last
 if page_controls():
  if tool in ('prev','next'):
   first=0 if tool=='prev' else 48
   last=first+48
  else:
   first+=pr.PAGER_WIDTH;last+=pr.PAGER_WIDTH
 image=pr.tooltip(label,is_dark)
 w,h=image.size
 x=max(l,min(a+(first+last-w)//2,e-w))
 y=d+6 if d+h+6<=f and not card.winfo_ismapped() else b-h-6
 if y<t:y=min(f-h,d+6)
 tip_label.image=ImageTk.PhotoImage(image)
 tip_label.configure(image=tip_label.image)
 tip.update_idletasks()
 hwnd=handle(tip)
 U.SetWindowLongW(hwnd,-20,U.GetWindowLongW(hwnd,-20)|32|0x8000000)
 place(tip,x,y,w,h)
 U.SetWindowDisplayAffinity(handle(tip),0x11)

def animate_progress():
 if not busy or not compact:return
 if not overlay.winfo_ismapped():
  if not live and not card.winfo_ismapped() and cv.frame!=int(time.monotonic()*8)%8:paint()
  return
 if not getattr(pane,'progress',False):return
 frame=int(time.monotonic()*6)%3
 if frame==pane.frame:return
 pane.frame=frame
 pane.image=ImageTk.PhotoImage(pr.progress_panel(focus_dark,frame))
 pane.configure(image=pane.image)

def interaction():
 global expanded,mouseWas,hover
 if phase=='run':
  x,y=root.winfo_pointerxy();down=bool(U.GetAsyncKeyState(1)&32768)
  if immersive and replacing():
   hold=bool(locked or dragging or menu.visible() or notice)
   visible=autohide.visible(region,actual(bar),x,y,hold)
   bar_fade.set(bar_opacity() if visible else 0.,.15)
  around=inside(bar,x,y) or inside(card,x,y)
  if card.winfo_ismapped() and actual(bar)[0]<=x<actual(bar)[2] and actual(bar)[3]<=y<actual(card)[1]:around=True
  over=inside(bar,x,y)
  h=tool_at(x-actual(bar)[0]) if over else ''
  if (expanded,hover)!=(around,h):
   expanded=around;hover=h;paint()
  animate_progress()
  tool_hint(h if not down else '')
  if down and not mouseWas and not around and not dragging and not adjusting and not inside(rim,x,y) and not capture_choice.get() and not live and not locked and not test and not menu.visible() and not (popup and popup.winfo_exists()):
   stop()
  mouseWas=down
 root.after(45 if phase=='run' else 140,interaction)

def drawcard(text,heading):
 if not region or not text:
  card.withdraw();return
 size=16
 area=workarea(region)
 bar_w,bar_h=(pr.WIDTH,pr.HEIGHT) if compact else (bw,bh)
 lines=text.splitlines()
 f=pr.face(size)
 spans=[f.getlength(line[:256]) for line in lines]
 width=max(bar_w,min(472,int(max(spans,default=0))+48))
 count=sum(max(1,1+int(span/(width-46))) for span in spans)
 source='  '.join(original.splitlines()).strip() if show and answer and original and engine!=tr.LOCAL else ''
 if source:
  source=source[:140]
  if len(source)==140 or pr.face(13).getlength(source)>width-46:
   lo,hi=0,len(source)
   while lo<hi:
    mid=(lo+hi+1)//2
    if pr.face(13).getlength(source[:mid]+'…')<=width-46:lo=mid
    else:hi=mid-1
   source=source[:lo].rstrip()+'…'
  preview.configure(text=source)
  preview.pack(before=panel,fill='x',padx=10,pady=(6,0))
 else:preview.pack_forget()
 if compact:
  buttons[1].pack_forget()
  for name in ('close','copy'):icon_buttons[name].pack_forget()
 elif not buttons[1].winfo_manager():
  buttons[1].pack(side='left',before=buttons[2],padx=2)
  for name in ('close','copy'):icon_buttons[name].pack(side='right',before=icon_buttons['pin'],padx=3)
 height=min(248,95+(27 if source else 0)+count*26)
 left,top=dock(region,width,height+bar_h+gap,area,center=compact)
 place(bar,left+(width-bar_w)//2,top,bar_w,bar_h);apply_capture(bar)
 direction_text=options[direction][0]
 if not direction:
  direction_text='中文 → 英文' if len(re.findall('[一-鿿]',original))>len(re.findall('[A-Za-z]',original)) else '自动 → 中文'
 title.configure(text=('离线识别' if engine==tr.LOCAL else direction_text) if heading=='译文' else heading)
 metric.configure(text=notice or ('滚动查看' if height>=248 else f'{elapsed:.2f} s'))
 body.configure(state='normal',font=('Microsoft YaHei UI',-size))
 body.delete('1.0','end');body.insert('1.0',text);body.configure(state='disabled')
 fresh=not card.winfo_ismapped()
 if fresh:card.attributes('-alpha',.76)
 place(card,left,actual(bar)[3]+gap,width,height);roundcard(width,height);apply_capture(card);card.lift();bar.lift()
 if fresh:fade()
 if fresh and not live and not test and not menu.visible():body.focus_force()
def display():
 global compact
 status=pending_note()
 was=overlay.winfo_ismapped() or peeking
 compact=engine!=tr.LOCAL
 if compact and viewmode!=pr.CARD and (layers or status):
  card.withdraw()
  if not show:hide_layer();paint();return
  if drawlayer(status):
   paint()
   if not was and not live and not test and not menu.visible():bar.focus_force()
   return
 hide_layer()
 if status:drawcard(original,status)
 else:drawcard(answer if show else original,'译文' if show else '原文')
 paint()
 if viewmode!=pr.CARD and engine!=tr.LOCAL and not status:saytip('空间不足，已显示全文')

def hideall():
 card.withdraw();hide_layer()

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
 if compact:return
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
 waiting=busy or (not answer and not hint.startswith('网络'))
 if compact:
  spinning=waiting and not live and not overlay.winfo_ismapped() and not card.winfo_ismapped()
  cv.frame=int(time.monotonic()*8)%8 if spinning else None
  image=pr.toolbar(appearance,viewmode,hover,live,pause,waiting,focus_dark,capture_choice.get(),notice=='已复制 ✓',cv.frame)
  if page_controls():image=pr.with_pager(image,page_controls(),focus_dark)
 else:
  image=toolbar_image(appearance,phase,hover,expanded,options[direction][0],live,pause,locked,hint,code_ready)
 cv.toolbar=ImageTk.PhotoImage(image)
 cv.create_image(0,0,image=cv.toolbar,anchor='nw')
 bird()
 buttons[0].configure(text='原文' if show else '译文')
 buttons[1].configure(text='显示模式')
 paint_icon(icon_buttons['pin'],'pin')

def over_toolbar(e):
 global hover
 if phase=='run':return
 target=tool_at(e.x) if e.type!=tk.EventType.Leave else ''
 if hover!=target:
  hover=target;paint()
cv.bind('<Motion>',over_toolbar);cv.bind('<Leave>',over_toolbar)
def position(x,y):
 place(bar,max(X,min(x,X+Wd-bw)),max(Y,min(y,Y+H-bh)),bw,bh);apply_capture(bar)

def raise_picker():
 # Do not reactivate the application on every check. Keep the hint above
 # the picker but route mouse input through it to the selection canvas.
 for w in (sel,bar):
  if w.winfo_ismapped():
   U.SetWindowPos(handle(w),W.HWND(-1),0,0,0,0,0x13)

def guard_picker(token):
 if phase!='pick' or token!=epoch:return
 if not current_translation():stop();return
 if crow_shortcut.picker_obscured(handle(sel),handle(bar)):raise_picker()
 root.after(30,guard_picker,token)

def end_pick():
 global anchor
 anchor=None
 if sc.grab_current()==sc:sc.grab_release()
 sel.withdraw()
 if phase=='pick':
  h=handle(bar)
  U.SetWindowLongW(h,-20,U.GetWindowLongW(h,-20)&~(32|0x8000000))

def current_translation():
 return test or capture_ticket==captures.current()

def stop(idle=False,keep_capture=False):
 scroll_lock.close()
 tool_hint();menu.close()
 global epoch,region,phase,busy,answer,cached,original,capture_ticket
 global peeking,expanded,hover,compact,layers,adjusting
 adjusting=None
 if outline.grab_current()==outline:outline.grab_release()
 compact=False;layers=None
 if dragging:release(None)
 peeking=False;expanded=False;hover='';quiet();cached=None;original=''
 end_pick()
 epoch+=1;region=None;busy=False;phase='idle';answer=''
 hideall();bar.withdraw()
 if not keep_capture:
  capture_ticket=None
  captures.release()
 if idle:home()
def home():
 position((U.GetSystemMetrics(0)-bw)//2,60);paint()
def begin(mode,ticket=None):
 global live,phase,capture_ticket
 if not test:
  if ticket is None:ticket=captures.request(False)
  if ticket!=captures.current():return
 stop();live=mode;phase='waiting';capture_ticket=ticket
 start_picker(epoch)

def start_picker(token):
 global phase,X,Y,Wd,H
 if token!=epoch or phase!='waiting':return
 if not current_translation():stop();return
 if not test and not captures.acquire(capture_ticket):
  root.after(10,start_picker,token)
  return
 phase='pick'
 X,Y,Wd,H=[U.GetSystemMetrics(i) for i in range(76,80)]
 sc.delete('all');place(sel,X,Y,Wd,H)
 h=handle(sel)
 U.SetWindowLongW(h,-20,U.GetWindowLongW(h,-20)&~(32|0x8000000))
 U.SetWindowPos(h,W.HWND(-1),X,Y,Wd,H,0x40)
 U.SetForegroundWindow(h);sc.focus_force()
 position((U.GetSystemMetrics(0)-bw)//2,38);paint()
 hint_hwnd=handle(bar)
 U.SetWindowLongW(hint_hwnd,-20,U.GetWindowLongW(hint_hwnd,-20)|32|0x8000000)
 raise_picker()
 root.after(16,guard_picker,epoch)
def down(e):
 global anchor
 if phase!='pick':return
 if inside(bar,e.x_root,e.y_root) and e.x_root-actual(bar)[0]>=509:
  stop();return
 sc.grab_set()
 anchor=(e.x_root,e.y_root);bar.withdraw()
def drag(e):
 if phase!='pick' or not anchor:return
 sc.delete('all');sc.create_rectangle(anchor[0]-X,anchor[1]-Y,e.x_root-X,e.y_root-Y,outline='#00ffcb',fill='white',width=5)
def up(e):
 global anchor
 if phase!='pick' or not anchor:return
 if not current_translation():stop();return
 a,b=anchor;x,y=e.x_root,e.y_root
 if abs(a-x)<24 or abs(b-y)<12:
  # A tap or a very short drag shouldn't let the next click hit the desktop.
  anchor=None
  if sc.grab_current()==sc:sc.grab_release()
  sc.delete('all')
  position((U.GetSystemMetrics(0)-bw)//2,38);raise_picker()
  return
 start((min(a,x),min(b,y),max(a,x),max(b,y)))
def start(box):
 global region,phase,pause,show,last,pinned,cached,original,allow_shade
 allow_shade=True
 pinned=pinned if locked else None;cached=None;original=""
 end_pick();region=box;phase='run';pause=False;show=True;last=None
 x,y,r,b=box
 # Resolve the original window after removing the picker and before placing any HUD.
 scroll_lock.select(box)
 if scroll_enabled and not test:scroll_lock.enable(True)
 wait_view();paint('读字中…')
 root.after(32,scan,epoch)
sc.bind('<ButtonPress-1>',down);sc.bind('<B1-Motion>',drag);sc.bind('<ButtonRelease-1>',up)
for w in (sel,bar,overlay,card,rim):w.bind('<Button-3>',lambda e:stop())
def click(e):
 global pause,last,epoch,busy
 tool=tool_at(e.x)
 if tool in pr.MODES:switch_view(tool)
 elif tool in ('prev','next'):turn_page(-1 if tool=='prev' else 1)
 elif tool=='capture':toggle_capture()
 elif tool=='copy' and answer:copytext(answer)
 elif tool=='close':
  if phase=='idle':bar.withdraw()
  else:stop()
 elif tool in ('bird','menu'):open_options(e)
 elif tool=='history':recent()
 elif tool=='code' and code_ready:
  if phase=='idle':bar.withdraw()
  open_code(True)
 elif tool in ('single','live'):begin(tool=='live')
 elif tool=='lang':language_menu()
 elif tool=='swap':swap()
 elif tool=='retry':
  if not live and busy:return
  if not live and cached:choose(direction);return
  pause=not pause if live else False
  epoch+=1;busy=False;last=None;paint('')
  if pause and not answer:wait_view();paint()
  if not pause:scan(epoch)
 elif tool=='pin':pin()

cv.configure(cursor='hand2')
code_app=CODE_ENTRY
code_ready=code_app.is_file() or getattr(sys,'frozen',False)
def open_code(capture=False,ticket=None):
 # The reader owns its own Tk loop, OCR instance and model process.
 global allow_shade
 if capture:
  if ticket is None:ticket=captures.request(True)
  if ticket!=captures.current():return
  stop()
 elif phase=='run' and viewmode==pr.DUAL:
  # Keep live translations running without shading the code reader.
  allow_shade=False
  veil.withdraw();rim.withdraw()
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
  if capture:args.extend(('--capture','--ticket='+str(ticket)))
  subprocess.Popen(args,creationflags=subprocess.CREATE_NO_WINDOW)
 except OSError:
  from tkinter import messagebox
  messagebox.showerror('小乌鸦','无法启动代码解读，请检查安装目录。',parent=bar)
def change_engine(name):
 global engine,epoch,busy,last,mouseWas
 mouseWas=True
 if name==engine:
  if phase=='run' and cached and not busy:choose(direction)
  return
 try:tr.save_engine(name)
 except OSError:
  saytip('无法保存引擎设置');return
 engine=name
 buttons[3].configure(text='引擎 · '+name)
 if phase=='run':
  if cached:choose(direction)
  else:
   epoch+=1;busy=False;last=None;scan(epoch)
def engine_popup():
 w=buttons[3]
 menu.open(engine_rows(),appearance,w.winfo_rootx(),w.winfo_rooty()+w.winfo_height()+5)

def engine_rows():
 labels={'增强自动':'增强自动（另含 MyMemory）','自动切换':'自动切换（Google / Mozhi）','MyMemory':'MyMemory（第三方在线）','仅识别文字':'仅识别文字（离线）'}
 return [dict(kind='radio',label=labels.get(n,n),selected=n==engine,command=lambda n=n:change_engine(n)) for n in tr.ENGINES]

def view_rows():
 return [dict(kind='radio',label=n,selected=n==viewmode,command=lambda n=n:switch_view(n)) for n in pr.MODES]

def language_rows():
 rows=[dict(kind='radio',label=o[0],selected=i==direction,command=lambda i=i:choose(i)) for i,o in enumerate(options)]
 if phase=='run':rows.extend([dict(kind='separator'),dict(label='交换翻译方向',command=swap)])
 return rows

def style_rows():
 return [dict(kind='radio',label=n,selected=n==appearance,command=lambda n=n:choose_theme(n)) for n in THEMES]

def toggle_capture():
 capture_choice.set(not capture_choice.get())
 change_capture()

def toggle_option(key):
 global immersive,scroll_enabled
 enabled=not (scroll_enabled if key==focus.LOCK else immersive)
 try:
  if not test:focus.save(key,enabled)
 except OSError:
  from tkinter import messagebox
  messagebox.showwarning('小乌鸦','无法保存选项，已保留原来的设置。',parent=bar)
  return
 if key==focus.LOCK:
  scroll_enabled=enabled
  if phase=='run' and not test:scroll_lock.enable(enabled)
 else:
  immersive=enabled
  reset_bar()

def menu_rows():
 rows=[
  dict(label='单次翻译',shortcut='Alt + X',command=lambda:begin(False)),
  dict(label='实时翻译',shortcut='Alt + Shift + X',command=lambda:begin(True))]
 if code_ready:rows.append(dict(label='代码解读',command=open_code))
 if phase=='run':rows.append(dict(label='固定位置',kind='check',selected=locked,command=pin))
 rows.extend([
  dict(kind='separator'),
  dict(label='翻译引擎',kind='cascade',detail=engine,children=engine_rows),
  dict(label='翻译方向',kind='cascade',detail=options[direction][0],children=language_rows),
  dict(label='显示模式',kind='cascade',detail=viewmode,children=view_rows),
  dict(label='原位无感模式',kind='check',detail='自动收起浮条',selected=immersive,command=lambda:toggle_option(focus.IMMERSIVE)),
  dict(label='框选后锁定滚动',kind='check',selected=scroll_enabled,command=lambda:toggle_option(focus.LOCK),
       detail='本次未锁定' if scroll_enabled and phase=='run' and not scroll_lock.active and not test else ''),
  dict(label='截图时保留翻译',kind='check',selected=capture_choice.get(),command=toggle_capture),
  dict(kind='separator'),
  dict(label='复制译文',disabled=not answer,command=lambda:copytext(answer) if answer else None),
  dict(label='最近翻译',command=recent),
  dict(label='外观',kind='cascade',detail=appearance,children=style_rows),
  dict(kind='separator'),
  dict(label='结束本次',shortcut='Esc',command=stop,disabled=phase!='run'),
  dict(label='退出小乌鸦',kind='danger',command=root.quit)])
 return rows

def open_options(e):
 return menu.open(menu_rows(),appearance,e.x_root,e.y_root)

cv.bind('<Button-3>',open_options)
def scan(token):
 global busy,last,began,layers,compact,answer
 if token!=epoch or not region or pause or busy:return
 if not current_translation():stop();return
 if adjusting:
  root.after(150,scan,token)
  return
 try:
  im=grab_source(region)
  thumb=im.convert('L');thumb.thumbnail((640,400))
  if last is not None and ImageChops.difference(thumb,last).getextrema()[1]<22:
   if live:root.after(650,scan,token)
   return
  if live and compact and not card.winfo_ismapped():
   hide_layer();layers=None;answer=''
   paint('读字中…')
  last=thumb;busy=True;began=time.perf_counter();jobs.put((token,im,None,direction,engine))
 except Exception:
  paint('截图失败');last=None
  if live:root.after(2000,scan,token)
@functools.lru_cache(50)
def font(n):return ImageFont.truetype('msyhbd.ttc',n)
network=ThreadPoolExecutor(max_workers=2,thread_name_prefix='translation')

def translate_job(t,im,data,mode,provider):
 if t!=epoch:return
 used=[]
 def convert(text):
  if t!=epoch:raise InterruptedError()
  if test and '--offline' in sys.argv:return translate(text,mode)
  value,backend=translator.translate(text,*options[mode][1:],provider,lambda:t==epoch)
  if backend not in used:used.append(backend)
  return value
 try:
  out=data if provider==tr.LOCAL else paragraph.translate(data,convert,470 if provider==tr.MEMORY else 1480)
  if t!=epoch:return
  layer=(None,None,None) if provider==tr.LOCAL else pr.render(im,out,source=data)
  if t==epoch:done.put((t,layer,'\n'.join(s for _,s in out),'',used))
 except InterruptedError:return
 except tr.Unavailable as ex:
  done.put((t,None,'','网络 · '+str(ex)))
 except Exception as ex:
  if test:print(repr(ex),flush=True)
  done.put((t,None,'','网络开小差了' if isinstance(ex,(requests.RequestException,KeyError,ValueError)) else '排版失败'))

def worker():
 # Tesseract has a single owner. A superseded HTTP request must not keep
 # the next selection waiting for a connection or timeout before OCR.
 try:prepare()
 except Exception:pass
 previous=recognized=None
 while True:
  t,im,data,mode,provider=jobs.get()
  if t!=epoch:continue
  try:
   if data is None:
    stamp=(im.size,im.mode,hashlib.blake2b(im.tobytes(),digest_size=16).digest())
    if stamp==previous and recognized:data=recognized
    else:
     data=read(im)
     previous,recognized=stamp,data
   if t!=epoch:continue
   if test and [s for _,s in data] not in (['Hello world'],['Good morning']):raise RuntimeError('unexpected test image')
   if not data:done.put((t,None,'','没看清，再框大点'));continue
   done.put((t,None,None,'翻译中…','\n'.join(s for _,s in data),(im,data)))
   network.submit(translate_job,t,im,data,mode,provider)
  except Exception as ex:
   if test:print(repr(ex),flush=True)
   done.put((t,None,'','识别失败'))
  finally:
   im=data=None

def poll_keys():
 root.after(10,poll_keys)
 if capture_ticket and not current_translation():stop()
 while not keys.empty():
  item=keys.get()
  k,ticket=item if isinstance(item,tuple) else (item,None)
  if ticket is not None and ticket!=captures.current():continue
  if k==3:
   if menu.visible():menu.back()
   elif phase in ('waiting','pick') or not crow_shortcut.cancel_code_picker():stop()
  elif k in (1,2):begin(k==2,ticket)
  elif k==4:open_code(True,ticket)
def poll():
 global answer,busy,last,elapsed,original,cached,layers,compact
 while not done.empty():
  t,layer,txt,note,*src=done.get()
  if t!=epoch or not region or not current_translation():continue
  paint(note)
  if txt is None:
   original,cached=src
   buttons[3].configure(text='引擎 · '+engine)
   if not answer and (viewmode==pr.CARD or engine==tr.LOCAL):
    elapsed=time.perf_counter()-began;drawcard(original,'离线识别' if engine==tr.LOCAL else '原文  ·  正在翻译');paint()
   elif not answer and viewmode==pr.DUAL:display()
   continue
  busy=False;answer=txt;elapsed=time.perf_counter()-began
  if layer is not None:
   layers=layer
   if src and src[0] and engine in (tr.AUTO,tr.ENHANCED):buttons[3].configure(text='引擎 · '+src[0][-1])
   remember();display();bird(True);root.after(145,bird)
   if menu.visible():menu.win.lift()
  else:
   layers=None;compact=False
   if pending_note():display()
   else:
    hideall();position(*dock(region,bw,bh,workarea(region)));paint(note)
   if note.startswith('没看清'):cached=None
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
  switch_view(pr.REPLACE);assert compact and overlay.winfo_ismapped() and not card.winfo_ismapped()
  peek(True);assert peeking and overlay_fade.target==0
  peek(False);assert overlay.winfo_ismapped() and overlay_fade.target==1
  switch_view(pr.DUAL);assert compact and overlay.winfo_ismapped() and veil.winfo_ismapped()
  assert rim.winfo_ismapped() and veil.opening==region
  assert actual(overlay)[3]<region[1] and actual(bar)[1]>region[3]
  initial=capture_choice.get()
  for enabled in (False,True,initial):
   capture_choice.set(enabled);change_capture()
   for w in capture_windows():
    affinity=W.DWORD()
    assert U.GetWindowDisplayAffinity(handle(w),C.byref(affinity))
    assert affinity.value==(0 if enabled else 0x11)
   assert not ImageChops.difference(grab_source(region),cached[0]).getbbox()
  assert U.GetWindowLongW(handle(veil),-20)&32
  peek(True);assert not veil.winfo_ismapped() and not rim.winfo_ismapped()
  peek(False);assert veil.winfo_ismapped()
  switch_view(pr.REPLACE);assert not veil.winfo_ismapped()
  switch_view(pr.DUAL);assert veil.winfo_ismapped()
  switch_view(pr.CARD);assert not veil.winfo_ismapped() and card.winfo_ismapped() and not overlay.winfo_ismapped()
  assert actual(bar)[2]-actual(bar)[0]==pr.WIDTH and actual(bar)[3]-actual(bar)[1]==pr.HEIGHT
  assert tool_at(22)==pr.REPLACE and tool_at(pr.WIDTH-15)=='close'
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
 def challenge():
  assert phase=='pick'
  win.lift()
  root.after(120,drag_sample)
 def drag_sample():
  # Cover the actual picker, not just start(box). Check Windows' mouse
  # targets after another topmost window jumps in front of the selector.
  for x,y in ((240,220),(540,267),(actual(bar)[0]+90,65)):
   assert U.WindowFromPoint(W.POINT(x,y))==sc.winfo_id()
  def send(event,x,y):
   sc.event_generate(event,x=x-X,y=y-Y)
  send('<ButtonPress-1>',220,220);send('<ButtonRelease-1>',221,221)
  assert phase=='pick' and anchor is None and not sc.grab_current()
  send('<ButtonPress-1>',180,180)
  assert anchor==(180,180) and sc.grab_current()==sc
  send('<B1-Motion>',600,290);send('<ButtonRelease-1>',600,290)
  assert phase=='run' and region==(180,180,600,290) and not sc.grab_current()
  assert scroll_lock.source==handle(win)
  assert not U.GetWindowLongW(handle(bar),-20)&32
 def test_pick():
  keys.put(2 if live else 1)
  root.after(120,challenge)
 root.after(900,test_pick);root.after(14000,root.quit)
keys=queue.Queue();ready=threading.Event()
def listen():
 global registered
 registered=U.RegisterHotKey(None,1,0x4001,88) and U.RegisterHotKey(None,2,0x4005,88)
 ready.set()
 msg=W.MSG();esc=False
 while registered:
  if not esc and phase!='idle':esc=bool(U.RegisterHotKey(None,3,0x4000,27))
  elif esc and phase=='idle':U.UnregisterHotKey(None,3);esc=False
  while U.PeekMessageW(C.byref(msg),None,0x312,0x312,1):
   if msg.wParam in (1,2):
    ticket=captures.request(False,msg.time)
    if ticket:keys.put((msg.wParam,ticket))
   else:keys.put(msg.wParam)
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
 code_key=crow_shortcut.Shortcut(lambda ticket:keys.put((4,ticket)))
 code_key.start()
 home()
 def hidehome():
  if phase=='idle':
   if menu.visible():root.after(900,hidehome)
   else:bar.withdraw()
 root.after(6500,hidehome)
threading.Thread(target=worker,daemon=True).start()
root.after(2400,wink);poll_keys();root.after(35,poll)
try:root.mainloop()
finally:scroll_lock.close()
quiet()
if not test:code_key.close()
if test and not busy:func('BaseAPIDelete',None,P)(api)
os._exit(0 if not test or stage==2 else 1)
