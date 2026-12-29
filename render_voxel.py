#!/usr/bin/env python3
"""Voxel lyric renderer: original code-rendered isometric voxel scenes, one
literal scene per lyric line, synced to a voice track you supply.
No game assets and no copyrighted song: every box is drawn in code.
Requires Pillow and ffmpeg on PATH.

Usage:
  python3 render_voxel.py --stills                 # 6-scene preview sheet
  python3 render_voxel.py --audio voice.wav --output out.mp4
Edit STARTS/DURS/CHUNKS below to match your own lines and timings."""
import math, random, subprocess, wave, struct, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).parent
AUDIO = OUT / "voice.wav"  # override with --audio
W, H, FPS = 1080, 1920, 24
SW, SH = 540, 960                      # scene render res, nearest-upscaled (crisp voxels)
STARTS = [0.6, 5.66, 10.68, 15.14, 19.59, 23.83]   # start time of each line in the voice track
DURS   = [4.49, 4.55, 3.50, 3.46, 3.93, 4.83]
TOTAL  = 0.6 + 28.06 + 1.4
CHUNKS = [
 ["Kuch faasle","shikayat se","nahi, samajh","se bante","hain."],
 ["Maine tumhein","khoya nahi,","bas khud","ko lauta","liya."],
 ["Jo dil","mein tha,","wo aaj","bhi izzat","se rakha","hai."],
 ["Ab na","awaaz dunga,","na wajah","poochhunga."],
 ["Tum apni","raah chalo,","main apni","khamoshi ke","saath."],
 ["Kuch mohabbatein","khatm nahi","hoti, bas","bolna chhod","deti hain."],
]
random.seed(29)
STARS = [(random.random()*SW, random.random()*SH*0.55, random.uniform(0.6,2.0), random.random()*6.28) for _ in range(150)]
RAIN  = [(random.random()*SW, random.random()*SH, random.uniform(380,620)) for _ in range(110)]

def shade(c, f): return tuple(max(0, min(255, int(v*f))) for v in c)
def lerp(a, b, t): return a + (b-a)*t
def mix(c1, c2, t): return tuple(int(lerp(c1[i], c2[i], t)) for i in range(3))

# ---------- isometric box engine ----------
class Cam:
    def __init__(self, s, ox, oy): self.s, self.ox, self.oy = s, ox, oy
    def P(self, x, y, z):
        return (self.ox + (x-y)*0.866*self.s, self.oy + (x+y)*0.5*self.s - z*self.s)

def draw_boxes(d, cam, boxes):
    # boxes: (x,y,z,w,dep,h,color) ; painter: far (small x+y) first, low z first
    for (x, y, z, w, dep, h, c) in sorted(boxes, key=lambda b: (b[0]+b[1], b[2])):
        P = cam.P
        # right face (x+w plane), left face (y+dep plane), top
        d.polygon([P(x+w,y,z), P(x+w,y+dep,z), P(x+w,y+dep,z+h), P(x+w,y,z+h)], fill=shade(c,0.62))
        d.polygon([P(x,y+dep,z), P(x+w,y+dep,z), P(x+w,y+dep,z+h), P(x,y+dep,z+h)], fill=shade(c,0.82))
        d.polygon([P(x,y,z+h), P(x+w,y,z+h), P(x+w,y+dep,z+h), P(x,y+dep,z+h)], fill=shade(c,1.12))

MALE_COAT, MALE_PANTS = (52,88,168), (30,38,66)      # consistent main male: blue coat/pants
FEM_DRESS, FEM_HAIR = (172,52,82), (30,20,26)         # consistent female: rose/maroon, long dark hair
SKIN = (238,190,152)

