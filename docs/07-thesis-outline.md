# Thesis outline

Seven chapters, each mapped to evidence already in this repository. Adapt the names and order to your institution's template. Lengths are shares of the main text, because the word limit is not known here.

**The argument in one paragraph.** Every sensor that can find a small drone has a blind spot. Combining four of them tracks drones better than radar alone, mostly when a drone hovers or when several arrive together. The usual way of combining them has a fault: it treats radio silence as a sign that nothing is there, and so loses silent drones. Correcting that keeps them tracked. Rotor signatures did not reduce false alerts, and the system still identifies distant silent drones late.

Every chapter should serve that paragraph. If a section does not, move it to an appendix.

## Front matter

| Part | Contents |
|---|---|
| Title | *Design and Simulation of an Unauthorized UAV/Drone Detection System for Restricted Airspace Environments* |
| Declaration | Your institution's wording, including what it requires about assistance and tools |
| Abstract | Write it last. One or two sentences each: the problem, the gap, what was built, how it was tested, the three hypothesis results **with numbers**, the main limit |
| Terms | Start from [SRS](02-SRS.md) section 1.2 |

## 1. Introduction (about 8%)

| Section | Say | Source |
|---|---|---|
| 1.1 Problem | A drone at 20 m/s covers the last 2.5 km in 125 s. In that time it must be found, told from a bird, checked and reported | [PRD](01-PRD.md) 2 |
| 1.2 Why it is hard | One blind spot per sensor | PRD 1 |
| 1.3 Question and hypotheses | H1, H2 and H3, worded exactly as fixed before the experiments | PRD 3 |
| 1.4 Contribution | An **application and evaluation** of emission-aware fusion, not a new method | PRD 3 |
| 1.5 Scope | Simulation only; detection only | PRD 5 |
| 1.6 Structure | One sentence per chapter | |

**You must add:** recent real incidents, with sources, to show that the problem matters.

## 2. Background and literature (about 20%)

This is the chapter with the least written. [Literature sources](08-literature-sources.md) lists what to read for each section, and in what order. **Read each source before citing it.**

| Section | The question to answer | Start from |
|---|---|---|
| 2.1 Rules on drones and broadcast identity | What makes a flight unauthorised in your country? | 14, and your own country's rules |
| 2.2 Sensors for detecting drones | What can each one do and not do? | 7, 9, 15 to 19, 21, 22 |
| 2.3 Micro-Doppler and telling drones from birds | How well does it work, and on what data? | 5, 8, 20, 23 to 26 |
| 2.4 Tracking several targets | What do association, motion models and existence probability each solve? | 10, 27 to 30 |
| 2.5 Targets that exist but cannot be detected | What did Gaglione et al. and Musicki and Evans do, and what is different here? | 11, 12, 13, 31 |
| 2.6 Combining sensors, and testing | What has been built, and how is it measured? | 1, 2, 32 to 34 |
| 2.7 The gap | What has not been measured? | All of the above |

Search terms to begin with: *counter-UAS sensor fusion*, *drone detection survey*, *radio-silent* or *autonomous drone detection*, *integrated probabilistic data association*, *target visibility* or *observability in tracking*, *bird drone radar classification*.

Section 2.7 decides whether the examiner accepts the contribution. Claim only what your own reading supports.

## 3. System design (about 15%)

| Section | Say | Source |
|---|---|---|
| 3.1 Requirements | Targets were set before anything was measured | SRS 4 to 6; full list in an appendix |
| 3.2 Architecture | Three separate parts. Detection cannot read the truth, and a test enforces it | SRS 3.1 to 3.3, with its diagram |
| 3.3 Reference site and scenarios | S1 to S8, and what each one stresses | SRS 2.2, 7.4 |
| 3.4 Authorisation and alerts | The decision table, the threat score, why each alert states its reasons | SRS 4.5, 4.6, A.9 |
| 3.5 Built or reused | Which parts are your own | SRS 3.4 |
| 3.6 Operator console | One page only; it demonstrates, it proves nothing | [Phase 8](results/phase-8/README.md), figure `alert.png` |

## 4. Models and methods (about 20%)

| Section | Say | Source |
|---|---|---|
| 4.1 Radar | Radar equation, fluctuation, false alarms, clutter, Doppler notch | SRS A.1 |
| 4.2 Rotor and wing signatures | How a blade shows in the echo | SRS A.2; [Phase 2](results/phase-2/README.md), figure `micro-doppler.png` |
| 4.3 Radio, sound and camera | One equation and one limit each | SRS A.3 to A.5 |
| 4.4 Tracking | Association, motion models, existence | SRS A.7 |
| 4.5 **Emission-aware existence** | The central idea. Derive it in full, by hand | SRS A.6 |
| 4.6 Classification | Motion and signature, combined over time | SRS A.8 |
| 4.7 Experiment design | Paired seeds, separate tuning seeds, sample size, intervals, Holm's correction | SRS 7.2, 7.3 |

State clearly which parameters are **assumed** (marked † in the SRS).

