# Literature sources

Sources for chapter 2 of the [thesis](07-thesis-outline.md), grouped by the section each one serves. Read a source before citing it: this page says where to look and what to look for, not what to write.

**How far each source has been checked**

| Mark | Meaning |
|---|---|
| **T** | Relevant passages found in the paper's own text. The whole paper has not been read |
| **R** | Authors, title, journal and pages match the publisher's record. The content is known only from abstracts or search summaries |
| **S** | Seen only in search results. Confirm everything |

## Read these six first

| Order | Source | Why |
|---|---|---|
| 1 | Gaglione et al. 2022 [12] | **The closest earlier work found.** It decides how the contribution is worded |
| 2 | Musicki and Evans 2004 [11] | Targets that exist without being detectable |
| 3 | Li and Li 2001 [13] | An earlier version of the same idea, "perceivability" |
| 4 | Famili et al. 2024 [17] | Compares radar, radio, sound and cameras, and says radio fails when a drone is silent |
| 5 | Coluccia et al. 2020 [20] | Radar and drones; says passive detection fails for autonomous drones |
| 6 | White et al. 2024 [8] | Synthetic signatures tested on real data, as in this project |

## What this search changed

**The idea of a target that is silent to one source is already published, for ships.** Gaglione et al. fuse radar with the reports ships transmit about themselves. Each target is either *cooperative* or *noncooperative*. A noncooperative one either has no transmitter or has not sent a report so far, and it can still exist and be tracked by radar.

| | Gaglione et al. | This project |
|---|---|---|
| Targets | Ships | Drones |
| Silent source | Reports carrying an identity | Any radio signal, without an identity |
| Can a target fall silent again? | No: once cooperative, it stays cooperative | Yes: drones start and stop transmitting |
| Compared with treating silence as absence? | In effect, yes. Their "all-TIPS" version treats the reports as an ordinary sensor with a fixed detection probability. It also ignores identities, so the two effects are mixed | Yes, on its own (E3) |
| Compared with using detections but ignoring silence? | No. Their "no-TDRS" version drops the reports altogether | Yes (E3): it does as well |
| Results for silent targets alone? | No. Results are averaged over all targets, three of nine being silent. In the real data there is no true position for silent ships | Yes: 94.7% against 66.0% of the time tracked |

In their simulation a target was split over 2.45 tracks on average with the full method, against 3.67 to 4.81 with the reports treated as an ordinary sensor (section VI-C). So the general finding, that a source which can be silent should not be treated as an ordinary sensor, is **supported by earlier work, not new here**.

A safer wording of the contribution:

> Earlier work models targets that exist without being detectable, and ships that do not report. This project applies the idea to the passive radio receiver of a drone detection system, where a target may start and stop transmitting, and measures, for silent drones separately, its effect against two simpler choices: treating silence as absence, and ignoring silence.

No publication was found that makes this three-way comparison for drones. That comes from a limited web search, not a systematic review. Write "to the author's knowledge", and only after searching IEEE Xplore and Scopus through your library.

## Sources by section

