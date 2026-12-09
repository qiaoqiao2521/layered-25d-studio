"""Local tool, font, Blender, and browser runtime discovery."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
import glob
import os
import shutil


@dataclass(frozen=True)
class RuntimeEnv:
    blender: str | None
    ffmpeg: str | None
    ffprobe: str | None
    node: str | None
    magick: str | None
    pyftsubset: str | None
    chrome: str | None
    playwright: str | None
    font_serif: str | None
    font_display_serif: str | None
    font_mono: str | None
    font_cjk_serif: str | None
    font_cjk_sans: str | None

    def to_dict(self) -> dict[str, str | None]:
        return asdict(self)


def _first_existing(candidates: list[str | None]) -> str | None:
    for item in candidates:
        if not item:
            continue
        p = Path(item).expanduser()
        if p.is_file():
            return str(p)
        resolved = shutil.which(item)
        if resolved:
            return resolved
    return None


def _detect_playwright() -> str | None:
    env_pw = os.environ.get("PLAYWRIGHT_PATH")
    if env_pw and Path(env_pw).expanduser().exists():
        return str(Path(env_pw).expanduser())

    home = Path.home()
    direct_candidates = [
        Path.cwd() / "node_modules" / "playwright",
        home / ".local" / "lib" / "node_modules" / "playwright",
        Path("/usr/local/lib/node_modules/playwright"),
        Path("/usr/lib/node_modules/playwright"),
    ]
    for cand in direct_candidates:
        if (cand / "package.json").is_file():
            return str(cand)

    npx_matches = sorted(
        glob.glob(str(home / ".npm" / "_npx" / "*" / "node_modules" / "playwright")),
        key=lambda p: Path(p).stat().st_mtime,
        reverse=True,
    )
    for match in npx_matches:
        if (Path(match) / "package.json").is_file():
            return match
    return None


def detect_runtime() -> RuntimeEnv:
    home = Path.home()
    blender = _first_existing(
        [
            os.environ.get("BLENDER_BIN"),
            os.environ.get("BLENDER"),
            str(home / "Apps" / "blender" / "blender-4.5.3-linux-x64" / "blender"),
            "blender",
        ]
    )
    chrome = _first_existing(
        [
            os.environ.get("CHROME_BIN"),
            os.environ.get("CHROMIUM_BIN"),
            "google-chrome",
            "google-chrome-stable",
            "chromium",
            "chromium-browser",
        ]
    )
    return RuntimeEnv(
        blender=blender,
        ffmpeg=shutil.which("ffmpeg"),
        ffprobe=shutil.which("ffprobe"),
        node=shutil.which("node"),
        magick=_first_existing(["magick", "convert"]),
        pyftsubset=_first_existing(
            [
                shutil.which("pyftsubset"),
                str(home / "miniconda3" / "bin" / "pyftsubset"),
            ]
        ),
        chrome=chrome,
        playwright=_detect_playwright(),
        font_serif=_first_existing(
            [
                "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
                "/usr/share/fonts/truetype/noto/NotoSerif-Regular.ttf",
            ]
        ),
        font_display_serif=_first_existing(
            [
                "/usr/share/fonts/truetype/noto/NotoSerifDisplay-Regular.ttf",
                "/usr/share/fonts/truetype/noto/NotoSerif-Regular.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
            ]
        ),
        font_mono=_first_existing(
            [
                "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
                "/usr/share/fonts/truetype/noto/NotoSansMono-Regular.ttf",
            ]
        ),
        font_cjk_serif=_first_existing(
            [
                "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
                "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            ]
        ),
        font_cjk_sans=_first_existing(
            [
                "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
            ]
        ),
    )
