"""Real end-to-end tests invoking Blender 4.5.3 LTS and local headless Chrome/Playwright."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image, ImageDraw
from scipy.io import wavfile

from layered25d.core.manifest import LayerManifest, LayerRecord, write_json
from layered25d.core.runtime import detect_runtime


REPO_ROOT = Path(__file__).resolve().parents[1]


def _run_cli(*args: str) -> None:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT / "src")
    subprocess.run([sys.executable, "-m", "layered25d.cli", *args], env=env, check=True)


def _synth_portrait(path: Path, eye_state: str = "open") -> None:
    im = Image.new("RGBA", (1260, 1760), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    # Torso & dress
    d.polygon([(350, 1400), (470, 760), (790, 760), (910, 1400)], fill=(45, 28, 42, 255))
    # Hair halo
    d.ellipse((340, 210, 920, 860), fill=(228, 224, 232, 255))
    # Face
    d.ellipse((450, 320, 810, 720), fill=(252, 232, 222, 255))
    # Eyes
    if eye_state == "open":
        for cx in (555, 705):
            d.ellipse((cx - 42, 480, cx + 42, 540), fill=(255, 252, 248, 255), outline=(40, 20, 26, 255), width=5)
            d.ellipse((cx - 22, 488, cx + 22, 534), fill=(215, 148, 42, 255))
    elif eye_state == "half":
        for cx in (555, 705):
            d.ellipse((cx - 42, 502, cx + 42, 534), fill=(248, 242, 236, 255), outline=(40, 20, 26, 255), width=6)
            d.ellipse((cx - 18, 508, cx + 18, 530), fill=(210, 142, 38, 255))
    else:
        for cx in (555, 705):
            d.arc((cx - 42, 505, cx + 42, 540), 10, 170, fill=(40, 20, 26, 255), width=7)
    # Mouth
    d.line([(605, 635), (655, 635)], fill=(175, 92, 98, 255), width=5)
    im.save(path)


class PipelinesE2ETests(unittest.TestCase):
    def test_01_preview_inspector_e2e(self) -> None:
        rt = detect_runtime()
        with tempfile.TemporaryDirectory(prefix="l25d-prev-") as td:
            root = Path(td)
            albedo = root / "albedo.png"
            depth = root / "depth_rainbow.png"
            _synth_portrait(albedo, "open")
            # Build rainbow depth map matching albedo size
            w, h = 630, 880
            yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
            r = np.hypot((xx - w * 0.5) / (w * 0.45), (yy - h * 0.42) / (h * 0.45))
            hue = np.clip(r * 0.68, 0.0, 0.68)
            rgb = np.stack([np.clip(1.5 - hue * 3, 0, 1), np.clip(1 - np.abs(hue * 3 - 1), 0, 1), np.clip(hue * 3 - 1, 0, 1)], axis=-1)
            Image.fromarray(np.uint8(rgb * 255), "RGB").save(depth)

            out_html = root / "inspector.html"
            args = ["preview", "--image", str(albedo), "--depth", str(depth), "--out", str(out_html)]
            if rt.node and rt.chrome and rt.playwright:
                args.append("--verify")
            _run_cli(*args)
            self.assertTrue(out_html.is_file())
            if rt.node and rt.chrome and rt.playwright:
                rep = json.loads((root / "qa_inspector" / "inspector_offline_report.json").read_text(encoding="utf-8"))
                self.assertTrue(rep["pass"])
                self.assertEqual(rep["external_requests"], 0)

    def test_02_flowcard_full_blender_and_web_e2e(self) -> None:
        rt = detect_runtime()
        if not rt.blender:
            self.skipTest("Blender not available")
        with tempfile.TemporaryDirectory(prefix="l25d-fc-") as td:
            root = Path(td)
            for st in ("open", "half", "closed"):
                _synth_portrait(root / f"portrait_{st}.png", st)
            spec = {
                "slug": "synth_card",
                "title_en": "ASTRA",
                "title_cn": "星澄 · 试样",
                "series": "TEST",
                "code": "T—01",
                "portrait_open": str(root / "portrait_open.png"),
                "portrait_half": str(root / "portrait_half.png"),
                "portrait_closed": str(root / "portrait_closed.png"),
                "face_center_px": [630, 520],
                "face_radii_px": [260, 265],
                "cycles_samples": 6,
            }
            spec_file = write_json(root / "card.json", spec)
            out_dir = root / "out"
            args = [
                "flowcard", "--spec", str(spec_file), "--out-dir", str(out_dir),
                "--samples", "6", "--render-qa", "--qa-samples", "6", "--qa-scale", "35",
            ]
            if rt.node and rt.chrome and rt.playwright:
                args.append("--verify-web")
            _run_cli(*args)
            self.assertTrue((out_dir / "synth_card_Flow_Card.blend").is_file())
            self.assertTrue((out_dir / "synth_card_Interactive.html").is_file())
            qa_vis = json.loads((out_dir / "qa" / "Card_Visual_QA.json").read_text(encoding="utf-8"))
            self.assertTrue(qa_vis["pass"])
            if rt.node and rt.chrome and rt.playwright:
                qa_web = json.loads((out_dir / "qa" / "web" / "flowcard_offline_report.json").read_text(encoding="utf-8"))
                self.assertTrue(qa_web["pass"])
                self.assertEqual(qa_web["face_guard_alpha_max"], 0)

    def test_03_live2d_full_psd_and_blender_e2e(self) -> None:
        rt = detect_runtime()
        if not rt.blender:
            self.skipTest("Blender not available")
        with tempfile.TemporaryDirectory(prefix="l25d-l2d-") as td:
            root = Path(td)
            parts = root / "art" / "parts"
            parts.mkdir(parents=True)

            def save_box(name: str, w: int, h: int, color: tuple[int, int, int, int]) -> None:
                im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                ImageDraw.Draw(im).ellipse((4, 4, w - 5, h - 5), fill=color)
                im.save(parts / f"{name}.png")

            save_box("back_hair", 300, 300, (190, 185, 200, 255))
            save_box("body", 400, 600, (55, 36, 52, 255))
            save_box("face_base", 220, 260, (250, 228, 218, 255))
            save_box("sclera_L", 44, 28, (255, 255, 255, 255))
            save_box("iris_L", 24, 24, (220, 155, 42, 255))
            save_box("lid_L_open", 50, 34, (45, 22, 30, 255))
            save_box("lid_L_half", 50, 24, (45, 22, 30, 255))
            save_box("lid_L_closed", 50, 14, (45, 22, 30, 255))
            save_box("mouth_closed", 36, 12, (180, 95, 100, 255))
            save_box("mouth_a", 36, 26, (165, 70, 82, 255))
            save_box("bangs_center", 240, 220, (235, 230, 240, 255))

            # Fixed aperture clip mask
            clip_l = Image.new("L", (44, 28), 0)
            ImageDraw.Draw(clip_l).ellipse((2, 2, 42, 26), fill=255)
            clip_l.save(root / "art" / "clip_L.png")

            manifest = LayerManifest(
                character="SynthPuppet",
                canvas=(800, 1200),
                layers=[
                    LayerRecord("back_hair", "art/parts/back_hair.png", (250, 220, 550, 520), -0.06, "hair", True),
                    LayerRecord("body", "art/parts/body.png", (200, 420, 600, 1020), -0.03, "body", True),
                    LayerRecord("face_base", "art/parts/face_base.png", (290, 220, 510, 480), 0.0, "face_base", True),
                    LayerRecord("sclera_L", "art/parts/sclera_L.png", (330, 320, 374, 348), 0.003, "eye", True),
                    LayerRecord("iris_L", "art/parts/iris_L.png", (340, 322, 364, 346), 0.004, "iris", True, clip_to="sclera_L"),
                    LayerRecord("lid_L_open", "art/parts/lid_L_open.png", (327, 317, 377, 351), 0.006, "lid", True),
                    LayerRecord("lid_L_half", "art/parts/lid_L_half.png", (327, 322, 377, 346), 0.0065, "lid", False),
                    LayerRecord("lid_L_closed", "art/parts/lid_L_closed.png", (327, 328, 377, 342), 0.007, "lid", False),
                    LayerRecord("mouth_closed", "art/parts/mouth_closed.png", (382, 415, 418, 427), 0.008, "mouth", True),
                    LayerRecord("mouth_a", "art/parts/mouth_a.png", (382, 412, 418, 438), 0.0085, "mouth", False),
                    LayerRecord("bangs_center", "art/parts/bangs_center.png", (280, 180, 520, 400), 0.04, "hair", True),
                ],
                clips={"L": {"file": "art/clip_L.png", "bbox": [330, 320, 374, 348]}},
            )
            man_path = manifest.save(root / "art" / "manifest.json")

            sr = 48000
            t = np.arange(sr * 2, dtype=np.float32) / sr
            wavfile.write(root / "voice.wav", sr, (0.4 * np.sin(2 * np.pi * 220 * t) * 32767).astype(np.int16))

            rig_spec = {
                "slug": "synth_puppet",
                "title": "Synth Puppet",
                "manifest_path": str(man_path),
                "idle_frames": 45,
                "render_resolution": [540, 960],
                "neck_px": [400, 470],
                "head_px": [400, 380],
                "chest_px": [400, 620],
                "shoulders_px": [400, 520],
                "voiced_camera_crop": {"start_h": 1100, "end_h": 980, "cx": 400, "headroom_offset": -40},
                "idle_camera_crop": {"h": 1160, "cx": 400, "headroom_offset": -30},
                "hair_strands": [
                    {"layer_id": "back_hair", "anchors_px": [[400, 240], [340, 360], [280, 480]], "frequency_hz": 1.4, "damping_ratio": 0.65},
                    {"layer_id": "bangs_center", "anchors_px": [[400, 190], [400, 290], [400, 380]], "frequency_hz": 2.4, "damping_ratio": 0.7},
                ],
                "voice_wav_path": str(root / "voice.wav"),
                "dialogue_text": "你好世界",
            }
            spec_file = write_json(root / "rig_spec.json", rig_spec)
            out_dir = root / "out"
            _run_cli("live2d", "--spec", str(spec_file), "--out-dir", str(out_dir), "--render-qa", "--qa-scale", "50")
            self.assertTrue((out_dir / "synth_puppet_Live2D.blend").is_file())
            self.assertTrue((out_dir / "synth_puppet_Registered_Layers.psd").is_file())
            build_qa = json.loads((out_dir / "qa" / "rig" / "build.json").read_text(encoding="utf-8"))
            self.assertTrue(build_qa["pass"])
            self.assertLess(build_qa["max_projection_error_px"], 0.05)


if __name__ == "__main__":
    unittest.main()
