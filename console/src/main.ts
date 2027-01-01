// The console on a computer: everything comes from the server that sent this page.

import { openConsole, type Link, type Offer } from "./console";
import type { Message } from "./messages";

let socket: WebSocket | null = null;

const server: Link = {
  open(receive, tell) {
    const connect = () => {
      const scheme = location.protocol === "https:" ? "wss" : "ws";
      socket = new WebSocket(`${scheme}://${location.host}/api/live`);
      socket.addEventListener("open", () => {
        document.querySelector<HTMLElement>("#message")!.hidden = true;
      });
      socket.addEventListener("message", (event: MessageEvent<string>) =>
        receive(JSON.parse(event.data) as Message),
      );
      socket.addEventListener("close", () => {
        tell("The console has lost the simulator. Check that it is still running. Trying again.", true);
        window.setTimeout(connect, 1500);
      });
    };
    connect();
  },

  send(command) {
    if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify(command));
  },

  async start(value) {
    const [kind = "", ...rest] = value.split(":");
    try {
      const answer = await fetch("/api/session", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ [kind]: rest.join(":") }),
      });
      return answer.ok ? null : `Could not start: ${JSON.stringify((await answer.json()).detail)}`;
    } catch {
      return "Could not start: the simulator does not answer.";
    }
  },

  async offer(): Promise<Offer[]> {
    const [scenarios, recordings] = (await Promise.all(
      ["/api/scenarios", "/api/recordings"].map(async (path) => (await fetch(path)).json()),
    )) as [{ name: string; description: string }[], string[]];
    return [
      {
        label: "Simulate live",
        options: scenarios.map((s) => ({ value: `scenario:${s.name}`, text: s.description || s.name })),
      },
      {
        label: "Show a recording",
        options: recordings.map((name) => ({ value: `recording:${name}`, text: name })),
      },
    ];
  },
};

openConsole(server);
