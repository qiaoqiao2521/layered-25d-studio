"""Offline single-file HTML Flow Card bundler (lossless WebP + optional subset WOFF)."""

from __future__ import annotations

import base64
import html
import io
import json
from pathlib import Path
import re
import subprocess
from typing import Any

import numpy as np
from PIL import Image, features

from ..core.manifest import sha256_bytes, sha256_file, write_json
from ..core.runtime import detect_runtime
from .spec import FlowCardSpec

TEMPLATE_PATH = Path(__file__).resolve().parent / "card.template.html"


def _data_uri(mime: str, raw: bytes) -> str:
    return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"


def build_card_web(spec: FlowCardSpec, work_dir: str | Path, out_html: str | Path | None = None) -> dict[str, Any]:
    work = Path(work_dir).resolve()
    art_dir = work / "art"
    qa_dir = work / "qa" / "web"
    tmp_dir = work / "web_work"
    qa_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    manifest = json.loads((art_dir / "look_manifest.json").read_text(encoding="utf-8"))
    w, h = manifest["canvas_px"]
    if not features.check("webp"):
        raise RuntimeError("Pillow WebP support is required")

    src = TEMPLATE_PATH.read_text(encoding="utf-8")
    outer_clip = ", ".join(f"{x / w:.5%} {y / h:.5%}" for x, y in manifest["outer_px"])
    window_clip = ", ".join(f"{x / w:.5%} {y / h:.5%}" for x, y in manifest["window_px"])
    aperture_svg = "M" + "L".join(f"{x * 0.5:g} {y * 0.5:g}" for x, y in manifest["window_px"]) + "Z"
    fx, fy = manifest["face_protection_center_px"]
    frx, fry = manifest["face_protection_radii_px"]
    face_css = f"{(frx + 15) / w:.5%} {(fry + 19) / h:.5%} at {fx / w:.5%} {fy / h:.5%}"
    face_js = f"{{x:{fx * 0.5:.2f},y:{fy * 0.5:.2f},rx:{(frx + 6) * 0.5:.2f},ry:{(fry + 9) * 0.5:.2f}}}"

    # CSS stage's fixed 1040px perspective. Preserve the mid-plane projection
    # at zero tilt: scale(z) = (f-z) / (f-mid); rotation reintroduces parallax.
    depths = manifest.get("depth_layers", [])
    tokens = {
        "@@PERIMETER_JS@@": json.dumps([[x / w, y / h] for x, y in manifest["outer_px"]]),
        "@@PEARL_JS@@": TEMPLATE_PATH.with_name("pearl.js").read_text(encoding="utf-8"),
        "@@ART_REAR@@": '<div class="layer window-clip" style="--depth:1.35px;--reg-scale:1.001736"><img src="@@DEPTH_REAR@@" alt=""></div>' if "depth_rear" in depths else "",
        "@@ART_FRONT@@": '<div class="layer window-clip" style="--depth:5.6px;--reg-scale:.997637"><img src="@@DEPTH_FRONT@@" alt=""></div>' if "depth_front" in depths else "",
        "@@PAGE_TITLE@@": html.escape(f"{spec.title_cn} · {spec.series}｜{spec.code} 流麻收藏卡"),
        "@@ACCENT_PRIMARY@@": spec.theme["accent_primary"],
        "@@ACCENT_SECONDARY@@": spec.theme["accent_secondary"],
        "@@ARCHIVE_LABEL@@": html.escape(spec.archive_label),
        "@@CODE@@": html.escape(spec.code),
        "@@SERIES@@": html.escape(spec.series),
        "@@EDITION_TAG@@": html.escape(spec.edition_tag),
        "@@TITLE_EN@@": html.escape(spec.title_en),
        "@@TITLE_EN_UPPER@@": html.escape(spec.title_en.upper()),
        "@@TITLE_CN@@": html.escape(spec.title_cn),
        "@@SUBTITLE@@": html.escape(spec.subtitle),
        "@@BLURB@@": html.escape(spec.blurb),
        "@@OUTER_CLIP@@": outer_clip,
        "@@WINDOW_CLIP@@": window_clip,
        "@@APERTURE_SVG_PATH@@": aperture_svg,
        "@@FACE_GUARD_CSS@@": face_css,
        "@@FACE_GUARD_JS@@": face_js,
        "@@CANVAS_COLORS_JSON@@": json.dumps(spec.theme["web_colors_rgb"]),
        "@@HAS_BLINK@@": "true" if manifest.get("has_blink") else "false",
        "@@SEED_UINT@@": str((spec.particle_seed * 2654435761) & 0xFFFFFFFF),
    }
    for k, v in tokens.items():
        src = src.replace(k, v)

    # Embed 8 lossless WebP plates with exact roundtrip assertion
    img_map = {
        "PORTRAIT": "portrait",
        "PORTRAIT_HALF": "portrait_half",
        "PORTRAIT_CLOSED": "portrait_closed",
        "WINDOW_BACK": "window_back",
        "FOIL_BACK": "foil_back",
        "FOIL_FRONT": "foil_front",
        "CHROME_FRONT": "chrome_front",
        "BACK": "back",
    }
    img_map.update({n.upper(): n for n in depths})
    img_receipts: dict[str, Any] = {}
    for tok, name in img_map.items():
        p = art_dir / f"{name}.png"
        im = Image.open(p).convert("RGBA")
        buf = io.BytesIO()
        im.save(buf, "WEBP", lossless=True, method=5, exact=True)
        raw_webp = buf.getvalue()
        chk = Image.open(io.BytesIO(raw_webp)).convert("RGBA")
        a, b = np.asarray(im), np.asarray(chk)
        active = a[:, :, 3] > 0
        if not (np.array_equal(a[:, :, 3], b[:, :, 3]) and np.array_equal(a[active, :], b[active, :])):
            raise RuntimeError(f"Lossless WebP roundtrip mismatch for {p.name}")
        src = src.replace(f"@@{tok}@@", _data_uri("image/webp", raw_webp))
        img_receipts[p.name] = {
            "source_sha256": sha256_file(p),
            "webp_sha256": sha256_bytes(raw_webp),
            "webp_bytes": len(raw_webp),
        }

    # Subset embedded fonts when pyftsubset + Noto fonts are available
    rt = detect_runtime()
    font_css_parts: list[str] = []
    if rt.pyftsubset and rt.font_display_serif and rt.font_cjk_sans:
        chars = "".join(sorted(set(re.findall(r"[\u3000-\u303f\u4e00-\u9fff\uff00-\uffef]", src)) | set(chr(i) for i in range(32, 127)) | set("·◇°—")))
        han_txt = tmp_dir / "han.txt"
        han_txt.write_text(chars, encoding="utf-8")
        for family, fpath, args_extra, out_name in (
            ("Gallery Serif", rt.font_display_serif, [f"--text={spec.title_en}"], "serif.woff"),
            ("Gallery Han", rt.font_cjk_sans, [f"--text-file={han_txt}"] + (["--font-number=2"] if rt.font_cjk_sans.endswith(".ttc") else []), "han.woff"),
        ):
            woff_path = tmp_dir / out_name
            cmd = [rt.pyftsubset, fpath, *args_extra, "--flavor=woff", f"--output-file={woff_path}"]
            res = subprocess.run(cmd, capture_output=True)
            if res.returncode == 0 and woff_path.is_file():
                font_css_parts.append(
                    f'@font-face{{font-family:"{family}";src:url("{_data_uri("font/woff", woff_path.read_bytes())}") format("woff");font-display:swap}}'
                )
    src = src.replace("@@FONT_FACES_CSS@@", "\n".join(font_css_parts))
    if "@@" in src:
        leftover = re.findall(r"@@[A-Z0-9_]+@@", src)
        raise RuntimeError(f"Unresolved template tokens: {leftover}")

    if rt.node:
        script_code = src.split("<script>", 1)[1].split("</script>", 1)[0]
        subprocess.run([rt.node, "--check"], input=script_code, text=True, check=True)

    target = Path(out_html) if out_html else work / f"{spec.slug}_Interactive.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    raw_html = src.encode("utf-8")
    target.write_bytes(raw_html)

    receipt = {
        "file": str(target),
        "bytes": len(raw_html),
        "sha256": sha256_bytes(raw_html),
        "embedded_fonts": len(font_css_parts),
        "images": img_receipts,
    }
    write_json(qa_dir / "web_asset_receipt.json", receipt)
    return receipt
