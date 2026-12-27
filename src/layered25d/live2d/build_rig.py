"""Generic Blender 4.5+ 2.5D Live2D puppet rig builder driven by PuppetRigSpec + art/manifest.json."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys

import bpy
from bpy_extras.anim_utils import action_get_channelbag_for_slot
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector
import numpy as np
# Blender invokes this file as --python, outside a package.
sys.path.insert(0,str(Path(__file__).resolve().parent))
from performance import MOUTH_STATES, eye_profile, eyelid_pose_maps


def _parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--work-dir", required=True)
    ap.add_argument("--out-blend", required=True)
    return ap.parse_args(argv)


def _make_stage_backdrop_image(w: int, h: int, top_rgb: list[int], bot_rgb: list[int]):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    t = np.clip(yy / max(1.0, h - 1.0), 0.0, 1.0)
    radial = np.exp(-(((xx - w * 0.5) / (w * 0.48)) ** 2 + ((yy - h * 0.42) / (h * 0.45)) ** 2))
    top = np.array(top_rgb, dtype=np.float32) / 255.0
    bot = np.array(bot_rgb, dtype=np.float32) / 255.0
    rgb = np.clip((top * (1.0 - t[..., None]) + bot * t[..., None]) * (0.72 + 0.48 * radial[..., None]), 0.0, 1.0)
    # Broad bounced light framed by a cooler vignette. The central key and the
    # offset rim deliberately have different aspect ratios, like two softboxes.
    u, v = xx / w, yy / h
    key = np.exp(-((u-.30)/.36)**2 - ((v-.36)/.33)**2)
    rim = np.exp(-((u-.86)/.20)**2 - ((v-.65)/.52)**2)
    rgb = np.clip(rgb + key[...,None]*(top+.035)*.56
                  + rim[...,None]*(top[::-1]+.015)*.34,0,1)
    # Blender image buffers are bottom-to-top RGBA float32
    rgba = np.concatenate([rgb[::-1], np.ones((h, w, 1), dtype=np.float32)], axis=-1)
    im = bpy.data.images.new("stage_backdrop.png", width=w, height=h, alpha=False)
    im.colorspace_settings.name = "Non-Color"
    im.pixels.foreach_set(rgba.ravel())
    im.pack()
    return im


def main() -> None:
    args = _parse_args()
    spec_path = Path(args.spec).resolve()
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    work = Path(args.work_dir).resolve()
    rig_dir = work / "rig"
    qa_dir = work / "qa" / "rig"
    out_blend = Path(args.out_blend).resolve()
    rig_dir.mkdir(parents=True, exist_ok=True)
    qa_dir.mkdir(parents=True, exist_ok=True)
    out_blend.parent.mkdir(parents=True, exist_ok=True)

    man_rel = Path(spec["manifest_path"])
    man_path = man_rel if man_rel.is_absolute() else (spec_path.parent / man_rel).resolve()
    manifest = json.loads(man_path.read_text(encoding="utf-8"))
    # Manifest layer paths are relative to the parent of art/ (or manifest dir if file exists there)
    asset_root = man_path.parent.parent if (man_path.parent.parent / manifest["layers"][0]["file"]).is_file() else man_path.parent

    w_px, h_px = [int(v) for v in manifest["canvas"]]
    cam_dist = float(spec.get("camera_dist", 4.0))
    frame_h = float(spec.get("frame_height", 2.4))
    fps = int(spec.get("fps", 30))
    res_x, res_y = [int(v) for v in spec.get("render_resolution", [1080, 1920])]
    title = str(spec.get("title", "2.5D Puppet"))
    perf=spec.get("performance",{})
    # Blender stores FCurve values as float32. Wrap by the stored full turn,
    # not the double-precision math.tau: the 6 s endpoint projects the same
    # particles as t=0, without a subframe phase reset.
    air_cycle = float(np.float32(math.tau))

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "01 | DIALOGUE"
    scene.render.engine = "BLENDER_EEVEE_NEXT"
    try:
        scene.eevee.taa_render_samples = 1
    except AttributeError:
        pass
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100
    scene.render.fps = fps
    scene.render.use_sequencer = False
    scene.render.use_persistent_data = True
    scene.display_settings.display_device = "sRGB"
    scene.view_settings.view_transform = "Raw"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0
    scene.render.dither_intensity = 0.0
    scene.render.film_transparent = False
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.compression = 15
    scene.world = bpy.data.worlds.new("StageWorld")
    scene.world.color = (0.0, 0.0, 0.0)

    def new_col(name: str):
        c = bpy.data.collections.new(name)
        scene.collection.children.link(c)
        return c

    c_ctrl = new_col("00 | CAMERAS + CONTROL")
    c_stage = new_col("01 | STAGE")
    c_body = new_col("02 | BODY AND COMPLEXION")
    c_face = new_col("03 | INDEPENDENT FACE ART")
    c_hair = new_col("04 | HAIR AND ORNAMENTS")

    z_map = {lay["id"]: float(lay["z"]) for lay in manifest["layers"]}
    hair_roots = {s["layer_id"]: [tuple(pt) for pt in s["anchors_px"]] for s in spec.get("hair_strands", []) if s["layer_id"] in z_map}

    layers = {l["id"]: l for l in manifest["layers"]}
    def raster(layer):
        im=bpy.data.images.load(str(asset_root/layer["file"]),check_existing=True)
        im.colorspace_settings.name="Non-Color"
        iw,ih=im.size
        buf=np.empty(iw*ih*4,dtype=np.float32)
        im.pixels.foreach_get(buf)
        return buf.reshape(ih,iw,4)[::-1]

    profiles = {}
    for side in ("L","R"):
        lid = layers.get("lid_"+side+"_closed")
        white = layers.get("sclera_"+side)
        if lid and white and "lid_"+side+"_open" in layers:
            profiles[side]=eye_profile(raster(white),white["bbox"],raster(lid),lid["bbox"])

    lid_atlases = {}
    for side, profile in profiles.items():
        sc = layers["sclera_"+side]
        opened = layers["lid_"+side+"_open"]
        ob = opened["bbox"]
        b = sc["bbox"]
        pad=max(3,round((b[2]-b[0])*.065))
        box=(min(b[0],ob[0])-pad,min(b[1],ob[1])-pad,max(b[2],ob[2])+pad,max(b[3],ob[3])+pad)
        tw,th=box[2]-box[0],box[3]-box[1]
        count=6  # 36 independent 8-bit masks; at render cadence a sub-source-pixel step
        atlas=np.zeros((th*count,tw*count,4),dtype=np.float32)
        atlas[...,3]=1
        open_pixels=raster(opened)
        for i in range(count**2):
            a,ink=eyelid_pose_maps(profile,box,i/(count**2-1),open_pixels,outer_right=(side=="R"))
            ty,tx=divmod(i,count)
            dst=atlas[ty*th:(ty+1)*th,tx*tw:(tx+1)*tw]
            dst[...,0]=a;dst[...,1]=ink[...,3]
        w,h=tw*count,th*count
        im=bpy.data.images.new("Calibrated eyelid aperture "+side,width=w,height=h,alpha=False)
        im.colorspace_settings.name="Non-Color";im.pixels.foreach_set(atlas[::-1].copy().ravel());im.pack()
        lid_atlases[side]=(box,count,im,tuple(float(v) for v in ink[0,0,:3]))

    mouth_art={st:layers["mouth_"+st] for st in MOUTH_STATES if "mouth_"+st in layers}
    joined_lips = "closed" in mouth_art and len(mouth_art)>1

    def rel(x: float, y: float, z: float) -> Vector:
        sc = (cam_dist - z) / cam_dist
        return Vector(((x - w_px * 0.5) * frame_h / h_px * sc, (h_px * 0.5 - y) * frame_h / h_px * sc, z))

    def make_cam(name: str):
        d = bpy.data.cameras.new(name)
        o = bpy.data.objects.new(name, d)
        c_ctrl.objects.link(o)
        o.location = (0.0, 0.0, cam_dist)
        d.sensor_fit = "VERTICAL"
        d.sensor_height = 24.0
        d.lens = cam_dist * 24.0 / frame_h
        d.clip_start = 0.05
        d.clip_end = 20.0
        return o

    cam_take = make_cam("Camera | long take")
    cam_reg = make_cam("Camera | source registration")
    scene.camera = cam_take

    arm_data = bpy.data.armatures.new("Puppet | weighted stage armature")
    rig = bpy.data.objects.new("Puppet | performance rig", arm_data)
    c_ctrl.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    rig.show_in_front = True
    arm_data.display_type = "STICK"

    bpy.ops.object.mode_set(mode="EDIT")

    def add_bone(name: str, loc: Vector, parent: str | None = None):
        b = arm_data.edit_bones.new(name)
        b.head = loc
        b.tail = loc + Vector((0.0, 0.047, 0.0))
        if parent:
            b.parent = arm_data.edit_bones[parent]
        return b

    nx, ny = spec.get("neck_px", [w_px * 0.5, h_px * 0.27])
    hx, hy = spec.get("head_px", [w_px * 0.5, h_px * 0.25])
    cx, cy = spec.get("chest_px", [w_px * 0.5, h_px * 0.34])
    sx, sy = spec.get("shoulders_px", [w_px * 0.5, h_px * 0.28])

    add_bone("Stage", Vector((0.0, 0.0, 0.0)))
    add_bone("Neck", rel(nx, ny, -0.018), "Stage")
    add_bone("Head", rel(hx, hy, -0.006), "Neck")
    add_bone("Chest", rel(cx, cy, -0.035), "Stage")
    add_bone("Shoulders", rel(sx, sy, -0.035), "Stage")
    for k, anchors in hair_roots.items():
        a, b, c = [np.array(pt, float) for pt in anchors]
        zk = z_map[k]
        add_bone(f"{k} / root", rel(a[0], a[1], zk), "Head")
        m_pt = a + 0.32 * (b - a)
        t_pt = b + 0.17 * (c - b)
        add_bone(f"{k} / middle", rel(m_pt[0], m_pt[1], zk), f"{k} / root")
        add_bone(f"{k} / tip", rel(t_pt[0], t_pt[1], zk), f"{k} / middle")
    bpy.ops.object.mode_set(mode="OBJECT")

    for pb in rig.pose.bones:
        pb.rotation_mode = "XYZ"

    state_tables = {
        "eye": ["open", "half", "closed"],
        "brow": ["neutral", "serious", "raised"],
        "mouth": ["closed", "a", "e", "i", "o", "u", "smirk"],
    }
    for cat, states in state_tables.items():
        for side in (["L", "R"] if cat != "mouth" else [""]):
            k = f"{cat}_{side}" if side else cat
            rig[k] = 0.0 if cat == "eye" else 0
            rig.id_properties_ui(k).update(min=0, max=len(states) - 1, description=" / ".join(f"{i} {st}" for i, st in enumerate(states)))
    for k, lo, hi in (("gaze_x", -9.0, 9.0), ("gaze_y", -6.0, 6.0), ("jaw_open", 0.0, 1.0)):
        rig[k] = 0.0
        rig.id_properties_ui(k).update(min=lo, max=hi)

    for st in MOUTH_STATES:
        rig["mix_"+st] = 1.0 if st=="closed" else 0.0
    rig["pose_yaw"]=rig["pose_pitch"]=rig["air_phase"]=0.0

    def add_driver(port, path: str, expr: str, args_list: list[tuple[str, str]], idx: int = -1):
        fc = port.driver_add(path, idx)
        d = fc.driver
        d.type = "SCRIPTED"
        for var_name, prop_key in args_list:
            v = d.variables.new()
            v.name = var_name
            v.type = "SINGLE_PROP"
            v.targets[0].id = rig
            v.targets[0].data_path = f'["{prop_key}"]'
        d.expression = expr
        return fc

    def tex_node(ns, img_path_or_img):
        t = ns.new("ShaderNodeTexImage")
        if isinstance(img_path_or_img, Path):
            t.image = bpy.data.images.load(str(img_path_or_img), check_existing=True)
            t.image.colorspace_settings.name = "Non-Color"
            t.image.alpha_mode = "STRAIGHT"
            t.image.pack()
        else:
            t.image = img_path_or_img
        t.extension = "CLIP"
        t.interpolation = "Linear"
        return t

    def build_layer_mat(k: str, img_path, bbox: list[int], clip_img: Path | None = None, is_bg: bool = False):
        m = bpy.data.materials.new(f"{k} | RGBA")
        m.use_nodes = True
        m.surface_render_method = "BLENDED"
        m.use_transparency_overlap = False
        tr = m.node_tree
        ns = tr.nodes
        ns.clear()
        lk = tr.links.new
        out = ns.new("ShaderNodeOutputMaterial")
        em = ns.new("ShaderNodeEmission")
        t = tex_node(ns, img_path)
        if is_bg:
            add_driver(em.inputs["Strength"],"default_value",f"1+{float(perf.get('stage_breath',.035))}*(1-cos(v%{air_cycle}))",[("v","air_phase")])
            co = ns.new("ShaderNodeTexCoord")
            lk(co.outputs["Window"], t.inputs[0])
            lk(t.outputs[0], em.inputs[0])
            lk(em.outputs[0], out.inputs[0])
            return m
        uv = ns.new("ShaderNodeUVMap")
        uv.uv_map = "Art pixels"
        alpha_out = t.outputs["Alpha"]
        if clip_img and clip_img.is_file():
            bw = float(bbox[2] - bbox[0])
            bh = float(bbox[3] - bbox[1])
            vm = ns.new("ShaderNodeVectorMath")
            vm.operation = "ADD"
            lk(uv.outputs[0], vm.inputs[0])
            add_driver(vm.inputs[1], "default_value", f"-g/{bw}", [("g", "gaze_x")], 0)
            add_driver(vm.inputs[1], "default_value", f"g/{bh}", [("g", "gaze_y")], 1)
            lk(vm.outputs[0], t.inputs[0])
            cm = tex_node(ns, clip_img)
            cu = ns.new("ShaderNodeUVMap")
            cu.uv_map = "Fixed aperture"
            lk(cu.outputs[0], cm.inputs[0])
            mul = ns.new("ShaderNodeMath")
            mul.operation = "MULTIPLY"
            lk(cm.outputs["Color"], mul.inputs[0])
            lk(t.outputs["Alpha"], mul.inputs[1])
            alpha_out = mul.outputs[0]
        else:
            lk(uv.outputs[0], t.inputs[0])
        color_out=t.outputs[0]
        if k=="mouth_closed" and joined_lips:
            # One carrier, one optical surface. Accumulate straight-alpha art in
            # premultiplied space first; independent translucent mouth planes would
            # leave holes or ghost ink where two vowels overlap.
            asum=None;csum=None
            for st,part in mouth_art.items():
                tt=t if st=="closed" else tex_node(ns,asset_root/part["file"])
                if st!="closed":lk(uv.outputs[0],tt.inputs[0])
                wgt=ns.new("ShaderNodeMath");wgt.operation="MULTIPLY"
                lk(tt.outputs["Alpha"],wgt.inputs[0])
                add_driver(wgt.inputs[1],"default_value","v",[("v","mix_"+st)])
                pre=ns.new("ShaderNodeVectorMath");pre.operation="SCALE"
                lk(tt.outputs[0],pre.inputs[0]);lk(wgt.outputs[0],pre.inputs["Scale"])
                if asum is None:asum=wgt.outputs[0];csum=pre.outputs[0]
                else:
                    add=ns.new("ShaderNodeMath");add.operation="ADD";lk(asum,add.inputs[0]);lk(wgt.outputs[0],add.inputs[1]);asum=add.outputs[0]
                    plus=ns.new("ShaderNodeVectorMath");plus.operation="ADD";lk(csum,plus.inputs[0]);lk(pre.outputs[0],plus.inputs[1]);csum=plus.outputs[0]
            den=ns.new("ShaderNodeMath");den.operation="MAXIMUM";den.inputs[1].default_value=1e-6;lk(asum,den.inputs[0])
            inv=ns.new("ShaderNodeMath");inv.operation="DIVIDE";inv.inputs[0].default_value=1;lk(den.outputs[0],inv.inputs[1])
            straight=ns.new("ShaderNodeVectorMath");straight.operation="SCALE";lk(csum,straight.inputs[0]);lk(inv.outputs[0],straight.inputs["Scale"])
            color_out,alpha_out=straight.outputs[0],asum
        def gain(signal):
            nonlocal alpha_out
            mul=ns.new("ShaderNodeMath"); mul.operation="MULTIPLY"
            lk(alpha_out,mul.inputs[0]);lk(signal,mul.inputs[1])
            alpha_out=mul.outputs[0]

        def atlas_masks(side):
            box,count,img,tone=lid_atlases[side]
            uv=ns.new("ShaderNodeUVMap");uv.uv_map="Calibrated lid pixels"
            uv_scale=ns.new("ShaderNodeVectorMath");uv_scale.operation="SCALE"
            lk(uv.outputs[0],uv_scale.inputs[0]);uv_scale.inputs["Scale"].default_value=1/count
            shift=ns.new("ShaderNodeVectorMath");shift.operation="ADD";lk(uv_scale.outputs[0],shift.inputs[0])
            rate=(count*count-1)*.5
            add_driver(shift.inputs[1],"default_value",f"(floor(v*{rate}+.5)%{count})/{count}",[("v","eye_"+side)],0)
            add_driver(shift.inputs[1],"default_value",f"({count}-1-floor(floor(v*{rate}+.5)/{count}))/{count}",[("v","eye_"+side)],1)
            sample=tex_node(ns,img);lk(shift.outputs[0],sample.inputs[0])
            sep=ns.new("ShaderNodeSeparateColor");lk(sample.outputs["Color"],sep.inputs[0])
            return sep.outputs["Red"],sep.outputs["Green"],tone

        side=k[-1]
        if side in profiles and (k.startswith("sclera_") or k.startswith("iris_")):
            slit,_,_=atlas_masks(side)
            # At registration, not even the feather around the eye is altered.
            neutral=ns.new("ShaderNodeMath");neutral.operation="MAXIMUM";lk(slit,neutral.inputs[0])
            add_driver(neutral.inputs[1],"default_value","max(0,1-100*v)",[("v","eye_"+side)])
            gain(neutral.outputs[0])
            if k.startswith("iris_"):
                shade=ns.new("ShaderNodeVectorMath");shade.operation="SCALE"
                lk(color_out,shade.inputs[0]);color_out=shade.outputs[0]
                add_driver(shade.inputs["Scale"],"default_value","1-.19*v",[("v","eye_"+side)])
        if k.startswith("lid_"):
            _,side,state=k.split("_",2)
            if side in profiles and state in state_tables["eye"]:
                gate=ns.new("ShaderNodeValue")
                add_driver(gate.outputs[0],"default_value",
                    {"open":"max(0,1-v/.56)","closed":"min(1,max(0,(v-1.61)/.20))","half":"1"}[state],
                    [("v","eye_"+side)])
                gain(gate.outputs[0])
        if k.startswith("ink_"):
            side=k[-1]
            _,stroke,tone=atlas_masks(side)
            color=ns.new("ShaderNodeRGB");color.outputs[0].default_value=(*tone,1.)
            color_out=color.outputs[0];alpha_out=stroke
            gate=ns.new("ShaderNodeValue")
            add_driver(gate.outputs[0],"default_value","min(1,v/.56)*min(1,max(0,(1.80-v)/.25))",[("v","eye_"+side)])
            gain(gate.outputs[0])
        if not joined_lips and k.startswith("mouth_") and k[6:] in MOUTH_STATES:
            strength=ns.new("ShaderNodeValue")
            add_driver(strength.outputs[0],"default_value","v",[("v","mix_"+k[6:])])
            gain(strength.outputs[0])
        lk(color_out, em.inputs[0])
        trans = ns.new("ShaderNodeBsdfTransparent")
        mix = ns.new("ShaderNodeMixShader")
        lk(alpha_out, mix.inputs[0])
        lk(trans.outputs[0], mix.inputs[1])
        lk(em.outputs[0], mix.inputs[2])
        lk(mix.outputs[0], out.inputs[0])
        return m

    def build_plane_mesh(k: str, box: tuple[int, int, int, int], z: float, nx_g: int, ny_g: int, artbox: list[int], col, clip_box=None):
        x0, y0, x1, y1 = box
        pts = []
        xy = []
        for j in range(ny_g + 1):
            for i in range(nx_g + 1):
                x = x0 + (x1 - x0) * i / nx_g
                y = y0 + (y1 - y0) * j / ny_g
                zz = z
                if k == "body":
                    zz += 0.012 * math.exp(-((x - cx) / 215.0) ** 2 - ((y - cy) / 185.0) ** 2)
                p = rel(x, y, zz)
                p.z -= z
                pts.append(p)
                xy.append((x, y))
        faces = [(j * (nx_g + 1) + i, (j + 1) * (nx_g + 1) + i, (j + 1) * (nx_g + 1) + i + 1, j * (nx_g + 1) + i + 1) for j in range(ny_g) for i in range(nx_g)]
        me = bpy.data.meshes.new(f"{k} | mesh")
        me.from_pydata(pts, [], faces)
        me.update()
        uv_sets = [("Art pixels", artbox)] + ([("Fixed aperture", clip_box)] if clip_box else [])
        for uv_name, bo in uv_sets:
            xx0, yy0, xx1, yy1 = bo
            uv = me.uv_layers.new(name=uv_name)
            for lp in me.loops:
                x, y = xy[lp.vertex_index]
                uv.data[lp.index].uv = ((x - xx0) / (xx1 - xx0), 1.0 - (y - yy0) / (yy1 - yy0))
        side=k[-1]
        if side in profiles and k.startswith(("iris_","sclera_","ink_")):
            x0,y0,x1,y1=lid_atlases[side][0]
            uv=me.uv_layers.new(name="Calibrated lid pixels")
            for lp in me.loops:
                x,y=xy[lp.vertex_index]
                uv.data[lp.index].uv=((x-x0)/(x1-x0),1-(y-y0)/(y1-y0))
        o = bpy.data.objects.new(k, me)
        o.location.z = z
        col.objects.link(o)
        return o, xy

    bg_img = _make_stage_backdrop_image(res_x, res_y, spec.get("backdrop_color_top", [28, 18, 38]), spec.get("backdrop_color_bottom", [8, 6, 14]))
    bg_obj, _ = build_plane_mesh("Backdrop | stage", (-2700, -3200, w_px + 2700, h_px + 3200), -1.1, 1, 1, [0, 0, w_px, h_px], c_stage)
    bg_obj.data.materials.append(build_layer_mat("Stage", bg_img, [0, 0, w_px, h_px], is_bg=True))

    # True near/far depth planes. Generated alpha discs remain packed / offline;
    # the bright inner core and wide halo use a single premultiplied-safe shader.
    rng=np.random.default_rng(154)
    for near,n in ((False,48),(True,16)):
        col=new_col("Atmosphere | near dust" if near else "Atmosphere | far dust")
        mat=bpy.data.materials.new(col.name);mat.use_nodes=True;mat.surface_render_method="BLENDED"
        ns=mat.node_tree.nodes;ns.clear();link=mat.node_tree.links.new
        uv=ns.new("ShaderNodeTexCoord"); dist=ns.new("ShaderNodeVectorMath");dist.operation="DISTANCE"
        link(uv.outputs["UV"],dist.inputs[0]);dist.inputs[1].default_value=(.5,.5,0)
        fall=ns.new("ShaderNodeValToRGB");r=fall.color_ramp;r.interpolation="EASE"
        r.elements[0].color=(.61 if near else .70,)*3+(1,)
        r.elements[1].position=.49;r.elements[1].color=(0,0,0,1)
        el=r.elements.new(.14 if near else .09);el.color=(.11,)*3+(1,)
        link(dist.outputs["Value"],fall.inputs[0])
        em=ns.new("ShaderNodeEmission");em.inputs[0].default_value=(.61,.37,.51,1) if near else (.46,.40,.57,1)
        tr=ns.new("ShaderNodeBsdfTransparent");mix=ns.new("ShaderNodeMixShader")
        link(fall.outputs[0],mix.inputs[0]);link(tr.outputs[0],mix.inputs[1]);link(em.outputs[0],mix.inputs[2])
        out=ns.new("ShaderNodeOutputMaterial");link(mix.outputs[0],out.inputs[0])
        z=.17 if near else -.54
        for j in range(n):
            # Reserve the portrait's central face corridor in front; back dust is occluded by art.
            u0=rng.uniform(.08,.92);v0=rng.uniform(-.03,1.02)
            if near and .22<u0<.78 and v0<.51: u0=.12 if u0<.5 else .88
            x,y=u0*w_px,v0*h_px
            radius=h_px*rng.uniform(*((.0025,.0070) if near else (.0015,.0035)))
            d,_=build_plane_mesh("Dust "+str(j),(x-radius,y-radius,x+radius,y+radius),z,1,1,[x-radius,y-radius,x+radius,y+radius],col)
            d.data.materials.append(mat)
            phi=float(rng.uniform(0,math.tau));amp=frame_h*(.051 if near else .027)
            for ax,trig in ((0,"sin"),(1,"cos")):
                add_driver(d,"location",f"{amp}*({trig}(v%{air_cycle}+{phi})+.26*{trig}(2*(v%{air_cycle})+{phi*.75}))",[("v","air_phase")],ax)

    def smooth01(v: float) -> float:
        v = max(0.0, min(1.0, v))
        return v * v * (3.0 - 2.0 * v)

    def arc_param(anchors, pt) -> float:
        a, b, c = [np.array(x, float) for x in anchors]
        q = np.array(pt, float)
        l1 = max(1e-6, float(np.linalg.norm(b - a)))
        l2 = max(1e-6, float(np.linalg.norm(c - b)))
        best = (1e12, 0.0)
        for p0, p1, base_len, seg_len in ((a, b, 0.0, l1), (b, c, l1, l2)):
            u = float(np.clip(np.dot(q - p0, p1 - p0) / (seg_len * seg_len), 0.0, 1.0))
            dist = float(np.linalg.norm(q - (p0 + u * (p1 - p0))))
            best = min(best, (dist, (base_len + u * seg_len) / (l1 + l2)))
        return best[1]

    clips_meta = manifest.get("clips", {})
    body_cut = float(spec.get("body_cutoff_y", h_px * 0.55))
    objects = {}
    face_box=layers.get("face_base",{"bbox":[.32*w_px,.06*h_px,.65*w_px,.29*h_px]})["bbox"]
    fw,fh=face_box[2]-face_box[0],face_box[3]-face_box[1]
    def center(name, fallback):
        bx0=layers.get(name,{}).get("bbox")
        return ((bx0[0]+bx0[2])/2,(bx0[1]+bx0[3])/2) if bx0 else fallback
    mx,my=center("mouth_closed",((face_box[0]+face_box[2])/2,face_box[1]+fh*.74))
    nose_x,nose_y=center("nose",(mx,my-.16*fh))
    def facial_depth(x,y):
        # Shallow convex cheeks with a narrower nasal ridge; sampling the *same*
        # physical surface for skin and all its printed features avoids sliding ink.
        e=((x-nose_x)/(.47*fw))**2+((y-nose_y)/(.41*fh))**2
        ridge=((x-nose_x)/(.11*fw))**2+((y-nose_y)/(.125*fh))**2
        return fw*(.19*math.exp(-e)+.075*math.exp(-ridge))*float(perf.get("facial_relief_gain",1.0))


    ink_layers=[]
    for side,(box,_,_,_) in lid_atlases.items():
        source=layers["lid_"+side+"_open"]
        ink_layers.append({"id":"ink_"+side,"file":source["file"],"bbox":box,"z":float(source["z"])+.00001})
    for lay in [*manifest["layers"], *ink_layers]:
        k = lay["id"]
        z = float(lay["z"])
        bx = [int(v) for v in lay["bbox"]]
        is_pupil = k.startswith("iris_") and k[-1] in clips_meta
        clip_box = clips_meta[k[-1]]["bbox"] if is_pupil else None
        clip_img = (asset_root / clips_meta[k[-1]]["file"]) if is_pupil else None
        x0, y0, x1, y1 = bx
        if clip_box:
            x0, y0 = min(x0, clip_box[0]) - 9, min(y0, clip_box[1]) - 9
            x1, y1 = max(x1, clip_box[2]) + 9, max(y1, clip_box[3]) + 9
        if k in hair_roots or k in ("body", "face_base"):
            nx_g = max(7, round(42 * (x1 - x0) / max(1, max(x1 - x0, y1 - y0))))
            ny_g = max(7, round(54 * (y1 - y0) / max(1, max(x1 - x0, y1 - y0))))
        elif k.startswith(("lid_","iris_","sclera_")):
            nx_g, ny_g = 24, 14
        else:
            nx_g, ny_g = 10, 8
        col = c_hair if (k in hair_roots or k.startswith("clip_")) else (c_body if k in ("body", "face_base") else c_face)
        o, xy = build_plane_mesh(k, (x0, y0, x1, y1), z, nx_g, ny_g, bx, col, clip_box)
        objects[k] = o
        o["registered_source_bbox"] = bx
        o["depth_m"] = z
        o["source_layer"] = k
        o.data.materials.append(build_layer_mat(k, asset_root / lay["file"], bx, clip_img))

        def grp(name: str):
            return o.vertex_groups.get(name) or o.vertex_groups.new(name=name)

        for vi, (x, y) in enumerate(xy):
            if k == "body":
                neck = smooth01((ny + 63 - y) / 163.0) * smooth01((x - (nx - 186)) / 68.0) * smooth01(((nx + 154) - x) / 75.0)
                chest = 0.88 * math.exp(-((x - cx) / 215.0) ** 2 - ((y - cy) / 216.0) ** 2) * (1.0 - neck)
                shoulder = 0.74 * math.exp(-((x - sx) / 309.0) ** 2 - ((y - sy) / 143.0) ** 2) * (1.0 - neck - chest)
                if y > body_cut:
                    chest = shoulder = 0.0
                head_w = neck * smooth01((ny + 17 - y) / 116.0)
                wg = {"Head": head_w, "Neck": neck - head_w, "Chest": chest, "Shoulders": shoulder, "Stage": max(0.0, 1.0 - neck - chest - shoulder)}
            elif k == "face_base":
                neck = 0.32 * smooth01((y - (ny - 95)) / 77.0) * smooth01((x - (nx - 170)) / 75.0) * smooth01(((nx + 164) - x) / 63.0)
                wg = {"Head": 1.0 - neck, "Neck": neck}
            elif k in hair_roots:
                t = arc_param(hair_roots[k], (x, y))
                w = smooth01((t - 0.16) / 0.64)
                tip = smooth01((t - 0.43) / 0.57)
                wg = {f"{k} / root": 1.0 - w, f"{k} / middle": w * (1.0 - tip), f"{k} / tip": w * tip}
            else:
                wg = {"Head": 1.0}
            for bname, weight in wg.items():
                if weight > 1e-7:
                    grp(bname).add([vi], float(weight), "REPLACE")

        mod = o.modifiers.new("ArtMesh Deformation", "ARMATURE")
        mod.object = rig
        mod.use_deform_preserve_volume = False

        def morph(label,fn,expr,props,negative=False):
            if not o.data.shape_keys: o.shape_key_add(name="Basis")
            sk=o.shape_key_add(name=label); sk.slider_min=-1.0 if negative else 0.0
            for vi,(x,y) in enumerate(xy):
                dx,dy=fn(x,y);v=rel(x+dx,y+dy,z)-rel(x,y,z)
                sk.data[vi].co=o.data.vertices[vi].co+v
            add_driver(sk,"value",expr,props)

        facial=k=="face_base" or col==c_face
        if facial:
            morph("Turning cheek relief",lambda x,y:(facial_depth(x,y),0),"sin(v)",[("v","pose_yaw")],True)
            morph("Nodding cheek relief",lambda x,y:(0,facial_depth(x,y)),"sin(v)",[("v","pose_pitch")],True)
            def jaw_field(x,y):
                vx=(x-mx)/fw;vy=(y-my)/fh
                influence=math.exp(-((vx/.31)**2)-((vy-.065)/.17)**2)
                return fw*.014*vx*influence, fh*float(perf.get("jaw_travel_face_fraction",.049))*influence
            morph("Mandible and cheek release",jaw_field,"v",[("v","jaw_open")])
        if k=="mouth_closed" and joined_lips:
            by_lip=bx[1]+.14*(bx[3]-bx[1])
            # Mouth starts on the original pixels. As the voice opens, keep the
            # upper contact stable and swing the lower lip down with the jaw.
            morph("Articulated lip gape",lambda x,y:((x-mx)*.28,max(0.,y-by_lip)*1.24),
                  "v",[("v","jaw_open")])
            # Morph registered bounds as phonemes blend so the outer lip contour
            # and oral aperture meet in space before interpolating pigments.
            for st,part in mouth_art.items():
                if st=="closed":continue
                xb,yb,xe,ye=part["bbox"]
                def lip_frame(x,y):
                    u=(x-bx[0])/max(1,bx[2]-bx[0]);v=(y-bx[1])/max(1,bx[3]-bx[1])
                    return xb+u*(xe-xb)-x,yb+v*(ye-yb)-y
                morph("Articulator "+st,lip_frame,"v",[("v","mix_"+st)])
        if k.startswith("mouth_") and k[6:] in MOUTH_STATES and k[6:] not in ("closed","smirk"):
            mid_y=(bx[1]+bx[3])*.5
            morph("Inner lip aperture",lambda x,y:(0,-(y-mid_y)*.48),"1-v",[("v","jaw_open")])
        if k.startswith("brow_"):
            side=k.split("_")[1]
            morph("Orbicularis follow",lambda x,y:(0,.0052*fh),"v*.5",[("v","eye_"+side)])
        # State visibility drivers
        cond = None
        for prefix in ("lid", "brow"):
            if k.startswith(prefix + "_"):
                _, side, state = k.split("_", 2)
                cat = "eye" if prefix == "lid" else "brow"
                if state in state_tables[cat]:
                    cond = (f"{cat}_{side}", f"abs(v-{state_tables[cat].index(state)})>0.49")
        if k.startswith("lid_") and k.split("_")[1] in profiles:
            _,side,state=k.split("_",2)
            limits={"open":"v>=.56","closed":"v<=1.61","half":"v>=0"}
            if state in limits: cond=("eye_"+side,limits[state])
        if k.startswith("ink_"):
            cond=("eye_"+k[-1],"v<=0 or v>=1.80")
        if is_pupil or k.startswith("sclera_"):
            cond = (f"eye_{k[-1]}", "v>=1.92" if k[-1] in profiles else "v>1.5")
        if k.startswith("mouth_"):
            m_st = k.split("_", 1)[1]
            if m_st in state_tables["mouth"]:
                cond = (("mouth","v>=0") if m_st!="closed" else None) if joined_lips else ("mix_"+m_st,"v<.0001")
        if cond:
            for prop in ("hide_render", "hide_viewport"):
                add_driver(o, prop, cond[1], [("v", cond[0])])

    # Keyframe animation from solved motion JSONs
    takes = []
    voiced_file = rig_dir / "motion_voiced.json"
    idle_file = rig_dir / "motion_idle.json"
    voiced_data = json.loads(voiced_file.read_text(encoding="utf-8")) if voiced_file.is_file() else None
    idle_data = json.loads(idle_file.read_text(encoding="utf-8")) if idle_file.is_file() else None
    if voiced_data:
        takes.append((1, voiced_data))
        scene.frame_start = 1
        scene.frame_end = int(voiced_data["frames"])
    if idle_data:
        idle_base = 501 if voiced_data else 1
        takes.append((idle_base, idle_data))
        if not voiced_data:
            scene.frame_start = 1
            scene.frame_end = int(idle_data["frames"])

    frames = [(base + p["f"], p) for base, data in takes for p in data["poses"]]

    def set_anim(ob, path: str, vals, index: int = -1, step: bool = False):
        if not vals:
            return
        ob.keyframe_insert(data_path=path, index=index, frame=vals[0][0])
        act = ob.animation_data.action
        bag = action_get_channelbag_for_slot(act, ob.animation_data.action_slot)
        fc = bag.fcurves.find(path, index=max(index, 0))
        assert fc is not None, (ob.name, path, index)
        kp = fc.keyframe_points
        kp.clear()
        kp.add(len(vals))
        kp.foreach_set("co", np.array(vals, dtype=np.float32).ravel())
        typ = "CONSTANT" if step else "LINEAR"
        for pt in kp:
            pt.interpolation = typ
        fc.update()

    def chan(ob, path: str, fn, index: int = -1, step: bool = False):
        set_anim(ob, path, [(f, fn(p)) for f, p in frames], index=index, step=step)

    if frames:
        for ax in range(3):
            chan(rig, 'pose.bones["Head"].rotation_euler', lambda p, i=ax: p["head"][i], ax)
            for seg, fac in (("middle", 0.55), ("tip", 1.15)):
                for k in hair_roots:
                    chan(rig, f'pose.bones["{k} / {seg}"].rotation_euler', lambda p, k=k, i=ax, f=fac, seg=seg: (p.get("hair_tip",p["hair"]) if seg=="tip" else p["hair"])[k][i] * f, ax)
        for bname, ay, az in (("Neck", frame_h*.0018, frame_h*.0012), ("Chest", frame_h*.008, frame_h*.013), ("Shoulders", frame_h*.0066, frame_h*.004)):
            chan(rig, f'pose.bones["{bname}"].location', lambda p, a=ay: a * p["breath"], 1)
            chan(rig, f'pose.bones["{bname}"].location', lambda p, a=az: a * p["breath"], 2)
        chan(rig, 'pose.bones["Chest"].scale', lambda p: 1.0 + 0.015 * p["breath"], 0)
        chan(rig,'pose.bones["Stage"].rotation_euler',lambda p:.035*p["head"][2],2)
        chan(rig,'pose.bones["Stage"].location',lambda p:frame_h*.009*math.sin(p["head"][1]),0)
        values=[(base+p["f"],math.tau*p["f"]/max(1,data["frames"])) for base,data in takes for p in data["poses"]]
        set_anim(rig,'["air_phase"]',values)
        chan(rig,'["pose_yaw"]',lambda p:p["head"][1])
        chan(rig,'["pose_pitch"]',lambda p:p["head"][0])
        # Missing vowel drawings use a related *authored* pose, never disappear.
        substitutions={"a":("o","e"),"e":("i","a"),"i":("e","a"),"o":("u","a"),"u":("o","e"),"smirk":("closed",)}
        admitted={st:next((q for q in (st,*substitutions.get(st,()),"closed") if q in mouth_art),st) for st in MOUTH_STATES}
        for st in MOUTH_STATES:
            def mixed(p,st=st):
                weights=p.get("mouth_mix",{p["mouth"]:1.0})
                return sum(weights.get(k,0.) for k,target in admitted.items() if target==st)
            chan(rig,f'["mix_{st}"]',mixed)
        for side, sidx in (("L", 0), ("R", 1)):
            for cat in ("eye", "brow"):
                if cat=="eye" and side in profiles:
                    chan(rig,f'["eye_{side}"]',lambda p,sidx=sidx:2*p.get("blink",state_tables["eye"].index(p["eye"][sidx])/2))
                else:
                    chan(rig, f'["{cat}_{side}"]', lambda p, sidx=sidx, cat=cat: state_tables[cat].index(p[cat][sidx]), step=True)
        chan(rig, '["mouth"]', lambda p: state_tables["mouth"].index(p["mouth"]), step=True)
        chan(rig, '["gaze_x"]', lambda p: p["gaze_px"][0])
        chan(rig, '["gaze_y"]', lambda p: p["gaze_px"][1])
        chan(rig, '["jaw_open"]', lambda p: p.get("jaw",p["mouth_open"]))

        chan(cam_take, "location", lambda p: cam_dist * math.sin(p["orbit"]), 0)
        chan(cam_take, "location", lambda p: cam_dist * math.cos(p["orbit"]), 2)
        chan(cam_take, "rotation_euler", lambda p: p["orbit"], 1)
        chan(cam_take.data, "lens", lambda p: cam_dist * 24.0 / (frame_h * p["camera_source_view"][2] / h_px))
        chan(cam_take.data, "shift_x", lambda p: (p["camera_source_view"][0] - w_px * 0.5) / p["camera_source_view"][2])
        chan(cam_take.data, "shift_y", lambda p: (h_px * 0.5 - p["camera_source_view"][1]) / p["camera_source_view"][2])

    # Create dedicated Idle & Registration scenes
    if voiced_data and idle_data:
        idle_sc = scene.copy()
        idle_sc.use_fake_user = True
        idle_sc.name = "02 | IDLE"
        idle_sc.frame_start = 501
        idle_sc.frame_end = 500 + int(idle_data["frames"])
        idle_sc.frame_set(501)

    reg_sc = scene.copy()
    reg_sc.use_fake_user = True
    reg_sc.name = "03 | REGISTRATION"
    reg_sc.camera = cam_reg
    reg_sc.render.resolution_x = w_px
    reg_sc.render.resolution_y = h_px
    reg_sc.frame_start = 1
    reg_sc.frame_end = 1
    reg_sc.frame_set(1)

    # Pack mix.wav if present
    mix_path = None
    if spec.get("audio_mix_path"):
        mp = Path(spec["audio_mix_path"])
        mix_path = mp if mp.is_absolute() else (spec_path.parent / mp).resolve()
    elif (work / "audio" / "mix.wav").is_file():
        mix_path = work / "audio" / "mix.wav"
    if mix_path and mix_path.is_file():
        try:
            ed = scene.sequence_editor_create()
            st = ed.strips.new_sound("Master Mix", str(mix_path), 1, 1)
            st.sound.pack()
        except Exception as exc:
            print("AUDIO_PACK_WARN", exc, flush=True)

    bpy.context.window.scene = scene
    scene.frame_set(1)
    bpy.context.view_layer.update()
    readme = bpy.data.texts.new("PUPPET | README")
    readme.write(
        f"{title} — Blender 4.5+ 2.5D Live2D Puppet\n"
        "Select 'Puppet | performance rig' to adjust eye_L/R (continuous 0..2), brow_L/R, mix_* phonemes, jaw_open and gaze_x/y.\n"
        "03 | REGISTRATION renders exact native-pixel rest alignment.\n"
    )
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(out_blend), compress=True)

    # Subpixel rest-frame projection check in 03 | REGISTRATION
    bpy.context.window.scene = reg_sc
    reg_sc.frame_set(1)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    proj_err = {}
    for lay in manifest["layers"]:
        if not lay.get("visible", True):
            continue
        k = lay["id"]
        o = objects[k]
        oo = o.evaluated_get(dg)
        me = oo.data
        uv = me.uv_layers.get("Art pixels")
        bx = lay["bbox"]
        vmap = {lp.vertex_index: uv.data[lp.index].uv for lp in me.loops}
        ds = []
        for vi, uv_c in vmap.items():
            q = world_to_camera_view(reg_sc, cam_reg, oo.matrix_world @ me.vertices[vi].co)
            tx = bx[0] + uv_c.x * (bx[2] - bx[0])
            ty = bx[1] + (1.0 - uv_c.y) * (bx[3] - bx[1])
            ds.append(math.hypot(q.x * w_px - tx, (1.0 - q.y) * h_px - ty))
        if ds:
            proj_err[k] = round(max(ds), 6)

    max_err = max(proj_err.values()) if proj_err else 0.0
    build_meta = {
        "blender": bpy.app.version_string,
        "blend": str(out_blend),
        "layer_count": len(manifest["layers"]),
        "derived_lid_controls": len(lid_atlases),
        "max_projection_error_px": max_err,
        "per_layer_projection_error_px": proj_err,
        "packed_images": sum(im.packed_file is not None for im in bpy.data.images),
        "scenes": [sc.name for sc in bpy.data.scenes],
        "pass": bool(max_err < 0.05),
    }
    (qa_dir / "build.json").write_text(json.dumps(build_meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not build_meta["pass"]:
        raise RuntimeError(f"Rest projection error too high: {max_err}px")
    print("LIVE2D_RIG_OK", len(manifest["layers"]), f"max_err={max_err:.6f}px", out_blend, flush=True)


if __name__ == "__main__":
    main()
