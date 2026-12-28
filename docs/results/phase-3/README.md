# Phase 3 results: RF, acoustic and camera models

Reproduce with `uv run python experiments/sensor_validation.py` (under a minute). The target is a small multirotor in the open. Every parameter is an assumed value for a generic sensor, listed in [SRS appendix A](../../02-SRS.md).

## 1. Does each simulated sensor follow its equation?

![Detection probability against range for three sensors](pd-vs-range.png)

Yes. With 5,000 trials at each of 21 points, the largest gap between simulated and calculated detection probability is 0.007, which is what chance alone would give. [All points](pd.csv).

This shows the code implements the equations correctly. It does **not** show that the equations match real equipment, which would need field measurements.

## 2. Who sees the drone, and when?

![When each sensor detects the drone in four scenarios](who-sees-the-drone.png)

One run of each scenario, seed 1. Each mark is a report in the drone's true direction.

- **S2:** a ridge and then buildings hide the drone. The radar has no detections before 38 s or between 75 and 88 s.
- **S3:** the RF receiver hears nothing once the drone stops transmitting. The radar is unaffected.
- **S4:** the radar loses the drone the moment it hovers. The RF receiver still hears it. The camera follows for 6 more seconds, then stops because the radar track that was steering it has been dropped.

No sensor covers all four cases, and S4 shows a failure in one sensor spreading to another. Combining them is the job of Phase 4; for now only the radar feeds the tracker.

## 3. What does weather do?

Range at which half of all reports detect the drone, calculated from the equations:

| Weather | Radar | RF | Microphones | Camera |
|---|---|---|---|---|
| Clear day | 3.6 km | 7.7 km | 220 m | 1.4 km |
| Rain, 10 mm/h | 3.4 km | 7.7 km | 220 m | 0.8 km |
| Heavy rain, 25 mm/h | 3.0 km | 7.7 km | 220 m | 0.6 km |
| Fog, 500 m visibility | 3.6 km | 7.7 km | 220 m | 0.3 km |
| Night | 3.6 km | 7.7 km | 220 m | 0.7 km |
| Wind, 10 m/s | 3.6 km | 7.7 km | 70 m | 1.4 km |
| Noisy site, 60 dB | 3.6 km | 7.7 km | 40 m | 1.4 km |

These are single-report values in the open. The radar column uses 0.01 m². In simulation each sensor is also limited by its configured coverage (3 km for the camera, 500 m for the microphones), and wind adds radar clutter, which this table does not show. Noise from rain at the microphones is not modelled.

## 4. Birds

In S5, 44 birds and no drone, the radar tracker follows birds almost continuously. They are real objects, so these are not false *tracks*, but an operator would not want alerts for them. Nothing in the system can yet tell a bird from a drone; that is Phase 5.
