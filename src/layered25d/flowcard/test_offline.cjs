"use strict";
const Fs = require("node:fs");
const Path = require("node:path");
const Assert = require("node:assert/strict");
const Crypto = require("node:crypto");
const URL = require("node:url");

const htmlFile = process.argv[2];
const qaDir = process.argv[3] || Path.join(Path.dirname(htmlFile), "qa_web");
const playwrightPath = process.env.PLAYWRIGHT_PATH || "playwright";
const chromeBin = process.env.CHROME_BIN || "/usr/bin/google-chrome";

if (!htmlFile) {
  console.error("Usage: node test_offline.cjs <card.html> [qa_dir]");
  process.exit(2);
}

const { chromium } = require(playwrightPath);
const hash = bytes => Crypto.createHash("sha256").update(bytes).digest("hex");
const avgCol = (snap, idx) => snap.grains.reduce((acc, g) => acc + g[idx], 0) / snap.grains.length;

async function attach(browser, opts, href, cpuOnly=false) {
  const ctx = await browser.newContext({ offline: true, ...opts });
  if(cpuOnly) await ctx.addInitScript(()=>{
    const get=HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext=function(type,...args){return type==="webgl2"?null:get.call(this,type,...args)};
  });
  const external = [];
  const errors = [];
  await ctx.route(/^(?:https?|wss?):/i, route => {
    external.push(route.request().url());
    return route.abort("internetdisconnected");
  });
  const page = await ctx.newPage();
  page.on("pageerror", e => errors.push(e.message));
  page.on("console", m => { if (m.type() === "error") errors.push(m.text().slice(0, 220)); });
  await page.goto(href, { waitUntil: "load" });
  if (errors.length) throw new Error(errors[0]);
  await page.waitForFunction(() => window.FlowCardInspect?.().complete === true);
  await page.evaluate(() => document.fonts.ready);
  return { ctx, page, external, errors };
}

