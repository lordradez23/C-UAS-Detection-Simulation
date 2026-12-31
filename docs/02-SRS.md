# System Requirements Specification

**Project:** Design and Simulation of an Unauthorized UAV/Drone Detection System for Restricted Airspace Environments
**Version:** 1.0
**Companions:** [PRD](01-PRD.md) · [Build plan](03-build-plan.md)

The structure is informed by ISO/IEC/IEEE 29148 and the evaluation approach by CWA 18150:2024, the COURAGEOUS counter-UAS test methodology [1]. Compliance with neither is claimed.

## 1. Introduction

### 1.1 Purpose
Defines what the system shall do, how it is structured, which models it uses and how each requirement is verified.

### 1.2 Terms

| Term | Meaning |
|---|---|
| Plot | A single sensor detection at one instant |
| Track | A target estimate maintained over time |
| Confirmed track | A track whose existence probability has passed the confirmation threshold |
| Alert | A notification that a confirmed track is judged an unauthorised drone |
| CPI | Coherent processing interval: the radar's integration time |
| RCS | Radar cross-section, in m² or dBsm |
| Pd / Pfa | Probability of detection / of false alarm |
| JPDA | Joint probabilistic data association |
| IMM | Interacting multiple model filter |
| GOSPA | Generalised optimal sub-pattern assignment: one error combining localisation, missed and false targets [2] |
| L1 / L2 | Measurement-level / signal-level sensor fidelity |

### 1.3 Conventions
"Shall" is binding. Priorities: **M** must, **S** should, **C** could. Verification: **T** test, **A** analysis, **D** demonstration, **I** inspection.

## 2. System context

### 2.1 Boundary

```mermaid
flowchart LR
  R[Researcher] -->|scenario and experiment files| SYS
  O[Operator] <-->|air picture, alerts, acknowledgements| SYS
  E[Examiner] -->|fault injection| SYS
  PX[PX4 logs, optional] -->|trajectories| SYS
  DS[(Public datasets)] -->|real signatures, for validation| SYS
  SYS[C-UAS simulation] -->|metrics, figures, recordings| R
```

### 2.2 Reference site
A fictional site in a local East-North-Up frame: critical zone radius 500 m, warning zone 1.5 km, surveillance zone 3 km, simulated volume 6 km radius and 0–500 m above ground. The sensors sit at the centre by default. Zones are configurable polygons with altitude limits.

### 2.3 Target set

| Class | RCS model mean | Speed | Notes |
|---|---|---|---|
| Multirotor | 0.01–0.02 m² | 0–20 m/s | Can hover; reported X-band values are around −15 to −20 dBsm [3] |
| FPV racer | 0.005–0.01 m² | up to 40 m/s | Hardest timing case; RCS assumed |
| Fixed-wing | 0.01–0.05 m² | 15–30 m/s | Weaker micro-Doppler; RCS assumed |
| Bird | 0.001–0.03 m² | 0–20 m/s | Flapping and soaring, single and flock; RCS assumed, overlap with drones is intentional |
| Light aircraft | 1–10 m² | 40–70 m/s | Must not raise a drone alert; RCS assumed |

### 2.4 Known limits, by design
- Two drones closer than one beamwidth in angle (about 210 m at 3 km) and 5 m in range, at similar radial speed, are not separable by radar.
- A hovering or tangentially flying drone falls in the radar's clutter notch; other sensors must cover it.
- A drone screened by terrain or buildings is invisible to line-of-sight sensors.
- Absolute performance is not a field prediction.
- A drone that broadcasts a registered identity and its true position, inside that flight's approved volume and time, is accepted. Broadcasts are not signed, so nothing in them proves who sent them.
- A drone that misstates its position by less than the error of the track and of its own navigation cannot be caught doing so.

## 3. Architecture

### 3.1 Principles

1. **Truth is quarantined.** Only sensors and the evaluator may read ground truth.
2. **One pipeline, two modes.** Batch experiments and the live demo execute the same code. Only the clock and the output sinks differ.
3. **Contracts between modules.** Modules exchange typed, versioned messages, so a real sensor could replace a simulated one.
4. **Modular monolith.** One Python process for the pipeline. Microservices and message brokers would add failure modes and non-determinism without answering the research question.
5. **Everything is replayable.** Configuration + seed + code version determines the result.

### 3.2 Components

