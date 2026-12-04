const assert = require("node:assert/strict");
const { mkdir, writeFile } = require("node:fs/promises");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { chromium } = require(process.env.OPENING_DRILL_PLAYWRIGHT || "playwright");

const base = process.env.OPENING_DRILL_URL || pathToFileURL(path.join(__dirname, "../public/index.html")).href;
const output = path.join(__dirname, "out");
const dry = process.argv.includes("--dry");

const beats = [
  [0, "For Cloud9 coaches planning next week’s scrims, Opening Drill turns one contact pattern into a ten-round practice plan."],
  [9, "On Lotus 11.00, Cloud9 planted C after 9 of 10 first contacts at C, and 4 of 27 first contacts elsewhere."],
  [20, "The gap is 75.2 percentage points. The 37 located contacts include rounds where Cloud9 never planted."],
  [29, "NRG shows a similar pattern. The uncertainty intervals overlap."],
  [37, "Select C on the diagram. The variant and control end at the same site."],
  [45, "Against NRG, the A-to-C route produced seven plants across four series. Five came by 0:50 remaining."],
  [55, "Assign A-to-C as the variant and C-to-C as the control. The goal for both is a C plant by 0:50 remaining."],
  [66, "In the NRG defense view, filter for a pre-round Shear cast from the C side."],
  [75, "That leaves 32 defense rounds, 27 with a located first contact, and eight C plants in the entire filtered sample."],
  [85, "Leviatán has two equally supported routes. The drill goes on hold and export is disabled."],
  [95, "B/Mid to C planted on time in two of three rounds. Attackers won none of those rounds."],
  [104, "A to C won twice in three rounds, but never planted by 0:50. The card flags the timing trade-off."],
  [115, "Back on NRG, copy the practice plan. It includes the two drills and the evidence for the variant."],
  [126, "Randomize the order in each of five pairs. Count any other site or no plant as a miss."],
];
const appEnd = 135;

function timecode(seconds) {
  const minutes = String(Math.floor(seconds / 60)).padStart(2, "0");
  const rest = String(seconds % 60).padStart(2, "0");
  return `00:${minutes}:${rest},000`;
}

