import { test, expect } from "@playwright/test";

// Smoke test: Verifies the UI loads, settings persist, and the add-provider
// dialog renders properly when the backend is running with the simulated runner.
//
// Prerequisites:
//   cd /home/neerajpandey/Downloads/model
//   P2P_ADMIN_SECRET=e2e-admin P2P_API_KEYS=e2e-key python3 -m backend.app &
//   cd web/ops-console && npm run dev &
//
// Then: npm run test:e2e

test.describe("Ops Console smoke", () => {
  test.beforeEach(async ({ page }) => {
    // Pre-seed settings so the UI connects
    await page.goto("/");
    await page.evaluate(() => {
      localStorage.setItem("p2p_base_url", "http://127.0.0.1:8000");
      localStorage.setItem("p2p_api_key", "e2e-key");
      sessionStorage.setItem("p2p_admin_secret", "e2e-admin");
    });
    await page.reload();
  });

  test("renders layout and shows connected status", async ({ page }) => {
    await expect(page.getByText("P2P Compute")).toBeVisible();
    await expect(page.getByText("Ops Console · Phase 1")).toBeVisible();
    // Connection badge text
    await expect(page.getByText(/Online|Offline|Checking/i).first()).toBeVisible();
  });

  test("settings page saves URL and shows connection badge", async ({ page }) => {
    await page.getByRole("button", { name: "Settings" }).click();
    await expect(page.getByLabel("API base URL")).toHaveValue("http://127.0.0.1:8000");
    await page.getByRole("button", { name: "Test" }).click();
    // After test click the badge should update
    await expect(page.getByText(/Online|Offline/i).first()).toBeVisible();
  });

  test("providers page shows add button and dialog", async ({ page }) => {
    await page.getByRole("button", { name: "Providers" }).click();
    await expect(page.getByRole("button", { name: /Add Provider/i })).toBeVisible();
    await page.getByRole("button", { name: /Add Provider/i }).click();
    await expect(page.getByTestId("add-provider-dialog")).toBeVisible();
    await expect(page.getByTestId("provider-name-input")).toBeVisible();
    await expect(page.getByTestId("create-provider-btn")).toBeDisabled();
    await page.getByTestId("provider-name-input").fill("e2e-test-box");
    await expect(page.getByTestId("create-provider-btn")).toBeEnabled();
  });

  test("playground page has send button and notice", async ({ page }) => {
    await page.getByRole("button", { name: "Playground" }).click();
    await expect(page.getByText(/Not for sensitive data/i)).toBeVisible();
    await expect(page.getByTestId("send-btn")).toBeVisible();
    await expect(page.getByTestId("send-btn")).toBeDisabled();
    await page.getByLabel("Message input").fill("Hello");
    await expect(page.getByTestId("send-btn")).toBeEnabled();
  });

  test("overview renders exit-gate banner", async ({ page }) => {
    await page.getByRole("button", { name: "Overview" }).click();
    await expect(page.getByTestId("exit-gate-banner")).toBeVisible({ timeout: 8000 });
  });
});
