const assert = require("node:assert/strict");
const { spawnSync } = require("node:child_process");
const { readFile, writeFile } = require("node:fs/promises");
const { join } = require("node:path");
const { chromium } = require(process.env.OPENING_DRILL_PLAYWRIGHT || "playwright");

const out = join(__dirname, "out");
const file = name => join(out, name);
const ffmpeg = process.env.OPENING_DRILL_FFMPEG || "/opt/homebrew/bin/ffmpeg";
const ffprobe = process.env.OPENING_DRILL_FFPROBE || "/opt/homebrew/bin/ffprobe";
const speech = process.env.OPENING_DRILL_ESPEAK || "espeak-ng";
const appEnd = 135;
const end = 158;
const editorCues = [
  [135, 141, "In PyCharm, the period test fails because the same menu says NRG head-to-head even when Leviatán is selected."],
  [141, 150, "Change the two menu labels to the shared August 30 cutoff. A note explains that all opponents use the same reference match."],
  [150, end, "Run the test again. It passes for every opponent, including the exported card’s time-window wording."],
];

function run(command, args, options = {}) {
  const result = spawnSync(command, args, { encoding: "utf8", ...options });
  if (result.status !== 0) throw new Error(`${command}: ${result.stderr || result.error || result.status}`);
  return result.stdout;
}

function seconds(value) {
  return value.split(/[:,]/).reduce((total, part, index) => index === 3 ? total + Number(part) / 1000 : total * 60 + Number(part), 0);
}

function timestamp(value) {
  return `00:${String(Math.floor(value / 60)).padStart(2, "0")}:${String(value % 60).padStart(2, "0")},000`;
}

async function overlayCaptions() {
  const browser = await chromium.launch({ args: ["--single-process", "--mute-audio"] });
  try {
    const page = await browser.newPage({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
    await page.setContent(`<!doctype html><html lang="en"><style>
      p { position:fixed; bottom:24px; left:50%; translate:-50% 0; width:1360px; margin:0;
        box-sizing:border-box; background:#08121cf7; border:1px solid #415a6d; border-radius:12px;
        padding:14px 30px 16px; font:600 29px/1.3 system-ui,sans-serif; text-align:center; color:#fff; }
    </style><p></p></html>`);
    for (const [i, [, , caption]] of editorCues.entries()) {
      await page.locator("p").evaluate((node, text) => { node.textContent = text; }, caption);
      await page.screenshot({ path: file(`editor-caption-${i}.png`), omitBackground: true });
    }
  } finally {
    await browser.close();
  }
}

async function assemble() {
  const srt = await readFile(file("app.en.srt"), "utf8");
  const appCues = srt.trim().split("\n\n").map(block => {
    const [, timing, text] = block.split("\n");
    return [...timing.split(" --> ").map(seconds), text];
  });
  assert.equal(appCues.at(-1)[1], appEnd);
  const cues = [...appCues, ...editorCues];
  const speechFiles = [];
  const speechFilters = [];
  for (const [i, [start, finish, caption]] of cues.entries()) {
    const script = caption.replaceAll("Cloud9", "Cloud Nine").replaceAll("NRG", "N R G")
      .replaceAll("11.00", "eleven point zero").replaceAll("0:50", "fifty seconds");
    const wav = file(`voice-${i}.wav`);
    const audio = run(speech, ["-v", "en-us", "-s", "175", "--stdout", script], {
      encoding: "buffer", maxBuffer: 4 * 1024 * 1024,
    });
    await writeFile(wav, audio);
    const duration = Number(run(ffprobe, ["-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", wav]).trim());
    assert.ok(duration > 0 && Number.isFinite(duration));
    const pace = Math.max(1, duration / (finish - start - 0.35));
    assert.ok(pace < 1.3, `Narration for cue ${i + 1} exceeds its time window`);
    speechFiles.push("-i", wav);
    speechFilters.push(`[${5 + i}:a]atempo=${pace.toFixed(3)},adelay=${start * 1000 + 180}:all=1[a${i}]`);
  }

  await overlayCaptions();
  const mix = `${cues.map((_, i) => `[a${i}]`).join("")}amix=inputs=${cues.length}:normalize=0,apad=whole_dur=${end},loudnorm=I=-18:TP=-2:LRA=7[a]`;
  run(ffmpeg, [
    "-v", "error", "-y",
    "-i", file("live-app.mp4"), "-i", join(__dirname, "../evidence/pycharm-edit.mkv"),
    ...editorCues.flatMap((_, i) => ["-i", file(`editor-caption-${i}.png`)]), ...speechFiles,
    "-filter_complex",
    [
      `[0:v]trim=duration=${appEnd},setpts=PTS-STARTPTS,setsar=1[app]`,
      `[1:v]trim=duration=${end - appEnd},setpts=PTS-STARTPTS,fps=30,setsar=1[ide]`,
      "[ide][2:v]overlay=enable='lt(t,6)'[first]",
      "[first][3:v]overlay=enable='gte(t,6)*lt(t,15)'[second]",
      "[second][4:v]overlay=enable='gte(t,15)'[third]",
      "[app][third]concat=n=2:v=1:a=0,format=yuv420p[v]",
      ...speechFilters, mix,
    ].join(";"),
    "-map", "[v]", "-map", "[a]", "-t", String(end),
    "-c:v", "libx264", "-preset", "medium", "-crf", "17",
    "-c:a", "aac", "-ar", "48000", "-b:a", "128k",
    "-movflags", "+faststart", file("opening-drill-build-v4.mp4"),
  ]);
  const captions = cues.map(([start, finish, text], i) =>
    `${i + 1}\n${timestamp(start)} --> ${timestamp(finish)}\n${text}\n`
  ).join("\n");
  await writeFile(file("opening-drill-build-v4.en.srt"), captions);
  console.log(`Assembled ${end} seconds with ${cues.length} caption and narration cues.`);
}

assemble().catch(error => { console.error(error); process.exitCode = 1; });
