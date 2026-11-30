import { test, expect } from "@playwright/test";

// Smoke test: Verifies the UI loads, self-onboarding wizard works, and provider portal functions.

test.describe("P2P Platform smoke & provider flow", () => {
  test.beforeEach(async ({ page }) => {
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
    await expect(page.getByText(/Operator|Provider/i).first()).toBeVisible();
  });

  test("switches to Provider portal and shows auth screen", async ({ page }) => {
    await page.getByRole("button", { name: /Switch to Provider Portal/i }).click();
    await expect(page.getByText(/Share your GPU & Earn|Provider Sign In/i).first()).toBeVisible();
    await expect(page.getByLabel("Email address")).toBeVisible();
  });

  test("provider sign up and add device wizard", async ({ page }) => {
    await page.getByRole("button", { name: /Switch to Provider Portal/i }).click();

    // Generate random email
    const email = `test_${Date.now()}@example.com`;
    await page.getByLabel("Email address").fill(email);
    await page.getByLabel(/Password/i).fill("pass12345678");
    await page.getByRole("button", { name: "Create Account" }).click();

    // Now on My Devices page
    await expect(page.getByText("My Compute Devices")).toBeVisible({ timeout: 5000 });
    await expect(page.getByRole("button", { name: /Add Device/i })).toBeVisible();

    // Start Add Device Wizard
    await page.getByRole("button", { name: /Add Device/i }).click();
    await expect(page.getByText("Add Compute Device")).toBeVisible();
    await expect(page.getByText("Choose OS")).toBeVisible();

    // Step 1: Choose Linux
    await page.getByRole("button", { name: /Linux/i }).click();
    await page.getByRole("button", { name: /Next: Check Requirements/i }).click();

    // Step 2: Requirements
    await expect(page.getByText("Hardware & Environment Checklist")).toBeVisible();
    await page.getByRole("button", { name: /Generate Link Code & Continue/i }).click();

    // Step 3: Link code generated
    await expect(page.getByText("Waiting for Connection")).toBeVisible();
    await expect(page.getByText(/Your One-Time Link Code/i)).toBeVisible();
  });
});
