/**
 * Drive the real mem dashboard and record it.
 *
 * Not a screen recording of the desktop: this opens the app in a Chrome we
 * control, at an exact size, with nothing else on screen — no menu bar, no
 * cursor trails, no other windows — and captures frames straight out of the
 * renderer. The sessions in it are real `claude` processes talking to the real
 * server, so what gets filmed is the product, not a mock of it.
 *
 *   node record.mjs <url> <outdir>
 */
import fs from "node:fs/promises";
import path from "node:path";
import puppeteer from "puppeteer-core";

const URL_ = process.argv[2];
const OUT = process.argv[3] || "./frames";
const CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";

const W = 1920, H = 1080;
const DSF = Number(process.argv[4] || 1);   // 2 = capture at 3840x2160 for sharp punch-ins

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function main() {
  await fs.rm(OUT, { recursive: true, force: true });
  await fs.mkdir(OUT, { recursive: true });

  const browser = await puppeteer.launch({
    executablePath: CHROME,
    headless: true,
    defaultViewport: { width: W, height: H, deviceScaleFactor: DSF },
    args: [
      `--window-size=${W},${H}`,
      "--hide-scrollbars",
      `--force-device-scale-factor=${DSF}`,
      // the orb is a WebGL shader; headless needs to be told it may rasterise
      "--enable-unsafe-swiftshader",
      "--use-gl=angle",
      "--enable-gpu-rasterization",
      "--mute-audio",
      "--force-color-profile=srgb",
      "--font-render-hinting=none",
    ],
  });

  const page = await browser.newPage();
  page.on("console", (m) => { if (m.type() === "error") console.error("  page:", m.text()); });
  await page.goto(URL_, { waitUntil: "networkidle2", timeout: 60000 });

  // Let the clone's TUI finish drawing before a single frame is taken.
  await page.waitForSelector(".pane", { timeout: 30000 });
  await sleep(9000);

  const client = await page.target().createCDPSession();
  let n = 0;
  const timeline = [];
  let last = null;

  client.on("Page.screencastFrame", async ({ data, metadata, sessionId }) => {
    const t = metadata.timestamp;
    const name = `f${String(n++).padStart(5, "0")}.jpg`;
    if (last) timeline.push({ name: last.name, dur: Math.max(0.001, t - last.t) });
    last = { name, t };
    await fs.writeFile(path.join(OUT, name), Buffer.from(data, "base64"));
    try { await client.send("Page.screencastFrameAck", { sessionId }); } catch {}
  });

  const beats = [];
  const beat = (label) => { beats.push({ label, at: Date.now() }); console.log("  ▸", label); };

  await client.send("Page.startScreencast",
    { format: "jpeg", quality: 92, maxWidth: W * DSF, maxHeight: H * DSF, everyNthFrame: 1 });
  const t0 = Date.now();

  // ---- the shot list -------------------------------------------------
  // Each of these is a real action against the real app.

  beat("one clone, standing in the vault");
  await sleep(2600);

  beat("a second session tiles in");
  await page.click("#btn-terminal");
  await sleep(7000);

  // Type into a real session, at human speed, so the pane is doing something
  // rather than sitting at a prompt. A slash command keeps this free: it is
  // the genuine TUI answering, and it spends no tokens to film it.
  beat("type into the session you selected");
  {
    const ps = await page.$$(".pane");
    const target = ps[1];
    await target.$eval(".pane-term", (el) => {
      el.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, clientX: 0, clientY: 0 }));
    });
    await sleep(700);
    for (const ch of "/context") {
      await page.keyboard.type(ch);
      await sleep(85 + Math.random() * 70);
    }
    await sleep(1100);
    await page.keyboard.press("Enter");
    await sleep(4200);
  }

  beat("point the voice at a session");
  const panes = await page.$$(".pane");
  await panes[panes.length - 1].$eval('[data-act="voice"]', (b) => b.click());
  await sleep(3200);

  beat("and hand it back to the clone");
  await panes[panes.length - 1].$eval('[data-act="voice"]', (b) => b.click());
  await sleep(2600);

  beat("what every session already knows");
  await page.evaluate(() => {
    const b = document.querySelector("#btn-more");
    if (b) b.click();
  });
  await sleep(1200);
  await page.evaluate(() => {
    const rows = [...document.querySelectorAll("#cmd-list li, .cmd-row")];
    const r = rows.find((x) => /rules/i.test(x.textContent));
    if (r) r.click();
  });
  await sleep(4200);
  await page.keyboard.press("Escape");
  await sleep(900);

  beat("three different agents, one memory");
  await page.evaluate(() => {
    const t = [...document.querySelectorAll("#agent-tabs button, .agent-tab")];
    if (t[1]) t[1].click();
  });
  await sleep(1800);
  await page.evaluate(() => {
    const t = [...document.querySelectorAll("#agent-tabs button, .agent-tab")];
    if (t[2]) t[2].click();
  });
  await sleep(1800);
  await page.evaluate(() => {
    const t = [...document.querySelectorAll("#agent-tabs button, .agent-tab")];
    if (t[0]) t[0].click();
  });
  await sleep(1600);

  beat("the memory, and what it still owes you");
  await page.evaluate(() => {
    const m = document.querySelector("#meter-mem");
    if (m) m.click();
  });
  await sleep(3800);
  await page.keyboard.press("Escape");
  await sleep(900);

  beat("resting");
  await sleep(2600);

  await client.send("Page.stopScreencast");
  if (last) timeline.push({ name: last.name, dur: 0.08 });
  await browser.close();

  await fs.writeFile(path.join(OUT, "timeline.json"),
    JSON.stringify({ w: W * DSF, h: H * DSF, frames: timeline, beats, seconds: (Date.now() - t0) / 1000 }, null, 1));

  // ffmpeg concat demuxer: real per-frame durations, so nothing drifts.
  const list = timeline.map((f) => `file '${f.name}'\nduration ${f.dur.toFixed(4)}`).join("\n");
  await fs.writeFile(path.join(OUT, "frames.txt"),
    list + `\nfile '${timeline[timeline.length - 1].name}'\n`);

  console.log(`\n${timeline.length} frames · ${((Date.now() - t0) / 1000).toFixed(1)}s`);
}

main().catch((e) => { console.error(e); process.exit(1); });
