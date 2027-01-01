import { defineConfig } from "@playwright/test";

// The map needs 3D graphics, which these options provide on a computer without a graphics card.
const launchOptions = { args: ["--use-gl=swiftshader", "--enable-unsafe-swiftshader"] };
const computer = { viewport: { width: 1280, height: 800 } };

export default defineConfig({
  testDir: "tests",
  timeout: 90_000,
  workers: 2,
  forbidOnly: !!process.env["CI"],
  reporter: "list",
  use: { baseURL: "http://localhost:4173/" },
  projects: [
    { name: "computer", use: { ...computer, launchOptions } },
    {
      name: "phone",
      use: { viewport: { width: 390, height: 844 }, hasTouch: true, launchOptions },
      testMatch: "pages.spec.ts",
    },
    // The engines of Firefox and Safari. GitHub runs them; here they need `npx playwright install`.
    ...(process.env["CI"] || process.env["ALL_BROWSERS"]
      ? [
          { name: "firefox", use: { ...computer, browserName: "firefox" as const } },
          { name: "safari", use: { ...computer, browserName: "webkit" as const } },
        ]
      : []),
  ],
  webServer: {
    command: "npm run preview",
    url: "http://localhost:4173/",
    reuseExistingServer: !process.env["CI"],
  },
});
