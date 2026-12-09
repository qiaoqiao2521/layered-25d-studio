"""Zero-dependency native 8-bit sRGB grouped RGBA PSD writer, reader, and roundtrip verifier."""

from __future__ import annotations

from dataclasses import dataclass
import io
from pathlib import Path
import struct
import subprocess
from typing import Any

import numpy as np
from PIL import Image, ImageChops, ImageCms

from ..core.manifest import LayerManifest, sha256_file, write_json
from ..core.runtime import detect_runtime


def _pack(fmt: str, *args: Any) -> bytes:
    return struct.pack(">" + fmt, *args)


def _pad(b: bytes, align: int) -> bytes:
    return b + b"\x00" * ((-len(b)) % align)


def _block(key: bytes, payload: bytes) -> bytes:
    return b"8BIM" + key + _pack("I", len(payload)) + _pad(payload, 2)


def _ps_pascal_name(name: str) -> bytes:
    raw = name.encode("ascii")
    if len(raw) > 255:
        raise ValueError(f"PSD ASCII layer name too long: {name}")
    return _pad(bytes((len(raw),)) + raw, 4)


def _packbits_encode(row: np.ndarray | bytes) -> bytes:
    b = row if isinstance(row, bytes) else row.tobytes()
    n = len(b)
    out = bytearray()
    lit = bytearray()
    i = 0

    def flush() -> None:
        if lit:
            out.append(len(lit) - 1)
            out.extend(lit)
            lit.clear()

    while i < n:
        j = i + 1
        if j + 1 < n and b[i] == b[j] == b[j + 1]:
            j += 2
            while j < n and j - i < 128 and b[j] == b[i]:
                j += 1
            flush()
            out.extend((257 - (j - i), b[i]))
            i = j
        else:
            lit.append(b[i])
            i += 1
            if len(lit) == 128:
                flush()
    flush()
    return bytes(out)


def _rle_planes(planes: tuple[np.ndarray, ...]) -> bytes:
    enc: list[bytes] = []
    lens: list[int] = []
    for plane in planes:
        for row in plane:
            v = _packbits_encode(row)
            lens.append(len(v))
            enc.append(v)
    return b"\x00\x01" + _pack(f"{len(lens)}H", *lens) + b"".join(enc)


@dataclass
class PsdLayer:
    name: str
    box: tuple[int, int, int, int]
    visible: bool
    cropped: Image.Image | None = None
    section: int = 0
    group_path: tuple[str, ...] = ()
    clip: bool = False