def person_male(B, x, y, z, walk=0.0, sit=False, s=1.32):
    """Main character: SHORT hair cap only, broad shoulders, blue coat, separated trouser legs."""
    sw = math.sin(walk)*0.20 if walk else 0.0
    if sit:
        B += [(x-0.34*s,y-0.05*s,z,0.26*s,0.52*s,0.24*s,MALE_PANTS),                 # seated legs forward
              (x+0.08*s,y-0.05*s,z,0.26*s,0.52*s,0.24*s,shade(MALE_PANTS,0.85)),
              (x-0.30*s,y-0.20*s,z+0.20*s,0.60*s,0.40*s,0.34*s,MALE_PANTS)]
        bz = z+0.50*s
    else:
        B += [(x-0.26*s+sw*s,y-0.14*s,z,0.26*s,0.28*s,0.82*s,MALE_PANTS),            # trouser legs
              (x+0.02*s-sw*s,y-0.14*s,z,0.26*s,0.28*s,0.82*s,shade(MALE_PANTS,0.82)),
              (x-0.28*s+sw*s,y-0.10*s,z,0.30*s,0.38*s,0.13*s,(24,24,30)),            # shoes
              (x+0.00*s-sw*s,y-0.10*s,z,0.30*s,0.38*s,0.13*s,(24,24,30))]
        bz = z+0.82*s
    B += [(x-0.36*s,y-0.22*s,bz,0.72*s,0.44*s,0.78*s,MALE_COAT),                     # broad torso/shoulders
          (x-0.13*s,y+0.20*s,bz+0.34*s,0.26*s,0.05*s,0.42*s,(238,240,246)),          # white shirt front
          (x-0.36*s,y-0.22*s,bz,0.72*s,0.44*s,0.12*s,(28,44,84)),                    # belt/hem
          (x-0.54*s,y-0.16*s,bz+0.06*s,0.18*s,0.28*s,0.66*s,shade(MALE_COAT,0.88)),  # arms
          (x+0.36*s,y-0.16*s,bz+0.06*s,0.18*s,0.28*s,0.66*s,shade(MALE_COAT,0.74)),
          (x-0.54*s,y-0.13*s,bz-0.08*s,0.18*s,0.24*s,0.16*s,SKIN),                   # hands
          (x+0.36*s,y-0.13*s,bz-0.08*s,0.18*s,0.24*s,0.16*s,SKIN),
          (x-0.23*s,y-0.20*s,bz+0.82*s,0.46*s,0.40*s,0.38*s,SKIN),                   # head
          (x-0.26*s,y-0.23*s,bz+1.08*s,0.52*s,0.46*s,0.28*s,(34,28,26)),             # SHORT hair: full top cap
          (x-0.25*s,y-0.22*s,bz+0.96*s,0.50*s,0.10*s,0.20*s,(34,28,26))]             # short back, ears/neck clear

def person_female(B, x, y, z, walk=0.0, sit=False, s=1.32, muted=False):
    """Female: LONG dark hair (side panels to waist + front strands), narrower torso,
    stepped skirt silhouette flaring to knees, slim legs below. Distinct shape, not just colour."""
    dress = shade(FEM_DRESS, 0.62) if muted else FEM_DRESS
    hair = shade(FEM_HAIR, 1.5) if muted else FEM_HAIR
    skin = shade(SKIN, 0.8) if muted else SKIN
    sw = math.sin(walk)*0.16 if walk else 0.0
    if sit:
        # skirt spreads as a wide seated cone
        B += [(x-0.48*s,y-0.34*s,z,0.96*s,0.78*s,0.30*s,shade(dress,0.9)),
              (x-0.38*s,y-0.27*s,z+0.30*s,0.76*s,0.60*s,0.26*s,dress)]
        bz = z+0.56*s
    else:
        B += [(x-0.20*s+sw*s,y-0.11*s,z,0.17*s,0.20*s,0.52*s,skin),                  # slim legs below skirt
              (x+0.05*s-sw*s,y-0.11*s,z,0.17*s,0.20*s,0.52*s,shade(skin,0.88)),
              (x-0.22*s+sw*s,y-0.07*s,z,0.21*s,0.32*s,0.11*s,(70,26,40)),            # shoes
              (x+0.03*s-sw*s,y-0.07*s,z,0.21*s,0.32*s,0.11*s,(70,26,40)),
              # stepped SKIRT: three widening tiers waist->knees (trapezoid silhouette)
              (x-0.50*s,y-0.38*s,z+0.46*s,1.00*s,0.76*s,0.30*s,shade(dress,0.86)),
              (x-0.42*s,y-0.32*s,z+0.74*s,0.84*s,0.64*s,0.28*s,dress),
              (x-0.34*s,y-0.27*s,z+1.00*s,0.68*s,0.54*s,0.26*s,shade(dress,1.08))]
        bz = z+1.24*s
    B += [(x-0.27*s,y-0.19*s,bz,0.54*s,0.38*s,0.58*s,shade(dress,1.14)),             # narrower torso
          (x-0.43*s,y-0.14*s,bz+0.02*s,0.15*s,0.24*s,0.54*s,shade(dress,0.95)),      # arms (dress sleeves)
          (x+0.28*s,y-0.14*s,bz+0.02*s,0.15*s,0.24*s,0.54*s,shade(dress,0.8)),
          (x-0.43*s,y-0.11*s,bz-0.12*s,0.15*s,0.21*s,0.15*s,skin),
          (x+0.28*s,y-0.11*s,bz-0.12*s,0.15*s,0.21*s,0.15*s,skin),
          # LONG HAIR back panel: wider than torso, head-top down past waist (edges read in iso)
          (x-0.36*s,y-0.34*s,bz-0.42*s,0.72*s,0.20*s,1.52*s,hair),
          (x-0.22*s,y-0.19*s,bz+0.62*s,0.44*s,0.38*s,0.36*s,skin),                   # head
          (x-0.30*s,y-0.27*s,bz+0.90*s,0.60*s,0.52*s,0.26*s,hair),                   # hair crown, wider than head
          # side hair panels hanging to chest/waist on BOTH sides of face
          (x-0.38*s,y-0.16*s,bz-0.18*s,0.17*s,0.36*s,1.22*s,shade(hair,1.25)),
          (x+0.21*s,y-0.16*s,bz-0.18*s,0.17*s,0.36*s,1.22*s,shade(hair,0.9))]