```mermaid
flowchart TB
  subgraph SIM[Simulation domain: may read truth]
    SC[Scenario engine] --> W[World: targets, birds, terrain, weather, RF background]
    W --> RAD[Radar L1/L2]
    W --> RF[Passive RF]
    W --> AC[Acoustic]
    W --> EO[EO/IR]
    W --> RID[Broadcast ID receiver]
  end
  subgraph DET[Detection domain: no access to truth]
    BUS[[Plots]] --> TRK[Association, IMM, existence and emission]
    TRK --> CLS[Classifier]
    TRK --> THR[Authorisation and threat]
    CLS --> THR
    RID --> THR
    THR --> AL[Alert manager]
    TRK -.cue.-> SM[Sensor manager]
  end
  subgraph EVAL[Evaluation domain]
    REC[(Event log)] --> MET[Metrics and statistics]
  end
  RAD & RF & AC & EO --> BUS
  RID --> REC
  SM -.dwell and pointing requests.-> RAD & EO
  W -->|truth| REC
  BUS & TRK & AL --> REC
  AL --> API[API and stream] --> UI[Operator console]
  TRK --> API
```

### 3.3 Runtime
A fixed-step world clock (default 50 ms) advances targets. Sensors fire on their own schedules. Plots carry a measurement time and an arrival time, so latency and out-of-order arrival are simulated explicitly. In live mode the clock is paced to wall time; in batch mode it runs as fast as possible.

Each random process (every target, sensor and noise source) draws from its own stream derived from the master seed. Switching one sensor off therefore leaves all others' noise unchanged, which makes paired comparison between configurations valid.

### 3.4 Technology and "build or reuse"

| Area | Choice | Why | Build or reuse |
|---|---|---|---|
| Simulation core | Python 3.12, NumPy, SciPy | One language from physics to machine learning | **Build** |
| Sensor models | Own implementation | Core of the academic work | **Build** |
| Tracking | Own JPDA-IMM with existence and emission states | Contains the contribution. Stone Soup 1.9.1 ships JPDA and GOSPA, but no IMM was found in its source | **Build**, with Stone Soup [4] as independent baseline |
| Classification | scikit-learn baseline, PyTorch CNN | Baseline shows whether deep learning earns its place | Reuse frameworks, build features |
| Configuration | YAML validated by Pydantic | Invalid scenarios fail before running | Reuse |
| Experiment data | JSON Lines recordings, CSV tables | Readable without special software, comparable by hash, need no server | Reuse |
| Live state | In memory, recorded to the event log | The demo needs no database | n/a |
| API | FastAPI, WebSocket | Typed, shares the message models | Reuse |
| Console | TypeScript, three.js | A real 3D map in the site's own metres. CesiumJS was planned, but it draws the real globe and its terrain comes from the internet, while the site is fictional and the demonstration offline | Build on libraries |
| Realistic flight (optional, not built) | PX4 SITL with Gazebo, logs imported offline | Real autopilot dynamics without coupling the simulator to Gazebo | Reuse |
| Cross-check (optional, not done) | MATLAB radar toolboxes | Independent confirmation where a licence exists | Reuse |
| Quality | pytest, Hypothesis, mypy, Ruff, GitHub Actions, uv lock file | Repeatable verification with exact dependency versions. A container was planned and left out: nothing outside the lock file affects a result | Reuse |

### 3.5 Message contracts

| Message | Key fields |
|---|---|
| `Plot` | sensor id, type, measurement time, arrival time, measurement vector, covariance, SNR |
| `DwellRequest` | sensor id, track id, time, state, priority |
| `SignatureReport` | sensor id, track id, measurement time, arrival time, hash of the spectrogram, class probabilities from this dwell alone |
| `Track` | id, time, state, covariance, existence, emission probability, class probabilities, contributing sensors, status |
| `Assessment` | track id, time, drone probability, authorisation, reason, claimed id, zone, time to boundary, threat score and what contributed to it |
| `Alert` | id, track id, level, score, reasons, state, timestamps |
| `SensorStatus` | sensor id, health, coverage, last report |
| `RemoteIdReport` | sensor id, measurement time, arrival time, claimed id, claimed position and velocity, measured bearing |
| `TruthState` | target id, class, state, emitting, authorised here and now. **Evaluator and simulation domain only** |

## 4. Functional requirements

### 4.1 Scenario and world

| ID | Requirement | Pri | Ver |
|---|---|---|---|
| SRS-SCN-01 | The system shall load scenarios from a validated YAML file defining site, zones, sensors, targets, weather, duration and seed. | M | T |
| SRS-SCN-02 | The system shall reject an invalid scenario before execution, naming the offending field. | M | T |
| SRS-SCN-03 | The system shall simulate waypoint, loiter, hover, evasive and terrain-following drone trajectories within class kinematic limits. | M | T |
| SRS-SCN-04 | The system shall simulate individual and flocking birds in flapping and soaring flight. | M | T |
| SRS-SCN-05 | The system shall model line-of-sight occlusion by terrain and buildings. | M | T |
| SRS-SCN-06 | The system shall model rain, fog, wind, ambient noise and illumination, and apply each to the sensors it affects. | M | T |
| SRS-SCN-07 | The system shall allow each drone to be transmitting, radio-silent, or to change state during flight. | M | T |
| SRS-SCN-09 | The system shall simulate broadcast identity reports that are correct, absent or falsified, as set per drone. | M | T |
| SRS-SCN-08 | The system should import trajectories from PX4 flight logs. | S | T |

