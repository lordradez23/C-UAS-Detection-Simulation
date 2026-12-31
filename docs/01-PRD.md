# Product Requirements Document

**Project:** Design and Simulation of an Unauthorized UAV/Drone Detection System for Restricted Airspace Environments
**Version:** 1.0
**Companions:** [SRS](02-SRS.md) · [Build plan](03-build-plan.md)

## 1. Summary

Small drones are hard to detect because every sensor has a blind spot that matters. Radar confuses them with birds and loses them when they hover. RF receivers cannot hear a drone flying a pre-programmed route. Microphones reach a few hundred metres. Cameras must be told where to look.

This project builds a simulated restricted site, flies drones and birds through it, models what each sensor would report, and fuses those reports into one air picture that flags unauthorised drones. Because everything is simulated, the true position of every object is known, so performance can be measured rather than asserted.

The deliverable is two things sharing one codebase:

1. **An experiment platform** that runs thousands of seeded scenarios and reports performance with confidence intervals.
2. **An operator console** that shows a scenario live on a 3D map, for the demonstration.

## 2. Problem

A drone at 20 m/s covers the 2.5 km between a 3 km detection ring and a 500 m protected boundary in 125 seconds. At 40 m/s it takes 63 seconds. In that time the system has to detect it, be confident it is not a bird, establish that it is not an authorised flight, and tell a person.

The first-order budget in [`feasibility.py`](analysis/feasibility.py) shows where the difficulty lies:

| Finding from the budget | Consequence for the design |
|---|---|
| Generic X-band radar confirms a 0.01 m² drone at 20 m/s beyond 3.4 km in 90% of runs | A 3 km requirement is achievable with some margin |
| Thermal noise yields about 2 × 10⁻⁵ false tracks per hour under 4-of-5 confirmation | Noise is not the false-alarm problem. **Birds and clutter are**, so classification decides whether the system is usable |
| Passive RF has 14 dB SNR at 3 km in free space but −6 dB behind a 20 dB obstruction | RF is powerful but conditional: it depends on line of sight and on the drone transmitting |
| Acoustic range is about 220 m at 45 dB ambient, 80 m at 55 dB | Acoustic is a close-in gap filler, never the primary sensor |
| A 0.35 m drone spans 19 pixels at 1 km on a 2° camera, 6 at 3 km | EO/IR confirms targets cued by other sensors; it cannot search |

These are design estimates from assumed generic sensor parameters. They are not results.

## 3. Research question and contribution

> How much does multi-sensor fusion improve detection of unauthorised drones over the best single sensor, and does it still hold when drones are radio-silent, hovering, or hidden among birds?

| ID | Hypothesis | Tested by |
|---|---|---|
| H1 | Fusing all four modalities gives a lower mean GOSPA error than the best single sensor across the scenario set | Experiment E2 |
| H2 | Modelling whether a target is *transmitting* prevents fusion from wrongly dropping radio-silent drones, compared with fusion that treats RF silence as evidence of absence | E3 |
| H3 | Track-level classification using motion and micro-Doppler reduces bird-caused false alerts versus motion alone, without breaching the detection-range requirement | E4 |

**Proposed contribution: emission-aware fusion (H2).** Conventional track maintenance lowers confidence whenever a sensor that should see a target does not. For passive RF that logic is wrong: silence may mean "no drone" or "autonomous drone", and the second is arguably the more dangerous. The tracker estimates the probability that each target is transmitting and discounts missed RF detections accordingly.

This is a hypothesis, and may fail; a well-measured negative result is still a valid outcome.

**How new is it?** The mathematics is not new. Musicki and Evans (2004, reference 11 of the SRS) already let a target exist without being detectable, as a third state of a Markov chain. Gaglione et al. (2022, [source 12](08-literature-sources.md)) model ships that send no reports about themselves but are still tracked by radar, which is closer still. What this project adds is to apply that state to one sensor only, the RF receiver, so that silence says nothing against a drone the radar still sees; to report it to the operator as "transmitting or not"; and to measure whether it helps. A first search found no published test of this for drones. That search covered titles and abstracts, not every paper in full, so the thesis should claim an application and an evaluation, not a new method.

## 4. Users

| User | Needs |
|---|---|
| **Site security operator** (simulated role) | See threats immediately, ranked, with reasons; not be flooded by false alerts |
| **Researcher** (you) | Define scenarios as files, run batches, compare configurations, reproduce any run |
| **Examiner / supervisor** | See it work live, inject a surprise, trace any claim to a test and any number to data |

### Key user stories

- As an operator, I see a new unauthorised drone on the map with its class, confidence, time to boundary and *why* it was flagged.
- As an operator, an authorised survey drone does not raise an alert, but one that departs from its approved area does.
- As a researcher, I rerun experiment E3 with one command and obtain identical numbers.
- As an examiner, I switch the radar off mid-demonstration and watch the system degrade instead of fail.