def person(B, x, y, z, coat, pants, **kw):   # legacy shim -> male (keeps any missed call consistent)
    person_male(B, x, y, z, walk=kw.get("walk",0.0), sit=kw.get("sit",False))

def lamp(B, x, y, z=0.0, h=2.1):
    B += [(x-0.08,y-0.08,z,0.16,0.16,h,(58,62,78)),
          (x-0.26,y-0.26,z+h,0.52,0.52,0.52,(255,214,120)),
          (x-0.32,y-0.32,z+h+0.52,0.64,0.64,0.14,(44,48,64))]

def flowers(B, cx, cy, n=14, seed=3, z=0.0):
    rng = random.Random(seed)
    for _ in range(n):
        fx, fy = cx+rng.uniform(-1.6,1.6), cy+rng.uniform(-1.2,1.2)
        B.append((fx,fy,z,0.09,0.09,0.34,(52,120,76)))
        B.append((fx-0.09,fy-0.09,z+0.34,0.27,0.27,0.22,
                  rng.choice([(244,120,150),(255,205,110),(220,90,110),(240,240,250)])))
    for _ in range(6):  # leafy tufts
        fx, fy = cx+rng.uniform(-1.8,1.8), cy+rng.uniform(-1.3,1.3)
        B.append((fx,fy,z,0.42,0.42,0.34,shade((46,110,72),rng.uniform(0.8,1.25))))

def foreground(B, seed=1, leaf=(40,96,70)):
    """Fill lower frame: foreground terrace props at bottom corners + centre path stones
    leading toward camera. Caption zone (centre, ~y 0.67H) stays clear of tall props."""
    flowers(B, 10.6, 20.6, 18, seed)         # bottom-left flower bed
    flowers(B, 20.6, 10.6, 18, seed+10)      # bottom-right flower bed
    tree(B, 9.2, 22.0, 0, h=2.2, leaf=leaf)  # foreground trees framing corners
    tree(B, 22.0, 9.2, 0, h=2.2, leaf=leaf)
    lamp(B, 12.6, 19.2); lamp(B, 19.2, 12.6) # foreground lamps
    rng = random.Random(seed+99)             # scattered blooms/tufts across foreground band
    for _ in range(42):
        gx = rng.uniform(4,26); gy = rng.uniform(28,40)-gx
        if 3 < gy < 27 and abs(gx-gy) > 3.2:
            B.append((gx,gy,0.0,0.3,0.3,rng.uniform(0.22,0.45),
                      rng.choice([(244,120,150),(255,205,110),(70,140,90),(220,90,110)])))
    for i in range(7):                        # path stones from scene centre to bottom edge
        t = i/6
        B.append((lerp(11.6,18.2,t)-0.45, lerp(11.6,18.2,t)-0.45, 0.02, 0.9,0.9,0.13,
                  shade((214,190,150), 0.72+0.07*i)))

def cat(B, x, y, z=0.0):
    c = (238,150,70)
    B += [(x-0.28,y-0.16,z+0.18,0.56,0.32,0.30,c),(x+0.22,y-0.15,z+0.40,0.30,0.30,0.30,c),
          (x+0.24,y-0.15,z+0.70,0.10,0.10,0.16,c),(x+0.40,y-0.15,z+0.70,0.10,0.10,0.16,c),
          (x-0.44,y-0.05,z+0.42,0.18,0.12,0.42,shade(c,0.9)),
          (x-0.22,y-0.12,z,0.13,0.13,0.20,shade(c,0.85)),(x+0.12,y-0.12,z,0.13,0.13,0.20,shade(c,0.85))]

