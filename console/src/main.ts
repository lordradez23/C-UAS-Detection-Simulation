import "@fontsource/b612/400.css";
import "@fontsource/b612/700.css";
import "./style.css";
import { ChartMap } from "./map";
import type { Frame, Message, Setting } from "./messages";
import { find, make, minutes, showAlerts, showConditions, showSensors, showTrack } from "./panels";

const map = new ChartMap(find("#map"), find("#labels"));
let setting: Setting | null = null;
let frame: Frame | null = null;
let selected: number | null = null;
let socket: WebSocket | null = null;
let hideMessage = 0;

const choice = find<HTMLSelectElement>("#choice");
const startButton = find<HTMLButtonElement>("#start");
const playButton = find<HTMLButtonElement>("#play");
const speed = find<HTMLSelectElement>("#speed");
const seek = find<HTMLInputElement>("#seek");
const truth = find<HTMLInputElement>("#truth");

function tell(text: string, lasting = false): void {
  const message = find("#message");
  message.textContent = text;
  message.hidden = false;
  clearTimeout(hideMessage);
  if (!lasting) hideMessage = window.setTimeout(() => (message.hidden = true), 6000);
}

function send(command: Record<string, unknown>): void {
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify(command));
}

function select(track: number | null): void {
  selected = map.selected = track === selected ? null : track;
  if (frame) show(frame);
}
map.onSelect = select;

function begin(next: Setting): void {
  setting = next;
  frame = null;
  selected = map.selected = null;
  map.setUp(next);
  find("#empty").hidden = true;
  find("#mode").textContent = next.live ? "Live simulation" : "Recording";
  seek.hidden = next.live;
  seek.max = String(next.duration_s);
  truth.checked = false;
  playButton.disabled = false;
}

function show(next: Frame): void {
  if (!setting) return;
  frame = next;
  map.update(next);
  showAlerts(next, selected, send, select);
  showTrack(
    next.tracks.find((track) => track.track_id === selected),
    new Map(setting.sensors.map((site) => [site.id, site])),
  );
  showSensors(setting, next, send, (sensor) => map.highlight(sensor));
  showConditions(setting, next, send);
  find("#clock").textContent = `${minutes(next.time)} of ${minutes(setting.duration_s)}`;
  playButton.textContent = next.playing ? "Pause" : next.finished ? "Finished" : "Play";
  playButton.disabled = next.finished && setting.live;
  if (document.activeElement !== speed) speed.value = String(next.speed);
  if (document.activeElement !== seek) seek.value = String(next.time);
  find("#truth-banner").hidden = next.truth === null;
  const slow = find("#late");
  slow.hidden = next.late_s < 1;
  slow.textContent = `${next.late_s.toFixed(0)} s behind: this computer is too slow for this speed`;
  if (next.error) tell(`The simulation stopped: ${next.error}`, true);
}

function connect(): void {
  const scheme = location.protocol === "https:" ? "wss" : "ws";
  socket = new WebSocket(`${scheme}://${location.host}/api/live`);
  socket.addEventListener("open", () => (find("#message").hidden = true));
  socket.addEventListener("message", (event: MessageEvent<string>) => {
    const message = JSON.parse(event.data) as Message;
    if (message.type === "setting") begin(message);
    else if (message.type === "frame") show(message);
    else tell(capitalise(message.message));
  });
  socket.addEventListener("close", () => {
    tell("The console has lost the simulator. Check that it is still running. Trying again.", true);
    window.setTimeout(connect, 1500);
  });
}

function capitalise(text: string): string {
  return `${text.charAt(0).toUpperCase()}${text.slice(1)}.`;
}

async function offer(): Promise<void> {
  const [scenarios, recordings] = (await Promise.all(
    ["/api/scenarios", "/api/recordings"].map(async (path) => (await fetch(path)).json()),
  )) as [{ name: string; description: string }[], string[]];
  const group = (label: string, options: [string, string][]) => {
    const element = document.createElement("optgroup");
    element.label = label;
    element.append(
      ...options.map(([value, text]) => {
        const option = make("option", text) as HTMLOptionElement;
        option.value = value;
        return option;
      }),
    );
    return element;
  };
  const before = choice.value;
  choice.replaceChildren(
    group("Simulate live", scenarios.map((s) => [`scenario:${s.name}`, s.description || s.name])),
    group("Show a recording", recordings.map((name) => [`recording:${name}`, name])),
  );
  if (before) choice.value = before;
}

startButton.addEventListener("click", async () => {
  const [kind = "", ...rest] = choice.value.split(":");
  startButton.disabled = true;
  try {
    const answer = await fetch("/api/session", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ [kind]: rest.join(":") }),
    });
    if (!answer.ok) tell(`Could not start: ${JSON.stringify((await answer.json()).detail)}`);
  } catch {
    tell("Could not start: the simulator does not answer.");
  } finally {
    startButton.disabled = false;
  }
  await offer();
});
playButton.addEventListener("click", () => {
  if (frame?.finished) send({ do: "seek", time: 0 });
  send({ do: frame?.playing ? "pause" : "play" });
});
speed.addEventListener("change", () => {
  send({ do: "speed", value: Number(speed.value) });
  speed.blur();
});
seek.addEventListener("change", () => {
  send({ do: "seek", time: Number(seek.value) });
  seek.blur();
});
truth.addEventListener("change", () => send({ do: "truth", shown: truth.checked }));
for (const button of document.querySelectorAll<HTMLButtonElement>("#views button")) {
  button.addEventListener("click", () => map.look(button.dataset["view"] ?? "tilted"));
}
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") select(null);
});

function draw(): void {
  map.render();
  requestAnimationFrame(draw);
}
draw();
connect();
void offer().catch(() => tell("The list of scenarios could not be read.", true));
