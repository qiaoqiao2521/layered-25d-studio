"""Headless Blender EEVEE renderer & QA contact board generator for Live2D 2.5D puppets."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps

from ..core.manifest import write_json
from ..core.runtime import detect_runtime
from .spec import PuppetRigSpec


_RENDER_GATES_PY = r"""
import json, sys
from pathlib import Path
import bpy

argv = sys.argv[sys.argv.index("--") + 1:]
blend_path, out_dir, frames_json, res_pct = argv[0], Path(argv[1]), json.loads(argv[2]), int(argv[3])
sequences=json.loads(argv[4])
from bpy_extras.object_utils import world_to_camera_view
out_dir.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.open_mainfile(filepath=blend_path)
s = bpy.data.scenes["01 | DIALOGUE"]
bpy.context.window.scene = s
s.render.resolution_percentage = res_pct
for tag, fr in frames_json.items():
    s.frame_set(int(fr))
    bpy.context.view_layer.update()
    s.render.filepath = str(out_dir / f"gate_{tag}.png")
    bpy.ops.render.render(write_still=True)

# Capture consecutive exposures and locate features from the actual evaluated
# camera/ArtMesh, not hard-coded portrait coordinates. Cache shared frame renders.
projected={};rendered=set()
for label,frames in sequences.items():
    names=(["sclera_L","sclera_R","lid_L_open","lid_R_open"] if label=="blink"
           else ["mouth_closed","mouth_a","mouth_e"])
    names=[n for n in names if n in bpy.data.objects]
    if not names:continue
    projected[label]={}
    for f in frames:
        s.frame_set(f)
        bpy.context.view_layer.update()
        W=s.render.resolution_x*res_pct/100;H=s.render.resolution_y*res_pct/100
        dg=bpy.context.evaluated_depsgraph_get();xs=[];ys=[]
        for name in names:
            o=bpy.data.objects[name].evaluated_get(dg)
            for vert in o.data.vertices:
                q=world_to_camera_view(s,s.camera,o.matrix_world@vert.co)
                xs.append(q.x*W);ys.append((1-q.y)*H)
        if min(xs)>=W or max(xs)<0 or min(ys)>=H or max(ys)<0:continue
        projected[label][str(f)]=[min(xs),min(ys),max(xs),max(ys)]
        path=out_dir/f"continuity_{f:04d}.png"
        if f not in rendered:
            rendered.add(f)
            s.render.filepath=str(path)
            bpy.ops.render.render(write_still=True)
