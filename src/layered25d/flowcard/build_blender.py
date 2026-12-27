"""Blender 4.5+ Cycles physical flow-card builder parameterized by FlowCardSpec."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

import bpy
from bpy_extras.anim_utils import action_get_channelbag_for_slot
from mathutils import Vector
import numpy as np


def _parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--work-dir", required=True)
    ap.add_argument("--out-blend", required=True)
    ap.add_argument("--samples", type=int, default=0)
    return ap.parse_args(argv)


def _colorhex(h: str, a: float = 1.0) -> tuple[float, float, float, float]:
    h = h.strip().lstrip("#")
    vals = [int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
    lin = [v / 12.92 if v < 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in vals]
    return (lin[0], lin[1], lin[2], a)


def main() -> None:
    args = _parse_args()
    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    work = Path(args.work_dir).resolve()
    art = work / "art"
    qa = work / "qa"
    out_blend = Path(args.out_blend).resolve()
    out_blend.parent.mkdir(parents=True, exist_ok=True)
    qa.mkdir(parents=True, exist_ok=True)

    man = json.loads((art / "look_manifest.json").read_text(encoding="utf-8"))
    pdata = json.loads((art / "particles.json").read_text(encoding="utf-8"))
    theme = spec.get("theme", {})

    title_en = str(spec.get("title_en", "COLLECTOR")).upper()
    series = str(spec.get("series", "ARCHIVE")).upper()
    code = str(spec.get("code", "C—01"))
    res_x, res_y = [int(v) for v in spec.get("render_resolution", [1120, 1400])]
    samples = int(args.samples or spec.get("cycles_samples", 35))
    fps = int(pdata["fps"])
    n_frames = int(pdata["frames"])
    loop_end = n_frames - 1

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = f"{title_en} / {series}"
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.025
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 10
    scene.cycles.diffuse_bounces = 2
    scene.cycles.glossy_bounces = 4
    scene.cycles.transparent_max_bounces = 22
    scene.cycles.transmission_bounces = 4
    scene.cycles.sample_clamp_indirect = 4.0
    scene.cycles.use_animated_seed = False
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100
    scene.render.fps = fps
    scene.frame_start = 1
    scene.frame_end = loop_end
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.compression = 15
    scene.display_settings.display_device = "sRGB"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0

    def new_col(name: str):
        c = bpy.data.collections.new(name)
        scene.collection.children.link(c)
        return c

    c_ctrl = new_col("00 | Controller and camera")
    c_metal = new_col("01 | Machined shell")
    c_print = new_col("02 | Duplex engraving")
    c_rear = new_col("03 | Rear holographic chamber")
    c_art = new_col("04 | Portrait plate")
    c_front = new_col("05 | Front fluid chamber")
    c_opt = new_col("06 | Optical window and face guard")
    c_stage = new_col("10 | Lighting and backdrop")

    def empty(name: str, col, loc=(0, 0, 0), parent=None):
        o = bpy.data.objects.new(name, None)
        col.objects.link(o)
        o.empty_display_type = "PLAIN_AXES"
        o.empty_display_size = 0.13
        o.parent = parent
        o.location = loc
        return o

    root_ctrl = empty("FLOWCARD | Card tilt", c_ctrl)
    root_ctrl.rotation_mode = "XYZ"
    root_ctrl["design"] = f"{title_en} / {series} / {code}"
    root_ctrl["loop"] = f"Frames 1–{loop_end} output; {n_frames} closure. 121 reverse; 130 edge."

    groups = {}
    for idx, (k, col) in enumerate(
        [
            ("machining", c_metal),
            ("duplex print", c_print),
            ("rear chamber", c_rear),
            ("portrait", c_art),
            ("front chamber", c_front),
            ("glazing", c_opt),
        ]
    ):
        e = empty(f"{k} | layer root", col, parent=root_ctrl)
        e["layer_index"] = idx
        groups[k] = e

    def make_mat(name: str):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        tr = m.node_tree
        ns = tr.nodes
        ns.clear()
        out = ns.new("ShaderNodeOutputMaterial")
        out.location = (620, 160)
        return m, ns, tr.links.new, out

    def mathop(ns, lk, op: str, a, b=None):
        node = ns.new("ShaderNodeMath")
        node.operation = op
        for i, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                node.inputs[i].default_value = float(v)
            else:
                lk(v, node.inputs[i])
        return node.outputs[0]

    def emit(ns, lk, col_in, strength=1.0):
        em = ns.new("ShaderNodeEmission")
        if isinstance(col_in, tuple):
            em.inputs["Color"].default_value = col_in
        else:
            lk(col_in, em.inputs["Color"])
        if isinstance(strength, (int, float)):
            em.inputs["Strength"].default_value = float(strength)
        else:
            lk(strength, em.inputs["Strength"])
        return em.outputs[0]

    def bsdf(label: str, ns, lk, color_rgba, metallic: float, rough: float, film: float = 0.0):
        q = ns.new("ShaderNodeBsdfPrincipled")
        q.label = label
        q.inputs["Base Color"].default_value = color_rgba
        q.inputs["Metallic"].default_value = metallic
        q.inputs["Roughness"].default_value = rough
        q.inputs["IOR"].default_value = 1.48
        if film and "Thin Film Thickness" in q.inputs:
            q.inputs["Thin Film Thickness"].default_value = film
            q.inputs["Thin Film IOR"].default_value = 1.46
        return q

    def mix_sh(ns, lk, a, b, fac):
        node = ns.new("ShaderNodeMixShader")
        if isinstance(fac, (int, float)):
            node.inputs[0].default_value = float(fac)
        else:
            lk(fac, node.inputs[0])
        lk(a, node.inputs[1])
        lk(b, node.inputs[2])
        return node.outputs[0]

    def brushed(name: str, hex_col: str, rough: float, metallic: float = 0.85, film: float = 0.0):
        m, ns, lk, out = make_mat(name)
        q = bsdf(name, ns, lk, _colorhex(hex_col), metallic, rough, film)
        tex = ns.new("ShaderNodeTexNoise")
        tc = ns.new("ShaderNodeTexCoord")
        vm = ns.new("ShaderNodeVectorMath")
        vm.operation = "MULTIPLY"
        vm.inputs[1].default_value = (22, 320, 25)
        lk(tc.outputs["Generated"], vm.inputs[0])
        lk(vm.outputs[0], tex.inputs["Vector"])
        tex.inputs["Scale"].default_value = 8.0
        tex.inputs["Detail"].default_value = 2.0
        s = mathop(ns, lk, "MULTIPLY_ADD", tex.outputs["Fac"], 0.11)
        s.node.inputs[2].default_value = rough - 0.062
        lk(s, q.inputs["Roughness"])
        micro = ns.new("ShaderNodeBump")
        micro.inputs["Strength"].default_value = .19
        micro.inputs["Distance"].default_value = .0007
        lk(tex.outputs["Fac"], micro.inputs["Height"])
        lk(micro.outputs[0], q.inputs["Normal"])
        q.inputs["Anisotropic"].default_value = .48
        lk(q.outputs[0], out.inputs[0])
        return m

    titanium = brushed("01 · Titanium shell", theme.get("metal_titanium", "282f3c"), 0.273)
    nickel = brushed("01 · Pearl nickel edge", theme.get("metal_nickel", "8594a8"), 0.185, 0.89)
    lacquer = brushed("01 · Lacquer seal", theme.get("metal_lacquer", "222633"), 0.280, 0.64, 118.0)
    carbon = brushed("01 · Carbon backing", theme.get("metal_carbon", "202126"), 0.36, 0.72)
    glazedrim = brushed("01 · Optical chamfer", "5f6e86", 0.18, 0.68)

    w_px, h_px = man["canvas_px"]
    to_world = lambda pt: ((pt[0] - w_px * 0.5) * 0.002, (h_px * 0.5 - pt[1]) * 0.002)
    outer_w = [to_world(pt) for pt in man["outer_px"]]
    inner_w = [to_world(pt) for pt in man["window_px"]]

    def inset_poly(poly, dx: float, dy: float, center=(0.0, 0.0)):
        cx, cy = center
        rx = max(abs(x - cx) for x, _ in poly)
        ry = max(abs(y - cy) for _, y in poly)
        return [(cx + (x - cx) * (rx - dx) / rx, cy + (y - cy) * (ry - dy) / ry) for x, y in poly]

    def make_mesh(name: str, verts, faces, col, parent=None, mats=None, loc=(0, 0, 0)):
        me = bpy.data.meshes.new(name + " | geom")
        me.from_pydata(verts, [], faces)
        me.update()
        ob = bpy.data.objects.new(name, me)
        col.objects.link(ob)
        ob.parent = parent
        ob.location = loc
        if mats:
            for m in (mats if isinstance(mats, list) else [mats]):
                me.materials.append(m)
        return ob

    def ring_shell(name: str, bands, mats, parent):
        verts = []
        faces = []
        n = len(bands[0][0])
        for shape, z in bands:
            verts.extend((x, y, z) for x, y in shape)
        for j in range(len(bands) - 1):
            for i in range(n):
                faces.append((j * n + i, j * n + (i + 1) % n, (j + 1) * n + (i + 1) % n, (j + 1) * n + i))
        o = make_mesh(name, verts, faces, c_metal, parent, mats)
        for i, poly in enumerate(o.data.polygons):
            poly.material_index = min(i // n, len(mats) - 1)
        return o

    mach_root = groups["machining"]
    ring_shell(
        "Machined perimeter | 7 connected bands",
        [
            (inset_poly(outer_w, 0.038, 0.036), -0.062),
            (inset_poly(outer_w, 0.013, 0.013), -0.055),
            (outer_w, -0.036),
            (outer_w, -0.012),
            (outer_w, 0.003),
            (outer_w, 0.029),
            (outer_w, 0.101),
            (inset_poly(outer_w, 0.027, 0.027), 0.145),
            (inset_poly(outer_w, 0.047, 0.044), 0.151),
        ],
        [carbon, nickel, titanium, lacquer, nickel, titanium, titanium, nickel],
        mach_root,
    )
    make_mesh(
        "Back substrate | carbon composite",
        [(x, y, 0.0) for x, y in inset_poly(outer_w, 0.028, 0.028)],
        [tuple(range(len(outer_w)))],
        c_metal,
        mach_root,
        carbon,
        loc=(0, 0, -0.0615),
    )
    win_center = (0.0, 0.19)
    ring_shell(
        "Raised front window frame",
        [
            (inset_poly(outer_w, 0.048, 0.046), 0.151),
            (inset_poly(inner_w, -0.019, -0.019, win_center), 0.151),
            (inset_poly(inner_w, -0.004, -0.004, win_center), 0.158),
            (inset_poly(inner_w, 0.010, 0.010, win_center), 0.151),
            (inset_poly(inner_w, 0.010, 0.010, win_center), 0.045),
        ],
        [titanium, nickel, glazedrim, lacquer],
        mach_root,
    )
    ring_shell(
        "Acrylic window lip",
        [
            (inset_poly(inner_w, 0.009, 0.009, win_center), 0.034),
            (inset_poly(inner_w, 0.001, 0.001, win_center), 0.037),
            (inset_poly(inner_w, 0.001, 0.001, win_center), 0.144),
            (inset_poly(inner_w, 0.030, 0.026, win_center), 0.149),
        ],
        [lacquer, titanium, glazedrim],
        mach_root,
    )

    def make_layer(name: str, z: float, col, parent, mat, poly=None, opposite: bool = False, grid=None):
        if grid:
            nx, ny = grid
            pts = [(2.52 * (i / nx - 0.5), 3.52 * (j / ny - 0.5)) for j in range(ny + 1) for i in range(nx + 1)]
            faces = [(j * (nx + 1) + i, j * (nx + 1) + i + 1, (j + 1) * (nx + 1) + i + 1, (j + 1) * (nx + 1) + i) for j in range(ny) for i in range(nx)]
        else:
            pts = list(poly if poly else outer_w)
            faces = [tuple(range(len(pts)) if opposite else reversed(range(len(pts))))]
        o = make_mesh(name, [(x, y, 0.0) for x, y in pts], faces, col, parent, mat, loc=(0, 0, z))
        uv = o.data.uv_layers.new(name="Registered card UV")
        for lp in o.data.loops:
            x, y = pts[lp.vertex_index]
            uv.data[lp.index].uv = (0.5 - x / 2.52 if opposite else x / 2.52 + 0.5, y / 3.52 + 0.5)
        return o

    loaded = {}

    def load_img(k: str):
        if k not in loaded:
            fn = f"{k}.png"
            im = bpy.data.images.load(str(art / fn), check_existing=True)
            im.name = f"CARD - {fn}"
            im.alpha_mode = "STRAIGHT"
            im.colorspace_settings.name = "sRGB"
            im.pack()
            im.filepath = f"//art/{fn}"
            loaded[k] = im
        return loaded[k]

    def tex_node(ns, lk, k: str):
        t = ns.new("ShaderNodeTexImage")
        t.image = load_img(k)
        t.extension = "CLIP"
        t.interpolation = "Linear"
        return t

    def ink_mat(name: str, key: str, opacity: float = 1.0, reflect: float = 0.0, film: float = 0.0):
        m, ns, lk, out = make_mat(name)
        t = tex_node(ns, lk, key)
        src = emit(ns, lk, t.outputs["Color"])
        if reflect:
            q = bsdf(name, ns, lk, _colorhex("706070"), 0.73, 0.255, film)
            lk(t.outputs["Color"], q.inputs["Base Color"])
            if key in ("back", "chrome_front"):
                h = tex_node(ns, lk, key + "_height")
                r = tex_node(ns, lk, key + "_roughness")
                for plate in (h,r):
                    plate.image.colorspace_settings.name = "Non-Color"
                bump = ns.new("ShaderNodeBump")
                bump.inputs["Strength"].default_value = .29
                bump.inputs["Distance"].default_value = .0019
                lk(h.outputs["Color"], bump.inputs["Height"])
                lk(bump.outputs[0], q.inputs["Normal"])
                lk(r.outputs["Color"], q.inputs["Roughness"])
                q.inputs["Anisotropic"].default_value = .48
            src = mix_sh(ns, lk, src, q.outputs[0], reflect)
        tr = ns.new("ShaderNodeBsdfTransparent").outputs[0]
        w = mathop(ns, lk, "MULTIPLY", t.outputs["Alpha"], opacity)
        lk(mix_sh(ns, lk, tr, src, w), out.inputs["Surface"])
        return m

    make_layer("Substrate | rear window floor", 0.048, c_rear, groups["rear chamber"], ink_mat("02 · Window floor", "window_back"), inner_w)
    make_layer("Face engravings | front bezel", 0.156, c_print, groups["duplex print"], ink_mat("02 · Front bezel", "chrome_front", 1.0, 0.19, 85.0), inset_poly(outer_w, 0.011, 0.011))
    make_layer("Reverse engraving | back artwork", -0.0634, c_print, groups["duplex print"], ink_mat("02 · Reverse print", "back", 1.0, 0.29, 208.0), inset_poly(outer_w, 0.040, 0.037), opposite=True)
    make_layer("Rear diffraction | iridescent foil", 0.068, c_rear, groups["rear chamber"], ink_mat("03 · Rear foil", "foil_back", 1.24, 0.26, 306.0), inner_w)
    make_layer("Front etched foil | face excluded", 0.141, c_opt, groups["glazing"], ink_mat("06 · Front foil", "foil_front", 0.86, 0.20, 269.0), inner_w)

    # Portrait with 3-state blink mixer + subtle chest breath shape key (face fixed)
    pm, ns, lk, om = make_mat("04 · Portrait Master")
    cr = [tex_node(ns, lk, k) for k in ("portrait", "portrait_half", "portrait_closed")]

    def mix_rgb(a, b, fac):
        n = ns.new("ShaderNodeMix")
        n.data_type = "RGBA"
        lk(fac, n.inputs["Factor"])
        lk(a, n.inputs["A"])
        lk(b, n.inputs["B"])
        return n.outputs["Result"]

    half_val = ns.new("ShaderNodeValue")
    half_val.name = "HALF_EYE"
    closed_val = ns.new("ShaderNodeValue")
    closed_val.name = "CLOSED_EYE"
    co = mix_rgb(mix_rgb(cr[0].outputs["Color"], cr[1].outputs["Color"], half_val.outputs[0]), cr[2].outputs["Color"], closed_val.outputs[0])
    lk(mix_sh(ns, lk, ns.new("ShaderNodeBsdfTransparent").outputs[0], emit(ns, lk, co), cr[0].outputs["Alpha"]), om.inputs[0])

    por = make_layer("Portrait | registered plate", 0.112, c_art, groups["portrait"], pm, grid=(19, 24))
    por.shape_key_add(name="Basis")
    pkey = por.shape_key_add(name="Chest breath | face fixed")
    for vp in pkey.data:
        u = max(0.0, min(1.0, (0.1 - vp.co.y) / 1.12))
        u = u * u * (3.0 - 2.0 * u)
        t = math.exp(-((vp.co.x - 0.05) / 0.85) ** 2)
        vp.co.y += u * t * 0.037
        vp.co.x += (vp.co.x - 0.047) * u * t * 0.014

    for layer, z in (("depth_rear", .072), ("depth_front", .131)):
        if layer in man.get("depth_layers", []):
            sheet = make_layer("Registered illustration / " + layer, z, c_art, groups["portrait"],
                               ink_mat("04 · " + layer, layer), inner_w)
            gain = (9.45 - z) / (9.45 - por.location.z)
            sheet.scale = (gain, gain, 1.0)

    # Clear front optical window with UV face-guard exclusion
    fx, fy = man["face_protection_center_px"]
    frx, fry = man["face_protection_radii_px"]
    gm, gns, glk, gout = make_mat("06 · Clear acrylic | Fresnel + face guard")
    guv = gns.new("ShaderNodeTexCoord").outputs["UV"]
    gdif = gns.new("ShaderNodeVectorMath")
    gdif.operation = "SUBTRACT"
    glk(guv, gdif.inputs[0])
    gdif.inputs[1].default_value = (fx / w_px, 1.0 - fy / h_px, 0.0)
    gw = gns.new("ShaderNodeVectorMath")
    gw.operation = "MULTIPLY"
    glk(gdif.outputs[0], gw.inputs[0])
    gw.inputs[1].default_value = (w_px / frx, h_px / fry, 0.0)
    gdd = gns.new("ShaderNodeVectorMath")
    gdd.operation = "LENGTH"
    glk(gw.outputs[0], gdd.inputs[0])
    grr = gns.new("ShaderNodeMapRange")
    grr.clamp = True
    grr.interpolation_type = "SMOOTHERSTEP"
    grr.inputs["From Min"].default_value = 0.96
    grr.inputs["From Max"].default_value = 1.48
    glk(gdd.outputs["Value"], grr.inputs["Value"])
    glv = gns.new("ShaderNodeLayerWeight")
    glv.inputs[0].default_value = 0.44
    glv_lobe = mathop(gns, glk, "MULTIPLY_ADD", glv.outputs["Fresnel"], 0.165)
    glv_lobe.node.inputs[2].default_value = 0.016
    ghaz = mathop(gns, glk, "MULTIPLY", glv_lobe, grr.outputs["Result"])
    gill = bsdf("Optical glaze", gns, glk, _colorhex("c5c8df"), 0.91, 0.155, 295.0)
    glk(mix_sh(gns, glk, gns.new("ShaderNodeBsdfTransparent").outputs[0], gill.outputs[0], ghaz), gout.inputs[0])

    front_window = make_layer("Clear front window | face protected", 0.150, c_opt, groups["glazing"], gm, inset_poly(inner_w, 0.014, 0.012, win_center))
    front_window["face_uv_center"] = [round(fx / w_px, 5), round(1.0 - fy / h_px, 5)]

    # Two optical sheets. Small discrete grains carry the pigment and moving
    # reflected color; the surrounding oil is clear, not a filled band.
    bath_controls = []
    for near, z in [(False,.085), (True,.137)]:
        m, ns, lk, om = make_mat("Clear oil / " + ("front mica" if near else "rear mica"))
        uv = ns.new("ShaderNodeTexCoord").outputs["UV"]
        mapping = ns.new("ShaderNodeMapping")
        mapping.inputs["Scale"].default_value=(1.,1.40,1.)
        lk(uv,mapping.inputs["Vector"])
        mix_state = ns.new("ShaderNodeValue")
        mix_state.name = "Oil resuspension"
        k = mix_state.outputs[0]
        bath_controls.append((mapping,near,mix_state))
        cloud = ns.new("ShaderNodeTexNoise")
        cloud.inputs["Scale"].default_value = 3.4
        cloud.inputs["Detail"].default_value = 1.5
        cloud.inputs["Distortion"].default_value = 1.2
        lk(mapping.outputs["Vector"], cloud.inputs["Vector"])
        dist = mathop(ns,lk,"MULTIPLY_ADD",cloud.outputs["Fac"],.072)
        dist.node.inputs[2].default_value=-.036
        vec=ns.new("ShaderNodeCombineXYZ");lk(dist,vec.inputs[0]);lk(mathop(ns,lk,"MULTIPLY",dist,-1.6),vec.inputs[1])
        displaced=ns.new("ShaderNodeVectorMath");displaced.operation="ADD"
        lk(mapping.outputs["Vector"],displaced.inputs[0]);lk(vec.outputs[0],displaced.inputs[1])
        flakes=ns.new("ShaderNodeTexVoronoi");flakes.voronoi_dimensions="2D"
        flakes.inputs["Scale"].default_value=183 if near else 244
        lk(displaced.outputs[0],flakes.inputs["Vector"])
        def ramp(value, start, end, lo=0., hi=1.):
            node=ns.new("ShaderNodeMapRange")
            node.interpolation_type="SMOOTHERSTEP"
            for name,v in (("From Min",start),("From Max",end),("To Min",lo),("To Max",hi)):
                if isinstance(v,(int,float)):
                    node.inputs[name].default_value=v
                else:
                    lk(v,node.inputs[name])
            lk(value,node.inputs["Value"])
            return node.outputs["Result"]
        grain = ramp(flakes.outputs["Distance"], .06, .20 if near else .23, 1., 0.)
        ncol=ns.new("ShaderNodeSeparateColor");lk(flakes.outputs["Color"],ncol.inputs[0])
        glint = ramp(ncol.outputs["Red"], .06, .88, .18, 1.)
        nacre=ns.new("ShaderNodeValToRGB")
        rr=nacre.color_ramp
        for n,hue in enumerate(("90c5fb","f4d3dd")):
            rr.elements[n].color=_colorhex(hue)
        for stop,hue in ((.29,"b2a2ec"),(.64,"e5e6fb"),(.86,"edc5ec")):
            rr.elements.new(stop).color=_colorhex(hue)
        lk(ncol.outputs["Green"],nacre.inputs[0])
        pmica=bsdf("Fine nacre",ns,lk,_colorhex("d3dbff"),.52,.27,265.)
        lk(nacre.outputs["Color"],pmica.inputs["Base Color"])
        lk(nacre.outputs["Color"],pmica.inputs["Emission Color"])
        pmica.inputs["Emission Strength"].default_value=.65
        direction=ns.new("ShaderNodeSeparateXYZ");lk(uv,direction.inputs[0])
        film_y=direction.outputs["Y"]
        lift=mathop(ns,lk,"MULTIPLY_ADD",k,.32);lift.node.inputs[2].default_value=.20
        bed = ramp(film_y,.12,lift, .88,.06)
        cloud_density = mathop(ns,lk,"MULTIPLY",k,ramp(cloud.outputs["Fac"],.29,.73,.13,1.))
        alpha=mathop(ns,lk,"MULTIPLY",mathop(ns,lk,"ADD",bed,cloud_density),mathop(ns,lk,"MULTIPLY",glint,grain))
        if near:
            d=ns.new("ShaderNodeVectorMath");d.operation="SUBTRACT";lk(uv,d.inputs[0])
            d.inputs[1].default_value=(fx/w_px,1-fy/h_px,0)
            scal=ns.new("ShaderNodeVectorMath");scal.operation="MULTIPLY";lk(d.outputs[0],scal.inputs[0])
            scal.inputs[1].default_value=(w_px/frx,h_px/fry,0)
            lens=ns.new("ShaderNodeVectorMath");lens.operation="LENGTH";lk(scal.outputs[0],lens.inputs[0])
            alpha=mathop(ns,lk,"MULTIPLY",alpha,ramp(lens.outputs["Value"],1.02,1.66))
        alpha=mathop(ns,lk,"MULTIPLY",alpha,.78 if near else .91)
        lk(mix_sh(ns,lk,ns.new("ShaderNodeBsdfTransparent").outputs[0],pmica.outputs[0],alpha),om.inputs[0])
        make_layer("Suspended mica / " + ("near" if near else "rear"),z,
                   c_front if near else c_rear,groups["front chamber" if near else "rear chamber"],m,inner_w)

    # Edge spectrum rails
    def spectrum_mat(front: bool):
        m, ns, lk, out = make_mat("06 · Front spectrum" if front else "03 · Rear spectrum")
        uv = ns.new("ShaderNodeTexCoord").outputs["UV"]
        sep = ns.new("ShaderNodeSeparateXYZ")
        lk(uv, sep.inputs[0])
        x_out, y_out = sep.outputs[0], sep.outputs[1]
        lw = ns.new("ShaderNodeLayerWeight")
        lw.inputs[0].default_value = 0.72
        band = mathop(ns, lk, "MULTIPLY_ADD", lw.outputs["Facing"], 1.87)
        lk(x_out, band.node.inputs[2])
        ramp_n = ns.new("ShaderNodeValToRGB")
        lk(band, ramp_n.inputs[0])
        ramp = ramp_n.color_ramp
        ramp.elements[0].position, ramp.elements[0].color = 0.0, _colorhex("8f4667")
        ramp.elements[1].position, ramp.elements[1].color = 1.0, _colorhex("e8bfb0")
        for pos, hx in ((0.27, "b186af"), (0.44, "8398bd"), (0.67, "ead1a5")):
            el = ramp.elements.new(pos)
            el.color = _colorhex(hx)
        ang = mathop(ns, lk, "ADD", mathop(ns, lk, "MULTIPLY", lw.outputs["Fresnel"], 67.0), mathop(ns, lk, "MULTIPLY", y_out, 2.3))
        ph = mathop(ns, lk, "MAXIMUM", mathop(ns, lk, "SINE", ang), 0.0)
        pw = mathop(ns, lk, "POWER", ph, 3.8)
        st = mathop(ns, lk, "MULTIPLY_ADD", pw, 0.31 if front else 0.43)
        st.node.inputs[2].default_value = 0.07
        lk(mix_sh(ns, lk, ns.new("ShaderNodeBsdfTransparent").outputs[0], emit(ns, lk, ramp_n.outputs[0], 0.82 if front else 1.0), st), out.inputs[0])
        return m

    def make_strip(name: str, outer, inner, z: float, col, parent, mat):
        n = len(outer)
        vs = [(x, y, 0.0) for x, y in outer + inner]
        faces = [(i, (i + 1) % n, (i + 1) % n + n, i + n) for i in range(n)]
        ob = make_mesh(name, vs, faces, col, parent, mat, loc=(0, 0, z))
        uv = ob.data.uv_layers.new(name="Card UV")
        for lp in ob.data.loops:
            x, y, _ = vs[lp.vertex_index]
            uv.data[lp.index].uv = (x / 2.52 + 0.5, y / 3.52 + 0.5)
        return ob

    make_strip("Parallax hologram rail | rear", inset_poly(inner_w, 0.027, 0.026, win_center), inset_poly(inner_w, 0.112, 0.100, win_center), 0.079, c_rear, groups["rear chamber"], spectrum_mat(False))
    make_strip("Edge sweep | front", inset_poly(inner_w, 0.022, 0.018, win_center), inset_poly(inner_w, 0.068, 0.053, win_center), 0.146, c_opt, groups["glazing"], spectrum_mat(True))

    # Corner machined retainers
    for idx, (rx, ry) in enumerate(((-1.146, 1.411), (1.146, 1.411), (-1.144, -1.26), (1.145, -1.26)), 1):
        bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=0.017, depth=0.006, location=(0, 0, 0))
        ret = bpy.context.object
        for cl in list(ret.users_collection):
            cl.objects.unlink(ret)
        c_metal.objects.link(ret)
        ret.name = f"Retainer • {idx}"
        ret.parent = mach_root
        ret.location = (rx, ry, 0.163)
        ret.data.materials.append(nickel)
        bev = ret.modifiers.new("Lathed rim", "BEVEL")
        bev.width = 0.0025
        bev.segments = 2

    def set_keys(ob, path: str, values, index: int = -1, interp: str = "LINEAR", deriv=None, start: int = 1):
        ob.keyframe_insert(data_path=path, index=index, frame=start)
        act = ob.animation_data.action
        cb = action_get_channelbag_for_slot(act, ob.animation_data.action_slot)
        fc = cb.fcurves.find(path, index=max(0, index))
        assert fc is not None, (ob, path, index)
        kp = fc.keyframe_points
        kp.clear()
        kp.add(len(values))
        kx = list(range(start, start + len(values)))
        kp.foreach_set("co", np.array(list(zip(kx, values)), dtype=np.float32).ravel())
        for j, pt in enumerate(kp):
            pt.interpolation = interp
            if deriv is not None:
                pp = values[j]
                dd = deriv[j] / (fps * 3.0)
                t = kx[j]
                pt.handle_left_type = "FREE"
                pt.handle_right_type = "FREE"
                pt.handle_left = (t - 1.0 / 3.0, pp - dd)
                pt.handle_right = (t + 1.0 / 3.0, pp + dd)
        fc.update()
        return fc

    def periodic_deriv(arr):
        a = np.array(arr[:-1], dtype=float)
        v = (np.roll(a, -1) - np.roll(a, 1)) * (fps * 0.5)
        return list(v) + [float(v[0])]

    angles = np.deg2rad(np.array(pdata["pose_deg"], dtype=float))
    for ax in range(3):
        dat = angles[:, ax].tolist()
        fc = set_keys(root_ctrl, "rotation_euler", dat, index=ax, interp="BEZIER", deriv=periodic_deriv(dat))
        for frame_k, rot_deg in ((121, (0, 180, 0)), (130, (-8, 57, -4))):
            pt = fc.keyframe_points.insert(frame_k, math.radians(rot_deg[ax]), options={"FAST"})
            pt.interpolation = "CONSTANT"
        fc.update()

    # Circular causal filter: the starting frame is already in the orbit's
    # steady state; frame N+1 receives exactly the first sample. No driver code.
    for mapping,near,mix_state in bath_controls:
        grain=np.array(pdata["pose_deg"], dtype=float)[:-1]
        taus=np.arange(len(grain))
        kernel=np.exp(-taus/(fps*(.34 if near else .66)));kernel/=kernel.sum()
        tilt=sum(weight*np.roll(grain,int(t),axis=0) for t,weight in enumerate(kernel))
        speed = np.linalg.norm(grain-np.roll(grain,1,axis=0),axis=1)*fps
        suspend = (1-np.exp(-speed/18))**1.8
        settled = sum(weight*np.roll(suspend,int(t)) for t,weight in enumerate(kernel))
        values=(.11+.84*settled).tolist()
        set_keys(mapping.id_data,mix_state.outputs[0].path_from_id("default_value"),values+[values[0]],interp="LINEAR")
        for axis in range(2):
            arr=(tilt[:,1-axis]*(.008 if near else .012)).tolist()
            prop=mapping.inputs["Location"].path_from_id("default_value")
            set_keys(mapping.id_data,prop,arr+[arr[0]],index=axis,interp="LINEAR")
    # Blink schedule & subtle breath
    blink_centers = [int(f) for f in spec.get("blink_frames_96", [21, 71])] if man.get("has_blink") else []
    states = []
    for i in range(n_frames):
        st = "open"
        for bc in blink_centers:
            d = abs((i + 1) - bc)
            if d <= 1:
                st = "closed"
                break
            if d <= 2:
                st = "half"
        states.append(st)
    t_breath = np.linspace(0.0, math.tau * 2.0, n_frames)
    br = (0.31 * (1.0 - np.cos(t_breath))).tolist()
    set_keys(por.data.shape_keys, f'key_blocks["{pkey.name}"].value', br, interp="BEZIER", deriv=periodic_deriv(br))
    for vnode, state_name in ((half_val, "half"), (closed_val, "closed")):
        set_keys(pm.node_tree, f'nodes["{vnode.name}"].outputs[0].default_value', [int(s == state_name) for s in states], interp="CONSTANT")

    # 3D faceted fluid particles
    def particle_mat(q):
        hx = str(q["rgb"]).lstrip("#")
        mat_id = f"{q['tint']} · {q['kind']}"
        existing = bpy.data.materials.get("Oil foil · " + mat_id)
        if existing:
            return existing
        m, ns, lk, out = make_mat("Oil foil · " + mat_id)
        c = _colorhex(hx)
        sh = bsdf(mat_id, ns, lk, c, 0.89, 0.258 if q["kind"] == "glitter" else 0.21, 180.0)
        sh.inputs["Emission Color"].default_value = c
        sh.inputs["Emission Strength"].default_value = 0.37 if q["kind"] == "star" else 0.29
        lk(sh.outputs[0], out.inputs[0])
        return m

    for q in pdata["particles"]:
        sc = float(q["scale"]) * (.73 if q["kind"] == "star" else .82)
        if q["kind"] == "star":
            n = 8
            uv_pts = [(math.cos(math.pi / 4 * i) * (1.0 if i % 2 == 0 else 0.24) * 0.73, math.sin(math.pi / 4 * i) * (1.0 if i % 2 == 0 else 0.24) * 1.05) for i in range(n)]
        elif q["kind"] == "foil":
            n = 4
            uv_pts = [(-0.68, -0.25), (0.87, -0.41), (0.54, 0.62), (-0.49, 0.92)]
        else:
            n = 6
            uv_pts = [(math.cos(i * math.pi / 3) * 0.61, math.sin(i * math.pi / 3) * 0.67) for i in range(n)]
        verts = [(x * sc, y * sc, -sc * 0.065) for x, y in uv_pts] + [(x * sc, y * sc, sc * 0.05) for x, y in uv_pts] + [(0.0, 0.0, sc * 0.16)]
        faces = [tuple(reversed(range(n)))] + [(i, (i + 1) % n, (i + 1) % n + n, i + n) for i in range(n)] + [(n + i, n + (i + 1) % n, 2 * n) for i in range(n)]
        is_rear = q["layer"] == "rear"
        ob = make_mesh(f"{q['id']} | {q['kind']} • {q['tint']}", verts, faces, c_rear if is_rear else c_front, groups["rear chamber" if is_rear else "front chamber"], particle_mat(q))
        ob.rotation_mode = "XYZ"
        vv = np.array(q["positions"], dtype=float)
        vd = np.array(q["velocities"], dtype=float)
        angs = np.deg2rad(np.array(q["euler_deg"], dtype=float))
        for ax in range(3):
            set_keys(ob, "location", vv[:, ax].tolist(), index=ax, interp="BEZIER", deriv=vd[:, ax].tolist())
            al = angs[:, ax].tolist()
            set_keys(ob, "rotation_euler", al, index=ax, interp="BEZIER", deriv=periodic_deriv(al))

    # Studio 4-light setup + textured backdrop + 2 cameras
    def add_light(name: str, loc, aim, pwr: float, col_rgb, size: float, ratio: float = 1.0):
        d = bpy.data.lights.new(name, "AREA")
        d.energy = pwr
        d.color = col_rgb
        d.shape = "RECTANGLE"
        d.size = size
        d.size_y = size * ratio
        o = bpy.data.objects.new(name, d)
        c_stage.objects.link(o)
        o.location = loc
        o.rotation_euler = (Vector(aim) - o.location).to_track_quat("-Z", "Y").to_euler()
        return o

    add_light("A · Overhead softbox", (-3.25, 3.35, 4.25), (0, 0.20, 0), 290, (1.0, 0.855, 0.851), 3.74, 0.58)
    add_light("B · Grazing accent strip", (3.0, 0.12, 2.95), (0, 0.3, 0), 124, (1.0, 0.405, 0.49), 3.31, 0.135)
    add_light("C · Silver rim filler", (-2.9, -1.9, 2.28), (-0.1, -0.75, 0), 112, (0.75, 0.825, 1.0), 2.71, 0.13)
    add_light("D · Pearl kick", (2.24, 2.44, 5.1), (0.35, 1.03, 0), 82, (1.0, 0.935, 0.815), 1.69, 0.58)

    scene.world = bpy.data.worlds.new("Studio ambience")
    scene.world.use_nodes = True
    scene.world.node_tree.nodes.get("Background").inputs["Color"].default_value = (0.041, 0.037, 0.065, 1.0)
    scene.world.node_tree.nodes.get("Background").inputs["Strength"].default_value = 0.42

    bm, bns, blk, bout = make_mat("Studio cyclorama")
    bq = bsdf("Backdrop", bns, blk, _colorhex("1b1521"), 0.0, 0.72)
    blk(bq.outputs[0], bout.inputs[0])
    make_mesh("Studio cyclorama", [(-12, -12, 0), (12, -12, 0), (12, 12, 0), (-12, 12, 0)], [(0, 1, 2, 3)], c_stage, None, bm, loc=(0, 0, -1.25))

    def add_cam(name: str, loc, lens: float, aim=(0.0, 0.0, 0.0)):
        d = bpy.data.cameras.new(name)
        o = bpy.data.objects.new(name, d)
        c_ctrl.objects.link(o)
        o.location = loc
        o.rotation_euler = (Vector(aim) - o.location).to_track_quat("-Z", "Y").to_euler()
        d.sensor_fit = "HORIZONTAL"
        d.lens = lens
        d.clip_start = 0.04
        return o

    cam_main = add_cam("CAM · product inspection", (0.0, 0.0, 9.45), 92.0, (0.0, 0.0, 0.0))
    fcx_w = (fx / w_px) * 2.52 - 1.26
    fcy_w = 1.76 - (fy / h_px) * 3.52
    add_cam("CAM · face detail check", (fcx_w, fcy_w, 6.89), 125.0, (fcx_w, fcy_w, 0.112))
    scene.camera = cam_main

    for label, fr in (
        ("LOOP IN", 1),
        ("Angle A", max(2, loop_end // 3)),
        ("Flow Half", max(2, loop_end // 2)),
        ("Angle B", max(2, (loop_end * 2) // 3)),
        ("LOOP OUT", loop_end),
        ("CLOSURE CHECK", n_frames),
        ("REVERSE", 121),
        ("EDGE", 130),
    ):
        scene.timeline_markers.new(label, frame=fr)

    scene.frame_set(1)
    bpy.context.view_layer.update()
    readme = bpy.data.texts.new("FLOWCARD | README")
    readme.write(
        f"{title_en} / {series} ({code})\n"
        f"Frames 1–{loop_end} ({pdata['duration_sec']}s @ {fps}fps). F{n_frames} closure check, F121 backside, F130 side edge.\n"
        f"Select 'FLOWCARD | Card tilt' to edit tilt. {len(pdata['particles'])} baked 120 Hz particles.\n"
    )
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(out_blend), compress=True)

    meta = {
        "blender": bpy.app.version_string,
        "engine": "CYCLES",
        "resolution": [res_x, res_y],
        "samples": samples,
        "fps": fps,
        "loop_frames": [1, loop_end],
        "closure_frame": n_frames,
        "particle_count": len(pdata["particles"]),
        "objects": len(bpy.data.objects),
        "packed_images": sum(im.packed_file is not None for im in bpy.data.images),
        "file": str(out_blend),
        "file_size": out_blend.stat().st_size,
        "sha256": hashlib.sha256(out_blend.read_bytes()).hexdigest(),
    }
    (qa / "Card_Build.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("FLOWCARD_BLEND_OK", out_blend, meta["file_size"], flush=True)


if __name__ == "__main__":
    main()
