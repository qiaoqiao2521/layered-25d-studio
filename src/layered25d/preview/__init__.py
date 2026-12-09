"""Clean-room offline Depth + Normal + 2.5D Parallax Inspector."""

from .build_inspector import build_inspector_html
from .depth_codec import derive_normal_from_depth, is_rainbow_depth, normalize_depth_map

__all__ = [
    "build_inspector_html",
    "derive_normal_from_depth",
    "is_rainbow_depth",
    "normalize_depth_map",
]
