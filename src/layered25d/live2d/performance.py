"""Dimensionless performance controls shared by a packed rig and its authoring tests.

All spatial signals are in the registered art's pixel frame, not display pixels.
"""
from __future__ import annotations

import numpy as np

MOUTH_STATES = ("closed", "a", "e", "i", "o", "u", "smirk")


def smooth(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def blink_amount(t, peaks):
    """One binocular actuator: quicker downstroke, short contact, slower release."""
    a = 0.0
    for center in peaks:
        dt = t - center
        a = max(a, float(smooth((dt + .102) / .087) if dt < -.015
                         else 1.0 - smooth((dt - .019) / .148)))
    return a


def coarticulate(poses, fps):
    """A compact articulatory window overlaps neighbouring phonemes, not hard-cut cards."""
    raw = np.zeros((len(poses), len(MOUTH_STATES)))
    jaw = np.asarray([p["mouth_open"] for p in poses])
    for i,p in enumerate(poses):
        raw[i, MOUTH_STATES.index(p["mouth"]) if p["mouth"] in MOUTH_STATES else 0] = 1.
    radius = max(1, round(fps * .060))
    kernel = np.asarray([1 + radius - abs(i) for i in range(-radius,radius+1)], dtype=float)
    kernel /= kernel.sum()
    def spread(vec):
        return np.convolve(np.pad(vec,(radius,radius),mode="edge"),kernel,mode="valid")
    mats = np.stack([spread(col) for col in raw.T],axis=1)
    jaw = spread(jaw)
    for i,(p,ws,j) in enumerate(zip(poses,mats,jaw)):
        if i == 0:
            ws = np.eye(1,len(MOUTH_STATES))[0]
            j = 0.
        p["mouth_mix"] = dict(zip(MOUTH_STATES,map(float,ws)))
        p["jaw"] = float(j)


def eye_profile(sclera_rgba, aperture_box, shut_rgba, shut_box):
    """Register the actual per-column eye aperture and the ink of the closed lash.

    Empty side columns extend the nearest valid lid curve, never a generic ellipse.
    """
    x0,y0,x1,y1 = aperture_box
    a = np.asarray(sclera_rgba)[...,-1]
    if a.max()==a.min():  # also accepts a monochrome aperture PNG without an alpha channel
        a = np.asarray(sclera_rgba)[...,0]
    top, bot = np.full((2,a.shape[1]),np.nan)
    for x in range(a.shape[1]):
        hits=np.flatnonzero(a[:,x] > a.max()*.13)
        if hits.size: top[x],bot[x]=y0+hits[0],y0+hits[-1]+1
    def filled(v,default):
        ix=np.flatnonzero(np.isfinite(v))
        return np.interp(np.arange(len(v)),ix,v[ix]) if ix.size else np.full(len(v),default)
    top,bot=filled(top,y0),filled(bot,y1)
    sx,sy,_,_=shut_box
    arr=np.asarray(shut_rgba,dtype=float)
    dark=(1-arr[...,:3].mean(axis=2).clip(0,1))**3*arr[...,-1]**2
    trace=np.full(dark.shape[1],np.nan)
    for x,col in enumerate(dark.T):
        hits=np.flatnonzero(col > max(.055, col.max()*.40))
        if hits.size: trace[x]=sy+np.average(hits,weights=col[hits])
    trace=filled(trace,(y0+y1)*.5)
    seal=np.interp(np.arange(len(top))+x0-sx,np.arange(len(trace)),trace)
    # The closure crease sometimes lies just outside the open ink silhouette.
    # Keep the same true crease for lid motion, but bound the shader's aperture denominator.
    return x0,top,bot,seal


def eye_lines(profile, x):
    x0,a,b,c=profile
    return tuple(float(np.interp(x-x0,np.arange(len(v)),v)) for v in (a,b,c))


def eyelid_pose_maps(profile, box, amount, upper_rgba, *, outer_right=False):
    """Return fitted aperture coverage and a quiet antialiased ink contour.

    Follow photographed/illustrated source alpha, not a generic ellipse or a
    compressed copy of the wide-open spikes. Coordinates are the cropped PNG's
    registered source pixels. The aperture and ink use the same two boundaries.
    """
    x0, y0, x1, y1 = box
    px, top, bottom, contact = profile
    x = np.arange(x0, x1, dtype=np.float32) + .5
    y = (np.arange(y0, y1, dtype=np.float32) + .5)[:, None]
    u = (x - px) / max(1, len(top))
    window = np.array([1., 2., 3., 4., 3., 2., 1.]) / 16.

    def trace(v):
        v = np.convolve(np.pad(v, (3, 3), mode="edge"), window, mode="valid")
        return np.interp(x - px - .5, np.arange(len(v)), v)

    top, bottom, contact = map(trace, (top, bottom, contact))
    # The top lid does most of the travelling; lower lid joins it at the
    # registered closed crease rather than widening and revealing old ink.
    upper = top + (contact - top) * amount
    lower = bottom + (contact - bottom) * (.40 * amount + .60 * amount**2)
    band = np.maximum(lower - upper, 0)
    aperture = np.clip(y - upper + .35, 0, 1) * np.clip(lower - y + .35, 0, 1)
    aperture *= 1 - smooth((amount - .77) / .12)
    taper = smooth(u / .085) * smooth((1-u) / .07)
    thick = max(1.35, len(profile[1])*.018) * (.65 + .35*taper)
    # Retain one fine sweep at the outer canthus, without carrying the
    # original wide-open spikes through the descending lid.
    dist_out = (1-u) if outer_right else u
    accent = np.exp(-((dist_out-.095)/.064)**2)
    outer_taper = (1-smooth((amount-.73)/.22))*accent
    lash = np.clip(thick + .42 + outer_taper*.38 -
                   abs(y - upper + outer_taper*max(1.1,len(profile[1])*.018)), 0, 1) * taper
    # Tighter than a second black line: only a light under-lid touch.
    lash_low = np.clip(thick*.34 + .45 - abs(y - lower), 0, 1) * taper * .48 * smooth(band/6)
    ink_alpha = np.maximum(lash, lash_low)
    src = np.asarray(upper_rgba)
    strong = (src[..., 3] > .65) & (src[..., :3].mean(axis=-1) < .24)
    tone = np.median(src[..., :3][strong], axis=0) if strong.any() else np.array([.18, .075, .10])
    ink = np.empty((*ink_alpha.shape, 4), dtype=np.float32)
    ink[..., :3] = tone
    ink[..., 3] = ink_alpha
    return aperture.astype(np.float32), ink
