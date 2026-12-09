"""Core runtime discovery, manifest validation, and perspective math."""

from .manifest import (
    LayerManifest,
    LayerRecord,
    alpha_stats,
    canvas_px_to_world,
    clean_transparent_rgb,
    sha256_bytes,
    sha256_file,
    write_json,
)
from .runtime import RuntimeEnv, detect_runtime

__all__ = [
    "LayerManifest",
    "LayerRecord",
    "RuntimeEnv",
    "alpha_stats",
    "canvas_px_to_world",
    "clean_transparent_rgb",
    "detect_runtime",
    "sha256_bytes",
    "sha256_file",
    "write_json",
]
