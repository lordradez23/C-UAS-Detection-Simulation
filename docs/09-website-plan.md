# Website Plan

One repository, two ways to use the same project:

| | On a computer | On the web |
|---|---|---|
| How to open it | `uv run cuas console` | A link, nothing to install |
| Where the simulation runs | Python on that computer | The same Python, inside the visitor's browser |
| Internet needed | No | To load the page; not while simulating |
| Used for | Measurements, the defence | Sharing, and as a backup |

**The website adds to the project and replaces nothing.** All measured results come from the version on a computer. Both use the same files for the simulation, the map and the panels, so a change to one reaches the other.

There is no server behind the website. Each visitor runs their own simulation, so one person switching off the radar affects nobody else.

## Stages

Each stage ends at a gate: something it must show before the next one starts.

| Stage | Build | Gate |
|---|---|---|
| **1. Prove it** | Run the unchanged simulator in a browser's Python | Faster than real time, and the same results as on a computer |
| **2. Engine** | The console's session without a server or threads; a background worker that runs it | Same controls as the live console; tests pass |
| **3. Recordings** | All eight scenarios saved as small files that play at once | Every scenario plays, pauses and seeks without Python |
| **4. Simulation page** | The existing map and panels, fed by stage 2 or stage 3 | Sensors, weather and radio silence can be changed live |
| **5. Project pages** | Home, how it works, results, how it was built | Every number agrees with the results files |
| **6. Documents** | The requirements, plan, verification, sources and results, made into pages from the same files as in `docs/` | No second copy to keep up to date; no broken links |
| **7. Checks** | Automated browser tests, at computer and phone size; accessibility | All pass, and run on every push |
| **8. Publish** | Publication on Vercel | The public address shows the site |

## Progress

| Stage | State | Evidence |
|---|---|---|
| 1 | Complete | Below |
| 2 | Complete | `tests/test_browser_console.py`; the live console's own tests still pass |
| 3 | Complete | 8 recordings, 3.3 MB in all when compressed; `tests/test_saved.py` |
| 4 | Complete | Live 9 s after the click here, without the time to download; keeps up with five drones at 5 times real speed |
| 5 | Complete | A test looks up every decimal and percentage on these pages in the README |
| 6 | Complete | 13 documents; a test follows every link within the site, and checks that files linked in the repository exist |
| 7 | Complete | 75 browser tests in `website/tests/`; on GitHub also in the engines of Firefox and Safari |
| 8 | Complete; updated by hand | <https://c-uas-detection-simulation.vercel.app>; see below |

### Stage 7: what the tests cover

- Every page opens without errors, fits a computer and a phone screen, and passes an automated accessibility check.
- The simulation and the home page fit eight screen sizes, from a 320 × 568 phone to a 2560 × 1440 screen. See "One layout for each kind of screen" below.
- Without 3D graphics, the alerts and controls still work and the page says why there is no map.
- Every recording plays. One is also paused, moved to another time, and shown to refuse changes.
- The simulator starts in the browser. In S7 it raises its first alert in the same second, on the same track, as on a computer. Then the radar is switched off and repaired, and fog is brought in.

**Other browsers.** GitHub runs the tests in the engines of Chrome, Firefox and Safari, including the live simulation. Its computers give Firefox no 3D graphics, so the map itself has not been seen in Firefox; everything around it has.

**Not tested:** real phones. The phone tests use a phone's screen size and touch. Live simulation needs far more memory and computing power than a recording, so an old phone may manage only the recordings.

### Stage 8: where it is published

The website is at <https://c-uas-detection-simulation.vercel.app>, on Vercel's free plan. GitHub Pages was the first choice, but could not be switched on for this repository.

Vercel downloads this public repository and runs `website/publish.sh`, which takes about two minutes.

**Updates are made by hand:** a change to the repository reaches the website at the next publication. To make them automatic, let Vercel watch this repository:

1. On GitHub, open **Settings** for the account, then **Applications**, and press **Configure** beside **Vercel**.
2. Under **Repository access**, add `C-UAS-Detection-Simulation` and save.
3. In the Vercel project `c-uas-detection-simulation`, open **Settings**, then **Git**, and connect the repository.

