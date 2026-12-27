"""Configuration schema for the universal Flow Card pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any


DEFAULT_OUTER_PX = [
    [53, 0], [1207, 0], [1260, 53], [1260, 1707],
    [1207, 1760], [53, 1760], [0, 1707], [0, 53],
]
DEFAULT_WINDOW_PX = [
    [147, 168], [1113, 168], [1171, 226], [1171, 1343],
    [1113, 1401], [147, 1401], [89, 1343], [89, 226],
]
DEFAULT_CENSUS = {
    "rear:crown": {"star": 3, "foil": 1, "glitter": 4},
    "rear:sides": {"star": 3, "foil": 4, "glitter": 9},
    "rear:basin": {"star": 2, "foil": 5, "glitter": 11},
    "front:crown": {"star": 0, "foil": 1, "glitter": 0},
    "front:sides": {"star": 1, "foil": 3, "glitter": 0},
    "front:basin": {"star": 1, "foil": 5, "glitter": 3},
}
DEFAULT_THEME = {
    "accent_primary": "#94354b",
    "accent_secondary": "#d5ad85",
    "foil_palette": [
        "#8b1832", "#a84862", "#ca8b9e", "#664c7c", "#7d8bb5",
        "#b8bbb8", "#e4cda6", "#b68160", "#85334d",
    ],
    "particle_tints_rear": [
        ["champagne", "f4c794"], ["warm_rose", "c7859a"],
        ["pearl", "f6dceb"], ["lilac", "aaa2d5"], ["ruby", "a75a74"],
    ],
    "particle_tints_front": [
        ["champagne", "e8bc8d"], ["warm_rose", "d597aa"],
        ["pearl", "eed3dc"], ["cool_lilac", "b2a8d7"],
    ],
    "web_colors_rgb": [
        "226,157,151", "247,221,157", "195,195,233", "239,231,217",
    ],
    "metal_titanium": "282f3c",
    "metal_nickel": "8594a8",
    "metal_lacquer": "222633",
    "metal_carbon": "202126",
}


@dataclass
class FlowCardSpec:
    slug: str
    title_en: str
    title_cn: str
    series: str = "COLLECTOR"
    code: str = "C—01"
    subtitle: str = "COLLECTOR EDITION"
    motto_cn: str = "光影随倾斜沉降"
    serial_label: str = "01  /  01"
    edition_tag: str = "EDITION 001"
    archive_label: str = "OPTICAL ARCHIVE"
    material_tag_top: str = "BLACK PEARL"
    material_tag_bottom: str = "LIQUID FOIL"
    blurb: str = "细碎珠光在透明夹层里随手势流动，面部保持纯净无遮挡，翻面可见独立背印与虹彩。"
    portrait_open: str = ""
    # Artwork sheets share portrait coordinates. Tooling plates use card UVs.
    depth_rear: str | None = None
    depth_front: str | None = None
    custom_border: str | None = None
    custom_back: str | None = None
    emboss_height: str | None = None
    portrait_half: str | None = None
    portrait_closed: str | None = None
    portrait_crop_region: list[int] | None = None
    portrait_scale: float = 1.0
    portrait_offset_px: list[int] = field(default_factory=lambda: [0, 0])
    face_center_px: list[float] = field(default_factory=lambda: [630.0, 560.0])
    face_radii_px: list[float] = field(default_factory=lambda: [290.0, 295.0])
    canvas_px: list[int] = field(default_factory=lambda: [1260, 1760])
    outer_px: list[list[int]] = field(default_factory=lambda: [list(p) for p in DEFAULT_OUTER_PX])
    window_px: list[list[int]] = field(default_factory=lambda: [list(p) for p in DEFAULT_WINDOW_PX])
    theme: dict[str, Any] = field(default_factory=lambda: dict(DEFAULT_THEME))
    particle_seed: int = 62197
    fps: int = 24
    duration_sec: int = 4
    sim_hz: int = 120
    census: dict[str, dict[str, int]] = field(default_factory=lambda: {k: dict(v) for k, v in DEFAULT_CENSUS.items()})
    render_resolution: list[int] = field(default_factory=lambda: [1120, 1400])
    cycles_samples: int = 35
    blink_frames_96: list[int] = field(default_factory=lambda: [21, 71])
    base_dir: Path = field(default_factory=Path.cwd)

    @property
    def has_blink(self) -> bool:
        return bool(self.portrait_half and self.portrait_closed)

    def resolve_path(self, rel_or_abs: str | None) -> Path | None:
        if not rel_or_abs:
            return None
        p = Path(rel_or_abs).expanduser()
        return p if p.is_absolute() else (self.base_dir / p).resolve()

    @classmethod
    def load(cls, path: str | Path) -> "FlowCardSpec":
        spec_path = Path(path).resolve()
        raw = json.loads(spec_path.read_text(encoding="utf-8"))
        theme = dict(DEFAULT_THEME)
        theme.update(raw.get("theme", {}))
        census = {k: dict(v) for k, v in DEFAULT_CENSUS.items()}
        census.update(raw.get("census", {}))
        return cls(
            slug=str(raw.get("slug", "custom_card")),
            title_en=str(raw["title_en"]),
            title_cn=str(raw["title_cn"]),
            series=str(raw.get("series", "COLLECTOR")),
            code=str(raw.get("code", "C—01")),
            subtitle=str(raw.get("subtitle", "COLLECTOR EDITION")),
            motto_cn=str(raw.get("motto_cn", "光影随倾斜沉降")),
            serial_label=str(raw.get("serial_label", "01  /  01")),
            edition_tag=str(raw.get("edition_tag", "EDITION 001")),
            archive_label=str(raw.get("archive_label", "OPTICAL ARCHIVE")),
            material_tag_top=str(raw.get("material_tag_top", "BLACK PEARL")),
            material_tag_bottom=str(raw.get("material_tag_bottom", "LIQUID FOIL")),
            blurb=str(raw.get("blurb", cls.blurb)),
            portrait_open=str(raw["portrait_open"]),
            depth_rear=raw.get("depth_rear"), depth_front=raw.get("depth_front"),
            custom_border=raw.get("custom_border"), custom_back=raw.get("custom_back"),
            emboss_height=raw.get("emboss_height"),
            portrait_half=raw.get("portrait_half"),
            portrait_closed=raw.get("portrait_closed"),
            portrait_crop_region=raw.get("portrait_crop_region"),
            portrait_scale=float(raw.get("portrait_scale", 1.0)),
            portrait_offset_px=[int(v) for v in raw.get("portrait_offset_px", [0, 0])],
            face_center_px=[float(v) for v in raw.get("face_center_px", [630.0, 560.0])],
            face_radii_px=[float(v) for v in raw.get("face_radii_px", [290.0, 295.0])],
            canvas_px=[int(v) for v in raw.get("canvas_px", [1260, 1760])],
            outer_px=[[int(x), int(y)] for x, y in raw.get("outer_px", DEFAULT_OUTER_PX)],
            window_px=[[int(x), int(y)] for x, y in raw.get("window_px", DEFAULT_WINDOW_PX)],
            theme=theme,
            particle_seed=int(raw.get("particle_seed", 62197)),
            fps=int(raw.get("fps", 24)),
            duration_sec=int(raw.get("duration_sec", 4)),
            sim_hz=int(raw.get("sim_hz", 120)),
            census=census,
            render_resolution=[int(v) for v in raw.get("render_resolution", [1120, 1400])],
            cycles_samples=int(raw.get("cycles_samples", 35)),
            blink_frames_96=[int(v) for v in raw.get("blink_frames_96", [21, 71])],
            base_dir=spec_path.parent,
        )
