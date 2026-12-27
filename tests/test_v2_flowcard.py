"""Material inputs are original, generic and registered in card UV space."""
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from layered25d.flowcard.metalwork import emboss
from layered25d.flowcard.prepare_art import prepare_card_art
from layered25d.flowcard.spec import FlowCardSpec


class CardMaterialTests(unittest.TestCase):
    def test_custom_relief_and_finish_keep_alpha(self):
        w,h=112,158
        outer=Image.new("L",(w,h),255)
        aperture=Image.new("L",(w,h))
        ImageDraw.Draw(aperture).rectangle((9,12,102,111),fill=255)
        plate=Image.new("RGBA",(w,h),(51,39,57,83))
        height=Image.fromarray(np.broadcast_to(np.arange(w,dtype="uint8")*2,(h,w)).copy())
        out,relief,rough=emboss(plate,outer,aperture,height)
        self.assertTrue(np.array_equal(np.array(plate.getchannel("A")),np.array(out.getchannel("A"))))
        self.assertTrue(np.allclose(np.array(relief),np.array(height),atol=1))
        self.assertLess(np.asarray(rough)[:,-10:].mean(),np.asarray(rough)[:,:10].mean())

    def test_default_tooling_has_narrow_seats_without_periodic_medallion(self):
        w, h = 320, 448
        outer = Image.new("L", (w, h), 255)
        aperture = Image.new("L", (w, h))
        ImageDraw.Draw(aperture).rectangle((31, 44, 289, 350), fill=255)
        plate = Image.new("RGBA", (w, h), (18, 21, 27, 255))
        front, hf, _ = emboss(plate, outer, aperture)
        back, hb, _ = emboss(plate, outer, aperture, reverse=True)
        y = round(h*.443)
        # The two long edge runs remain straight: only subpixel brush noise
        # may vary the height along the side rails.
        self.assertLess(np.ptp(np.asarray(hf)[95:330, 8]), 12)
        # The unadorned back is a uniform dark recess, not a repeating relief.
        core = np.asarray(hb)[y-50:y+50, 99:221]
        self.assertLess(np.ptp(core), 10)
        for im in (front, back):
            self.assertLess(np.asarray(im)[80:330, 55:266,:3].mean(), 32)
            self.assertGreater(np.asarray(im)[60:345, 1:4,2].mean(), 30)

    def test_registered_layers_reject_mismatched_source_size(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root)
            Image.new("RGBA",(64,64)).save(root/"hero.png")
            Image.new("RGBA",(31,62)).save(root/"rear.png")
            raw={"title_en":"Example","title_cn":"样例","portrait_open":"hero.png",
                 "depth_rear":"rear.png","custom_border":"precision.png",
                 "custom_back":"reverse.png","emboss_height":"die.png",
                 "canvas_px":[80,112],"outer_px":[[0,0],[80,0],[80,112],[0,112]],
                 "window_px":[[4,4],[76,4],[76,108],[4,108]]}
            Image.new("L",(80,112)).save(root/"die.png")
            (root/"card.json").write_text(json.dumps(raw))
            spec=FlowCardSpec.load(root/"card.json")
            self.assertEqual(spec.custom_back,"reverse.png")
            self.assertEqual(spec.custom_border,"precision.png")
            with self.assertRaisesRegex(ValueError,"registered source canvas"):
                prepare_card_art(spec,root/"out")


if __name__ == "__main__":
    unittest.main()
