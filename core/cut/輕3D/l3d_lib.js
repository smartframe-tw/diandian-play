// 點點剪「輕 3D」共用程式庫。
// 範本載入順序：three.min.js → flat_lib.js（文字浮現、螢光筆、顆粒、音效規則共用）→ l3d_lib.js。
// 精緻化手法都在這裡，換題目只改範本的物件和 scene()：
//  - 柔和棚拍光：天空光＋主光（柔和陰影）＋冷色補光，地面只留陰影（物件像浮在無限背景上）
//  - 物件一律圓角（rbox／coin），材質霧面不反光，顏色走粉彩
//  - 鏡頭用 L3.camKeys：關鍵格之間 ease-in-out 平移＋手持微晃，不硬切
//  - 文字疊在 3D 上面的 SVG（用 flat_lib 的 rise／sweep），標籤用 L3.toScreen 跟著物件走
const L3 = {
  init(o = {}) {
    const cv = document.getElementById('gl');
    const r = new THREE.WebGLRenderer({ canvas: cv, antialias: true, preserveDrawingBuffer: true });
    r.setPixelRatio(window.devicePixelRatio || 1);
    r.setSize(W, H, false);
    r.shadowMap.enabled = true;
    r.shadowMap.type = THREE.PCFSoftShadowMap;
    r.toneMapping = THREE.ACESFilmicToneMapping;
    r.toneMappingExposure = o.exposure || 1.0;
    r.outputColorSpace = THREE.SRGBColorSpace;
    const sc = new THREE.Scene();
    sc.background = new THREE.Color(o.bg || '#EEF3FF');
    const cam = new THREE.PerspectiveCamera(o.fov || 28, W / H, 0.5, 300);
    sc.add(new THREE.HemisphereLight('#ffffff', o.ground || '#cdbfae', 1.5));
    const sun = new THREE.DirectionalLight('#fff4e6', 2.4);
    sun.position.set(7, 14, 9);
    sun.castShadow = true;
    sun.shadow.mapSize.set(2048, 2048);
    const s = sun.shadow.camera;
    Object.assign(s, { left: -14, right: 14, top: 14, bottom: -14, near: 1, far: 60 });
    sun.shadow.bias = -0.0004;
    sun.shadow.normalBias = 0.02;
    sc.add(sun);
    const fill = new THREE.DirectionalLight('#dbe6ff', 0.7);
    fill.position.set(-9, 5, -3);
    sc.add(fill);
    const g = new THREE.Mesh(new THREE.PlaneGeometry(400, 400), new THREE.ShadowMaterial({ opacity: o.shadow || 0.16 }));
    g.rotation.x = -Math.PI / 2;
    g.receiveShadow = true;
    sc.add(g);
    Object.assign(L3, { r, sc, cam, sun });
    return L3;
  },
  mat: (c, rough = 0.62) => new THREE.MeshStandardMaterial({ color: c, roughness: rough, metalness: 0 }),
  add(m, parent) { m.traverse(x => { if (x.isMesh) { x.castShadow = true; x.receiveShadow = true } }); (parent || L3.sc).add(m); return m },
  // 圓角方塊：寬 w、高 h、深 d，底部在 y=0（長高時重建，圓角不會被拉歪）
  rboxGeo(w, h, d, rad = 0.18) {
    const b = Math.min(rad, w / 2 - 0.01, h / 2 - 0.01, d / 2 - 0.01), x = w / 2 - b, y = h / 2 - b, rr = Math.min(b * 0.9, x, y);
    const sh = new THREE.Shape();
    sh.moveTo(-x + rr, -y); sh.lineTo(x - rr, -y); sh.quadraticCurveTo(x, -y, x, -y + rr); sh.lineTo(x, y - rr);
    sh.quadraticCurveTo(x, y, x - rr, y); sh.lineTo(-x + rr, y); sh.quadraticCurveTo(-x, y, -x, y - rr); sh.lineTo(-x, -y + rr);
    sh.quadraticCurveTo(-x, -y, -x + rr, -y);
    const geo = new THREE.ExtrudeGeometry(sh, { depth: Math.max(0.001, d - 2 * b), bevelEnabled: true, bevelThickness: b, bevelSize: b, bevelSegments: 5, curveSegments: 10 });
    geo.translate(0, h / 2, -(d - 2 * b) / 2);
    geo.computeVertexNormals();
    return geo;
  },
  rbox(w, h, d, rad, c) { return new THREE.Mesh(L3.rboxGeo(w, h, d, rad), L3.mat(c)) },
  // 硬幣：有邊框、中間微凹
  coin(r = 0.9, h = 0.2, c = '#FFC145') {
    const P = [[0, 0], [r - 0.05, 0], [r, 0.04], [r, h - 0.04], [r - 0.05, h], [r * 0.8, h], [r * 0.76, h - 0.05], [0, h - 0.05]].map(a => new THREE.Vector2(a[0], a[1]));
    const m = new THREE.Mesh(new THREE.LatheGeometry(P, 64), new THREE.MeshStandardMaterial({ color: c, roughness: 0.38, metalness: 0.15 }));
    return m;
  },
  // 鏡頭關鍵格：[{t, az, el, dist, tx, ty, tz}]，角度用度；格與格之間 ease-in-out，最後加手持微晃
  camKeys(t, K) {
    let a = K[0], b = K[0];
    for (let i = 0; i < K.length; i++) { if (t >= K[i].t) { a = K[i]; b = K[i + 1] || K[i] } }
    const k = b === a ? 0 : ioCub(cl((t - a.t) / (b.t - a.t)));
    const v = f => lerp(a[f], b[f], k);
    const az = (v('az') + Math.sin(t * 0.8) * 0.6) * Math.PI / 180, el = (v('el') + Math.cos(t * 0.6) * 0.4) * Math.PI / 180, d = v('dist');
    const tg = new THREE.Vector3(v('tx'), v('ty'), v('tz'));
    L3.cam.position.set(tg.x + d * Math.cos(el) * Math.sin(az), tg.y + d * Math.sin(el), tg.z + d * Math.cos(el) * Math.cos(az));
    L3.cam.lookAt(tg);
    L3.cam.updateMatrixWorld();
  },
  // 3D 位置 → 畫面座標（給 SVG 標籤用）
  toScreen(x, y, z) { const v = new THREE.Vector3(x, y, z).project(L3.cam); return { x: (v.x + 1) / 2 * W, y: (1 - v.y) / 2 * H } },
  shot() { L3.r.render(L3.sc, L3.cam) },
};
