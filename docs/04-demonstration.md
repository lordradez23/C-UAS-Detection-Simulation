# Demonstration guide

A ten-minute live demonstration for the defence. It runs on one laptop without internet access. Everything described below was rehearsed with the seeds in the scenario files, so it happens the same way each time, unless you change something during a run.

## Before the day

1. On the laptop you will use, install [uv](https://docs.astral.sh/uv/) and run this once while online:

   ```bash
   uv sync --locked
   ```

2. Check that it is fast enough, with other programs closed. The results are explained in the [Phase 8 results](results/phase-8/README.md).

   ```bash
   uv run python experiments/live_performance.py
   ```

3. Record a fallback for each step, in case live simulation fails. They appear in the console under "Show a recording".

   ```bash
   for s in s5-birds-only s8-authorised-and-false s3-radio-silent s4-stop-and-hover; do uv run cuas run scenarios/$s.yaml; done
   ```

4. Turn Wi-Fi off and go through the whole demonstration once. Also make a screen recording of it.

## Start

```bash
uv run cuas console
```

Open <http://127.0.0.1:8000>. Drag to turn the map, scroll to zoom. Point at a sensor to see how far it reaches.

## The sequence

| Step | Do this | What happens | Say |
|---|---|---|---|
| 1. Birds | Start "Dense bird activity". Set the speed to 5× | Up to 44 birds are followed; no alert is raised | A radar sees birds as well as drones. The difficulty is staying quiet |
| 2. Identity | Start "An approved survey leaves its area". Select the first alert | At about 0:11 an alert: the drone claims to be SURVEY-2 but is not where it says. The real survey is left alone until it leaves its area | Hearing a name is not proof. The claim is checked against the track |
| 3. Radio silence, the usual way | Start "The radio receiver hears nothing". At once choose "Assume it is gone" | After the drone goes silent at 1:00 its track is dropped and begun again several times. One drone causes three alerts | Usual tracking logic treats a missed detection as evidence that nothing is there |
| 4. Radio silence, this project's way | Start the same scenario again and leave the switch alone | One track and one alert throughout. "Transmitting" falls in the track panel | The system works out that the drone is silent, not gone |
| 5. Examiner's choice | Start "A hovering drone". Let them switch off a sensor or change the weather once the drone hovers at 1:40 | The track survives without the radio receiver or without the camera. Without both, it is lost | The radar cannot see a hovering drone; this is why there are four sensors |
| 6. The truth | Tick "Show true positions" | Black rings appear with a banner saying that the system cannot see them | An automated test stops the detection code from reading this |
| 7. The evidence | Show the [Phase 7 results](results/phase-7/README.md) | | One run is an anecdote. This is the finding, over hundreds of runs with intervals |

In step 5, if they switch the radar off, the track already there continues, but no new one can start. The other sensors only give a direction. Say so before they notice.

## If something goes wrong

| Problem | Do this |
|---|---|
| The page says the simulator is lost | Start the console again in the terminal. The page reconnects by itself |
| "This computer is too slow" appears | Set the speed back to 1×, or close other programs |
| Port 8000 is taken | Add `--port 8001` and open that address |
| Live simulation fails | Choose the same scenario under "Show a recording" |
