// End-to-end browser test of the MVP workflow, against a running CueReady.
//   node scripts/e2e_browser.js BASE_URL MEDIA_FILE MEDIA_URL OUT_DIR
// 1) upload MEDIA_FILE with the QLab preset, 2) paste MEDIA_URL (an authorized,
// directly downloadable file) with the QLab preset; for each: wait, check the
// preview plays, download, and save the file to OUT_DIR. Takes screenshots.
const { chromium, devices } = require("playwright");
const path = require("path");

const [base, mediaFile, mediaUrl, outDir] = process.argv.slice(2);
const log = (...a) => console.log("[e2e]", ...a);

async function checkPreview(card) {
  return card.locator("audio").evaluate(async (a) => {
    a.muted = true;
    if (a.readyState < 1) await new Promise((r) => { a.onloadedmetadata = r; setTimeout(r, 5000); });
    await a.play();
    await new Promise((r) => setTimeout(r, 700));
    const t = a.currentTime;
    a.pause();
    return { duration: a.duration, played: t, src: a.currentSrc.split("/").slice(-1)[0] };
  });
}

async function download(page, card, name) {
  const [dl] = await Promise.all([page.waitForEvent("download"), card.locator("a.download").click()]);
  const target = path.join(outDir, name + "__" + dl.suggestedFilename());
  await dl.saveAs(target);
  return { suggested: dl.suggestedFilename(), saved: target };
}

(async () => {
  const browser = await chromium.launch({ args: ["--autoplay-policy=no-user-gesture-required"] });
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 2, acceptDownloads: true });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });

  await page.goto(base);
  await page.waitForSelector("#preset-qlab");
  await page.screenshot({ path: path.join(outDir, "01-home-desktop.png") });

  // Make sure QLab is the selected preset (it is the default).
  await page.locator('label[for="preset-qlab"]').click();
  if (!(await page.locator("#preset-qlab").isChecked())) throw new Error("QLab preset not selected");

  // ---- 1. Upload a file
  await page.setInputFiles("#fileInput", mediaFile);
  await page.click("#convertBtn");
  let card = page.locator(".job").first();
  await card.locator(".phase").waitFor();
  await page.waitForTimeout(150);
  await page.screenshot({ path: path.join(outDir, "02-converting.png") });
  await page.waitForSelector(".job.done", { timeout: 60000 });
  card = page.locator(".job.done").first();
  const up = {
    title: await card.locator(".title").textContent(),
    specs: await card.locator(".specs").innerText(),
    notes: await card.locator(".notes").innerText(),
    preview: await checkPreview(card),
  };
  up.download = await download(page, card, "upload");
  log("upload:", JSON.stringify(up));
  await page.screenshot({ path: path.join(outDir, "03-result-desktop.png"), fullPage: true });

  // ---- 2. Paste an authorized link
  await card.locator("button.another").click();
  await page.fill("#urlInput", mediaUrl);
  if (!(await page.locator("#consent").isChecked())) await page.locator("#consent").check();
  await page.click("#convertBtn");
  await page.waitForFunction(() => document.querySelectorAll(".job.done").length >= 2, null, { timeout: 60000 });
  card = page.locator(".job").first();
  const link = {
    title: await card.locator(".title").textContent(),
    specs: await card.locator(".specs").innerText(),
    preview: await checkPreview(card),
  };
  link.download = await download(page, card, "link");
  log("link:", JSON.stringify(link));

  // ---- History
  await page.click("#historyBtn");
  await page.waitForSelector("#historyList li");
  const historyCount = await page.locator("#historyList li").count();
  await page.screenshot({ path: path.join(outDir, "04-history.png") });
  await page.locator("#historyDlg [data-close]").click();
  log("history entries:", historyCount);

  // ---- Mobile layout
  const phone = await browser.newContext({ ...devices["iPhone 14"] });
  const mp = await phone.newPage();
  await mp.goto(base);
  await mp.waitForSelector(".job.done");
  await mp.screenshot({ path: path.join(outDir, "05-mobile-home.png") });
  await mp.locator(".job.done").first().scrollIntoViewIfNeeded();
  await mp.screenshot({ path: path.join(outDir, "06-mobile-result.png") });

  log("console errors:", JSON.stringify(errors));
  await browser.close();
  if (errors.length) process.exit(2);
})().catch((e) => { console.error(e); process.exit(1); });
