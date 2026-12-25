/*
 * scenes.mjs — 整頁動態片渲染器（截圖／照片／大字卡也能出片）
 *
 * 跟 render.mjs（動態圖卡，疊在影片上）不同：這支是「整支畫面都自己畫」，
 * 素材是截圖、照片、文字，最後吐一支可以直接進 EDL 的 MP4。
 *
 * 用法：
 *   node scenes.mjs <spec.json> [輸出.mp4] [ffmpeg路徑]
 *   node scenes.mjs <spec.json> --stills <資料夾>     # 只出審核圖（每個場景中點一張）
 *
 * spec 格式與可用場景看 references/scenes-menu.md。
 * 圖片路徑相對 spec.json 所在資料夾。
 */
import { readFileSync, existsSync, mkdirSync, writeFileSync, rmSync, readdirSync } from "node:fs";
import path from "node:path";
import os from "node:os";
import { fileURLToPath } from "node:url";
import { spawn, spawnSync } from "node:child_process";
import { chromium } from "playwright-core";
import { launchBrowser } from "./browser.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const specPath = path.resolve(process.argv[2] || "scene-spec.json");
const stillsMode = process.argv[3] === "--stills";
const outMp4 = stillsMode ? null : path.resolve(process.argv[3] || "scenes.mp4");
const stillsDir = stillsMode ? path.resolve(process.argv[4] || "審核圖") : null;
const FFMPEG = (stillsMode ? process.argv[5] : process.argv[4]) || "ffmpeg";
const spec = JSON.parse(readFileSync(specPath, "utf8"));
const specDir = path.dirname(specPath);

const W = spec.width || 1080, H = spec.height || 1920, FPS = spec.fps || 30;
const scenes = spec.scenes || [];
if (!scenes.length) { console.error("spec 裡沒有 scenes"); process.exit(1); }
const DUR = spec.duration || Math.max(...scenes.map(s => s.at[1]));

// ---- 先檢查:寧可現在報錯,也不要渲染出一支「默默少東西」的片 ----
const problems = [];
const resolveMedia = (p) => path.isAbsolute(p) ? p : path.join(specDir, p);
scenes.forEach((s, i) => {
  const tag = `scenes[${i}]（${s.kind || "?"}）`;
  if (!Array.isArray(s.at) || s.at.length !== 2 || !(s.at[0] < s.at[1]))
    problems.push(`${tag}：at 必須是 [進場秒, 退場秒] 且進場 < 退場`);
  for (const f of [s.image, s.video, ...(s.images || []).map(x => x.src || x)]) {
    if (f && !existsSync(resolveMedia(f))) problems.push(`${tag}：找不到素材 ${f}`);
  }
});
const sorted = [...scenes].sort((a, b) => a.at[0] - b.at[0]);
for (let i = 0; i < sorted.length - 1; i++) {
  const gap = sorted[i + 1].at[0] - sorted[i].at[1];
  if (gap > 0.05) console.warn(`⚠️ ${sorted[i].at[1]}s–${sorted[i + 1].at[0]}s 沒有任何場景，那幾秒會是空畫面`);
  if (gap < -0.05) console.warn(`⚠️ ${sorted[i + 1].at[0]}s 有兩個場景重疊，後面的會蓋住前面的`);
}
if (problems.length) {
  console.error("spec 有問題，先修再渲染：");
  problems.forEach(m => console.error("  ✗ " + m));
  process.exit(1);
}

// 圖片一律轉成 data URI 塞進頁面:免去無頭瀏覽器讀本機檔的權限問題(Windows 上特別會卡)
const MIME = { ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
               ".webp": "image/webp", ".gif": "image/gif", ".svg": "image/svg+xml" };
function inline(p) {
  const f = resolveMedia(p);
  const ext = path.extname(f).toLowerCase();
  return `data:${MIME[ext] || "image/png"};base64,${readFileSync(f).toString("base64")}`;
}
const pageSpec = JSON.parse(JSON.stringify(spec));
if (pageSpec.brand) pageSpec.brand = inline(pageSpec.brand);
pageSpec.scenes.forEach(s => {
  if (s.image) s.image = inline(s.image);
  if (s.images) s.images = s.images.map(x => (typeof x === "string"
    ? { src: inline(x) } : { ...x, src: inline(x.src) }));
});

function findFfmpeg() {
  if (FFMPEG !== "ffmpeg") return FFMPEG;
  const probe = spawnSync(FFMPEG, ["-version"]);
  if (!probe.error) return FFMPEG;
  // 用戶機器多半沒有系統 ffmpeg,用 pip 裝的 static-ffmpeg
  const py = spawnSync("python3", ["-c",
    "import static_ffmpeg.run as r;print(r.get_or_fetch_platform_executables_else_raise()[0])"]);
  const p = (py.stdout || "").toString().trim().split("\n").pop();
  if (p && existsSync(p)) return p;
  console.error("找不到 ffmpeg。裝一下:pip3 install --user static-ffmpeg");
  process.exit(1);
}
const ff = findFfmpeg();

