# Verification

Every requirement of the [SRS](02-SRS.md), whether it is met, and where the evidence is. CI writes the matching list of automated tests to `build/traceability.md` on every push.

**In short.** Of the 53 Must requirements, all are built and verified except two performance targets that are **missed**: PRF-05 (drone or bird) and PRF-06 for drones that never transmit. One Should (SCN-08) and one Could (EXP-04) were not built, as the cut order in the build plan allows.

"Tests" means automated tests named after the requirement. Everything was measured in simulation, on one computer, so "met" says the program does what was specified. It does not say a real site would see the same figures.

## Scenarios and sensors

| Requirement | State | Evidence |
|---|---|---|
| SCN-01, 02 Scenario files, checked before running | Met | Tests |
| SCN-03 Waypoint, loiter, hover, evasive and terrain-following flight | Met | Tests of speed, turn and climb limits |
| SCN-04 Birds and flocks | Met | Tests |
| SCN-05, 06 Hills, buildings and weather | Met | Tests; effect of weather in [E5](results/phase-7/README.md) |
| SCN-07 Transmitting, silent, or changing in flight | Met | Tests |
| SCN-08 PX4 flight logs (Should) | **Not built** | Second item in the cut order |
| SCN-09 True, absent and false broadcast identity | Met | Tests; [Phase 6](results/phase-6/README.md), section 4 |
| SEN-01, 02 Radar detection, false alarms, clutter, Doppler notch | Met | Tests; agrees with theory in [Phase 2](results/phase-2/README.md) |
| SEN-03 Shared radar time budget | Met | Tests |
| SEN-04 to 06 RF, sound, camera | Met | Tests; 21 points agree with their equations in [Phase 3](results/phase-3/README.md) |
| SEN-07 Signal-level radar agrees within 0.05 | Met | Largest difference 0.014, [Phase 2](results/phase-2/README.md) |
| SEN-08 Failure, degradation, bias and delay | Met | Tests; [E5](results/phase-7/README.md) |

## Tracking, classification and alerts

| Requirement | State | Evidence |
|---|---|---|
| TRK-01 to 06 Tracks, association, motion models, late reports, existence, emission | Met | Tests; association agrees with Stone Soup in [Phase 4](results/phase-4/README.md) |
| TRK-07 One sensor failed | Met | Tests; E5. Without the radar, existing tracks continue but none can start, and the console says so |
| TRK-08 Camera and long radar looks go where they are needed | Met | Tests |
| CLS-01 to 03 Calibrated probabilities, updated over time, motion-only baseline | Met | Tests; [Phase 5](results/phase-5/README.md). Chances of 10 to 30% are understated |
| CLS-04 No object in both training and test data | Met | Inspection: training seeds and test seeds are separate ranges in `experiments/classifier_examples.py` and `experiments/classification.py`; tests |
| CLS-05 Real 77 GHz echoes (Should) | Done | `experiments/real_radar_test.py`; 77% to 90% in [Phase 5](results/phase-5/README.md) |
| THR-01 to 05 Approved flights, false identities, threat score, alerts | Met | Tests, one per row of the decision table; [Phase 6](results/phase-6/README.md) |
| THR-06 No countermeasures | Met | Inspection: no module, message or button acts on a drone |

## Console, recording and experiments

| Requirement | State | Evidence |
|---|---|---|
| UI-01 to 04 Map, alerts with reasons, live faults, truth hidden by default | Met | Tests of the messages behind them; shown in the [demonstration](04-demonstration.md) |
| REC-01 Record and replay | Met | Tests |
| EXP-01, 02 Parallel batches, same seeds, paired differences | Met | Tests |
| EXP-03 Every figure and table made by script | Met | Inspection: each results page names its script |
| EXP-04 SAPIENT export (Could) | **Not built** | First item in the cut order |

## Performance

| Requirement | Target | Result (95% interval) | State |
|---|---|---|---|
| PRF-01 Confirmed at 20 m/s | By 3.0 km in 90% of runs | 99.7% (98.5 to 100) | Met |
| PRF-02 Confirmed at 40 m/s | By 2.7 km in 90% of runs | 99.5% (98.1 to 99.9) | Met |
| PRF-03 False alerts among birds | At most 1 per hour, upper limit | 0.15 (0.03 to 0.44) | Met |
| PRF-04 Horizontal error at 1–2 km | At most 15 m | 3.2 m at 20 m/s, 3.8 m at 40 m/s | Met |
| PRF-05 Drone or bird after 10 s | 90% balanced accuracy | 84.4% (81.6 to 87.4) | **Missed** |
| PRF-06 Alert within 10 s, transmitting | 90% of runs | 99.5% (98.1 to 99.9) | Met |
| PRF-06 The same, never transmits | 90% of runs | 8.3% (5.9 to 11.5) | **Missed** |
| PRF-07 Filter consistency | Inside 95% bounds | Inside | Met, by test |

PRF-01, 02 and 04 are in [Phase 4](results/phase-4/README.md), PRF-05 in [Phase 5](results/phase-5/README.md), PRF-03 and 06 in [Phase 6](results/phase-6/README.md). PRF-01, 02 and 04 hold for clear air without birds or obstructions. False alerts exceed the PRF-03 limit if vegetation moves twice as fast as assumed; see [Phase 7](results/phase-7/README.md), section 6.

## Quality

| Requirement | State | Evidence |
|---|---|---|
| NFR-01 Same input, same recording | Met | Test, in separate processes with different numbers of processor threads |
| NFR-02 Detection cannot read the truth | Met | Tests, and an import check in CI |
| NFR-03 Batch 10 times faster than real time | Met | Test; at least 34 times in [Phase 8](results/phase-8/README.md) |
| NFR-04 20 targets live in real time | Met on the computer used | [Phase 8](results/phase-8/README.md). **Repeat it on the defence laptop** |
| NFR-05 Detection to screen within 500 ms | Met on the computer used | 373 to 398 ms in three runs, [Phase 8](results/phase-8/README.md). **Repeat it on the defence laptop** |
| NFR-06 Works without internet | Met | Test; the page requested nothing from outside while running |
| NFR-07 85% branch coverage, strict types (Should) | Met | 98% overall; every sensor, tracking and decision module above 90%. CI enforces 85% overall and strict types |
| NFR-08 New sensor without changing association or existence (Should) | Met | Inspection: the tracker asks each sensor's belief class for its geometry, detection probability and false-alarm density |
| NFR-09 One command repeats a small experiment | Met | [Reference results](results/reference/), repeated from a clean checkout |
| NFR-10 Local only, input checked | Met | Tests |
| NFR-11 Severity not by colour alone (Should) | Met | Inspection: shape and wording differ, see [Phase 8](results/phase-8/README.md) |
