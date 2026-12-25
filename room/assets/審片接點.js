/* 影片審查的接點：把 assets/審片.html（電腦版點點審同一份）放進房間。

   ddReview.open({mount, url, version, title, job_id, reviewUrl, review, srt, peaks, cuts, note, state, theme})
     mount     放在哪個元素裡（元素或選擇器）；不給＝蓋滿整個畫面，會多一顆「先離開」
     url       審片版影片網址；或 blob＝影片檔案本身
     reviewUrl core/cut/審片資料.py 輸出的那個檔（.js 或 .json）；或 review＝同一份內容（物件）
     其他欄位  直接給就蓋過 review 裡的：srt（字幕檔文字，也可以寫成「字幕」）、peaks、rate、cuts、marks、subStyle、thumbs、fonts、note
     state     上次審到一半的內容；不給就用這裡自己記的
   ddReview.close()      收掉（標到一半的會記著）
   ddReview.pause()      切到別的分頁時叫它暫停
   ddReview.fit()        版面動過（例如分頁剛打開）重新量高度
   ddReview.theme('light'|'dark')
   ddReview.onSend = 資料 => …   用戶按「送出」。回傳 Promise；丟 Error、回 false 或 {error:'原因'}＝沒送成功，審片頁會說明、標的都留著
   ddReview.onState = (狀態, 是哪一支) => …   標到一半自動保存（想自己存才要接）
   ddReview.onTheme = 't' => …   用戶在審片頁切黑白天
   ddReview.onClose = () => …    用戶按「先離開」
   送出的資料長什麼樣、各欄位說明：backend/審片資料.md */