def tree(B, x, y, z, h=1.6, leaf=(34,92,64)):
    B.append((x-0.12,y-0.12,z,0.24,0.24,h*0.55,(92,62,40)))
    for i,(dx,dy,dz,sz) in enumerate([(0,0,0,1.15),(-0.3,0.15,0.5,0.85),(0.3,-0.1,0.55,0.8),(0,0,1.0,0.6)]):
        B.append((x+dx-sz/2,y+dy-sz/2,z+h*0.5+dz,sz,sz,sz*0.8,shade(leaf,0.9+0.12*i)))

def house(B, x, y, z, w, dep, h, wall, roof, lit=True, tt=0.0):
    B.append((x,y,z,w,dep,h,wall))
    for i in range(3):  # stepped voxel roof
        f = i*0.28
        B.append((x-0.25+f,y-0.25+f,z+h+i*0.32,w+0.5-2*f,dep+0.5-2*f,0.34,shade(roof,1.0-0.1*i)))
    if lit:  # warm windows on both visible faces
        win = (255,196,92)
        for i in range(int(w)):
            if (i*7+int(x)) % 2 == 0:
                B.append((x+0.35+i,y+dep-0.02,z+h*0.45,0.42,0.06,0.55,win))
        for i in range(int(dep)):
            if (i*5+int(y)) % 2 == 1:
                B.append((x+w-0.02,y+0.35+i,z+h*0.45,0.06,0.42,0.55,shade(win,0.85)))

def ground(B, n=29, top=(44,58,74), side=(30,40,54), checker=0.94):
    # v2: ground extended toward camera (+x/+y) so terrace fills bottom of frame;
    # far corner unchanged, foreground rows slightly darker (caption contrast)
    rng = random.Random(7)
    for i in range(n):
        for j in range(n):
            fg = 0.82 if i+j >= 30 else (0.92 if i+j >= 24 else 1.0)
            c = shade(top, fg * (checker if (i+j) % 2 else 1.0) * rng.uniform(0.92,1.10))
            B.append((i,j,-3.4,1,1,3.4,c))

def sky_img(top, mid, bot):
    im = Image.new("RGB",(SW,SH)); px = im.load()
    for yy in range(SH):
        t = yy/SH
        c = mix(top,mid,t*2) if t < 0.5 else mix(mid,bot,(t-0.5)*2)
        for xx in range(0,SW,4):
            for k in range(4): px[xx+k,yy] = c
    return im

SKIES = [((16,20,48),(52,44,86),(120,72,84)),    # dusk violet (faasle)
         ((10,18,44),(30,44,80),(64,80,110)),    # night blue (lauta)
         ((22,14,44),(58,32,72),(110,58,78)),    # plum (dil)
         ((12,22,40),(34,54,76),(80,96,104)),    # steel dawn (train)
         ((8,14,40),(26,38,74),(58,66,100)),     # deep night (raah)
         ((6,10,34),(20,30,66),(46,54,92))]      # moon night (rooftop)
_sky_cache = {}
def get_sky(i):
    if i not in _sky_cache: _sky_cache[i] = sky_img(*SKIES[i])
    return _sky_cache[i].copy()

def moon(d, cx, cy, r, tt):
    for rr, a in [(r*1.9,18),(r*1.45,30),(r*1.18,48)]:
        d.ellipse([cx-rr,cy-rr,cx+rr,cy+rr], fill=(240,230,190,a))
    cell = r/4.2
    for i in range(-4,5):
        for j in range(-4,5):
            if i*i+j*j <= 17:
                f = 1.0 - 0.045*((i*3+j*5) % 3)
                d.rectangle([cx+i*cell-cell/2, cy+j*cell-cell/2, cx+i*cell+cell/2, cy+j*cell+cell/2],
                            fill=shade((246,238,205),f))

