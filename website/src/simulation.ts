// The simulation page: the console of the project, fed by recordings or by Python in the page.

import "./simulation.css";
import { openConsole, type Link, type Offer } from "../../console/src/console";
import type { Message, Setting } from "../../console/src/messages";
import { Engine } from "./engine";
import { fetchRecording, Player } from "./recording";

const FIRST = "s8-authorised-and-false";

let receive: (message: Message) => void = () => {};
let tell: (text: string, lasting?: boolean) => void = () => {};
const player = new Player((message) => receive(message));
const engine = new Engine((message) => receive(message), (text) => tell(`${text}.`, true));
let live = false;

const listed = fetch(`${import.meta.env.BASE_URL}recordings/index.json`).then(
  (answer) => answer.json() as Promise<{ name: string; description: string }[]>,
);

const link: Link = {
  open(next, teller) {
    [receive, tell] = [next, teller];
  },

  async offer(): Promise<Offer[]> {
    const scenarios = await listed;
    const options = (kind: string) =>
      scenarios.map(({ name, description }) => ({ value: `${kind}:${name}`, text: description }));
    const offer: Offer[] = [
      { label: "Watch a recording", options: options("saved") },
      { label: "Simulate live in this browser", options: options("scenario") },
    ];
    if (engine.recordings.length) {
      offer.push({
        label: "Your own live runs",
        options: engine.recordings.map((name) => ({
          value: `recording:${name}`,
          text: name.replace("live/", ""),
        })),
      });
    }
    return offer;
  },

  async start(value) {
    const [kind = "", name = ""] = value.split(/:(.*)/s);
    if (kind === "saved") {
      try {
        const recording = await fetchRecording(name);
        engine.stop();
        live = false;
        player.start(recording);
        return null;
      } catch (error) {
        return `${error instanceof Error ? error.message : String(error)}. Check the connection and try again.`;
      }
    }
    const problem = await engine.start({ [kind]: name });
    if (!problem) {
      player.stop();
      live = true;
      document.querySelector<HTMLElement>("#message")!.hidden = true;
    }
    return problem;
  },

  send(command) {
    if (live) engine.obey(command);
    else player.obey(command);
  },
};

const hint = document.querySelector<HTMLElement>("#hint")!;
const goLive = document.querySelector<HTMLButtonElement>("#go-live")!;
let shown: Setting | null = null; // until then the button is hidden: it would not know what to start

const page = openConsole(link, (setting) => {
  shown = setting;
  hint.hidden = setting.live;
});
goLive.addEventListener("click", async () => {
  if (!shown) return;
  const name = goLive.textContent;
  goLive.disabled = true;
  goLive.textContent = "Starting";
  await page.start(`scenario:${shown.name}`);
  goLive.disabled = false;
  goLive.textContent = name;
});

const wanted = new URLSearchParams(location.search).get("scenario");
void listed.then(
  (scenarios) => page.start(`saved:${scenarios.find(({ name }) => name === wanted)?.name ?? FIRST}`),
  () => page.tell("The list of scenarios could not be fetched. Check the connection and reload.", true),
);
