"""Small, public procedural fixtures for the offline shape inspector."""
import unittest

import numpy as np
from PIL import Image

from layered25d.preview.depth_codec import derive_normal_from_depth, normalize_depth_map


class InspectorSurfaceTests(unittest.TestCase):
    def test_no_fictitious_rounded_wall_on_layer_step(self):
        depth = np.full((192, 256), 48, np.uint8)
        depth[:, 128:] = 210
        smooth, _ = normalize_depth_map(Image.fromarray(depth))
        self.assertLess(int(np.asarray(smooth)[96, 127]), 3)
        self.assertGreater(int(np.asarray(smooth)[96, 128]), 252)
        n = np.asarray(derive_normal_from_depth(smooth), dtype=float)
        # Even up against the silhouette, neither front surface is tilted.
        self.assertLess(float(np.abs(n[96, 119:137, :2] - 127.5).max()), 4)

    def test_same_slope_after_resizing(self):
        def mid(n):
            height = np.tile(np.linspace(12, 242, n, dtype=np.uint8), (n, 1))
            rgb = np.asarray(derive_normal_from_depth(Image.fromarray(height)))
            return np.mean(rgb[n//4:3*n//4, n//4:3*n//4], axis=(0, 1))
        low, high = mid(128), mid(512)
        self.assertLess(float(np.linalg.norm(low-high)), 2.5)
        self.assertLess(low[0], 106)  # a genuine broad ramp, not pure blue

    def test_quantisation_noise_does_not_dimple_flat_surface(self):
        rng = np.random.default_rng(17)
        src = (128+rng.integers(-1, 2, (320, 448))).astype(np.uint8)
        n = np.asarray(derive_normal_from_depth(Image.fromarray(src)))
        self.assertLess(float(np.std(n[12:-12,12:-12,0])), 3.0)
        self.assertGreater(float(n[...,2].mean()), 252)

    def test_antialiased_hair_coverage_does_not_become_surface_tilt(self):
        # A thin diagonal strand with fractional depth coverage at its edges.
        # The covered pixels are below Nyquist; they are not real 45° bevels.
        y, x = np.mgrid[:260, :320]
        d = np.abs(x - .55*y - 60.)
        depth = np.rint(35 + 175*np.clip(2.7 - d, 0.0, 1.0)).astype(np.uint8)
        rgb = np.asarray(derive_normal_from_depth(Image.fromarray(depth)), dtype=float)
        fractional = (depth > 50) & (depth < 195) & (y > 10) & (y < 250)
        self.assertGreater(int(fractional.sum()), 300)
        self.assertLess(float(np.abs(rgb[fractional, :2]-127.5).max()), 3.0)