window.ddReview=(()=>{
  let F=null,O=null,FULL=false,noBack=false;
  const HERE=(document.currentScript&&document.currentScript.src)||'',mem={},K='ddReview.';
  const get=k=>{try{const v=localStorage.getItem(K+k);if(v!=null)return JSON.parse(v)}catch(e){}return k in mem?mem[k]:null};
  const set=(k,v)=>{mem[k]=v;try{if(v==null){delete mem[k];localStorage.removeItem(K+k)}else localStorage.setItem(K+k,JSON.stringify(v))}catch(e){}};
  const base=()=>new URL('.',HERE||new URL('assets/x',document.baseURI)).href;
  const key=o=>'state.'+(o.job_id||o.title||'影片')+'.v'+(o.version||1);
  const post=m=>{if(F&&F.contentWindow)F.contentWindow.postMessage(m,'*')};
  /* 後端有做 dd_review_state，換手機或重新整理才接得回來；沒有就只記在這個瀏覽器，不吵用戶 */
  const back=async(o,state)=>{if(noBack||!o.job_id||typeof window.DD_CALL!=='function')return null;
    try{const r=await window.DD_CALL('dd_review_state',{job_id:o.job_id,version:o.version||1,...(state===undefined?{}:{state_json:state?JSON.stringify(state):''})});
      if(!r||r.error){noBack=true;return null}return r.state_json?JSON.parse(r.state_json):null}catch(e){noBack=true;return null}};
  let bT=0;const backSoon=(o,s)=>{clearTimeout(bT);bT=setTimeout(()=>back(o,s),4000)};
  /* 審片資料：先用 fetch 讀；放檔案的網站不准跨站讀，就改用 script 標籤（所以輸出成 .js） */
  let jsonpN=0;
  const parse=t=>JSON.parse(t.slice(t.indexOf('{'),t.lastIndexOf('}')+1));
  async function data(u){try{const r=await fetch(u);if(r.ok)return parse(await r.text())}catch(e){}
    return new Promise(ok=>{const n=++jsonpN,s=document.createElement('script');window.ddReviewData=d=>{if(n===jsonpN)ok(d)};s.src=u;s.onload=()=>setTimeout(()=>ok(null),50);s.onerror=async()=>{try{ok(parse(await (await ddReview.getFile(u)).text()))}catch(e){ok(null)}};document.head.appendChild(s);setTimeout(()=>ok(null),20000)})}
  async function info(o){
    const r=o.review||(o.reviewUrl?await data(o.reviewUrl):null)||{},x={...r};
    for(const k of ['url','blob','version','title','path','peaks','rate','cuts','marks','subStyle','thumbs','fonts','note','cues','lite','other'])if(o[k]!=null)x[k]=o[k];
    const srt=o.srt||o['字幕'];if(typeof srt==='string'&&srt.includes('-->')){x.srtText=srt;if(!o.cues){delete x.cues;if(!o.marks)delete x.marks}}
    x.title=x.title||'影片';x.version=x.version||1;
    x.state=o.state||get(key(o))||await back(o)||x.state||null;
    x.closable=o.closable!=null?o.closable:!o.mount;x.base=base();
    if(x.url&&!x.blob&&ddReview.rescue){const b=await ddReview.rescue(x.url);if(b)x.blob=b}   // 影片網址播不動，改用後端送來的檔
    const D=window.DD_ASSETS;if(D)x.assets=Object.fromEntries(Object.entries(D).filter(([k])=>/^(clip|審片)\//.test(k)));
    return x}
  /* 放在房間裡時，高度＝從它的位置到畫面最下面；全螢幕＝蓋滿 */
  function fit(){if(!F||!O)return;
    if(FULL||!O.mount)F.style.cssText='position:fixed;inset:0;width:100%;height:100%;border:0;z-index:9000;background:#121c19';
    else{F.style.cssText='display:block;width:100%;border:0;background:#121c19';const top=F.getBoundingClientRect().top+window.scrollY;F.style.height=(O.height||Math.max(420,window.innerHeight-Math.max(0,top)))+'px'}}
  function open(o){
    if(F)close();O=o;FULL=false;const f=F=document.createElement('iframe');f.title='影片審查';f.id='ddReviewFrame';
    f.allow='microphone *; fullscreen *; clipboard-write *; autoplay *';f.setAttribute('allowfullscreen','');
    f.name='ddr:'+JSON.stringify({prefs:get('prefs')||{},theme:o.theme||(document.body.classList.contains('light')?'light':'')});
    f.info=info(o);
    if(window.DD_REVIEW_HTML)f.srcdoc=window.DD_REVIEW_HTML;else f.src=base()+encodeURIComponent('審片.html');
    const m=typeof o.mount==='string'?document.querySelector(o.mount):o.mount;(m||document.body).appendChild(f);fit();
    clearTimeout(deadT);deadT=setTimeout(()=>{if(F===f&&!f.ready)plain(f,o,m)},9000);
    return f.info.then(()=>true)}
  /* 審片頁的程式被平台擋掉時的備用：至少看得到影片、打得了意見、送得出去 */
  let deadT=0;async function plain(f,o,m){const i=await f.info;if(F!==f)return;const d=document.createElement('div');d.id='ddReviewPlain';d.style.cssText='max-width:760px;margin:0 auto;padding:14px';
    const v=document.createElement('video');v.controls=true;v.playsInline=true;v.style.cssText='width:100%;max-height:60vh;background:#000;border-radius:10px';v.src=i.blob?URL.createObjectURL(i.blob):i.url||'';
    const t=document.createElement('textarea');t.placeholder='要改哪裡？寫第幾秒、改什麼，一行一件。沒有要改就直接按過案';t.style.cssText='width:100%;min-height:110px;margin:10px 0;font:inherit;padding:10px';
    const n=document.createElement('p');n.textContent='完整的審片畫面在這個房間打不開，先用這個簡單版。';const a=document.createElement('button'),b=document.createElement('button');a.className='main big';a.textContent='✓ 過案，輸出高畫質';b.className='big';b.textContent='照我寫的改';
    const go=async ok=>{const x=t.value.trim();if(!ok&&!x)return t.focus();a.disabled=b.disabled=true;try{await ddReview.onSend({'過案':ok,'片名':o.title,'版本':o.version||1,'意見':ok?[]:x.split('\n').filter(Boolean).map(y=>({'內容':y})),'修改清單':ok?'':x})}catch(e){n.textContent='沒送出去：'+(e&&e.message||e);a.disabled=b.disabled=false}};
    a.onclick=()=>go(true);b.onclick=()=>go(false);d.append(n,v,t,b,a);f.replaceWith(d);F=d}
  function close(){if(!F)return;post({type:'ddpause'});F.remove();F=null;O=null;FULL=false}
  addEventListener('message',async e=>{const d=e.data||{};if(!F||e.source!==F.contentWindow)return;const f=F,o=O;
    if(d.type==='ddtheme'){if(ddReview.onTheme)ddReview.onTheme(d.t)}
    else if(d.dd==='rev-ready'){f.ready=true;const i=await f.info;if(F===f){post({dd:'rev-open',info:i});if(matchMedia('(hover:hover)').matches)f.focus({preventScroll:true})}}
    else if(d.dd==='rev-pref'){const p=get('prefs')||{};p[d.k]=d.v;set('prefs',p)}
    else if(d.dd==='rev-state'){const s=d.state;set(key(o),s);if(ddReview.onState)try{ddReview.onState(s,{job_id:o.job_id,version:o.version,title:o.title})}catch(x){}
      backSoon(o,{...s,comments:s.comments.map(c=>({...c,thumb:undefined}))})}   // 存到後端的不帶小圖，打開時再補
    else if(d.dd==='rev-send'){let error='';
      try{if(typeof ddReview.onSend!=='function')throw new Error('房間還沒接上送出');const r=await ddReview.onSend(d.data);if(r===false)error='連線斷了';else if(r&&r.error)error=String(r.error)}catch(x){error=String(x&&x.message||x)}
      if(!error){set(key(o),null);clearTimeout(bT);back(o,null)}
      if(f.contentWindow)f.contentWindow.postMessage({dd:'rev-ack',id:d.id,error},'*')}
    else if(d.dd==='rev-file'){let error='',name='';try{if(typeof ddReview.onFile!=='function')throw new Error('房間還沒接上附檔');name=await ddReview.onFile(d.file,d.name)}catch(x){error=String(x&&x.message||x)}
      if(f.contentWindow)f.contentWindow.postMessage({dd:'rev-ack',id:d.id,error,name},'*')}
    else if(d.dd==='rev-fs'){FULL=!!d.on;fit()}
    else if(d.dd==='rev-close'){close();if(ddReview.onClose)ddReview.onClose()}});
  addEventListener('resize',fit);document.addEventListener('fullscreenchange',()=>setTimeout(fit,60));
  /* 滑鼠點過外面之後，快速鍵還是要有用 */
  addEventListener('keydown',e=>{const t=e.target;if(!F||!F.getClientRects().length||t!==document.body&&t!==document.documentElement)return;
    if(e.ctrlKey||e.metaKey?!/^z$/i.test(e.key):!/^( |ArrowLeft|ArrowRight|,|\.|x|v|Delete|Backspace|Escape)$/i.test(e.key))return;
    e.preventDefault();post({dd:'rev-key',key:e.key,code:e.code,ctrl:e.ctrlKey,meta:e.metaKey,alt:e.altKey})});
  return{open,close,fit,pause:()=>post({type:'ddpause'}),theme:t=>post({type:'ddtheme',t}),get isOpen(){return !!F},rescue:null,getFile:null,onSend:null,onFile:null,onState:null,onTheme:null,onClose:null}})();
