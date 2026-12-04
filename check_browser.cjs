const assert = require("node:assert/strict");
const { mkdir, readFile } = require("node:fs/promises");
const path = require("node:path");

const { chromium } = require(process.env.OPENING_DRILL_PLAYWRIGHT || "playwright");
const output = process.env.OPENING_DRILL_CAPTURES || path.join(__dirname, "captures");
const base = process.env.OPENING_DRILL_URL || "http://127.0.0.1:8772/";
const executablePath = process.env.OPENING_DRILL_CHROME;

async function checkOutcomes(page, state) {
  const rows = page.locator("#site-outcomes table").first().locator("tbody tr");
  const history = state.cloud9_outcomes;
  const ratio = (value, count) => count ? `${value}/${count}` : "—";
  const expected = [
    ["Same-side contact → target plant", history.home_to_site],
    ["Away contact → target plant", history.away_to_site],
    ["Away contact → another site", history.away_to_other_site],
    ["Away contact → no observed plant", history.away_without_plant],
  ].filter(([, sample]) => sample).map(([label, sample]) => [
    label, String(sample.rounds), String(sample.series), ratio(sample.wins, sample.rounds),
    ratio(sample.plants_by_050, sample.rounds),
    [sample.first_kill_attack, sample.first_kill_defense, sample.first_kill_unknown]
      .map(value => value ?? "—").join(" / "),
  ]);
  const actual = await rows.evaluateAll(items => items.map(row => [...row.cells].map(cell => cell.textContent)));
  assert.deepEqual(actual, expected, `Site outcomes differs from API (${state.focus} Site)`);
}