let browser;
try {
  browser = await launchBrowser(chromium, ["--force-device-scale-factor=1", "--hide-scrollbars"],
    { tmpDir: path.join(process.cwd(), ".irene_tmp") });
} catch (e) { console.error(e.message); process.exit(3); }
const page = await browser.newPage({ viewport: { width: W, height: H }, deviceScaleFactor: 1 });
const html = readFileSync(path.join(__dirname, "scenes.html"), "utf8")
  .replace("<script>", `<script>window.SPEC=${JSON.stringify(pageSpec)};</script>\n<script>`);
await page.setContent(html, { waitUntil: "load" });
await page.waitForFunction("window.__ready===true", null, { timeout: 60000 });

// ---- 審核圖模式:每個場景中點各一張,先給用戶看過再算整支 ----
if (stillsMode) {
  mkdirSync(stillsDir, { recursive: true });
  for (let i = 0; i < scenes.length; i++) {
    const s = scenes[i];
    // 取場景「八成」的時間點:那時該出現的字都出來了。取正中間常常會拍到
    // 大字還沒進場的空畫面,用戶看了會以為做壞了。
    const t = s.at[0] + (s.at[1] - s.at[0]) * 0.8;
    await page.evaluate(t => window.renderAt(t), t);
    const f = path.join(stillsDir, `${String(i + 1).padStart(2, "0")}_${s.kind}_${t.toFixed(1)}s.png`);
    await page.screenshot({ path: f });
    console.log("審核圖:", f);
  }
  await browser.close();
  console.log(`\n✅ ${scenes.length} 張審核圖在 ${stillsDir}\n給用戶逐張確認位置與文字，點頭再算整支。`);
  process.exit(0);
}

// ---- 逐格渲染 ----
const tmp = path.join(os.tmpdir(), `scenes_${Date.now()}`);
mkdirSync(tmp, { recursive: true });
const frames = Math.round(DUR * FPS);
console.log(`渲染 ${frames} 格 @ ${FPS}fps（${DUR}s，${W}x${H}）`);
const t0 = Date.now();
for (let i = 0; i < frames; i++) {
  await page.evaluate(t => window.renderAt(t), i / FPS);
  await page.screenshot({ path: path.join(tmp, `f${String(i).padStart(5, "0")}.jpg`),
                          type: "jpeg", quality: 94 });
  if (i && i % 150 === 0) {
    const rate = i / ((Date.now() - t0) / 1000);
    console.log(`  ${i}/${frames}（${rate.toFixed(1)} fps，還要約 ${((frames - i) / rate).toFixed(0)}s）`);
  }
}
const clips = await page.evaluate("window.clipBoxes()");
await browser.close();

// ---- 串成影片：先把場景串起來，再把 clip 場景的影片疊上去，最後混旁白 ----
function run(args, label) {
  const r = spawnSync(ff, args, { stdio: ["ignore", "inherit", "inherit"] });
  if (r.status !== 0) { console.error(`✗ ${label} 失敗`); process.exit(1); }
}
const base = path.join(tmp, "base.mp4");
run(["-v", "error", "-y", "-framerate", String(FPS), "-i", path.join(tmp, "f%05d.jpg"),
     "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
     "-r", String(FPS), base], "串場景");

let cur = base;
if (clips.length) {
  // 每一個 clip 場景疊一次:縮放到洞的大小、依 speed 調速、只在那段時間顯示
  const inputs = ["-i", cur];
  const parts = [];
  let last = "0:v";
  clips.forEach((c, i) => {
    inputs.push("-i", resolveMedia(c.video));
    const dur = c.at[1] - c.at[0];
    parts.push(`[${i + 1}:v]trim=start=${c.in}:duration=${dur * c.speed},setpts=(PTS-STARTPTS)/${c.speed},`
             + `scale=${c.w}:${c.h}:force_original_aspect_ratio=increase,crop=${c.w}:${c.h},`
             + `setpts=PTS+${c.at[0]}/TB[c${i}]`);
    parts.push(`[${last}][c${i}]overlay=x=${c.x}:y=${c.y}:enable='between(t,${c.at[0]},${c.at[1]})'[v${i}]`);
    last = `v${i}`;
  });
  const withClips = path.join(tmp, "withclips.mp4");
  run(["-v", "error", "-y", ...inputs, "-filter_complex", parts.join(";"),
       "-map", `[${last}]`, "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
       "-pix_fmt", "yuv420p", "-r", String(FPS), withClips], "疊影片");
  cur = withClips;
}

const args = ["-v", "error", "-y", "-i", cur];
if (spec.voice) {
  args.push("-i", resolveMedia(spec.voice),
            "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "192k", "-shortest");
}
args.push("-c:v", "copy", "-movflags", "+faststart", outMp4);
run(args, "輸出");
rmSync(tmp, { recursive: true, force: true });
console.log(`\n✅ 整頁動態片：${outMp4}（${DUR}s，${W}x${H}）`);
console.log("下一步：把它當成一顆 cut 排進 EDL（要保留旁白就標 keep_audio: true），");
console.log("由 render.py 配樂、上字幕、出三件套。");