(out_dir/"continuity_projection.json").write_text(json.dumps(projected))
reg = bpy.data.scenes["03 | REGISTRATION"]
bpy.context.window.scene = reg
reg.frame_set(1)
reg.render.filepath = str(out_dir / "registration_f001.png")
bpy.ops.render.render(write_still=True)
print("LIVE2D_QA_RENDERS_OK", len(frames_json), flush=True)
"""


def render_live2d_qa(
    spec: PuppetRigSpec,
    blend_path: str | Path,
    work_dir: str | Path,
    *,
    resolution_percentage: int = 50,
    out_board: str | Path | None = None,
) -> dict[str, Any]:
    rt = detect_runtime()
    if not rt.blender:
        raise RuntimeError("Blender executable not found")
    work = Path(work_dir).resolve()
    rig_dir = work / "rig"
    qa_dir = work / "qa" / "rig"
    qa_dir.mkdir(parents=True, exist_ok=True)

    motion_file = rig_dir / "motion_voiced.json"
    if not motion_file.is_file():
        motion_file = rig_dir / "motion_idle.json"
    motion = json.loads(motion_file.read_text(encoding="utf-8"))
    qa_frames = {k: int(v) + 1 for k, v in motion.get("qa_frames", {"neutral": 0}).items()}

    total=int(motion["frames"])
    def consecutive(center,count):
        start=max(1,min(max(1,total-count+1),center-count//2))
        return list(range(start,min(total+1,start+count)))
    sequences={}
    if "closed_eye" in qa_frames:sequences["blink"]=consecutive(qa_frames["closed_eye"],5)
    if "mouth_a" in qa_frames:
        # Prefer transitions with both articulation motion and changing vowels.
        ps=motion["poses"][:total]
        def score(i):
            window=ps[i:i+5]
            return (len(set(p["mouth"] for p in window)-{"closed","smirk"}),max(p["mouth_open"] for p in window)-min(p["mouth_open"] for p in window))
        start=max(range(max(1,len(ps)-4)),key=score)
        sequences["vowels"]=list(range(start+1,min(len(ps),start+5)+1))

    script_file = qa_dir / "_render_live2d_qa.py"
    script_file.write_text(_RENDER_GATES_PY, encoding="utf-8")
    subprocess.run(
        [
            rt.blender, "-b", "--factory-startup", "--python-exit-code", "81",
            "-P", str(script_file), "--",
            str(Path(blend_path).resolve()), str(qa_dir),
            json.dumps(qa_frames), str(resolution_percentage), json.dumps(sequences),
        ],
        check=True,
    )

    # Assemble 4x2 QA contact sheet
    keys = list(qa_frames.keys())[:8]
    cols, rows = 4, 2
    tile_w, tile_h = 360, 440
    board = Image.new("RGB", (cols * tile_w + 100, rows * (tile_h + 76) + 140), "#14121b")
    draw = ImageDraw.Draw(board)
    fp = rt.font_cjk_sans or rt.font_serif
    fnt_big = ImageFont.truetype(fp, 36, index=2 if fp and fp.endswith(".ttc") else 0) if fp else ImageFont.load_default()
    fnt_sm = ImageFont.truetype(fp, 18, index=2 if fp and fp.endswith(".ttc") else 0) if fp else ImageFont.load_default()
    draw.text((40, 24), f"{spec.title} · Live2D 动态验收板", font=fnt_big, fill="#f3dfc9")
    for idx, tag in enumerate(keys):
        r, c = divmod(idx, cols)
        x = 40 + c * (tile_w + 8)
        y = 100 + r * (tile_h + 70)
        im = ImageOps.fit(Image.open(qa_dir / f"gate_{tag}.png").convert("RGB"), (tile_w, tile_h), Image.Resampling.LANCZOS, centering=(0.5, 0.22))
        board.paste(im, (x, y))
        draw.rectangle((x, y, x + tile_w - 1, y + tile_h - 1), outline="#5c4d63", width=1)
        draw.text((x + 6, y + tile_h + 10), f"{idx + 1:02d} {tag} (F{qa_frames[tag]:03d})", font=fnt_sm, fill="#e5d5c6")

    board_path = Path(out_board) if out_board else qa_dir / f"{spec.slug}_Visual_Gates.jpg"
    board.save(board_path, quality=93)

    details={}
    projected=json.loads((qa_dir/"continuity_projection.json").read_text())
    for name,box_by_frame in projected.items():
        if not box_by_frame:continue
        boxes=list(box_by_frame.values())
        left,top=min(b[0] for b in boxes),min(b[1] for b in boxes)
        right,bottom=max(b[2] for b in boxes),max(b[3] for b in boxes)
        width=max(2,right-left)
        # Include lower cheek and chin on a mouth check, rather than cropping only lip ink.
        crop=(int(left-width*(.1 if name=="blink" else .9)),
              int(top-width*(.02 if name=="blink" else .35)),
              int(right+width*(.1 if name=="blink" else .9)),
              int(bottom+width*(.02 if name=="blink" else 1.0)))
        tw=268;th=max(54,min(320,round(tw*(crop[3]-crop[1])/(crop[2]-crop[0]))))
        strip=Image.new("RGB",(len(box_by_frame)*tw,th+30),"#18141d"); pen=ImageDraw.Draw(strip)
        for i,fr in enumerate(box_by_frame):
            with Image.open(qa_dir/f"continuity_{int(fr):04d}.png") as frame:
                view=frame.crop(crop)
                ratio=min(tw/view.width,th/view.height)
                view=view.resize((max(1,round(view.width*ratio)),max(1,round(view.height*ratio))),Image.Resampling.LANCZOS)
                strip.paste(view,(i*tw+(tw-view.width)//2,(th-view.height)//2))
            pen.text((i*tw+6,th+5),f"F{int(fr):04d}",fill="#eadbef")
        dest=qa_dir/("continuity_"+name+".png");strip.save(dest);details[name]=str(dest)

    report = {
        "pass": True,
        "qa_frames": qa_frames,
        "continuity_boards": details,
        "visual_signoff": "requires_visual_review",
        "registration_png": str(qa_dir / "registration_f001.png"),
        "qa_board": str(board_path),
    }
    write_json(qa_dir / "Visual_Gates_QA.json", report)
    return report
