import sys,math,os
from PIL import Image,ImageDraw
out=sys.argv[1]; BG=(10,10,18); X=3
def hx(s): return tuple(int(s[i:i+2],16) for i in (1,3,5))
def mix(a,b,t): return tuple(a[i]+(b[i]-a[i])*t for i in range(len(a)))
def rr(w,h,r,fill=None,outline=None,width=0):
    m=Image.new("L",(w*X,h*X),0); d=ImageDraw.Draw(m); d.rounded_rectangle((0,0,w*X-1,h*X-1),r*X,fill=255)
    if outline: d.rounded_rectangle((width*X,width*X,(w-width)*X-1,(h-width)*X-1),(r-width)*X,fill=0)
    return m.resize((w,h),Image.LANCZOS)
# hero: light over the top right corner, fading exactly into the page colour
W,H=1240,620; im=Image.new("RGB",(W,H)); px=im.load(); cx,cy=818,200
bayer=[[0,8,2,10],[12,4,14,6],[3,11,1,9],[15,7,13,5]]
A,B=(122,43,82),(58,23,72)
for y in range(H):
    for x in range(W):
        t=math.hypot((x-cx)/1100.0,(y-cy)/700.0)/.74
        edge=min(1,x/420.0)*min(1,(H-1-y)/260.0); edge=edge*edge*(3-2*edge)
        c=mix(A,B,t/.51) if t<.51 else mix(B,BG,min(1,(t-.51)/.49)); c=mix(BG,c,edge)
        n=bayer[y&3][x&3]/16.0
        px[x,y]=tuple(int(v+n) for v in c)
ov=Image.new("RGBA",(W*2,H*2),(255,177,153,0)); d=ImageDraw.Draw(ov); ox,oy=818*2,500*2
for i in range(8):
    r=(60+i*44)*2; d.arc((ox-r,oy-r,ox+r,oy+r),180,360,fill=(255,177,153,int(230-i*26)),width=6)
d.ellipse((ox-32,oy-32,ox+32,oy+32),fill=(255,177,153,255))
im.paste(ov.resize((W,H),Image.LANCZOS),(0,0),ov.resize((W,H),Image.LANCZOS)); im.save(out+"/hero.png",optimize=True)
cols=[("#C2413B","#5A1420"),("#6C3FC5","#2A1466"),("#C77A17","#6B3205"),("#1B8C83","#0A4550"),("#2F74D0","#10305F"),("#C23B86","#54123F"),("#46903A","#1B4418")]
for k,(a,b) in enumerate(cols,1):
    a,b=hx(a),hx(b); w,h=234,292; g=Image.new("RGB",(w,h)); p=g.load()
    for y in range(h):
        for x in range(w):
            t=max(0,min(1,(y/h)*.85+(x/w)*.15)); n=bayer[y&3][x&3]/16.0; p[x,y]=tuple(int(v+n) for v in mix(a,b,t))
    t=Image.new("RGB",(190,8),(255,255,255)); g.paste(t,(22,242),rr(190,8,4).point(lambda v:v*70//255))
    g=g.convert("RGBA"); g.putalpha(rr(w,h,18)); g.save(out+"/card%d.png"%k,optimize=True)
def solid(name,w,h,r,c,a=255,**k):
    i=Image.new("RGBA",(w,h),c+(0,)); i.putalpha(rr(w,h,r,**k).point(lambda v:v*a//255)); i.save(out+"/"+name,optimize=True)
solid("card_focus.png",258,316,28,(255,255,255),outline=1,width=6)
solid("button.png",246,82,14,(255,255,255),36); solid("button_on.png",246,82,14,(255,255,255))
solid("row.png",1740,84,14,(255,255,255),16); solid("row_on.png",1740,84,14,(255,255,255))
solid("setting.png",1090,76,14,(255,255,255),16); solid("setting_on.png",1090,76,14,(255,255,255))
solid("line.png",1090,54,12,(255,255,255),16); solid("line_on.png",1090,54,12,(255,255,255))
m=Image.new("L",(150*X,34*X),0); dd=ImageDraw.Draw(m); dd.rounded_rectangle((-20*X,0,150*X-1,34*X-1),9*X,fill=255)
i=Image.new("RGBA",(150,34),(255,209,102,0)); i.putalpha(m.resize((150,34),Image.LANCZOS)); i.save(out+"/badge.png",optimize=True)
