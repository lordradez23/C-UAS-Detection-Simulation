# Phase 7 results: the experiments

Reproduce with:

```bash
uv run cuas experiment experiments/e2-fusion.yaml --out docs/results/phase-7/e2-fusion   # and the other e*.yaml files
uv run python experiments/e4_micro_doppler.py
uv run python experiments/findings.py                 # hypothesis tests and figures, seconds
```

On 4 cores the runs take about three hours altogether. Every configuration sees the same simulated world for each seed, so differences are paired. Ranges in brackets are 95% intervals. The error measure is GOSPA, in metres: it combines position error, missed targets and false tracks, so lower is better.

## 1. The three hypotheses

The measure and test for each were fixed before these runs were looked at. The p-values are corrected together (Holm).

| Hypothesis | Measure | Difference | Corrected p | Supported? |
|---|---|---|---|---|
| **H1** Fusing four sensors tracks better than radar alone | Error averaged over all 8 scenarios, 30 seeds | −8.3 m (−8.8 to −7.7), from 110.8 m | 0.0003 | **Yes** |
| **H2** Estimating whether a drone transmits keeps silent drones tracked | Share of time tracked, five silent drones, 40 seeds | 66% → 95%, +28.7 points (27.5 to 29.9) | 0.0003 | **Yes, as worded. See section 3** |
| **H3** Rotor signatures cut false alerts from birds | False alerts per hour at equal detection rate | 0 (0 in 10 h with motion alone, 0 in 10 h with both) | 1.0 | **No** |

Everything below this table is exploratory: many comparisons, not corrected for their number.

## 2. What does each sensor add? (E2)

![Extra error in each scenario when sensors are removed](fusion.png)

Each point is the extra error when the named sensors are taken away. Right of the line means they helped.

| Scenario | All four | Radar only | Without RF | Without sound | Without camera |
|---|---|---|---|---|---|
| S1 single inbound | 32.9 | 36.0 | 33.3 | 32.9 | 35.6 |
| S2 fast and low | 43.3 | 45.2 | 43.6 | 43.3 | 44.8 |
| S3 falls silent | 33.7 | 35.9 | 33.2 | 33.7 | 36.5 |
| S4 stops and hovers | 7.3 | 38.8 | 8.6 | 7.3 | 16.9 |
| S5 birds only | 369.3 | 371.9 | 369.1 | 369.0 | 372.7 |
| S6 through a flock | 248.5 | 251.8 | 248.6 | 248.6 | 252.4 |
| S7 five drones | 65.2 | 82.0 | 74.2 | 65.2 | 71.8 |
| S8 approved and false identity | 19.6 | 24.5 | 21.2 | 25.4 | 18.0 |

- **Fusion helps in all eight scenarios, but mostly in two.** The gain is 31.5 m for a hovering drone, which the radar cannot see, and 16.8 m for five drones. Elsewhere it is 2 to 5 m.
- **The camera adds most** overall (3.6 m), then RF (1.5 m).
- **The microphones add almost nothing except in S8** (5.8 m there). They hear only a few hundred metres.
- **More sensors are not always better.** In S8 the system does slightly better *without* the camera, by 1.7 m (0.6 to 2.6).
- S5 and S6 have large errors because 44 birds count as targets, and most are too small or far away to see. Compare within a row, not between rows.
- **Fusion has a cost.** With radar only there are almost no false-track samples in S6 and S7; with all four there are 8 and 10 per run.

Single sensors other than radar are not compared, because only the radar measures distance and so only it can start a track.

## 3. Does it help to estimate whether a drone transmits? (E3)

![Time tracked against the share of silent drones, for three ways of treating silence](radio-silence.png)

| Five drones, of which | Silence means absent (conventional) | Estimated (this project) | Silence ignored |
|---|---|---|---|
| none is silent | 98.9% | 99.0% | 99.3% |
| two are silent | 93.1% | 98.6% | 98.8% |
| all are silent | 66.0% | 94.7% | 94.5% |

- **Treating silence as absence is a serious mistake** when drones may be silent. It is slightly better (2.1 m) when all of them transmit.
- **Simply ignoring silence does as well as estimating it.** With all five silent the difference is 0.2 points (−0.1 to +0.6). In S3 ignoring is even slightly better, by 0.7 m (0.2 to 1.5). So H2 shows that the conventional treatment is wrong. It does **not** show that the proposed treatment tracks better than the simplest repair.
- What the estimate does add is the answer to a different question: is this drone transmitting? The alert explanation and the console use it.
- **Guard against false tracks** (S5, birds only): 18.5 false-track samples per run estimated, 19.5 ignored, 0.3 conventional. The conventional treatment is strict with birds too. It also misses more of them, so its total error is 41 m higher.

## 4. Do rotor signatures cut false alerts? (E4)

![False alerts per hour among birds with each kind of evidence](micro-doppler.png)

Radio evidence was left out, because it would hide what the radar adds. For each kind of evidence, the strictest alert rule was found that still alerted on 90% of silent drones by 1.5 km. False alerts were then counted in 10 new hours of 44 birds and no drone.

| Evidence | False alerts per hour | Silent drones alerted on by 1.5 km, 200 new runs |
|---|---|---|
| Motion only | 0 in 10 h (up to 0.37) | 93.0% (88.6 to 95.8) |
| Rotor signature only | 1.7 (1.0 to 2.7) | 81.5% (75.5 to 86.3) |
| Both | 0 in 10 h (up to 0.37) | 94.0% (89.8 to 96.5) |

