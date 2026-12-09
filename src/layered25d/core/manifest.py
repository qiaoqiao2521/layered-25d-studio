"""Shared layer manifest contract, image transparency checks, and 2.5D projection math."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import hashlib
import json
import tempfile
from typing import Any

import numpy as np
from PIL import Image


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path: str | Path, payload: Any, *, compact: bool = False) -> Path:
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    text = (
        json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        if compact
        else json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False)
    ) + "\n"
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=dest.parent, delete=False) as tmp:
        tmp.write(text)
        tmp_path = Path(tmp.name)
    tmp_path.replace(dest)
    return dest


def clean_transparent_rgb(image: Image.Image) -> Image.Image:
    """Zero RGB where alpha==0 so linear filtering does not bleed stray fringe colors."""
    rgba = image.convert("RGBA")
    arr = np.array(rgba, copy=True)
    arr[arr[:, :, 3] == 0, :3] = 0
    return Image.fromarray(arr, "RGBA")


def alpha_stats(image: Image.Image) -> dict[str, Any]:
    rgba = image.convert("RGBA")
    alpha = np.asarray(rgba.getchannel("A"), dtype=np.uint8)
    bbox = rgba.getchannel("A").getbbox()
    return {
        "size": [rgba.width, rgba.height],
        "alpha_min": int(alpha.min()),
        "alpha_max": int(alpha.max()),
        "bbox": list(bbox) if bbox is not None else None,
        "transparent_pixels": int(np.count_nonzero(alpha == 0)),
        "semi_transparent_pixels": int(np.count_nonzero((alpha > 0) & (alpha < 255))),
        "opaque_pixels": int(np.count_nonzero(alpha == 255)),
        "has_true_alpha": bool(alpha.min() < 255 and alpha.max() > 0),
    }


def canvas_px_to_world(
    x: float,
    y: float,
    z: float,
    canvas_w: int,
    canvas_h: int,
    camera_dist: float = 4.0,
    frame_height: float = 2.4,
) -> tuple[float, float, float]:
    """Perspective-compensated placement so all Z-separated layers align pixel-exact at rest."""
    if z >= camera_dist - 0.15:
        raise ValueError(f"Layer z={z} is too close to camera at z={camera_dist}")
    scale = (camera_dist - z) / camera_dist
    wx = (x - canvas_w * 0.5) * (frame_height / canvas_h) * scale
    wy = (canvas_h * 0.5 - y) * (frame_height / canvas_h) * scale
    return (wx, wy, z)


@dataclass
class LayerRecord:
    id: str
    file: str
    bbox: tuple[int, int, int, int]
    z: float
    kind: str = "layer"
    visible: bool = True
    clip_to: str | None = None
    group: str | None = None

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "LayerRecord":
        bx = tuple(int(v) for v in raw["bbox"])
        if len(bx) != 4 or bx[2] <= bx[0] or bx[3] <= bx[1]:
            raise ValueError(f"Invalid bbox for layer {raw.get('id')}: {bx}")
        return cls(
            id=str(raw["id"]),
            file=str(raw["file"]),
            bbox=bx,  # type: ignore[arg-type]
            z=float(raw["z"]),
            kind=str(raw.get("kind", "layer")),
            visible=bool(raw.get("visible", True)),
            clip_to=raw.get("clip_to"),
            group=raw.get("group"),
        )

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "id": self.id,
            "file": self.file,
            "bbox": list(self.bbox),
            "visible": self.visible,
            "kind": self.kind,
            "z": round(self.z, 7),
        }
        if self.clip_to:
            d["clip_to"] = self.clip_to
        if self.group:
            d["group"] = self.group
        return d


@dataclass
class LayerManifest:
    character: str
    canvas: tuple[int, int]
    layers: list[LayerRecord]
    clips: dict[str, dict[str, Any]] = field(default_factory=dict)
    schema: int = 2
    orientation: str = "canvas xy origin upper left; L,R are viewer screen sides"

    @classmethod
    def load(cls, path: str | Path) -> "LayerManifest":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        canvas = (int(data["canvas"][0]), int(data["canvas"][1]))
        layers = [LayerRecord.from_dict(item) for item in data["layers"]]
        ids = [layer.id for layer in layers]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate layer IDs found in manifest")
        return cls(
            character=str(data.get("character", "Untitled")),
            canvas=canvas,
            layers=layers,
            clips=dict(data.get("clips", {})),
            schema=int(data.get("schema", 2)),
            orientation=str(data.get("orientation", cls.orientation)),
        )

    def save(self, path: str | Path) -> Path:
        payload = {
            "schema": self.schema,
            "character": self.character,
            "canvas": list(self.canvas),
            "orientation": self.orientation,
            "layers": [layer.to_dict() for layer in self.layers],
            "clips": self.clips,
        }
        return write_json(path, payload)

    def by_id(self) -> dict[str, LayerRecord]:
        return {layer.id: layer for layer in self.layers}

    def validate_files(self, root: str | Path) -> dict[str, Any]:
        root_dir = Path(root)
        w, h = self.canvas
        report: dict[str, Any] = {}
        for layer in self.layers:
            fp = root_dir / layer.file
            if not fp.is_file():
                raise FileNotFoundError(f"Missing layer image: {fp}")
            im = Image.open(fp)
            st = alpha_stats(im)
            bw = layer.bbox[2] - layer.bbox[0]
            bh = layer.bbox[3] - layer.bbox[1]
            if (im.width, im.height) != (bw, bh):
                raise ValueError(
                    f"Layer {layer.id} image size {(im.width, im.height)} != bbox size {(bw, bh)}"
                )
            if layer.bbox[0] < 0 or layer.bbox[1] < 0 or layer.bbox[2] > w or layer.bbox[3] > h:
                raise ValueError(f"Layer {layer.id} bbox {layer.bbox} exceeds canvas {(w, h)}")
            report[layer.id] = {
                "file": layer.file,
                "sha256": sha256_file(fp),
                **st,
            }
        return report
