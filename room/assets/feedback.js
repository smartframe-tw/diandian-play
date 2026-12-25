(function () {
  const TO = 'support@smartframe.com.tw';   
  const TAG = '[點點剪反饋]';
  const errs = [];
  const keep = (m) => { m = String(m || '').slice(0, 300); if (m && errs[errs.length - 1] !== m) { errs.push(m); if (errs.length > 3) errs.shift(); } };
  window.addEventListener('error', (e) => keep(e.message + (e.filename ? ` (${e.filename.split('/').pop()}:${e.lineno})` : '')));
  window.addEventListener('unhandledrejection', (e) => keep('Promise：' + (e.reason && (e.reason.message || e.reason))));
  const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const call = (f) => { try { return typeof f === 'function' ? f() : f; } catch (e) { return ''; } };
  function mount(opt) {
    opt = opt || {};
    const css = document.createElement('style');
    css.textContent = `
#ddfbBtn{position:fixed;left:14px;bottom:14px;z-index:9998;background:#fff;color:#444;border:1px solid #ccc;border-radius:18px;
 padding:6px 14px;font-size:14px;cursor:pointer;box-shadow:0 2px 8px rgba(0,0,0,.12)}
#ddfbBtn:hover{background:#f6f6f6}
#ddfbBtn.ddfbInline{position:static;box-shadow:none;margin-right:8px}
#ddfbOv{position:fixed;inset:0;background:rgba(0,0,0,.35);z-index:9999;display:none;align-items:center;justify-content:center}
#ddfbBox{background:#fff;color:#222;border-radius:12px;width:min(520px,92vw);max-height:90vh;overflow:auto;padding:20px 22px;font-size:15px;line-height:1.6}
#ddfbBox h3{margin:0 0 8px;font-size:18px}
#ddfbBox textarea{width:100%;box-sizing:border-box;height:84px;font-size:16px;padding:8px;border:1px solid #bbb;border-radius:8px}
#ddfbBox pre{background:#f4f4f4;border-radius:8px;padding:8px 10px;font-size:14px;white-space:pre-wrap;word-break:break-all;margin:6px 0}
#ddfbBox .row{display:flex;gap:8px;justify-content:flex-end;margin-top:12px;flex-wrap:wrap}
#ddfbBox button{font-size:15px;padding:7px 14px;border-radius:8px;border:1px solid #bbb;background:#fff;cursor:pointer}
#ddfbBox button.go{background:#2b6cb0;color:#fff;border-color:#2b6cb0}
#ddfbBox .note{color:#666;font-size:14px}`;
    document.head.appendChild(css);
    const b = document.createElement('button');
    b.id = 'ddfbBtn'; b.type = 'button'; b.textContent = '🐞 回報問題';
    const ov = document.createElement('div');
    ov.id = 'ddfbOv';
    ov.innerHTML = `<div id="ddfbBox" role="dialog" aria-label="回報問題">
<h3>回報問題給智影視界</h3>
<div>發生什麼事？一句話就好</div>
<textarea id="ddfbText" placeholder="例：按了送出沒有反應"></textarea>
<div style="margin-top:8px">會一起附上（不含你的影片、照片、聲音）：</div>
<pre id="ddfbAuto"></pre>
<label id="ddfbSumL" style="display:none"><input type="checkbox" id="ddfbSum"> 附上這支片的設定摘要（可能有你的片名和選項，要附才勾）</label>
<pre id="ddfbSumP" style="display:none"></pre>
<div class="note">想附截圖：按「用信箱寄出」後，在信裡自己貼上。寄到 ${esc(TO)}，寄出前你都看得到整封信。</div>
<div class="row"><button type="button" id="ddfbCopy">複製內容</button><button type="button" id="ddfbX">取消</button><button type="button" class="go" id="ddfbGo">用信箱寄出</button></div>
<div class="note" id="ddfbMsg"></div></div>`;
    const host = opt.into && (typeof opt.into === 'string' ? document.querySelector(opt.into) : opt.into);
    if (host) { b.classList.add('ddfbInline'); host.insertBefore(b, opt.before ? host.querySelector(opt.before) : null); }
    else document.body.appendChild(b);
    document.body.appendChild(ov);
    const $ = (id) => document.getElementById(id);
    function auto() {
      const v = call(opt.version) || '?';
      const lines = [`程式：${opt.app || '點點剪'} ${v}`, `發生在：${call(opt.step) || '（沒抓到）'}`,
        `錯誤訊息：${errs.length ? errs.join('／') : '（沒有）'}`, `裝置：${navigator.platform || '?'}`];
      return { v, text: lines.join('\n') };
    }
    function mail() {
      const a = auto(), say = $('ddfbText').value.trim();
      let body = `問題：${say}\n\n${a.text}`;
      if ($('ddfbSum').checked) body += `\n\n設定摘要：\n${$('ddfbSumP').textContent}`;
      const subject = `${TAG} ${opt.app || '點點剪'} ${a.v}｜${say.slice(0, 24)}`;
      return { subject, body: body.slice(0, 1800) };   
    }
    b.onclick = () => {
      $('ddfbAuto').textContent = auto().text;
      const s = call(opt.summary);
      $('ddfbSumL').style.display = s ? '' : 'none'; $('ddfbSum').checked = false;
      $('ddfbSumP').textContent = s || ''; $('ddfbSumP').style.display = 'none';
      $('ddfbMsg').textContent = ''; ov.style.display = 'flex'; $('ddfbText').focus();
    };
    $('ddfbSum').onchange = () => { $('ddfbSumP').style.display = $('ddfbSum').checked ? '' : 'none'; };
    $('ddfbX').onclick = () => { ov.style.display = 'none'; };
    ov.onclick = (e) => { if (e.target === ov) ov.style.display = 'none'; };
    const need = () => { if ($('ddfbText').value.trim()) return true; $('ddfbMsg').textContent = '請先寫一句發生什麼事'; $('ddfbText').focus(); return false; };
    $('ddfbGo').onclick = () => {
      if (!need()) return;
      const m = mail();
      location.href = `mailto:${TO}?subject=${encodeURIComponent(m.subject)}&body=${encodeURIComponent(m.body)}`;
      $('ddfbMsg').textContent = `沒有跳出信件程式（例如你用網頁版 Gmail）：按「複製內容」，自己寄到 ${TO}，主旨照貼上的第一行。`;
    };
    $('ddfbCopy').onclick = async () => {
      if (!need()) return;
      const m = mail(), t = `寄到：${TO}\n主旨：${m.subject}\n\n${m.body}`;
      try { await navigator.clipboard.writeText(t); $('ddfbMsg').textContent = '✅ 複製好了，貼到你的信箱寄出就可以'; }
      catch (e) { $('ddfbAuto').textContent = t; $('ddfbMsg').textContent = '這裡不能自動複製：請把上面灰色框的字選起來複製'; }
    };
  }
  window.DDFeedback = { mount, keep };
})();
