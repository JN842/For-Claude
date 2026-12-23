// สถานที่ที่ใช้ซ้ำได้ทุกตอน · ลิ้นชักคือภาพประจำช่อง เปิดเรื่องและปิดเรื่องที่เดียวกันเสมอ
const Places = (() => {
  const { TAU, C, curve, oval, box, seg, shape, pencil, wood, rnd, noise, dark, light, mix, alpha, clamp, lerp, ease, soft, layer, glow, beam, shade, dust, at, text } = P, W = 1920, H = 1080;
  const EDGE = 128, L = 168, R = 1752, B = 888;      // ขอบโต๊ะ ผนังซ้าย ผนังขวา ผนังหน้าของลิ้นชัก

  /** กระดาษรองลิ้นชัก: ปฏิทินเก่า ลายดอกเล็กๆ ซีดแล้ว */
  function liner(c) {
    shape(c, [[L, -80], [R, -80], [R, B], [L, B]], '#dcc391', { tex: .5, dir: .1, wob: 0, edge: 0, sun: 0 }); c.save(); c.beginPath(); c.rect(L, 0, R - L, B); c.clip(); const r = rnd(12);
    for (let j = 0; j < 12; j++) for (let i = 0; i < 20; i++) { const x = L + 40 + i * 84 + (j % 2) * 42 + r(-3, 3), y = 30 + j * 76 + r(-3, 3), a = r(.10, .26); c.fillStyle = alpha(j % 3 ? '#a8573f' : '#6e7a48', a); for (let k = 0; k < 5; k++) { c.beginPath(); c.ellipse(x + 7 * Math.cos(k * TAU / 5), y + 7 * Math.sin(k * TAU / 5), 5.4, 3.8, k * TAU / 5, 0, TAU); c.fill(); } c.fillStyle = alpha('#6d5a34', a); c.beginPath(); c.arc(x, y, 2.6, 0, TAU); c.fill(); }
    for (let i = 0; i < 9; i++) { const x = r(L, R), y = r(0, B), s = r(50, 190), g = c.createRadialGradient(x, y, s * .6, x, y, s); g.addColorStop(0, 'rgba(140,92,44,0)'); g.addColorStop(.85, `rgba(140,92,44,${r(.05, .14)})`); g.addColorStop(1, 'rgba(140,92,44,0)'); c.fillStyle = g; c.fillRect(x - s, y - s, 2 * s, 2 * s); }
    c.restore(); pencil(c, curve([[L + 460, -20], [L + 474, 300], [L + 462, 620], [L + 478, B]], false), { color: '#9c7c48', w: 2, a: .4, pass: 1 });      // รอยพับ
  }
  function body(c) {      // ตัวลิ้นชัก ผนังไม้สามด้าน กับหน้าลิ้นชักและมือจับทองเหลือง
    liner(c); shade(c, [[L, -90], [L + 74, -90], [L + 52, B], [L, B]], .62, 20); shade(c, [[L, B - 34], [R, B - 34], [R, B + 4], [L, B + 4]], .5, 16); shade(c, [[R - 26, -90], [R, -90], [R, B], [R - 20, B]], .35, 14);
    wood(c, L - 44, -90, 44, B + 134, '#9a6540', { up: true, seed: 21 }); wood(c, R, -90, 44, B + 134, '#b27a4c', { up: true, seed: 22 }); wood(c, L - 44, B, R - L + 88, 44, '#a87047', { seed: 23 });
    c.fillStyle = 'rgba(255,226,170,.30)'; c.fillRect(L - 3, -90, 3, B + 90); c.fillRect(L, B, R - L, 3); c.fillStyle = 'rgba(40,18,10,.35)'; c.fillRect(L - 44, -90, 3, B + 134); c.fillRect(R + 41, -90, 3, B + 134);
    c.save(); c.shadowColor = 'rgba(30,12,8,.55)'; c.shadowBlur = 30; c.shadowOffsetY = 16; c.fillStyle = '#7a4a2e'; c.fillRect(L - 70, B + 40, R - L + 140, 74); c.restore(); wood(c, L - 70, B + 40, R - L + 140, 74, '#8a5636', { seed: 24 }); c.fillStyle = 'rgba(255,220,160,.32)'; c.fillRect(L - 70, B + 40, R - L + 140, 4);
    at(c, W / 2, B + 114, c => { shape(c, curve([[-104, -6, 1], [104, -6, 1], [96, 26], [54, 46], [0, 50], [-54, 46], [-96, 26]]), '#b08a48', { tex: .5, edge: .36, sun: [0, -1, .42], shadow: [6, 12, 12, .5] }); shape(c, curve([[-104, -14, 1], [104, -14, 1], [104, -2, 1], [-104, -2, 1]]), '#8f6c34', { tex: .4, edge: .3, sun: 0 }); });
  }
  /** ลิ้นชัก มองจากข้างบน · k เปิดแค่ไหน 0-1 · items(c) ของที่อยู่ข้างใน (วาดเก็บไว้ครั้งเดียว) · live(c) ของที่ขยับทุกเฟรม */
  function drawer(c, t, k, key, items, live) {
    c.drawImage(layer('floor', W, H, c => { wood(c, 0, 0, W, H, '#4a2f22', { up: true, seed: 31, knots: 3 }); for (const x of [58, 1866]) { c.fillStyle = 'rgba(20,8,6,.6)'; c.fillRect(x, 0, 5, H); } c.fillStyle = 'rgba(28,12,14,.46)'; c.fillRect(0, 0, W, H); }), 0, 0);
    const y = (k - 1) * (H - EDGE + 30); shade(c, [[L - 40, 0], [R + 130, 0], [R + 130, B + 190 + y], [L - 40, B + 190 + y]], .7, 34, '#1c0c0c');
    c.save(); c.translate(0, y); c.drawImage(layer('drawer-' + key, W, H + 200, c => { c.translate(0, 100); body(c); items(c); }), 0, -100); if (live) live(c); c.restore();
    c.drawImage(layer('desk', W, EDGE + 60, c => { c.save(); c.shadowColor = 'rgba(26,8,6,.85)'; c.shadowBlur = 44; c.shadowOffsetY = 20; c.fillStyle = '#6b4029'; c.fillRect(-60, -60, W + 120, EDGE + 60); c.restore(); wood(c, 0, 0, W, EDGE, '#8f5a38', { seed: 25 }); c.fillStyle = 'rgba(255,226,170,.38)'; c.fillRect(0, EDGE - 14, W, 3); c.fillStyle = 'rgba(40,16,8,.42)'; c.fillRect(0, EDGE - 5, W, 5); }), 0, 0);
  }
  /** แสงเย็นลอดบานเกล็ดไม้ ทอดเป็นริ้ว · k ความแรง */
  function slats(c, t, k, o = {}) {
    const sway = 5 * noise(t * .25, 3), n = o.n ?? 6, x = o.x ?? -260, y = o.y ?? -330, w = o.w ?? 2460, gap = o.gap ?? 214, th = o.th ?? 128, sl = o.slope ?? .34;
    c.save(); c.globalCompositeOperation = 'soft-light'; c.filter = 'blur(9px)'; c.globalAlpha = k; c.fillStyle = '#ffdf96'; c.beginPath(); for (let i = 0; i < n; i++) { const q = y + i * gap + sway; c.moveTo(x, q); c.lineTo(x + w, q + w * sl); c.lineTo(x + w, q + w * sl + th * 1.1); c.lineTo(x, q + th); c.closePath(); } c.fill(); c.globalCompositeOperation = 'screen'; c.globalAlpha = k * .13; c.fillStyle = '#ffb85c'; c.fill(); c.restore();
  }
  /** ป้ายกระดาษในลิ้นชัก เขียนชื่อเรื่องด้วยดินสอ · to 0-1 เขียนไปถึงไหน */
  function card(c, w, h, lines, to, small) {
    shape(c, box(-w / 2, -h / 2, w, h, 4), '#f1e4c4', { tex: .34, edge: .16, shadow: [9, 13, 15, .42], sun: [-1, -.5, .12] }); shape(c, box(-w / 2 + 14, -h / 2 + 14, w - 28, h - 28, 3), '#f1e4c4', { tex: 0, edge: 0, sun: 0, wob: 0 }); pencil(c, box(-w / 2 + 16, -h / 2 + 16, w - 32, h - 32, 4), { closed: true, color: '#a4553c', w: 2.4, a: .5, pass: 1 });
    const n = lines.length, size = small ? 84 : 92; lines.forEach((s, i) => { const y = (i - (n - 1) / 2) * size * 1.38 - (small ? 26 : 0), k = clamp(to * n - i); if (k <= 0) return; c.save(); c.beginPath(); c.rect(-w / 2, y - size, w * k, size * 2.1); c.clip(); c.globalCompositeOperation = 'multiply'; text(c, s, 0, y, size, { weight: 600, color: '#433a35', a: .95 }); c.restore(); });
    if (small && to >= 1) text(c, small.s, 0, h / 2 - 52, 34, { color: '#a4553c', a: small.a });
  }

  const settle = (t, t0, f, d) => t < t0 ? 0 : Math.sin((t - t0) * f) * Math.exp(-(t - t0) * d);
  /** ภาพเปิดช่อง: ลิ้นชักเลื่อนออก ของกลิ้งนิดหนึ่งแล้วนิ่ง สมุดเปิดเอง ปิดเอง แล้วป้ายมีชื่อเรื่อง
   *  o: { flips: [[วินาที, แผ่น], ...], arts, title: [บรรทัด], write: วินาทีที่เริ่มเขียนชื่อ, dur ความยาวฉาก, book(c) ของประจำตอนถ้าไม่ใช่สมุด } */
  function opening(c, t, o) {
    const k = ease(P.prog(t, o.open ?? .42, 1.32)) * .985 + .015 * soft(t, (o.open ?? .42) + 1.1, .5), lit = .30 + .70 * soft(t, 1.4, 3.4), z = 1 + .05 * ease(clamp(t / (o.dur ?? 20))), T = Things, stop = (o.open ?? .42) + 1.16;
    c.save(); c.translate(W * .5, H * .5); c.scale(z, z); c.translate(-W * .5, -H * .5);
    drawer(c, t, k, 'opening', c => {
      at(c, 372, 226, T.radio, -.07, .82); at(c, 356, 772, T.letter, .12, .94); at(c, 1612, 236, c => T.spool(c, C.brick), -.3, 1); at(c, 1650, 474, c => T.button(c, 25, '#d9b36a')); at(c, 1566, 806, c => T.button(c, 19, C.teal)); at(c, 1686, 700, c => T.button(c, 21, '#efe0ba')); at(c, 830, 826, T.key, -.24, .95);
    }, c => {
      const roll = settle(t, stop, 5.2, 1.5), sw = settle(t, stop, 4.4, 1.3) * 8; at(c, 812 + 26 * roll, 214 - 34 * roll, c => T.marble(c, 25, '#5d8fa0'), roll * 1.5); at(c, 730 + 18 * roll, 176 - 26 * roll, c => T.marble(c, 20, '#c46a4b'), roll * 1.3);
      at(c, 624, 512, c => card(c, 620, 352, o.title, P.prog(t, o.write ?? 1e9, 1.9)), -.026);
      T.string(c, [[978, 224], [1010, 168], [1180, 150 + sw * .4], [1390, 158], [1500, 236 + sw], [1494 + sw, 360], [1530, 470], [1536, 540]]); at(c, 1546 + sw * .4, 634, T.stub, 1.40 + sw * .004, 1.12);
      let q = 0; for (const [a, n] of o.flips ?? []) q += ease(P.prog(t, a, n < 0 ? 1.7 : 1.05)) * n; at(c, 968, 506, c => o.book ? o.book(c, t) : T.openbook(c, t, q, o.arts), .022, 1.04);
    });
    slats(c, t, .58 * lit); dust(c, t, 60, [120, 60, 1700, 960]); c.restore(); glow(c, 260, -40, 1100, '#ffca78', .28 * lit); P.finish(c, W, H);
  }

  // ---- ร้านยายอิ่ม มองจากหน้าร้าน ----
  const jar = (c, x, y, w, h, col, lid = '#b8553f') => at(c, x, y, c => { shape(c, box(-w / 2, -h, w, h, 9), mix(col, '#e9e2cc', .35), { tex: .4, edge: .3, sun: [-1, -.4, .25], paint: (c, X, Y, W, H) => { const r = rnd(Math.round(x)); for (let i = 0; i < 34; i++) { c.fillStyle = mix(col, i % 2 ? '#fff0cf' : '#5a2a1e', r(.05, .3)); c.beginPath(); c.ellipse(X + r(6, W - 6), Y + r(H * .28, H - 5), r(4, 8), r(3, 6), r(0, 3), 0, TAU); c.fill(); } } }); shape(c, box(-w / 2 + 3, -h - 13, w - 6, 16, 5), lid, { tex: .5, edge: .3 }); c.fillStyle = 'rgba(255,250,232,.42)'; c.fillRect(-w / 2 + 7, -h + 8, 5, h - 18); });
  function shelf(c, x, y, w, seed) { const r = rnd(seed), cols = ['#c4573c', '#d9a441', '#5f8f8c', '#8a8f4e', '#e2c48c', '#4d6a94', '#b9774a']; for (let q = x + 8; q < x + w - 30;) { const k = r(), W = r(24, 46), H = r(40, 84), col = cols[Math.floor(r(0, 7))]; if (k < .4) shape(c, box(q, y - H, W, H, 3), col, { tex: .5, edge: .3, seed: Math.round(q), wob: .7, paint: (c, X, Y, w) => { c.fillStyle = 'rgba(250,238,208,.72)'; c.fillRect(X + 4, Y + H * .3, w - 8, H * .32); } }); else if (k < .72) { shape(c, curve([[q + W * .3, y - H - 8, 1], [q + W * .7, y - H - 8, 1], [q + W * .72, y - H * .72], [q + W, y - H * .5], [q + W, y, 1], [q, y, 1], [q, y - H * .5], [q + W * .28, y - H * .72]]), col, { tex: .45, edge: .3, seed: Math.round(q), wob: .5 }); c.fillStyle = 'rgba(250,238,208,.7)'; c.fillRect(q + 3, y - H * .42, W - 6, H * .24); } else jar(c, q + W / 2, y, W, H * .72, col); q += W + r(4, 13); } wood(c, x, y, w, 12, '#8a5838', { seed }); shade(c, [[x, y + 12], [x + w, y + 12], [x + w, y + 28], [x, y + 28]], .4, 8); }
  const PLANK = '#8e6144';
  /** หน้าร้าน ประตูไม้พับเปิดกว้าง · sign(c) วาดป้ายเหนือประตู (ในเรื่องร้านนี้ไม่มีป้ายจนถึงฉากท้ายๆ) */
  function shopfront(c, t, o = {}) {
    c.drawImage(layer('shopfront', W, H, c => {
      const g = c.createLinearGradient(0, 0, 0, 300); g.addColorStop(0, '#f0d9a4'); g.addColorStop(1, '#f6e7c3'); c.fillStyle = g; c.fillRect(0, 0, W, H);
      for (let i = 0; i < 9; i++) wood(c, i * 214 - 4, 206, 214, 646, mix(PLANK, i % 2 ? '#7c4f38' : '#a57450', .5), { up: true, seed: 40 + i }); for (let i = 1; i < 9; i++) { c.fillStyle = 'rgba(46,20,12,.5)'; c.fillRect(i * 214 - 6, 206, 5, 646); }
      c.fillStyle = '#3a2219'; c.fillRect(470, 300, 980, 552); const q = c.createLinearGradient(0, 300, 0, 850); q.addColorStop(0, 'rgba(255,196,110,.10)'); q.addColorStop(1, 'rgba(255,196,110,.42)'); c.fillStyle = q; c.fillRect(470, 300, 980, 552);
      for (let j = 0; j < 3; j++) { shelf(c, 500, 470 + j * 122, 430, 7 + j); shelf(c, 990, 470 + j * 122, 430, 17 + j); } glow(c, 960, 380, 420, '#ffc46e', .55); shape(c, oval(960, 372, 15, 20), '#ffe9b4', { tex: 0, edge: .1 }); c.fillStyle = '#2f1b14'; c.fillRect(958, 296, 4, 62); shade(c, [[470, 300], [1450, 300], [1450, 352], [470, 352]], .6, 16);
      for (const s of [-1, 1]) for (let i = 0; i < 2; i++) { const x = s < 0 ? 372 + i * 64 : 1420 + i * 64; wood(c, x, 292, 60, 566, i ? '#7d9a92' : '#8aa79c', { up: true, seed: 61 + i + s, knots: 0 }); c.strokeStyle = 'rgba(44,56,50,.5)'; c.lineWidth = 3; c.strokeRect(x + 9, 318, 42, 214); c.strokeRect(x + 9, 556, 42, 270); c.fillStyle = 'rgba(30,20,16,.45)'; c.fillRect(x + 59, 292, 5, 566); }      // ประตูบานเฟี้ยมพับไว้สองข้าง
      wood(c, 440, 262, 1040, 40, '#7a4c33', { seed: 71 }); c.fillStyle = 'rgba(255,226,170,.25)'; c.fillRect(440, 262, 1040, 3);
      for (let i = 0; i < 49; i++) { const x = i * 40 - 10, k = i % 2; c.fillStyle = k ? '#a39f8b' : '#b4af99'; c.beginPath(); c.moveTo(x, 40); c.lineTo(x + 40, 40); c.lineTo(x + 46, 196); c.lineTo(x - 2, 196); c.fill(); } c.save(); c.globalCompositeOperation = 'soft-light'; c.globalAlpha = .7; c.fillStyle = P.pat(c, P.brush(), 1.5, 1); c.fillRect(0, 40, W, 158); c.restore(); const ru = rnd(3); for (let i = 0; i < 26; i++) { c.fillStyle = `rgba(166,84,44,${ru(.05, .15)})`; c.beginPath(); c.ellipse(ru(0, W), ru(60, 196), ru(8, 60), ru(4, 22), 0, 0, TAU); c.fill(); }
      wood(c, 0, 192, W, 20, '#6d452f', { seed: 72 }); shade(c, [[0, 212], [W, 212], [W, 330], [0, 330]], .62, 26);
      const f = c.createLinearGradient(0, 850, 0, H); f.addColorStop(0, '#b99a72'); f.addColorStop(1, '#cbb087'); c.fillStyle = f; c.fillRect(0, 850, W, 230); for (let i = 0; i < 12; i++) wood(c, 0, 850 + i * i * 1.75, W, (2 * i + 1) * 1.75 + 1, mix('#b08a62', '#c9a577', i / 11), { seed: 80 + i, knots: 0 }); shade(c, [[0, 846], [W, 846], [W, 872], [0, 872]], .5, 10);
      shape(c, box(160, 640, 200, 212, 4), '#a9764e', { tex: .6, edge: .3, shadow: [10, 6, 14, .4], paint: (c, x, y, w, h) => { for (let i = 0; i < 4; i++) { c.fillStyle = 'rgba(50,22,12,.34)'; c.fillRect(x, y + 50 * i + 46, w, 5); } } }); for (let i = 0; i < 9; i++) shape(c, oval(188 + (i % 5) * 36 + (i > 4 ? 16 : 0), 628 - (i > 4 ? 30 : 0), 21, 19), mix('#d98a3a', '#e9b04a', (i * 37 % 10) / 10), { tex: .4, edge: .3, seed: 30 + i });      // ลังส้ม
      jar(c, 1640, 852, 92, 150, '#d9a441', '#7b4a34'); jar(c, 1742, 852, 84, 118, '#c4573c', '#7b4a34'); shape(c, curve([[1560, 700], [1590, 690], [1596, 852, 1], [1520, 852, 1], [1530, 720]]), '#d8c6a0', { tex: .6, edge: .3 });
    }), 0, 0); if (o.sign) o.sign(c);
  }
  return { drawer, opening, slats, card, shopfront, jar, shelf, EDGE };
})();
