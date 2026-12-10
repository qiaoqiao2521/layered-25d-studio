"""Blender Cycles QA frame renderer & quantitative visual gate board generator for Flow Cards."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

from ..core.manifest import write_json
from ..core.runtime import detect_runtime
from .spec import FlowCardSpec


_BLENDER_RENDER_CODE = r"""
import json, math, sys
from pathlib import Path
import bpy

argv = sys.argv[sys.argv.index("--") + 1:]
blend_path, out_dir, samples, res_scale, blink_frame = argv[0], Path(argv[1]), int(argv[2]), int(argv[3]), int(argv[4])
out_dir.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.open_mainfile(filepath=blend_path)
s = bpy.context.scene
s.render.engine = "CYCLES"
s.cycles.device = "CPU"
s.cycles.samples = samples
s.render.resolution_percentage = res_scale
cam_main = bpy.data.objects["CAM · product inspection"]
cam_face = bpy.data.objects["CAM · face detail check"]
glass = bpy.data.objects["Clear front window | face protected"]
foil_f = bpy.data.objects["Front etched foil | face excluded"]
tilt = bpy.data.objects["FLOWCARD | Card tilt"]
n_end = s.frame_end
closure_f = n_end + 1

shots = [
    ("Front", 1, cam_main, False),
    ("Angle_A", max(2, round(n_end * 0.38)), cam_main, False),
    ("Angle_B", max(2, round(n_end * 0.64)), cam_main, False),
    ("Reverse", 121, cam_main, False),
    ("Side", 130, cam_main, False),
    ("Blink", blink_frame, cam_face, False),
    ("FaceProtected", max(2, round(n_end * 0.38)), cam_face, False),
    ("FaceBare", max(2, round(n_end * 0.38)), cam_face, True),
    ("LoopClosure", closure_f, cam_main, False),
    ("FlowHalf", max(2, round(n_end * 0.50)), cam_main, False),
]
meta = {}
for tag, fr, cam, hide_opt in shots:
    s.camera = cam
    s.frame_set(fr)
    glass.hide_render = hide_opt
    foil_f.hide_render = hide_opt
    mica = bpy.data.objects.get("Suspended mica / near")
    if mica is not None:
        mica.hide_render = hide_opt
    bpy.context.view_layer.update()
    if tag == "FlowHalf":
        # Lock card tilt identical to frame 1 so diff isolates particle motion only!
        tilt.rotation_euler = (0.0, 0.0, 0.0)
        bpy.context.view_layer.update()
    dest = out_dir / f"{tag}_final.png"
    s.render.filepath = str(dest)
    bpy.ops.render.render(write_still=True)
    meta[tag] = {"frame": fr, "euler_deg": [round(math.degrees(a), 3) for a in tilt.rotation_euler]}