### 4.2 Sensors

| ID | Requirement | Pri | Ver |
|---|---|---|---|
| SRS-SEN-01 | The radar model shall generate range, azimuth, elevation and radial-velocity plots with Pd derived from the radar equation and Swerling fluctuation. | M | T, A |
| SRS-SEN-02 | The radar model shall generate noise false alarms and clutter, and suppress returns inside a configurable Doppler notch. | M | T |
| SRS-SEN-03 | The radar model shall enforce a time budget shared by search dwells and longer micro-Doppler track dwells. | M | T |
| SRS-SEN-04 | The RF model shall generate bearing plots from emitting targets using path loss, occlusion, receiver noise and background emitters, and none from silent targets. | M | T |
| SRS-SEN-05 | The acoustic model shall generate bearing and elevation plots using spreading, atmospheric absorption, array gain and ambient noise, including sound propagation delay. | M | T |
| SRS-SEN-06 | The EO/IR model shall generate angular plots only within its current field of view, with Pd a function of pixels on target, visibility and illumination, and shall model slew time. | M | T |
| SRS-SEN-07 | A signal-level (L2) radar model shall synthesise I/Q including rotor and wingbeat micro-Doppler. L1 and L2 Pd shall differ by no more than 0.05 at each of at least five SNR points in the noise-limited case. | M | T, A |
| SRS-SEN-08 | Every sensor shall support injected failure, degradation, bias and added latency at run time. | M | T |

### 4.3 Tracking and fusion

| ID | Requirement | Pri | Ver |
|---|---|---|---|
| SRS-TRK-01 | The system shall initiate, confirm, maintain and delete tracks for multiple simultaneous targets. | M | T |
| SRS-TRK-02 | The system shall associate plots with tracks using JPDA, with nearest-neighbour association available as a baseline. | M | T |
| SRS-TRK-03 | The system shall estimate motion with an IMM filter covering at least near-constant velocity, manoeuvre and hover. | M | T |
| SRS-TRK-04 | The system shall fuse asynchronous plots of differing dimension, including bearing-only plots, in measurement-time order within a configurable buffer. | M | T |
| SRS-TRK-05 | The system shall maintain an existence probability per track using sensor-, range- and geometry-dependent Pd. | M | T |
| SRS-TRK-06 | The system shall maintain an emission probability per track and use it to weight missed RF detections. This shall be switchable. | M | T |
| SRS-TRK-07 | The system shall continue operating when any one sensor fails, and shall report reduced coverage. | M | T, D |
| SRS-TRK-08 | The system shall cue the camera and micro-Doppler dwells to tracks by classification uncertainty and time to boundary. | M | T |

### 4.4 Classification

| ID | Requirement | Pri | Ver |
|---|---|---|---|
| SRS-CLS-01 | The system shall output calibrated probabilities over {drone, bird, aircraft, unknown} for each confirmed track. | M | T |
| SRS-CLS-02 | The system shall update class probabilities over time as evidence accumulates. | M | T |
| SRS-CLS-03 | The system shall provide a kinematics-only baseline classifier. | M | T |
| SRS-CLS-04 | Training, validation and test sets shall be split by scenario seed and target instance, never by individual sample. | M | I, T |
| SRS-CLS-05 | A micro-Doppler classifier trained on synthetic data should be evaluated on the public 77 GHz drone and bird dataset [5], using synthetic data generated for that radar's parameters. | S | A |

### 4.5 Authorisation, threat and alerts

| ID | Requirement | Pri | Ver |
|---|---|---|---|
| SRS-THR-01 | The system shall match tracks to an authorised-flight registry by claimed identity, position, time window and approved volume. | M | T |
| SRS-THR-02 | The system shall treat a broadcast identity as unverified when its claimed position is statistically inconsistent with the track. | M | T |
| SRS-THR-03 | The system shall assign each track *authorised*, *unauthorised* or *undetermined* using the decision table in 4.6. | M | T |
| SRS-THR-04 | The system shall compute a threat score from class, authorisation, zone, time to boundary and heading, and expose each factor's contribution. | M | T |
| SRS-THR-05 | The system shall raise, update, acknowledge and close alerts, with hysteresis to prevent repeated alerts from one track. | M | T |
| SRS-THR-06 | The system shall not recommend, initiate or simulate countermeasures. | M | I |

### 4.6 Authorisation decision table

Rows are evaluated in order; the first match applies.

