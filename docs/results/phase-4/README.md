# Phase 4 results: combining the sensors

These are **preliminary**. The runs were repeated, on the same seeds, after the tracker was repaired in [Phase 7](../phase-7/README.md); S2 and S6 changed slightly, the rest hardly. The tracker was adjusted on S1 to S4 using seeds 1 to 5, and the results below use seeds it had not seen, but the same scenarios. The full experiments (E2 and E3) over varied conditions are in [Phase 7](../phase-7/README.md).

Reproduce sections 1 to 3 with `uv run python experiments/fusion_comparison.py` (about 9 minutes) and section 4 with `uv run python experiments/fusion_requirements.py` (about 20 minutes).

The error measure is GOSPA, which combines position error, missed targets and false tracks. Every tracker saw the same simulated world for each seed. Differences are paired by seed, with 95% confidence intervals.

## 1. Does combining sensors help?

![Tracking error with different sensors in four scenarios](fusion-comparison.png)

Twenty runs each. Lines show 95% intervals of the mean; some are too short to see.

| Scenario | Change in error: all four sensors against the Phase 2 radar-only tracker | Share of time the drone stays tracked once found |
|---|---|---|
| S1: flies straight in | −6.5 m (−7.7 to −5.3) | 94% → 100% |
| S2: fast, low, behind a ridge | −1.6 m (−2.8 to −0.3) | 83% → 84% |
| S3: goes radio-silent | −5.9 m (−6.9 to −4.8) | 94% → 98% |
| S4: stops and hovers | −31.8 m (−32.4 to −31.3) | 57% → 100% |

- **S4 is where fusion matters.** The radar cannot see a hovering drone. Adding either RF or the camera keeps the track alive (100% and 99% of the time). The camera makes it more accurate: 8 m error, against 16 m with RF.
- **S2 barely improves.** Hills and buildings hide the drone from every sensor at once, so adding sensors at the same site cannot help. More false-track samples also appear than with the old tracker (+3.9 per run, +2.0 to +5.8): the track coasts on wrongly after the drone turns out of sight.
- **Most of the S1 error is the wait before the first confirmed track**, which only the radar's range can shorten.

[All values](summary.csv) · [all paired differences](paired-differences.csv) · [every run](runs.csv)

## 2. Does it matter how radio silence is treated?

In S3 the drone stops transmitting halfway. Three ways to treat the silence:

| Treatment | Mean error | Time tracked once found | Track numbers used |
|---|---|---|---|
| Silence means the drone is probably absent (conventional) | 51.1 m | 51% | 7.2 |
| Estimate whether it is transmitting (proposed) | 33.7 m | 98% | 1.1 |
| Ignore silence | 33.3 m | 99% | 1.1 |

**The conventional treatment is clearly bad here:** the proposed one lowers the error by 17.4 m (15.7 to 19.0). That is hypothesis H2 as it is worded.

**But simply ignoring silence does as well.** The difference is 0.4 m in its favour, within chance (−0.2 to +1.0). So these runs do not show that estimating emission *tracks* better than the simplest fix. What it adds is an answer to a question the simple fix cannot: whether this drone is transmitting. Whether that helps decisions is for Phases 5 and 6. The thesis must report this comparison, because an examiner will ask for it.

**There is a cost.** With birds only (S5, 8 runs), the proposed treatment gave 24 more false-track samples per run than the conventional one (12 to 35), which gave none. Conventional fusion is strict with everything silent, birds included.

## 3. Is JPDA better than nearest neighbour?

**Not shown.** With a drone inside a flock (S6, 8 runs), the error is the same within chance (−1.1 m, −2.7 to +0.5), and so is the number of false-track samples (6 against 7 on average). JPDA has a known weakness here: it blends the positions of targets that fly close together.

In S7, with five drones, JPDA looked better in all four development runs, with a mean error of 51 m against 74 m. Four runs on development seeds are not evidence, and it was not tested further.

## 4. Are the requirements still met?

Yes, with room to spare. Same test as Phase 2 (a 0.01 m² drone flying straight in, clear air, no obstructions), now with all four sensors and 385 new seeds per speed. Terrain, weather and birds would make every value worse.

| Requirement | Result | 95% interval |
|---|---|---|
| Confirmed by 3.0 km at 20 m/s in 90% of runs (SRS-PRF-01) | 99.7% | 98.5–100% |
| Confirmed by 2.7 km at 40 m/s in 90% of runs (SRS-PRF-02) | 99.5% | 98.1–99.9% |
| Horizontal error at 1–2 km no more than 15 m (SRS-PRF-04) | 3.2 m at 20 m/s, 3.8 m at 40 m/s | 2.8–3.5 m, 3.5–4.2 m |

In 20 simulated hours of empty sky there were **no false tracks** (95% interval up to 0.18 per hour). The Phase 2 tracker made 18 in a different set of 20 hours, all from moving vegetation, which this tracker's model of false alarms expects.

**The tracker is cautious.** For a drone flying perfectly straight, 99% of true positions fall inside its stated 95% region, and the average normalised squared position error is about 1.4 where 3 would be ideal. It allows for turns that this drone never makes. [Table](requirements.csv)

## 5. Is the tracker implemented correctly?

| Check | Result |
|---|---|
| Prediction and association against Stone Soup, linear case with two tracks and three shared plots | Exact enumeration agrees to 10⁻⁶; the fast approximation used here is within 0.03 |
| Fast association against exact enumeration, 200 random cases | Mean worst error under 0.03, largest under 0.2 |
| Complete filter with radar and RF, when its assumptions hold | Average normalised squared error within its 95% bounds (ideal 6.0; 6.01 over about 1,000 separate runs) |
| Three-model prediction against simulated motion that switches as assumed | 6.0 ± 0.35 |
| RF silence against the SRS equations, worked independently | Agrees to 0.002 |

## Limits

- The tracker's beliefs about sensor performance use the same equations and values as the simulator. Real sensors would match less well; experiment E6 tests that.
- It is given an exact map of the terrain and buildings.
- Birds are still tracked as real objects. Telling them from drones is Phase 5.
