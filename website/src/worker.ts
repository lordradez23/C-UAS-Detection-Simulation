// Runs the project's own Python simulator in the background of the page.
// It answers with the same messages as the server of the console on a computer.

import type { Message } from "../../console/src/messages";
import type { FromWorker, ToWorker } from "./messages";

const TICK_MS = 20;
const FRAME_MS = 50;

interface BrowserConsole {
  recordings(): { toJs(): string[]; destroy(): void };
  start(wanted: string): string;
  obey(command: string): string | undefined;
  tick(): void;
  frame(): string | undefined;
}

interface Python {
  loadPackage(names: string[]): Promise<unknown>;
  unpackArchive(data: ArrayBuffer, format: string): void;
  runPython(code: string): unknown;
}

let simulator: BrowserConsole | null = null;
let running = false;

const say = (message: FromWorker) => postMessage(message);
const pass = (text: string) => say({ is: "message", message: JSON.parse(text) as Message });

async function load(base: string): Promise<void> {
  say({ is: "progress", text: "Step 1 of 3: fetching Python" });
  const engine = fetch(`${base}engine.zip`);
  const { loadPyodide } = (await import(/* @vite-ignore */ `${base}python/pyodide.mjs`)) as {
    loadPyodide(options: { indexURL: string }): Promise<Python>;
  };
  const python = await loadPyodide({ indexURL: `${base}python/` });
  say({ is: "progress", text: "Step 2 of 3: fetching the calculation libraries, the largest part" });
  await python.loadPackage(["numpy", "scipy", "pydantic", "pyyaml", "threadpoolctl"]);
  say({ is: "progress", text: "Step 3 of 3: starting the simulator" });
  const answer = await engine;
  if (!answer.ok) throw new Error(`engine.zip: ${answer.status}`);
  python.unpackArchive(await answer.arrayBuffer(), "zip");
  simulator = python.runPython(
    "from cuas.console.browser import BrowserConsole\nBrowserConsole('scenarios', 'runs')",
  ) as BrowserConsole;
  setInterval(() => running && simulator?.tick(), TICK_MS);
  setInterval(() => {
    const frame = running && simulator?.frame();
    if (frame) pass(frame);
  }, FRAME_MS);
  say({ is: "ready" });
}

function start(wanted: string): void {
  if (!simulator) return;
  const answer = simulator.start(wanted);
  const message = JSON.parse(answer) as Message;
  const problem = message.type === "problem" ? message.message : null;
  if (!problem) {
    pass(answer);
    running = true;
  }
  const names = simulator.recordings();
  say({ is: "started", problem, recordings: names.toJs() });
  names.destroy();
}

addEventListener("message", (event: MessageEvent<ToWorker>) => {
  const order = event.data;
  if (order.do === "load") {
    load(order.base).catch((error: unknown) => say({ is: "broken", reason: String(error) }));
  } else if (order.do === "start") start(order.wanted);
  else if (order.do === "stop") running = false;
  else {
    const problem = simulator?.obey(order.command);
    if (problem) pass(problem);
  }
});