def write_psd(out_path: str | Path, canvas: tuple[int, int], records: list[PsdLayer]) -> Image.Image:
    """Write a compliant Adobe PSD v1 (8-bit sRGB RGBA with native group dividers and clipping)."""
    w, h = canvas
    if not (1 <= w <= 30000 and 1 <= h <= 30000) or not records:
        raise ValueError(f"Invalid PSD dimensions or empty records: {canvas}")

    layer_recs: list[bytes] = []
    channel_blobs: list[bytes] = []
    for uid, layer in enumerate(records, start=1):
        x0, y0, x1, y1 = layer.box
        rec = _pack("iiii", y0, x0, y1, x1)
        if layer.section:
            channels: list[tuple[int, bytes]] = []
            blend = b"pass" if layer.section in (1, 2) else b"norm"
        else:
            assert layer.cropped is not None
            arr = np.asarray(layer.cropped.convert("RGBA"), dtype=np.uint8)
            if arr.shape != (y1 - y0, x1 - x0, 4):
                raise ValueError(f"Layer {layer.name} shape {arr.shape} != bbox {layer.box}")
            channels = [(cid, _rle_planes((arr[:, :, idx],))) for cid, idx in ((-1, 3), (0, 0), (1, 1), (2, 2))]
            blend = b"norm"
        rec += _pack("H", len(channels)) + b"".join(_pack("hI", cid, len(blob)) for cid, blob in channels)
        rec += b"8BIM" + blend + _pack("BBBB", 255, 1 if layer.clip else 0, 0 if layer.visible else 2, 0)
        u16 = layer.name.encode("utf-16be")
        extra = _pack("II", 0, 0) + _ps_pascal_name(layer.name)
        extra += _block(b"luni", _pack("I", len(u16) // 2) + u16) + _block(b"lyid", _pack("I", uid))
        if layer.section:
            divider = _pack("I", layer.section) + (b"8BIM" + blend if layer.section in (1, 2) else b"")
            extra += _block(b"lsct", divider)
        layer_recs.append(rec + _pack("I", len(extra)) + extra)
        channel_blobs.extend(blob for _, blob in channels)

    layer_info = _pad(_pack("h", -len(records)) + b"".join(layer_recs) + b"".join(channel_blobs), 2)
    icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    resources = b"8BIM" + _pack("H", 1039) + b"\x00\x00" + _pack("I", len(icc)) + _pad(icc, 2)

    preview = Image.new("RGBA", (w, h))
    base: PsdLayer | None = None
    for layer in records:
        if layer.section:
            base = None
            continue
        assert layer.cropped is not None
        art = layer.cropped.convert("RGBA").copy()
        if layer.clip:
            if base is None or base.cropped is None:
                raise ValueError(f"Clipped layer {layer.name} has no base layer")
            mask = Image.new("L", art.size)
            mask.paste(base.cropped.getchannel("A"), (base.box[0] - layer.box[0], base.box[1] - layer.box[1]))
            art.putalpha(ImageChops.multiply(art.getchannel("A"), mask))
        else:
            base = layer
        if layer.visible:
            preview.alpha_composite(art, dest=(layer.box[0], layer.box[1]))

    q = np.asarray(preview, dtype=np.uint16)
    alpha = q[:, :, 3]
    matted = ((q[:, :, :3] * alpha[:, :, None] + (255 - alpha[:, :, None]) * 255 + 127) // 255).astype(np.uint8)
    merged_rle = _rle_planes((matted[:, :, 0], matted[:, :, 1], matted[:, :, 2], alpha.astype(np.uint8)))
    layer_mask_section = _pack("I", len(layer_info)) + layer_info + _pack("I", 0)

    dest = Path(out_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("wb") as fh:
        fh.write(_pack("4sH6sHIIHH", b"8BPS", 1, b"\x00" * 6, 4, h, w, 8, 3))
        fh.write(_pack("I", 0))
        fh.write(_pack("I", len(resources)))
        fh.write(resources)
        fh.write(_pack("I", len(layer_mask_section)))
        fh.write(layer_mask_section)
        fh.write(merged_rle)
    return preview


def _decode_scanline(enc: bytes, width: int) -> bytes:
    i = 0
    out = bytearray()
    while i < len(enc):
        x = enc[i]
        i += 1
        if x < 128:
            count = x + 1
            out.extend(enc[i : i + count])
            i += count
        elif x > 128:
            out.extend(bytes((enc[i],)) * (257 - x))
            i += 1
    if len(out) != width:
        raise ValueError(f"Decoded PackBits scanline length {len(out)} != {width}")
    return bytes(out)


def read_psd(raw: bytes) -> dict[str, Any]:
    """Independent PSD v1 reader returning exact decoded layer pixels, bounds, groups, and merged preview."""
    f = io.BytesIO(raw)

    def unpack(fmt: str):
        n = struct.calcsize(">" + fmt)
        chunk = f.read(n)
        if len(chunk) != n:
            raise EOFError(fmt)
        return struct.unpack(">" + fmt, chunk)

    def read_u32() -> int:
        return int(unpack("I")[0])

    def decode_plane(blob: bytes, w: int, h: int) -> np.ndarray:
        code = struct.unpack_from(">H", blob)[0]
        if code == 0:
            return np.frombuffer(blob[2:], dtype=np.uint8).reshape(h, w)
        if code != 1:
            raise ValueError(f"Unsupported compression code: {code}")
        sizes = struct.unpack_from(f">{h}H", blob, 2)
        pos = 2 + 2 * h
        rows = []
        for sz in sizes:
            rows.append(_decode_scanline(blob[pos : pos + sz], w))
            pos += sz
        return np.frombuffer(b"".join(rows), dtype=np.uint8).reshape(h, w)

    sig, ver, _res, channels, h, w, depth, mode = unpack("4sH6sHIIHH")
    if (sig, ver, channels, depth, mode) != (b"8BPS", 1, 4, 8, 3):
        raise ValueError("Unsupported PSD header format")
    f.read(read_u32())  # color mode

    res_len = read_u32()
    res_end = f.tell() + res_len
    icc_present = False
    while f.tell() < res_end:
        magic, rid = unpack("4sH")
        assert magic == b"8BIM"
        nlen = unpack("B")[0]
        f.read(nlen + ((nlen + 1) % 2))
        blen = read_u32()
        payload = f.read(blen)
        f.read(blen % 2)
        if rid == 1039 and len(payload) >= 128 and payload[36:40] == b"acsp":
            icc_present = True

    lm_len = read_u32()
    lm_end = f.tell() + lm_len
    li_len = read_u32()
    li_end = f.tell() + li_len
    count = unpack("h")[0]
    records: list[dict[str, Any]] = []
    for _ in range(abs(count)):
        top, left, bottom, right, nch = unpack("iiiiH")
        ch_lens = {}
        for _ in range(nch):
            cid, clen = unpack("hI")
            ch_lens[cid] = clen
        magic, bm, _op, clip, flags, _fill = unpack("4s4sBBBB")
        assert magic == b"8BIM"
        ext_len = read_u32()
        ext_end = f.tell() + ext_len
        f.read(read_u32())  # layer mask
        f.read(read_u32())  # blending ranges
        plen = unpack("B")[0]
        name = f.read(plen).decode("ascii")
        f.read(-(plen + 1) % 4)
        section = 0
        while f.tell() < ext_end:
            bm2, key = unpack("4s4s")
            assert bm2 == b"8BIM"
            sz = read_u32()
            val = f.read(sz)
            f.read(sz % 2)
            if key == b"lsct":
                section = struct.unpack_from(">I", val)[0]
        records.append(
            {
                "name": name,
                "bounds": (left, top, right, bottom),
                "channel_lengths": ch_lens,
                "section": section,
                "visible": not bool(flags & 2),
                "clip": int(clip),
            }
        )

    for rec in records:
        if rec["section"]:
            continue
        l, t, r, b = rec["bounds"]
        planes = {cid: decode_plane(f.read(sz), r - l, b - t) for cid, sz in rec["channel_lengths"].items()}
        rec["pixels"] = np.stack((planes[0], planes[1], planes[2], planes[-1]), axis=-1)

    f.seek(li_end)
    f.seek(lm_end)
    method = unpack("H")[0]
    assert method == 1
    row_sizes = unpack(f"{channels * h}H")
    rows = [_decode_scanline(f.read(sz), w) for sz in row_sizes]
    merged = np.frombuffer(b"".join(rows), dtype=np.uint8).reshape(channels, h, w).transpose(1, 2, 0).copy()

    # Reconstruct groups
    groups: list[str] = []
    flat_layers: list[tuple[list[str], dict[str, Any]]] = []
    stack: list[list[dict[str, Any]]] = [[]]
    for rec in records:
        if rec["section"] == 3:
            stack.append([])
        elif rec["section"] in (1, 2):
            children = stack.pop()
            groups.append(rec["name"])
            for child in children:
                flat_layers.append(([rec["name"]], child))
        else:
            stack[-1].append(rec)
    for orphan in stack[0]:
        flat_layers.append(([], orphan))

    return {
        "canvas": (w, h),
        "icc_srgb_embedded": icc_present,
        "groups": groups,
        "layers": flat_layers,
        "merged_white_matte": merged,
    }


def package_and_verify_psd(
    manifest: LayerManifest,
    asset_root: str | Path,
    out_psd: str | Path,
    *,
    psd_groups: dict[str, list[str]] | None = None,
    qa_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Build grouped PSD from LayerManifest and verify pixel-exact roundtrip (+ optional ImageMagick check)."""
    root = Path(asset_root)
    rows = manifest.by_id()
    groups = psd_groups or {"01_Character_Layers": [layer.id for layer in manifest.layers]}

    records: list[PsdLayer] = []
    ordering: list[str] = []
    for gname, ids in groups.items():
        valid_ids = [lid for lid in ids if lid in rows]
        if not valid_ids:
            continue
        records.append(PsdLayer(f"</{gname}>", (0, 0, 0, 0), True, section=3))
        for lid in valid_ids:
            rec = rows[lid]
            im = Image.open(root / rec.file).convert("RGBA")
            is_clip = bool(rec.clip_to) or lid.startswith("iris_")
            records.append(PsdLayer(lid, rec.bbox, rec.visible, im, section=0, group_path=(gname,), clip=is_clip))
            ordering.append(lid)
        records.append(PsdLayer(gname, (0, 0, 0, 0), True, section=1))

    # Append any ungrouped layers cleanly so nothing is silently dropped.
    remaining = [layer.id for layer in manifest.layers if layer.id not in set(ordering)]
    if remaining:
        gname = "99_Extra_Layers"
        records.append(PsdLayer(f"</{gname}>", (0, 0, 0, 0), True, section=3))
        for lid in remaining:
            rec = rows[lid]
            im = Image.open(root / rec.file).convert("RGBA")
            records.append(PsdLayer(lid, rec.bbox, rec.visible, im, section=0, group_path=(gname,), clip=bool(rec.clip_to)))
            ordering.append(lid)
        records.append(PsdLayer(gname, (0, 0, 0, 0), True, section=1))

    dst = Path(out_psd)
    preview = write_psd(dst, manifest.canvas, records)
    parsed = read_psd(dst.read_bytes())

    read_names = [item["name"] for _, item in parsed["layers"]]
    if read_names != ordering:
        raise RuntimeError(f"PSD layer order mismatch: {read_names} != {ordering}")

    for _, item in parsed["layers"]:
        rec = rows[item["name"]]
        src_arr = np.asarray(Image.open(root / rec.file).convert("RGBA"), dtype=np.uint8)
        if not np.array_equal(src_arr, item["pixels"]):
            raise RuntimeError(f"PSD pixel roundtrip mismatch on layer {item['name']}")
        if tuple(rec.bbox) != tuple(item["bounds"]) or item["visible"] != rec.visible:
            raise RuntimeError(f"PSD metadata mismatch on layer {item['name']}")

    # Independent ImageMagick check if available
    rt = detect_runtime()
    im_max_rgb_diff: int | None = None
    if rt.magick and Path(rt.magick).name == "magick":
        p_arr = np.asarray(preview, dtype=np.uint8)
        res = subprocess.run([rt.magick, f"{dst}[0]", "-depth", "8", "rgba:-"], capture_output=True, check=True, timeout=120)
        ext = np.frombuffer(res.stdout, dtype=np.uint8).reshape(p_arr.shape)
        if not np.array_equal(ext[:, :, 3], p_arr[:, :, 3]):
            raise RuntimeError("ImageMagick PSD alpha mismatch")
        opaque = p_arr[:, :, 3] == 255
        diff = np.abs(ext[:, :, :3].astype(np.int16) - p_arr[:, :, :3].astype(np.int16))
        im_max_rgb_diff = int(diff[opaque].max(initial=0))
        if im_max_rgb_diff > 1:
            raise RuntimeError(f"ImageMagick PSD RGB diff too large: {im_max_rgb_diff}")

    report = {
        "psd_file": str(dst),
        "psd_sha256": sha256_file(dst),
        "psd_size_bytes": dst.stat().st_size,
        "canvas": list(manifest.canvas),
        "groups": parsed["groups"],
        "layer_count": len(ordering),
        "icc_srgb_embedded": parsed["icc_srgb_embedded"],
        "pixel_exact_roundtrip": True,
        "imagemagick_opaque_rgb_max_abs": im_max_rgb_diff,
    }
    if qa_dir:
        q = Path(qa_dir)
        q.mkdir(parents=True, exist_ok=True)
        preview.save(q / "PSD_Merged_Transparent.png", compress_level=4)
        write_json(q / "PSD_Reopen.json", report)
    return report
