"""Procedural collector-card artwork generator parameterized by FlowCardSpec."""

from __future__ import annotations

import math
from pathlib import Path
import random
from typing import Any

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFont

from ..core.manifest import clean_transparent_rgb, sha256_file, write_json
from ..core.runtime import detect_runtime
from .spec import FlowCardSpec
from .metalwork import emboss


def _rgb(hex_color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    h = hex_color.strip().lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(alpha))


def _smoothstep(t: np.ndarray) -> np.ndarray:
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _rgba_img(rgb_arr: np.ndarray, alpha_arr: np.ndarray) -> Image.Image:
    c = np.asarray(rgb_arr, dtype=np.float32)
    if c.ndim < 2:
        c = np.broadcast_to(c, (*alpha_arr.shape, 3))
    out = np.concatenate((c, alpha_arr[..., None]), axis=2)
    return Image.fromarray(np.uint8(np.clip(np.rint(out), 0, 255)), "RGBA")


def _curve(p0: tuple[float, float], p1: tuple[float, float], p2: tuple[float, float], p3: tuple[float, float], n: int = 90) -> list[tuple[float, float]]:
    t = np.linspace(0.0, 1.0, n)[:, None]
    pts = (
        (1 - t) ** 3 * np.array(p0)
        + 3 * (1 - t) ** 2 * t * np.array(p1)
        + 3 * (1 - t) * t ** 2 * np.array(p2)
        + t ** 3 * np.array(p3)
    )
    return [tuple(p) for p in pts]


class _HiResPainter:
    def __init__(self, width: int, height: int, supersample: int = 2) -> None:
        self.w = width
        self.h = height
        self.s = supersample
        self.im = Image.new("RGBA", (width * supersample, height * supersample))
        self.d = ImageDraw.Draw(self.im, "RGBA")
        rt = detect_runtime()
        self._fonts = {
            "ser": rt.font_serif or rt.font_cjk_serif,
            "mon": rt.font_mono or rt.font_serif,
            "cn": rt.font_cjk_serif or rt.font_cjk_sans or rt.font_serif,
        }

    def _font(self, size: float, kind: str = "ser") -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        fp = self._fonts.get(kind)
        if not fp or not Path(fp).is_file():
            return ImageFont.load_default()
        idx = 2 if fp.endswith(".ttc") else 0
        try:
            return ImageFont.truetype(fp, int(size * self.s), index=idx)
        except OSError:
            return ImageFont.truetype(fp, int(size * self.s), index=0)

    def _sc(self, p: tuple[float, float]) -> tuple[float, float]:
        return (float(p[0]) * self.s, float(p[1]) * self.s)

    def line(self, pts: list[tuple[float, float]], fill: tuple[int, int, int, int], width: float = 1.0) -> None:
        self.d.line([self._sc(p) for p in pts], fill=fill, width=max(1, round(width * self.s)), joint="curve")

    def poly(
        self,
        pts: list[tuple[float, float]],
        fill: tuple[int, int, int, int] | None = None,
        outline: tuple[int, int, int, int] | None = None,
        width: float = 1.0,
    ) -> None:
        p = [self._sc(z) for z in pts]
        if fill:
            self.d.polygon(p, fill=fill)
        if outline:
            self.d.line(p + [p[0]], fill=outline, width=max(1, round(width * self.s)), joint="curve")

    def ellipse(self, bb: tuple[float, float, float, float], outline=None, fill=None, width: float = 1.0) -> None:
        self.d.ellipse(
            (bb[0] * self.s, bb[1] * self.s, bb[2] * self.s, bb[3] * self.s),
            fill=fill,
            outline=outline,
            width=max(1, round(width * self.s)),
        )

    def arc(self, bb: tuple[float, float, float, float], a: float, b: float, fill, width: float = 1.0) -> None:
        self.d.arc(
            (bb[0] * self.s, bb[1] * self.s, bb[2] * self.s, bb[3] * self.s),
            a,
            b,
            fill=fill,
            width=max(1, round(width * self.s)),
        )

    def text(
        self,
        xy: tuple[float, float],
        string: str,
        size: float,
        col: tuple[int, int, int, int],
        face: str = "ser",
        tracking: float = 0.0,
        anchor: str = "lt",
    ) -> None:
        ft = self._font(size, face)
        if not tracking:
            self.d.text(self._sc(xy), string, font=ft, fill=col, anchor=anchor)
            return
        x, y = xy
        ln = sum(ft.getlength(v) / self.s for v in string) + tracking * max(0, len(string) - 1)
        if anchor[0] == "r":
            x -= ln
        elif anchor[0] == "m":
            x -= ln * 0.5
        for ch in string:
            self.d.text(self._sc((x, y)), ch, font=ft, fill=col, anchor="l" + anchor[1])
            x += ft.getlength(ch) / self.s + tracking

    def star(self, x: float, y: float, rx: float, ry: float, fill) -> None:
        self.poly(
            [
                (x, y - ry), (x + rx * 0.18, y - ry * 0.19),
                (x + rx, y), (x + rx * 0.18, y + ry * 0.19),
                (x, y + ry), (x - rx * 0.18, y + ry * 0.19),
                (x - rx, y), (x - rx * 0.18, y - ry * 0.19),
            ],
            fill=fill,
        )

    def diamond(self, x: float, y: float, rx: float, ry: float, fill=None, outline=None, width: float = 1.0) -> None:
        self.poly([(x, y - ry), (x + rx, y), (x, y + ry), (x - rx, y)], fill=fill, outline=outline, width=width)

    def done(self) -> Image.Image:
        return self.im.resize((self.w, self.h), Image.Resampling.LANCZOS)