async function run(browser) {
  const results = [];
  await mkdir(output, { recursive: true });
  const initial = await (await fetch(new URL("/api/state", base))).json();
  const synthetic = initial.mode === "synthetic";
  const prefix = synthetic ? "synthetic" : "opening-drill";
  const browserContext = await browser.newContext({
    deviceScaleFactor: 1, permissions: ["clipboard-read", "clipboard-write"],
  });
  const page = await browserContext.newPage();
  const errors = [];
  const network = [];
  page.on("pageerror", error => errors.push(error.message));
  page.on("request", request => network.push(request.url()));
  for (const viewport of [{ width: 1920, height: 1080 }, { width: 390, height: 844 }]) {
    await page.setViewportSize(viewport);
    const timings = [];
    for (let load = 0; load < 3; load++) {
      await page.goto(base);
      await page.waitForFunction(() => document.querySelector("#c-gap").textContent !== "—");
      const outcome = await page.evaluate(() => {
        const targets = ["local-rate", "away-rate", "c-gap", "c-interval"].map(id => {
          const element = document.getElementById(id);
          const box = element.getBoundingClientRect();
          const style = getComputedStyle(element);
          return {
            text: element.textContent,
            inViewport: box.x >= 0 && box.right <= innerWidth && box.y >= 0 && box.bottom <= innerHeight,
            fontSize: parseFloat(style.fontSize),
            visible: element.checkVisibility({ opacityProperty: true, visibilityProperty: true }),
          };
        });
        return { elapsed: Math.round(performance.now()), targets, width: document.documentElement.scrollWidth };
      });
      if (!synthetic) {
        assert.deepEqual(outcome.targets.map(item => item.text), ["9/10", "4/27", "+75.2 pp", "+49.5 to +93.1 pp"]);
      } else {
        assert.match(await page.locator(".header-context").innerText(), /Synthetic demo · fictional rounds/);
      }
      assert(outcome.targets.every(item => item.inViewport && item.visible && item.fontSize >= 14));
      assert.equal(outcome.width, viewport.width);
      assert(outcome.elapsed <= 10000);
      timings.push(outcome.elapsed);
    }
    await page.screenshot({ path: path.join(output, `${prefix}-${viewport.width}x${viewport.height}.png`) });
    if (viewport.width === 390) {
      await page.screenshot({ path: path.join(output, `${prefix}-390-full.png`), fullPage: true });
    }
    const change = async (name, value) => {
      const response = page.waitForResponse(candidate => candidate.url().includes("/api/state?") && candidate.ok());
      await page.locator(`select[name="${name}"]`).selectOption(value);
      return (await response).json();
    };
    const summary = page.getByText("Site outcomes & diagram method", { exact: true });
    const tapSite = async site => {
      const response = page.waitForResponse(candidate => candidate.url().includes("/api/state?") && candidate.ok());
      await page.getByRole("button", { name: new RegExp(`^${site} Site, `) }).click();
      const state = await (await response).json();
      await page.locator("#route-summary").getByText(`Into ${site} Site`).waitFor();
      return state;
    };
    await summary.click();
    await checkOutcomes(page, initial);
    if (viewport.width === 1920) {
      const tableFits = await page.locator("#site-outcomes .table-scroll").first()
        .evaluate(node => node.scrollWidth === node.clientWidth);
      assert(tableFits, "Site outcome table should fit on desktop");
    }
    if (viewport.width === 1920 && !synthetic) {
      await page.locator("#site-outcomes").scrollIntoViewIfNeeded();
      await page.screenshot({ path: path.join(output, "opening-drill-first-kill-1920x1080.png") });
    }
    if (viewport.width === 1920) {
      for (const period of ["all", "pre", "late"]) {
        if (period !== "all") await change("period", period);
        for (const site of ["A", "B", "C"]) await checkOutcomes(page, await tapSite(site));
      }
      await page.route("**/api/state?*", async route => {
        const response = await route.fetch();
        const json = await response.json();
        delete json.cloud9_outcomes.home_to_site.first_kill_attack;
        await route.fulfill({ response, json });
      }, { times: 1 });
      const missing = await tapSite("B");
      await checkOutcomes(page, missing);
      assert.match(await page.locator("#site-outcomes tbody tr").first().innerText(), /— \/ [0-9]+ \/ [0-9]+/);
      await change("period", "all");
    }
    await summary.click();
    const content = page.locator("#decision-content");
    await content.getByText("A → C", { exact: true }).waitFor();
    await content.getByText("C → C", { exact: true }).waitFor();
    if (!synthetic) {
      await content.getByText("4/7 attack wins", { exact: true }).waitFor();
      await content.getByText("5/7 plants by 0:50", { exact: true }).waitFor();
    }
    await page.locator("#copy").click();
    const copied = await page.evaluate(() => navigator.clipboard.readText());
    if (synthetic) assert.match(copied, /^SYNTHETIC DEMO — fictional rounds/);
    assert.match(copied, /Practice A early pressure, finish C/);
    assert.match(copied, /Control: C early pressure, finish C/);
    assert.match(copied, /Other sites or no plant count as misses/);
    const [download] = await Promise.all([page.waitForEvent("download"), page.locator("#download").click()]);
    assert.equal(download.suggestedFilename(), "opening-drill-scrim-pair.txt");
    const fileResponse = await fetch(download.url());
    assert.equal(fileResponse.status, 200);
    assert.match(fileResponse.headers.get("content-disposition"), /attachment.*opening-drill-scrim-pair.txt/);
    assert.equal(await fileResponse.text(), copied + "\n");
    const downloadFailure = await download.failure();
    if (!downloadFailure) {
      assert.equal(await readFile(await download.path(), "utf8"), copied + "\n");
    } else {
      assert.equal(process.env.OPENING_DRILL_SINGLE_PROCESS, "1", downloadFailure);
      assert.equal(downloadFailure, "canceled");
    }

    await page.locator("#compare-button").click();
    if (!synthetic) assert.match(await page.locator("#compare").innerText(), /20\/30.*19\/30/);
    await page.locator("#compare-button").click();
    await page.getByRole("button", { name: /B Site, / }).click();
    await page.locator("#route-summary").getByText("Into B Site").waitFor();
    assert.equal(await page.locator('[data-site="B"]').getAttribute("aria-pressed"), "true");
    await page.getByRole("button", { name: /C Site, / }).click();
    await page.locator("#route-summary").getByText("Into C Site").waitFor();
    await change("source", "opponent");
    await change("origin", "c");
    if (!synthetic) {
      await page.getByText("32 defense rounds · 27 located first contacts · 8 C Site plants", { exact: false }).waitFor();
      await page.getByText("all 67 NRG defense rounds", { exact: false }).waitFor();
      await page.locator("#route-summary").getByText("A → C · 3 · variant").waitFor();
    }
    assert(await page.locator("#origin-c").isVisible());
    if (viewport.width === 1920) {
      await page.screenshot({ path: path.join(output, `${prefix}-origin-1920x1080.png`) });
    }

    await change("opponent", "Leviatán Esports");
    await content.getByText("Hold the drill").waitFor();
    assert(await page.locator("#copy").isDisabled());
    assert(await page.locator("#download").isDisabled());
    assert.match(await content.innerText(), /A → C.*3.*2\/3.*0\/3/s);
    assert.match(await content.innerText(), /B\/Mid → C.*3.*0\/3.*2\/3/s);
    if (viewport.width === 1920) {
      await page.screenshot({ path: path.join(output, `${prefix}-hold-1920x1080.png`) });
    }
    await content.getByRole("button", { name: "Inspect B/Mid" }).click();
    await content.getByText("Zero observed wins.", { exact: true }).waitFor();
    await content.getByText("Small timing sample.", { exact: true }).waitFor();
    assert.match(await content.innerText(), /Compare A → C \(2\/3 attack wins; 0\/3 by 0:50\)/);
    await page.locator("#copy").click();
    assert.match(await page.evaluate(() => navigator.clipboard.readText()), /Zero observed wins.*0\/3.*A → C \(2\/3/);
    if (viewport.width === 1920) {
      await page.screenshot({ path: path.join(output, `${prefix}-bmid-warning-1920x1080.png`) });
    }
    await change("opening", "A");
    await content.getByText("No observed plant by 0:50.", { exact: true }).waitFor();
    const warning = content.locator(".warning").filter({ hasText: "No observed plant by 0:50" });
    assert.match(await warning.innerText(), /Primary metric: 0\/3 by 0:50/);
    await page.locator("#copy").click();
    const primaryCopy = await page.evaluate(() => navigator.clipboard.readText());
    assert.match(primaryCopy.split("\n").at(-1), /^No observed plant by 0:50: Primary metric: 0\/3/);
    const primaryAttachment = await fetch(new URL("/api/scrim.txt?opponent=Leviat%C3%A1n%20Esports&opening=A", base));
    assert.equal(await primaryAttachment.text(), primaryCopy + "\n");
    if (viewport.width === 1920) {
      await page.screenshot({ path: path.join(output, `${prefix}-primary-warning-1920x1080.png`) });
    }
    await change("opening", "B/Mid");
    await change("opponent", "NRG");
    if (!synthetic) await content.getByText("Head-to-head sensitive.", { exact: true }).waitFor();
    await change("period", "late");
    await content.getByText("Hold the drill").waitFor();
    if (!synthetic) assert.match(await content.innerText(), /12 attack rounds across 1 series/);
    await content.getByRole("button", { name: "Inspect all 11.00" }).click();
    if (!synthetic) await content.getByText("Head-to-head sensitive.", { exact: true }).waitFor();
    await change("opening", "Any");
    await change("opponent", "Sentinels");
    await content.getByText("Closest routes:", { exact: true }).waitFor();
    assert(await page.locator("#copy").isDisabled());
    if (viewport.width === 1920) {
      await page.screenshot({ path: path.join(output, `${prefix}-sentinels-1920x1080.png`) });
    }
    await content.getByRole("button", { name: "Inspect B/Mid" }).click();
    await content.getByText("Hold the drill").waitFor();
    assert.equal(await page.locator('[name="opening"]').inputValue(), "B/Mid");
    assert(await page.locator("#copy").isDisabled());
    assert.deepEqual(errors, []);
    assert(network.every(url => new URL(url).origin === new URL(base).origin));
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), viewport.width);
    results.push({ viewport, ready_ms: timings, default_visible_metrics: 4, browser_errors: errors.length, disk_download: downloadFailure || "passed" });
  }
  await browserContext.close();
  return results;
}

(async () => {
  const browser = await chromium.launch({
    executablePath, headless: true, downloadsPath: process.env.OPENING_DRILL_DOWNLOAD_DIR, args: process.env.OPENING_DRILL_SINGLE_PROCESS ? ["--single-process"] : [],
  });
  try {
    console.log(JSON.stringify({ chromium: browser.version(), runs: await run(browser) }, null, 2));
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
