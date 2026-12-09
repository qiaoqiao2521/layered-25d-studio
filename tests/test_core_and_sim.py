"""Unit tests for core math, depth/normal codec, PSD roundtrip, audio visemes, and 120 Hz physics."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image, ImageDraw
from scipy.io import wavfile

from layered25d.core.manifest import LayerManifest, LayerRecord, alpha_stats, canvas_px_to_world
from layered25d.flowcard.particle_sim import bake_particles
from layered25d.flowcard.spec import FlowCardSpec
from layered25d.live2d.audio_viseme import build_audio_timing
from layered25d.live2d.motion_solver import solve_motions
from layered25d.live2d.psd_codec import package_and_verify_psd
from layered25d.live2d.spec import HairStrandSpec, PuppetRigSpec
from layered25d.preview.depth_codec import derive_normal_from_depth, is_rainbow_depth, normalize_depth_map


def _make_rainbow_depth(w: int = 256, h: int = 256) -> Image.Image:
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r = np.hypot((xx - w * 0.5) / (w * 0.45), (yy - h * 0.5) / (h * 0.45))
    # Hue from 0.0 (red=near center) to 0.68 (blue=far edge)
    hue = np.clip(r * 0.68, 0.0, 0.68)
    s, v = 0.92, 0.95
    i = np.floor(hue * 6.0).astype(int)
    f = hue * 6.0 - i
    p, q, t = v * (1 - s), v * (1 - f * s), v * (1 - (1 - f) * s)
    rgb = np.zeros((h, w, 3), dtype=np.float32)
    for k, (r1, g1, b1) in enumerate([(v, t, p), (q, v, p), (p, v, t), (p, q, v), (t, p, v), (v, p, q)]):
        m = (i % 6) == k
        rgb[m, 0] = r1[m] if isinstance(r1, np.ndarray) else r1
        rgb[m, 1] = g1[m] if isinstance(g1, np.ndarray) else g1
        rgb[m, 2] = b1[m] if isinstance(b1, np.ndarray) else b1
    return Image.fromarray(np.uint8(np.clip(rgb * 255, 0, 255)), "RGB")


class CoreAndSimTests(unittest.TestCase):
    def test_depth_rainbow_decode_and_normal_derivation(self) -> None:
        rb = _make_rainbow_depth(192, 192)
        self.assertTrue(is_rainbow_depth(rb))
        gray, meta = normalize_depth_map(rb)
        self.assertTrue(meta["detected_rainbow"])
        arr = np.asarray(gray, dtype=np.float32)
        # Center (near) must be brighter than corner (far)
        self.assertGreater(float(arr[96, 96]), float(arr[8, 8]) + 120.0)
        nrm = derive_normal_from_depth(gray, strength=6.0)
        narr = np.asarray(nrm, dtype=np.float32)
        # Center flat peak should point almost straight +Z (B > 235)
        self.assertGreater(float(narr[96, 96, 2]), 235.0)
        # Left slope faces -X -> R < 122; right slope faces +X -> R > 133
        self.assertLess(float(narr[96, 48, 0]), 122.0)
        self.assertGreater(float(narr[96, 144, 0]), 133.0)

    def test_perspective_projection_compensation(self) -> None:
        p_near = canvas_px_to_world(400, 300, 0.25, 1000, 1500, camera_dist=4.0, frame_height=2.4)
        p_far = canvas_px_to_world(400, 300, -0.25, 1000, 1500, camera_dist=4.0, frame_height=2.4)
        # Perspective screen coordinates x / (D - z) must match identically
        self.assertAlmostEqual(p_near[0] / (4.0 - p_near[2]), p_far[0] / (4.0 - p_far[2]), places=9)
        self.assertAlmostEqual(p_near[1] / (4.0 - p_near[2]), p_far[1] / (4.0 - p_far[2]), places=9)

    def test_psd_roundtrip_and_clipping(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            parts = root / "art" / "parts"
            parts.mkdir(parents=True)

            body = Image.new("RGBA", (120, 160), (0, 0, 0, 0))
            ImageDraw.Draw(body).ellipse((10, 10, 110, 150), fill=(90, 40, 60, 255))
            body.save(parts / "body.png")

            sclera = Image.new("RGBA", (40, 24), (0, 0, 0, 0))
            ImageDraw.Draw(sclera).ellipse((2, 2, 38, 22), fill=(250, 248, 245, 255))
            sclera.save(parts / "sclera_L.png")

            iris = Image.new("RGBA", (24, 24), (0, 0, 0, 0))
            ImageDraw.Draw(iris).ellipse((2, 2, 22, 22), fill=(220, 160, 40, 255))
            iris.save(parts / "iris_L.png")

            manifest = LayerManifest(
                character="Synth",
                canvas=(200, 240),
                layers=[
                    LayerRecord("body", "art/parts/body.png", (40, 60, 160, 220), -0.02, "body", True),
                    LayerRecord("sclera_L", "art/parts/sclera_L.png", (60, 80, 100, 104), 0.01, "eye", True),
                    LayerRecord("iris_L", "art/parts/iris_L.png", (68, 80, 92, 104), 0.012, "iris", True, clip_to="sclera_L"),
                ],
            )
            rep = package_and_verify_psd(
                manifest,
                root,
                root / "test.psd",
                psd_groups={"01_Body": ["body"], "02_Eye": ["sclera_L", "iris_L"]},
                qa_dir=root / "qa",
            )
            self.assertTrue(rep["pixel_exact_roundtrip"])
            self.assertEqual(rep["layer_count"], 3)
            self.assertEqual(rep["groups"], ["01_Body", "02_Eye"])

    def test_audio_viseme_and_motion_closure(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sr = 48000
            t = np.arange(sr * 2, dtype=np.float32) / sr
            voice = (0.45 * np.sin(2 * np.pi * 240 * t) * (0.5 + 0.5 * np.sin(2 * np.pi * 2.5 * t))).astype(np.float32)
            wav_path = root / "voice.wav"
            wavfile.write(wav_path, sr, (voice * 32767).astype(np.int16))

            timing = build_audio_timing(wav_path, root / "audio", dialogue_text="夜色比人诚实", fps=30)
            self.assertGreater(timing["frame_count"], 60)
            self.assertTrue((root / "audio" / "mix.wav").is_file())

            spec = PuppetRigSpec(
                slug="synth",
                title="Synth",
                manifest_path="manifest.json",
                idle_frames=60,
                hair_strands=[HairStrandSpec("bangs", [[100, 20], [100, 80], [100, 140]])],
            )
            phys = solve_motions(spec, root / "rig", timing_data=timing)
            self.assertIn("voiced", phys)
            self.assertIn("idle", phys)
            self.assertGreater(phys["idle"]["bangs"]["peak_deg"], 0.1)

    def test_flowcard_particle_120hz_closure_and_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            spec = FlowCardSpec(slug="unit", title_en="UNIT", title_cn="单测", portrait_open="unused.png")
            data, trace = bake_particles(spec, td)
            self.assertTrue(trace["pass"])
            self.assertEqual(len(data["particles"]), 56)
            self.assertLess(trace["max_position_closure_error"], 1e-4)
            self.assertGreater(trace["min_face_margin_120hz"], 0.0)


if __name__ == "__main__":
    unittest.main()
