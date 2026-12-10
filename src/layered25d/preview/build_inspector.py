"""Build a standalone offline HTML Depth + Normal + 2.5D Parallax Inspector."""

from __future__ import annotations

import base64
import html
import io
import json
from pathlib import Path
import subprocess
from typing import Any

from PIL import Image

from ..core.manifest import sha256_bytes, write_json
from ..core.runtime import detect_runtime
from .depth_codec import derive_normal_from_depth, normalize_depth_map

TEMPLATE_PATH = Path(__file__).resolve().parent / "inspector.template.html"


def _encode_png_data_uri(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="WEBP", lossless=True, method=4, exact=True)
    return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def build_inspector_html(
    out_html: str | Path,
    *,
    albedo_path: str | Path | None = None,
    depth_path: str | Path | None = None,
    normal_path: str | Path | None = None,
    title: str = "2.5D 深度与法线离线验货台",
    invert_depth: bool = False,
    normal_strength: float = 3.2,
    receipt_path: str | Path | None = None,
) -> dict[str, Any]:
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    payload: dict[str, Any] = {}
    depth_meta: dict[str, Any] | None = None
    derived_normal = False

    albedo_img: Image.Image | None = None
    if albedo_path:
        p = Path(albedo_path)
        albedo_img = Image.open(p).convert("RGBA")
        payload["albedo"] = _encode_png_data_uri(albedo_img)
        payload["albedoName"] = p.name

    depth_gray: Image.Image | None = None
    if depth_path:
        p = Path(depth_path)
        raw_depth = Image.open(p)
        if albedo_img is not None and raw_depth.size != albedo_img.size:
            raw_depth = raw_depth.resize(albedo_img.size, Image.Resampling.LANCZOS)
        depth_gray, depth_meta = normalize_depth_map(raw_depth, invert=invert_depth)
        payload["depth"] = _encode_png_data_uri(depth_gray.convert("RGB"))
        payload["depthName"] = p.name

    if normal_path:
        p = Path(normal_path)
        nrm = Image.open(p).convert("RGB")
        if albedo_img is not None and nrm.size != albedo_img.size:
            nrm = nrm.resize(albedo_img.size, Image.Resampling.LANCZOS)
        payload["normal"] = _encode_png_data_uri(nrm)
        payload["normalName"] = p.name
    elif depth_gray is not None:
        nrm = derive_normal_from_depth(depth_gray, strength=normal_strength)
        payload["normal"] = _encode_png_data_uri(nrm)
        payload["normalName"] = "derived_normal_from_depth.png"
        payload["autoNormal"] = True
        derived_normal = True

    footer_note = "预装离线验货页" if payload else "通用拖拽工作台"
    rendered = (
        template.replace("@@PAGE_TITLE@@", html.escape(title))
        .replace("@@HEADER_TITLE@@", html.escape(title))
        .replace("@@FOOTER_NOTE@@", html.escape(footer_note))
        .replace("@@INITIAL_PAYLOAD_JSON@@", json.dumps(payload, ensure_ascii=False).replace("<", r"\u003c"))
    )

    # Syntax-check inline JS with node if available.
    rt = detect_runtime()
    if rt.node:
        script_body = rendered.split("<script>", 1)[1].split("</script>", 1)[0]
        subprocess.run([rt.node, "--check"], input=script_body, text=True, check=True)

    dest = Path(out_html)
    dest.parent.mkdir(parents=True, exist_ok=True)
    raw = rendered.encode("utf-8")
    dest.write_bytes(raw)

    receipt = {
        "file": str(dest),
        "bytes": len(raw),
        "sha256": sha256_bytes(raw),
        "preloaded_slots": sorted(k for k in ("albedo", "depth", "normal") if k in payload),
        "derived_normal_from_depth": derived_normal,
        "depth_meta": depth_meta,
    }
    if receipt_path:
        write_json(receipt_path, receipt)
    return receipt
