# Phase 5 results: telling drones from birds

These are **preliminary**. The runs were repeated, on the same seeds, after the tracker was repaired in [Phase 7](../phase-7/README.md). The accuracy after 10 s moved from 84.7% to 84.4%; the classifier was not touched. Every object below is new: no flight or radar dwell was used in training, or in choosing between models. The traffic comes from the same generator as the training traffic, however, so this does not show how the system would do in the real world. The full experiment (E4) is in [Phase 7](../phase-7/README.md).

Reproduce with `uv run python experiments/classification.py` (about 17 minutes on 4 cores).

**Balanced accuracy** is the average of the share of drones called drones and the share of birds called birds. Guessing gives 50%. Ranges in brackets are 95% intervals from resampling whole runs.

## 1. Does the radar signature help?

**Yes.** After 10 s of confirmed track, in 100 random runs with 282 drone tracks and 828 bird tracks:

| | Motion only | Motion and radar signature | Change |
|---|---|---|---|
| Balanced accuracy | 76.0% | 84.4% | +8.4 points (5.7 to 11.2) |
| Drones called drones | 66.7% | 74.8% | +8.2 points (3.2 to 13.6) |
| Birds called drones | 14.7% | 6.0% | −8.7 points (−10.6 to −6.8) |

This meets the exit gate of Phase 5, and supports the first part of hypothesis H3. H3 itself is about alerts. It was tested in [Phase 7](../phase-7/README.md) and **not** supported. [Table](both-against-motion.csv)

## 2. Is the requirement met?

**No, not over all ranges.** SRS-PRF-05 asks for 90% after 10 s of confirmed track. The result is **84.4%** (81.6 to 87.4), or 89.9% (87.2 to 92.4) after 40 s.

![Accuracy against range for motion, radar signature and both](accuracy-vs-range.png)

| Range | Balanced accuracy, both kinds of evidence | Tracks |
|---|---|---|
| Under 1 km | 100% (only 18 drones, so this could easily be a few points lower) | 159 |
| 1–1.5 km | 97.0% (92.1 to 99.7) | 163 |
| 1.5–2 km | 91.1% (85.2 to 95.9) | 213 |
| 2–3 km | 82.0% (78.1 to 86.3) | 426 |
| 3–5 km | 68.4% (61.1 to 74.8) | 149 |

The estimate is above 90% up to 2 km and falls beyond. The reason is physical: a rotor blade reflects far less than the body, and received power falls with the fourth power of range. Beyond about 2 km the blades sink into the noise, and a small drone and a bird then look alike. The radar confirms drones at 3 km or more, so **a drone is usually tracked before it can be identified**.

More training data did not help the motion model: three times as many runs moved its validation accuracy from 83.6% to 83.8%.

[All values](accuracy.csv) · [every track](tracks.csv)

## 3. Did it learn the target, or the simulator?

- **Rotors held still.** The same nearby objects (under 1 km) were simulated again with the moving parts frozen. Drones recognised fell from 97.3% to **2.3%**, and aircraft from 99.1% to 9.0%. Birds stayed at 97.5%. The network relies on moving blades, not on some other trace of the simulation. [Table](frozen-rotors.csv)
- **Nothing given away by layout.** Range, bearing, height and radar cross-section are not given to the motion model. Drones and birds share path shapes, heights and starting places, which a test checks.
- **What this cannot show** is whether simulated rotors and wings resemble real ones. Section 7 tests that on real measurements.

## 4. Does deep learning earn its place?

**Not shown.** On 6,000 single dwells the network was right 89.6% of the time and a random forest on eleven hand-made features 89.3%. They disagreed on 475, and the difference is within chance (p = 0.31). The network was better under 1 km and the forest from 1 to 2 km.

The network is used because it did better on the validation data. Changing the choice now, after seeing the test data, would make this test invalid. [Table](dwell-accuracy.csv)

## 5. Are the probabilities honest?

![Stated chance of being a drone against how often it was one](calibration.png)

