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