| # | Drone probability | Broadcast ID | Registry match | Inside approved volume and time | Result |
|---|---|---|---|---|---|
| 1 | Below threshold | any | any | any | No drone alert; keep tracking |
| 2 | Above | Inconsistent with track | any | any | Unauthorised, reason: identity mismatch |
| 3 | Above | Consistent | Yes | Yes | Authorised |
| 4 | Above | Consistent | Yes | No | Unauthorised, reason: outside approval |
| 5 | Above | Consistent | No | n/a | Unauthorised, reason: not registered |
| 6 | Above | None | n/a | Track lies in an active approved volume | Undetermined, operator check |
| 7 | Above | None | n/a | Otherwise | Unauthorised, reason: unidentified |

"Above" means that confidence in the track being a drone has built up as described in A.9. Before row 7 applies, a new track is given 5 s† to be heard identifying itself, and is undetermined meanwhile.

### 4.7 Console, recording and experiments

| ID | Requirement | Pri | Ver |
|---|---|---|---|
| SRS-UI-01 | The console shall show tracks, uncertainty, zones, sensor coverage and sensor health on a 3D map. | M | D |
| SRS-UI-02 | The console shall list alerts by threat, each with its reasons. | M | D |
| SRS-UI-03 | The console shall allow live sensor failure, weather change and emission-aware fusion switching. | M | D |
| SRS-UI-04 | Ground truth shall be hidden by default and visibly labelled when shown. | M | D |
| SRS-REC-01 | The system shall record all messages, configuration, seed and code version for each run, and replay a run from the record. | M | T |
| SRS-EXP-01 | The system shall run parameter sweeps and Monte Carlo batches in parallel from one experiment file. | M | T |
| SRS-EXP-02 | The system shall use identical seeds across compared configurations and report paired differences. | M | T |
| SRS-EXP-03 | The system shall generate every reported figure and table from recorded data by script. | M | I |
| SRS-EXP-04 | The system could export tracks and detections as SAPIENT (BSI Flex 335 v2) messages [6]. | C | T |

## 5. Performance requirements

"Reference conditions" means clear weather, one target, all sensors working, reference site.

| ID | Requirement | Pri | Ver |
|---|---|---|---|
| SRS-PRF-01 | For a 0.01 m² drone inbound at 20 m/s under reference conditions, a confirmed track shall exist at or beyond 3.0 km in at least 90% of runs. | M | T |
| SRS-PRF-02 | As above at 40 m/s, at or beyond 2.7 km. | M | T |
| SRS-PRF-03 | Unauthorised-drone alerts with no drone present shall not exceed 1 per simulated hour in the bird-dense scenario, judged on the upper 95% confidence bound. | M | T |
| SRS-PRF-04 | Horizontal position RMSE of confirmed tracks at 1–2 km shall not exceed 15 m under reference conditions. | M | T |
| SRS-PRF-05 | Drone-versus-bird balanced accuracy on held-out simulated tracks shall be at least 0.90 after 10 s of confirmed track. | M | T |
| SRS-PRF-06 | An alert shall be raised within 10 s (simulated) of confirmation for an unauthorised drone in at least 90% of runs. | M | T |
| SRS-PRF-07 | Time-averaged normalised estimation error squared shall lie within its 95% chi-square bounds when filter and simulator models match. | M | T |

**Basis.** The feasibility budget predicts confirmation beyond 3.41 km (20 m/s) and 3.09 km (40 m/s) in 90% of runs. The requirements sit about 12% lower to allow for clutter and scheduling losses that the budget omits. The budget uses simple 4-of-5 confirmation as a stand-in for existence-based confirmation. PRF-04 follows from an assumed 0.3° azimuth error, which is about 10 m at 2 km. PRF-03, 05 and 06 are engineering targets with no analytic basis yet.

## 6. Quality requirements

| ID | Requirement | Pri | Ver |
|---|---|---|---|
| SRS-NFR-01 | Identical configuration, seed, code version and locked dependencies on the same CPU architecture shall produce an identical event-log hash. | M | T |
| SRS-NFR-02 | The detection domain shall not import or receive ground-truth types, enforced by an automated architecture test. | M | T |
| SRS-NFR-03 | L1 batch simulation of the reference scenario shall run at least 10 times faster than real time per core. | M | T |
| SRS-NFR-04 | Live mode shall sustain 20 simultaneous targets in real time on the demonstration computer. | M | T |
| SRS-NFR-05 | 95th-percentile delay from plot arrival to console update shall not exceed 500 ms in live mode. | M | T |
| SRS-NFR-06 | The demonstration shall run without internet access. | M | D |
| SRS-NFR-07 | Sensor, tracking and decision modules shall have at least 85% branch coverage and pass strict type checking. | S | T |
| SRS-NFR-08 | A new sensor type shall be addable without changing the tracker's association or existence code. | S | I |
| SRS-NFR-09 | A clean checkout shall reproduce a small reference experiment with one documented command. | M | D |
| SRS-NFR-10 | The API shall bind to the local machine by default and validate all input. | M | T |
| SRS-NFR-11 | Alert severity shall be conveyed by text or shape as well as colour. | S | I |

