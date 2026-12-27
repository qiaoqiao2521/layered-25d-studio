"""Depth normalization (grayscale + false-color rainbow decoding) and tangent normal synthesis."""

from __future__ import annotations

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, maximum_filter, minimum_filter, uniform_filter


def _rgb_to_hsv_np(rgb_u8: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    rgb = rgb_u8.astype(np.float32) / 255.0
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    cmax = np.maximum(np.maximum(r, g), b)
    cmin = np.minimum(np.minimum(r, g), b)
    delta = cmax - cmin

    sat = np.divide(delta, cmax, out=np.zeros_like(delta), where=cmax > 1e-6)
    hue = np.zeros_like(delta)
    mask = delta > 1e-6
    rm = mask & (cmax == r)
    gm = mask & (cmax == g) & (~rm)
    bm = mask & (~rm) & (~gm)
    hue[rm] = ((g[rm] - b[rm]) / delta[rm]) % 6.0
    hue[gm] = ((b[gm] - r[gm]) / delta[gm]) + 2.0
    hue[bm] = ((r[bm] - g[bm]) / delta[bm]) + 4.0
    hue = (hue / 6.0) % 1.0
    return hue, sat, cmax


def is_rainbow_depth(image: Image.Image) -> bool:
    """Detect whether an RGB depth image uses a false-color rainbow spectrum (e.g. Turbo/Jet)."""
    rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
    hue, sat, val = _rgb_to_hsv_np(rgb)
    vivid = (sat > 0.35) & (val > 0.18)
    vivid_ratio = float(vivid.mean())
    if vivid_ratio < 0.25:
        return False
    hues = hue[vivid]
    p05, p95 = np.quantile(hues, [0.05, 0.95])
    return float(p95 - p05) > 0.28


def normalize_depth_map(
    image: Image.Image,
    *,
    invert: bool = False,
    smooth_sigma: float = 0.75,
) -> tuple[Image.Image, dict[str, object]]:
    """Convert grayscale or false-color rainbow depth to a clean monotonic 8-bit height map."""
    rainbow = is_rainbow_depth(image)
    if rainbow:
        rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
        hue, sat, val = _rgb_to_hsv_np(rgb)
        # Standard rainbow/turbo depth runs red (near, hue ~0) -> green -> blue (far, hue ~0.72).
        # Wrap hues near 1.0 (magenta-red) back to 0 so near values stay continuous.
        unwrapped = np.where(hue > 0.86, hue - 1.0, hue)
        unwrapped = np.clip(unwrapped, -0.05, 0.76)
        raw = 1.0 - (unwrapped + 0.05) / 0.81
        # Blend low-saturation pixels using luminance fallback.
        raw = np.where(sat < 0.12, val, raw)
    else:
        raw = np.asarray(image.convert("L"), dtype=np.float32) / 255.0

    if smooth_sigma > 0:
        # Average quantisation noise without turning a depth step into a fake bevel.
        mean = gaussian_filter(raw, sigma=smooth_sigma, mode="nearest")
        var = np.maximum(0.0, gaussian_filter(raw*raw, smooth_sigma, mode="nearest") - mean*mean)
        raw = raw + (mean - raw) / (1.0 + var / (3.0/255.0)**2)

    lo, hi = float(np.quantile(raw, 0.005)), float(np.quantile(raw, 0.995))
    if hi - lo > 1e-5:
        norm = np.clip((raw - lo) / (hi - lo), 0.0, 1.0)
    else:
        norm = np.clip(raw, 0.0, 1.0)

    if invert:
        norm = 1.0 - norm

    out = Image.fromarray(np.uint8(np.clip(np.rint(norm * 255.0), 0, 255)), "L")
    return out, {
        "detected_rainbow": rainbow,
        "inverted": invert,
        "smooth_sigma": smooth_sigma,
        "range_quantiles": [round(lo, 5), round(hi, 5)],
    }


def derive_normal_from_depth(
    depth_gray: Image.Image,
    *,
    strength: float = 3.2,
    smooth_sigma: float = 0.8,
) -> Image.Image:
    """Derive surface normals at three screen-relative scales, not from albedo.

    Measure the slope over areas, not pairs of adjacent quantised pixels. The
    short image dimension is our depth unit so changing input resolution does
    not flatten relief. Saturate steep slopes: a depth discontinuity is not a
    front-facing cliff for lighting purposes. Positive tangent Y points up.
    """
    h = np.asarray(depth_gray.convert("L"), dtype=np.float32) / 255.0
    short = min(h.shape)
    dx, dy = np.zeros_like(h), np.zeros_like(h)
    for factor, weight in ((1, 0.10), (3, 0.32), (7, 0.58)):
        r = max(1, int(np.floor(short / 512 * max(0.0, smooth_sigma) / 0.8 * factor + .5)))
        def box(a):
            return uniform_filter(a, size=2*r+1, mode="nearest")
        # Inside one surface, suppress depth coding noise. Across a true step
        # keep the local depth; do not manufacture a rounded lighting halo.
        mean = box(h)
        var = np.maximum(0.0, box(h*h) - mean*mean)
        a = var / (var + (3/255)**2)
        sm = box(a)*h + box((1-a)*mean) if smooth_sigma > 0 else h
        for axis, total, sign in ((1, dx, -1), (0, dy, 1)):
            indices = np.arange(h.shape[axis])
            left = sm - np.take(sm, np.maximum(0, indices-r), axis=axis)
            right = np.take(sm, np.minimum(h.shape[axis]-1, indices+r), axis=axis) - sm
            # One-sided estimates on a discontinuity. If neither side is on
            # the same surface (e.g. a 1px strand), don't invent its normal.
            wl = 1.0/(1.0 + (np.abs(left)/0.05)**4)
            wr = 1.0/(1.0 + (np.abs(right)/0.05)**4)
            g = (left*wl + right*wr) / np.maximum(0.20, wl+wr)
            total += sign * weight/r * g
    # Fractional cutout coverage is neither a sloping foreground nor a
    # sloping background. Detect an unresolved local depth step independently
    # of the derivative filter, then fade to a neutral normal at its rim.
    # This does not change the depth, opacity or position of fine strands.
    edge_r = max(1, int(np.floor(short / 384 + .5)))
    footprint = 2 * edge_r + 1
    local_span = (maximum_filter(h, size=footprint, mode="nearest")
                  - minimum_filter(h, size=footprint, mode="nearest"))
    step = np.clip((local_span - 0.055) / (0.22 - 0.055), 0, 1)
    trust = 1.0 - step*step*(3.0 - 2.0*step)
    gain = short * strength / 12.0
    dx *= gain
    dy *= gain
    slope = np.hypot(dx, dy)
    limit = 1.8
    k = np.tanh(slope / limit) * limit / np.maximum(slope, 1e-12)
    nx, ny = trust*dx*k, trust*dy*k
    length = np.sqrt(1.0 + nx*nx + ny*ny)
    v = np.stack((nx, ny, np.ones_like(h)), axis=-1) / length[..., None]
    return Image.fromarray(np.rint((v * 0.5 + 0.5) * 255).astype(np.uint8), "RGB")
