// Everything around the map: alerts, the selected track, sensors and conditions.

import { statusOf } from "./map";
import type { Frame, SensorSite, Setting, Track, Weather } from "./messages";

type Send = (command: Record<string, unknown>) => void;

export function find<T extends HTMLElement>(selector: string): T {
  const element = document.querySelector<T>(selector);
  if (!element) throw new Error(`the page has no ${selector}`);
  return element;
}

export function make(tag: string, text = "", kind = ""): HTMLElement {
  const element = document.createElement(tag);
  element.textContent = text;
  if (kind) element.className = kind;
  return element;
}

export function minutes(seconds: number): string {
  const whole = Math.floor(seconds);
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
}

function capital(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Replaces the content only when it changed, so that buttons can be clicked and focused. */
function refresh(holder: HTMLElement, key: string, build: () => Node[]): void {
  if (holder.dataset["key"] === key) return;
  holder.dataset["key"] = key;
  holder.replaceChildren(...build());
}

const WINDS = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"];

/** Where a track is now, as seen from the protected site. */
function whereabouts(track: Track): string {
  const [east, north] = track.state;
  const wind = WINDS[(Math.round(Math.atan2(east, north) / (Math.PI / 4)) + 8) % 8];
  return `${(Math.hypot(east, north) / 1000).toFixed(1)} km ${wind}`;
}

// The same marks as on the map, so that an alert and its drone are easy to match.
const MARK = {
  unauthorised: "M10 1 L19 18 L1 18 Z",
  undetermined: "M10 1 L19 10 L10 19 L1 10 Z",
  authorised: "M10 2.5 A7.5 7.5 0 1 0 10.01 2.5 Z",
  none: "M10 5 A5 5 0 1 0 10.01 5 Z",
};

function mark(status: keyof typeof MARK): SVGSVGElement {
  const space = "http://www.w3.org/2000/svg";
  const picture = document.createElementNS(space, "svg");
  picture.setAttribute("viewBox", "0 0 20 20");
  picture.setAttribute("aria-hidden", "true");
  picture.setAttribute("class", `mark ${status}`);
  const path = document.createElementNS(space, "path");
  path.setAttribute("d", MARK[status]);
  picture.append(path);
  return picture;
}

export function showAlerts(
  frame: Frame,
  selected: number | null,
  send: Send,
  select: (track: number) => void,
): void {
  const status = new Map(frame.tracks.map((track) => [track.track_id, statusOf(track)]));
  const key = JSON.stringify([
    frame.alerts.map((a) => [a.alert_id, a.level, a.state, a.reasons.slice(0, 2), status.get(a.track_id)]),
    selected,
  ]);
  const holder = find("#alerts");
  refresh(holder, key, () => {
    if (!frame.alerts.length) return [make("li", "None. Nothing is judged to be an unauthorised drone.", "none")];
    return frame.alerts.map((alert) => {
      const item = make("li", "", `alert ${alert.level} ${alert.state}`);
      if (alert.track_id === selected) item.classList.add("chosen");
      const head = make("button", "", "head");
      // The later reasons are figures that go out of date; the last line and the track panel have them live.
      const why = make("span", "", "why");
      const reasons = alert.reasons.slice(0, 2).map((reason) => ` ${capital(reason)}.`);
      why.append(make("strong", `${capital(alert.level)} threat.`), ...reasons);
      head.append(
        mark(status.get(alert.track_id) ?? "none"),
        make("strong", `Track ${alert.track_id}`),
        make("span", `since ${minutes(alert.raised_at)}`, "when"),
        why,
      );
      head.addEventListener("click", () => select(alert.track_id));
      const place = make("span", "", "place");
      place.dataset["track"] = String(alert.track_id);
      place.setAttribute("aria-live", "off"); // it changes every second
      item.append(head, place);
      if (alert.state === "open") {
        const button = make("button", "Acknowledge");
        button.addEventListener("click", () =>
          send({ do: "acknowledge", alert_id: alert.alert_id }),
        );
        item.append(button);
      } else item.append(make("span", capital(alert.state), "when"));
      return item;
    });
  });
  for (const place of holder.querySelectorAll<HTMLElement>(".place")) {
    const track = frame.tracks.find((each) => String(each.track_id) === place.dataset["track"]);
    const text = track ? whereabouts(track) : "Not followed now";
    if (place.textContent !== text) place.textContent = text;
  }
}

const FACTOR = {
  presence: "Being there",
  zone: "Zone it is in",
  time: "Time to the boundary",
  heading: "Heading for the site",
} as Record<string, string>;

export function showTrack(track: Track | undefined, sites: Map<string, SensorSite>): void {
  const panel = find("#track-panel");
  panel.hidden = !track;
  if (!track) return;
  const chance = (value: number) => `${Math.round(100 * value)}%`;
  const assessment = track.assessment;
  const verdict = assessment?.authorisation
    ? `${capital(assessment.authorisation)}. ${capital(assessment.reason)}.`
    : "Not judged to be a drone.";
  const [x, y, z, vx, vy, vz] = track.state;
  const facts: [string, string][] = [
    ["Distance", `${(Math.hypot(x, y) / 1000).toFixed(2)} km`],
    ["Height", `${z.toFixed(0)} m`],
    ["Speed", `${Math.hypot(vx, vy, vz).toFixed(0)} m/s`],
    [
      "Reaches critical zone",
      assessment?.time_to_boundary_s == null
        ? "Not approaching"
        : assessment.time_to_boundary_s === 0
          ? "Inside it now"
          : `In ${assessment.time_to_boundary_s.toFixed(0)} s`,
    ],
    ["Transmitting", track.emission == null ? "Not estimated" : `${chance(track.emission)} likely`],
    ["Says it is", assessment?.claimed_id ?? "Nothing heard"],
    ["Seen by", track.sensor_ids.map((id) => SENSOR_NAME[sites.get(id)?.kind ?? "radar"]).join(", ")],
  ];
  const list = make("dl");
  for (const [name, value] of facts) list.append(make("dt", name), make("dd", value));

  const bars = make("div", "", "bars");
  const bar = (name: string, value: number) => {
    const row = make("div", "", "bar");
    const fill = make("i");
    fill.style.setProperty("--share", String(Math.min(value, 1)));
    row.append(make("span", name), fill, make("b", chance(value)));
    return row;
  };
  bars.append(
    ...(["drone", "bird", "aircraft", "unknown"] as const).map((name) =>
      bar(capital(name), track.class_probabilities[name]),
    ),
  );
  const threat = make("div", "", "bars");
  if (assessment) {
    for (const [name, value] of Object.entries(assessment.contributions)) {
      threat.append(bar(FACTOR[name] ?? capital(name), value));
    }
  }
  panel.replaceChildren(
    make("h2", `Track ${track.track_id}`),
    make("p", verdict, `verdict ${assessment?.authorisation ?? ""}`),
    list,
    make("h3", "What it is"),
    bars,
    ...(assessment
      ? [make("h3", `Threat score ${chance(assessment.score)}, made up of`), threat]
      : []),
  );
}

export const SENSOR_NAME: Record<SensorSite["kind"], string> = {
  radar: "Radar",
  rf: "Radio receiver",
  acoustic: "Microphones",
  eo_ir: "Camera",
  remote_id: "Identity receiver",
};

export function showSensors(
  setting: Setting,
  frame: Frame,
  send: Send,
  highlight: (sensor: string | null) => void,
): void {
  const health = new Map(frame.sensors.map((sensor) => [sensor.sensor_id, sensor.health]));
  const key = JSON.stringify([setting.session, [...health]]);
  refresh(find("#sensors"), key, () =>
    setting.sensors.map((site) => {
      const state = health.get(site.id);
      const failed = state === "failed";
      const item = make("li", "", failed ? "failed" : "");
      const reach = site.coverage_m >= 1000 ? `${site.coverage_m / 1000} km` : `${site.coverage_m} m`;
      item.append(
        make("strong", SENSOR_NAME[site.kind]),
        make("span", failed ? "Failed" : state ? `Working, to ${reach}` : "Not heard yet"),
      );
      if (setting.live) {
        const button = make("button", failed ? "Repair" : "Switch off");
        button.setAttribute("aria-label", `${button.textContent}: ${SENSOR_NAME[site.kind]}`);
        button.addEventListener("click", () =>
          send(
            failed
              ? { do: "repair", sensor: site.id }
              : { do: "fault", sensor: site.id, failed: true },
          ),
        );
        item.append(button);
      }
      item.addEventListener("pointerenter", () => highlight(site.id));
      item.addEventListener("pointerleave", () => highlight(null));
      item.addEventListener("focusin", () => highlight(site.id));
      item.addEventListener("focusout", () => highlight(null));
      return item;
    }),
  );
}

const CLEAR: Weather = {
  rain_mm_h: 0,
  visibility_m: 10000,
  wind_mps: [0, 0],
  ambient_noise_db: 45,
  daylight: 1,
};
const WEATHER: Record<string, Weather> = {
  Clear: CLEAR,
  "Heavy rain": { ...CLEAR, rain_mm_h: 25, ambient_noise_db: 55 },
  Fog: { ...CLEAR, visibility_m: 300 },
  "Strong wind": { ...CLEAR, wind_mps: [12, 0] },
  Night: { ...CLEAR, daylight: 0 },
};
const SILENCE = {
  emission: "Work out if it is silent",
  absence: "Assume it is gone",
  ignored: "Ignore the silence",
};

function choices(
  holder: HTMLElement,
  names: [string, boolean, Record<string, unknown>][],
  live: boolean,
  send: Send,
): void {
  const key = JSON.stringify([names.map(([name, on]) => [name, on]), live]);
  refresh(holder, key, () =>
    names.map(([name, on, command]) => {
      const button = make("button", name) as HTMLButtonElement;
      button.setAttribute("aria-pressed", String(on));
      button.disabled = !live;
      button.addEventListener("click", () => send(command));
      return button;
    }),
  );
}

export function showConditions(setting: Setting, frame: Frame, send: Send): void {
  const same = (a: Weather) =>
    (Object.keys(CLEAR) as (keyof Weather)[]).every(
      (name) => JSON.stringify(a[name]) === JSON.stringify(frame.weather[name]),
    );
  choices(
    find("#weather"),
    Object.entries(WEATHER).map(([name, weather]) => [name, same(weather), { do: "weather", weather }]),
    setting.live,
    send,
  );
  choices(
    find("#silence"),
    Object.entries(SILENCE).map(([meaning, name]) => [
      name,
      frame.rf_silence === meaning,
      { do: "rf_silence", meaning },
    ]),
    setting.live,
    send,
  );
}
