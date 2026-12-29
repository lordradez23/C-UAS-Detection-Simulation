# Phase 6 results: authorisation and alerts

Reproduce with `uv run python experiments/alerting.py` (about an hour on 4 cores). The rule for raising an alert was chosen on other seeds (3000 to 3119), and has not changed since. The runs were repeated, on the same seeds, after the tracker was repaired in [Phase 7](../phase-7/README.md); every verdict stayed the same. Ranges in brackets are 95% intervals.

## 1. Are the targets met?

| Requirement | Target | Result | Met? |
|---|---|---|---|
| False alerts with 44 birds and no drone (SRS-PRF-03) | At most 1 per hour, judged on the upper limit | 3 in 20 hours: 0.15 per hour (0.03 to 0.44) | **Yes** |
| Alert within 10 s of confirmation, drone transmitting (SRS-PRF-06) | At least 90% of runs | 99.5% of 385 (98.1 to 99.9) | **Yes** |
| The same, drone that never transmits | At least 90% of runs | 8.3% of 385 (5.9 to 11.5) | **No** |

**Silent drones are alerted on, but late.** All 385 were. The usual (median) delay was 24 s, and 95% were alerted on within 83 s, at these distances:

| Drone | Usual range at the alert | 90% of runs lie between |
|---|---|---|
| Transmitting | 3.7 km | 3.1 and 4.3 km |
| Never transmitting | 3.1 km | 2.3 and 3.8 km |

At 20 m/s, a drone first alerted on at 2.3 km is still about 89 s from the critical zone.

## 2. Why not a quicker rule?

![Share of drones alerted on in time against false alerts per hour](trade-off.png)

Each point is a different amount of evidence needed before a track counts as a drone. The circles mark the rule in use.

- **No tested setting meets both targets for silent drones.** Even at 3.4 false alerts an hour, only 62% are alerted on within 10 s.
- The reason is physical. At 3 to 4 km the rotor echoes are lost in noise (see the [Phase 5 results](../phase-5/README.md)), so for the first seconds a silent drone and a bird look alike to the radar. A transmitting drone gives itself away by radio.
- With 20 hours of birds, the rule in use could have been relaxed a little, to 12, and still met the false alert limit. It was not changed after seeing these results.

## 3. All scenarios

Ten runs each, so these show behaviour, not precise rates.

| Scenario | Unauthorised drones | Alerted on | Within 10 s | Usual delay | False alerts |
|---|---|---|---|---|---|
| S1 single inbound | 10 | 10 | 10 | 6 s | 1 |
| S2 fast and low | 10 | 10 | 9 | 8 s | 0 |
| S3 falls silent on the way | 10 | 10 | 9 | 6 s | 1 |
| S4 stops and hovers | 10 | 10 | 10 | 6 s | 0 |
| S5 birds only | 0 | – | – | – | 0 |
| S6 through a flock | 10 | 10 | 7 | 7 s | 0 |
| S7 five drones, one silent | 50 | 50 | 39 | 6 s | 0 |
| S8 approved flight strays, false identity | 20 | 20 | 19 | 2.5 s | 0 |

No unauthorised drone went without an alert. Birds around the drone (S6) and a silent drone in the group (S7) slow some alerts down. The shortest warning before the critical zone was 22 s, in S2, where hills hide a 40 m/s drone. Only S2, S7 and S8 have drones that reach that zone before the run ends.

With one drone and no birds, 3 of 385 runs also had an alert on something else.

## 4. Can a drone borrow an approved identity?

A drone inside its approved volume broadcast a position that was wrong by a fixed distance. Forty runs each:

| Broadcast position is wrong by | Caught |
|---|---|
| 0 or 25 m | 0 of 40 |
| 50 m or more | 40 of 40 |

A lie smaller than the error of the track and of ordinary satellite navigation cannot be told from an honest message. A drone that sends an approved identity **and** its true position, inside the approved volume, is accepted. Only signed broadcasts could prevent that.

## 5. Limits

- The birds here come from the same generator used to choose the rule, though not the same runs.
- The rate is for one site with 44 birds. It is not a prediction for a real airfield.
- The weights in the threat score are a judgement. Nothing here tests whether operators would agree with the ranking.
