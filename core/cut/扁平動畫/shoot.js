// 用 Chrome（沒有就用 Edge）把扁平動畫網頁一格一格截成 PNG。由 flat_render.py 呼叫，不用自己跑。
// node shoot.js <html> <出圖資料夾> <秒數> <fps> <倍率> <同時幾頁>
// node shoot.js --檢查＝只看 Playwright 和 Chrome／Edge 開不開得起來（update.py 的檢查用，條件跟真的出圖一樣）
// 網頁要有 window.render(t)；有 window.SFX 會另存 sfx.json；畫布大小讀 window.FLAT_W／FLAT_H。
const path = require('path'), fs = require('fs'), os = require('os'), cp = require('child_process');

function findPlaywright() {
  const tries = ['playwright', 'playwright-core'];
  try { const g = cp.execSync('npm root -g', { encoding: 'utf8' }).trim(); tries.push(path.join(g, 'playwright'), path.join(g, 'playwright-core')); } catch (e) {}
  for (const t of tries) { try { return require(t); } catch (e) {} }
  console.error('找不到 Playwright：請重跑 bash ~/diandian-muse/安裝.sh');
  process.exit(2);
}

(async () => {
  const check = process.argv[2] === '--檢查';
  const [html, out, sec = '10', fps = '24', dpr = '2', jobs = '6'] = process.argv.slice(2);
  const { chromium } = findPlaywright();
  let b = null;   // 啟動參數：輕 3D 要 WebGL，沒顯卡也能用軟體畫
  b = await chromium.launch({ args: ['--no-sandbox', '--disable-dev-shm-usage', '--ignore-gpu-blocklist', '--enable-unsafe-swiftshader', '--use-gl=angle', '--use-angle=swiftshader'] });
  if (!b) { console.error('找不到 Chrome 或 Edge'); process.exit(3); }
  if (check) { const pg = await b.newPage(); await pg.screenshot(); await b.close(); console.log('OK'); process.exit(0); }   // 沒開過頁就關，瀏覽器會卡住
  const url = 'file:///' + path.resolve(html).replace(/\\/g, '/') + '?t=0';
  const probe = await b.newPage();
  await probe.goto(url);
  const size = await probe.evaluate(() => ({ w: window.FLAT_W || 1080, h: window.FLAT_H || 1920, sfx: window.SFX || null }));
  if (size.sfx) fs.writeFileSync(path.join(out, 'sfx.json'), JSON.stringify(size.sfx));
  await probe.close();
  const n = Math.round(+sec * +fps);
  let next = 0;
  async function worker() {
    const pg = await b.newPage({ viewport: { width: size.w, height: size.h }, deviceScaleFactor: +dpr });
    await pg.goto(url);
    // 這台沒裝系統字型：範本寫的「Noto Sans TC」直接用素材包的思源黑體，少一個字型檔就停
    const fd = require('url').pathToFileURL(path.join(os.homedir(), '.cut-helper', '素材', '字型')).href;
    const miss = await pg.evaluate(async d => { const bad = [];
      for (const [f, w] of [['Regular', 400], ['Medium', 500], ['Bold', 700], ['Heavy', 900]]) {
        try { const x = new FontFace('Noto Sans TC', `url("${d}/SourceHanSansTC-${f}.otf")`, { weight: String(w) }); await x.load(); document.fonts.add(x); } catch (e) { bad.push(f); } }
      await document.fonts.ready; return bad; }, fd);
    if (miss.length) { console.error('字型讀不到：思源黑體 ' + miss.join('、') + '。請重跑 bash ~/diandian-muse/安裝.sh'); process.exit(4); }
    while (next < n) {
      const i = next++;
      await pg.evaluate(t => window.render(t), i / +fps);
      await pg.screenshot({ path: path.join(out, String(i).padStart(4, '0') + '.png') });
    }
  }
  await Promise.all([...Array(+jobs)].map(worker));
  await b.close();
  fs.writeFileSync(path.join(out, 'size.json'), JSON.stringify({ w: size.w, h: size.h }));
})();
