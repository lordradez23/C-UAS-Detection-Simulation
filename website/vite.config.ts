import { readdirSync, readFileSync } from "node:fs";
import { dirname, relative, resolve } from "node:path";
import { defineConfig, type Plugin } from "vite";

const here = import.meta.dirname;
const PAGES = [
  ["index.html", "Home"],
  ["simulation.html", "Simulation"],
  ["how-it-works.html", "How it works"],
  ["results.html", "Results"],
  ["how-it-was-built.html", "How it was built"],
  ["documents/index.html", "Documents"],
] as const;
const SOURCE = "https://github.com/lordradez23/C-UAS-Detection-Simulation";

/** Fills in the parts that pages share, and takes the console from its own page. */
function shared(): Plugin {
  return {
    name: "shared-parts",
    transformIndexHtml: {
      order: "pre",
      handler(html, { filename }) {
        const page = relative(here, filename).replaceAll("\\", "/");
        const up = relative(dirname(filename), here).replaceAll("\\", "/") || ".";
        const links = PAGES.map(([path, name]) => {
          const current =
            path === page
              ? ' aria-current="page"'
              : path === "documents/index.html" && page.startsWith("documents/")
                ? ' aria-current="true"'
                : "";
          return `<li><a href="${up}/${path}"${current}>${name}</a></li>`;
        }).join("");
        const console = readFileSync(resolve(here, "../console/index.html"), "utf8");
        const body = console
          .slice(console.indexOf('<header id="bar">'), console.indexOf("<script"))
          .replace("Choose a scenario above and press Start.", "Fetching the recording.")
          .replace("<aside>", `${HINT}\n<aside>`);
        return html
          .replace("<!-- navigation -->", `<nav class="site" aria-label="Site"><a class="name" href="${up}/index.html">Drone detection</a>
            <button popovertarget="menu">Menu</button><ul id="menu" popover>${links}</ul></nav>`)
          .replace("</title>", '</title>\n    <meta name="theme-color" content="#1b2a33" />')
          .replace("<!-- console -->", body)
          .replace("<!-- footer -->", FOOTER);
      },
    },
  };
}

const HINT = `<div id="hint" hidden><button id="go-live">Simulate this live</button>
  <p>This is a recording. Live, you can switch sensors off and change the weather. The first time
  downloads about 35 MB.</p></div>`;

const FOOTER = `<footer class="site"><p>Final-year project: Design and Simulation of an Unauthorized
  UAV/Drone Detection System for Restricted Airspace Environments.</p>
  <p>It only detects. There is no jamming, spoofing or interception.
  <a href="${SOURCE}">Source code</a></p></footer>`;

const pages = ["", "documents/"].flatMap((folder) =>
  readdirSync(resolve(here, folder || "."))
    .filter((name) => name.endsWith(".html"))
    .map((name) => resolve(here, folder, name)),
);

// Every address is relative, so the site works in any folder of any server.
export default defineConfig({
  base: "./",
  // The typeface comes with the console, whose files these pages share.
  resolve: { alias: { "@fontsource/b612": resolve(here, "../console/node_modules/@fontsource/b612") } },
  plugins: [shared()],
  build: {
    rollupOptions: { input: pages },
    chunkSizeWarningLimit: 900,
    assetsInlineLimit: 0,
  },
  worker: { format: "es" },
  server: { fs: { allow: [".."] } },
});
