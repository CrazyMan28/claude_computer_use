import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: 'e2e',
  outputDir: 'test-results',
  globalSetup: './e2e/setup.js',
  fullyParallel: true,
  workers: 4,
  timeout: 30_000,
  reporter: 'list',
  // Uses the Chrome that is already installed, so nothing is downloaded.
  use: { baseURL: 'http://127.0.0.1:8899', channel: 'chrome', viewport: { width: 1280, height: 860 } },
  webServer: { command: 'node e2e/serve.js 8899', url: 'http://127.0.0.1:8899/index.html', reuseExistingServer: false },
});