**Why 10 times real time.** 385 runs of 180 s take 1.9 core-hours at that speed. Eight scenarios by six configurations then need about 92 core-hours, or roughly 12 hours on eight cores: one overnight batch.

## 7. Verification and experiments

### 7.1 Levels

| Level | Example |
|---|---|
| Unit and property | Radar SNR falls 12 dB per doubling of range; association probabilities sum to one |
| Model validation | Simulated Pd against the Swerling 1 closed form |
| Independent comparison | Own tracker against Stone Soup on a common dataset |
| System | Scenario suite against section 5 |
| Statistical | Experiments E1–E7 |

### 7.2 Experiments

| ID | Question | Compared | Primary metric |
|---|---|---|---|
| E1 | Are the sensor models right? | Simulation, theory, L1 and L2 | Pd error |
| E2 | Does fusion help? (H1) | Each sensor alone, leave-one-out, all four | Mean GOSPA |
| E3 | Does emission-awareness help? (H2) | On and off, over silent-drone proportion | Track continuity on silent drones; false-track rate as guard |
| E4 | Does micro-Doppler help? (H3) | Kinematics only, micro-Doppler only, both | False alerts per hour at fixed detection rate |
| E5 | How does it degrade? | Sensor failures, weather, target count | GOSPA and warning time |
| E6 | Does it survive wrong assumptions? | Mismatched noise, RCS, clutter and motion | Change from matched case |
| E7 | Do the classifiers transfer to real data? | Synthetic-trained, real-trained | Balanced accuracy |

### 7.3 Statistical rules
- **Sample size.** 385 runs give ±0.03 at 95% confidence around a proportion of 0.90.
- **GOSPA** uses order 2 and a 100 m cutoff on 3D position, over confirmed tracks sampled every second. An estimate over 100 m from every target counts as one false track and one miss.
- **Proportions** use Wilson intervals; paired binary outcomes use McNemar's test.
- **GOSPA differences** use paired bootstrap intervals over seeds.
- **Alert rates** use exact Poisson intervals. With no alert at all, 3.7 simulated hours support "below 1 per hour" at the upper end of a 95% interval (3.0 hours if only the upper limit is of interest). 20 hours are used; 100 were planned, but the interval was already well below the limit.
- **H1–H3 are the primary tests**, with Holm correction. All other comparisons are labelled exploratory.
- **Tuning seeds and evaluation seeds are disjoint.** Evaluation seeds are used once the configuration is frozen.
- Intervals cover sampling variation only, not error in the models themselves.

### 7.4 Scenario suite

| ID | Scenario | Stresses |
|---|---|---|
| S1 | Single inbound multirotor | Baseline range |
| S2 | Fast FPV, low altitude | Reaction time, occlusion |
| S3 | Radio-silent waypoint drone | RF blindness |
| S4 | Drone that stops and hovers | Radar Doppler notch |
| S5 | Birds only, dense | False alerts |
| S6 | Drone flying through a flock | Association and classification |
| S7 | Five-drone coordinated approach | Multi-target resolution |
| S8 | Authorised flight, then deviation, plus false identity | Authorisation logic |

## 8. Traceability

| Hypothesis | Features | Requirements | Experiments | Scenarios |
|---|---|---|---|---|
| H1 | F2, F3, F4 | SEN-01 to 06, TRK-01 to 05 | E2, E5 | all |
| H2 | F4 | SCN-07, SEN-04, TRK-05, TRK-06 | E3 | S3, S5, S7 |
| H3 | F2, F5 | SEN-03, SEN-07, CLS-01 to 05 | E4, E7 | S5, S6 |

During the build each test names the requirement it verifies, and CI generates the requirement-to-test matrix from those names.

## Appendix A. Models

Values marked † are assumptions about generic sensors, collected here so they can be challenged and varied.

**A.1 Radar**

$$\mathrm{SNR}=\frac{P_{avg}\,G^2\lambda^2\sigma\,T_{CPI}}{(4\pi)^3R^4\,kT_0\,F\,L},\qquad P_d=P_{fa}^{\,1/(1+\mathrm{SNR})}\ \text{(Swerling 1)}$$

| Parameter† | Value | | Derived | Value |
|---|---|---|---|---|
| Frequency | 9.4 GHz | | Range resolution | 5.0 m |
| Average power | 10 W | | Velocity resolution | 1.6 m/s |
| Antenna gain | 28.5 dB | | Unambiguous velocity | ±80 m/s |
| Bandwidth | 30 MHz | | Unambiguous range | 15 km |
| Pulse rate, CPI | 10 kHz, 10 ms | | Search load per panel | 0.69 s per 1 s scan |
| Beam, per panel | 4° × 10° | | Time left for track dwells | 0.31 s: three 100 ms dwells |
| Noise figure, losses | 5 dB, 8 dB | | Noise false plots per scan | about 28 |
| Pfa | 10⁻⁶ | | Pd, 0.01 m² at 3 km | 0.71 per scan |

