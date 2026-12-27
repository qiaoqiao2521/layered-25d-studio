"""Registered shading and manufacturing height for a dark, machined card bezel."""
from __future__ import annotations

import numpy as np
from PIL import Image
from scipy.ndimage import distance_transform_edt, gaussian_filter


def emboss(plate, outline, aperture, custom=None, reverse=False, seed=1):
    w, h = plate.size
    y, x = np.mgrid[:h, :w].astype("f4")
    x, y = (x + .5) / w, (y + .5) / h
    solid = np.asarray(outline) > 127
    hole = np.asarray(aperture) > 127

    def dist(mask):
        return distance_transform_edt(np.pad(mask, 1))[1:-1, 1:-1].astype("f4") / w

    def rim(distance, center, width):
        return np.exp(-((distance-center)/width)**2)

    shell = dist(solid)
    chamfer = rim(shell, .010, .0048)
    hairline = rim(shell, .020, .0015)
    recess = rim(shell, .028, .0037)
    seat = 0.
    relief = .24 + .32 * chamfer + .12 * hairline - .14 * recess
    if not reverse:
        window = dist(~hole)
        seat = rim(window, .0065, .0023)
        relief += .26 * seat - .17 * rim(window, .012, .0048)
    else:
        # A single recessed device face, with one rolled bevel and no repeating
        # radial frequencies. The sparse engraved graphic is painted separately.
        radial = np.hypot((x-.5)*.96, (y-.443)*h/w)
        relief += -.077 * np.clip((.346-radial)/.013, 0, 1)
        relief += .080 * rim(radial, .346, .0030)
        seat = rim(radial, .346, .0020) * .34

    grain = np.random.default_rng(seed).normal(0,1,(h,w)).astype("f4")
    brush = gaussian_filter(grain,(.63,10.0))
    brush /= max(.01,float(brush.std()))
    finish = np.clip(chamfer + hairline *.54 + seat,0,1)
    if custom is not None:
        relief = np.asarray(custom.convert("L"),dtype="f4")/255
        finish = relief
    gy,gx=np.gradient(relief)
    raking=np.clip((-gx*.56-gy*.83)*w*.027,-1,1)
    pix=np.asarray(plate.convert("RGBA")).copy()
    c=pix[:,:,:3].astype("f4")
    sheen=finish*(17+8*(1-y)) + np.maximum(0,raking)*43 + np.minimum(0,raking)*31
    c+=(sheen + brush*(.62+.85*finish))[:,:,None]*np.array([.79,.91,1.],dtype="f4")
    pix[:,:,:3]=np.uint8(np.clip(c,0,255))
    rough=np.clip(.51-.29*finish+.021*brush,.16,.64)
    native_relief=relief if custom is not None else relief + .008*np.clip(brush,-2,2)
    return (Image.fromarray(pix), Image.fromarray(np.uint8(np.clip(native_relief,0,1)*255)),
            Image.fromarray(np.uint8(rough*255)))
