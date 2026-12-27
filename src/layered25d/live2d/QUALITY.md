# Live2D: art-directed motion and inspection

The input drawings remain authoritative. This pipeline does not invent a missing eye, a strand or a phoneme from an unsegmented face. For continuous blinks supply the registered `sclera_{L,R}`, `lid_{L,R}_open` and `lid_{L,R}_closed` drawings; an iris aperture is a separate registered mask. Without the required drawings on one side the builder uses that side's authored discrete states, still driven by the shared blink schedule.

* The closed lash ink determines a curved line of contact at each column. An art-derived packed aperture/ink atlas closes the eye white and iris together, darkens the remaining iris and carries a smoother, thinner lash contour. The original open and fully closed eyelid paint remains authoritative. Blink contact also moves the brow and briefly settles the gaze.
* The visible lip surface sums premultiplied vowel inks on one mesh. Its bounds interpolate between authored pose crops rather than double-exposing two mouths in space. Articulation release moves the lower cheek, chin and lip carrier together. Missing vowels select a neighbouring authored shape.
* Yaw and pitch couple to shallow cheek and nasal relief on the subdivided facial stack. A warm-started spring drives each hair chain; a second, frequency-dependent response delays the tip relative to the middle. Root bones stay fixed to the head.
* Foreground and background dust lie at different depths. A fixed seed makes the two takes repeatable. The background key and rim breathe without altering the registered face texture.

## Optional rig-spec overrides

The baseline values are a starting point, not universal commercial sign-off. Re-check loaded artwork at its actual deliverable pixel size after changing them. `performance` is an optional object in the rig JSON:

| Key | Default | Meaning |
| --- | ---: | --- |
| `head_gain` | 1 | Scale the V2 pitch/yaw/roll choreography |
| `wind_gain` | 3.3 | Multiply authored per-strand gusts before integration |
| `facial_relief_gain` | 1 | Scale nasal/cheek turning relief, zero at the registered rest frame |
| `jaw_travel_face_fraction` | .049 | Maximum local jaw travel as a fraction of face-art height |
| `stage_breath` | .035 | Amplitude of the background's periodic intensity change |

Running the normal render-QA path also produces consecutive eye and vowel strips in the rig QA folder. Crop bounds are projected from evaluated Blender meshes. Inspect them at native sampling: asymmetric shutter contact, white above a closed lash, doubled lip ink or static jawline is a failed look even if the geometry/build receipt passes. For head and hair compare the same camera, source frame and resolution; an orbit or tighter framing alone is not evidence of stronger deformation.
