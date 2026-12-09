"""Unified CLI entrypoint for layered-25d-studio (`l25d`)."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from .core.manifest import LayerManifest
from .core.runtime import detect_runtime
from .flowcard.build_web import build_card_web
from .flowcard.particle_sim import bake_particles
from .flowcard.prepare_art import prepare_card_art
from .flowcard.render_and_qa import render_and_verify_card
from .flowcard.spec import FlowCardSpec
from .live2d.audio_viseme import build_audio_timing
from .live2d.motion_solver import solve_motions
from .live2d.psd_codec import package_and_verify_psd
from .live2d.render_and_qa import render_live2d_qa
from .live2d.spec import PuppetRigSpec
from .preview.build_inspector import build_inspector_html


def _browser_env() -> dict[str, str]:
    rt = detect_runtime()
    env = dict(os.environ)
    if rt.chrome:
        env.setdefault("CHROME_BIN", rt.chrome)
    if rt.playwright:
        env.setdefault("PLAYWRIGHT_PATH", rt.playwright)
    return env


def cmd_doctor(_args: argparse.Namespace) -> int:
    rt = detect_runtime()
    print(json.dumps(rt.to_dict(), ensure_ascii=False, indent=2))
    return 0


def cmd_preview(args: argparse.Namespace) -> int:
    receipt = build_inspector_html(
        args.out,
        albedo_path=args.image,
        depth_path=args.depth,
        normal_path=args.normal,
        title=args.title,
        invert_depth=args.invert_depth,
        normal_strength=args.normal_strength,
        receipt_path=args.receipt,
    )
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    if args.verify:
        rt = detect_runtime()
        if not (rt.node and rt.chrome and rt.playwright):
            raise RuntimeError("verify requires local node + chrome + playwright")
        script = Path(__file__).resolve().parent / "preview" / "test_inspector.cjs"
        qa_dir = Path(args.out).resolve().parent / "qa_inspector"
        subprocess.run([rt.node, str(script), str(Path(args.out).resolve()), str(qa_dir)], env=_browser_env(), check=True)
    return 0


def cmd_flowcard(args: argparse.Namespace) -> int:
    spec = FlowCardSpec.load(args.spec)
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    rt = detect_runtime()

    print("[1/4] Preparing card artwork & face-guard masks...", flush=True)
    prepare_card_art(spec, out_dir)

    print("[2/4] Baking 120 Hz dual-chamber fluid particles...", flush=True)
    _, trace = bake_particles(spec, out_dir)
    print(f"      baked {trace['particle_count']} particles (max closure err={trace['max_position_closure_error']:.2e})", flush=True)

    html_out = out_dir / f"{spec.slug}_Interactive.html"
    print("[3/4] Bundling offline interactive HTML...", flush=True)
    web_receipt = build_card_web(spec, out_dir, html_out)
    print(f"      wrote {html_out} ({web_receipt['bytes']:,} bytes)", flush=True)

    blend_out = out_dir / f"{spec.slug}_Flow_Card.blend"
    if not args.skip_blender:
        if not rt.blender:
            raise RuntimeError("Blender executable not found (pass --skip-blender to build HTML only)")
        print("[4/4] Building Blender Cycles physical flow card...", flush=True)
        script = Path(__file__).resolve().parent / "flowcard" / "build_blender.py"
        cmd = [
            rt.blender, "-b", "--factory-startup", "--python-exit-code", "81",
            "-P", str(script), "--",
            "--spec", str(Path(args.spec).resolve()),
            "--work-dir", str(out_dir),
            "--out-blend", str(blend_out),
        ]
        if args.samples:
            cmd += ["--samples", str(args.samples)]
        subprocess.run(cmd, check=True)
        if args.render_qa:
            print("[QA] Rendering Cycles diagnostic gates & 8-panel board...", flush=True)
            qa_rep = render_and_verify_card(
                spec,
                blend_out,
                out_dir,
                samples=args.qa_samples,
                resolution_percentage=args.qa_scale,
            )
            print(json.dumps(qa_rep, ensure_ascii=False, indent=2))

    if args.verify_web:
        if not (rt.node and rt.chrome and rt.playwright):
            raise RuntimeError("verify-web requires local node + chrome + playwright")
        script = Path(__file__).resolve().parent / "flowcard" / "test_offline.cjs"
        subprocess.run([rt.node, str(script), str(html_out), str(out_dir / "qa" / "web")], env=_browser_env(), check=True)
    return 0


def cmd_live2d(args: argparse.Namespace) -> int:
    spec = PuppetRigSpec.load(args.spec)
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    rt = detect_runtime()

    man_path = spec.resolve_path(spec.manifest_path)
    assert man_path is not None
    manifest = LayerManifest.load(man_path)
    asset_root = man_path.parent.parent if (man_path.parent.parent / manifest.layers[0].file).is_file() else man_path.parent
    manifest.validate_files(asset_root)

    print("[1/4] Packaging grouped RGBA PSD & verifying pixel-exact roundtrip...", flush=True)
    psd_out = out_dir / f"{spec.slug}_Registered_Layers.psd"
    psd_rep = package_and_verify_psd(manifest, asset_root, psd_out, psd_groups=spec.psd_groups or None, qa_dir=out_dir / "qa")
    print(f"      PSD ok: {psd_rep['layer_count']} layers, IM diff={psd_rep['imagemagick_opaque_rgb_max_abs']}", flush=True)

    timing_data = None
    if spec.voice_wav_path and not spec.audio_timing_path:
        vp = spec.resolve_path(spec.voice_wav_path)
        assert vp is not None
        print("[2/4] Computing audio loudness, Mandarin visemes & BGM ducking...", flush=True)
        timing_data = build_audio_timing(vp, out_dir / "audio", dialogue_text=spec.dialogue_text or "", fps=spec.fps)
    else:
        print("[2/4] Using provided timing / idle-only schedule...", flush=True)

    print("[3/4] Solving 120 Hz damped hair physics & choreography...", flush=True)
    solve_motions(spec, out_dir / "rig", timing_data=timing_data)

    blend_out = out_dir / f"{spec.slug}_Live2D.blend"
    if not args.skip_blender:
        if not rt.blender:
            raise RuntimeError("Blender executable not found")
        print("[4/4] Building Blender 2.5D perspective-registered rig...", flush=True)
        script = Path(__file__).resolve().parent / "live2d" / "build_rig.py"
        subprocess.run(
            [
                rt.blender, "-b", "--factory-startup", "--python-exit-code", "81",
                "-P", str(script), "--",
                "--spec", str(Path(args.spec).resolve()),
                "--work-dir", str(out_dir),
                "--out-blend", str(blend_out),
            ],
            check=True,
        )
        if args.render_qa:
            print("[QA] Rendering EEVEE gate frames & visual board...", flush=True)
            qa_rep = render_live2d_qa(spec, blend_out, out_dir, resolution_percentage=args.qa_scale)
            print(json.dumps(qa_rep, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="l25d", description="layered-25d-studio universal CLI")
    sub = p.add_subparsers(dest="command", required=True)

    p_doc = sub.add_parser("doctor", help="Inspect local Blender, Chrome, Playwright, ImageMagick & fonts")
    p_doc.set_defaults(func=cmd_doctor)

    p_prev = sub.add_parser("preview", help="Build offline Depth + Normal + 2.5D Parallax Inspector HTML")
    p_prev.add_argument("--out", required=True, help="Output HTML path")
    p_prev.add_argument("--image", default=None, help="Optional preloaded albedo PNG/JPG")
    p_prev.add_argument("--depth", default=None, help="Optional preloaded grayscale or rainbow depth PNG")
    p_prev.add_argument("--normal", default=None, help="Optional preloaded normal map PNG (auto-derived if omitted)")
    p_prev.add_argument("--title", default="2.5D 深度与法线离线验货台")
    p_prev.add_argument("--invert-depth", action="store_true")
    p_prev.add_argument("--normal-strength", type=float, default=3.2)
    p_prev.add_argument("--receipt", default=None)
    p_prev.add_argument("--verify", action="store_true", help="Run headless local Chrome/Playwright check")
    p_prev.set_defaults(func=cmd_preview)

    p_fc = sub.add_parser("flowcard", help="Build Physical Flow Card (Blender Cycles + Offline Interactive HTML)")
    p_fc.add_argument("--spec", required=True, help="Path to flowcard spec JSON")
    p_fc.add_argument("--out-dir", required=True, help="Output directory")
    p_fc.add_argument("--skip-blender", action="store_true")
    p_fc.add_argument("--samples", type=int, default=0, help="Override Cycles samples in saved .blend")
    p_fc.add_argument("--render-qa", action="store_true", help="Render 10 Cycles gate frames + 8-panel QA board")
    p_fc.add_argument("--qa-samples", type=int, default=16)
    p_fc.add_argument("--qa-scale", type=int, default=50)
    p_fc.add_argument("--verify-web", action="store_true", help="Run local Chrome/Playwright offline HTML tests")
    p_fc.set_defaults(func=cmd_flowcard)

    p_l2d = sub.add_parser("live2d", help="Build Blender 2.5D Live2D Puppet (PSD + 120Hz Physics + Rig)")
    p_l2d.add_argument("--spec", required=True, help="Path to live2d rig spec JSON")
    p_l2d.add_argument("--out-dir", required=True, help="Output directory")
    p_l2d.add_argument("--skip-blender", action="store_true")
    p_l2d.add_argument("--render-qa", action="store_true", help="Render EEVEE gate frames + QA board")
    p_l2d.add_argument("--qa-scale", type=int, default=50)
    p_l2d.set_defaults(func=cmd_live2d)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
