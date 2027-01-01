// The live simulation: starts the worker when it is first wanted, and passes on commands.

import type { Message } from "../../console/src/messages";
import type { FromWorker, ToWorker } from "./messages";

export class Engine {
  recordings: string[] = [];
  private worker: Worker | null = null;
  private ready: Promise<void> | null = null;
  private active = false;
  private answer: (problem: string | null) => void = () => {};

  constructor(
    private readonly receive: (message: Message) => void,
    private readonly progress: (text: string) => void,
  ) {}

  async start(wanted: Record<string, string>): Promise<string | null> {
    try {
      await (this.ready ??= this.load());
    } catch (reason) {
      this.worker?.terminate();
      this.worker = this.ready = null;
      return `The live simulation could not start in this browser (${String(reason)}). The recordings still work.`;
    }
    this.active = true;
    return new Promise((answer) => {
      this.answer = answer;
      this.order({ do: "start", wanted: JSON.stringify(wanted) });
    });
  }

  stop(): void {
    this.active = false;
    this.order({ do: "stop" });
  }

  obey(command: Record<string, unknown>): void {
    this.order({ do: "obey", command: JSON.stringify(command) });
  }

  private order(order: ToWorker): void {
    this.worker?.postMessage(order);
  }

  private load(): Promise<void> {
    return new Promise((ready, broken) => {
      this.worker = new Worker(new URL("./worker.ts", import.meta.url), { type: "module" });
      this.worker.addEventListener("error", (event) => broken(event.message || "no worker"));
      this.worker.addEventListener("message", ({ data }: MessageEvent<FromWorker>) => {
        if (data.is === "progress") this.progress(data.text);
        else if (data.is === "ready") ready();
        else if (data.is === "broken") broken(data.reason);
        else if (data.is === "started") {
          this.recordings = data.recordings;
          this.answer(data.problem);
        } else if (this.active) this.receive(data.message); // one may still be on its way after a stop
      });
      this.order({ do: "load", base: new URL(import.meta.env.BASE_URL, location.href).href });
    });
  }
}