Four fixed panels cover 360°. Only three micro-Doppler dwells per panel per second are available, so *which* track to examine is a genuine scheduling problem (SRS-TRK-08). Rotor-tip returns can exceed ±80 m/s and will alias; the model retains this effect.

Further modelling choices, all assumed†:

- **Doppler notch:** echoes with radial speed below 2 m/s are removed with the ground clutter.
- **Residual clutter:** 20 fixed vegetation sites within 2 km, with speeds spread by 1 m/s. About 4.6% of their returns exceed the notch and appear as plots.
- **Accuracy:** thermal error is resolution divided by $\sqrt{2\,\mathrm{SNR}}$ and a slope factor (1.6 for angle, 1.8 for range and velocity), combined with a fixed floor of 2 m, 0.3° azimuth, 0.5° elevation and 0.5 m/s.
- **Not modelled:** multipath, the time offset between beams within one scan, and any detection of a hovering drone by its rotors alone.

**Flight.** Drones fly at constant speed along straight lines between waypoints, and may also circle, swing from side to side, or follow the ground at a fixed clearance, climbing 60 m† early. No manoeuvre may need more than 15 m/s²†. Corners at waypoints are instantaneous.

**A.2 Micro-Doppler (L2).** The body is a fluctuating point scatterer. Each blade is a rotating line of scatterers whose phase follows its range to the radar; summing rotors with independent speeds and phases gives blade flashes. Wings use a jointed flapping model. Blade-flash spacing is checked against $f = N_b f_{rot}$.

**A.3 Passive RF.** $P_r = P_t + G_t + G_r - L_{fs} - L_{obs}$, with 20 dBm† transmitted EIRP, 6 dBi† receive gain, 10 MHz bandwidth, 6 dB† noise figure. Bearing error widens as SNR falls. Two or more receivers permit triangulation.

Received power varies by 4 dB† (standard deviation), and a transmission is recognised above 6 dB† SNR, so $P_D=\Phi((\mathrm{SNR}-6)/4)$. An obstruction costs 20 dB†. Three background transmitters† at fixed bearings are each mistaken for a drone in 2%† of reports. Rain is ignored at 2.4 GHz.

**A.4 Acoustic.** Received level $= L_1 - 20\log_{10}R - \alpha R$, with $L_1$ = 75 dB† at 1 m, 12 dB gain from 16 microphones, 12 dB† harmonic integration gain. At 200 m, sound arrives about 0.6 s late, by which time a 20 m/s target has moved about 12 m; the tracker must account for it.

The same detection rule applies with 3 dB† variation. Ambient noise is 45 dB† by default, wind above 3 m/s adds 1.5 dB† per m/s, and an obstruction costs 15 dB†. The sound direction is that of the drone when the sound left it.

**A.5 EO/IR.** Pixels on target $= d/(R\cdot\mathrm{IFOV})$. Pd is a logistic function of pixel count, contrast and visibility, fitted from public imagery where possible [7]. IR has a third of the EO pixel count but works at night.

The implemented curve is $P_D = x^4/(1+x^4)$ with $x$ = pixels × remaining contrast / 8†. Contrast falls as $e^{-3.912R/V}$ for visibility $V$ (Koschmieder), a third as fast in IR†, and with rain. The two channels are treated as independent and share a 2°† field of view and a 60°/s† mount.

**Weather on radar.** Rain attenuation follows ITU-R P.838-3 (horizontal polarisation): 0.59 dB/km each way at 25 mm/h. Rain backscatter is not modelled. Wind speeds up vegetation clutter by 0.05 m/s† per m/s.

**Terrain and buildings.** Hills are smooth bell shapes and buildings are boxes on level ground. Either blocks radar and camera completely and weakens RF and sound. Diffraction and reflections are not modelled.

**Birds.** Each flock circles a point. Every bird has a fixed place in the group and its own slow wander of up to 1.6 m/s. Birds do not react to drones.

**A.6 Emission-aware existence.** Each track carries existence probability $r$ and, given existence, emission probability $e$. With no RF detection, and RF detection probability $P_D$ for an emitting target, ignoring gated clutter:

$$r' = \frac{r\,(1-eP_D)}{1-r\,e\,P_D},\qquad e' = \frac{e\,(1-P_D)}{1-eP_D}$$