**Not fully.** With each class counted equally, the average gap between stated and actual probability is 7 points. When the system says 95% it is right, but between about 10% and 30% it **understates the chance of a drone**: of tracks given a 10–20% chance, 45% were drones by this measure. An alert rule in Phase 6 should therefore not dismiss a track merely because "drone" is not the most likely class. [Table](calibration.csv)

## 6. The project's own scenarios

Five new seeds each, after 10 s of confirmed track. There are few drone tracks, so treat these as illustrations.

| Scenario | Motion only | Both |
|---|---|---|
| S5, birds only: birds called drones | 13.6% of 330 tracks | **0.3%** of 332 |
| S6, drone in a flock: drones called drones | 5 of 7 | 6 of 7 |
| S7, five drones | 23 of 24 | 21 of 24 |
| S1, single drone | 5 of 5 | 4 of 5 |
| S3, radio-silent drone | 5 of 5 | 4 of 5 |
| S4, stops and hovers | 3 of 5 | 4 of 5 |
| S2, fast and low | 3 of 10 | 7 of 10 |

In **S2** motion alone called the other 7 tracks aircraft: at 40 m/s the drone is as fast as the slowest aircraft in the training traffic. With both kinds of evidence, the other 3 were "unknown", which is the safer mistake. [Table](shipped-scenarios.csv)

## 7. Does it carry over to real radar echoes?

**Partly.** The [public measurements](https://zenodo.org/records/5511912) by Karlsson, Jansson and Hämäläinen (CC BY 4.0) contain six drones and several kinds of bird seen by a 77 GHz radar. That radar looks for 9 ms and cannot measure velocities beyond ±16.6 m/s without folding, so the live classifier cannot be used on it. A separate random forest was trained on echoes simulated for that radar (SRS-CLS-05), then tested on 58,757 real drone and 7,736 real bird segments.

| Trained on | Balanced accuracy on real echoes | Drones right | Birds right |
|---|---|---|---|
| Simulated echoes (first and only planned score) | **89.6%** (84.9 to 94.0) | 82.3% | 96.9% |
| Simulated echoes, noise 7 dB lower (checked afterwards) | **77.3%** (68.8 to 83.1) | 97.2% | 57.5% |
| Simulated echoes, nothing moving (control) | 66.0% (64.1 to 67.8) | 96.9% | 35.2% |
| Other real echoes, by cross-validation | 95.0% (92.5 to 97.4) | 92.6% | 97.5% |

- **The simulated moving parts carry real information.** Without them accuracy falls to 66.0%. What remains may come from drones having stronger echoes than birds, but this was not tested.
- **The 89.6% must not be quoted alone.** Signal and noise levels were set from the corner reflector in the data, before any score was seen. The figure below then showed that this overstates the noise by about 7 dB, probably because so strong a reflector raises its own surroundings. Lowering the noise in training makes the result *worse*, so the planned score was probably helped by that error. The 7 dB was read from the test data itself, so the second score is a check, not a clean test. A fair summary is **77% to 90%, depending on the noise level assumed**.
- **The simulated rotors are too simple.** Real drones show power piled up near the body's velocity; simulated ones spread it evenly and more weakly. Real blades reflect along their whole length, hubs and motors move too, and the body vibrates. None of that is modelled.
- **The Phantom 3 (D3) was the hardest**, with 49.9% of segments recognised, against 72.3% when trained on real echoes.
- One in five segments of people walking or running was called a drone. The simulator has no people in it.

![Typical spectra of simulated and real drones and birds](real-radar-spectra.png)

The published study made its own split of this data, so do not compare its figures directly with these. Reproduce with `experiments/real_radar_test.py`, which explains where to get the data. [Table](real-radar.csv) · [by target](real-radar-by-target.csv)

## Limits

- All shapes, sizes, wingbeats and flight paths are assumed. Real drones and birds vary more.
- Drones are tracked for longer when they are easy to see, so the tracks scored are not a perfectly fair sample of all drones.
- Birds in a flock share a radar beam, so their signatures mix.
- Section 7 tests the simulated shapes with a different radar and a different model. It does not test the live classifier.
