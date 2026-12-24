"""Generate an original geometric albedo + depth fixture, not a customer image."""
from pathlib import Path
import math
import numpy as np
from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent
W, H = 768, 576
S = 2
x, y = np.meshgrid(np.arange(W * S) / S, np.arange(H * S) / S)
rgb = np.zeros((H*S, W*S, 3), np.float32)
t = (y / H)[..., None]
rgb[:] = np.array([24, 30, 59]) * (1-t) + np.array([240, 161, 116]) * t
depth = np.full((H*S, W*S), 12.0, dtype=np.float32)

def mask(drawfn):
    im = Image.new('L', (W*S, H*S))
    drawfn(ImageDraw.Draw(im))
    return np.asarray(im, dtype=np.float32)/255

def poly(points):
    return mask(lambda d: d.polygon([(round(a*S), round(b*S)) for a,b in points], fill=255))

def oval(cx,cy,rx,ry):
    return mask(lambda d: d.ellipse(tuple(round(v*S) for v in (cx-rx,cy-ry,cx+rx,cy+ry)),fill=255))

def layer(m, a, b, z):
    global rgb, depth
    fade = np.clip(y/H,0,1)[...,None]
    color = np.array(a)*(1-fade)+np.array(b)*fade
    rgb = rgb*(1-m[...,None]) + color*m[...,None]
    depth = depth*(1-m) + np.broadcast_to(z, depth.shape)*m

# Bright orb against the blue hour sky and tiny stars on the distant plane.
layer(oval(530,166,91,91), (255,235,170),(250,160,108),
      34+10*np.sqrt(np.clip(1-((x-530)/91)**2-((y-166)/91)**2,0,1)))
for px,py,r in [(30,39,1.2),(84,98,1.3),(196,65,1.2),(307,27,1.8),(399,85,1.0),(641,62,1.6),(722,116,1.1),(124,179,1.0)]:
    layer(oval(px,py,r,r),(235,234,208),(218,201,178),14)
# Stacked silhouettes form visibly distinct parallax planes.
layer(poly([(0,325),(100,216),(166,248),(228,169),(347,283),(415,239),(500,348),(768,235),(768,576),(0,576)]),(95,95,134),(77,89,117),62)
layer(poly([(0,355),(90,307),(138,354),(222,268),(290,296),(342,361),(437,310),(517,361),(627,285),(768,350),(768,576),(0,576)]),(49,69,105),(47,78,100),99)
layer(poly([(0,412),(106,365),(196,405),(330,345),(422,398),(559,373),(668,336),(768,425),(768,576),(0,576)]),(38,78,91),(33,98,106),135)
# Mesa and receding causeway in warm contrast.
layer(poly([(0,495),(160,442),(277,469),(376,424),(450,424),(590,460),(768,428),(768,576),(0,576)]),(39,80,85),(23,49,60),165)
layer(poly([(376,423),(437,423),(610,576),(165,576)]),(239,154,94),(159,76,61),175+(y-423)*.40)
layer(poly([(383,434),(432,434),(555,576),(239,576)]),(92,99,98),(120,88,89),178+(y-423)*.38)
for i in range(9):
    t=(i/9)**1.6
    yy=439+135*t
    dx=24+133*t
    layer(poly([(408-dx,yy),(408+dx,yy),(409+dx,yy+2+3*t),(407-dx,yy+2+3*t)]),(183,128,101),(159,105,89),179+(y-423)*.38)
# The gate is a stylized relief arch, assembled from a circular cap + side columns.
outer=np.maximum(oval(405,304,115,115),poly([(290,304),(520,304),(520,433),(290,433)]))
inner=np.maximum(oval(405,305,69,74),poly([(336,305),(474,305),(474,433),(336,433)]))
arch=np.clip(outer-inner,0,1)
layer(arch,(254,203,138),(198,109,76),202+15*np.clip((x-290)/230,0,1))
# Light ochre face on the far-right side, dark bevel around the opening.
bevel=np.clip(np.maximum(oval(405,305,78,83),poly([(327,305),(483,305),(483,433),(327,433)]))-inner,0,1)
layer(bevel,(139,100,92),(82,80,85),201)
layer(poly([(291,307),(306,297),(306,432),(292,432)]),(252,215,145),(231,144,94),215)
layer(poly([(505,302),(519,311),(519,433),(505,433)]),(231,157,105),(155,82,68),215)
# Large foreground plants with curved-looking fan shapes; no image assets used.
for cx,cy,base in [(16,510,0),(726,521,1),(75,558,0)]:
    for angle in [-1.1,-.75,-.4,-.05,.3,.65,1.0]:
        length=95+25*math.cos(angle)
        ex=cx+math.sin(angle)*length
        ey=cy-math.cos(angle)*length
        midx=(cx+ex)/2
        midy=(cy+ey)/2
        layer(poly([(cx,cy),(midx-8,midy),(ex,ey),(midx+8,midy)]),
              (45,89,94),(19,48,55),245)
Image.fromarray(np.uint8(np.clip(rgb,0,255))).resize((W,H),Image.Resampling.LANCZOS).save(OUT/'albedo.png')
Image.fromarray(np.uint8(np.clip(depth,0,255))).resize((W,H),Image.Resampling.LANCZOS).save(OUT/'depth.png')
