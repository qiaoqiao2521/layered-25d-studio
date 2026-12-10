"""Generate registered engraving height, surface finish and a photographable bezel.

The tooling is cut in millimetre-like fractions of the short edge: a rolled outer
rail, a recessed window seat, and engine-turned rose/chevron fields, not a
wireframe outline. Height drives both the offline relief preview and Cycles.
"""
from __future__ import annotations

import numpy as np
from PIL import Image
from scipy.ndimage import distance_transform_edt, gaussian_filter


def emboss(plate, outline, aperture, custom=None, reverse=False, seed=1):
    w, h = plate.size
    y, x = np.mgrid[:h, :w].astype("f4")
    x = (x + .5) / w
    y = (y + .5) / h
    solid = np.asarray(outline) > 127
    hole = np.asarray(aperture) > 127
    # Explicit padding gives a true outside at the top/bottom image boundaries.
    dist = lambda m: distance_transform_edt(np.pad(m, 1))[1:-1, 1:-1].astype("f4") / w
    outer = dist(solid)
    inside = dist(~hole)
    def roll(d, center, width):
        return np.exp(-((d-center)/width)**2)
    shoulder = roll(outer,.011,.006) + .55*roll(outer,.022,.002)
    seat = roll(inside,.010,.007) + .42*roll(inside,.021,.0025)
    dx, dy = x-.5, (y-.443)*h/w
    r = np.hypot(dx,dy)
    az = np.arctan2(dy,dx)
    if reverse:
        # A raised multi-petal medallion. Its revolved cuts and alternating
        # ridges catch different highlights rather than printing flat circles.
        petal = r + .031*np.cos(8*az+.8*np.sin(r*22)) + .013*np.cos(16*az-r*8)
        bed = np.exp(-((r-.208)/.124)**4)
        relief = .11+.37*shoulder+.2*bed
        relief += bed*(.17*np.cos(165*petal)+.115*np.cos(88*r-8*az))
        relief += .38*roll(r,.354,.008) + .35*roll(r,.346,.0018)
        plated = bed * (.5+.5*np.cos(165*petal))
    else:
        side = np.minimum(x,1-x)
        inset = np.clip(inside/.008,0,1)
        twist = 142*side + 2.8*np.sin(y*29) + np.sin(y*91+side*9)
        engr = .5+.5*np.sin(twist*2 + 2*np.sin(75*y-twist))
        field = np.exp(-((side-.040)/.017)**4)*inset
        relief = .13+.38*shoulder+.47*seat+.11*field*engr
        plated = np.clip(.82*shoulder+seat+field*engr*.55,0,1)
    grain = np.random.default_rng(seed).normal(0,1,(h,w)).astype("f4")
    brush = gaussian_filter(grain,(.23,4.2)); brush /= max(.01,float(brush.std()))
    if custom is not None:
        relief = np.asarray(custom.convert("L"),dtype="f4")/255
        plated = relief
    gy,gx=np.gradient(relief)
    # Raking studio key from the upper left; alternate polished ridge and
    # deep jewel-tone trough. Keep typography untouched outside the tool paths.
    light=np.clip((-gx*.62-gy*.78)*w*.11,-1,1)
    warmth=np.array([1.,.78,.62],dtype="f4")
    pix=np.asarray(plate.convert("RGBA")).copy()
    c=pix[:,:,:3].astype("f4")
    finish=np.clip((relief-.10)*.94+plated*.48,0,1)
    sheen=np.maximum(0,light)*113+np.minimum(0,light)*52
    diff=finish*(27+13*np.cos(6*x+4*y)) + sheen + brush*(.88+finish*2)
    c+=diff[:,:,None]*warmth
    pix[:,:,:3]=np.uint8(np.clip(c,0,255))
    rough=np.clip(.57-.34*finish+.021*brush,.12,.77)
    return (Image.fromarray(pix), Image.fromarray(np.uint8(np.clip(relief,0,1)*255)),
            Image.fromarray(np.uint8(rough*255)))
