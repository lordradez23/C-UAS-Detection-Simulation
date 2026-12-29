# Phase 5 results: telling drones from birds

These are **preliminary**. Every object below is new: no flight or radar dwell was used in training, or in choosing between models. The traffic comes from the same generator as the training traffic, however, so this does not show how the system would do in the real world. Phase 7 runs the full experiment (E4).

Reproduce with `uv run python experiments/classification.py` (about 17 minutes on 4 cores).

**Balanced accuracy** is the average of the share of drones called drones and the share of birds called birds. Guessing gives 50%. Ranges in brackets are 95% intervals from resampling whole runs.

## 1. Does the radar signature help?

**Yes.** After 10 s of confirmed track, in 100 random runs with 288 drone tracks and 828 bird tracks:

| | Motion only | Motion and radar signature | Change |
|---|---|---|---|
| Balanced accuracy | 76.3% | 84.7% | +8.4 points (5.7 to 11.1) |
| Drones called drones | 67.2% | 75.3% | +8.1 points (3.1 to 13.4) |
| Birds called drones | 14.7% | 6.0% | −8.7 points (−10.6 to −6.8) |

This meets the exit gate of Phase 5, and supports the first part of hypothesis H3. Alerts do not exist until Phase 6, so H3 itself is not tested yet. [Table](both-against-motion.csv)

## 2. Is the requirement met?

**No, not over all ranges.** SRS-PRF-05 asks for 90% after 10 s of confirmed track. The result is **84.7%** (81.9 to 87.7), or 89.8% (86.9 to 92.2) after 40 s.

![Accuracy against range for motion, radar signature and both](accuracy-vs-range.png)

| Range | Balanced accuracy, both kinds of evidence | Tracks |
|---|---|---|
| Under 1 km | 100% (only 18 drones, so this could easily be a few points lower) | 159 |
| 1–1.5 km | 97.0% (92.1 to 99.7) | 163 |
| 1.5–2 km | 91.5% (86.0 to 95.9) | 216 |
| 2–3 km | 82.2% (78.2 to 86.4) | 428 |
| 3–5 km | 68.8% (61.8 to 75.3) | 150 |

The estimate is above 90% up to 2 km and falls beyond. The reason is physical: a rotor blade reflects far less than the body, and received power falls with the fourth power of range. Beyond about 2 km the blades sink into the noise, and a small drone and a bird then look alike. The radar confirms drones at 3 km or more, so **a drone is usually tracked before it can be identified**.

More training data did not help the motion model: three times as many runs moved its validation accuracy from 83.6% to 83.8%.

[All values](accuracy.csv) · [every track](tracks.csv)

## 3. Did it learn the target, or the simulator?

- **Rotors held still.** The same nearby objects (under 1 km) were simulated again with the moving parts frozen. Drones recognised fell from 97.3% to **2.3%**, and aircraft from 99.1% to 9.0%. Birds stayed at 97.5%. The network relies on moving blades, not on some other trace of the simulation. [Table](frozen-rotors.csv)
- **Nothing given away by layout.** Range, bearing, height and radar cross-section are not given to the motion model. Drones and birds share path shapes, heights and starting places, which a test checks.
- **What this cannot show** is whether simulated rotors and wings resemble real ones. Only real measurements can (SRS-CLS-05).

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
| S6, drone in a flock: drones called drones | 7 of 9 | 7 of 8 |
| S7, five drones | 24 of 25 | 23 of 26 |
| S1, single drone | 7 of 7 | 6 of 7 |
| S3, radio-silent drone | 5 of 5 | 4 of 5 |
| S4, stops and hovers | 3 of 5 | 4 of 5 |
| S2, fast and low | 4 of 14 | 8 of 14 |

In **S2** motion alone called the other 10 tracks aircraft: at 40 m/s the drone is as fast as the slowest aircraft in the training traffic. With both kinds of evidence, the other 6 were "unknown", which is the safer mistake. [Table](shipped-scenarios.csv)

## Limits

- All shapes, sizes, wingbeats and flight paths are assumed. Real drones and birds vary more.
- Drones are tracked for longer when they are easy to see, so the tracks scored are not a perfectly fair sample of all drones.
- Birds in a flock share a radar beam, so their signatures mix.
- Long dwells cannot be compared with real measurements until the real-data test is done.
