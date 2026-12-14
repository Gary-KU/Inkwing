import os,sys,ctypes as C,ctypes.wintypes as W,threading,time,queue,tkinter as tk,requests,re,functools
from pathlib import Path
if '--code' in sys.argv:
 import runpy
 runpy.run_path(str(Path(__file__).with_name('crow_code.pyw')),run_name='__main__')
 sys.exit()
from PIL import Image,ImageTk,ImageFont,ImageGrab,ImageDraw,ImageOps,ImageChops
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
 z=min(2.4,3200/max(w,h))
 a=im.convert('L').resize((round(w*z),round(h*z)),Image.Resampling.LANCZOS)
 if a.resize((1,1)).getpixel((0,0))<120:a=ImageOps.invert(a)
 a=ImageOps.expand(ImageOps.autocontrast(a),16,255)
 psm(api,7 if h<54 and w>h*3 else 3 if h>180 else 6)
 setimg(api,a.tobytes(),a.width,a.height,1,a.width)
 p=tsv(api,0)
 if not p:return []
 try:rows=C.string_at(p).decode('utf8','replace').splitlines()
 finally:free(p)
 groups={}
 for row in rows:
  v=row.split('\t',11)
  if len(v)!=12 or v[0]!='5' or not v[11].strip() or float(v[10])<22:continue
  x,y,b,d=map(int,v[6:10])
  groups.setdefault(tuple(v[1:4]),[]).append(((x-16)/z,(y-16)/z,(x+b-16)/z,(y+d-16)/z,v[11]))
 result=[]
 for g in groups.values():
  txt=re.sub(r'(?<=[一-鿿]) +(?=[一-鿿])','',' '.join(q[4] for q in g))
  if re.search(r'[a-zA-Z一-鿿ぁ-ヿ가-힣]',txt):
   result.append((tuple(round(f(q[i] for q in g)) for i,f in enumerate([min,min,max,max])),txt))
 return result
session=requests.Session()
direct=requests.Session()
@functools.lru_cache(256)
def translate(text,mode=0):
 if '--offline' in sys.argv and test:return {'Good morning':'早上好','Hello world':'你好世界'}[text]
 target='en' if len(re.findall('[一-鿿]',text))>len(re.findall('[A-Za-z]',text)) else 'zh-CN'
 source='auto'
 if mode:_,source,target=options[mode]
 try:
  g=direct.get('https://translate.googleapis.com/translate_a/single',params={'client':'gtx','sl':source,'tl':target,'dt':'t','q':text},timeout=(2.2,3.5))
  g.raise_for_status()
  value=''.join(v[0] for v in g.json()[0] if v and v[0]).strip()
  if value:return value
 except (requests.RequestException,ValueError,KeyError,TypeError,IndexError):pass
 r=session.get('https://mozhi.ducks.party/api/translate',params={'engine':'google','from':source,'to':target,'text':text},timeout=(3,5))
 r.raise_for_status()
 ans=r.json()['translated-text'].strip()
 if not ans:raise ValueError()
 return ans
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
bw=408;bh=50;gap=16

card=window()
card.attributes('-transparentcolor','')
card.attributes('-alpha',.996)
card.configure(bg='#dadfed')
box=tk.Frame(card,bg='#ffffff');box.pack(fill='both',expand=True,padx=1,pady=1)
cap=tk.Frame(box,bg='#ffffff');cap.pack(fill='x',padx=14,pady=(9,0))
title=tk.Label(cap,text='译文',font=('Microsoft YaHei UI',-13,'bold'),bg='white',fg=blue)
title.pack(side='left')
metric=tk.Label(cap,bg='white',fg='#70778e',font=('Segoe UI',-12))
metric.pack(side='right')
body=tk.Text(box,font=('Microsoft YaHei UI',-18,'bold'),fg=ink,bg='white',bd=0,highlightthickness=0,wrap='char',spacing3=4,selectbackground='#c7e7ff',cursor='xterm',width=1,height=1)
body.pack(fill='both',expand=True,padx=14,pady=(5,10))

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
 if e.widget in buttons:return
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
for widget in (cap,title,metric,cv,body,box,card):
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
 overlay.withdraw();jobs.put((epoch,*cached,direction));paint('翻译中…')
