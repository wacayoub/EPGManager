# Pictures of the menus and lists. The home screen: tools/aurora_art.py
import sys,math,os
from PIL import Image,ImageDraw
out=sys.argv[1]; BG=(10,10,18); X=3
def hx(s): return tuple(int(s[i:i+2],16) for i in (1,3,5))
def mix(a,b,t): return tuple(a[i]+(b[i]-a[i])*t for i in range(len(a)))
def rr(w,h,r,fill=None,outline=None,width=0):
    m=Image.new("L",(w*X,h*X),0); d=ImageDraw.Draw(m); d.rounded_rectangle((0,0,w*X-1,h*X-1),r*X,fill=255)
    if outline: d.rounded_rectangle((width*X,width*X,(w-width)*X-1,(h-width)*X-1),(r-width)*X,fill=0)
    return m.resize((w,h),Image.LANCZOS)
def solid(name,w,h,r,c,a=255,**k):
    i=Image.new("RGBA",(w,h),c+(0,)); i.putalpha(rr(w,h,r,**k).point(lambda v:v*a//255)); i.save(out+"/"+name,optimize=True)
solid("row.png",1740,84,14,(255,255,255),16); solid("row_on.png",1740,84,14,(255,255,255))
solid("setting.png",1090,76,14,(255,255,255),16); solid("setting_on.png",1090,76,14,(255,255,255))
solid("line.png",1090,54,12,(255,255,255),16); solid("line_on.png",1090,54,12,(255,255,255))
