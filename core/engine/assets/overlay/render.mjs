/*
 * render.mjs — 動態圖卡疊加層渲染器
 * 無頭瀏覽器開 stage.html，逐格 seek 後截透明 PNG，串進 ffmpeg 壓成帶 alpha 的 .mov
 * 用法：node render.mjs <spec.json> <輸出.mov> [ffmpeg路徑]
 * 審核圖模式：node render.mjs <spec.json> --stills <輸出資料夾>
 *   （每張卡取進退場中點各截一張透明 PNG，疊到影格上就是靜態審核圖，不用整支渲染）
 * spec 格式見 references/cards-menu.md
 */
import { readFileSync, existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { spawn } from "node:child_process";
import { chromium } from "playwright-core";
import { launchBrowser } from "./browser.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const specPath = path.resolve(process.argv[2] || "spec.json");
const stillsMode = process.argv[3] === "--stills";
const outMov = stillsMode ? null : path.resolve(process.argv[3] || "overlay.mov");
const stillsDir = stillsMode ? path.resolve(process.argv[4] || "審核圖") : null;
const FFMPEG = (stillsMode ? process.argv[5] : process.argv[4]) || "ffmpeg";
const spec = JSON.parse(readFileSync(specPath, "utf8"));

const FPS = spec.fps || 30;
const W = spec.width || 1080;
const H = spec.height || 1920;
const DUR = spec.duration;
if (!DUR) { console.error("spec.json 需要 duration（秒）"); process.exit(1); }

// ---- spec 驗證：寧可現在報錯，不要渲染出一張「默默少東西」的卡 ----
const problems = [];
(spec.cards || []).forEach((c, idx) => {
  const name = `cards[${idx}]（${c.kind || "?"}）`;
  if (!Array.isArray(c.at) || c.at.length !== 2 || !(c.at[0] < c.at[1])) {
    problems.push(`${name}：at 必須是 [進場秒, 退場秒] 且進場 < 退場`);
    return;
  }
  if (c.at[1] > DUR + 0.01)
    console.warn(`⚠️ ${name}：退場 ${c.at[1]}s 超過影片長度 ${DUR}s，尾端會被裁掉`);
  if (c.kind === "checkList" && Array.isArray(c.ticks)) {
    c.ticks.forEach((tk, i) => {
      if (tk == null) return;
      if (tk > c.at[1])
        problems.push(`${name}：ticks[${i}]=${tk}s 晚於退場 ${c.at[1]}s，這個勾永遠不會出現。` +
          `把 at 拉長蓋住所有勾選點，或拆成多張卡（早於進場的 tick = 進場時已勾好，可用來帶狀態）`);
      else if (tk > c.at[1] - 0.5)
        console.warn(`⚠️ ${name}：ticks[${i}]=${tk}s 離退場太近（<0.5s），勾還沒畫完卡就開始退場`);
    });
  }
});
if (problems.length) {
  console.error("spec 有問題，先修再渲染：");
  for (const msg of problems) console.error("  ✗ " + msg);
  process.exit(1);
}

let browser;
try {
  browser = await launchBrowser(chromium,
    ["--force-color-profile=srgb", "--font-render-hinting=none", "--hide-scrollbars"],
    { tmpDir: path.join(path.dirname(stillsMode ? stillsDir : outMov), ".irene_tmp") });
} catch (e) {
  console.error(e.message);
  process.exit(3);   // 3 = 瀏覽器開不起來（不是 spec 的問題）
}
const page = await browser.newPage({ viewport: { width: W, height: H } });
await page.goto(pathToFileURL(path.join(__dirname, "stage.html")).href);
(spec.cards || []).forEach((c, idx) => {
  if (c.kind === "punch" && Array.isArray(c.at) && c.at[1] - c.at[0] < 0.9)
    console.warn(`⚠️ cards[${idx}]（punch）：只有 ${(c.at[1] - c.at[0]).toFixed(2)} 秒，一閃就過。爆點字至少留 0.9 秒：` +
      `把 at 的結尾往後延，後面那則字幕的開始時間跟著往後挪`);
});
// 圖示用的圖片路徑：相對於 spec 檔所在資料夾，轉成瀏覽器讀得到的網址
for (const c of spec.cards || [])
  for (const ic of c.icons || [])
    if (ic.img && !/^(file|data|https?):/.test(ic.img)) {
      const abs = path.resolve(path.dirname(specPath), ic.img);
      if (!existsSync(abs)) { console.error(`找不到圖示圖片：${abs}`); process.exit(1); }
      ic.img = pathToFileURL(abs).href;
    }
const known = await page.evaluate(() => Object.keys(window.__irene.builders));
const unknown = (spec.cards || []).filter((c) => !known.includes(c.kind)).map((c) => c.kind);
if (unknown.length) {
  console.error(`spec 裡有引擎不認得的元素種類：${[...new Set(unknown)].join("、")}\n可用的種類：${known.join("、")}`);
  await browser.close(); process.exit(1);
}
const typeKinds = await page.evaluate(() => window.__irene.typeKinds || []);
// 字型元素的時間提醒:重點詞要對準講話、而且出現後要留得夠久
(spec.cards || []).forEach((c, idx) => {
  if (c.kind !== "keyColor" && c.kind !== "bigWord") return;
  const name = `cards[${idx}]（${c.kind}）`;
  if (c.keyAt == null)
    console.warn(`⚠️ ${name}：沒給 keyAt，重點詞會在進場後約 0.3 秒就出現。有逐字時間就填他「講到那個詞」的秒數`);
  else if (c.at[1] - c.keyAt < 1.0)
    console.warn(`⚠️ ${name}：重點詞 ${c.keyAt}s 才出現、${c.at[1]}s 就退場，扣掉淡出亮不到 0.8 秒，觀眾看不到。` +
      `把 at 的結尾往後延（下一句緊接著講，就把下一句併成第二行、用 ticks 讓它講到才出現）`);
});
await page.evaluate((s) => window.__irene.load(s), spec);
if (!(await page.evaluate(() => window.__irene.fontOk)) && (spec.cards || []).some((c) => typeKinds.includes(c.kind)))
  console.warn("⚠️ 內建字體（overlay/fonts/）沒有載到，先用系統黑體代替，長相會跟別台電腦不一樣。請重新安裝 Irene。");

if (stillsMode) {
  const { mkdirSync, writeFileSync } = await import("node:fs");
  mkdirSync(stillsDir, { recursive: true });
  const shots = (spec.cards || []).map((c, i) =>
    ({ i, kind: c.kind, t: Math.min(c.still != null ? c.still   // 字型元素取退場前最後一刻(不淡出)=全部出現完的樣子
      : typeKinds.includes(c.kind) ? Math.max(c.at[0], c.at[1] - 0.4)   // 退場前 0.4 秒:元素還完整在畫面上
      : (c.at[0] + c.at[1]) / 2, DUR - 0.01) }));
  await page.evaluate(() => { window.__irene.still = true; });
  for (const s of shots) {
    await page.evaluate((t) => window.__irene.seek(t), s.t);
    const buf = await page.screenshot({ type: "png", omitBackground: true });
    const f = path.join(stillsDir, `card${String(s.i + 1).padStart(2, "0")}_${s.kind}_${s.t.toFixed(1)}s.png`);
    writeFileSync(f, buf);
    console.log(`審核圖：${f}`);
  }
  await browser.close();
  console.log(`完成：${shots.length} 張審核圖（疊到對應秒數的影格上給用戶確認，再整支渲染）`);
  process.exit(0);
}

const ff = spawn(FFMPEG, [
  "-y", "-v", "error",
  "-f", "image2pipe", "-framerate", String(FPS), "-c:v", "png", "-i", "-",
  "-c:v", "qtrle", "-pix_fmt", "argb", outMov,
], { stdio: ["pipe", "inherit", "inherit"] });

const frames = Math.ceil(DUR * FPS);
console.log(`渲染 ${frames} 格 @ ${FPS}fps（${DUR}s，${W}x${H}）`);
const t0 = Date.now();

for (let i = 0; i < frames; i++) {
  await page.evaluate((t) => window.__irene.seek(t), i / FPS);
  const buf = await page.screenshot({ type: "png", omitBackground: true });
  if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once("drain", r));
  if (i > 0 && i % 60 === 0) {
    const rate = i / ((Date.now() - t0) / 1000);
    console.log(`  ${i}/${frames}（${rate.toFixed(1)} fps）`);
  }
}
ff.stdin.end();
await new Promise((res, rej) => ff.on("exit", (c) => (c === 0 ? res() : rej(new Error("ffmpeg exit " + c)))));
await browser.close();
console.log(`完成：${outMov}（片長 ${DUR}s，渲染耗時 ${((Date.now() - t0) / 1000).toFixed(1)}s）`);