langs=tk.Menu(root,tearoff=0,font=('Microsoft YaHei UI',11))
def language_menu():
 langs.delete(0,'end')
 for i,(name,_,_) in enumerate(options):
  langs.add_command(label=('✓  ' if i==direction else '    ')+name,command=lambda i=i:choose(i))
 langs.tk_popup(bar.winfo_rootx()+45,bar.winfo_rooty()+bh)


import subprocess,winreg
locked=False;expanded=False;hover=-1;peeking=False;history=[];speech=None;mouseWas=False;notice='';tipjob=None
dark=None;hint='';popup=None
def theme():
 global dark,fg,bg,plate,accent,soft,muted
 try:
  with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as k:
   value=not winreg.QueryValueEx(k,'AppsUseLightTheme')[0]
 except OSError:value=False
 if value!=dark:
  dark=value
  fg,bg,plate,accent,soft,muted=('#f5f6ff','#22242d','#303340','#adc2ff','#394567','#adb3c5') if dark else ('#1d2031','#ffffff','#f4f6fb','#294dd9','#e6edff','#697288')
  card.configure(bg='#474955' if dark else '#d5d9e6')
  for w in (box,cap,body,metric,title,foot):w.configure(bg=bg)
  title.configure(fg=accent);metric.configure(fg=muted)
  body.configure(fg=fg,selectbackground=soft,selectforeground=fg)
  for w in buttons:w.configure(bg=bg,fg=accent)
  paint()
 root.after(4000,theme)
def roundcard(w,h):
 g=C.windll.gdi32
 g.CreateRoundRectRgn.restype=P
 shape=g.CreateRoundRectRgn(0,0,w+1,h+1,32,32)
 if not U.SetWindowRgn(handle(card),P(shape),True):g.DeleteObject(P(shape))
 corner=I(2)
 C.windll.dwmapi.DwmSetWindowAttribute(handle(card),33,C.byref(corner),4)
def fade(n=0):
 if not card.winfo_ismapped():return
 card.attributes('-alpha',(.76,.86,.94,.996)[n])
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
foot=tk.Frame(box);foot.pack(before=body,side='bottom',fill='x',padx=12,pady=(0,9))
buttons=[]
for text,cmd in [('朗读',speak),('原文',compare),('覆盖',toggle),('最近',recent),('复制译文',copytext)]:
 w=tk.Label(foot,text=text,font=('Microsoft YaHei UI',-13,'bold'),cursor='hand2',padx=8,pady=4)
 w.pack(side='right' if text=='复制译文' else 'left',padx=2);buttons.append(w)
 w.bind('<Button-1>',lambda e,c=cmd:c())
 w.bind('<Enter>',lambda e:e.widget.configure(bg=soft));w.bind('<Leave>',lambda e:e.widget.configure(bg=bg))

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
  h=next((j for j,k in enumerate([48,165,211,276,337,370,409]) if x-actual(bar)[0]<k),-1) if over else -1
  if (expanded,hover)!=(around,h):
   expanded=around;hover=h;paint()
  if down and not mouseWas and not around and not dragging and not live and not locked and not test and not menu.winfo_ismapped() and not langs.winfo_ismapped() and not (popup and popup.winfo_exists()):
   stop()
  mouseWas=down
 root.after(45 if phase=='run' else 140,interaction)