# ---------- scenes: (boxes, moon_xy_r or None, rain_amount) ----------
def scene(idx, p, tt):
    B = []
    if idx == 0:   # faasle: two homes, bridge cubes dissolve, gap widens
        ground(B, top=(66,72,102))
        gap = lerp(0.4, 2.6, p)
        house(B, 2.6-gap*0.35, 8.2, 0, 3.4, 3.2, 2.6, (84,96,132), (52,64,104))   # his blue home
        house(B, 9.0+gap*0.35, 3.8, 0, 3.4, 3.2, 2.6, (128,88,104), (96,52,72))   # her rose home
        for i in range(9):  # bridge that fades/falls from the middle
            x, y = 4.4+i*0.68, 8.2-i*0.56
            fall = max(0.0, p*1.6 - abs(i-4)*0.16)
            if fall < 0.95:
                B.append((x,y,0.55-fall*2.2,0.66,0.66,0.3,shade((214,170,110),1-fall*0.5)))
        person_male(B, 6.0-gap*0.35, 10.7, 0, s=1.42)                    # main male, blue coat
        person_female(B, 11.2+gap*0.35, 6.8, 0, s=1.42)                  # female, long hair + skirt
        flowers(B, 5.2, 13.2, 12, 21); flowers(B, 13.6, 5.6, 12, 22)      # both gardens
        lamp(B, 7.6, 13.0); lamp(B, 13.2, 8.6)
        tree(B, 3.2, 13.5, 0); tree(B, 14.2, 8.8, 0); tree(B, 8.6, 13.8, 0, leaf=(40,80,86))
        foreground(B, seed=1)
        return B, (452,120,34), 0.0
    if idx == 1:   # khud ko lauta: figure walks home, path lights up behind him
        ground(B, top=(58,84,96))
        house(B, 8.6, 1.8, 0, 4.2, 3.6, 3.0, (110,92,84), (140,72,60))
        B.append((10.0,5.38,0,0.95,0.08,1.9,(255,205,110)))          # lit doorway
        fx = lerp(3.2, 9.9, p); fy = lerp(12.6, 7.4, p)
        for i in range(14):                                          # glowing path stones
            t = i/13; px_, py_ = lerp(3.0,10.9,t), lerp(13.0,7.2,t)
            on = 1.0 if t <= p else 0.25
            B.append((px_,py_,0.02,0.62,0.62,0.14,shade((255,196,96),on)))
        person_male(B, fx, fy, abs(math.sin(tt*5.2))*0.07, walk=tt*5.2, s=1.42)
        cat(B, 11.7, 6.3)                                                 # cat waiting at his door
        for tx,ty in [(2.5,6.5),(5.5,3.8),(14.6,10.5),(7.5,14.2)]: tree(B,tx,ty,0)
        B.append((13.2,12.6,0,0.18,0.18,2.2,(70,70,84)))
        B.append((12.95,12.35,2.2,0.68,0.68,0.68,(255,214,120)))     # lamp
        flowers(B, 4.4, 14.6, 12, 31); foreground(B, seed=2)
        return B, (86,104,28), 0.25
    if idx == 2:   # dil izzat se rakha: voxel heart on pedestal under glass dome arcs
        ground(B, top=(80,64,100))
        B.append((6.4,6.4,0,4.2,4.2,0.7,(150,128,168)))
        B.append((7.0,7.0,0.7,3.0,3.0,0.6,(176,152,196)))
        heart = ["XX.XX","XXXXX","XXXXX",".XXX.","..X.."]
        pulse = 1.0 + 0.05*math.sin(tt*2.4)
        cell = 0.62*pulse; z0 = 2.15 + 0.12*math.sin(tt*1.6)
        for r,row in enumerate(heart):
            for c,ch in enumerate(row):
                if ch == 'X':
                    B.append((8.5+(c-2)*cell*1.35-cell*0.5, 8.2,
                              z0+(4-r)*cell, cell*1.0, cell*1.1, cell*0.92,
                              shade((226,74,96), 0.92+0.16*((r+c)%3)/2)))
        for a in range(10):  # orbiting respect-sparkles (small gold cubes)
            ang = tt*0.7 + a*0.628
            B.append((8.5+math.cos(ang)*3.1, 8.5+math.sin(ang)*3.1, 2.6+0.5*math.sin(tt*1.3+a),
                      0.2,0.2,0.2,(255,214,120)))
        person_male(B, 8.5, 13.8, 0, sit=True, s=1.42)
        person_female(B, 13.9, 8.6, 0, s=1.30, muted=True)                # her memory, kept with izzat
        flowers(B, 5.4, 13.4, 14, 41); flowers(B, 13.4, 12.6, 10, 42)
        tree(B, 2.8, 4.2, 0, leaf=(96,64,110)); tree(B, 13.8, 12.8, 0, leaf=(96,64,110))
        foreground(B, seed=3, leaf=(96,64,110))
        return B, (458,110,26), 0.0
    if idx == 3:   # na awaaz: train departs, figure stands still on platform
        ground(B, top=(68,80,94))
        for i in range(17):  # sleepers + rails diagonal
            B.append((i*1.02, 9.6-i*0.34, 0.02, 0.8, 1.7, 0.12, (84,64,48)))
        for i in range(17):
            B.append((i*1.02, 9.9-i*0.34, 0.16, 0.95, 0.14, 0.12, (170,180,190)))
        for i in range(17):
            B.append((i*1.02, 10.9-i*0.34, 0.16, 0.95, 0.14, 0.12, (150,162,174)))
        tx = lerp(1.5, 15.5, p*p*(3-2*p))     # train eases away
        for car in range(3):
            cx, cy = tx-car*4.4, 7.4+car*1.5
            body = (58,110,140) if car else (44,88,128)
            B.append((cx,cy,0.45,3.9,1.9,1.7,body))
            B.append((cx-0.1,cy-0.1,2.15,4.1,2.1,0.35,(36,52,72)))
            for wi in range(4):
                B.append((cx+0.35+wi*0.9, cy+1.88, 1.25, 0.58, 0.06, 0.62, (255,214,130)))
            for wx in (0.5,3.0):
                B.append((cx+wx,cy+0.25,0,0.55,0.4,0.5,(26,28,34)))
                B.append((cx+wx,cy+1.25,0,0.55,0.4,0.5,(26,28,34)))
        B.append((13.6,12.4,0,0.16,0.16,2.6,(70,74,86)))             # signal post
        B.append((13.35,12.15,2.6,0.66,0.66,0.66,(232,84,72) if p<0.5 else (92,214,140)))
        # female in the middle train window (long hair + rose top read at window scale)
        wx, wy = tx+0.55, 7.4
        B += [(wx,wy+1.88,1.05,0.66,0.08,0.62,shade(FEM_DRESS,1.15)),     # rose top in window
              (wx+0.08,wy+1.90,1.58,0.50,0.08,0.50,SKIN),                 # face
              (wx-0.06,wy+1.86,1.12,0.18,0.09,1.02,FEM_HAIR),             # long hair sides
              (wx+0.54,wy+1.86,1.12,0.18,0.09,1.02,FEM_HAIR),
              (wx-0.04,wy+1.88,2.00,0.74,0.09,0.18,FEM_HAIR)]             # hair crown
        person_male(B, 7.2, 13.4, 0, s=1.48)                         # still, watching her leave
        B.append((4.6,13.6,0,2.6,0.7,0.5,(104,82,60)))               # bench
        B.append((4.6,13.6,0.5,2.6,0.18,0.55,(92,72,52)))            # bench back
        lamp(B, 10.6, 14.2); flowers(B, 12.8, 13.8, 10, 51)
        foreground(B, seed=4)
        return B, None, 0.0
    if idx == 4:   # tum apni raah / main khaamoshi: diverging paths, two figures
        ground(B, top=(56,72,104))
        for i in range(12):
            t = i/11
            B.append((lerp(8.5,2.6,t), lerp(9.0,13.6,t), 0.02, 0.66,0.66,0.14, shade((150,170,210),0.5+0.5*t)))
            B.append((lerp(8.5,14.4,t), lerp(9.0,4.2,t), 0.02, 0.66,0.66,0.14, shade((255,196,110),0.5+0.5*t)))
        ax, ay = lerp(8.5,3.4,p), lerp(9.2,13.2,p)
        bx, by = lerp(8.5,13.6,p), lerp(9.2,4.8,p)
        person_male(B, ax, ay, abs(math.sin(tt*4.6))*0.06, walk=tt*4.6, s=1.58)       # he: blue, short hair
        person_female(B, bx, by, abs(math.sin(tt*4.6+2))*0.06, walk=tt*4.6+2, s=1.58) # she: long hair, skirt
        B.append((7.9,8.4,0,0.18,0.18,2.4,(74,78,92)))               # fork signpost
        B.append((7.45,8.4,2.15,1.1,0.12,0.42,(214,170,110)))
        for tx,ty in [(2.6,5.2),(14.6,12.6),(5.2,14.6)]: tree(B,tx,ty,0)
        lamp(B, 4.6, 11.8); lamp(B, 12.2, 6.4)
        flowers(B, 6.2, 13.8, 12, 61); flowers(B, 13.8, 8.2, 12, 62)
        foreground(B, seed=5)
        return B, (270,96,40), 0.0
    # idx 5: rooftop, lone figure, big moon, rain easing into stars
    ground(B, top=(62,68,98))
    for i,(bx,by,bw,bd,bh) in enumerate([(0.5,0.5,3,3,3.4),(4.2,0.2,2.6,2.6,4.6),(11.5,0.4,3,3,3.8),
                                          (14.6,3.4,2.4,2.4,2.8),(0.4,12.8,2.8,2.8,2.2),(13.8,13.2,2.8,2.8,1.8)]):
        house(B, bx, by, 0, bw, bd, bh, shade((72,80,108),0.85+0.08*i), (48,54,80))
    B.append((5.2,5.2,0,6.6,6.6,1.5,(88,92,118)))                    # rooftop block
    B.append((5.0,5.0,1.5,7.0,7.0,0.35,(104,108,134)))
    for i in range(7):                                               # parapet cubes
        B.append((5.0+i*1.0,11.75,1.85,0.9,0.25,0.55,(96,100,126)))
        B.append((11.75,5.0+i*1.0,1.85,0.25,0.9,0.55,(88,92,118)))
    B.append((9.6,6.2,1.85,1.1,1.1,1.3,(120,96,78)))                 # water tank
    B.append((9.45,6.05,3.15,1.4,1.4,0.3,(96,74,60)))
    person_male(B, 7.6, 9.8, 1.85, sit=True, s=1.45)                 # sitting, facing moon
    B.append((9.0,10.3,1.85,0.95,0.8,0.28,(172,52,82)))              # empty rose cushion beside him
    B.append((8.55,11.15,1.85,0.24,0.24,0.3,(240,240,246)))          # two cups, one untouched
    B.append((9.15,11.15,1.85,0.24,0.24,0.3,(240,240,246)))
    flowers(B, 6.0, 11.0, 8, 71, z=1.85)                             # rooftop planters
    foreground(B, seed=6)
    B.append((6.3,10.6,1.85,0.16,0.16,1.5,(80,84,98)))
    B.append((6.08,10.38,3.35,0.6,0.6,0.6,(255,214,120)))            # rooftop lamp
    return B, (368,128,54), max(0.0, 0.85-p*1.1)

