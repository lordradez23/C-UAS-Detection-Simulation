// The first thing on the site is the system at work: a recording on the console's own map.

import { ChartMap } from "../../console/src/map";
import type { Frame, Message } from "../../console/src/messages";
import { fetchRecording, Player } from "./recording";

const SCENARIO = "s7-five-drones";
const BEGIN_S = 30;
const SPEED = 3;

const find = <T extends HTMLElement>(selector: string) => document.querySelector<T>(selector)!;
const map = new ChartMap(find("#map"), find("#labels"));
const button = find<HTMLButtonElement>("#watching button");
const status = find("#watching output");
map.freeze();

// The title covers the left of the map on a wide screen, and little or nothing on an upright one.
const wide = matchMedia("(min-width: 721px) and (orientation: landscape)");
const makeRoom = () => map.shift(wide.matches ? 0.18 : 0);
wide.addEventListener("change", makeRoom);
makeRoom();

function describe(frame: Frame): string {
  const drones = frame.tracks.filter((track) => track.assessment?.authorisation).length;
  const alerts = frame.alerts.filter((alert) => alert.state !== "closed").length;
  return `${drones} ${drones === 1 ? "drone" : "drones"} found, ${alerts} ${alerts === 1 ? "alert" : "alerts"}`;
}

let playing = !matchMedia("(prefers-reduced-motion: reduce)").matches;
const player = new Player((message: Message) => {
  if (message.type === "setting") map.setUp(message);
  else if (message.type === "frame") {
    map.update(message);
    status.textContent = describe(message);
    button.textContent = playing ? "Pause" : "Play";
    if (message.finished) player.obey({ do: "seek", time: BEGIN_S });
  }
});
button.addEventListener("click", () => {
  playing = !playing;
  player.obey({ do: playing ? "play" : "pause" });
});
// Off screen there is nothing to draw.
let visible = true;
new IntersectionObserver(([entry]) => {
  visible = entry?.isIntersecting ?? true;
  if (playing) player.obey({ do: visible ? "play" : "pause" });
}).observe(find("#map"));

function draw(): void {
  if (visible) map.render();
  requestAnimationFrame(draw);
}
draw();
fetchRecording(SCENARIO).then(
  (recording) => player.start(recording, { speed: SPEED, time: playing ? BEGIN_S : 90, playing }),
  () => (find("#watching").hidden = true),
);