glass.hide_render = False
foil_f.hide_render = False
(out_dir / "render_gates_meta.json").write_text(json.dumps(meta, indent=2))
print("FLOWCARD_QA_RENDERS_OK", len(shots), flush=True)
"""


def render_and_verify_card(
    spec: FlowCardSpec,
    blend_path: str | Path,
    work_dir: str | Path,
    *,
    samples: int = 16,
    resolution_percentage: int = 50,
    out_board: str | Path | None = None,
) -> dict[str, Any]:
    rt = detect_runtime()
    if not rt.blender:
        raise RuntimeError("Blender executable not found")

    work = Path(work_dir).resolve()
    qa_dir = work / "qa"
    qa_dir.mkdir(parents=True, exist_ok=True)
    blink_frame = spec.blink_frames_96[0] if spec.has_blink and spec.blink_frames_96 else 1

    script_file = qa_dir / "_render_flowcard_qa.py"
    script_file.write_text(_BLENDER_RENDER_CODE, encoding="utf-8")
    subprocess.run(
        [
            rt.blender,
            "-b",
            "--factory-startup",
            "--python-exit-code",
            "81",
            "-P",
            str(script_file),
            "--",
            str(Path(blend_path).resolve()),
            str(qa_dir),
            str(samples),
            str(resolution_percentage),
            str(blink_frame),
        ],
        check=True,
    )

    def load_rgb(tag: str) -> np.ndarray:
        return np.asarray(Image.open(qa_dir / f"{tag}_final.png").convert("RGB"), dtype=np.int16)

    # Quantitative gates
    face_prot = load_rgb("FaceProtected")
    face_bare = load_rgb("FaceBare")
    h, w, _ = face_prot.shape
    yy, xx = np.ogrid[:h, :w]
    center_mask = ((xx - w * 0.5) / (w * 0.28)) ** 2 + ((yy - h * 0.5) / (h * 0.28)) ** 2 <= 1.0
    guard_diff = np.abs(face_prot - face_bare)
    face_mae = float(guard_diff[center_mask].mean())

    loop_diff = np.abs(load_rgb("Front") - load_rgb("LoopClosure"))
    loop_mae = float(loop_diff.mean())

    flow_diff = np.abs(load_rgb("Front") - load_rgb("FlowHalf"))
    flow_changed_px = int((flow_diff.max(axis=2) > 8).sum())

    # Assemble 8-panel QA board
    board_path = Path(out_board) if out_board else qa_dir / f"{spec.slug}_Card_QA.jpg"
    board = Image.new("RGB", (1900, 1470), "#17141d")
    draw = ImageDraw.Draw(board)
    font_cjk = rt.font_cjk_serif or rt.font_cjk_sans or rt.font_serif
    font_mono = rt.font_mono or rt.font_serif

    def fnt(sz: int, mono: bool = False):
        fp = font_mono if mono else font_cjk
        if not fp:
            return ImageFont.load_default()
        try:
            return ImageFont.truetype(fp, sz, index=2 if fp.endswith(".ttc") else 0)
        except OSError:
            return ImageFont.truetype(fp, sz, index=0)

    draw.text((44, 24), f"{spec.title_cn} · {spec.series}", font=fnt(48), fill="#f8e0cb")
    draw.text((48, 96), f"{spec.title_en.upper()}  /  {spec.code}  ◇  PHYSICAL FLOW CARD", font=fnt(20, True), fill="#c2a0a5")
    draw.text((1850, 44), "CYCLES QA", anchor="rt", font=fnt(22, True), fill="#efe0ce")
    draw.line((48, 148, 1852, 148), fill="#8b5465", width=1)

    top_row = [
        ("Front", "01", "正视 Front", "原画固定，光窗与刻字完整"),
        ("Angle_A", "02", "左极角 Angle A", "亮边移动，背景/人物/前膜视差"),
        ("Angle_B", "03", "右极角 Angle B", "扫光走边框，不压眼线"),
        ("Reverse", "04", "背面 Reverse", "原生卡体翻面，背印不镜像"),
    ]
    for idx, (tag, num, title, desc) in enumerate(top_row):
        x, y = 48 + idx * 458, 176
        tile = ImageOps.fit(Image.open(qa_dir / f"{tag}_final.png").convert("RGB"), (430, 566), Image.Resampling.LANCZOS)
        board.paste(tile, (x, y))
        draw.rectangle((x, y, x + 429, y + 565), outline="#604b59", width=1)
        draw.text((x, y + 584), f"{num} {title}", font=fnt(26), fill="#f3d8c3")
        draw.text((x, y + 628), desc, font=fnt(16), fill="#bfb0ba")

    def split_pair(tag_a: str, tag_b: str, wh: tuple[int, int]) -> Image.Image:
        tw, th = wh
        a = ImageOps.fit(Image.open(qa_dir / f"{tag_a}_final.png").convert("RGB"), (tw // 2, th), Image.Resampling.LANCZOS)
        b = ImageOps.fit(Image.open(qa_dir / f"{tag_b}_final.png").convert("RGB"), (tw - tw // 2, th), Image.Resampling.LANCZOS)
        out = Image.new("RGB", wh)
        out.paste(a, (0, 0))
        out.paste(b, (tw // 2, 0))
        return out

    bot_tiles = [
        (ImageOps.fit(Image.open(qa_dir / "Side_final.png").convert("RGB"), (430, 376), Image.Resampling.LANCZOS), "05", "卡胚厚度 Side", "金属边、红封缝与亚克力厚度"),
        (ImageOps.fit(Image.open(qa_dir / "Blink_final.png").convert("RGB"), (430, 376), Image.Resampling.LANCZOS), "06", "表情/眼神 Blink", "三态眨眼或静态原脸微距"),
        (split_pair("FaceProtected", "FaceBare", (430, 376)), "07", "保护脸部 Guard", f"左开/右关前光窗 · ΔRGB={face_mae:.2f}/255"),
        (split_pair("Front", "FlowHalf", (430, 376)), "08", "流麻运动 Flow", f"同卡角 F1/F49 · 变化像素={flow_changed_px}"),
    ]
    for idx, (tile, num, title, desc) in enumerate(bot_tiles):
        x, y = 48 + idx * 458, 904
        board.paste(tile, (x, y))
        draw.rectangle((x, y, x + 429, y + 375), outline="#604b59", width=1)
        draw.text((x, y + 392), f"{num} {title}", font=fnt(24), fill="#f3d8c3")
        draw.text((x, y + 432), desc, font=fnt(15), fill="#bfb0ba")

    draw.text(
        (48, 1412),
        f"Cycles {samples} spp ({resolution_percentage}%) · Face ΔRGB {face_mae:.2f}/255 · Loop MAE {loop_mae:.3f} · Flow Δpx {flow_changed_px}",
        font=fnt(16, True),
        fill="#a798a6",
    )
    board.save(board_path, quality=93)

    report = {
        "pass": bool(face_mae < 6.0 and loop_mae < 2.5 and flow_changed_px > 40),
        "face_protected_mae_8bit": round(face_mae, 4),
        "loop_closure_mae_8bit": round(loop_mae, 4),
        "flow_half_changed_pixels": flow_changed_px,
        "samples": samples,
        "resolution_percentage": resolution_percentage,
        "qa_board": str(board_path),
    }
    write_json(qa_dir / "Card_Visual_QA.json", report)
    if not report["pass"]:
        raise RuntimeError(f"Flow card visual QA gate failed: {report}")
    return report
