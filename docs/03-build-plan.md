# Build Plan

**Version:** 0.1 · **Companions:** [PRD](01-PRD.md) · [SRS](02-SRS.md)

Phases are ordered by dependency and end at a testable gate. They carry no dates because the defence date is not yet known; fix the dates by working backwards from it, and reserve the end for thesis writing and rehearsal.

## 1. Strategy

1. **Thin slice first.** One drone, one radar, one tracker, one score, end to end, before any depth. After Phase 1 there is always something working to show.
2. **Science before screens.** The console comes after the experiments. A polished display over weak results will not survive questioning.
3. **Freeze targets before measuring.** Acceptance values live in the SRS and are versioned.
4. **Every phase produces thesis text.** Draft the matching section while the reasoning is fresh.

## 2. Phases

```mermaid
flowchart LR
  P0[0 Foundation] --> P1[1 Thin slice]
  P1 --> P2[2 Radar depth]
  P1 --> P3[3 RF, acoustic, EO/IR]
  P2 --> P4[4 Fusion tracker]
  P3 --> P4
  P2 --> P5[5 Classification]
  P4 --> P6[6 Authorisation and threat]
  P5 --> P6
  P6 --> P7[7 Experiments]
  P6 --> P8[8 Console]
  P7 --> P9[9 Freeze and defence]
  P8 --> P9
```

| # | Build | Exit gate | Thesis section |
|---|---|---|---|
| **0** | Package skeleton, typed message contracts, CI, configuration, seeded random streams | CI green; same seed gives an identical event log | Methodology |
| **1** | Kinematic target, ideal radar measurement, single-target EKF, GOSPA scorer, run report | `cuas run` prints a GOSPA score; ground-truth isolation test passes | System overview |
| **2** | Radar link budget, Swerling fluctuation, clutter and Doppler notch, dwell scheduler; signal-level I/Q model with micro-Doppler | Measured Pd matches theory; the two fidelity levels agree (SRS-SEN-07) | Radar modelling |
| **3** | RF propagation and bearing, acoustic propagation, EO/IR geometry and cueing, occlusion, weather, birds | Each model reproduces its analytic curve | Sensor modelling |
| **4** | JPDA association, IMM filter, existence and emission probability, asynchronous sensor updates | Agrees with the Stone Soup baseline on a linear reference case; filter consistency test passes | Tracking and fusion |
| **5** | Feature extraction, classical baseline, spectrogram CNN, probability calibration, real-data test | Classifier beats the kinematics-only baseline on held-out data, or the shortfall is documented | Classification |
| **6** | Zones, authorisation registry, broadcast-ID consistency, threat score, alert lifecycle | All decision-table cases pass | Decision logic |
| **7** | Batch runner, experiments E1–E7, statistics, figures generated from data | Every hypothesis has a result with a confidence interval | Results |
| **8** | API, live stream, 3D console, replay, fault injection | Full demo runs offline on the presentation machine | Implementation |
| **9** | Freeze, rerun all experiments from a clean checkout, traceability audit, rehearsal | Clean-checkout figures match the thesis | Discussion, conclusion |

Phases 2 and 3 are independent of each other, as are 7 and 8.

### Progress

Phase 2 also brought forward the nearest-neighbour tracker that Phase 4 needs as its baseline, because a single-target tracker cannot work among false alarms.

| Phase | State | Evidence |
|---|---|---|
| 0 | Complete | Same seed gives an identical recording in separate processes |
| 1 | Complete | `cuas run` prints a GOSPA score; the ground-truth isolation tests pass; GOSPA agrees with Stone Soup on randomly generated cases |
| 2 | Complete; tracks request long dwells since Phase 5 | Both radar models match theory and agree to within 0.014; [full results](results/phase-2/README.md) |
| 3 | Complete; loitering, evasive and terrain-following flight were added later | All 21 checked points match their equations to within 0.007; [full results](results/phase-3/README.md) |
| 4 | Complete, with the gaps listed below | Association agrees with Stone Soup on a linear case; the consistency tests pass; [full results](results/phase-4/README.md) |
| 5 | Complete, with the gaps listed below | Beats the motion-only baseline by 8.4 points (5.7 to 11.1) on unseen objects; [full results](results/phase-5/README.md) |
| 6 | Complete, with the gap listed below | All decision-table cases pass; 0.15 false alerts per hour among birds (0.03 to 0.44); [full results](results/phase-6/README.md) |
| 7 | Complete, with the gaps listed below | H1 and H2 supported, H3 not; every one has an interval; [full results](results/phase-7/README.md) |

Phase 7 gaps:

- **H3 is not supported:** motion alone already gave no false alerts in 10 hours of birds.
- **Ignoring RF silence tracks as well as estimating it**, so the advantage in H2 is over the conventional treatment only.
- Vegetation moving twice as fast as assumed gives about 8 false alerts per hour in S1. A clutter map learnt while running is the first thing to add in future work.
- The number of targets was not varied separately in E5.

