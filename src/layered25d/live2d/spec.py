"""Rig and performance specification schema for generic 2.5D Live2D puppets."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any


@dataclass
class HairStrandSpec:
    layer_id: str
    anchors_px: list[list[float]]  # [[root_x, root_y], [mid_x, mid_y], [tip_x, tip_y]]
    frequency_hz: float = 1.8
    damping_ratio: float = 0.65
    inertia_coupling: float = 0.82
    gust_deg: float = 0.95
    phase: float = 0.0

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "HairStrandSpec":
        anchors = [[float(p[0]), float(p[1])] for p in raw["anchors_px"]]
        if len(anchors) != 3:
            raise ValueError(f"Hair strand {raw.get('layer_id')} requires 3 anchor points [root, mid, tip]")
        return cls(
            layer_id=str(raw["layer_id"]),
            anchors_px=anchors,
            frequency_hz=float(raw.get("frequency_hz", 1.8)),
            damping_ratio=float(raw.get("damping_ratio", 0.65)),
            inertia_coupling=float(raw.get("inertia_coupling", 0.82)),
            gust_deg=float(raw.get("gust_deg", 0.95)),
            phase=float(raw.get("phase", 0.0)),
        )


@dataclass
class PuppetRigSpec:
    slug: str
    title: str
    manifest_path: str
    camera_dist: float = 4.0
    frame_height: float = 2.4
    fps: int = 30
    sim_hz: int = 120
    idle_frames: int = 180
    render_resolution: list[int] = field(default_factory=lambda: [1080, 1920])
    neck_px: list[float] = field(default_factory=lambda: [836.0, 676.0])
    head_px: list[float] = field(default_factory=lambda: [834.0, 624.0])
    chest_px: list[float] = field(default_factory=lambda: [824.0, 856.0])
    shoulders_px: list[float] = field(default_factory=lambda: [823.0, 709.0])
    body_cutoff_y: float = 1370.0
    hair_strands: list[HairStrandSpec] = field(default_factory=list)
    psd_groups: dict[str, list[str]] = field(default_factory=dict)
    backdrop_color_top: list[int] = field(default_factory=lambda: [28, 18, 38])
    backdrop_color_bottom: list[int] = field(default_factory=lambda: [8, 6, 14])
    voiced_camera_crop: dict[str, float] = field(
        default_factory=lambda: {"start_h": 1910.0, "end_h": 1680.0, "cx": 794.0, "headroom_offset": -95.0}
    )
    idle_camera_crop: dict[str, float] = field(
        default_factory=lambda: {"h": 2440.0, "cx": 797.0, "headroom_offset": -72.0}
    )
    audio_timing_path: str | None = None
    audio_mix_path: str | None = None
    voice_wav_path: str | None = None
    dialogue_text: str | None = None
    # Art-directed profile in source-relative units. Existing V1 specs remain valid.
    performance: dict[str, float] = field(default_factory=dict)
    base_dir: Path = field(default_factory=Path.cwd)

    def resolve_path(self, rel_or_abs: str | None) -> Path | None:
        if not rel_or_abs:
            return None
        p = Path(rel_or_abs).expanduser()
        return p if p.is_absolute() else (self.base_dir / p).resolve()

    @classmethod
    def load(cls, path: str | Path) -> "PuppetRigSpec":
        spec_path = Path(path).resolve()
        raw = json.loads(spec_path.read_text(encoding="utf-8"))
        return cls(
            slug=str(raw.get("slug", "puppet")),
            title=str(raw.get("title", "2.5D Puppet")),
            manifest_path=str(raw["manifest_path"]),
            camera_dist=float(raw.get("camera_dist", 4.0)),
            frame_height=float(raw.get("frame_height", 2.4)),
            fps=int(raw.get("fps", 30)),
            sim_hz=int(raw.get("sim_hz", 120)),
            idle_frames=int(raw.get("idle_frames", 180)),
            render_resolution=[int(v) for v in raw.get("render_resolution", [1080, 1920])],
            neck_px=[float(v) for v in raw.get("neck_px", [836.0, 676.0])],
            head_px=[float(v) for v in raw.get("head_px", [834.0, 624.0])],
            chest_px=[float(v) for v in raw.get("chest_px", [824.0, 856.0])],
            shoulders_px=[float(v) for v in raw.get("shoulders_px", [823.0, 709.0])],
            body_cutoff_y=float(raw.get("body_cutoff_y", 1370.0)),
            hair_strands=[HairStrandSpec.from_dict(s) for s in raw.get("hair_strands", [])],
            psd_groups=dict(raw.get("psd_groups", {})),
            backdrop_color_top=[int(v) for v in raw.get("backdrop_color_top", [28, 18, 38])],
            backdrop_color_bottom=[int(v) for v in raw.get("backdrop_color_bottom", [8, 6, 14])],
            voiced_camera_crop=dict(raw.get("voiced_camera_crop", {"start_h": 1910.0, "end_h": 1680.0, "cx": 794.0, "headroom_offset": -95.0})),
            idle_camera_crop=dict(raw.get("idle_camera_crop", {"h": 2440.0, "cx": 797.0, "headroom_offset": -72.0})),
            audio_timing_path=raw.get("audio_timing_path"),
            audio_mix_path=raw.get("audio_mix_path"),
            voice_wav_path=raw.get("voice_wav_path"),
            dialogue_text=raw.get("dialogue_text"),
            performance={str(k): float(v) for k,v in raw.get("performance", {}).items()},
            base_dir=spec_path.parent,
        )
