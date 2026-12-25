// 點點剪「扁平說明動畫」共用程式庫。範本 html 用 <script src="flat_lib.js"></script> 載入。
// 精緻化的手法都在這裡，換題目只改範本的 scene()：
//  - 線寬全片統一 SW；小東西用不描邊的實心小圖示（見範例 mini()）
//  - 進場一律 ease-out（oCub／oBack），回彈係數 ≤ 1.6，不從 0 放大起跳的東西要配淡入
//  - 掉落用 dropSquash（拉長→落地壓扁→阻尼回彈）
//  - 文字用 rise（一字一字浮上來），重點用 sweep（螢光筆畫在字下面，不壓字）
//  - 鏡頭用 FL.camera（每段推近 3.5%＋手持微晃＋重點震一下）、FL.grain（底片顆粒）
//  - 每段結束舊的東西退場（往上＋淡出），畫面上同時只留一個重點
//  - 音效寫在 window.SFX：[秒, "core/cut/音效/" 底下的檔名, dB]；配樂由輸出工具墊
const SW=8;                                   // 全片統一線寬
const cl=(x,a=0,b=1)=>Math.max(a,Math.min(b,x)), p=(t,a,d)=>cl((t-a)/d), lerp=(a,b,k)=>a+(b-a)*k;
const oBack=(x,s=1.70158)=>1+(s+1)*Math.pow(x-1,3)+s*Math.pow(x-1,2);
const oCub=x=>1-Math.pow(1-x,3), iCub=x=>x*x*x, ioCub=x=>x<.5?4*x*x*x:1-Math.pow(-2*x+2,3)/2;
const oQuad=x=>1-(1-x)*(1-x), iQuad=x=>x*x;
const rnd=i=>{const x=Math.sin(i*127.1+311.7)*43758.5453;return x-Math.floor(x)};

// 掉落＋擠壓回彈：回傳 {y:位移比例(0=到位), sx, sy}
function dropSquash(k){
  if(k<=0)return null;
  const fall=0.42;
  if(k<fall){const f=iQuad(k/fall);return {y:1-f,sx:1-0.06*f,sy:1+0.10*f}}       // 往下掉、拉長
  const r=(k-fall)/(1-fall);                                                    // 落地後阻尼回彈
  const s=Math.exp(-5*r)*Math.cos(r*Math.PI*3.2);
  return {y:Math.max(0,-0.06*Math.exp(-4*r)*Math.sin(r*Math.PI*2)),sx:1+0.16*s,sy:1-0.20*s};
}

// 文字一個字一個字浮上來（帶一點過衝）
function rise(x,y,str,size,fill,t,a,anchor='middle',stagger=0.045){
  const chars=[...str];let o='';
  const cw=size*0.98, A=c=>c===' '?cw*0.22:/[ -~]/.test(c)?cw*0.6:cw, tot=chars.reduce((s,c)=>s+A(c),0);
  let cx=anchor==='middle'?x-tot/2:x;
  chars.forEach((c,i)=>{const adv=A(c), k=p(t,a+i*stagger,0.42);
    if(k>0){const e=oBack(k,1.2), dy=(1-e)*size*0.55, op=cl(k*2.2);
      o+=`<text x="${cx+adv/2}" y="${y+dy}" font-size="${size}" fill="${fill}" text-anchor="middle" opacity="${op}" transform="rotate(${(1-e)*4} ${cx+adv/2} ${y})">${c===' '?'&#160;':c}</text>`}
    cx+=adv});
  return o;
}
const sweep=(x,y,w,h,t,a,color,d=0.35)=>{const k=oCub(p(t,a,d));return k>0?`<rect x="${x}" y="${y}" width="${w*k}" height="${h}" rx="${h/2}" fill="${color}"/>`:''};

const FL={
  // 鏡頭：segs＝每段 [開始秒, 長度]，punches＝要震一下的秒數；回傳包住畫面的 <g>
  camera(t,inner,segs,punches=[]){
    let seg=segs[0];for(const s of segs)if(t>=s[0])seg=s;
    const push=1+0.035*oQuad(cl((t-seg[0])/seg[1]));
    const punch=punches.reduce((s,a)=>{const k=t-a;return s+(k>0&&k<0.4?0.03*Math.exp(-k*12)*Math.cos(k*40):0)},0);
    const sc=push+punch, dx=Math.sin(t*0.9)*5+Math.sin(t*2.3)*2, dy=Math.cos(t*0.7)*5, rot=Math.sin(t*0.6)*0.25;
    return `<g transform="translate(${W/2} ${H/2}) rotate(${rot}) scale(${sc}) translate(${-W/2+dx} ${-H/2+dy})">${inner}</g>`;
  },
  // 背景漂浮色點（比前景慢，有視差）
  dots(t,colors,n=10){let o='';for(let i=0;i<n;i++){const x=rnd(i)*W+Math.sin(t*0.4+i)*20,y=((rnd(i+40)*(H+180)-t*(10+i%3*8))%(H+180)+(H+180))%(H+180)-90,r=16+(i%4)*14;
    o+=`<circle cx="${x}" cy="${y}" r="${r}" fill="${colors[i%colors.length]}" opacity="0.16"/>`}return o},
  // 底片顆粒（每格換 seed）
  grain(t,ink='#23304A'){const h=ink.replace('#',''),c=[0,2,4].map(i=>(parseInt(h.substr(i,2),16)/255).toFixed(2));
    return `<defs><filter id="gr" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="2" seed="${Math.floor(t*24)%9}"/><feColorMatrix values="0 0 0 0 ${c[0]}  0 0 0 0 ${c[1]}  0 0 0 0 ${c[2]}  0 0 0 0.55 0"/></filter></defs><rect width="${W}" height="${H}" filter="url(#gr)" opacity="0.10"/>`},
  // 啟動：?t=秒 只畫那一格（輸出工具用）；沒帶就循環播放（預覽用）
  start(render,dur){window.render=render;const q=new URLSearchParams(location.search);
    if(q.has('t'))render(+q.get('t'));else{const t0=performance.now();(function loop(){render(((performance.now()-t0)/1000)%dur);requestAnimationFrame(loop)})()}}
};
// 畫布大小：範本在載入 flat_lib.js 之前設 window.FLAT_W／FLAT_H（直式 1080×1920、橫式 1920×1080）
const W=window.FLAT_W||1080, H=window.FLAT_H||1920;
