"""Regression checks for shared eyelid contact and continuous articulation."""
import tempfile
import unittest
from pathlib import Path
import json
import numpy as np
from layered25d.live2d.performance import blink_amount, coarticulate, eye_lines, eye_profile
from layered25d.live2d.spec import HairStrandSpec, PuppetRigSpec
from layered25d.live2d.motion_solver import solve_motions


class PerformanceContract(unittest.TestCase):
    def test_lid_time_is_asymmetric_but_binocular(self):
        a=[blink_amount(i/30,[1.]) for i in range(25,37)]
        self.assertEqual(max(a),1.)
        self.assertGreater(a[7],a[3])  # t +2 vs -2: slower reopening
        with tempfile.TemporaryDirectory() as d:
            spec=PuppetRigSpec('p','test','unused',idle_frames=90,hair_strands=[
                HairStrandSpec('hair',[[40,10],[55,45],[60,80]])])
            solve_motions(spec,d)
            poses=json.loads((Path(d)/'motion_idle.json').read_text())['poses']
            self.assertTrue(all(p['eye'][0]==p['eye'][1] for p in poses))
            self.assertTrue(any(p['blink']==1 for p in poses))
            for field in ('blink','jaw','head','gaze_px','hair','hair_tip','mouth_mix'):
                self.assertEqual(poses[0][field],poses[-1][field])
            self.assertTrue(any(p['hair']['hair']!=p['hair_tip']['hair'] for p in poses))

    def test_weighted_vowels_and_soft_release(self):
        p=[dict(mouth=s,mouth_open=v) for s,v in
           [('closed',0)]*3+[('a',1)]*4+[('e',.22)]*4+[('closed',0)]*4]
        coarticulate(p,30)
        self.assertTrue(all(abs(sum(k['mouth_mix'].values())-1)<1e-9 for k in p))
        self.assertGreater(p[7]['mouth_mix']['a'],0)
        self.assertGreater(p[7]['mouth_mix']['e'],0)
        self.assertLess(p[3]['jaw'],1)
        self.assertGreater(p[7]['jaw'],.22)
        self.assertEqual(p[0]['jaw'],0)
        self.assertEqual(p[-1]['mouth_mix']['closed'],1)

    def test_registered_lash_line_not_generic_mask(self):
        white=np.zeros((12,28,4),'f');white[2:10,3:24,3]=1
        closed=np.zeros_like(white)
        for i in range(3,24):
            closed[5+(i//8),i,3]=1
        p=eye_profile(white,[9,18,37,30],closed,[9,18,37,30])
        self.assertEqual(eye_lines(p,17),(20.,28.,24.))
        self.assertGreater(eye_lines(p,32)[2],eye_lines(p,12)[2])

    def test_eyelid_aperture_seals_and_lash_stays_quiet(self):
        from layered25d.live2d.performance import eyelid_pose_maps
        white=np.zeros((28,40,4),'f');white[4:22,4:37,3]=1
        dark=np.zeros_like(white);dark[17:20,4:37,3]=1
        bbox=(0,0,40,28)
        p=eye_profile(white,bbox,dark,bbox)
        masks=[eyelid_pose_maps(p,bbox,c,dark) for c in (0.,.38,.76,.91,1.)]
        areas=[a.sum() for a,_ in masks]
        self.assertTrue(all(a>b for a,b in zip(areas[:3],areas[1:4])))
        self.assertEqual(areas[-2:], [0.,0.])
        self.assertLess(max(np.max((ink[...,3]>.45).sum(axis=0)) for _,ink in masks),8)
