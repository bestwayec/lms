import { defineConfig } from '@playwright/test';

/**
 * Real Django → React journeys (no API mocks). Defaults to Django on 127.0.0.1:8000.
 * Use LMS_DJANGO_URL for another API port and LMS_E2E_BASE_URL for an existing
 * preview server. Configure Django with config.settings.e2e and seed_e2e_journey. See
 * docs/GRANDEC_NEXT_PROGRESS.md "Real E2E" for the exact commands.
 */
const previewUrl = process.env.LMS_E2E_BASE_URL;
const baseURL = previewUrl || 'http://127.0.0.1:5173';

export default defineConfig({
  testDir: './e2e/real',
  workers: 1,
  fullyParallel: false,
  expect: { timeout: 15_000 },
  timeout: 180_000,
  use: {
    baseURL,
    trace: 'off',
    launchOptions: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE } : {},
  },
  webServer: previewUrl ? undefined : {
    command: 'npm run dev -- --host 127.0.0.1',
    url: baseURL,
    reuseExistingServer: true,
  },
});
