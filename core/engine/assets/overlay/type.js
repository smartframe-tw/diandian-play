/*
 * type.js — 字型元素（3.4 新增）：用「字」做強調，不用方框卡片
 * 十一種：關鍵字標色、句子裡放大一個詞、單字爆點、劃掉換字＋計時器、角落編號清單、
 *        圖示一個一個出現、整頁清單＋螢光筆、片頭標題、圓章＋選項、角落小標籤、地點標籤
 * 共同規則：
 *   · 字體、字色跟著字幕走；一支片只用一個強調色（spec.theme.accent）
 *   · 位置可以自由指定：x、y 用 0–1 的比例（或像素），沒給就用該元素在橫式／直式的預設位置
 *   · 文字裡用 {詞} 標出重點詞（變強調色），{{詞}} 是「放大＋強調色」
 * spec 格式見 references/type-elements.md
 */
(function () {
  "use strict";
  const I = window.__irene;
  const clamp01 = (x) => Math.max(0, Math.min(1, x));
  const outCubic = (x) => 1 - Math.pow(1 - x, 3);
  const outBack = (x) => { const c = 1.70158, k = c + 1; return 1 + k * Math.pow(x - 1, 3) + c * Math.pow(x - 1, 2); };
  const prog = (t, start, dur) => clamp01((t - start) / dur);

  const css = document.createElement("style");
  css.textContent = `
  @font-face { font-family:"Irene Sans"; font-weight:900; src:url("fonts/NotoSansTC-Black.otf") format("opentype"); }
  @font-face { font-family:"Irene Sans"; font-weight:700; src:url("fonts/NotoSansTC-Bold.otf") format("opentype"); }
  .ty { position:absolute; font-family:var(--font); font-weight:var(--wt); color:var(--tx);
        white-space:nowrap; line-height:1.25; letter-spacing:.08em; will-change:transform,opacity;
        text-shadow:0 calc(var(--u)*4) calc(var(--u)*14) rgba(0,0,0,.5), 0 0 calc(var(--u)*3) rgba(0,0,0,.6); }
  .ty, .ty div, .ty span { -webkit-text-stroke:calc(var(--fat)*1em) currentColor; paint-order:stroke fill; }
  .ty .k { display:inline-block; transform-origin:50% 85%; }
  .ty .k.on { color:var(--ac); }
  .ty .big { font-size:1.75em; line-height:1; color:var(--ac); margin:0 .04em; }
  .ty-line { text-align:center; }
  .ty-row { will-change:transform,opacity; }

  .ty-punch { color:var(--ac); line-height:1; letter-spacing:0; }
  .ty-punch .ch { display:inline-block; margin:0 .26em; }

  .ty-swap { text-align:center; }
  .ty-swap .old { position:relative; display:inline-block; }
  .ty-swap .strike { position:absolute; left:-5%; right:-5%; top:50%; height:.085em; border-radius:1em;
        background:currentColor; transform-origin:left center; }
  .ty-swap .new { display:inline-block; color:var(--ac); margin-left:.25em; }
  .ty-swap .timer { font-size:2.2em; line-height:1.1; margin-top:.2em; letter-spacing:0; }
  .ty-swap .timer b { display:inline-block; width:.68em; text-align:center; font-weight:inherit; }
  .ty-swap .timer b.c { width:.4em; }

  .ty-clist { padding-left:.85em; line-height:1; letter-spacing:.14em; }
  .ty-clist .rail { position:absolute; left:0; top:0; bottom:0; width:calc(var(--u)*2.5);
        background:rgba(255,255,255,.78); transform-origin:top center; }
  .ty-clist .row { display:flex; align-items:center; gap:.7em; margin:.5em 0; }
  .ty-clist .no { font-size:.34em; color:var(--ac); letter-spacing:.1em; font-weight:700;
        -webkit-text-stroke:0; transform:translateY(-.55em); }

  .ty-icons { text-align:center; }
  .ty-icons .lab { font-size:.5em; margin-bottom:.4em; }
  .ty-icons .ics { display:flex; gap:.42em; justify-content:center; }
  .ty-icons .ic { width:1.9em; height:1.9em; border-radius:24%; overflow:hidden; background:#fff;
        display:flex; align-items:center; justify-content:center; text-shadow:none;
        box-shadow:0 .08em .3em rgba(0,0,0,.45); }
  .ty-icons .ic img { width:100%; height:100%; object-fit:cover; display:block; }
  .ty-icons .ic span { font-size:.72em; font-weight:800; -webkit-text-stroke:0; letter-spacing:0; }
  .ty-icons .cap { margin-top:.32em; }

  .ty-page { position:absolute; inset:0; background-color:var(--paper);
        background-image:radial-gradient(rgba(0,0,0,.055) 1.2px, transparent 1.4px);
        background-size:calc(var(--u)*34) calc(var(--u)*34); }
  .ty-flist { color:var(--ink); text-shadow:none; font-style:italic; letter-spacing:.01em; line-height:1.15; }
  .ty-flist, .ty-flist div, .ty-flist span { -webkit-text-stroke-width:calc(var(--fat)*1.2em); }
  .ty-flist .row { margin:.62em 0; }
  .ty-flist .no { margin-right:.3em; }
  .ty-flist .k.on { color:inherit; }
  .ty-flist .mark { position:relative; display:inline-block; z-index:0; padding:0 .08em; }
  .ty-flist .hl { position:absolute; left:-.06em; right:-.1em; top:.1em; bottom:-.02em; z-index:-1;
        background:var(--mk); border-radius:.06em .22em .1em .18em; rotate:-.8deg; transform-origin:left center; }

  .ty-open { text-align:center; line-height:1.15; }
  .ty-open .over { font-size:.26em; color:var(--ac); letter-spacing:.42em; font-weight:700;
        -webkit-text-stroke:0; margin-bottom:.9em; padding-left:.42em; }
  .ty-open .sub { font-size:.36em; font-weight:600; letter-spacing:.03em; -webkit-text-stroke:0; margin-top:.55em; }

  .ty-badge { text-align:center; line-height:1.2; }
  .ty-badge .lab { font-size:.55em; }
  .ty-badge .bd { width:2.55em; height:2.55em; border-radius:50%; background:var(--ac); color:var(--ink);
        display:inline-flex; align-items:center; justify-content:center; rotate:-8deg; text-shadow:none;
        margin:.22em 0 .3em; box-shadow:0 .08em .3em rgba(0,0,0,.35); }
  .ty-badge .bd span { font-size:.6em; letter-spacing:.02em; }
  .ty-badge .or { font-size:.5em; color:var(--ac); margin:.15em 0; }

  .ty-tag { display:flex; align-items:center; gap:.5em; letter-spacing:.06em; line-height:1; }
  .ty-tag .chip { background:var(--ac); color:var(--ink); padding:.24em .55em; border-radius:.5em;
        font-size:.82em; text-shadow:none; -webkit-text-stroke:0; font-weight:800; }

  .ty-place { text-align:center; line-height:1.1; }
  .ty-place .bar { display:inline-flex; align-items:center; gap:.28em; background:rgba(255,255,255,.95);
        color:var(--ink); padding:.14em .6em .14em .38em; border-radius:.14em; text-shadow:none;
        box-shadow:0 .06em .25em rgba(0,0,0,.28); }
  .ty-place svg { width:.82em; height:.82em; flex:none; }
  .ty-place .sub { font-size:.34em; font-weight:600; letter-spacing:.14em; margin-top:.6em; -webkit-text-stroke:0; }
  `;
  document.head.appendChild(css);

  function mk(tag, cls, parent, text) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text != null) el.textContent = text;
    if (parent) parent.appendChild(el);
    return el;
  }
  // {詞} → 強調色；{{詞}} → 放大＋強調色
  function rich(parent, text) {
    const re = /\{\{(.+?)\}\}|\{(.+?)\}/g;
    let last = 0, m;
    text = String(text);
    while ((m = re.exec(text))) {
      if (m.index > last) mk("span", "", parent, text.slice(last, m.index));
      mk("span", m[1] ? "k big on" : "k", parent, m[1] || m[2]);
      last = re.lastIndex;
    }
    if (last < text.length) mk("span", "", parent, text.slice(last));
  }
  // def = { l:[x, y, 水平錨點, 垂直錨點, 字級], p:[...] }（l 橫式、p 直式；字級以短邊 1080 為基準）
  function root(stage, spec, cls, def) {
    const c = I.ctx, d = c.portrait ? def.p : def.l;
    const el = mk("div", "ty " + cls, stage);
    const fx = spec.x != null ? spec.x : d[0], fy = spec.y != null ? spec.y : d[1];
    const ax = spec.anchor || d[2], ay = spec.vanchor || d[3];
    el.style.left = (fx <= 1 ? fx * c.W : fx) + "px";
    el.style.top = (fy <= 1 ? fy * c.H : fy) + "px";
    el.style.translate = { left: "0", center: "-50%", right: "-100%" }[ax] + " " +
      { top: "0", center: "-50%", bottom: "-100%" }[ay];
    el.style.fontSize = (spec.size || d[4]) * (spec.scale || 1) * c.U + "px";
    el.dataset.ax = ax;
    el.style.opacity = "0";
    return el;
  }
  // 超出畫面就等比縮字（左右各留 4% 邊界）
  function fitter(el) {
    let done = false;
    return function () {
      if (done) return; done = true;
      const c = I.ctx, m = c.W * 0.04, w = el.offsetWidth, left = parseFloat(el.style.left);
      const ax = el.dataset.ax;
      const avail = ax === "left" ? c.W - m - left : ax === "right" ? left - m : 2 * (Math.min(left, c.W - left) - m);
      let k = (avail > 0 && w > avail) ? avail / w : 1;
      const maxH = c.H * 0.86;                       // 太高也縮（長清單）
      if (el.offsetHeight * k > maxH) k = maxH / el.offsetHeight;
      if (k < 1) el.style.fontSize = parseFloat(el.style.fontSize) * k + "px";
    };
  }
  // 回傳 false＝不在時間內；否則處理退場淡出
  function alive(el, t, at, dOut) {
    if (t < at[0] || t > at[1]) { el.style.opacity = "0"; return false; }
    const x = I.still ? 0 : prog(t, at[1] - dOut, dOut);   // 出審核圖時不淡出,截到的是「全部出現完」的樣子
    el.style.opacity = String(1 - x * x);
    return true;
  }
  const tickAt = (spec, i, first, gap) =>
    (spec.ticks && spec.ticks[i] != null) ? spec.ticks[i] : spec.at[0] + first + i * gap;
  const asLines = (v) => [].concat(v || []).flatMap((s) => String(s).split("\n"));
  const parseClock = (v) => typeof v === "number" ? v :
    String(v).split(":").reduce((a, b) => a * 60 + parseFloat(b), 0);
  const two = (n) => String(Math.floor(n)).padStart(2, "0");
  const clock = (s, parts) => parts >= 3
    ? two(s / 3600) + ":" + two((s % 3600) / 60) + ":" + two(s % 60)
    : two(s / 60) + ":" + two(s % 60);

  /* 關鍵字標色／句子裡放大一個詞：{kind:"keyColor"|"bigWord", at, lines:["最複雜的就是{剪片}"], keyAt} */
  function typeLine(stage, spec) {
    const el = root(stage, spec, "ty-line", spec.kind === "bigWord"
      ? { l: [.5, .80, "center", "center", 108], p: [.5, .70, "center", "center", 84] }
      : { l: [.5, .78, "center", "center", 140], p: [.5, .69, "center", "center", 104] });
    const rows = asLines(spec.lines || spec.text).map((s) => { const r = mk("div", "ty-row", el); rich(r, s); return r; });
    const keys = [...el.querySelectorAll(".k")];
    const fit = fitter(el), tin = spec.at[0];
    const keyAt = spec.keyAt != null ? spec.keyAt : tin + 0.25 + rows.length * 0.1;
    return function (t) {
      fit();
      if (!alive(el, t, spec.at, 0.2)) return;
      rows.forEach((r, i) => {
        const p = outCubic(prog(t, tickAt(spec, i, 0, 0.1), 0.3));   // ticks 可指定每一行出現的秒數
        r.style.opacity = String(p);
        r.style.transform = "translateY(" + (1 - p) * 0.35 + "em)";
      });
      const kp = prog(t, keyAt, 0.3);
      keys.forEach((k) => {
        if (k.classList.contains("big")) {
          k.style.opacity = String(Math.min(kp * 4, 1));
          k.style.transform = "scale(" + (0.55 + 0.45 * outBack(kp)) + ")";
        } else {
          k.classList.toggle("on", kp > 0);
          k.style.transform = "scale(" + (1 + 0.14 * Math.sin(Math.PI * kp)) + ")";
        }
      });
    };
  }

  /* 單字爆點：{kind:"punch", at, text:"但是"}（一到四個字） */
  function punch(stage, spec) {
    const el = root(stage, spec, "ty-punch", { l: [.5, .74, "center", "center", 300], p: [.5, .64, "center", "center", 280] });
    const chars = [...String(spec.text || "")].map((ch) => mk("span", "ch", el, ch));
    const fit = fitter(el), tin = spec.at[0];
    return function (t) {
      fit();
      if (!alive(el, t, spec.at, 0.18)) return;
      chars.forEach((c, i) => {
        const p = prog(t, tin + i * 0.09, 0.32);
        c.style.opacity = String(Math.min(p * 3, 1));
        c.style.transform = "scale(" + (1.7 - 0.7 * outBack(p)) + ")";
      });
    };
  }

  /* 劃掉換字＋計時器：{kind:"swapTimer", at, before:"拍一天，剪", old:"三天", new:"幾分鐘", after, swapAt, timer:{from:"72:00:00", to:"00:04:00"}} */
  function swapTimer(stage, spec) {
    const el = root(stage, spec, "ty-swap", { l: [.5, .34, "center", "center", 64], p: [.5, .60, "center", "center", 66] });
    const line = mk("div", "", el);
    if (spec.before) mk("span", "", line, spec.before);
    const old = mk("span", "old", line, spec.old || "");
    const strike = mk("i", "strike", old);
    const nw = mk("span", "new", line, spec.new || "");
    if (spec.after) mk("span", "", line, spec.after);
    let timer = null, from = 0, to = 0, parts = 2;
    if (spec.timer) {
      timer = mk("div", "timer", el);
      from = parseClock(spec.timer.from); to = parseClock(spec.timer.to);
      parts = Math.max(String(spec.timer.from).split(":").length, String(spec.timer.to).split(":").length);
    }
    const fit = fitter(el), tin = spec.at[0];
    const swapAt = spec.swapAt != null ? spec.swapAt : tin + 0.8;
    return function (t) {
      fit();
      if (!alive(el, t, spec.at, 0.25)) return;
      const p = outCubic(prog(t, tin, 0.35));
      line.style.opacity = String(p);
      line.style.transform = "translateY(" + (1 - p) * 0.3 + "em)";
      const sp = outCubic(prog(t, swapAt, 0.25));
      strike.style.transform = "scaleX(" + sp + ")";
      old.style.opacity = String(1 - 0.45 * sp);
      const np = outCubic(prog(t, swapAt + 0.18, 0.3));
      nw.style.opacity = String(np);
      nw.style.transform = "translateX(" + (1 - np) * 0.4 + "em)";
      if (timer) {
        const tp = outCubic(prog(t, swapAt + 0.1, spec.timer.dur || 1.4));
        const txt = clock(from + (to - from) * tp, parts);
        if (timer.dataset.v !== txt) {            // 每個數字固定寬度，跳動時不會左右晃
          timer.dataset.v = txt;
          timer.innerHTML = [...txt].map((ch) => ch === ":" ? '<b class="c">:</b>' : "<b>" + ch + "</b>").join("");
        }
        timer.style.opacity = String(outCubic(prog(t, tin + 0.15, 0.35)));
      }
    };
  }

  /* 角落編號清單：{kind:"cornerList", at, items:[...], ticks:[...], side:"right"|"left"} */
  function cornerList(stage, spec) {
    const left = spec.side === "left";
    const el = root(stage, spec, "ty-clist",
      { l: [left ? .06 : .70, .5, "left", "center", 80], p: [spec.side === "right" ? .62 : .06, .11, "left", "top", 48] });
    const rail = mk("i", "rail", el);
    const rows = (spec.items || []).map((s, i) => {
      const r = mk("div", "row", el);
      mk("span", "no", r, String(i + 1).padStart(2, "0"));
      rich(mk("span", "tx", r), s);
      return r;
    });
    const fit = fitter(el);
    return function (t) {
      fit();
      if (!alive(el, t, spec.at, 0.25)) return;
      let shown = 0;
      rows.forEach((r, i) => {
        const p = outCubic(prog(t, tickAt(spec, i, 0.2, 0.45), 0.35));
        shown += p;
        r.style.opacity = String(p);
        r.style.transform = "translateX(" + (p - 1) * 0.4 + "em)";
      });
      rail.style.transform = "scaleY(" + (rows.length ? shown / rows.length : 0) + ")";
    };
  }

  /* 圖示一個一個出現：{kind:"iconRow", at, label:"還有", icons:[{img:"我的圖.png"}|{text:"Pr", bg:"#2A0A5E", color:"#D7B8FF"}], caption, ticks} */
  function iconRow(stage, spec) {
    const el = root(stage, spec, "ty-icons", { l: [.5, .74, "center", "center", 74], p: [.5, .60, "center", "center", 64] });
    const lab = spec.label ? mk("div", "lab", el, spec.label) : null;
    const box = mk("div", "ics", el);
    const ics = (spec.icons || []).map((ic) => {
      const d = mk("div", "ic", box);
      if (ic.img) { const im = mk("img", "", d); im.src = ic.img; }
      else {
        const s = mk("span", "", d, ic.text || "");
        d.style.background = ic.bg || "#FFFFFF"; s.style.color = ic.color || "#161616";
      }
      return d;
    });
    const cap = spec.caption ? mk("div", "cap", el) : null;
    if (cap) rich(cap, spec.caption);
    const fit = fitter(el), tin = spec.at[0];
    const capAt = spec.capAt != null ? spec.capAt : tickAt(spec, Math.max(ics.length - 1, 0), 0.15, 0.3) + 0.25;
    return function (t) {
      fit();
      if (!alive(el, t, spec.at, 0.25)) return;
      if (lab) lab.style.opacity = String(outCubic(prog(t, tin, 0.3)));
      ics.forEach((d, i) => {
        const p = prog(t, tickAt(spec, i, 0.15, 0.3), 0.38);
        d.style.opacity = String(Math.min(p * 3, 1));
        d.style.transform = "scale(" + (0.4 + 0.6 * outBack(p)) + ")";
      });
      if (cap) {
        const p = outCubic(prog(t, capAt, 0.4));
        cap.style.opacity = String(p);
        cap.style.filter = "blur(" + (1 - p) * 8 + "px)";
        cap.querySelectorAll(".k").forEach((k) => k.classList.add("on"));
      }
    };
  }

  /* 整頁清單＋螢光筆：{kind:"fullList", at, items:["用影像說故事的{能力}", ...], ticks}（整頁蓋住畫面） */
  function fullList(stage, spec) {
    const page = mk("div", "ty-page", stage);
    page.style.opacity = "0";
    const el = root(page, spec, "ty-flist", { l: [.5, .40, "center", "center", 128], p: [.5, .40, "center", "center", 96] });
    el.style.textAlign = "left";
    el.style.opacity = "1";
    const rows = (spec.items || []).map((s, i) => {
      const r = mk("div", "row", el);
      mk("span", "no", r, (i + 1) + ".");
      const tx = mk("span", "tx", r);
      rich(tx, s);
      let marks = [...tx.querySelectorAll(".k")];
      if (!marks.length) { tx.classList.add("mark"); marks = [tx]; }
      const hls = marks.map((m) => { m.classList.add("mark"); return mk("i", "hl", m); });
      return { r, hls };
    });
    const fit = fitter(el), tin = spec.at[0];
    return function (t) {
      fit();
      if (t < spec.at[0] || t > spec.at[1]) { page.style.opacity = "0"; return; }
      const x = I.still ? 0 : prog(t, spec.at[1] - 0.25, 0.25);
      page.style.opacity = String(outCubic(prog(t, tin, 0.25)) * (1 - x));
      rows.forEach((row, i) => {
        const at = tickAt(spec, i, 0.3, 0.9);
        const p = outCubic(prog(t, at, 0.35));
        row.r.style.opacity = String(p);
        row.r.style.transform = "translateX(" + (p - 1) * 0.5 + "em)";
        const hp = outCubic(prog(t, at + 0.3, 0.32));
        row.hls.forEach((h) => { h.style.transform = "scaleX(" + hp + ")"; });
      });
    };
  }

  /* 片頭標題：{kind:"openTitle", at, over:"藍諾攝影學院 · 課程試看", title:"口袋裡的電影院", sub:"Pocket 3 & 4 & 4P"} */
  function openTitle(stage, spec) {
    const el = root(stage, spec, "ty-open", { l: [.5, .40, "center", "center", 126], p: [.5, .58, "center", "center", 106] });
    const over = spec.over ? mk("div", "over", el, spec.over) : null;
    const ttl = mk("div", "ttl", el);
    rich(ttl, spec.title || "");
    const sub = spec.sub ? mk("div", "sub", el, spec.sub) : null;
    const fit = fitter(el), tin = spec.at[0];
    return function (t) {
      fit();
      if (!alive(el, t, spec.at, 0.3)) return;
      if (over) over.style.opacity = String(outCubic(prog(t, tin, 0.4)));
      const p = outCubic(prog(t, tin + 0.1, 0.55));
      ttl.style.opacity = String(p);
      ttl.style.transform = "scale(" + (1.08 - 0.08 * p) + ")";
      ttl.style.filter = "blur(" + (1 - p) * 10 + "px)";
      ttl.querySelectorAll(".k").forEach((k) => k.classList.add("on"));
      if (sub) sub.style.opacity = String(outCubic(prog(t, tin + 0.45, 0.4)));
    };
  }

  /* 圓章＋選項：{kind:"badgeOptions", at, label:"再送你", badge:"二選一", options:["一張機票","AI 團隊一整年"], or:"或", ticks, side} */
  function badgeOptions(stage, spec) {
    const right = spec.side === "right";
    const el = root(stage, spec, "ty-badge",
      { l: [right ? .78 : .22, .5, "center", "center", 84], p: [.5, .585, "center", "center", 62] });
    const lab = spec.label ? mk("div", "lab", el, spec.label) : null;
    const bdWrap = mk("div", "", el);
    const bd = mk("div", "bd", bdWrap);
    mk("span", "", bd, spec.badge || "");
    const opts = [];
    (spec.options || []).forEach((s, i) => {
      const group = [];
      if (i > 0) group.push(mk("div", "or", el, spec.or || "或"));
      const o = mk("div", "opt", el); rich(o, s); group.push(o);
      opts.push(group);
    });
    const fit = fitter(el), tin = spec.at[0];
    return function (t) {
      fit();
      if (!alive(el, t, spec.at, 0.25)) return;
      if (lab) lab.style.opacity = String(outCubic(prog(t, tin, 0.3)));
      const bp = prog(t, tin + 0.12, 0.4);
      bd.style.opacity = String(Math.min(bp * 3, 1));
      bd.style.transform = "scale(" + (0.3 + 0.7 * outBack(bp)) + ")";
      opts.forEach((group, i) => {
        const p = outCubic(prog(t, tickAt(spec, i, 0.6, 0.7), 0.35));
        group.forEach((g) => {
          g.style.opacity = String(p);
          g.style.transform = "translateY(" + (1 - p) * 0.3 + "em)";
          g.querySelectorAll(".k").forEach((k) => k.classList.add("on"));
        });
      });
    };
  }

  /* 角落小標籤：{kind:"cornerTag", at, chip:"設定", text:"紋理 -1 去數位感"} */
  function cornerTag(stage, spec) {
    const el = root(stage, spec, "ty-tag", { l: [.035, .055, "left", "top", 32], p: [.05, .115, "left", "top", 38] });
    if (spec.chip) mk("span", "chip", el, spec.chip);
    rich(mk("span", "tx", el), spec.text || "");
    const fit = fitter(el), tin = spec.at[0];
    return function (t) {
      fit();
      if (!alive(el, t, spec.at, 0.25)) return;
      const p = outCubic(prog(t, tin, 0.35));
      el.style.opacity = String(parseFloat(el.style.opacity) * p);
      el.style.transform = "translateX(" + (p - 1) * 1 + "em)";
      el.querySelectorAll(".k").forEach((k) => k.classList.add("on"));
    };
  }

  /* 地點標籤：{kind:"placeTag", at, text:"紐西蘭・瓦納卡", sub:"南 44.69330，東 169.16510"} */
  function placeTag(stage, spec) {
    const el = root(stage, spec, "ty-place", { l: [.5, .14, "center", "center", 60], p: [.5, .15, "center", "center", 58] });
    const bar = mk("div", "bar", el);
    bar.innerHTML = '<svg viewBox="0 0 24 24"><path d="M12 1.5c-4.4 0-8 3.4-8 7.8 0 5.6 8 13.2 8 13.2s8-7.6 8-13.2c0-4.4-3.6-7.8-8-7.8zm0 10.9a3.2 3.2 0 1 1 0-6.4 3.2 3.2 0 0 1 0 6.4z" fill="var(--ac)" stroke="var(--ink)" stroke-width="1.1"/></svg>';
    const pin = bar.firstChild;
    mk("span", "", bar, spec.text || "");
    const sub = spec.sub ? mk("div", "sub", el, spec.sub) : null;
    const fit = fitter(el), tin = spec.at[0];
    return function (t) {
      fit();
      if (!alive(el, t, spec.at, 0.25)) return;
      const p = outCubic(prog(t, tin, 0.45));
      bar.style.clipPath = "inset(-20% " + (1 - p) * 100 + "% -20% -5%)";
      const pp = prog(t, tin + 0.1, 0.4);
      pin.style.transform = "translateY(" + (outBack(pp) - 1) * 0.5 + "em)";
      if (sub) sub.style.opacity = String(outCubic(prog(t, tin + 0.4, 0.35)));
    };
  }

  Object.assign(I.builders, {
    keyColor: typeLine, bigWord: typeLine, punch, swapTimer, cornerList,
    iconRow, fullList, openTitle, badgeOptions, cornerTag, placeTag,
  });
  I.typeKinds = ["keyColor", "bigWord", "punch", "swapTimer", "cornerList",
    "iconRow", "fullList", "openTitle", "badgeOptions", "cornerTag", "placeTag"];
})();
