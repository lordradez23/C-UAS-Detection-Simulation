// The site on every kind of screen: nothing is cut off, fingers can hit what they aim at,
// and the map and the alerts can be seen together.

import { expect, test, type Page } from "@playwright/test";

const screens = {
  "small phone": [320, 568],
  phone: [390, 844],
  "phone on its side": [844, 390],
  "small phone on its side": [667, 375],
  tablet: [768, 1024],
  "tablet on its side": [1024, 768],
  laptop: [1366, 768],
  "large screen": [2560, 1440],
} as const;

const playing = async (page: Page) => {
  await page.goto("simulation.html?scenario=s7-five-drones");
  await expect(page.locator("#mode")).toHaveText("Recording");
  await page.locator("#seek").fill("60");
  await expect(page.locator("#alerts .alert")).toHaveCount(4);
};

for (const [name, [width, height]] of Object.entries(screens)) {
  const touch = width < 1100;
  test.describe(name, () => {
    test.use({ viewport: { width, height }, hasTouch: touch });

    test("the simulation fits and can be used", async ({ page }) => {
      await playing(page);
      const { sideways, small } = await page.evaluate(() => ({
        sideways: document.documentElement.scrollWidth - innerWidth,
        small: [...document.querySelectorAll<HTMLElement>("button, select, #examiner")]
          .filter((item) => item.checkVisibility() && !item.closest("#labels"))
          .filter((item) => item.getBoundingClientRect().height < 44)
          .map((item) => item.textContent),
      }));
      expect(sideways).toBeLessThanOrEqual(0);
      if (touch) expect(small).toEqual([]);

      // Nothing on the bar or on the map lies outside the screen or over something else.
      const boxes = await page.evaluate(() =>
        ["#choice", "#start", "#play", "#speed", "#seek", "#clock", "#views", "#examiner"].map((name) => {
          const { left, right, top, bottom } = document.querySelector(name)!.getBoundingClientRect();
          return { name, left, right, top, bottom };
        }),
      );
      for (const box of boxes) {
        expect(box.left, box.name).toBeGreaterThanOrEqual(0);
        expect(box.right, box.name).toBeLessThanOrEqual(width);
      }
      const ground = (await page.locator("#map").boundingBox())!;
      for (const box of boxes.slice(6)) expect(box.top, `${box.name} on the map`).toBeGreaterThanOrEqual(ground.y + ground.height);
      const bar = boxes.slice(0, 6);
      for (const [i, a] of bar.entries()) {
        for (const b of bar.slice(i + 1)) {
          const apart = a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top;
          expect(apart, `${a.name} and ${b.name}`).toBe(true);
        }
      }
    });

    test("the map stays in sight of the last control", async ({ page }) => {
      await playing(page);
      await page.locator("#silence button").last().scrollIntoViewIfNeeded();
      await expect(page.locator("#silence button").last()).toBeInViewport({ ratio: 1 });
      const map = (await page.locator("#map").boundingBox())!;
      const seen = Math.min(map.y + map.height, height) - Math.max(map.y, 0);
      expect(seen).toBeGreaterThan(Math.min(200, 0.5 * height));
    });

    test("the home page shows its title and its first button whole", async ({ page }) => {
      await page.goto("index.html");
      await expect(page.locator("#watching output")).toContainText("found");
      const first = page.getByRole("link", { name: "Open the simulation" });
      if (height > width || width > 700) await expect(page.locator("h1")).toBeInViewport({ ratio: 1 });
      await first.scrollIntoViewIfNeeded();
      await expect(first).toBeInViewport({ ratio: 1 });
    });
  });
}

test.describe("on a phone", () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

  test("the menu opens, closes and leads on", async ({ page }) => {
    await page.goto("index.html");
    const link = page.locator("nav.site").getByRole("link", { name: "Results" });
    await expect(link).toBeHidden();
    await page.getByRole("button", { name: "Menu" }).tap();
    await expect(link).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(link).toBeHidden();
    await page.getByRole("button", { name: "Menu" }).tap();
    await link.tap();
    await expect(page).toHaveURL(/results/);
  });

  test("tables become lists, and charts keep a readable size", async ({ page }) => {
    await page.goto("results.html");
    const row = page.locator("tbody tr").first();
    const [target, result] = [row.locator("td").nth(0), row.locator("td").nth(1)];
    expect((await result.boundingBox())!.y).toBeGreaterThan((await target.boundingBox())!.y);
    expect(await result.evaluate((cell) => getComputedStyle(cell, "::before").content)).toBe('"Result"');
    await expect(page.getByRole("table")).toBeVisible();
    await expect(page.getByRole("cell", { name: "99.7% of 385 runs" })).toBeVisible();
    expect((await page.locator(".chart img").first().boundingBox())!.width).toBeGreaterThan(600);
  });

  test("labels of tracks stay on the map", async ({ page }) => {
    await playing(page);
    const outside = await page.locator("#labels .track.unauthorised:visible").evaluateAll((all) =>
      all.filter((label) => {
        const { left, right } = label.getBoundingClientRect();
        return left < 0 || right > innerWidth;
      }).length,
    );
    expect(outside).toBe(0);
  });
});

test("on an upright tablet the title does not cover the map", async ({ page }) => {
  await page.setViewportSize({ width: 820, height: 1180 });
  await page.goto("index.html");
  const map = (await page.locator("#map").boundingBox())!;
  expect((await page.locator(".title-block").boundingBox())!.y).toBeGreaterThanOrEqual(map.y + map.height - 1);
});

test("without 3D graphics the alerts and controls still work", async ({ page }) => {
  const problems: string[] = [];
  page.on("console", (message) => message.type() === "error" && problems.push(message.text()));
  await page.addInitScript(() => {
    const original = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement, kind: string, ...rest: unknown[]) {
      return kind.startsWith("webgl") ? null : Reflect.apply(original, this, [kind, ...rest]);
    } as typeof original;
  });
  await playing(page);
  await expect(page.locator("#no-map")).toBeVisible();
  await page.getByRole("button", { name: "Pause" }).click();
  await expect(page.locator("#play")).toHaveText("Play");
  await page.locator("#alerts .head").first().click();
  await expect(page.locator("#track-panel")).toContainText("Distance");
  expect(problems).toEqual([]);
});