Conventional fusion is the special case $e=1$. The state "exists but cannot be detected" is described by Musicki and Evans [11] for a target as a whole; here it belongs to the RF receiver alone. Gaglione et al. ([source 12](08-literature-sources.md)) use a similar state for ships that send no reports. As silence persists, $e$ falls towards zero and further silence stops reducing $r$. An RF detection raises both. A two-state Markov model lets a drone start or stop transmitting. The risk to test is that false tracks also survive longer, hence the guard metric in E3.

Implementation choices, all assumed†: emission starts at 0.5 for a new track; drones start and stop transmitting on average once in 300 s. When RF does detect the track, $e$ becomes 1.

**A.7 Tracking.**

- **Motion (IMM).** Three models run together: steady (acceleration noise 0.3 m²/s³†), manoeuvre (40†, a tenth of that vertically) and hover, in which velocity decays with a 1 s† time constant.
- **Association (JPDA).** Pairing probabilities are found by belief propagation [10], not full enumeration, which would be impractical inside a flock. On random three-track, four-plot cases the mean worst error against enumeration is below 0.03, and the largest below 0.2.
- **Existence.** A miss is weighed separately for each motion model, using $P_D$ for that sensor, range and geometry. Radar $P_D$ includes the chance that the radial speed is inside the Doppler notch, so misses favour the hover model over disappearance. $P_D$ is capped at 0.95†.
- **Terrain.** The tracker is given the site's terrain and buildings, as a site survey would provide, and expects little from a sensor whose view of a track is blocked. It is not told the weather or target type: it always assumes a 0.01 m² multirotor in clear air.
- **Starting and stopping.** Only radar can start a track. Confirmation needs detections in 4 of 5 scans and existence of at least 0.9†. A track is shown while existence is at least 0.5† and position uncertainty is within 100 m†, and forgotten below 0.05†, or after 15 s† without any detection.
- **Succession.** A drone that turns sharply can escape its track and start a new one. The old track would then live on as a hovering drone, which radar cannot see, fed by the radio bearing of the drone that left it. A track about to be confirmed therefore takes over the number and emission of an older one that is held only by radio, if the radar lost the older one within 15 s† and never saw both in one scan, the drone could have covered the gap at 30 m/s†, and both lie within 5°† as seen by the RF receiver.
- **Order.** Reports wait 0.2 s† so that late ones can be used in the order measured. Later ones are counted and ignored.
- **Known weakness.** JPDA pulls the estimates of closely spaced targets towards each other, which matters most inside flocks.

**A.8 Classification.** Values marked † are assumed.

- **Long dwells.** Once a second each radar panel gives its three spare 100 ms dwells to the tracks with the highest priority. Priority is how uncertain the class is, times urgency (time to the boundary), times the time since the last dwell, up to 10 s†. Everything in the beam within 10 m† of the aimed range contributes, so birds in a flock contaminate each other's signatures.
- **Signature.** The dwell becomes a 128 × 28 spectrogram: power in dB above noise against velocity and time, centred on the track's own velocity. Echoes inside the Doppler notch are removed, so a hovering drone shows only its rotors.
- **Signature model.** A network of three convolution layers (12, 24 and 32 channels) followed by the mean and peak of each channel. The baseline is a random forest on eleven hand-made features, such as spread, line spacing and flashing.
- **Motion model.** A random forest on ten features of the last 20 s of track: speed, climb, turning, straightness and uncertainty. Range, bearing, height and radar cross-section are **left out on purpose**, because in a simulation they would mostly reveal how the traffic was laid out.
- **Combination.** With classes $c$, motion opinion $p_m$, and dwell opinions $p_k$, each relative to an even guess:

$$\log P(c) = \log \pi_c + a \log\frac{p_m(c)}{1/3} + \frac{b}{1 + r(n-1)} \sum_{k=1}^{n} \log\frac{p_k(c)}{1/3} + \text{const}$$

  Older dwells fade by 0.98† per new dwell. $r$ says how much repeated dwells repeat each other: with $r = 0$ they count as independent and with $r = 1$ only their average counts. $a$, $b$ and $r$ are fitted on validation runs, separately for each choice of evidence.
- **Prior.** 0.3† for each class and 0.1† for *unknown*, for which the evidence says nothing either way. A track with no evidence yet is entirely unknown.
- **Training traffic.** Drones and birds use the same path shapes, heights and starting places, and their speeds and sizes overlap. Every individual has its own rotors or wings. Training, validation and test use separate seeds, so no object appears in two sets (SRS-CLS-04).
- **Running.** Models are stored as plain arrays and run with NumPy. Training alone needs PyTorch and scikit-learn.

**A.9 Authorisation and alerts.** Values marked † are assumed. The confidence threshold was chosen on tuning runs.

