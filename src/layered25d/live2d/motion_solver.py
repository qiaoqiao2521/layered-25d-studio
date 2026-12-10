"""120 Hz N-strand damped hair inertia solver and performance/idle choreography."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from scipy.interpolate import CubicSpline

from ..core.manifest import write_json
from .performance import blink_amount, coarticulate
from .spec import HairStrandSpec, PuppetRigSpec


def _head_curve(mode: str, t: np.ndarray, duration: float, beats: list[tuple[float, float]]) -> np.ndarray:
    if mode == "idle":
        phase = t * 2.0 * np.pi / max(duration, 1e-3)
        return np.deg2rad(
            np.array([1.38, 1.75, 1.28]) * np.stack(
                (
                    1.53 * np.sin(phase * 2.0) * (0.83 + 0.17 * np.cos(phase)),
                    2.88 * np.sin(phase),
                    1.44 * np.sin(phase) * (0.79 + 0.20 * np.sin(phase)),
                ),
                axis=-1,
            )
        )
    kx = np.array([0.0, 0.105, 0.218, 0.306, 0.39, 0.485, 0.57, 0.68, 0.79, 0.88, 1.0]) * duration
    ys = np.array(
        [
            (0.0, 0.0, 0.0), (-0.4, 1.28, 1.05), (-1.25, 3.25, 1.75), (-0.18, 1.75, -0.61),
            (0.9, -1.3, -1.45), (2.02, -3.65, -1.91), (1.1, -2.1, -0.58), (-1.3, 0.65, 0.5),
            (-2.1, 3.60, 1.58), (-0.8, 1.85, 0.72), (0.0, 0.55, 0.10),
        ]
    )
    ctrl = CubicSpline(kx, ys, axis=0, bc_type="clamped")(t)
    for tick, amp in beats:
        pulse = np.exp(-((t - tick) / 0.145) ** 2)
        ctrl[:, 0] += 0.25 * amp * pulse
        ctrl[:, 2] += 0.30 * amp * pulse
    ctrl = np.clip(ctrl, -np.array([2.5, 4.0, 2.0]), np.array([2.5, 4.0, 2.0]))
    ctrl[0] = 0.0
    return np.deg2rad(ctrl * np.array([1.45, 1.70, 1.28]))


def _solve_strand(head: np.ndarray, mode: str, strand: HairStrandSpec, sim_hz: int, fps: int, wind_gain: float = 2.35) -> np.ndarray:
    dt = 1.0 / sim_hz
    stride = sim_hz // fps
    w = 2.0 * np.pi * strand.frequency_hz
    n = len(head)
    if mode == "idle":
        before = np.vstack([head[:-1], head[:-1]])
    else:
        before = np.repeat(head[[0]], sim_hz, axis=0)
    cur = np.vstack((before, head))
    ts = (np.arange(len(cur)) - len(before)) / float(sim_hz)
    acc = np.gradient(np.gradient(cur, dt, axis=0), dt, axis=0)
    v = np.zeros(3)
    x = np.zeros(3)
    out = np.empty_like(cur)
    phi = strand.phase
    amp_rad = math.radians(strand.gust_deg) * wind_gain
    for j, tm in enumerate(ts):
        air = amp_rad * np.array(
            [
                0.36 * math.sin(2 * math.pi * tm / 3.0 + phi),
                0.19 * math.sin(2 * math.pi * tm / 6.0 + phi * 0.8),
                math.sin(2 * math.pi * tm / 6.0 + phi) + 0.23 * math.sin(2 * math.pi * tm / 2.0 + 1.4 * phi),
            ]
        )
        drive = -strand.inertia_coupling * acc[j] * np.array([0.76, 0.8, 1.2]) + (w * w) * air
        v += (drive - 2.0 * strand.damping_ratio * w * v - (w * w) * x) * dt
        x += v * dt
        out[j] = x
    sol = out[-n:].copy()
    sol -= sol[[0]]
    if mode == "idle":
        sol -= np.linspace(0.0, 1.0, len(sol))[:, None] * sol[[-1]]
    return sol[::stride]


def solve_motions(
    spec: PuppetRigSpec,
    out_dir: str | Path,
    *,
    timing_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate motion_voiced.json (when timing exists), motion_idle.json, and physics.json."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    fps = spec.fps
    sim_hz = spec.sim_hz
    stride = sim_hz // fps

    if timing_data is None and spec.audio_timing_path:
        tp = spec.resolve_path(spec.audio_timing_path)
        if tp and tp.is_file():
            timing_data = json.loads(tp.read_text(encoding="utf-8"))

    modes: list[tuple[str, int]] = []
    if timing_data and timing_data.get("frames"):
        modes.append(("voiced", len(timing_data["frames"])))
    modes.append(("idle", spec.idle_frames))

    physics_receipt: dict[str, Any] = {}
    vc = spec.voiced_camera_crop
    ic = spec.idle_camera_crop

    for mode, n_frames in modes:
        dur = n_frames / float(fps)
        t = np.arange(n_frames * stride + 1) / float(sim_hz)
        u = np.linspace(0.0, 1.0, n_frames + 1)
        voice_rows = timing_data["frames"] if (mode == "voiced" and timing_data) else []
        rms = np.array([float(z.get("rms", 0.0)) for z in voice_rows] + [0.0]) if voice_rows else np.zeros(n_frames + 1)
        energy = np.array([float(z.get("energy", z.get("rms", 0.0))) for z in voice_rows] + [0.0]) if voice_rows else np.zeros(n_frames + 1)

        beats: list[tuple[float, float]] = []
        if mode == "voiced" and timing_data:
            for seg in timing_data.get("segments", []):
                lo = min(n_frames - 1, max(0, round(float(seg["start"]) * fps)))
                hi = min(n_frames, max(lo + 1, round(float(seg["end"]) * fps)))
                pk = lo + int(np.argmax(energy[lo:hi]))
                beats.append((pk / float(fps), float(energy[pk])))

        head = _head_curve(mode, t, dur, beats)
        head *= float(spec.performance.get("head_gain",1.0))
        sols = {s.layer_id: _solve_strand(head, mode, s, sim_hz, fps,
                spec.performance.get("wind_gain",2.35)) for s in spec.hair_strands}

        if mode == "idle":
            blink_t = [dur * 0.21, dur * 0.73]
        else:
            blink_t = [dur * p for p in (0.08, 0.24, 0.40, 0.58, 0.77, 0.93)]
            for j, q in enumerate(blink_t):
                ix = np.arange(max(4, int(q * fps) - 4), min(n_frames - 4, int(q * fps) + 5))
                if len(ix):
                    blink_t[j] = float(ix[int(np.argmin(rms[ix]))]) / float(fps)

        poses: list[dict[str, Any]] = []
        for i in range(n_frames + 1):
            sec = i / float(fps)
            v = float(u[i])
            sq = 2.0 * math.pi * v
            if mode == "voiced":
                z = voice_rows[min(i, n_frames - 1)]
                vis = str(z.get("viseme", "REST")).upper()
                mouth = vis.lower() if (vis in "AEIOU" and len(vis) == 1 and z.get("speech", False)) else "closed"
                if i == n_frames:
                    mouth = "closed"
                if 0.80 < v < 0.93 and mouth == "closed":
                    mouth = "smirk"
                mouth_open = float(z.get("mouth_open", 0.0)) if mouth not in ("closed", "smirk") else 0.0
                bl = "serious" if (0.23 < v < 0.34 or 0.37 < v < 0.52) else ("raised" if 0.59 < v < 0.74 else "neutral")
                br = "serious" if (0.25 < v < 0.33 or 0.39 < v < 0.51) else ("raised" if 0.61 < v < 0.65 else "neutral")
                breath = 0.37 * (0.5 - 0.5 * math.cos(sec * math.pi * 0.57)) + 0.63 * float(z.get("breath", 0.0))
                gaze = (4.2 * math.sin(sq + 0.09) * math.sin(math.pi * v) + 0.7 * math.sin(3 * sq), 1.45 * math.sin(sq * 2) * math.sin(math.pi * v))
                orbit = math.radians(2.0) * math.sin(sq)
                hcrop = vc["start_h"] - (vc["start_h"] - vc["end_h"]) * (3 * v * v - 2 * v ** 3)
                cx = vc["cx"] + 6.0 * math.sin(sq)
                cy = hcrop * 0.5 + vc["headroom_offset"] + 3.0 * math.sin(sq)
            else:
                mouth = "smirk" if int(n_frames * 0.79) <= i <= int(n_frames * 0.89) else "closed"
                mouth_open = 0.0
                bl = "raised" if int(n_frames * 0.68) <= i <= int(n_frames * 0.76) else "neutral"
                br = "raised" if int(n_frames * 0.31) <= i <= int(n_frames * 0.38) else "neutral"
                breath = 0.5 - 0.5 * math.cos(2.0 * sq)
                gaze = (2.45 * math.sin(sq) + 0.41 * math.sin(sq * 3), 1.12 * math.sin(2 * sq))
                orbit = 0.0
                hcrop = ic["h"]
                cx = ic["cx"]
                cy = hcrop * 0.5 + ic["headroom_offset"]

            if i == 0:
                breath = 0.0
                mouth = "closed"
                mouth_open = 0.0
                gaze = (0.0, 0.0)
                bl = br = "neutral"

            closure = blink_amount(sec, blink_t)
            look = np.asarray(gaze, dtype=float)
            # Saccade settling: small transient overshoot after a blink, on both eyes.
            age = min((sec - peak for peak in blink_t if sec >= peak), default=10.0)
            recoil = math.exp(-age / .095) * math.sin(age * math.tau / .17)
            look += np.array([1.25 * recoil, 0.75 * recoil + 1.15 * closure])
            eye_class = "closed" if closure >= .97 else ("half" if closure >= .25 else "open")
            poses.append(
                {
                    "f": i,
                    "time": round(sec, 5),
                    "head": head[i * stride].tolist(),
                    "breath": float(breath),
                    "eye": [eye_class, eye_class], "blink": closure,
                    "brow": [bl, br],
                    "mouth": mouth,
                    "mouth_open": float(mouth_open),
                    "gaze_px": [float(look[0]), float(look[1])],
                    "rms": float(rms[i]),
                    "hair": {k: arr[i].tolist() for k, arr in sols.items()},
                    "orbit": float(orbit),
                    "camera_source_view": [float(cx), float(cy), float(hcrop)],
                }
            )

        coarticulate(poses, fps)
        # Curvature travels along the strand: spring position at the middle,
        # a lower-pass delayed follow-through at the free tip, independent of the root.
        for strand in spec.hair_strands:
            key = strand.layer_id
            mid = np.asarray([p["hair"][key] for p in poses])
            tau = 1 / (math.tau * max(.4, strand.frequency_hz))
            keep = math.exp(-1 / (fps * tau))
            # Warm up from an entire cycle for seamless idle derivatives.
            seq = np.concatenate((mid[:-1], mid), axis=0) if mode == "idle" else mid
            prev = seq[0].copy()
            delayed = []
            for v0 in seq:
                prev = keep * prev + (1-keep)*v0
                delayed.append(prev.copy())
            tip = np.asarray(delayed[-len(mid):])
            tip -= tip[0].copy()
            for p,val in zip(poses,tip):
                p.setdefault("hair_tip",{})[key] = val.tolist()
        if mode == "idle":
            poses[-1] = {**poses[0], "f": n_frames, "time": round(dur, 5)}

        idx = range(1, n_frames - 1)
        qa: dict[str, int] = {
            "neutral": 0,
            "closed_eye": next((i for i in idx if poses[i]["eye"] == ["closed", "closed"]), 1),
            "brow_asymmetric": next((i for i in idx if poses[i]["brow"] == ["raised", "neutral"]), 1),
            "tilt": max(idx, key=lambda i: float(np.linalg.norm(np.array(poses[i]["head"]) * [0.7, 0.3, 1.8]))),
            "orbit_L": max(1, n_frames // 4),
            "orbit_R": max(1, (3 * n_frames) // 4),
        }
        if sols:
            qa["hair_peak"] = max(idx, key=lambda i: max(float(np.linalg.norm(v)) for v in poses[i]["hair"].values()))
        if mode == "voiced":
            qa["mouth_a"] = max(idx, key=lambda i: poses[i]["mouth_open"] if poses[i]["mouth"] == "a" else -1.0)

        write_json(
            out / f"motion_{mode}.json",
            {"mode": mode, "frames": n_frames, "fps": fps, "seconds": dur, "poses": poses, "qa_frames": qa},
            compact=True,
        )
        physics_receipt[mode] = {
            s.layer_id: {
                "frequency_hz": s.frequency_hz,
                "damping_ratio": s.damping_ratio,
                "inertia_coupling": s.inertia_coupling,
                "gust_deg": s.gust_deg,
                "peak_deg": float(np.rad2deg(np.linalg.norm(sols[s.layer_id], axis=1)).max()),
                "peak_frame": int(np.linalg.norm(sols[s.layer_id], axis=1).argmax()),
                "integration_hz": sim_hz,
                "output_fps": fps,
            }
            for s in spec.hair_strands
        }

    write_json(out / "physics.json", physics_receipt)
    return physics_receipt
