// The console's page. It does not know where its data comes from: a link tells it.

import "@fontsource/b612/400.css";
import "@fontsource/b612/700.css";
import "./style.css";
import { ChartMap } from "./map";
import type { Frame, Message, Setting } from "./messages";
import { find, make, minutes, showAlerts, showConditions, showSensors, showTrack } from "./panels";

export interface Offer {
  label: string;
  options: { value: string; text: string }[];
}

/** Where a page gets its picture from: the simulator's server, or the page itself. */
export interface Link {
  /** Calls back with every message from now on. */
  open(receive: (message: Message) => void, tell: (text: string, lasting?: boolean) => void): void;
  offer(): Promise<Offer[]>;
  /** Returns what went wrong, if anything. */
  start(value: string): Promise<string | null>;
  send(command: Record<string, unknown>): void;
}

export interface Console {
  start(value: string): Promise<void>;
  tell(text: string, lasting?: boolean): void;
}

export function openConsole(link: Link, started: (setting: Setting) => void = () => {}): Console {
  const map = new ChartMap(find("#map"), find("#labels"));
  let setting: Setting | null = null;
  let frame: Frame | null = null;
  let selected: number | null = null;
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

  const send = (command: Record<string, unknown>) => link.send(command);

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
    started(next);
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

  function capitalise(text: string): string {
    return `${text.charAt(0).toUpperCase()}${text.slice(1)}.`;
  }

  async function offer(): Promise<void> {
    const before = choice.value;
    choice.replaceChildren(
      ...(await link.offer()).map(({ label, options }) => {
        const group = document.createElement("optgroup");
        group.label = label;
        group.append(
          ...options.map(({ value, text }) => {
            const option = make("option", text) as HTMLOptionElement;
            option.value = value;
            return option;
          }),
        );
        return group;
      }),
    );
    if (before) choice.value = before;
  }

  async function start(value: string): Promise<void> {
    startButton.disabled = true;
    if (!choice.options.length) await offer();
    choice.value = value;
    try {
      const problem = await link.start(value);
      if (problem) tell(problem);
    } finally {
      startButton.disabled = false;
    }
    await offer();
  }

  startButton.addEventListener("click", () => void start(choice.value));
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
  link.open((message) => {
    if (message.type === "setting") begin(message);
    else if (message.type === "frame") show(message);
    else tell(capitalise(message.message));
  }, tell);
  void offer().catch(() => tell("The list of scenarios could not be read.", true));
  return { start, tell };
}