- **Radio evidence.** Birds do not transmit, so a control link heard from a track's direction supports "drone". For each track, everything heard within three standard deviations of its bearing is weighed under three explanations: the track transmits, a fixed transmitter lies that way (mistaken for a drone in 2%† of reports), or nothing is there (0.05%† false reports). Older reports fade by 0.98† each. Half† of drones are assumed silent, so silence lowers the odds of a drone by at most a factor of two. Another tracked drone in the same direction also explains the signal. Nothing here is trained; it adds to the evidence in A.8.
- **Broadcast identity.** A receiver at the site centre hears messages once a second, with an identity, a position and a measured direction. Navigation error is constant within a flight.
- **Identity check.** Each message is one vote. It supports a track if the claimed position fits within the track's uncertainty plus 10 m† horizontally and 15 m† vertically (99.9% gate) and the direction fits. It counts against a track in that direction if the position does not. Three of the last five votes within 10 s† decide.
- **Confidence.** Each second in which the drone probability $p$ is at least 0.6† adds $\ln(p/(1-p))$, with $p$ capped at 0.99. The track counts as a drone once the sum reaches 16, which takes 4 s at 99% and 8 s at 90%. A second below 0.6 starts the sum again, and falling below 0.3† withdraws the judgement.
- **Threat score.** Drone probability × authorisation factor (1, 0.6† or 0.1†) × the sum of 0.4† for being there, 0.3† for the zone it is in, 0.2† for a short time to the critical boundary (falling to 37% at 60 s†) and 0.1† for heading towards it. Each part is reported. These weights are a judgement, not a measurement.
- **Alerts.** Raised after two successive unauthorised findings, closed 5 s† after the last one or 10 s† after the track is lost. Medium starts at 0.45† and high at 0.70†, and the score must fall 0.05† below a level to leave it. An undetermined track is shown for the operator to check but raises no alert. A track has at most one alert, which reopens instead of being raised again.

## Appendix B. References

1. CEN-CENELEC, [CWA 18150:2024, *Unmanned aircraft systems – Counter UAS – Testing methodology*](https://www.cencenelec.eu/media/CEN-CENELEC/CWAs/ICT/cwa-18150.pdf).
2. A. S. Rahmathullah, Á. F. García-Fernández, L. Svensson, "Generalized optimal sub-pattern assignment metric," FUSION 2017, pp. 1–8. [arXiv:1601.05585](https://arxiv.org/abs/1601.05585).
3. X-band drone RCS review, [NSF public access repository 10379104](https://par.nsf.gov/servlets/purl/10379104). *Complete the citation from the document.*
4. Dstl, [Stone Soup](https://github.com/dstl/Stone-Soup), MIT licence.
5. Radar measurements of drones, birds and humans at 77 GHz, [doi:10.5281/zenodo.5896641](https://researchdata.se/en/catalogue/dataset/doi-10-5281-zenodo-5896641); used in A. Karlsson, M. Jansson, M. Hämäläinen, "Model-Aided Drone Classification Using Convolutional Neural Networks," IEEE Radar Conference 2022. [doi:10.1109/RadarConf2248738.2022.9764194](https://doi.org/10.1109/RadarConf2248738.2022.9764194).
6. BSI Flex 335 v2.0, [SAPIENT interface control document](https://www.gov.uk/guidance/sapient-autonomous-sensor-system).
7. F. Svanström, F. Alonso-Fernandez, C. Englund, "A dataset for multi-sensor drone detection," *Data in Brief* 39, 107521, 2021. [arXiv:2111.01888](https://arxiv.org/abs/2111.01888). Maximum recorded range is 200 m, so it cannot validate long-range EO/IR performance.
8. D. White, M. Jahangir, C. J. Baker, M. Antoniou, "Urban Bird-Drone Classification with Synthetic Micro-Doppler Spectrograms," *IEEE Transactions on Radar Systems* 2, pp. 167–179, 2024. [doi:10.1109/TRS.2023.3326317](https://doi.org/10.1109/TRS.2023.3326317).
9. M. F. Al-Sa'd et al., "RF-based drone detection and identification using deep learning approaches," *Future Generation Computer Systems* 100, pp. 86–97, 2019. Companion dataset: [DroneRF](https://data.mendeley.com/datasets/f4c2b4n755/1). Candidate for RF signature validation.
10. J. L. Williams, R. A. Lau, "Approximate evaluation of marginal association probabilities with belief propagation," *IEEE Transactions on Aerospace and Electronic Systems* 50(4), pp. 2942–2959, 2014. [arXiv:1209.6299](https://arxiv.org/abs/1209.6299).
11. D. Musicki, R. Evans, "Joint integrated probabilistic data association: JIPDA," *IEEE Transactions on Aerospace and Electronic Systems* 40(3), pp. 1093–1099, 2004. [IEEE Xplore 1337482](https://ieeexplore.ieee.org/document/1337482/).

Read each source in full before citing it in the thesis. More sources, and how far each has been checked, are in [Literature sources](08-literature-sources.md).
