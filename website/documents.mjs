// Makes web pages from the Markdown files in docs/, so that there is only one copy of each.

import { mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join, posix } from "node:path";
import { Marked } from "marked";

const ROOT = join(import.meta.dirname, "..");
const OUT = join(import.meta.dirname, "documents");
const SOURCE = "https://github.com/lordradez23/C-UAS-Detection-Simulation/blob/drone-detection-system/";

const GROUPS = [
  ["What was planned", [
    ["docs/01-PRD.md", "requirements", "What is being built, for whom, and what the research claim is"],
    ["docs/02-SRS.md", "specification", "Exactly what it must do, the architecture, the models, and how each requirement is tested"],
    ["docs/03-build-plan.md", "build-plan", "The order of work, and what each phase had to show"],
    ["docs/09-website-plan.md", "website-plan", "How this website was made from the same project"],
  ]],
  ["What was measured", [
    ["docs/results/phase-2/README.md", "radar", "The radar models against theory"],
    ["docs/results/phase-3/README.md", "other-sensors", "Radio, sound and camera against theory"],
    ["docs/results/phase-4/README.md", "fusion", "Combining the sensors"],
    ["docs/results/phase-5/README.md", "classification", "Telling drones from birds, with real radar echoes"],
    ["docs/results/phase-6/README.md", "alerts", "Permission, threat and alerts"],
    ["docs/results/phase-7/README.md", "experiments", "The three hypotheses, failures and wrong assumptions"],
    ["docs/results/phase-8/README.md", "console", "The operator console and its speed"],
  ]],
  ["How it was checked", [
    ["docs/05-verification.md", "verification", "Every requirement: met or missed, and the evidence"],
    ["docs/08-literature-sources.md", "sources", "What was read, and how far each source was checked"],
  ]],
];
const pageOf = new Map(GROUPS.flatMap(([, list]) => list.map(([file, page]) => [file, page])));

const escape = (text) =>
  text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;");

/** The same names for headings as GitHub gives them, so links to a section work in both. */
const slug = (text) =>
  text.toLowerCase().replace(/<[^>]+>/g, "").replace(/&[a-z]+;/g, "").replace(/[^\p{L}\p{N}\s_-]/gu, "").trim().replace(/\s/g, "-");

const page = (title, body, { script = "", description }) => `<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>${title}, drone detection</title>
    <meta name="description" content="${escape(description)}" />
    <link rel="icon" href="data:," />
    <link rel="stylesheet" href="../src/site.css" />
  </head>
  <body>
    <!-- navigation -->
    <main class="document">
${body}
    </main>
    <!-- footer -->
    ${script}
  </body>
</html>
`;

function build(file, description) {
  const seen = new Map();
  let hasDiagram = false;
  let tables = 0;
  const address = (href) => {
    if (/^(https?:|mailto:|#)/.test(href)) return href;
    const [path, anchor] = href.split("#");
    const target = posix.join(dirname(file), path);
    const own = pageOf.get(target);
    if (own) return `./${own}.html${anchor ? `#${anchor}` : ""}`;
    return SOURCE + target + (anchor ? `#${anchor}` : "");
  };
  const marked = new Marked({
    renderer: {
      heading({ tokens, depth }) {
        const html = this.parser.parseInline(tokens);
        const name = slug(html);
        const times = seen.get(name) ?? 0;
        seen.set(name, times + 1);
        return `<h${depth} id="${times ? `${name}-${times}` : name}">${html}</h${depth}>\n`;
      },
      link({ href, title, tokens }) {
        const name = title ? ` title="${escape(title)}"` : "";
        return `<a href="${escape(address(href))}"${name}>${this.parser.parseInline(tokens)}</a>`;
      },
      image({ href, text }) {
        const source = /^https?:/.test(href) ? href : `../../${posix.join(dirname(file), href)}`;
        return `<img src="${escape(source)}" alt="${escape(text)}" loading="lazy" />`;
      },
      code({ text, lang }) {
        if (lang !== "mermaid") return `<pre tabindex="0"><code>${escape(text)}</code></pre>\n`;
        hasDiagram = true;
        return `<pre class="diagram">${escape(text)}</pre>\n`;
      },
    },
  });
  const html = marked
    .parse(readFileSync(join(ROOT, file), "utf8"))
    .replace(/<th([^>]*)><\/th>/g, "<td$1></td>")
    .replaceAll("<table>", () => `<div class="wide" tabindex="0" role="region" aria-label="Table ${++tables}"><table>`)
    .replaceAll("</table>", "</table></div>");
  const title = /<h1[^>]*>(.*?)<\/h1>/s.exec(html)[1].replace(/<[^>]+>/g, "");
  const script = hasDiagram ? '<script type="module" src="../src/diagrams.ts"></script>' : "";
  return { title, text: page(title, html, { script, description }) };
}

rmSync(OUT, { recursive: true, force: true });
mkdirSync(OUT);
const sections = GROUPS.map(([heading, list]) => {
  const items = list.map(([file, name, description]) => {
    const { title, text } = build(file, description);
    writeFileSync(join(OUT, `${name}.html`), text);
    return `<li><a href="./${name}.html">${title}</a><span>${description}</span></li>`;
  });
  return `<h2>${heading}</h2>\n<ul class="index">${items.join("\n")}</ul>`;
});
writeFileSync(
  join(OUT, "index.html"),
  page("Documents", `<h1>Documents</h1>
<p>These pages are made from the files in the project itself, so they are always the current version.</p>
${sections.join("\n")}`, { description: "The plans, measurements and checks behind the project" }),
);
console.log(`${pageOf.size} documents`);
