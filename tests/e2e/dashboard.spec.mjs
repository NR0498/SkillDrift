import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    window.SKILLDRIFT_API_BASE = "";
  });
});

test("loads live stats, system status drawer, self-hosted fonts, filters, and zero overflow", async ({
  page,
}) => {
  const externalFontRequests = [];
  page.on("request", (req) => {
    const url = req.url();
    if (url.includes("fonts.googleapis.com") || url.includes("fonts.gstatic.com")) {
      externalFontRequests.push(url);
    }
  });

  await page.goto("/");
  await expect(page.locator("#intro-video")).toBeVisible();
  await expect(page.locator("#intro-play-toggle")).toBeVisible();
  await expect(page.locator("#total-records")).toHaveText("25");
  await expect(page.locator("#rising-skills")).toHaveText("2");
  await expect(page.locator("#declining-skills")).toHaveText("1");
  await expect(page.locator("#provenance-banner")).toBeHidden();
  expect(externalFontRequests).toEqual([]);

  // Open System Status drawer via Data sources button & verify all 5 pre-connected providers
  await expect(page.locator("#settings-dialog")).toHaveCount(0);
  await page.locator("#sources-button").click();
  await expect(page.locator("#system-status-panel")).toBeVisible();
  await expect(page.locator("#sys-db")).toHaveText("ok");
  for (const provider of ["remoteok", "remotive", "arbeitnow", "himalayas", "jobicy"]) {
    await expect(page.locator("#sys-sources")).toContainText(provider);
  }
  await page.locator("#health-pill").click();
  await expect(page.locator("#system-status-panel")).toBeHidden();

  // Filter tabs + instant skill search input
  await page.getByRole("tab", { name: /^Declining/ }).click();
  await expect(page.locator(".trend-card")).toHaveCount(1);
  await expect(page.locator(".trend-card .skill-name").first()).toHaveText("docker");

  await page.getByRole("tab", { name: /^All/ }).click();
  await expect(page.locator(".trend-card")).toHaveCount(4);

  await page.locator("#skill-filter").fill("py");
  await expect(page.locator(".trend-card")).toHaveCount(1);
  await expect(page.locator(".trend-card .skill-name").first()).toHaveText("python");
  await page.locator("#skill-filter").fill("");
  await expect(page.locator(".trend-card")).toHaveCount(4);

  // Zero horizontal overflow check across desktop and mobile
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth
  );
  expect(overflow).toBe(false);
});

test("opens skill detail SVG chart, switches lookback window, syncs URL, and restores on reload", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.locator(".trend-card")).toHaveCount(4);

  await page.locator('[data-skill="python"]').click();
  const dialog = page.locator("#skill-dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog.locator("svg.trend-svg")).toBeVisible();
  await expect(page).toHaveURL(/\?.*skill=python/);
  await expect(page).toHaveTitle(/Python Job Demand Trend/);

  // Switch rolling window via 7d tab
  const windowReq = page.waitForResponse((res) =>
    res.url().includes("/skills/python?window_days=7")
  );
  await dialog.locator('[data-window="7"]').click();
  await windowReq;
  await expect(dialog.locator('[data-window="7"]')).toHaveClass(/is-active/);

  // Reload should automatically restore the deep-linked skill modal
  await page.reload();
  await expect(dialog).toBeVisible();
  await expect(dialog.locator("svg.trend-svg")).toBeVisible();

  await page.locator("#close-skill-dialog").click();
  await expect(dialog).toBeHidden();
  await expect(page).toHaveTitle("SkillDrift — Tech Skill Demand Tracker");
});

test("compares two skills side by side with overlay SVG chart", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator(".trend-card")).toHaveCount(4);

  await page.locator('[data-compare="python,react"]').click();
  await expect(page.locator("#compare-output")).toBeVisible();
  await expect(page.locator("#compare-chart svg.trend-svg")).toBeVisible();
  await expect(page).toHaveURL(/compare=python%2Creact/);
});

test("searches with pagination, clear button, and neutralizes javascript: XSS URLs", async ({
  page,
}) => {
  await page.goto("/");
  // Search across all locations to exercise multi-page pagination over all 25 seeded jobs
  await page.locator("#location-input").fill("");
  await page.locator("#query").fill("python");
  await page.locator("#search-button").click();

  await expect(page.locator(".result-card")).toHaveCount(20);
  await expect(page.locator("#search-pagination")).toBeVisible();
  await expect(page.locator("#page-info")).toHaveText("Page 1 of 2");
  await expect(page.locator("#clear-search")).toBeVisible();

  // Ensure seeded javascript:alert(1) never renders an executable link
  await expect(page.locator('a[href^="javascript:"]')).toHaveCount(0);

  await page.locator("#next-page").click();
  await expect(page.locator(".result-card")).toHaveCount(5);
  await expect(page.locator("#page-info")).toHaveText("Page 2 of 2");

  await page.locator("#prev-page").click();
  await expect(page.locator(".result-card")).toHaveCount(20);

  await page.locator("#clear-search").click();
  await expect(page.locator("#results-grid")).toBeHidden();
  await expect(page.locator("#clear-search")).toBeHidden();
});

test("filters jobs by current location with local-first ranking and remote toggle", async ({
  page,
}) => {
  await page.goto("/");
  // Local-first Germany + Worldwide remote
  await page.locator('[data-location="Germany"]').click();
  await expect(page.locator(".result-card")).toHaveCount(20);
  await expect(page.locator(".result-card .location-badge").first()).toContainText("Berlin, Germany");
  await expect(page).toHaveURL(/location=Germany/);

  // Toggle off "Include worldwide remote" -> strictly 3 local Berlin jobs
  await page.locator("#include-remote").uncheck();
  await expect(page.locator(".result-card")).toHaveCount(3);
  await expect(page.locator(".result-card .location-badge").first()).toContainText("Berlin, Germany");
  await expect(page).toHaveURL(/include_remote=false/);

  // Re-check remote and verify Near Me / Use my location button updates filter
  await page.locator("#include-remote").check();
  await page.locator("#detect-location-btn").click();
  await expect(page.locator("#location-input")).not.toHaveValue("");
  await expect(page.locator(".result-card").first()).toBeVisible();
});

test("passes WCAG 2.1 AA automated accessibility audit (axe-core)", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator(".trend-card")).toHaveCount(4);

  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .analyze();

  const seriousOrCritical = results.violations.filter((v) =>
    ["serious", "critical"].includes(v.impact)
  );
  expect(seriousOrCritical).toEqual([]);
});

test("meets Core Web Vitals budgets (LCP < 2500ms, CLS < 0.1)", async ({ page }) => {
  await page.addInitScript(() => {
    window.__cwv = { lcp: 0, cls: 0 };
    try {
      new PerformanceObserver((list) => {
        const entries = list.getEntries();
        const last = entries[entries.length - 1];
        if (last) window.__cwv.lcp = last.startTime;
      }).observe({ type: "largest-contentful-paint", buffered: true });
      new PerformanceObserver((list) => {
        for (const entry of list.getEntries()) {
          if (!entry.hadRecentInput) window.__cwv.cls += entry.value;
        }
      }).observe({ type: "layout-shift", buffered: true });
    } catch {
      // Observer unsupported.
    }
  });

  await page.goto("/");
  await expect(page.locator(".trend-card")).toHaveCount(4);
  await page.waitForTimeout(300);

  const metrics = await page.evaluate(() => window.__cwv);
  expect(metrics.lcp).toBeLessThan(2500);
  expect(metrics.cls).toBeLessThan(0.1);
});
