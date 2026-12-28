# Phase 2 results: radar validation (experiment E1)

Reproduce with `uv run python experiments/radar_validation.py`. The target is a 0.01 m² drone flying straight at the radar in clear air. All radar parameters are the assumed values in [SRS appendix A.1](../../02-SRS.md).

## 1. Do the radar models match theory?

![Detection probability against range](pd-vs-range.png)

L1 is the fast model used in every simulation. L2 builds the raw signal pulse by pulse. With 5,000 trials per point, both agree with the closed-form result, and with each other to within 0.014. The requirement (SRS-SEN-07) allows 0.05.

| Range | SNR | Theory | L1 | L2 | L2, any velocity |
|---|---|---|---|---|---|
| 1.5 km | 28.0 dB | 0.979 | 0.980 | 0.979 | 0.971 |
| 2.0 km | 23.0 dB | 0.934 | 0.932 | 0.932 | 0.912 |
| 2.5 km | 19.2 dB | 0.847 | 0.853 | 0.839 | 0.787 |
| 3.0 km | 16.0 dB | 0.712 | 0.709 | 0.703 | 0.636 |
| 3.5 km | 13.3 dB | 0.540 | 0.539 | 0.549 | 0.428 |
| 4.0 km | 11.0 dB | 0.361 | 0.359 | 0.353 | 0.273 |
| 5.0 km | 7.1 dB | 0.106 | 0.104 | 0.107 | 0.068 |

**The last column matters.** The agreement holds when the target's velocity falls on the centre of a Doppler bin. At an arbitrary velocity the echo is split between two bins and Pd falls by up to 0.11. L1 does not model this separately; it is treated as part of the 8 dB system loss. If that allowance were considered already spent on other losses, L1 would be optimistic at long range.

## 2. How far out is a drone confirmed?

![Share of runs with a confirmed track against range](confirmation-range.png)

| Speed | Required | Runs meeting it (385) | 95% interval | Exceeded by 90% of runs | Predicted by the feasibility budget |
|---|---|---|---|---|---|
| 20 m/s | 3.0 km in 90% of runs | 99.7% | 98.5–100% | 3.38 km | 3.41 km |
| 40 m/s | 2.7 km in 90% of runs | 99.2% | 97.7–99.7% | 3.00 km | 3.09 km |

SRS-PRF-01 and SRS-PRF-02 are met with the radar alone. These are provisional: terrain, buildings and weather arrive in Phase 3 and can only reduce range.

## 3. False tracks

In 20 simulated hours of empty sky there were 18 false confirmed tracks: **0.90 per hour, 95% interval 0.53 to 1.42.** They come from wind-blown vegetation, not receiver noise: repeating the same 20 seeds with `clutter_points: 0` gave none. That agrees with the feasibility budget, which predicted about 2 × 10⁻⁵ per hour from noise alone. (The clutter-free repeat was a one-off check and is not part of the script.)

This is not yet a test of SRS-PRF-03, which limits false *alerts* and includes birds. There are no birds, classification or alerts at this stage.

## 4. Can rotors be told from wings?

![Simulated signatures of a multirotor and a bird](micro-doppler.png)

One simulated 100 ms dwell on each target at about 300 m. Rotor blades spread energy 71 m/s either side of the body, which is their tip speed; the part beyond −80 m/s wraps round to the top of the plot. The bird's wings add little beyond a few metres per second. At about 700 m the rotor energy is already close to the noise, so this cue works at much shorter range than detection does. Phase 5 has to deal with that.

## What the radar cannot do

Scenario S4 flies a drone in and stops it. The radar loses the track within 10 seconds, because a hovering drone returns no Doppler shift from its body. This is the gap the other sensors must fill in Phase 3.
