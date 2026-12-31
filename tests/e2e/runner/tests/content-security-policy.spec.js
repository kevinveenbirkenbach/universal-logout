const { test, expect } = require("@playwright/test");
const fs = require("fs");

const CONDUCTOR = required("LOGOUT_HTTPS");
const OK_HOST = required("SWEPT_OK");
const FAILING_HOST = required("SWEPT_FAILING");
const README_FILE = required("README");

function required(name) {
  const value = process.env[name];
  if (!value) {
    throw new Error(`${name} is not set: add it to the runner in tests/e2e/docker-compose.yml`);
  }
  return value;
}

/**
 * @param {string} hosts - what connect-src allows instead of the example hosts
 * @returns {string} the value of the header
 */
function documentedPolicy(hosts) {
  const [, policy] = fs
    .readFileSync(README_FILE, "utf8")
    .match(/^Content-Security-Policy: (.*connect-src .*)$/m);
  return policy.replace(/connect-src [^;]+/, `connect-src ${hosts}`);
}

/**
 * @param {import("@playwright/test").Page} page - the page to open it in
 * @param {string} policy - the value of the Content-Security-Policy header
 * @returns {Promise<() => Promise<string[]>>} reads what the policy blocked so far, one directive per block
 */
async function sweepBehind(page, policy) {
  await page.addInitScript(() => {
    window.__blocked = [];
    document.addEventListener("securitypolicyviolation", (event) =>
      window.__blocked.push(event.effectiveDirective),
    );
  });
  await page.route(`${CONDUCTOR}/`, (route) =>
    route.continue({ headers: { ...route.request().headers(), "x-test-policy": policy } }),
  );
  const response = await page.goto(`${CONDUCTOR}/`, { waitUntil: "load" });
  expect(response.headers()["content-security-policy"]).toBe(policy);
  await expect(page.locator(".status-success, .status-failure")).toHaveCount(2, {
    timeout: 30_000,
  });
  return () => page.evaluate(() => window.__blocked);
}

test.describe("content security policy", () => {
  test.use({ ignoreHTTPSErrors: true });

  test("the policy of the README blocks nothing the sign-out needs", async ({ page }) => {
    const blocked = await sweepBehind(page, documentedPolicy(`${OK_HOST} ${FAILING_HOST}`));

    expect(await blocked()).toEqual([]);
    await expect(page.locator("#status-0")).toHaveClass(/status-success/);
  });

  test("the same policy without the logout domains blocks the sign-out", async ({ page }) => {
    const blocked = await sweepBehind(page, documentedPolicy("'self'"));

    await expect.poll(blocked).toEqual(["connect-src", "connect-src"]);
    await expect(page.locator("#status-0")).toHaveClass(/status-failure/);
  });
});