After that, every change to the default branch is published. GitHub tests the website at the same time, but a failed test does not stop publication.

### How the parts fit together

```mermaid
flowchart LR
  subgraph Shared
    E[Simulator and tracker<br/>src/cuas]
    M[Map and panels<br/>console/src]
  end
  E --> S[Server on this computer<br/>uv run cuas console] --> L[Console]
  M --> L
  E --> W[Python in the browser<br/>website/src/worker.ts] --> P[Simulation page]
  E --> R[Recordings<br/>made when the site is built] --> P
  M --> P
```

### Building it on a computer

This needs [Node.js](https://nodejs.org) 22 or later as well as uv. The first step downloads 340 MB once.

```bash
uv run python website/prepare.py
```

```bash
npm ci --prefix console
```

```bash
npm ci --prefix website
```

```bash
npm run build --prefix website
```

```bash
npm run preview --prefix website
```

Then open <http://localhost:4173>.

### Stage 1: can a browser run it?

Yes. [Pyodide](https://pyodide.org) is Python compiled for browsers, and it runs the simulator without any change to it. Measured in Node.js, which uses the same engine as Chrome, on a 4-core cloud computer:

| Scenario | On a computer | In the browser's Python |
|---|---|---|
| S1, one drone, 180 s | 8.2 s | 10.0 to 13.2 s |
| S7, five drones, 150 s | 10.1 s | 16.1 s |

So it runs 9 to 18 times faster than real time.

The results agree. For S1 both versions made the same 9,926 records, and no number differed by more than one part in a billion. The fingerprints of the two files do differ, because those last digits are rounded differently.

### One layout for each kind of screen

The website and the console on a computer share one layout, so both changed.

| Screen | Layout of the simulation |
|---|---|
| Upright phone or tablet | The map stays at the top while the page scrolls beneath it, so a change and its effect are seen together |
| Phone on its side, small tablet on its side | The map stays on the left; alerts and controls scroll beside it |
| Laptop | Map, alerts and controls all in view without scrolling |
| Large screen or projector | The same, with larger text |

On every screen:

- The map's own buttons are in a strip below it and hide nothing on the ground.
- On touch screens, buttons and lists are at least 44 pixels high, the size that touch guidelines recommend.
- A narrow map widens its view until the outer zone fits, and a track's label changes sides at the edge.
- On phones, the links to other pages are behind one menu button, tables become short lists, and charts keep a readable size and move sideways.
- Alerts use the same marks as the map. They stand in one column beside the map, and in two below it on a tablet.

### The public website against the console on a computer

Both versions were given the same work and compared.

| Compared | Result |
|---|---|
| The simulator the public site serves | The same files as in this project, byte for byte |
| All 8 scenarios, once undisturbed and once with sensors failing, weather changing and the treatment of silence changing | The same alerts, tracks and sensor states at every second. Positions differ by at most 0.2 m, from rounding in the last digits |
| Every control: start, pause, speed, views, turning and zooming the map, choosing a track, true positions, acknowledging, failing and repairing each of the 5 sensors, 5 kinds of weather, 3 treatments of silence | The same in both |
| Radio silence in S3 | The usual way raises alerts on three tracks for one drone, this project's way on one, in both |
| Replaying, jumping, changing scenario during a run | The same in both |
| The simulator cannot be downloaded | The page says so, the recording keeps playing, and a second try works |
| A phone-sized screen | Nothing is cut off, and the live simulation runs |

**One difference remains: speed.** The browser's Python runs at about half the speed of ordinary Python. On the 4-core test computer, which was running a second browser at the same time, 1×, 2× and 5× kept up with five drones, but 10× reached about 8×. S5 and S6, with their many birds, run at only 4 to 7 times real time there. When the simulation cannot keep up, the page shows how far behind it is, and the results do not change.

The comparison found two faults, in both versions. Replaying a run that was still going could miss its last moments, and the newest run was not always first in the list. Both are repaired and have tests.

This comparison was made in Chromium only, and not on a real phone.