Numbers 1 to 11 are those of [SRS appendix B](02-SRS.md#appendix-b-references). Numbers from 12 are new; full references are below.

### 2.1 Rules and broadcast identity

| Source | Look for | Checked |
|---|---|---|
| Your own country's drone regulations | What makes a flight unauthorised | To find |
| Regulation (EU) 2019/947 and 2019/945, on EUR-Lex | European rules on zones and remote identification. Confirm the articles | S |
| Veara et al. 2025 [14] | Broadcast identity is not authenticated, and a proposed fix. Preprint. Supports SRS 2.4 and future work on signed broadcasts | S |

### 2.2 Sensors

| Source | Look for | Checked |
|---|---|---|
| Wang, Liu and Song 2021 [15] | Overview of detection and countermeasures | R |
| Samaras et al. 2019 [16] | Which sensors are used most, and for what | T |
| Famili et al. 2024 [17] | Table of advantages and disadvantages | T |
| Dong et al. 2025 [18] | A recent survey of methods and test data | R |
| Khawaja et al. [19] | Radar and communication systems. Preprint | S |
| Jekateryńczuk and Piotrowski 2025 [21] | Measured ranges for microphones; compare with the 220 m in the PRD | R |
| Kyritsis et al. 2022 [22] | A microphone array; the abstract reports detection beyond 70 m | R |
| Svanström et al. 2021 [7], Al-Sa'd et al. 2019 [9] | Camera and radio data | R |

### 2.3 Rotor signatures, drones and birds

| Source | Look for | Checked |
|---|---|---|
| Chen et al. 2006 [23] | The basic theory of micro-Doppler | R |
| Rahman and Robertson 2018 [24] | Real drone and bird signatures | R |
| Coluccia et al. 2020 [20] | Review of drones in radar networks | T |
| Ahmad et al. 2023 [25] | Review of automatic classification. Preprint; look for a journal version | R |
| Narayanan et al. 2023 [26] | About 96% at 10 GHz, near this project's band. Compare **conditions**, not only numbers | R |
| White et al. 2024 [8], Karlsson et al. 2022 [5] | Training on models, testing on real echoes | R |

### 2.4 Tracking

| Source | Look for | Checked |
|---|---|---|
| Fortmann et al. 1983 [27] | Joint probabilistic data association | R |
| Blom and Bar-Shalom 1988 [28] | Interacting multiple models | R |
| Musicki et al. 1994 [29] | Existence probability | R |
| Williams and Lau 2014 [10] | Fast approximate association | R |
| Swerling 1960 [30] | Fluctuating targets | R |

### 2.5 Targets that exist but cannot be detected

| Source | Look for | Checked |
|---|---|---|
| Musicki and Evans 2004 [11] | The state in which a target exists but cannot be detected | R |
| Li and Li 2001 [13] | "Perceivability" | R |
| Colegrove and Davey 2003 [31] | "Visibility" of a target | R |
| Gaglione et al. 2022 [12] | See above | T |

### 2.6 Combining sensors, and testing

| Source | Look for | Checked |
|---|---|---|
| Dickerson et al. 2025 [32] | Real drones tracked with radar and passive radio. A Kalman filter carries the track across gaps. It says radio needs emissions; no test of silent drones was seen | T |
| NATO paper MP-MSG-SET-183-11 [33] | Radio, sound and passive radar with multi-hypothesis tracking | S |
| Wewelwala et al. 2024 [34] | Passive radio with cameras. Preprint | T |
| Rahmathullah et al. 2017 [2], CWA 18150 [1] | The error measure; a European test method | R, S |

## Incidents for the introduction

Found in news reports and summaries, so all are **S**. Cite the original report where one exists.

| Event or figure | Where to confirm it |
|---|---|
| Gatwick, December 2018: closed for parts of three days, about 140,000 passengers affected | UK government or airport statements |
| Copenhagen, 22 September 2025: closed for nearly four hours | [Al Jazeera](https://www.aljazeera.com/news/2025/9/22/copenhagen-airport-shut-after-sighting-of-unidentified-drones), then the Danish police |
| Munich, October 2025: the one airport interference of that year classed as a serious incident by EASA | EASA Annual Safety Review 2026 |
| Denmark: 107 illegal flights near airports in 2025, 92 in 2024 | [Euronews](https://www.euronews.com/my-europe/2025/11/20/fact-checking-europes-drone-problem-why-are-airports-shuttering-over-drone-sightings), then the Danish aviation authority |

Many sightings are never confirmed. Write "reported sightings", not "attacks". That uncertainty is also an argument for the project: a site needs evidence, not only eyewitnesses.

## Still missing

- The rules of your own country.
- A source for the 0.01 m² radar cross-section. Reference 3 has an incomplete citation. Rahman and Robertson [35] measured drones and birds in flight, but at higher frequencies than X-band.
- Any published measurement of how often drones fly without transmitting. None was found, although it decides how much H2 matters in practice.

## New references

12. D. Gaglione, P. Braca, G. Soldi, F. Meyer, F. Hlawatsch, M. Z. Win, "Fusion of Sensor Measurements and Target-Provided Information in Multitarget Tracking," *IEEE Transactions on Signal Processing* 70, pp. 322–336, 2022. [doi:10.1109/TSP.2021.3132232](https://doi.org/10.1109/TSP.2021.3132232), [free copy](https://arxiv.org/abs/2111.13589).
13. N. Li, X. R. Li, "Target perceivability and its applications," *IEEE Transactions on Signal Processing* 49(11), pp. 2588–2604, 2001. [doi:10.1109/78.960406](https://doi.org/10.1109/78.960406).
14. J. Veara, M. Jain, K. Moy, A. Ranganathan, "TBRD: TESLA Authenticated UAS Broadcast Remote ID," preprint, 2025. [arXiv:2510.11343](https://arxiv.org/abs/2510.11343).
15. J. Wang, Y. Liu, H. Song, "Counter-Unmanned Aircraft System(s) (C-UAS): State of the Art, Challenges, and Future Trends," *IEEE Aerospace and Electronic Systems Magazine* 36(3), pp. 4–29, 2021. [doi:10.1109/MAES.2020.3015537](https://doi.org/10.1109/MAES.2020.3015537), [free copy](https://arxiv.org/abs/2008.12461).
16. S. Samaras et al., "Deep Learning on Multi Sensor Data for Counter UAV Applications—A Systematic Review," *Sensors* 19(22), 4837, 2019. [doi:10.3390/s19224837](https://doi.org/10.3390/s19224837).
17. A. Famili, A. Stavrou, H. Wang, J.-M. Park, R. Gerdes, "Securing Your Airspace: Detection of Drones Trespassing Protected Areas," *Sensors* 24(7), 2028, 2024. [doi:10.3390/s24072028](https://doi.org/10.3390/s24072028).
18. Y. Dong et al., "Securing the Skies: A Comprehensive Survey on Anti-UAV Methods, Benchmarking, and Future Directions," *IEEE/CVF CVPR Workshops*, pp. 6661–6675, 2025. [doi:10.1109/CVPRW67362.2025.00663](https://doi.org/10.1109/CVPRW67362.2025.00663), [free copy](https://arxiv.org/abs/2504.11967).
19. W. Khawaja, M. Ezuma, V. Semkin, F. Erden, O. Ozdemir, I. Guvenc, "A Survey on Detection, Classification, and Tracking of UAVs using Radar and Communications Systems," preprint, 2024, revised 2025. [arXiv:2402.05909](https://arxiv.org/abs/2402.05909).
20. A. Coluccia, G. Parisi, A. Fascista, "Detection and Classification of Multirotor Drones in Radar Sensor Networks: A Review," *Sensors* 20(15), 4172, 2020. [doi:10.3390/s20154172](https://doi.org/10.3390/s20154172).
21. G. Jekateryńczuk, Z. Piotrowski, "Outdoor Microphone Range Tests and Spectral Analysis of UAV Acoustic Signatures for Array Development," *Sensors* 25(22), 7057, 2025. [doi:10.3390/s25227057](https://doi.org/10.3390/s25227057).
22. A. Kyritsis, R. Makri, N. Uzunoglu, "Small UAS Online Audio DOA Estimation and Real-Time Identification Using Machine Learning," *Sensors* 22(22), 8659, 2022. [doi:10.3390/s22228659](https://doi.org/10.3390/s22228659).
23. V. C. Chen, F. Li, S.-S. Ho, H. Wechsler, "Micro-Doppler effect in radar: phenomenon, model, and simulation study," *IEEE Transactions on Aerospace and Electronic Systems* 42(1), pp. 2–21, 2006. [doi:10.1109/TAES.2006.1603402](https://doi.org/10.1109/TAES.2006.1603402).
24. S. Rahman, D. A. Robertson, "Radar micro-Doppler signatures of drones and birds at K-band and W-band," *Scientific Reports* 8, 17396, 2018. [doi:10.1038/s41598-018-35880-9](https://doi.org/10.1038/s41598-018-35880-9).
25. B. Ahmad et al., "A Review of Automatic Classification of Drones Using Radar: Key Considerations, Performance Evaluation and Prospects," preprint, 2023. [doi:10.36227/techrxiv.22769693](https://doi.org/10.36227/techrxiv.22769693).
26. R. M. Narayanan, B. Tsang, R. Bharadwaj, "Classification and Discrimination of Birds and Small Drones Using Radar Micro-Doppler Spectrogram Images," *Signals* 4(2), pp. 337–358, 2023. [doi:10.3390/signals4020018](https://doi.org/10.3390/signals4020018).
27. T. Fortmann, Y. Bar-Shalom, M. Scheffe, "Sonar tracking of multiple targets using joint probabilistic data association," *IEEE Journal of Oceanic Engineering* 8(3), pp. 173–184, 1983. [doi:10.1109/JOE.1983.1145560](https://doi.org/10.1109/JOE.1983.1145560).
28. H. A. P. Blom, Y. Bar-Shalom, "The interacting multiple model algorithm for systems with Markovian switching coefficients," *IEEE Transactions on Automatic Control* 33(8), pp. 780–783, 1988. [doi:10.1109/9.1299](https://doi.org/10.1109/9.1299).
29. D. Musicki, R. Evans, S. Stankovic, "Integrated probabilistic data association," *IEEE Transactions on Automatic Control* 39(6), pp. 1237–1241, 1994. [doi:10.1109/9.293185](https://doi.org/10.1109/9.293185).
30. P. Swerling, "Probability of detection for fluctuating targets," *IRE Transactions on Information Theory* 6(2), pp. 269–308, 1960. [doi:10.1109/TIT.1960.1057561](https://doi.org/10.1109/TIT.1960.1057561).
31. S. B. Colegrove, S. J. Davey, "PDAF with multiple clutter regions and target models," *IEEE Transactions on Aerospace and Electronic Systems* 39(1), pp. 110–124, 2003. [doi:10.1109/TAES.2003.1188897](https://doi.org/10.1109/TAES.2003.1188897).
32. C. Dickerson et al., "Fusion of Cellular ISAC and Passive RF Sensing for UAV Detection and Tracking," preprint, 2025. [arXiv:2512.14608](https://arxiv.org/abs/2512.14608).
33. "Passive Sensor Processing and Data Fusion for Drone Detection," NATO STO meeting proceedings, MP-MSG-SET-183-11. [Document](https://publications.sto.nato.int/publications/STO%20Meeting%20Proceedings/STO-MP-MSG-SET-183/MP-MSG-SET-183-11.pdf). *Complete the authors and year from the document.*
34. T. Wimalajeewa Wewelwala, T. W. Tedesso, T. Davis, "Multi-Stage Fusion Architecture for Small-Drone Localization and Identification Using Passive RF and EO Imagery: A Case Study," preprint, 2024. [arXiv:2406.16875](https://arxiv.org/abs/2406.16875).
35. S. Rahman, D. A. Robertson, "In-flight RCS measurements of drones and birds at K-band and W-band," *IET Radar, Sonar & Navigation* 13(2), pp. 300–309, 2019. [doi:10.1049/iet-rsn.2018.5122](https://doi.org/10.1049/iet-rsn.2018.5122).