async function capture() {
  const { startRecorder } = await import("./recorder.mjs");
  await mkdir(output, { recursive: true });
  const browser = await chromium.launch({ args: [process.env.OPENING_DRILL_CHROMIUM_DEFAULT ? "" : "--single-process"].filter(Boolean) });
  const context = await browser.newContext({
    viewport: { width: 1920, height: 1080 },
    deviceScaleFactor: 1,
    permissions: ["clipboard-read", "clipboard-write"],
  });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  try {
    await page.goto(base);
    await page.waitForFunction(() => document.querySelector("#local-rate").textContent === "9/10");
    assert.equal(await page.locator("#away-rate").textContent(), "4/27");
    assert.equal(await page.locator("#c-gap").textContent(), "+75.2 pp");

    await page.addStyleTag({ content: `
      body { padding-bottom: 150px; }
      #video-caption { position: fixed; z-index: 10000; bottom: 24px; left: 50%; translate: -50% 0; width: min(1360px, 95vw); margin: 0;
        box-sizing: border-box; background: #08121cf7; border: 1px solid #415a6d; border-radius: 12px; padding: 14px 30px 16px;
        font: 600 29px/1.3 system-ui, sans-serif; text-align: center; color: #fff; pointer-events: none; box-shadow: 0 8px 30px #0008; }
      #video-cursor { width: 23px; height: 23px; border: 2px solid #fff; border-radius: 50%; position: fixed; top: 0; left: 0;
        z-index: 10001; pointer-events: none; background: #632cff33; box-shadow: 0 0 0 4px #6e55dfaa, 0 1px 10px #000;
        translate: -50% -50%; opacity: 0; }
      #video-copy { position: fixed; z-index: 9999; inset: auto 90px 146px auto; width: 740px; padding: 22px 26px;
        color: #eff5ff; background: #0c1722; border: 1px solid #5a788f; border-radius: 12px;
        box-shadow: 0 10px 42px #000a; }
      #video-copy { transform: scale(1.75); transform-origin: bottom right; right: 300px; bottom: 200px; }
      #video-copy h2 { margin: 0 0 12px; }
      #video-copy pre { white-space: pre-wrap; font: 18px/1.4 ui-monospace, monospace; margin: 0; }
    ` });
    await page.evaluate(() => {
      const caption = document.createElement("p");
      caption.id = "video-caption";
      document.body.append(caption);
      const pointer = document.createElement("span");
      pointer.id = "video-cursor";
      document.body.append(pointer);
      window.addEventListener("mousemove", event => {
        pointer.style.opacity = "1";
        pointer.style.transform = `translate(${event.clientX}px, ${event.clientY}px)`;
      });
    });

    const hover = async selector => {
      const item = page.locator(selector).first();
      await item.scrollIntoViewIfNeeded();
      const box = await item.boundingBox();
      assert.ok(box, `Missing capture target ${selector}`);
      await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2, { steps: 8 });
      return item;
    };
    const click = async selector => (await hover(selector)).click();
    const select = async (name, value) => (await hover(`select[name="${name}"]`)).selectOption(value);
    const scroll = selector => page.locator(selector).evaluate(node => {
      window.scrollTo({ top: node.getBoundingClientRect().top + window.scrollY - 55, behavior: "smooth" });
    });
    const seen = async (selector, phrase) => {
      await page.waitForFunction(([query, text]) => document.querySelector(query)?.textContent.includes(text), [selector, phrase]);
    };
    const resetZoom = () => page.locator("main").evaluate(main => {
      main.style.removeProperty("transform");
      main.style.removeProperty("transform-origin");
    });
    const zoom = (selector, top = 135) => page.locator(selector).first().evaluate((target, top) => {
      const main = document.querySelector("main");
      const container = main.getBoundingClientRect();
      const box = target.getBoundingClientRect();
      const scale = 1.75;
      const x = (innerWidth - box.width * scale) / 2 - container.left - (box.left - container.left) * scale;
      const y = top - container.top - (box.top - container.top) * scale;
      main.style.transformOrigin = "0 0";
      main.style.transform = `translate(${x}px, ${y}px) scale(${scale})`;
    }, top);
    const pause = ms => page.waitForTimeout(dry ? Math.min(ms, 440) : ms);
    const setCaption = i => page.locator("#video-caption").evaluate((node, text) => { node.textContent = text; }, beats[i][1]);
    const actions = {
      1: async () => { await hover("#local-rate"); await pause(3400); await hover("#away-rate"); },
      2: async () => { await hover("#sample-note"); },
      3: async () => { await click("#compare-button"); await hover("#compare tbody tr:has-text(\"NRG\")"); },
      4: async () => { await click("#compare-button"); await scroll(".workspace"); await pause(450); await click('[data-site="C"]'); },
      5: async () => { await seen("#decision-content", "7 rounds across 4 series"); await hover("#decision-content .evidence"); },
      6: async () => { await hover("#decision-content .variants"); await pause(3600); await hover("#decision-content .pilot"); },
      7: async () => { await select("source", "opponent"); await select("origin", "c"); await seen("#flow-summary", "32"); },
      8: async () => { await seen("#flow-summary", "27"); await seen("#flow-summary", "8"); await hover("#flow-summary"); },
      9: async () => { await select("source", "cloud9"); await select("opponent", "Leviatán Esports"); await seen("#decision-badge", "On hold"); assert.ok(await page.locator("#copy").isDisabled()); await zoom("#decision-content"); },
      10: async () => { await resetZoom(); await click('[data-opening="B/Mid"]'); await seen("#decision-content", "Zero observed wins"); await hover("#decision-content .warning"); await zoom("#decision-content .warning", 390); },
      11: async () => { await resetZoom(); await select("opening", "A"); await seen("#decision-content", "No observed plant by 0:50"); await hover("#decision-content .warning"); await zoom("#decision-content .warning", 340); },
      12: async () => {
        await resetZoom();
        await select("opponent", "NRG");
        await seen("#decision-content", "7 rounds across 4 series");
        await click("#copy");
        await seen("#export-status", "Both drills copied.");
        const copied = await page.evaluate(() => navigator.clipboard.readText());
        assert.match(copied, /Practice A early pressure, finish C/);
        assert.match(copied, /5\/7 plants by 0:50/);
        await pause(1600);
        await page.evaluate(text => {
          const panel = document.createElement("aside");
          panel.id = "video-copy";
          const heading = document.createElement("h2");
          heading.textContent = "Copied drill card · excerpt";
          const body = document.createElement("pre");
          body.textContent = text.split("\n").slice(0, 6).join("\n");
          panel.append(heading, body);
          document.body.append(panel);
        }, copied);
      },
      13: async () => {
        await page.locator("#video-copy").evaluate(node => node.remove());
        await page.evaluate(() => window.scrollTo({ top: 0, behavior: "smooth" }));
        await hover("#c-gap");
      },
    };

    await setCaption(0);
    const recorder = dry ? null : await startRecorder(page);
    for (const [i, [start]] of beats.entries()) {
      if (recorder) await page.waitForTimeout(Math.max(0, start * 1000 - recorder.elapsed() * 1000));
      if (i) {
        await setCaption(i);
        await actions[i]?.();
      }
      assert.equal(await page.locator("#request-error").isVisible(), false);
      if (dry) {
        await pause(300);
        await page.screenshot({ path: path.join(output, `dry-${String(i).padStart(2, "0")}.png`) });
      }
      console.log(`Beat ${i + 1}/${beats.length} verified.`);
    }
    assert.deepEqual(errors, []);
    if (!recorder) return;

    await page.waitForTimeout(Math.max(0, appEnd * 1000 - recorder.elapsed() * 1000));
    const recording = await recorder.stop(path.join(output, "live-app.mp4"), path.join(output, "frames-work/"));
    console.log(JSON.stringify(recording));
    const srt = beats.map(([start, text], i) =>
      `${i + 1}\n${timecode(start)} --> ${timecode(beats[i + 1]?.[0] ?? appEnd)}\n${text}\n`
    ).join("\n");
    await writeFile(path.join(output, "app.en.srt"), srt);
  } finally {
    await browser.close();
  }
}

capture().catch(error => { console.error(error); process.exitCode = 1; });
