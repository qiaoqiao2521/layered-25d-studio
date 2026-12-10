"use strict";
const Fs = require("node:fs");
const Path = require("node:path");
const Assert = require("node:assert/strict");
const URL = require("node:url");

const htmlPath = process.argv[2];
const outDir = process.argv[3] || Path.dirname(htmlPath);
const playwrightPath = process.env.PLAYWRIGHT_PATH || "playwright";
const chromeBin = process.env.CHROME_BIN || "/usr/bin/google-chrome";

if (!htmlPath) {
  console.error("Usage: node test_inspector.cjs <inspector.html> [qa_dir]");
  process.exit(2);
}

const { chromium } = require(playwrightPath);

async function main() {
  Fs.mkdirSync(outDir, { recursive: true });
  const browser = await chromium.launch({
    executablePath: chromeBin,
    headless: true,
    args: [
      "--disable-dev-shm-usage",
      "--use-gl=angle",
      "--use-angle=swiftshader",
      "--enable-webgl",
      "--ignore-gpu-blocklist",
      "--host-resolver-rules=MAP * ~NOTFOUND",
    ],
  });
  try {
    const context = await browser.newContext({
      offline: true,
      viewport: { width: 1360, height: 900 },
    });
    const external = [];
    const errors = [];
    await context.route(/^(?:https?|wss?):/i, route => {
      external.push(route.request().url());
      return route.abort("internetdisconnected");
    });
    const page = await context.newPage();
    page.on("pageerror", err => errors.push(err.message));
    page.on("console", msg => {
      if (msg.type() === "error") errors.push(msg.text());
    });

    await page.goto(URL.pathToFileURL(Path.resolve(htmlPath)).href, { waitUntil: "load" });
    await page.waitForFunction(() => window.DepthNormalInspector?.().ready === true);
    await page.waitForFunction(() => window.DepthNormalInspector().frames >= 3);

    const init = await page.evaluate(() => window.DepthNormalInspector());
    Assert.equal(init.ready, true);
    Assert.equal(init.flashlight, true);
    Assert.equal(external.length, 0);
    Assert.equal(errors.length, 0, JSON.stringify(errors));

    const box = await page.locator("#stage-frame").boundingBox();
    await page.mouse.move(box.x + box.width * 0.78, box.y + box.height * 0.34, { steps: 5 });
    await page.waitForTimeout(250);
    const tilted = await page.evaluate(() => window.DepthNormalInspector());
    Assert.ok(Math.abs(tilted.yaw) > 1.0, `Expected tilt yaw > 1 deg, got ${tilted.yaw}`);
    await page.screenshot({ path: Path.join(outDir, "inspector_01_final_tilt.jpg"), type: "jpeg", quality: 92 });

    await page.keyboard.press("5");
    await page.waitForTimeout(220);
    const split = await page.evaluate(() => window.DepthNormalInspector());
    Assert.equal(split.modeName, "SPLIT");
    await page.screenshot({ path: Path.join(outDir, "inspector_02_split.jpg"), type: "jpeg", quality: 92 });

    await page.keyboard.press("4");
    await page.waitForTimeout(220);
    const nrm = await page.evaluate(() => window.DepthNormalInspector());
    Assert.equal(nrm.modeName, "NORMAL");
    await page.screenshot({ path: Path.join(outDir, "inspector_03_normal.jpg"), type: "jpeg", quality: 92 });

    await page.keyboard.press("f");
    await page.waitForTimeout(80);
    const flashOff = await page.evaluate(() => window.DepthNormalInspector());
    Assert.equal(flashOff.flashlight, false);

    if (init.backend === "webgl2") {
      await page.keyboard.press("1");
      await page.keyboard.press("e");
      Assert.equal(await page.evaluate(() => window.DepthNormalInspector().risk), true);
      await page.keyboard.press("e");
      await page.locator('#lights [data-light="1"]').click();
      Assert.equal(await page.evaluate(() => window.DepthNormalInspector().lightMode), 1);
      await page.locator('#lights [data-light="2"]').click();
      Assert.equal(await page.evaluate(() => window.DepthNormalInspector().lightMode), 2);
    }
    const report = {
      pass: true,
      html: Path.resolve(htmlPath),
      backend: init.backend,
      dimensions: [init.width, init.height],
      tilt_yaw_deg: Number(tilted.yaw.toFixed(3)),
      external_requests: external.length,
      console_errors: errors.length,
    };
    Fs.writeFileSync(Path.join(outDir, "inspector_offline_report.json"), JSON.stringify(report, null, 2) + "\n");
    console.log("PASS inspector offline check:", JSON.stringify(report));
  } finally {
    await browser.close();
  }
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
