import { defineConfig } from "@playwright/test";

// The map needs 3D graphics, which these options provide on a computer without a graphics card.
const launchOptions = { args: ["--use-gl=swiftshader", "--enable-unsafe-swiftshader"] };

export default defineConfig({
  testDir: "tests",
  timeout: 90_000,
  workers: 2,
  forbidOnly: !!process.env["CI"],
  reporter: "list",
  use: { baseURL: "http://localhost:4173/", launchOptions },
  projects: [
    { name: "computer", use: { viewport: { width: 1280, height: 800 } } },
    { name: "phone", use: { viewport: { width: 390, height: 844 }, hasTouch: true }, testMatch: "pages.spec.ts" },
  ],
  webServer: {
    command: "npm run preview",
    url: "http://localhost:4173/",
    reuseExistingServer: !process.env["CI"],
  },
});
