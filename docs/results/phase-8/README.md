# Phase 8 results: the operator console

Open it with `uv run cuas console`, then visit <http://127.0.0.1:8000>. The [demonstration guide](../../04-demonstration.md) gives a rehearsed sequence.

![Console showing a drone with a false identity, its alert and the reasons for it](alert.png)

*Scenario S8. The drone at the bottom claims to be an approved survey, but is not where it says. The approved survey, in green, is left alone. Small blue dots are single radar detections, mostly noise.*

- **Every alert states its reasons**, and the threat score is shown with its parts.
- **Threat levels differ by shape and wording**, not only by colour.
- **Truth is hidden.** Showing it needs a tick, and a banner then says that the system cannot see it:

![The same run with the radar switched off and true positions shown](radar-off.png)

*The radar has been switched off during the run. The radio receiver and the camera still hold the intruder, but less accurately: compare the triangle with the black ring. The approved survey has been lost.*

## Is it fast enough?

Reproduce with `uv run python experiments/live_performance.py` (about 2 minutes, with other programs closed).

| Requirement | Target | Result | Met? |
|---|---|---|---|
| Batch speed, scenario S1, one core (SRS-NFR-03) | 10 times real time | 34 to 45 times | **Yes** |
| 20 drones at once in real time (SRS-NFR-04) | Never behind real time | Never late; all 20 tracked | **Yes** |
| Radar detection to screen, 95th percentile (SRS-NFR-05) | At most 500 ms | 373, 381 and 398 ms (median at most 338 ms) | **Yes** |

Most of the delay is deliberate. The tracker waits 200 ms so that late reports from other sensors are handled in the right order. Three runs were made; the [table](performance.csv) holds the last.

An earlier version refreshed the page 10 times a second and needed 443 ms here. It was also run on a Windows laptop (Intel i5-1145G7, 4 cores), with other programs open: 18.7 times real time, 20 drones without falling behind, and 459 ms. The page is now refreshed 20 times a second. This changes only the display, not the simulation or any result.

## Limits

- **These speeds belong to the computer they were measured on**, a 4-core 2.3 GHz server. Run the script again on the laptop used for the defence: the requirement is about that computer.
- The delay is measured until the picture reaches the browser. Drawing it adds a little more.
- Three runs show roughly how much the delay varies, but are too few for a confidence interval.
- No operator has tested the console, so nothing here shows that it is easy to use.
