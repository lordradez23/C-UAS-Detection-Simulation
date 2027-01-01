// The simulation page: recordings at once, and the real simulator in the browser.

import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test, type Page } from "@playwright/test";

const saved = (name: string) =>
  JSON.parse(readFileSync(resolve(import.meta.dirname, `../dist/recordings/${name}.json`), "utf8")) as {
    frames: { time: number; alerts: { raised_at: number; track_id: number }[] }[];
  };
const seconds = async (page: Page) => {
  const [minutes = "0", rest = "0"] = (await page.locator("#clock").innerText()).split(" ")[0]!.split(":");
  return Number(minutes) * 60 + Number(rest);
};
const choose = async (page: Page, value: string) => {
  await page.locator("#choice").selectOption(value);
  await page.getByRole("button", { name: "Start", exact: true }).click();
};

test("a recording plays, pauses, jumps and cannot be changed", async ({ page }) => {
  const fetched: string[] = [];
  page.on("request", (request) => fetched.push(request.url()));
  await page.goto("simulation.html?scenario=s7-five-drones");
  await expect(page.locator("#choice")).toHaveValue("saved:s7-five-drones");
  await expect.poll(() => seconds(page)).toBeGreaterThan(0);
  await page.getByRole("button", { name: "Pause" }).click();
  await page.locator("#seek").fill("100");
  await expect(page.locator("#clock")).toHaveText("1:40 of 2:30");
  await expect(page.locator("#alerts .alert")).toHaveCount(5);
  await page.locator("#alerts .head").first().click();
  await expect(page.locator("#track-panel")).toContainText("Distance");
  await expect(page.locator("#truth-banner")).toBeHidden();
  await page.getByLabel("Show true positions").check();
  await expect(page.locator("#truth-banner")).toBeVisible();
  await page.getByRole("button", { name: "Acknowledge" }).first().click();
  await expect(page.locator("#message")).toContainText("simulate it live");
  await expect(page.getByRole("button", { name: "Fog" })).toBeDisabled();
  expect(fetched.filter((url) => url.includes("/python/"))).toEqual([]);
});

test("every scenario has a recording", async ({ page }) => {
  await page.goto("simulation.html");
  const values = await page
    .locator('#choice option[value^="saved:"]')
    .evaluateAll((all) => all.map((option) => (option as HTMLOptionElement).value));
  expect(values).toHaveLength(8);
  for (const value of values) {
    await choose(page, value);
    await expect(page.locator("#choice")).toHaveValue(value);
    await expect.poll(() => seconds(page)).toBeGreaterThan(0);
  }
});

test("the simulator runs in the browser, obeys, and agrees with the computer", async ({ page }) => {
  await page.goto("simulation.html?scenario=s7-five-drones");
  await page.getByRole("button", { name: "Simulate this live" }).click();
  await expect(page.locator("#mode")).toHaveText("Live simulation", { timeout: 60_000 });
  await expect(page.locator("#hint")).toBeHidden();
  await page.locator("#speed").selectOption("5");

  // The first alert must come at the same moment, on the same track, as on a computer.
  const first = page.locator("#alerts .alert .head").first();
  await expect(first).toBeVisible({ timeout: 40_000 });
  const { raised_at, track_id } = saved("s7-five-drones").frames.flatMap((frame) => frame.alerts)[0]!;
  await expect(first).toContainText(`Track ${track_id}`);
  await expect(first).toContainText(`since 0:${String(Math.floor(raised_at)).padStart(2, "0")}`);

  await page.getByRole("button", { name: "Switch off: Radar" }).click();
  await expect(page.locator("#sensors .failed")).toContainText("Radar");
  await page.getByRole("button", { name: "Fog" }).click();
  await expect(page.getByRole("button", { name: "Fog" })).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Repair: Radar" }).click();
  await expect(page.locator("#sensors .failed")).toHaveCount(0);

  // A live run can be watched again, and a recording still works afterwards.
  await choose(page, await page.locator('#choice option[value^="recording:"]').first().getAttribute("value") ?? "");
  await expect(page.locator("#mode")).toHaveText("Recording");
  await choose(page, "saved:s2-fast-low");
  await expect(page.locator("#clock")).toContainText("of");
  await expect(page.locator("#choice")).toHaveValue("saved:s2-fast-low");
});

test("going live before the recording has arrived cannot start another scenario", async ({ page }) => {
  let release = () => {};
  const held = new Promise<void>((done) => (release = done));
  await page.route("**/recordings/s7-five-drones.json", async (route) => {
    await held;
    await route.continue();
  });
  await page.goto("simulation.html?scenario=s7-five-drones");
  await expect(page.locator("#choice")).toHaveValue("saved:s7-five-drones");
  await expect(page.locator("#go-live")).toBeHidden();
  release();
  await expect(page.locator("#go-live")).toBeVisible();
});
