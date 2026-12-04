const assert = require("node:assert/strict");
const { mkdir, readFile } = require("node:fs/promises");
const { join } = require("node:path");
const { pathToFileURL } = require("node:url");
const { chromium } = require(process.env.OPENING_DRILL_PLAYWRIGHT || "playwright");

const fallback = pathToFileURL(join(__dirname, "public", "index.html")).href;
const url = process.env.OPENING_DRILL_PUBLIC_URL || fallback;

async function check(browser, width, height, output) {
  const context = await browser.newContext({
    viewport: { width, height },
    permissions: ["clipboard-read", "clipboard-write"],
    acceptDownloads: true,
    offline: url.startsWith("file:"),
  });
  try {
    const page = await context.newPage();
    const remote = [];
    const errors = [];
    page.on("request", request => {
      if (/^https?:/.test(request.url()) && request.url() !== url) remote.push(request.url());
    });
    page.on("pageerror", error => errors.push(error.message));

    const content = id => page.locator(`#${id}`).textContent();
    const shown = async (id, phrase) => {
      await page.waitForFunction(([key, text]) =>
        document.getElementById(key)?.textContent.includes(text), [id, phrase]);
    };
    const select = (name, value) => page.locator(`select[name="${name}"]`).selectOption(value);
    const capture = (name, fullPage = false) => output && page.screenshot({
      path: join(output, `${name}-${width}x${height}.png`), fullPage,
    });

    const downloadCard = async () => {
      const [download] = await Promise.all([
        page.waitForEvent("download"), page.getByRole("button", { name: "Download .txt" }).click(),
      ]);
      assert.equal(download.suggestedFilename(), "opening-drill-scrim-pair.txt");
      return readFile(await download.path(), "utf8");
    };

    await page.goto(url);
    await shown("local-rate", "9/10");
    assert.equal(await content("away-rate"), "4/27");
    assert.equal(await content("c-gap"), "+75.2 pp");
    assert.equal(await content("c-interval"), "+49.5 to +93.1 pp");
    assert.equal(await content("decision-badge"), "Pair ready");
    assert.match(await content("decision-content"), /7 rounds across 4 series/);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
    assert.ok(await page.locator("#flow-lines").evaluate(canvas =>
      canvas.getContext("2d").getImageData(0, 0, canvas.width, canvas.height).data.some(byte => byte !== 0)));
    await capture("public-first");
    const nrgCard = await downloadCard();
    assert.match(nrgCard.split("\n")[0], /\| Seed: [0-9]+$/);
    assert.deepEqual([...nrgCard.matchAll(/^Pair (\d+)$/gm)].map(match => Number(match[1])), [1, 2, 3, 4, 5]);
    const assignments = [...nrgCard.matchAll(/^  Round (\d+): (.+)$/gm)];
    assert.deepEqual(assignments.map(match => Number(match[1])), [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]);
    for (let i = 0; i < assignments.length; i += 2) {
      assert.deepEqual(new Set(assignments.slice(i, i + 2).map(match => match[2])),
        new Set(["Variant A→C", "Control C→C"]));
    }
    assert.equal([...nrgCard.matchAll(/^  Record R\d+:/gm)].length, 10);
    assert.equal(await downloadCard(), nrgCard);
    await page.locator("#compare-button").click();
    assert.match(await content("compare"), /overlapping interval/);
    await page.locator("#compare-button").click();
    await page.locator('[data-site="A"]').click();
    await shown("route-summary", "Into A Site");
    await page.locator('[data-site="C"]').click();
    await shown("route-summary", "Into C Site");
    await select("source", "opponent");
    await select("origin", "c");
    await shown("flow-summary", "32 defense rounds · 27 located first contacts · 8 C Site plants");
    assert.match(await content("flow-scope"), /Scrim selection uses all 67/);
    await capture("public-origin", true);
    await select("origin", "b");
    await shown("flow-summary", "B-side Shear origin observed");
    await select("origin", "without_c");
    await shown("flow-summary", "C-side Shear origin unobserved");
    await select("source", "cloud9");
    assert.ok(await page.locator("#origin-control").isHidden());

    await select("opponent", "Leviatán Esports");
    await shown("decision-content", "Hold the drill");
    assert.ok(await page.locator("#copy").isDisabled());
    assert.ok(await page.locator("#download").isDisabled());
    const tie = page.locator("#decision-content tbody tr");
    const counts = await Promise.all((await tie.all()).map(row => row.locator("th, td").allTextContents()));
    assert.deepEqual(counts, [["A → C", "3", "2/3", "0/3"], ["B/Mid → C", "3", "0/3", "2/3"]]);
    assert.match(await content("period-reference"), /Every opponent uses the Cloud9–NRG Lotus map start on Aug 30, 2025/);
    assert.deepEqual(await page.locator('select[name="period"] option').allTextContents(),
      ["All 11.00", "Before Aug 30 cutoff", "From Aug 30 cutoff"]);
    await capture("public-hold", true);
    await select("period", "late");
    await shown("decision-content", "12 attack rounds across 1 series");
    const holdAdvice = page.locator("#decision-content .escape");
    assert.equal(await holdAdvice.textContent(), "Broaden the series window to look for more support.");
    await select("opening", "A");
    await holdAdvice.getByText("Broaden the series window or choose any opening to look for more support.").waitFor();
    await select("opening", "Any");
    await holdAdvice.getByText("Broaden the series window to look for more support.", { exact: true }).waitFor();
    await page.getByRole("button", { name: "Inspect all 11.00" }).click();
    await shown("decision-content", "equal opponent support");
    await page.getByRole("button", { name: "Inspect B/Mid" }).click();
    await shown("decision-content", "Zero observed wins");
    await select("opening", "A");
    await shown("decision-content", "No observed plant by 0:50");
    await capture("public-warning", true);

    const card = await downloadCard();
    assert.match(card.trim().split("\n").at(-1), /^No observed plant by 0:50: Primary metric: 0\/3/);
    assert.match(card, /^Pair 5$/m);
    await page.getByRole("button", { name: "Copy both drills" }).click();
    await shown("export-status", "Both drills copied.");
    assert.equal(await page.evaluate(() => navigator.clipboard.readText()), card.trimEnd());

    await select("opponent", "Sentinels");
    await select("opening", "Any");
    await shown("decision-content", "Hold the drill");
    assert.ok(await page.locator("#copy").isDisabled());
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
    assert.deepEqual(errors, []);
    assert.deepEqual(remote, []);
    console.log(`${width}×${height}: ${url.startsWith("file:") ? "offline file" : "static HTTP"}, flow, filters, hold, warnings, actual clipboard and .txt, zero external requests.`);
  } finally {
    await context.close();
  }
}

async function main() {
  const output = process.env.OPENING_DRILL_CAPTURES;
  if (output) await mkdir(output, { recursive: true });
  const browser = await chromium.launch();
  try {
    await check(browser, 1920, 1080, output);
    await check(browser, 390, 844, output);
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
