# Defence questions

Questions an examiner is likely to ask, with short answers and where to look. Do not learn these by heart. Read the evidence, then answer in your own words: a follow-up question will show the difference.

## The hard ones

**You made the data yourself. Isn't this circular?**
Partly, and it cannot be removed. Four things limit it. The detection code cannot read the truth, and an automated test enforces that. The sensor models agree with textbook equations, and the association with an independent program, Stone Soup. Experiment E6 makes the tracker's assumptions wrong on purpose and measures the damage. The classifier was tried on real radar echoes. What is left: the absolute numbers do not predict a real site. Comparisons between configurations are the credible result.

**What is new here?**
Not the mathematics. Musicki and Evans described targets that exist without being detectable in 2004, and Gaglione and others modelled ships that send no reports in 2022. This project applies the idea to one sensor, the radio receiver, and measures whether it helps with silent drones. It does: with five silent drones, tracks hold 95% of the time against 66% for the conventional treatment. The contribution is that measurement, together with an honest comparison against simpler choices.

**Then why not simply ignore radio silence?**
For tracking alone, you could: it did as well (94.5% against 94.7%), and in S3 slightly better. State this before the examiner does. What the estimate adds is an answer to "is this drone transmitting?", which the alert shows to the operator. So the results show that the conventional treatment is wrong, not that this one is the only repair. See [Phase 7](results/phase-7/README.md), section 3.

**Which targets did you miss?**
Two. Telling drones from birds reaches 84.4% against 90%. Drones that never transmit get an alert within 10 s in 8.3% of runs, against 90%. Both have the same cause: beyond about 2 km the rotor echoes sink into the noise, so a silent drone and a bird are both a small moving dot. A stricter or looser rule does not solve it; see the trade-off figure in [Phase 6](results/phase-6/README.md).

**Did you change anything after seeing results?**
Yes, once, and it is written down. The first round of experiment E2 showed phantom drones in S8. The cause was a flaw in the tracker. It was repaired using tuning seeds, and all experiments were then run again on seeds not used before. The targets were never changed. See [Phase 7](results/phase-7/README.md).

**Where does it fail?**
Four places, all measured in [Phase 7](results/phase-7/README.md):

- **Radar failure.** No new track can start. When it failed at 60 s in S1, only 47% of drones were ever alerted on.
- **Fast-moving vegetation.** At twice the assumed speed it gives about 10 false tracks per run, and in S1 about 8 false alerts an hour against a limit of 1.
- **Hovering in fog or heavy rain.** The camera is blind and the radar cannot see a hovering drone, so it is tracked 55% of the time.
- **Silent drones far away.** The alert comes late.

**Your third hypothesis failed. What did you learn?**
That rotor signatures improve the *classification* of a track after 10 s, but not the number of false *alerts*. An alert can wait for more evidence, and over that time motion was enough: 0 false alerts in 10 hours, with or without the signature. The hypothesis was fixed beforehand, so it is reported as it came out. It may be different with real birds, which can fly more like drones.

## Radar and sensors

**Why does a hovering drone disappear from the radar?**
The radar ignores echoes with almost no speed towards or away from it, because the ground and trees give strong echoes there. A hovering drone falls into the same gap. The radio receiver and the camera bridge it.

**Why does range grow so slowly with power?**
The signal spreads on the way out and again on the way back, so the echo falls with the fourth power of range. Sixteen times the power gives twice the range.

**What is micro-Doppler?**
Rotor blades and wings move while the body flies on, and each adds its own frequency shift. Fast, symmetrical lines point to rotors; a slow wave points to wings.

**Why is sound included if it only reaches a few hundred metres?**
To test it fairly. The answer is that it adds almost nothing in seven of eight scenarios. In S8, where drones fly close to the sensors, it lowers the error by 5.8 m. It would be the first sensor to leave out.

## Tracking and statistics

**What does JPDA do that pairing each plot with the nearest track does not?**
It weighs all plausible pairings by probability instead of committing to one. In these tests it was not shown to be better inside a flock.

**When does having several motion models help?**
When the drone changes behaviour. A steady model is accurate in straight flight, but loses a drone that turns or stops.

**What is GOSPA?**
One number for all tracking mistakes: position error, missed targets and false tracks. A miss and a false track each cost as much as a large position error, so a tracker cannot look good by staying silent.

**Why 385 runs?**
Around a proportion of 90%, 385 runs give an interval of about 3 points either way.

**What does the confidence interval not cover?**
Errors in the models. It says how much the result would vary with other random seeds, not with a different radar or real birds.

**Why the same seeds for every configuration?**
Each configuration then meets the same noise, birds and flight, so the difference between them is due to the configuration. That needs far fewer runs.

**Why correct for testing three hypotheses?**
Three tests give three chances of a lucky result. Holm's method raises the bar accordingly. Everything else in the results is marked as exploratory.

## Decisions and ethics

**Why is a missing broadcast identity not proof that a drone is hostile?**
Many harmless drones do not broadcast, and the receiver can miss a message. Inside an area where a flight is approved, such a drone is therefore marked undetermined, for the operator to check. Everywhere else it is unauthorised, because nothing there is approved. Unauthorised means without permission; it does not mean hostile.

**Can someone cheat it with a false identity?**
A false position 50 m or more away was caught in 40 of 40 runs, 25 m or less never. A drone sending an approved identity from inside the approved area, with its true position, is accepted. Only signed messages would stop that.

**Why no jamming?**
It is illegal for private users in most countries, and the question here is detection. Requirement THR-06 forbids it.

**How would this move to real hardware?**
Real sensors would send the same messages the simulated ones do, so the tracker would stay the same. It would then need calibration and field trials, and new measurements of every figure here.

**Which parts did you write, and what help did you use?**
Section 3.4 of the [SRS](02-SRS.md) lists what was built and what is a library. Answer the second half truthfully and according to your institution's rules; keep your record of assistance at hand.
