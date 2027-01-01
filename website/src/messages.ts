// Between the simulation page and the worker that runs Python.

import type { Message } from "../../console/src/messages";

export type ToWorker =
  | { do: "load"; base: string }
  | { do: "start"; wanted: string }
  | { do: "obey"; command: string }
  | { do: "stop" };

export type FromWorker =
  | { is: "progress"; text: string }
  | { is: "ready" }
  | { is: "broken"; reason: string }
  | { is: "started"; problem: string | null; recordings: string[] }
  | { is: "message"; message: Message };