- **H3 is not supported.** Motion alone already gave no false alerts at this detection rate, so rotor signatures had nothing left to remove. A test that starts at zero cannot show an improvement. "No difference found" is not "proved equal": 10 hours cannot separate rates below about 0.4 per hour.
- **The signature alone is clearly worse**, with more false alerts *and* fewer drones found. Its rule reached 91% in tuning but only 81.5% on new runs, so that row is not quite at the same detection rate.
- **This does not contradict Phase 5**, where the signature raised accuracy by 8.4 points. That was one decision after 10 s of track. An alert may wait and collect evidence down to 1.5 km, and over that time motion is enough.
- **Do not carry this over to real birds.** Motion works this well against the birds of this simulator. A real gull or hawk may fly more like a drone.

## 5. What if equipment fails or the weather is bad? (E5)

![Extra error for each fault or weather condition in three scenarios](degradation.png)

- **Losing the radar is by far the worst.** Existing tracks cannot be kept accurate for long and new ones cannot start. In S1, where the drone is still far away when the radar fails at 60 s, only 47% of drones are ever alerted on.
- **Losing RF or the camera is survivable.** Every drone is still alerted on. The camera matters most for the hovering drone (error 7.8 → 14.2 m).
- **Heavy rain and fog blind the camera when it is needed most.** The hovering drone is then tracked 55% of the time instead of 100%, which is no better than radar alone. In heavy rain, 3 of 30 drones in S2 got no alert.
- **Strong wind creates false tracks**, about one per run, because vegetation moves faster than the tracker assumes. There were 3 false alerts in 90 runs, against 1 in the 90 normal runs, too few to compare.

The SRS also lists the number of targets as a condition. It was not varied separately; S7 with five drones is the only evidence on it.

## 6. What if the tracker's assumptions are wrong? (E6)

The simulated world was changed and the tracker was not told.

![Extra error for each wrong assumption in two scenarios](wrong-assumptions.png)

| The world differs by | Error, S1 | Error, S4 | What happens |
|---|---|---|---|
| nothing | 33.1 | 8.3 | |
| clutter moving twice as fast | **98.3** | **89.4** | About 10 false tracks per run |
| radar bearing off by 1° | 51.3 | 16.3 | Tracks are kept, but in the wrong place |
| radar 6 dB noisier | 49.3 | 12.5 | Found later |
| drone a third the size | 46.9 | 11.3 | Found later |
| measurements twice as rough | 36.8 | 9.8 | |
| RF recognised 6 dB later | 34.3 | 8.6 | |
| five times the clutter | 33.1 | 8.3 | No effect |

- **The speed of clutter is the assumption that matters.** The tracker expects moving vegetation below 4 m/s. When it is faster, the same bushes appear again and again and look like targets. In S1 this gave 12 false alerts in 30 runs of 3 minutes, about 8 per hour against a limit of 1.
- **The amount of clutter does not matter**, if its speed is as expected. This was checked: the radar did report 4.6 false plots per scan instead of 0.9, and the tracker rejected them.
- Every drone was still alerted on in every case.
- A real installation would need to **measure its own clutter** before use. Learning the clutter map while running is the most useful improvement to make next.

## 7. A fault these experiments found

This is the second round. In the first (seeds 70000 onwards), S8 was about 26 m *worse* with the RF sensor than without it.

The cause was a phantom. When a drone escaped its track in a sharp turn, a new track started on it. The old one stayed alive as an apparently hovering drone, kept going by the radio bearing that now belonged to the new track.

The tracker now lets a new track **take over** from an old one that only the radio still supports, if a drone could have flown between them (SRS A.7). It was tuned on development seeds, and all experiments were then repeated on seeds never used before. The hypothesis tests were not changed. The list of alert rules tried in E4 was made longer, because motion alone met the detection rate even at its strictest rule. That was decided from tuning runs, before any evaluation run of E4 was looked at.

| Error in the second round | Without the repair | With it | Difference |
|---|---|---|---|
| S8 approved and false identity | 49.3 | 19.6 | −29.7 (−31.3 to −28.1) |
| S7 five drones | 66.5 | 65.2 | −1.3 (−6.4 to +3.3), no clear change |
| S2 fast and low | 44.0 | 43.3 | −0.7 (−1.1 to −0.3) |
| Average of all eight | 106.5 | 102.5 | −4.0 (−4.6 to −3.4) |

H1 was judged after this repair, and the repair makes the gain larger. Without it the gain over radar alone would be 4.3 m instead of 8.3 m.

## 8. The other two experiments

- **E1**, detection range against theory: see [Phase 2](../phase-2/README.md) and [Phase 3](../phase-3/README.md).
- **E7**, real radar echoes: see [Phase 5](../phase-5/README.md).

## 9. Limits

- The intervals cover chance within the simulation: a different run of the same simulated world. They do **not** cover the difference between the simulation and reality.
- The eight scenarios were written for this project. Another set would give another average for H1.
- The simulator and the tracker share their sensor equations. E6 relaxes this one assumption at a time, not in combination.
- E5 and E6 use 30 runs per case in two or three scenarios, enough to show large effects only.