Phase 6 gap:

- **SRS-PRF-06 is met only for drones that transmit** (99.2% within 10 s). Of drones that never transmit, 8.3% are alerted on that soon. All are alerted on eventually, after 24 s in the usual case.

Phase 5 gaps:

- **SRS-PRF-05 is not met over all ranges:** 84.7% against 90% after 10 s of confirmed track. The estimate is above 90% up to 2 km.
- On real 77 GHz echoes, a model trained only on simulated ones reaches 77% to 90%, depending on the noise level assumed, against 95% when trained on real ones. Simulated rotors are too simple close to the body. Better rotors would have to be made **without** looking at the test measurements; this is left for future work.
- The neural network is not shown to be better than hand-made features. Item 4 of the cut order would therefore cost little.
- Stated probabilities understate the chance of a drone in the 10–30% range.

Phase 4 gaps:

- If the radar fails, existing tracks continue but no new ones can start, because the other sensors give only a direction. The system reports this as zero detection range.
- Hypothesis H2 holds in the preliminary runs as it is worded, but simply ignoring RF silence works equally well. See section 2 of the Phase 4 results. Phase 7 confirmed this.

**Phase 1 check, scenario S1, 100 seeds (100 to 199), idealised radar:**

| Measure | Mean | Range over seeds |
|---|---|---|
| Mean GOSPA | 16.0 m | 13.1 to 19.7 m |
| Horizontal RMSE at 1–2 km, tracked | 5.9 m | 3.5 to 8.2 m |
| Same, raw radar plots without tracking | 9.3 m | 6.8 to 11.6 m |

The two RMSE rows are not measured identically: the tracked error includes sensor delay, and the raw error does not. These figures check the pipeline. They are not evidence for the performance requirements, which need the realistic radar of Phase 2.

**Known limitation:** the filter is slightly overconfident. Across eight repeats of the consistency test, average normalised squared error was about 6.1 against an ideal of 6.0. It stayed within the 95% bounds at the end of every repeat.

## 3. Explanation check

At the end of each phase, without notes, you should be able to answer the phase's question aloud. If not, the phase is not finished, whatever the tests say.

| Phase | Question |
|---|---|
| 1 | Why must the tracker never see ground truth, and how is that enforced? |
| 2 | Derive maximum detection range from the radar equation. Why does range scale with the fourth root of power? |
| 3 | Why does a hovering drone disappear from a Doppler radar? |
| 4 | What does JPDA do that nearest-neighbour does not? When does IMM help? |
| 5 | How do you know the classifier learned the target and not an artefact of the simulator? |
| 6 | Why is a missing broadcast ID not proof that a drone is hostile? |
| 7 | Why 385 runs? What does the confidence interval *not* cover? |

Confirm your institution's rules on AI-assisted code and writing now, and keep a record of assistance as you go.

## 4. Cut order

If time runs short, cut from the top. Each cut leaves a coherent project.

1. Sensor-placement optimisation (F13), SAPIENT export (F12)
2. PX4 trajectories (F11); kinematic models remain
3. 3D terrain in the console; use a 2D map
4. CNN classifier; keep the classical feature-based one
5. Acoustic sensor; drops fusion to three modalities, and H1 must be reworded

**Never cut:** ground-truth isolation, radar validation, the fusion comparison (E2, E3), confidence intervals, model-mismatch experiment (E6).

## 5. Defence demonstration

A sequence chosen so each step shows a claim:

1. **Quiet site with birds.** No alert. Shows the false-alarm problem being handled.
2. **Authorised survey flight.** Identified and left alone, until it leaves its approved area.
3. **Radio-silent intruder.** RF sees nothing; radar and camera carry the track. Emission-aware fusion is toggled off, then on.
4. **Examiner's choice.** They disable a sensor or change the weather, live.
5. **The evidence.** Move from the single run to the Monte Carlo result: one demo is an anecdote, the distribution is the finding.

## 6. Questions to expect

| Question | Where the answer comes from |
|---|---|
| Isn't this circular? You made the data. | PRD section 8; experiment E6; real-data test |
| Why not just MATLAB? | SRS section 3.4: reproducibility without a licence, one codebase from physics to console; MATLAB is an optional cross-check |
| Which parts did you write and which are libraries? | SRS section 3.4, "build or reuse" |
| Where does it fail? | SRS section 2.4; results of E5 and E6 |
| How would this move to real hardware? | Sensor adapters replace simulated sensors behind the same message contract; calibration and field validation would then be required |

## 7. Immediate next steps

1. Take the PRD's five questions (section 10) to the supervisor.
2. Literature check on emission-aware or non-cooperative-emitter track existence.
3. Start Phase 0, which depends on neither.
