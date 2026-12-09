"""120 Hz dual-chamber damped fluid particle solver with SDF containment & face avoidance."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from ..core.manifest import write_json
from .spec import FlowCardSpec


SIZES = {
    "rear": {"star": (0.0185, 0.037), "foil": (0.018, 0.049), "glitter": (0.009, 0.016)},
    "front": {"star": (0.015, 0.021), "foil": (0.014, 0.031), "glitter": (0.0089, 0.013)},
}
LAYER_DEPTH = {"rear": [0.079, 0.100], "front": [0.128, 0.135]}


def _pose_deg(t: np.ndarray) -> np.ndarray:
    return np.stack(
        [
            21.1 * np.sin(t) + 2.7 * np.sin(2 * t),
            20.45 * np.sin(2 * t) - 4.35 * np.sin(t),
            3.25 * np.sin(t) - 1.95 * np.sin(2 * t),
        ],
        axis=-1,
    )


def _projected_gravity(pose_deg: np.ndarray) -> np.ndarray:
    x, y, _ = np.deg2rad(pose_deg).T
    return 9.81 * np.stack([np.sin(y), -np.sin(x) * np.cos(y), -np.cos(x) * np.cos(y)], axis=-1)


def _wall_sdf(p: np.ndarray, wall: dict[str, Any]) -> np.ndarray:
    q = np.abs(p[..., :2] - wall["center_xy"]) - np.asarray(wall["half_xy"]) + wall["radius"]
    return np.linalg.norm(np.maximum(q, 0.0), axis=-1) + np.minimum(np.max(q, axis=-1), 0.0) - wall["radius"]


def _face_distance(p: np.ndarray, face: dict[str, Any], layer: str) -> np.ndarray:
    r = np.asarray(face[f"{layer}_radii"])
    return (np.linalg.norm((p[..., :2] - face["center_xy"]) / r, axis=-1) - 1.0) * float(r.min())


def bake_particles(spec: FlowCardSpec, out_dir: str | Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Solve periodic 120 Hz damped fluid trajectories and write art/particles.json + qa receipt."""
    root = Path(out_dir)
    art_dir = root / "art"
    qa_dir = root / "qa"
    art_dir.mkdir(parents=True, exist_ok=True)
    qa_dir.mkdir(parents=True, exist_ok=True)

    hz = spec.sim_hz
    fps = spec.fps
    period = spec.duration_sec
    if hz % fps != 0:
        raise ValueError(f"sim_hz ({hz}) must be divisible by fps ({fps})")
    step_stride = hz // fps
    n_steps = hz * period
    out_frames = fps * period + 1
    dt = 1.0 / hz
    t_sim = 2.0 * np.pi * np.arange(n_steps) / n_steps

    w_px, h_px = spec.canvas_px
    fx_px, fy_px = spec.face_center_px
    frx_px, fry_px = spec.face_radii_px
    # Convert card canvas pixel ellipse to card-local world coordinates (2.52 x 3.52).
    fcx = (fx_px / w_px) * 2.52 - 1.26
    fcy = 1.76 - (fy_px / h_px) * 3.52
    rx_w = (frx_px / w_px) * 2.52
    ry_w = (fry_px / h_px) * 3.52

    wall = {"center_xy": [0.0, 0.225], "half_xy": [1.08, 1.295], "radius": 0.16, "additional_guard": 0.013}
    face = {
        "center_xy": [round(fcx, 5), round(fcy, 5)],
        "rear_radii": [round(rx_w * 0.76, 5), round(ry_w * 0.84, 5)],
        "front_radii": [round(rx_w * 0.84, 5), round(ry_w * 0.92, 5)],
        "additional_guard": 0.024,
    }

    grav = _projected_gravity(_pose_deg(t_sim))
    grav[:, 2] -= grav[:, 2].mean()

    def sample_candidates(rng: np.random.Generator, layer: str, zone: str, kind: str, count_c: int) -> dict[str, Any]:
        ru = lambda lo, hi: rng.uniform(lo, hi, count_c)
        ph = ru(0, 2 * np.pi)
        off = ru(0, 2 * np.pi)
        swing = ru(-np.pi, np.pi)
        if zone == "crown":
            x = ru(-0.88, 0.88)
            y = ru(1.02, 1.375)
        elif zone == "sides":
            x = ru(0.62, 0.923) * rng.choice([-1, 1], count_c)
            y = ru(-0.26, 1.015)
        else:
            x = ru(-0.918, 0.918)
            y = ru(-0.865, -0.19)
        zb = ru(0.0815, 0.0975) if layer == "rear" else ru(0.1295, 0.1336)
        ax = ru(0.072, 0.188) * (1.0 if kind != "glitter" else 1.17)
        ay = ru(0.052, 0.155)
        pmult = rng.choice([1, 1, 1, 2, 2, 3], count_c, p=[0.23, 0.17, 0.16, 0.20, 0.17, 0.07])
        direction = rng.choice([-1, 1], count_c)
        move = t_sim[:, None] * (pmult * direction)[None, :] + ph
        u = ax * (np.cos(move) + 0.12 * np.cos(2 * move + off))
        v = ay * (np.sin(move) + 0.14 * np.sin(2 * move - off))
        cs, sn = np.cos(swing), np.sin(swing)
        tgt = np.stack(
            [x + u * cs - v * sn, y + u * sn + v * cs, zb + np.sin(t_sim[:, None] + off) * ru(0.00042, 0.00146)],
            axis=-1,
        )

        gain = {"star": (0.84, 1.09), "foil": (0.67, 0.91), "glitter": (1.04, 1.37)}[kind]
        omega = 2 * np.pi * ru(*gain)
        damping = ru(0.71, 1.05)
        inertia = ru(0.44, 0.69) if layer == "rear" else ru(0.47, 0.80)
        drift = ru(0.18, 0.58)
        mdrag = (2 * damping * omega)[None, :, None]
        stiff = (omega ** 2)[None, :, None]
        d_tgt = (np.roll(tgt, -1, axis=0) - np.roll(tgt, 1, axis=0)) / (2 * dt)
        tilt = grav[:, None, :] * inertia[None, :, None] * np.array([1.0, 1.0, 0.004])[None, None, :]
        force = stiff * tgt + mdrag * drift[None, :, None] * d_tgt + tilt

        p = tgt[0].copy()
        vel = np.zeros_like(p)
        saved = np.empty_like(tgt)
        vs = np.empty_like(tgt)
        for cycle in range(12):
            if cycle == 11:
                q0 = p.copy()
                v0 = vel.copy()
            for i in range(n_steps):
                if cycle == 11:
                    saved[i] = p
                    vs[i] = vel
                vel += dt * (force[i] - stiff[0] * p - mdrag[0] * vel)
                p += dt * vel
        ends = np.vstack([np.max(np.abs(p - q0), axis=1), np.max(np.abs(vel - v0), axis=1)])
        pos = np.concatenate([saved, p[None]], axis=0)
        vel_out = np.concatenate([vs, vel[None]], axis=0)
        scale = ru(*SIZES[layer][kind])
        wall_m = np.min(-_wall_sdf(pos, wall), axis=0) - scale - wall["additional_guard"]
        face_m = np.min(_face_distance(pos, face, layer), axis=0) - scale - face["additional_guard"]
        za, zb_lim = LAYER_DEPTH[layer]
        zclear = np.min(np.minimum(pos[:, :, 2] - za, zb_lim - pos[:, :, 2]), axis=0)
        motion = np.linalg.norm(np.ptp(pos[:, :, :2], axis=0), axis=-1)
        return {
            "pos": pos,
            "vel": vel_out,
            "scale": scale,
            "wall": wall_m,
            "face": face_m,
            "zclear": zclear,
            "motion": motion,
            "ends": ends,
            "hz": omega / (2 * np.pi),
            "damping": damping,
            "phase": ph,
            "inertia": inertia,
        }

    rng = np.random.default_rng(spec.particle_seed)
    tints = {
        "rear": spec.theme["particle_tints_rear"],
        "front": spec.theme["particle_tints_front"],
    }
    style_op = {"star": 0.93, "foil": 0.62, "glitter": 0.70}
    ix = np.arange(0, n_steps + 1, step_stride)
    period_t = np.linspace(0.0, 2.0 * np.pi, out_frames)

    particles: list[dict[str, Any]] = []
    placed: list[tuple[np.ndarray, float, str]] = []
    audit: dict[str, Any] = {}

    for key, kinds in spec.census.items():
        layer, zone = key.split(":")
        for kind, count in kinds.items():
            if count <= 0:
                continue
            can = sample_candidates(rng, layer, zone, kind, max(240, count * 64))
            ok = (
                (can["wall"] > 0.002)
                & (can["face"] > 0.002)
                & (can["zclear"] > 0.00015)
                & (can["motion"] > 0.14)
                & (can["motion"] < 0.65)
            )
            if not ok.any():
                # Relax motion lower bound slightly for unusually large face guards
                ok = (can["wall"] > 0.001) & (can["face"] > 0.001) & (can["zclear"] > 0.0001)
            if not ok.any():
                raise RuntimeError(f"No valid particle trajectories for {layer}:{zone}:{kind}")
            chosen: list[int] = []
            for j in range(count):
                best_score = -np.inf
                best_idx = None
                for i in np.flatnonzero(ok):
                    if int(i) in chosen:
                        continue
                    p = can["pos"][:, i]
                    r = float(can["scale"][i])
                    same = [(p0, r0) for p0, r0, l0 in placed if l0 == layer]
                    if same:
                        dist = np.array([np.linalg.norm((p - p0)[:, :2], axis=-1).min() - 0.78 * (r + r0) for p0, r0 in same])
                        sampled = np.array([np.linalg.norm((p - p0)[::60, :2], axis=-1).mean() for p0, r0 in same])
                        pad = float(dist.min())
                        spacing = float(sampled.min())
                    else:
                        pad = 1.0
                        spacing = 1.0
                    if pad < 0.005:
                        continue
                    score = (
                        0.54 * min(spacing, 0.36)
                        + 0.36 * min(pad, 0.2)
                        + 0.12 * min(float(can["wall"][i]), 0.18)
                        + 0.06 * min(float(can["face"][i]), 0.19)
                        + 0.13 * min(float(can["motion"][i]), 0.43)
                    )
                    if score > best_score:
                        best_score = score
                        best_idx = int(i)
                if best_idx is None:
                    raise RuntimeError(f"Could not place spaced particle {layer}:{zone}:{kind} #{j}")
                chosen.append(best_idx)
                p = can["pos"][:, best_idx]
                v = can["vel"][:, best_idx]
                r = float(can["scale"][best_idx])
                placed.append((p, r, layer))

                tag = f"{layer[0].upper()}{len(particles) + 1:02d}"
                th = float(rng.uniform(0.0, 360.0))
                phi = float(can["phase"][best_idx])
                angle = th + rng.uniform(10, 45) * np.sin(period_t + phi) + rng.uniform(3, 16) * np.sin(2 * period_t - phi)
                angle3 = np.stack(
                    [
                        rng.uniform(21, 58) * np.sin(period_t + phi),
                        rng.uniform(18, 58) * np.sin(2 * period_t + phi),
                        angle,
                    ],
                    axis=-1,
                )
                tint_name, tint_hex = tints[layer][int(rng.integers(len(tints[layer])))]
                particles.append(
                    {
                        "id": tag,
                        "layer": layer,
                        "kind": kind,
                        "zone": zone,
                        "scale": round(r, 8),
                        "tint": tint_name,
                        "rgb": tint_hex,
                        "opacity_hint": round(style_op[kind] * (0.84 if layer == "front" else 0.91), 5),
                        "positions": np.round(p[ix], 8).tolist(),
                        "velocities": np.round(v[ix], 8).tolist(),
                        "euler_deg": np.round(angle3, 7).tolist(),
                    }
                )
                audit[tag] = {
                    "spring_hz": float(can["hz"][best_idx]),
                    "damping_ratio": float(can["damping"][best_idx]),
                    "p_closure_error": float(can["ends"][0, best_idx]),
                    "v_closure_error": float(can["ends"][1, best_idx]),
                    "min_wall_margin": float(can["wall"][best_idx]),
                    "min_face_margin": float(can["face"][best_idx]),
                    "min_z_margin": float(can["zclear"][best_idx]),
                }

    pose = _pose_deg(np.linspace(0.0, 2.0 * np.pi, out_frames)).round(8)
    data = {
        "schema": "layered25d.flowcard.particles@1",
        "frames": out_frames,
        "fps": fps,
        "render_from": 1,
        "render_through": out_frames - 1,
        "duration_sec": period,
        "simulation_rate_hz": hz,
        "seed": spec.particle_seed,
        "pose_deg": pose.tolist(),
        "bounds": {"window": wall, "face": face, "depth": LAYER_DEPTH},
        "particles": particles,
    }
    max_p_err = max(v["p_closure_error"] for v in audit.values())
    max_v_err = max(v["v_closure_error"] for v in audit.values())
    min_face = min(v["min_face_margin"] for v in audit.values())
    min_wall = min(v["min_wall_margin"] for v in audit.values())
    trace = {
        "particle_count": len(particles),
        "frames_native": out_frames,
        "integration_steps_per_period": n_steps,
        "max_position_closure_error": max_p_err,
        "max_velocity_closure_error": max_v_err,
        "min_face_margin_120hz": min_face,
        "min_wall_margin_120hz": min_wall,
        "pass": bool(max_p_err < 1e-4 and min_face > 0 and min_wall > 0),
        "per_particle": audit,
    }
    if not trace["pass"]:
        raise RuntimeError(f"Particle bake failed QA gate: {trace}")
    write_json(art_dir / "particles.json", data, compact=True)
    write_json(qa_dir / "particles_integrator.json", trace)
    return data, trace
