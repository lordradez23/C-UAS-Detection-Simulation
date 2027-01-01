// Draws the diagrams that the documents describe in text.

import mermaid from "mermaid";

mermaid.initialize({
  startOnLoad: false,
  theme: "base",
  themeVariables: {
    fontFamily: '"B612", sans-serif',
    primaryColor: "#ffffff",
    primaryBorderColor: "#1d5fa8",
    primaryTextColor: "#1b2a33",
    lineColor: "#4d5f68",
  },
});
void document.fonts.ready.then(() => mermaid.run({ querySelector: ".diagram" }));
