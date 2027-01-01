// Plays a saved run. Python is not needed for this, so it starts at once.

import type { Frame, Message, Setting } from "../../console/src/messages";

export interface Recording {
  setting: Setting;
  frames: Frame[];
}

const FRAME_S = 0.5; // between saved frames; the map carries tracks forward in between
const DRAW_MS = 50;

export async function fetchRecording(name: string): Promise<Recording> {
  const answer = await fetch(`${import.meta.env.BASE_URL}recordings/${name}.json`);
  if (!answer.ok) throw new Error(`The recording ${name} could not be fetched`);
  return (await answer.json()) as Recording;
}

export class Player {
  private recording: Recording | null = null;
  private time = 0;
  private playing = false;
  private speed = 1;
  private truth = false;
  private timer = 0;
  private before = 0;

  constructor(private readonly receive: (message: Message) => void) {}

  start(recording: Recording, { speed = 1, time = 0, playing = true } = {}): void {
    this.stop();
    Object.assign(this, { recording, speed, time, playing, truth: false });
    this.receive(recording.setting);
    this.before = performance.now();
    this.timer = window.setInterval(() => this.tick(), DRAW_MS);
    this.tick();
  }

  stop(): void {
    clearInterval(this.timer);
    this.recording = null;
  }

  obey(command: Record<string, unknown>): void {
    const end = this.recording?.setting.duration_s ?? 0;
    if (command["do"] === "play") this.playing = true;
    else if (command["do"] === "pause") this.playing = false;
    else if (command["do"] === "speed") this.speed = Number(command["value"]);
    else if (command["do"] === "truth") this.truth = Boolean(command["shown"]);
    else if (command["do"] === "seek") this.time = Math.min(Math.max(Number(command["time"]), 0), end);
    else this.receive({ type: "problem", message: "a recording cannot be changed: simulate it live instead" });
  }

  private tick(): void {
    if (!this.recording) return;
    const { frames, setting } = this.recording;
    const now = performance.now();
    if (this.playing) this.time += ((now - this.before) / 1000) * this.speed;
    this.before = now;
    const finished = this.time >= setting.duration_s;
    if (finished) this.time = setting.duration_s;
    const frame = frames[Math.min(Math.floor(this.time / FRAME_S + 1e-6), frames.length - 1)]!;
    this.receive({
      ...frame,
      time: this.time,
      truth: this.truth ? frame.truth : null,
      playing: this.playing && !finished,
      finished,
      speed: this.speed,
      late_s: 0,
      error: null,
    });
  }
}
