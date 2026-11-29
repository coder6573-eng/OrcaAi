import assert from "node:assert/strict";
import { chromium } from "playwright";
import { mkdir } from "node:fs/promises";

const sizes=[360,390,768,1280];
const browser=await chromium.launch({headless:true});
await mkdir("artifacts",{recursive:true});
try{
  for(const width of sizes){
    const page=await browser.newPage({viewport:{width,height:900},deviceScaleFactor:1});
    await page.route("http://127.0.0.1:8000/**",route=>route.abort());
    await page.goto("http://127.0.0.1:4319",{waitUntil:"domcontentloaded"});
    await page.waitForFunction(()=>document.querySelector("#connection-label")?.textContent==="DISCONNECTED");
    assert.equal(await page.locator("#runtime-status").textContent(),"Backend disconnected");
    assert.equal(await page.locator("#runtime-indicator").evaluate(el=>el.classList.contains("connected")),false);
    if(width<=720){
      await page.locator("#mobile-menu").click();
      assert.equal(await page.locator("#sidebar").evaluate(el=>el.classList.contains("open")),true);
      await page.locator('[data-view="projects"]').click();
      assert.equal(await page.locator("#sidebar").evaluate(el=>el.classList.contains("open")),false);
      await page.locator("#mobile-menu").click();
    }
    await page.locator("#new-project").click();
    assert.equal(await page.locator("#project-dialog").evaluate(el=>el.open),true);
    const dialogWidth=await page.locator("#project-dialog").evaluate(el=>el.getBoundingClientRect().width);
    assert.ok(dialogWidth<=width,"Project dialog overflow at "+width+"px: "+dialogWidth+"px");
    await page.getByRole("button",{name:"Cancel"}).click();
    const dimensions=await page.evaluate(()=>({viewport:window.innerWidth,document:document.documentElement.scrollWidth,body:document.body.scrollWidth}));
    assert.ok(dimensions.document<=dimensions.viewport+1,"Document overflow at "+width+"px: "+JSON.stringify(dimensions));
    assert.ok(dimensions.body<=dimensions.viewport+1,"Body overflow at "+width+"px: "+JSON.stringify(dimensions));
    await page.screenshot({path:"artifacts/orca-"+width+".png",fullPage:true});
    console.log("PASS "+width+"px viewport: no horizontal overflow, mobile nav/dialog responsive, disconnected state truthful");
    await page.close();
  }

  const live=await browser.newPage({viewport:{width:390,height:900}});
  await live.addInitScript(()=>sessionStorage.setItem("orca.apiToken","ui-smoke-token"));
  await live.goto("http://127.0.0.1:4319",{waitUntil:"domcontentloaded"});
  await live.waitForFunction(()=>document.querySelector("#connection-label")?.textContent==="CONNECTED");
  assert.equal(await live.locator("#runtime-indicator").evaluate(el=>el.classList.contains("connected")),true);
  await live.locator("#mobile-menu").click();
  await live.locator("#new-project").click();
  await live.locator("#project-name").fill("Viewport integration project");
  await live.locator("#project-description").fill("Created by isolated Playwright API integration test.");
  await live.locator("#project-instructions").fill("Temporary CI record only.");
  await live.getByRole("button",{name:"Save project"}).click();
  await live.waitForFunction(()=>document.querySelector("#project-select")?.value!=="");
  const projectId=await live.locator("#project-select").inputValue();
  await live.locator(".nav-item[data-view='projects']").click();
  await live.locator(".project-card h2").filter({hasText:"Viewport integration project"}).waitFor();
  const connectedDimensions=await live.evaluate(()=>({viewport:window.innerWidth,document:document.documentElement.scrollWidth,body:document.body.scrollWidth}));
  assert.ok(connectedDimensions.document<=connectedDimensions.viewport+1,"Connected document overflow: "+JSON.stringify(connectedDimensions));
  assert.ok(connectedDimensions.body<=connectedDimensions.viewport+1,"Connected body overflow: "+JSON.stringify(connectedDimensions));
  await live.screenshot({path:"artifacts/orca-connected-project-390.png",fullPage:true});
  await live.locator('[data-act="edit-project"]').click();
  await live.locator("#project-description").fill("Updated by the real project PATCH endpoint.");
  await live.getByRole("button",{name:"Save project"}).click();
  await live.locator(".project-card p").filter({hasText:"Updated by the real project PATCH endpoint."}).waitFor();
  live.on("dialog",dialog=>dialog.accept());
  await live.locator('[data-act="archive-project"]').click();
  await live.locator(".project-card .status-pill").filter({hasText:"archived"}).waitFor();
  console.log("PASS real API integration: bearer auth, health verification, project create/update/archive");

  const bad=await browser.newPage({viewport:{width:390,height:850}});
  await bad.addInitScript(()=>sessionStorage.setItem("orca.apiToken","invalid-token"));
  await bad.goto("http://127.0.0.1:4319",{waitUntil:"domcontentloaded"});
  await bad.waitForFunction(()=>document.querySelector("#connection-label")?.textContent==="DISCONNECTED");
  assert.equal(await bad.locator("#runtime-indicator").evaluate(el=>el.classList.contains("connected")),false);
  console.log("PASS auth failure: invalid bearer token never shows connected state");
  await live.close();await bad.close();
}finally{await browser.close();}
