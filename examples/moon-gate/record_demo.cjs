/* Capture actual standalone inspector output. No screenshots or data mocked. */
const fs = require("node:fs");
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const assert = require("node:assert/strict");
const {chromium} = require(process.env.PLAYWRIGHT_PATH || "playwright");

async function main() {
  const html = path.resolve(process.argv[2]);
  const out = path.resolve(process.argv[3]);
  fs.mkdirSync(out, {recursive:true});
  const browser = await chromium.launch({
    executablePath: process.env.CHROME_BIN || "/usr/bin/google-chrome",
    headless:true,
    args:["--disable-dev-shm-usage","--use-gl=angle","--use-angle=swiftshader",
      "--enable-webgl","--ignore-gpu-blocklist","--enable-unsafe-swiftshader",
      "--host-resolver-rules=MAP * ~NOTFOUND"]
  });
  const ext = [], errors = [], states = [];
  try {
    const ctx = await browser.newContext({offline:true,viewport:{width:1360,height:1160},
      recordVideo:{dir:out,size:{width:1360,height:1160}}});
    await ctx.route(/^(https?|wss?):/i, route => { ext.push(route.request().url()); return route.abort(); });
    const page = await ctx.newPage();
    page.on("pageerror",e=>errors.push(e.message));
    page.on("console",m=>{ if(m.type()==="error") errors.push(m.text()); });
    await page.goto(pathToFileURL(html).href);
    await page.waitForFunction(()=>window.DepthNormalInspector?.().ready===true);
    await page.waitForFunction(()=>window.DepthNormalInspector().frames>=3);
    const start=Date.now();
    const snap = async(label) => {
      const state=await page.evaluate(()=>window.DepthNormalInspector());
      states.push({label,backend:state.backend,width:state.width,height:state.height,
        mode:state.modeName,yaw:state.yaw,pitch:state.pitch,flashlight:state.flashlight,
        frames:state.frames});
      await page.screenshot({path:path.join(out,label+".png")});
      assert.ok(await page.locator("#stage-frame").evaluate(el => { const r=el.getBoundingClientRect(); return r.top>=0 && r.bottom<=innerHeight; }), "Artwork must fit inside viewport");
      return state;
    };
    const hold = async(ms)=>page.waitForTimeout(Math.max(0,ms-(Date.now()-start)));
    const box = await page.locator("#stage-frame").boundingBox();
    const move = async(x,y)=>page.mouse.move(box.x+box.width*x,box.y+box.height*y,{steps:4});
    await page.keyboard.press("2");
    await page.waitForFunction(()=>window.DepthNormalInspector().modeName==="ALBEDO");
    await snap("01-albedo");
    await hold(3500);
    await page.keyboard.press("1");
    await move(.85,.30);
    await page.waitForFunction(()=>Math.abs(window.DepthNormalInspector().yaw)>1.0,{},{timeout:20000});
    const tilted=await snap("02-composite");
    await hold(8000);
    await move(.17,.7);
    await hold(11000);
    await page.keyboard.press("3");
    await page.waitForFunction(()=>window.DepthNormalInspector().modeName==="DEPTH");
    await snap("03-depth");
    await hold(15500);
    await page.keyboard.press("4");
    await page.waitForFunction(()=>window.DepthNormalInspector().modeName==="NORMAL");
    await snap("04-normal");
    await hold(19500);
    await page.keyboard.press("5");
    await page.waitForFunction(()=>window.DepthNormalInspector().modeName==="SPLIT");
    await snap("05-split");
    await hold(24000);
    await page.keyboard.press("1");
    await page.keyboard.press("f");
    await page.waitForFunction(()=>window.DepthNormalInspector().flashlight===false);
    await snap("06-light-off");
    await hold(27000);
    await page.keyboard.press("f");
    await page.waitForFunction(()=>window.DepthNormalInspector().flashlight===true);
    await hold(30000);
    assert.equal(ext.length,0); assert.equal(errors.length,0);
    assert.equal(tilted.width,768); assert.equal(tilted.height,576);
    const video=page.video();
    await page.close();
    await ctx.close();
    await video.saveAs(path.join(out,"inspector.webm"));
    fs.writeFileSync(path.join(out,"receipt.json"),JSON.stringify({pass:true,external_requests:ext.length,console_errors:errors.length,states},null,2)+"\n");
    console.log("PASS",JSON.stringify({states,ext,errors}));
  } finally { await browser.close(); }
}
main().catch(e=>{console.error(e);process.exit(1)});