## 5. Checking the simulator (about 7%)

This comes before the results because it is why anyone should believe them.

| Section | Evidence | Source |
|---|---|---|
| 5.1 Sensors against theory (E1) | Radar models agree within 0.014; 21 points of the other sensors within 0.007 | [Phase 2](results/phase-2/README.md) 1, [Phase 3](results/phase-3/README.md) 1 |
| 5.2 Tracker against an independent program | Agrees with Stone Soup in a linear case; consistency tests pass | [Phase 4](results/phase-4/README.md) 5 |
| 5.3 Repeatability | The same seed gives the same recording | [Verification](05-verification.md), NFR-01 |

## 6. Results (about 18%)

Report here; explain in chapter 7.

| Section | Main result | Figure | Source |
|---|---|---|---|
| 6.1 Performance targets | Range, accuracy, false alerts and speed met; two targets missed | A table | [Verification](05-verification.md) |
| 6.2 H1: does fusion help? (E2) | **Supported.** Error 102.5 m against 110.8 m | `phase-7/fusion.png` | [Phase 7](results/phase-7/README.md) 2 |
| 6.3 H2: radio silence (E3) | **Supported.** Tracked 95% of the time against 66%. Ignoring silence does as well | `phase-7/radio-silence.png` | Phase 7, 3 |
| 6.4 H3: rotor signatures (E4) | **Not supported.** No false alerts in 10 hours with or without them | `phase-7/micro-doppler.png` | Phase 7, 4 |
| 6.5 Drone or bird? | 84.4% against a target of 90%; above 90% up to 2 km | `phase-5/accuracy-vs-range.png` | [Phase 5](results/phase-5/README.md) 1, 2 |
| 6.6 Alerts | 99.5% in time for transmitting drones, 8.3% for silent ones | `phase-6/trade-off.png` | [Phase 6](results/phase-6/README.md) |
| 6.7 Failures and weather (E5) | Losing the radar is the worst | `phase-7/degradation.png` | Phase 7, 5 |
| 6.8 Wrong assumptions (E6) | Faster clutter is the worst | `phase-7/wrong-assumptions.png` | Phase 7, 6 |
| 6.9 Real radar echoes (E7) | 77% to 90%, depending on the noise level assumed | `phase-5/real-radar-spectra.png` | Phase 5, 7 |

Always print the interval beside the number. The hypothesis table is section 1 of the Phase 7 results.

## 7. Discussion and conclusion (about 12%)

| Section | The question to answer |
|---|---|
| 7.1 What the results mean | Why does fusion help mostly in S4 and S7? Because the radar alone fails there |
| 7.2 Is emission awareness worth it? | It tracks no better than ignoring silence. It does tell the operator whether a drone is transmitting. Is that enough? |
| 7.3 Why H3 failed | Motion alone was enough by the time an alert was needed. Phase 5 still shows a gain in classification |
| 7.4 The missed targets | One physical cause: distant rotor echoes sink into the noise |
| 7.5 Threats to validity | The next table |
| 7.6 Conclusion | Answer the research question in one paragraph, without new material |
| 7.7 Future work | A clutter map learnt while running; better rotor models; real recordings; signed broadcasts |

**Threats to validity**

| Threat | What was done | What remains |
|---|---|---|
| The data comes from your own simulator | Separation from the truth, checks against theory, wrong assumptions on purpose, real echoes | Absolute numbers do not predict a real site |
| Eight scenarios chosen by the author | All eight are reported separately | Another set would give another average |
| The tracker was repaired after a first round | Repaired on tuning seeds; Phase 7 repeated on unused seeds; disclosed. Phases 4 to 6 were repeated on their earlier seeds | A reader must trust the record; the history is in the repository |
| Birds are simulated | Tested on real echoes, with another radar and another model | Real birds may fly more like drones |

## Do not write these

| Tempting | Write instead |
|---|---|
| "The system detects 99.7% of drones" | "In simulation, in clear air without obstructions, 99.7% of runs confirmed the drone by 3.0 km" |
| "A novel fusion algorithm" | "An application and evaluation of an existing idea" |
| "Emission-aware fusion is the best method" | "It is much better than treating silence as absence, and no better than ignoring silence" |
| "Rotor signatures are useless" | "No reduction in false alerts was found; motion alone already gave none in 10 hours" |
| "All requirements were met" | "All were met except two performance targets" |

## Appendices

- **A.** Requirements and their state: [Verification](05-verification.md)
- **B.** Parameters and assumed values: SRS appendix A
- **C.** Full result tables: the CSV files in `docs/results/`
- **D.** How to repeat the work: [README](../README.md), with the final commit number

## Order of writing

1. Chapters 4 and 5, while the models are fresh. They are the most complete.
2. Chapter 6, from the results pages.
3. Chapter 2. Start the **reading** on the first day, because it takes longest.
4. Chapter 3, then 7.
5. Chapter 1, then the abstract.

Use the repository's documents as notes and write in your own words. You will be questioned on every sentence, and your institution may check the text against published sources, this repository included.