async function main() {
  Fs.mkdirSync(qaDir, { recursive: true });
  const href = URL.pathToFileURL(Path.resolve(htmlFile)).href;
  const browser = await chromium.launch({
    executablePath: chromeBin,
    headless: true,
    args: ["--enable-unsafe-swiftshader", "--disable-dev-shm-usage", "--host-resolver-rules=MAP * ~NOTFOUND"],
  });
  try {
    const d = await attach(browser, { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 }, href);
    const p = d.page;
    Assert.equal(await p.evaluate(() => navigator.onLine), false);

    const z0 = await p.evaluate(() => window.FlowCardInspect(true));
    Assert.equal(z0.fluid.faceAlpha,0,"front mica pass must leave eye core clear");
    Assert.equal(z0.fluid.backend,"webgl2","headless software WebGL2 path must compile");
    await p.screenshot({ path: Path.join(qaDir, "01_desktop_front.jpg"), type: "jpeg", quality: 92 });
    await p.waitForFunction(x => window.FlowCardInspect().time > x + 0.52, z0.time);
    const z1 = await p.evaluate(() => window.FlowCardInspect());
    Assert.ok(avgCol(z1, 1) - avgCol(z0, 1) > 4.0, "particles must settle downward under gravity");
    Assert.equal(z0.frontCanvasAlphaAtFace, 0);
    Assert.equal(z1.frontCanvasAlphaAtFace, 0);

    // Exhaustive pixel alpha check inside face exclusion ellipse on front particle canvas
    const faceCheck = await p.evaluate(() => {
      const s = window.FlowCardInspect();
      const q = s.faceGuard;
      const c = document.querySelector("#fore-grains").getContext("2d");
      const R = c.getImageData(0, 0, 630, 880).data;
      let alphaMax = 0, maskedPixels = 0;
      for (let y = 0; y < 880; y++) {
        for (let x = 0; x < 630; x++) {
          if (((x + 0.5 - q.x) / (q.rx - 4)) ** 2 + ((y + 0.5 - q.y) / (q.ry - 4)) ** 2 < 1) {
            alphaMax = Math.max(alphaMax, R[(y * 630 + x) * 4 + 3]);
            maskedPixels++;
          }
        }
      }
      return { alphaMax, maskedPixels };
    });
    Assert.equal(faceCheck.alphaMax, 0, "front fluid canvas must have zero alpha over face guard");
    Assert.ok(faceCheck.maskedPixels > 50000);

    // Mouse tilt + flip + shake + pause
    const box = await p.locator("#scene").boundingBox();
    await p.mouse.move(box.x + box.width * 0.84, box.y + box.height * 0.68, { steps: 4 });
    await p.waitForFunction(() => window.FlowCardInspect().rotation.yaw > 16);
    await p.screenshot({ path: Path.join(qaDir, "02_desktop_tilt.jpg"), type: "jpeg", quality: 92 });

    await p.locator("#scene").focus();
    await p.keyboard.press("Space");
    await p.waitForFunction(() => window.FlowCardInspect().side === "back" && window.FlowCardInspect().rotation.flip > 179);
    await p.screenshot({ path: Path.join(qaDir, "03_desktop_reverse.jpg"), type: "jpeg", quality: 92 });

    await p.locator("#reset").click();
    await p.waitForFunction(() => window.FlowCardInspect().rotation.flip < 1.0);

    const beforeShake = await p.evaluate(() => window.FlowCardInspect());
    await p.locator("#shake").click();
    const afterShake = await p.evaluate(() => window.FlowCardInspect());
    Assert.equal(afterShake.jolts, beforeShake.jolts + 1);
    Assert.ok(avgCol(afterShake, 3) < avgCol(beforeShake, 3) - 45, "shake must lift particles upward");

    await p.locator("#pause").click();
    const pb = await p.evaluate(() => window.FlowCardInspect());
    await p.waitForTimeout(160);
    const pe = await p.evaluate(() => window.FlowCardInspect());
    Assert.equal(pe.paused, true);
    Assert.equal(pe.time, pb.time);
    await p.locator("#pause").click();

    // Mobile layout check (no horizontal overflow)
    const m = await attach(browser, { viewport: { width: 393, height: 852 }, deviceScaleFactor: 1, isMobile: true, hasTouch: true }, href);
    const mobileMetrics = await m.page.evaluate(() => ({
      w: innerWidth,
      scrollW: document.documentElement.scrollWidth,
      cardW: document.querySelector(".mount").getBoundingClientRect().width,
    }));
    Assert.ok(mobileMetrics.scrollW <= mobileMetrics.w, JSON.stringify(mobileMetrics));
    Assert.ok(mobileMetrics.cardW > 220);
    const mobBuf = await m.page.screenshot({ path: Path.join(qaDir, "04_mobile_front.jpg"), type: "jpeg", quality: 92 });

    const fallback=await attach(browser,{viewport:{width:393,height:852}},href,true);
    const cpu=await fallback.page.evaluate(()=>window.FlowCardInspect(true));
    Assert.equal(cpu.fluid.backend,"canvas2d");Assert.equal(cpu.fluid.faceAlpha,0);
    Assert.deepEqual([...d.external,...m.external,...fallback.external],[]);
    Assert.deepEqual([...d.errors,...m.errors,...fallback.errors],[]);
    const report = {
      fluid_backend:z0.fluid.backend,fallback_backend:cpu.fluid.backend,front_mica_eye_alpha:z0.fluid.faceAlpha,
      pass: true,
      html: Path.resolve(htmlFile),
      external_requests: d.external.length + m.external.length,
      console_errors: d.errors.length + m.errors.length,
      face_guard_alpha_max: faceCheck.alphaMax,
      face_guard_pixels: faceCheck.maskedPixels,
      has_blink: z0.hasBlink,
      mobile_metrics: mobileMetrics,
      mobile_screenshot_sha256: hash(mobBuf),
    };
    Fs.writeFileSync(Path.join(qaDir, "flowcard_offline_report.json"), JSON.stringify(report, null, 2) + "\n");
    console.log("PASS flowcard offline check:", JSON.stringify(report));
  } finally {
    await browser.close();
  }
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