def drawcard(text,heading):
 if not region or not text:
  card.withdraw();return
 x,y,r,b=region
 width=max(370,min(620,max(bw,r-x)))
 f=font(18);count=sum(max(1,int(f.getlength(s)/(width-38))+1) for s in text.splitlines())
 height=min(324,99+count*32)
 area=workarea(region)
 left,top=dock(region,width,height+bh+gap,area)
 position(left,top)
 title.configure(text=heading+('   ·   滚动查看更多' if height>=324 else ''))
 metric.configure(text=notice or f'{elapsed:.2f} s')
 body.configure(state='normal');body.delete('1.0','end');body.insert('1.0',text);body.configure(state='disabled')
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
def pill(x,y,w,h,color):
 cv.create_line(x+h//2,y+h//2,x+w-h//2,y+h//2,fill=color,width=h,capstyle='round')
def label(x,y,text,color=ink,n=13):
 cv.create_text(x,y,text=text,fill=color,font=('Microsoft YaHei UI',-n,'bold'))
def bird(blink=False):
 cv.delete('bird')
 def oval(x,y,a,b,c):cv.create_oval(x,y,a,b,fill=c,outline='',tags='bird')
 oval(9,9,43,42,ink);oval(14,7,23,16,ink)
 cv.create_polygon(33,25,47,27,34,31,fill='#ffb943',outline='',tags='bird')
 for x in (21,32):
  if blink:cv.create_line(x-3,22,x+3,22,fill='white',width=2,tags='bird')
  else:oval(x-4,17,x+4,26,'white');oval(x-1,16 if busy else 19,x+3,21 if busy else 24,ink)
 oval(15,27,21,30,'#ff899b')
 if phase=='run' and busy:
  cv.create_oval(36,7,43,14,fill='#52e3b3',outline='',tags='bird')
 if phase=='run' and ('失败' in hint or '没看清' in hint or '小差' in hint):
  cv.create_text(40,12,text='?',fill='#ffa436',font=('Segoe UI',-16,'bold'),tags='bird')
def wink():
 bird(True);root.after(130,bird);root.after(4100,wink)
def paint(msg=None):
 global hint
 if msg is not None:hint=msg
 cv.delete('all');pill(0,0,bw,bh,plate);bird()
 if phase=='idle':
  pill(51,7,111,36,blue);label(106,25,'单次  Alt X','white')
  pill(168,7,151,36,mint);label(243,25,'实时  Alt Shift X')
  label(345,25,'最近',accent,12)
 elif phase=='pick':
  label(207,25,('实时' if live else '单次')+'  ·  框住文字，松手开译',fg,14)
 else:
  if hover>0:
   a,b=[(0,0),(48,165),(165,211),(211,276),(276,337),(337,370),(370,408)][hover]
   if hover>1:pill(a+1,8,b-a-2,34,soft)
  pill(48,8,115,34,soft);label(105,25,options[direction][0]+' ▾',accent,12)
  label(187,24,'⇄',accent,22)
  status=hint if hint in ('读字中…','翻译中…','没看清，再框大点','网络开小差了','识别失败') else ''
  if status and not expanded:label(266,25,status,fg,12)
  elif expanded:
   label(243,25,('继续' if pause else '暂停') if live else '重译',fg)
   label(305,25,'已固定' if locked else '固定',accent if locked else fg,12)
  else:
   cv.create_oval(224,21,232,29,fill='#ffbb47' if pause else '#27bf91',outline='')
   label(280,25,'已固定' if locked else ('已暂停' if pause else '实时' if live else '单次'),muted,12)
  label(353,24,'···',fg,16)
 label(387,24,'×',fg,21)
 buttons[1].configure(text='原文' if show else '译文')
 buttons[2].configure(text='取消覆盖' if cover else '覆盖')
 buttons[4].configure(text='复制译文' if show else '复制原文')
def position(x,y):
 place(bar,max(X,min(x,X+Wd-bw)),max(Y,min(y,Y+H-bh)),bw,bh);exclude(bar)
def stop(idle=False):
 global epoch,region,phase,busy,answer,cached,original
 global peeking,expanded,hover
 if dragging:release(None)
 peeking=False;expanded=False;hover=-1;quiet();cached=None;original=''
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
 x=e.x
 if x>=370:
  if phase=='idle':bar.withdraw()
  else:stop()
 elif phase=='idle':
  if x<48:menu.tk_popup(e.x_root,e.y_root)
  elif x>=320:recent()
  else:begin(x>=165)
 elif phase=='run':
  if 48<=x<165:language_menu()
  elif 165<=x<211:swap()
  elif 211<=x<276:
   if not live and cached:choose(direction);return
   pause=not pause if live else False
   epoch+=1;busy=False;last=None;paint('')
   if not pause:scan(epoch)
  elif 276<=x<337:pin()
  elif x>=337:menu.tk_popup(e.x_root,e.y_root)

cv.configure(cursor='hand2')
code_app=Path(__file__).with_name('crow_code.pyw')
def open_code():
 # The reader owns its own Tk loop, OCR instance and model process.
 try:
  pythonw=Path(sys.executable).with_name('pythonw.exe')
  args=[sys.executable,'--code'] if getattr(sys,'frozen',False) else [str(pythonw if pythonw.exists() else sys.executable),'-B',str(code_app)]
  subprocess.Popen(args,creationflags=subprocess.CREATE_NO_WINDOW)
 except OSError:
  from tkinter import messagebox
  messagebox.showerror('小乌鸦','无法启动代码解读，请检查安装目录。',parent=bar)
menu=tk.Menu(root,tearoff=0,font=('Microsoft YaHei UI',10))
menu.add_command(label='单次翻译     Alt + X',command=lambda:begin(False))
menu.add_command(label='实时翻译     Alt + Shift + X',command=lambda:begin(True))
menu.add_command(label='最近翻译',command=recent)
if code_app.is_file():menu.add_command(label='代码解读…',command=open_code)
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
  last=thumb;busy=True;began=time.perf_counter();jobs.put((token,im,None,direction))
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
  t,im,data,mode=jobs.get()
  if t!=epoch:continue
  try:
   if data is None:data=read(im)
   if t!=epoch:continue
   if test and [s for _,s in data] not in (['Hello world'],['Good morning']):raise RuntimeError('unexpected test image')
   if not data:done.put((t,None,'','没看清，再框大点'));continue
   done.put((t,None,None,'翻译中…','\n'.join(s for _,s in data),(im,data)))
   out=[]
   for i in range(0,len(data),8):
    if t!=epoch:break
    group=data[i:i+8]
    translated=translate('\n'.join(s for _,s in group),mode).splitlines()
    if len(translated)!=len(group):
     translated=[translate(s,mode) for _,s in group if t==epoch]
    out.extend((p,z) for (p,_),z in zip(group,translated))
   if t==epoch:done.put((t,render(im,out),'\n'.join(s for _,s in out),''))
  except Exception as ex:
   if test:print(repr(ex),flush=True)
   done.put((t,None,'','网络开小差了' if isinstance(ex,(requests.RequestException,KeyError,ValueError)) else '识别失败'))

def poll():
 global answer,busy,last,elapsed,original,cached
 while not keys.empty():
  k=keys.get()
  if k==3:stop()
  elif k in (1,2):begin(k==2)
 while not done.empty():
  t,layer,txt,note,*src=done.get()
  if t!=epoch or not region:continue
  paint(note)
  if txt is None:
   original,cached=src
   if not answer:
    elapsed=time.perf_counter()-began;drawcard(original,'原文  ·  正在翻译')
   continue
  busy=False;answer=txt;elapsed=time.perf_counter()-began
  if layer is not None:
   pane.image=ImageTk.PhotoImage(layer);pane.configure(image=pane.image)
   remember();display();drawlayer();bird(True);root.after(145,bird)
  else:
   hideall()
   if note.startswith('没看清'):cached=None
   if note.startswith('网络') and original:drawcard(original,'原文  ·  联网失败')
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
 home()
 def hidehome():
  if phase=='idle':bar.withdraw()
 root.after(6500,hidehome)
threading.Thread(target=worker,daemon=True).start()
root.after(2400,wink);root.after(35,poll);root.mainloop();quiet()
if test and not busy:func('BaseAPIDelete',None,P)(api)
os._exit(0 if not test or stage==2 else 1)

