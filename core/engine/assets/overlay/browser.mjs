/*
 * browser.mjs — 找一個開得起來的無頭瀏覽器（3.4 新增）
 *
 * 為什麼要有這支：Codex 會把指令關在沙盒裡跑，一般的 Chrome 在沙盒裡一開就當掉
 * （畫面元素、動畫開場卡就做不出來）。Playwright 的「精簡版無頭瀏覽器」
 * （chrome-headless-shell）配上 --no-sandbox --single-process 在沙盒裡開得起來，
 * 畫出來跟 Chrome 一模一樣（同一套排版引擎）。
 *
 * 找的順序：
 *   1. 環境變數 IRENE_BROWSER（手動指定）
 *   2. Irene 自己的瀏覽器資料夾 ~/.irene/browser（安裝時下載，Claude、Codex 共用）
 *   3. Playwright 的預設快取（電腦上別的工具裝過就順便用）
 *   4. 電腦上的 Chrome／Edge（環境變數 CHROME_PATH 可指定）
 * 一個開不起來就換下一個；全部失敗才報錯，並說明怎麼補裝。
 *
 * 補裝精簡瀏覽器（約 200MB，要網路）：
 *   PLAYWRIGHT_BROWSERS_PATH=~/.irene/browser node node_modules/playwright-core/cli.js install chromium-headless-shell
 *   （Windows 用 set PLAYWRIGHT_BROWSERS_PATH=%USERPROFILE%\.irene\browser）
 */
import { existsSync, readdirSync, mkdirSync, accessSync, constants } from "node:fs";
import os from "node:os";
import path from "node:path";

const IS_WIN = process.platform === "win32";
const SHELL_EXE = IS_WIN ? "chrome-headless-shell.exe" : "chrome-headless-shell";

export const IRENE_BROWSER_DIR = path.join(os.homedir(), ".irene", "browser");

function playwrightCacheDirs() {
  const home = os.homedir();
  const dirs = [IRENE_BROWSER_DIR];
  if (process.env.PLAYWRIGHT_BROWSERS_PATH) dirs.push(process.env.PLAYWRIGHT_BROWSERS_PATH);
  if (process.platform === "darwin") dirs.push(path.join(home, "Library", "Caches", "ms-playwright"));
  else if (IS_WIN) dirs.push(path.join(process.env.LOCALAPPDATA || path.join(home, "AppData", "Local"), "ms-playwright"));
  else dirs.push(path.join(home, ".cache", "ms-playwright"));
  return dirs;
}

// 在 <dir>/chromium_headless_shell-<版本>/<平台資料夾>/chrome-headless-shell 找，新版本優先
export function findHeadlessShell() {
  for (const base of playwrightCacheDirs()) {
    if (!existsSync(base)) continue;
    let vers;
    try {
      vers = readdirSync(base).filter((n) => n.startsWith("chromium_headless_shell-"))
        .sort((a, b) => parseInt(b.split("-")[1]) - parseInt(a.split("-")[1]));
    } catch { continue; }
    for (const v of vers) {
      let subs;
      try { subs = readdirSync(path.join(base, v)); } catch { continue; }
      for (const s of subs) {
        const exe = path.join(base, v, s, SHELL_EXE);
        if (existsSync(exe)) return exe;
      }
    }
  }
  return null;
}

export function findChrome() {
  const candidates = [
    process.env.CHROME_PATH,
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser",
  ].filter(Boolean);
  for (const p of candidates) if (existsSync(p)) return p;
  return null;
}

// 沙盒裡系統暫存資料夾可能寫不進去（Playwright 要在那裡開一個瀏覽器設定檔夾）
// → 改用 fallbackDir（通常是輸出檔旁邊的 .irene_tmp）
function ensureWritableTmp(fallbackDir) {
  try { accessSync(os.tmpdir(), constants.W_OK); return; } catch { /* 寫不進去，換地方 */ }
  if (!fallbackDir) return;
  mkdirSync(fallbackDir, { recursive: true });
  process.env.TMPDIR = process.env.TEMP = process.env.TMP = fallbackDir;
}

/**
 * 開瀏覽器。chromium 是 playwright-core 的 chromium 物件；baseArgs 是原本給 Chrome 的參數。
 * opts.tmpDir：暫存資料夾寫不進去時改用的位置。
 */
export async function launchBrowser(chromium, baseArgs = [], opts = {}) {
  ensureWritableTmp(opts.tmpDir);
  const tries = [];
  if (process.env.IRENE_BROWSER) tries.push({ name: "IRENE_BROWSER", exe: process.env.IRENE_BROWSER, shell: /headless-shell/.test(process.env.IRENE_BROWSER) });
  const shell = findHeadlessShell();
  if (shell) tries.push({ name: "精簡版無頭瀏覽器", exe: shell, shell: true });
  const chrome = findChrome();
  if (chrome) tries.push({ name: "Chrome/Edge", exe: chrome, shell: false });

  const errors = [];
  for (const t of tries) {
    const args = t.shell
      // 沙盒裡瀏覽器不能再開自己的沙盒、也不能開多個子程序 → 這兩個參數是關鍵
      ? [...baseArgs, "--no-sandbox", "--single-process", "--disable-gpu"]
      : baseArgs;
    try {
      const browser = await chromium.launch({ executablePath: t.exe, headless: true, args, timeout: 30000 });
      if (errors.length) console.warn(`（${errors.map((e) => e.name).join("、")} 開不起來，改用${t.name}）`);
      return browser;
    } catch (e) {
      errors.push({ name: t.name, msg: String(e && e.message || e).split("\n")[0] });
    }
  }
  const lines = [
    "畫面元素需要的瀏覽器開不起來。",
    ...errors.map((e) => `  · ${e.name}：${e.msg}`),
  ];
  if (!shell) lines.push(
    "電腦上還沒有 Irene 專用的精簡瀏覽器（Codex 一定要有它）。補裝方法（約 200MB，要網路，裝一次就好）：",
    IS_WIN
      ? `  cd "<這個 overlay 資料夾>" && set PLAYWRIGHT_BROWSERS_PATH=%USERPROFILE%\\.irene\\browser && node node_modules\\playwright-core\\cli.js install chromium-headless-shell`
      : `  (cd "<這個 overlay 資料夾>" && PLAYWRIGHT_BROWSERS_PATH="$HOME/.irene/browser" node node_modules/playwright-core/cli.js install chromium-headless-shell)`);
  else lines.push("精簡瀏覽器也開不起來：請在沙盒外重跑這一步（Codex 請用戶按允許）。");
  const err = new Error(lines.join("\n"));
  err.ireneBrowser = true;
  throw err;
}