## 5. Scope

**In scope**

- Simulated environment: terrain, buildings, weather, background RF, birds
- Targets: multirotor, fixed-wing and FPV drones; birds and light aircraft as confusers
- Sensor models: X-band radar, passive RF, acoustic array, EO/IR camera
- Detection, multi-target tracking, fusion, classification, authorisation check, threat ranking, alerts
- Monte Carlo evaluation, operator console, replay

**Out of scope**

| Excluded | Reason |
|---|---|
| Jamming, spoofing, interception, any effector | Legally restricted in most jurisdictions and unnecessary to the research question |
| Physical hardware | Simulation route chosen |
| Decoding real drone control links | Legal exposure; only simulated broadcast identification is used |
| Claims about any commercial product or real site | Parameters are generic and assumed |
| Operational use | Unvalidated against field data; it is a research simulator |

## 6. Features

| ID | Feature | Priority |
|---|---|---|
| F1 | Scenario engine: seeded, file-defined, with trajectories, birds, weather | Must |
| F2 | Radar model at two fidelity levels, cross-validated | Must |
| F3 | Passive RF, acoustic and EO/IR models | Must |
| F4 | Multi-target tracker with emission-aware fusion | Must |
| F5 | Drone / bird / other classification | Must |
| F6 | Authorisation check, threat scoring and explained alerts | Must |
| F7 | Monte Carlo experiment runner and statistical reports | Must |
| F8 | Operator console: 3D map, alerts, sensor health, live fault injection | Must |
| F9 | Recording and replay | Must |
| F10 | Validation of classifiers on public real-world data | Should |
| F11 | PX4 autopilot flight logs as realistic trajectories | Should |
| F12 | SAPIENT-aligned message export | Could |
| F13 | Sensor-placement optimisation | Could |

## 7. Success measures

The [SRS](02-SRS.md) holds the binding definitions. Headline targets:

| Measure | Target |
|---|---|
| Confirmed-track range, 0.01 m² drone inbound at 20 m/s | ≥ 3.0 km in ≥ 90% of runs |
| Same, at 40 m/s | ≥ 2.7 km in ≥ 90% of runs |
| False unauthorised-drone alerts, bird-dense scenario | ≤ 1 per simulated hour |
| Horizontal tracking RMSE at 1–2 km | ≤ 15 m |
| Drone-versus-bird balanced accuracy, held-out simulated tracks | ≥ 0.90 |
| Every headline result | Reported with a 95% confidence interval |
| Every Must requirement | Has a passing, traceable verification |

Missing a target is reportable, not fatal. Changing a target after seeing results is not acceptable; revisions are recorded with a date and reason.

## 8. The main weakness, and the answer to it

**"You tested your algorithm on data your own simulator made up."** This is the strongest objection an examiner can raise. If the tracker assumes exactly the noise the simulator generates, good results prove very little. The design answers it in four ways:

1. **Separation.** The detection pipeline never sees ground truth, enforced by an automated test.
2. **Deliberate mismatch.** Experiment E6 runs the tracker with wrong assumptions about noise, radar cross-section and motion, and reports how performance falls.
3. **Independent checks.** Sensor models are compared with closed-form theory, and the tracker with the independent open-source Stone Soup framework.
4. **Real data.** Classifiers trained on synthetic signatures are tested on public measurements. Published work found this feasible: a network trained on synthetic micro-Doppler reached 86.6% on real data against 89.7% when trained on real data ([White et al., 2024](https://research.birmingham.ac.uk/en/publications/urban-bird-drone-classification-with-synthetic-micro-doppler-spec)).

What remains true, and must be said in the thesis: absolute numbers are not predictions of field performance. **Comparisons between configurations are the credible result.**

## 9. Risks

| Risk | Likelihood | Response |
|---|---|---|
| Scope exceeds available time | High | Vertical slice first; fixed cut order in the build plan |
| Simulator-to-reality gap | Certain | Section 8 |
| Fusion shows no benefit in some scenarios | Medium | Report it; explain by scenario |
| Emission-aware idea already published | Happened in part | Section 3: the thesis claims an application and an evaluation |
| Console consumes the time meant for the research | Medium | Console built only after experiments run |
| Live demo fails | Medium | Offline operation, pre-recorded replay, video backup |
| Cannot explain the code under questioning | Medium | Each phase ends with the explanation check in the build plan |

## 10. Decisions taken

| Question | Decision |
|---|---|
| Is there any field data? | No. The result is a comparison between configurations, supported by one public set of real radar measurements for the classifiers |
| Is MATLAB needed? | No. Closed-form theory and the open-source Stone Soup framework are the independent checks |
| Which country's airspace rules apply? | None. The site is fictional, with its zones and approved flights defined in the scenario files |