def _fit_portrait_to_card(
    src_path: Path,
    spec: FlowCardSpec,
    window_mask_f: np.ndarray,
) -> Image.Image:
    w, h = spec.canvas_px
    im = Image.open(src_path).convert("RGBA")
    if spec.portrait_crop_region:
        im = im.crop(tuple(spec.portrait_crop_region))
    if abs(spec.portrait_scale - 1.0) > 1e-6:
        nw = max(1, round(im.width * spec.portrait_scale))
        nh = max(1, round(im.height * spec.portrait_scale))
        im = im.resize((nw, nh), Image.Resampling.LANCZOS)
    elif im.size != (w, h) and spec.portrait_offset_px == [0, 0]:
        # Auto-fit cleanly into the window aperture when user supplies an arbitrary portrait.
        win_xs = [p[0] for p in spec.window_px]
        win_ys = [p[1] for p in spec.window_px]
        win_w = max(win_xs) - min(win_xs)
        win_h = max(win_ys) - min(win_ys)
        fit = max(win_w / im.width, win_h / im.height)
        nw, nh = round(im.width * fit), round(im.height * fit)
        im = im.resize((nw, nh), Image.Resampling.LANCZOS)
        tx = int((min(win_xs) + max(win_xs) - nw) // 2)
        ty = int(min(win_ys))
    else:
        tx, ty = spec.portrait_offset_px

    if spec.portrait_offset_px != [0, 0] or abs(spec.portrait_scale - 1.0) > 1e-6:
        tx, ty = spec.portrait_offset_px

    canvas = Image.new("RGBA", (w, h))
    canvas.paste(im, (tx, ty))
    yy, xx = np.ogrid[:h, :w]
    fade = (
        window_mask_f
        * _smoothstep((yy - 158.0) / 24.0)
        * _smoothstep((1412.0 - yy) / 190.0)
        * np.where(yy < 803, 1.0, _smoothstep((xx - 72.0) / 128.0) * _smoothstep((1189.0 - xx) / 134.0))
    )
    alpha = np.asarray(canvas.getchannel("A"), dtype=np.float32) * fade
    canvas.putalpha(Image.fromarray(np.uint8(np.clip(np.rint(alpha), 0, 255)), "L"))
    return clean_transparent_rgb(canvas)


def prepare_card_art(spec: FlowCardSpec, out_dir: str | Path) -> dict[str, Any]:
    """Generate all 8 registered flow-card plates and look_manifest.json."""
    root = Path(out_dir)
    art_dir = root / "art"
    qa_dir = root / "qa"
    art_dir.mkdir(parents=True, exist_ok=True)
    qa_dir.mkdir(parents=True, exist_ok=True)

    w, h = spec.canvas_px
    size = (w, h)
    yy, xx = np.ogrid[:h, :w]
    ss = 2

    def poly_mask(poly: list[list[int]]) -> Image.Image:
        t = Image.new("L", (w * ss, h * ss))
        ImageDraw.Draw(t).polygon([(x * ss, y * ss) for x, y in poly], fill=255)
        return t.resize(size, Image.Resampling.LANCZOS)

    def apply_mask(im: Image.Image, m: Image.Image) -> Image.Image:
        out = im.copy()
        out.putalpha(ImageChops.multiply(out.getchannel("A"), m))
        return out

    cm = poly_mask(spec.outer_px)
    wm = poly_mask(spec.window_px)
    wf = np.asarray(wm, dtype=np.float32) / 255.0

    fx, fy = spec.face_center_px
    frx, fry = spec.face_radii_px
    protect = _smoothstep((((xx - fx) / frx) ** 2 + ((yy - fy) / fry) ** 2 - 0.91) / 0.36)

    def registered_card_plate(path, name):
        source = spec.resolve_path(path)
        with Image.open(source) as supplied:
            if supplied.size != size:
                raise ValueError(f"{name} must match card canvas {size}: got {supplied.size}")
            return supplied.convert("RGBA")

    height = registered_card_plate(spec.emboss_height, "emboss_height") if spec.emboss_height else None
    depth_names = []
    for name in ("depth_rear", "depth_front"):
        source = spec.resolve_path(getattr(spec, name))
        if source:
            with Image.open(source) as layer, Image.open(spec.resolve_path(spec.portrait_open)) as subject:
                if layer.size != subject.size:
                    raise ValueError(f"{name} must use the subject's registered source canvas")
            _fit_portrait_to_card(source, spec, wf).save(art_dir / f"{name}.png")
            depth_names.append(name)

    # 1) Portrait plates (1-state or 3-state blink)
    open_path = spec.resolve_path(spec.portrait_open)
    if not open_path or not open_path.is_file():
        raise FileNotFoundError(f"portrait_open not found: {open_path}")
    open_im = _fit_portrait_to_card(open_path, spec, wf)
    open_im.save(art_dir / "portrait.png", compress_level=6)

    half_path = spec.resolve_path(spec.portrait_half)
    closed_path = spec.resolve_path(spec.portrait_closed)
    if half_path and half_path.is_file():
        _fit_portrait_to_card(half_path, spec, wf).save(art_dir / "portrait_half.png", compress_level=6)
    else:
        open_im.save(art_dir / "portrait_half.png", compress_level=6)
    if closed_path and closed_path.is_file():
        _fit_portrait_to_card(closed_path, spec, wf).save(art_dir / "portrait_closed.png", compress_level=6)
    else:
        open_im.save(art_dir / "portrait_closed.png", compress_level=6)

    rng = np.random.default_rng(754)
    grain = rng.normal(0.0, 0.58, size=(h, w))

    def oval(cx: float, cy: float, rx: float, ry: float, k: float = 1.0) -> np.ndarray:
        return np.exp(-k * (((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2))

    def backdrop(base_rgb: list[int], strokes: list[tuple[np.ndarray, tuple[int, int, int]]]) -> np.ndarray:
        q = np.broadcast_to(np.array(base_rgb, float), (h, w, 3)).copy()
        for g, v in strokes:
            q += g[..., None] * v
        q += grain[..., None]
        return q

    palette: list[str] = spec.theme["foil_palette"]
    accent_primary = spec.theme["accent_primary"]
    accent_secondary = spec.theme["accent_secondary"]

    # 2) Window rear chamber substrate
    col = backdrop(
        [14, 12, 18],
        [
            (oval(586, 590, 480, 800, 0.76), (23, 9, 14)),
            (oval(200, 1080, 330, 440, 0.91), (21, 5, 9)),
            (oval(1080, 230, 190, 250), (17, 11, 17)),
            (oval(650, 1470, 620, 170), (15, 4, 7)),
        ],
    )
    wnd = apply_mask(_rgba_img(col, np.ones((h, w)) * 255.0), wm)
    p = _HiResPainter(w, h, ss)
    rr = random.Random(801)
    for j in range(31):
        for k in range(29):
            if (j + k) % 3 == 0:
                x, y = 143 + k * 35, 244 + j * 34
                p.ellipse((x, y, x + 2, y + 2), fill=_rgb("#b48389", 12 + rr.randrange(17)))
    for r0 in (355, 390, 425, 467, 510):
        b = (645 - r0, 650 - r0, 645 + r0, 650 + r0)
        p.arc(b, 194, 325, _rgb("#dab7a9", 37), 1.3)
        p.arc(b, 18, 155, _rgb("#b96269", 41), 1.2)
    for x in (285, 388, 646, 896, 1031):
        p.line([(x, 207), (x, 1363)], _rgb("#bea59a", 24), 1.0)
    for x, y in ((195, 347), (1060, 386), (170, 953), (1055, 1047), (298, 1167)):
        p.star(x, y, 7, 15, _rgb("#f4cc9f", 57))
        p.ellipse((x - 18, y - 18, x + 18, y + 18), outline=_rgb("#a36b63", 35))
    wnd.alpha_composite(apply_mask(p.done(), wm))
    wnd.save(art_dir / "window_back.png", compress_level=6)

    # 3) Rear & front diffraction foils (front is strictly masked out over face_guard)
    def build_foil(front: bool) -> Image.Image:
        pt = _HiResPainter(w, h, ss)
        ribbons = [
            ((93, 1054), (297, 899), (58, 634), (256, 258)),
            ((105, 1348), (428, 1262), (1001, 1172), (1111, 803)),
            ((1137, 1068), (1004, 861), (1199, 617), (1004, 349)),
        ]
        for j, (p0, p1, p2, p3) in enumerate(ribbons):
            for i in range(9 if front else 17):
                dx = i * (9.1 if front else 7.4)
                dy = i * (5.2 if front else 4.2)
                q = _curve(
                    (p0[0] + dx, p0[1] + dy),
                    (p1[0] + dx, p1[1] + dy / 3),
                    (p2[0] + dx * 0.54, p2[1] - dy),
                    (p3[0] + dx * 0.24, p3[1] - dy),
                )
                al = (27 if front else 35) + round((29 if front else 25) * math.sin(i * 0.67) ** 2)
                pt.line(q, _rgb(palette[(i + j * 3) % len(palette)], al), 2.3 if i % 5 == 0 else 1.2)
        rnd = random.Random(642 if front else 190)
        for i in range(136 if front else 264):
            x = rnd.uniform(111, 1149)
            y = rnd.uniform(214, 1383)
            if front and ((x - fx) / (frx * 0.96)) ** 2 + ((y - fy) / (fry * 0.96)) ** 2 < 1.0:
                continue
            shade = palette[i % len(palette)]
            a = rnd.randrange(26, 85) if front else rnd.randrange(28, 111)
            r = rnd.random()
            rx, ry = 0.65 + 1.8 * r, 0.68 + 1.5 * r
            if i % 23 == 0:
                pt.star(x, y, rnd.uniform(3, 10), rnd.uniform(6, 17), _rgb(shade, a))
            elif i % 4:
                pt.ellipse((x - rx, y - ry, x + rx, y + ry), fill=_rgb(shade, a))
            else:
                pt.diamond(x, y, rx * 1.9, ry * 2.8, fill=_rgb(shade, a))
        out = apply_mask(pt.done(), wm)
        if front:
            out.putalpha(ImageChops.multiply(out.getchannel("A"), Image.fromarray(np.uint8(protect * 255), "L")))
        return clean_transparent_rgb(out)

    build_foil(False).save(art_dir / "foil_back.png", compress_level=6)
    build_foil(True).save(art_dir / "foil_front.png", compress_level=6)

    # 4) Machined front chrome bezel & engraving
    rim = (np.asarray(cm, dtype=np.float32) / 255.0) * (1.0 - wf)
    col = backdrop(
        [20, 19, 24],
        [
            (oval(530, 81, 720, 118), (18, 11, 13)),
            (oval(400, 1500, 667, 97), (17, 12, 14)),
            (oval(991, 1639, 244, 162), (13, 4, 3)),
            (oval(628, 1190, 658, 800), (4, 4, 6)),
        ],
    )
    col += (np.sin(yy * 0.83) * 0.49 + np.sin(yy * 1.91) * 0.27)[..., None]
    chrome = _rgba_img(col, rim * 255.0)
    p = _HiResPainter(w, h, ss)
    paths = [
        [(53, 24), (1178, 24), (1235, 80), (1235, 1694), (1195, 1735), (63, 1735), (25, 1699), (25, 73), (73, 25)],
        [(65, 39), (1173, 39), (1220, 85), (1220, 1693), (1188, 1722), (70, 1722), (39, 1691), (39, 86), (83, 39)],
    ]
    p.line(paths[0], _rgb(accent_primary, 215), 2.4)
    p.line(paths[1], _rgb("#5a3e4b", 175), 1.3)
    for x in (56, 1204):
        for i in range(10):
            y = 363 + i * 81
            p.line([(x - 6, y), (x + 6 + (8 if i % 4 == 0 else 0), y)], _rgb("#a57d81", 128 if i % 4 == 0 else 70), 1.5)
    win_closed = [tuple(pt) for pt in spec.window_px] + [tuple(spec.window_px[0])]
    p.line(win_closed, _rgb("#bc9098", 233), 2.5)
    p.star(119, 81, 27, 40, _rgb(accent_secondary, 233))
    p.diamond(119, 81, 40, 50, None, _rgb("#a77383", 171), 1.7)
    p.text((184, 56), spec.series.upper(), 33, _rgb("#e5c8af"), tracking=8)
    p.text((187, 106), spec.archive_label.upper(), 15, _rgb("#a78588"), face="mon", tracking=1.2)
    p.text((1131, 52), spec.code, 38, _rgb("#efd6bd"), tracking=2, anchor="rt")
    p.text((1133, 107), spec.subtitle.upper(), 15, _rgb("#b1949a"), face="mon", tracking=1.7, anchor="rt")
    p.line([(96, 1452), (322, 1452), (344, 1430), (898, 1430), (923, 1452), (1162, 1452)], _rgb(accent_primary, 185), 2.4)
    en_size = 98 if len(spec.title_en) <= 8 else max(56, int(780 / max(1, len(spec.title_en))))
    p.text((116, 1494), spec.title_en.upper(), en_size, _rgb("#e6d1b7"), tracking=8)
    p.text((123, 1607), spec.title_cn, 39, _rgb("#d6b4ad"), face="cn", tracking=2)
    p.text((1131, 1518), spec.serial_label, 30, _rgb("#c3ac97"), face="mon", tracking=5, anchor="rt")
    p.text((1135, 1569), spec.material_tag_top, 15, _rgb("#a48792"), face="mon", tracking=2, anchor="rt")
    p.text((1135, 1601), spec.material_tag_bottom, 15, _rgb("#b89599"), face="mon", tracking=2, anchor="rt")
    p.line([(117, 1673), (1140, 1673)], _rgb("#917079", 100), 1.0)
    p.text((118, 1691), spec.edition_tag.upper(), 14, _rgb("#8c7886"), face="mon", tracking=1.7)
    for i in range(22):
        x = 906 + i * 10
        p.line([(x, 1691), (x, 1705 + (i % 3) * 3)], _rgb("#ac8b96", 124 + (i % 3) * 23), 1 if i % 5 else 2)
    chrome.alpha_composite(p.done())
    if spec.custom_border:
        chrome = registered_card_plate(spec.custom_border,"custom_border")
    chrome, hz, rg = emboss(chrome, cm, wm, height, seed=spec.particle_seed)
    hz.save(art_dir / "chrome_front_height.png")
    rg.save(art_dir / "chrome_front_roughness.png")
    clean_transparent_rgb(apply_mask(chrome, cm)).save(art_dir / "chrome_front.png", compress_level=6)

    # 5) Reverse metallic/orbital artwork
    col = backdrop(
        [18, 16, 24],
        [
            (oval(675, 788, 482, 620, 1.15), (32, 10, 21)),
            (oval(185, 298, 1130, 260), (10, 7, 11)),
            (oval(1082, 1507, 404, 511), (14, 2, 7)),
            (oval(636, 792, 565, 580), (10, 3, 11)),
        ],
    )
    col += (np.sin(yy * 1.43) * 0.35)[..., None]
    back = _rgba_img(col, np.asarray(cm, dtype=np.float32))
    p = _HiResPainter(w, h, ss)
    p.line(paths[0], _rgb(accent_primary, 186), 2.0)
    p.line(paths[1], _rgb("#624753", 186), 1.5)
    p.line(win_closed, _rgb("#513847", 186), 1.6)
    cx, cy = 630, 775
    for rv in range(130, 432, 28):
        q = (cx - rv, cy - rv, cx + rv, cy + rv)
        p.arc(q, 0, 360, _rgb("#a46371", 82 if rv in (158, 214, 298, 382) else 42), 1.2)
        p.arc(q, 217 + (rv % 11) * 2, 264 + (rv % 11) * 2, _rgb("#ddb297", 102), 2.1)
    for j in range(72):
        ang = j * math.pi / 36.0
        ca, sa = math.cos(ang), math.sin(ang)
        r_in = 408 - (j % 6 == 0) * 15
        p.line([(cx + r_in * ca, cy + r_in * sa), (cx + 427 * ca, cy + 427 * sa)], _rgb("#cfaa90", 141 if j % 6 == 0 else 59), 1.8 if j % 6 == 0 else 1.0)
    for rx, ry, j in ((348, 441, 0), (282, 382, 1), (246, 315, 2), (171, 205, 3)):
        p.diamond(cx, cy, rx, ry, None, _rgb("#8f5363", 169 - j * 19), 2.2 if j == 0 else 1.2)
    p.star(cx, cy, 42, 76, _rgb(accent_secondary, 225))
    p.star(119, 81, 27, 40, _rgb(accent_secondary, 231))
    p.text((188, 57), spec.series.upper(), 34, _rgb("#e7c9ad"), tracking=8)
    p.text((189, 109), spec.archive_label.upper(), 15, _rgb("#9e7c88"), face="mon", tracking=2)
    p.text((1133, 54), spec.code, 38, _rgb("#ead0b6"), tracking=2, anchor="rt")
    p.text((630, 1296), "SEAL  /  I", 23, _rgb("#ccab9b"), face="mon", tracking=6, anchor="mt")
    p.line([(117, 1455), (1140, 1455)], _rgb(accent_primary, 166), 2.0)
    p.text((630, 1488), spec.title_en.upper(), min(89, en_size), _rgb("#dfbea3"), tracking=12, anchor="mt")
    p.text((630, 1594), spec.motto_cn, 33, _rgb("#c39997"), face="cn", tracking=3, anchor="mt")
    p.text((629, 1695), f"{spec.edition_tag.upper()}   ·   {spec.archive_label.upper()}", 14, _rgb("#9e818d"), face="mon", tracking=1.8, anchor="mt")
    back.alpha_composite(p.done())
    if spec.custom_back:
        back = registered_card_plate(spec.custom_back,"custom_back")
    back, hz, rg = emboss(back, cm, wm, height, reverse=True, seed=spec.particle_seed)
    hz.save(art_dir / "back_height.png")
    rg.save(art_dir / "back_roughness.png")
    clean_transparent_rgb(apply_mask(back, cm)).save(art_dir / "back.png", compress_level=6)

    names = ["portrait", "portrait_half", "portrait_closed", "window_back", "foil_back", "foil_front", "chrome_front", "back"]
    names += depth_names + ["chrome_front_height","chrome_front_roughness","back_height","back_roughness"]
    manifest = {
        "depth_layers": depth_names,
        "schema": "layered25d.flowcard.look@1",
        "slug": spec.slug,
        "has_blink": spec.has_blink,
        "canvas_px": [w, h],
        "width_world": 2.52,
        "height_world": 3.52,
        "window_px": spec.window_px,
        "window_world_xy": [[x / w * 2.52 - 1.26, 1.76 - y / h * 3.52] for x, y in spec.window_px],
        "outer_px": spec.outer_px,
        "face_protection_center_px": [fx, fy],
        "face_protection_radii_px": [frx, fry],
        "files": {
            n: {
                "path": f"{n}.png",
                "size_bytes": (art_dir / f"{n}.png").stat().st_size,
                "sha256": sha256_file(art_dir / f"{n}.png"),
            }
            for n in names
        },
    }
    write_json(art_dir / "look_manifest.json", manifest)

    # Flat preview drafts for rapid visual sanity check
    front_comp = Image.new("RGBA", size)
    for n in ("window_back", "foil_back", "depth_rear", "portrait", "depth_front", "foil_front", "chrome_front"):
        if n not in names:
            continue
        front_comp.alpha_composite(Image.open(art_dir / f"{n}.png").convert("RGBA"))
    for label, img in (("front", front_comp), ("reverse", back)):
        thumb = img.copy()
        thumb.thumbnail((504, 704), Image.Resampling.LANCZOS)
        card_bg = Image.new("RGBA", (550, 750), (26, 23, 30, 255))
        card_bg.alpha_composite(thumb, ((550 - thumb.width) // 2, (750 - thumb.height) // 2))
        card_bg.convert("RGB").save(qa_dir / f"draft_flat_{label}.jpg", quality=94)

    return manifest