def _load_font(size=66):
    for cand in ("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                 "/System/Library/Fonts/Supplemental/Arial Bold.ttf"):
        try:
            return ImageFont.truetype(cand, size)
        except OSError:
            continue
    return ImageFont.load_default()
font = _load_font()

def frame_at(tt):
    idx = 0
    for i, s in enumerate(STARTS):
        if tt >= s-0.35: idx = i
    seg0 = STARTS[idx]-0.35
    seg1 = (STARTS[idx+1]-0.35) if idx < 5 else TOTAL
    p = min(1.0, max(0.0, (tt-seg0)/(seg1-seg0)))
    def render(i, pp):
        im = get_sky(i); d = ImageDraw.Draw(im, "RGBA")
        for sx, sy, r, ph in STARS:
            a = int(120+110*math.sin(tt*1.7+ph))
            d.ellipse([sx-r,sy-r,sx+r,sy+r], fill=(255,255,240,max(30,a)))
        boxes, mn, rain = scene(i, pp, tt)
        rng = random.Random(100+i); skyline = []
        for k in range(9):  # distant voxel skyline along far edges
            for (bx,by) in [(k*2.0-1.0,-3.6),(-3.6,k*2.0-1.0)]:
                hh = rng.uniform(1.4,3.4)
                skyline.append((bx,by,-0.5,1.8,1.8,hh,shade((40,52,86),rng.uniform(0.8,1.2))))
                for _ in range(3):
                    skyline.append((bx+rng.uniform(0.2,1.2),by+1.78,rng.uniform(0.3,hh-0.4),0.3,0.05,0.36,(255,205,120)))
        s = lerp(30.5, 33.0, pp)                       # slow push-in
        cam = Cam(s, SW/2 + math.sin(tt*0.22+i)*7, 296 - pp*14)   # v2: lower origin, scene fills lower frame
        draw_boxes(d, cam, skyline)
        if mn: moon(d, mn[0], mn[1], mn[2], tt)
        # scattered ground detail: stones / tufts / glow dots
        rng2 = random.Random(50+i); det = []
        for _ in range(46):
            gx, gy = rng2.uniform(0.3,15.8), rng2.uniform(0.3,15.8)
            det.append((gx,gy,0.0,0.22,0.22,rng2.uniform(0.1,0.34),
                        rng2.choice([(96,140,110),(120,128,150),(255,205,130),(84,104,140)])))
        draw_boxes(d, cam, boxes+det)
        if rain > 0:
            for rx, ry, sp in RAIN[:int(len(RAIN)*rain)]:
                yy = (ry + tt*sp) % SH; xx = (rx + yy*0.16) % SW
                d.line([xx,yy,xx-4,yy+15], fill=(180,205,240,110), width=2)
        return im
    im = render(idx, p)
    if idx > 0 and tt-seg0 < 0.55:                     # crossfade between worlds
        im = Image.blend(render(idx-1, 1.0), im, (tt-seg0)/0.55)
    big = im.resize((W,H), Image.NEAREST)
    d = ImageDraw.Draw(big, "RGBA")
    # caption: 2 words, yellow, lower-middle, pop-in scale via alpha+offset
    if STARTS[idx] <= tt <= STARTS[idx]+DURS[idx]+0.3:
        chunks = CHUNKS[idx]
        ci = min(len(chunks)-1, int((tt-STARTS[idx])/DURS[idx]*len(chunks)))
        local = (tt-STARTS[idx]) - ci*DURS[idx]/len(chunks)
        pop = min(1.0, local/0.14)
        txt = chunks[ci]
        bb = d.textbbox((0,0), txt, font=font); tw = bb[2]-bb[0]
        x = (W-tw)//2; y = int(H*0.67) + int((1-pop)*16)
        a = int(255*pop)
        d.rounded_rectangle([x-26,y-12,x+tw+26,y+92], radius=26, fill=(8,10,24,int(a*0.42)))
        d.text((x,y), txt, font=font, fill=(255,213,0,a), stroke_width=5, stroke_fill=(20,14,0,a))
    # soft vignette
    return big

def piano_wav(total):
    sr = 48000; n = int(total*sr); buf = [0.0]*n
    chords = [[220,261.63,329.63],[174.61,220,261.63],[261.63,329.63,392],[164.81,246.94,329.63]]
    for bar in range(int(total//4)+1):
        for j, f in enumerate(chords[bar % 4]*2):
            st = int((bar*4+j*0.5)*sr)
            for i in range(int(2.2*sr)):
                if st+i >= n: break
                t = i/sr; env = math.exp(-2.2*t)
                buf[st+i] += 0.05*env*(math.sin(2*math.pi*f*t)+0.35*math.sin(4*math.pi*f*t))
    path = OUT/"piano-bed.wav"
    with wave.open(str(path),'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(b''.join(struct.pack('<h', max(-32767,min(32767,int(x*32767)))) for x in buf))
    return path

if __name__ == "__main__":
    if "--stills" in sys.argv:   # 6-scene preview montage for QC before full render
        tiles = []
        for i in range(6):
            tiles.append(frame_at(STARTS[i]+DURS[i]*0.55).resize((360,640)))
        sheet = Image.new("RGB",(360*6,640))
        for i,t in enumerate(tiles): sheet.paste(t,(i*360,0))
        sheet.save(OUT/"stills-preview.png"); print("stills ok"); raise SystemExit
    import argparse
    ap = argparse.ArgumentParser(description="Render the voxel lyric video")
    ap.add_argument("--audio", default=str(AUDIO), help="voice track (wav/mp3)")
    ap.add_argument("--output", default=str(OUT/"voxel-lyric.mp4"))
    args = ap.parse_args()
    if not Path(args.audio).exists():
        raise SystemExit(f"audio not found: {args.audio} (pass --audio your-voice.wav)")
    out = Path(args.output)
    piano = piano_wav(TOTAL)
    filt = ("[1:a]aresample=48000,adelay=600|600[voice];[2:a]volume=0.42[piano];"
            "[voice][piano]amix=inputs=2:normalize=0,loudnorm=I=-15:TP=-1.5,aresample=48000[aout]")
    cmd = ["ffmpeg","-y","-v","error","-f","rawvideo","-pix_fmt","rgb24","-s",f"{W}x{H}",
           "-r",str(FPS),"-i","-","-i",str(args.audio),"-i",str(piano),
           "-filter_complex",filt,"-map","0:v","-map","[aout]","-t",str(TOTAL),
           "-c:v","libx264","-preset","medium","-crf","19","-pix_fmt","yuv420p",
           "-c:a","aac","-b:a","160k","-movflags","+faststart",str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    n = int(TOTAL*FPS)
    for fi in range(n):
        proc.stdin.write(frame_at(fi/FPS).tobytes())
        if fi % 120 == 0: print(f"frame {fi}/{n}", flush=True)
    proc.stdin.close(); proc.wait()
    print("wrote", out, out.stat().st_size)
    frame_at(STARTS[4]+2.0).save(OUT/"cover.jpg", quality=90)  # walk-away cover: both characters
    subprocess.run(["ffmpeg","-y","-v","error","-i",str(out),
                    "-vf","fps=1/5,scale=270:480,tile=6x1","-frames:v","1",
                    str(OUT/"contact-sheet.png")], check=True)
