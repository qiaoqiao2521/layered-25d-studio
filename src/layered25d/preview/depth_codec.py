"""Depth normalization (grayscale + false-color rainbow decoding) and tangent normal synthesis."""

from __future__ import annotations

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter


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
        raw = gaussian_filter(raw.astype(np.float32), sigma=smooth_sigma)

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
    """Synthesize an OpenGL tangent-space normal map (R=+X, G=+Y up, B=+Z out) from grayscale depth."""
    h = np.asarray(depth_gray.convert("L"), dtype=np.float32) / 255.0
    if smooth_sigma > 0:
        h = gaussian_filter(h, sigma=smooth_sigma)
    # Scharr-like gradient along X (right) and Y (down).
    dy, dx = np.gradient(h)
    nx = -dx * strength
    ny = dy * strength  # +Y is up in OpenGL tangent space
    nz = np.ones_like(h, dtype=np.float32)
    length = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-8
    nx /= length
    ny /= length
    nz /= length
    rgb = np.stack([(nx * 0.5 + 0.5), (ny * 0.5 + 0.5), (nz * 0.5 + 0.5)], axis=-1)
    return Image.fromarray(np.uint8(np.clip(np.rint(rgb * 255.0), 0, 255)), "RGB")
