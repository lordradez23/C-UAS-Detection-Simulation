// Every page: it opens without errors, fits the screen, can be used by everyone, and its links work.

import { existsSync, readdirSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const SITE = resolve(import.meta.dirname, "../dist");
const ROOT = resolve(import.meta.dirname, "../..");
const pages = ["", "documents"].flatMap((folder) =>
  readdirSync(join(SITE, folder))
    .filter((name) => name.endsWith(".html"))
    .map((name) => join(folder, name)),
);

for (const page of pages) {
  test(`${page} opens, fits and is accessible`, async ({ page: tab }) => {
    const problems: string[] = [];
    tab.on("pageerror", (error) => problems.push(error.message));
    tab.on("console", (message) => message.type() === "error" && problems.push(message.text()));
    tab.on("response", (answer) => answer.status() >= 400 && problems.push(answer.url()));
    await tab.goto(page);
    await expect(tab.locator("h1")).toHaveCount(1);
    if (await tab.locator(".diagram").count()) {
      await expect(tab.locator(".diagram svg")).toHaveCount(await tab.locator(".diagram").count());
    }
    if (page === "index.html") await expect(tab.locator("#watching output")).toContainText("found");
    if (page === "simulation.html") await expect(tab.locator("#mode")).toHaveText("Recording");
    const tooWide = await tab.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    expect(tooWide).toBeLessThanOrEqual(0);
    // Diagrams are drawn by a library and described in the text around them.
    // Names of places and tracks float over the map, so their background cannot be computed.
    const { violations } = await new AxeBuilder({ page: tab }).exclude(".diagram").exclude("#labels").analyze();
    expect(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(", ")}`)).toEqual([]);
    expect(problems).toEqual([]);
  });
}

test("every link within the site leads somewhere", () => {
  const ids = (html: string) => new Set([...html.matchAll(/ id="([^"]+)"/g)].map(([, id]) => id));
  const broken: string[] = [];
  for (const page of pages) {
    const html = readFileSync(join(SITE, page), "utf8");
    for (const [, link = ""] of html.matchAll(/(?:href|src)="([^"]+)"/g)) {
      if (/^(https?:|data:)/.test(link)) continue;
      const [path = "", anchor] = link.split("#");
      const target = path ? join(SITE, dirname(page), path) : join(SITE, page);
      if (!existsSync(target)) broken.push(`${page}: ${link}`);
      else if (anchor && !ids(readFileSync(target, "utf8")).has(anchor)) broken.push(`${page}: ${link}`);
    }
    // Links to the source must name files that the repository has.
    for (const [, path = ""] of html.matchAll(/blob\/drone-detection-system\/([^"#]+)/g)) {
      if (!existsSync(join(ROOT, path))) broken.push(`${page}: ${path} in the repository`);
    }
  }
  expect(broken).toEqual([]);
});

test("every measured number on the pages is one that the project reports", () => {
  const readme = readFileSync(join(ROOT, "README.md"), "utf8");
  const unknown: string[] = [];
  for (const page of pages.filter((name) => !name.startsWith("documents"))) {
    const text = readFileSync(join(SITE, page), "utf8")
      .replace(/<svg.*?<\/svg>|<nav.*?<\/nav>|<style.*?<\/style>/gs, "")
      .replace(/<[^>]+>/g, " ");
    for (const [number] of text.matchAll(/\d+\.\d+|\d+(?=%)/g)) {
      if (!new RegExp(`(?<![\\d.])${number.replace(".", "\\.")}(?![\\d])`).test(readme)) {
        unknown.push(`${page}: ${number}`);
      }
    }
  }
  expect(unknown).toEqual([]);
});
