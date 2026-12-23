// เครื่องมือวาดของช่อง: สีกวอชบนกระดาษ ขอบไม่เรียบเหมือนระบายมือ มีรอยพู่กัน ไม่ใช้เส้นขอบดำหนา
// ทุกอย่างคำนวณจาก seed กับเวลา วาดเฟรมไหนก่อนก็ได้ภาพเดิม
const P = (() => {
  const TAU = Math.PI * 2, clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), lerp = (a, b, k) => a + (b - a) * k;
  const ease = k => { k = clamp(k); return k * k * (3 - 2 * k); }, prog = (t, a, d) => clamp((t - a) / d), soft = (t, a, d) => ease(prog(t, a, d));
  const rnd = s => { s = (s * 2654435761 + 1013904223) >>> 0; return (a = 0, b = 1) => { s = (s + 0x6D2B79F5) >>> 0; let q = Math.imul(s ^ s >>> 15, 1 | s); q = q + Math.imul(q ^ q >>> 7, 61 | q) ^ q; return a + (b - a) * ((q ^ q >>> 14) >>> 0) / 4294967296; }; };
  const hash = n => { const x = Math.sin(n * 127.1 + 311.7) * 43758.5453; return x - Math.floor(x); };
  const noise = (x, s = 0) => { const i = Math.floor(x), f = x - i, u = f * f * (3 - 2 * f); return lerp(hash(i + s * 57.3), hash(i + 1 + s * 57.3), u) * 2 - 1; };      // -1..1

  // ---- สี ----
  const C = { cream: '#f3e7cb', paper: '#e9d9b4', ochre: '#d8a546', mustard: '#c48a2c', clay: '#c5684a', brick: '#97452f', moss: '#83894f', olive: '#5b6040', teal: '#5f8f8c', deep: '#35606a', navy: '#2c4166', wood: '#a8744a', oak: '#c1905c', walnut: '#6d452c', bark: '#442b1f', ink: '#4a382c', lead: '#5d564f', night: '#2a2d44', rose: '#d98d7a', white: '#fbf4e2' };
  const rgb = c => { c = c.slice(1); return [0, 2, 4].map(i => parseInt(c.slice(i, i + 2), 16)); }, hex = v => '#' + v.map(x => Math.round(clamp(x, 0, 255)).toString(16).padStart(2, '0')).join('');
  const mix = (a, b, k) => { const p = rgb(a), q = rgb(b); return hex(p.map((x, i) => lerp(x, q[i], k))); }, dark = (c, k) => mix(c, '#2a1712', k), light = (c, k) => mix(c, '#fff3d6', k), alpha = (c, a) => `rgba(${rgb(c)},${a})`;

  // ---- เส้นโค้ง: จุด [x, y] ลื่นต่อกัน จุด [x, y, 1] เป็นมุม ----
  function curve(p, closed = true, step = 7) {
    const n = p.length, out = [], at = i => closed ? p[(i + n) % n] : p[clamp(i, 0, n - 1)];
    for (let i = 0; i < (closed ? n : n - 1); i++) {
      const a = at(i - 1), b = at(i), c = at(i + 1), d = at(i + 2), dx = c[0] - b[0], dy = c[1] - b[1], L = Math.hypot(dx, dy), k = Math.max(1, Math.round(L / step));
      const m1 = b[2] ? [dx, dy] : [(c[0] - a[0]) / 2, (c[1] - a[1]) / 2], m2 = c[2] ? [dx, dy] : [(d[0] - b[0]) / 2, (d[1] - b[1]) / 2];
      for (let j = 0; j < k; j++) { const t = j / k, t2 = t * t, t3 = t2 * t, h1 = 2 * t3 - 3 * t2 + 1, h2 = t3 - 2 * t2 + t, h3 = -2 * t3 + 3 * t2, h4 = t3 - t2; out.push([h1 * b[0] + h2 * m1[0] + h3 * c[0] + h4 * m2[0], h1 * b[1] + h2 * m1[1] + h3 * c[1] + h4 * m2[1]]); }
    }
    if (!closed) out.push(p[n - 1].slice(0, 2)); return out;
  }
  const oval = (x, y, rx, ry = rx, rot = 0, a0 = 0, a1 = TAU) => { const n = Math.max(12, Math.round((rx + ry) * Math.abs(a1 - a0) / TAU / 2.2)), c = Math.cos(rot), s = Math.sin(rot); return [...Array(n + (a1 - a0 < TAU - .01 ? 1 : 0)).keys()].map(i => { const a = a0 + (a1 - a0) * i / n, u = rx * Math.cos(a), v = ry * Math.sin(a); return [x + u * c - v * s, y + u * s + v * c]; }); };
  const box = (x, y, w, h, r = 6) => { r = Math.min(r, w / 2, h / 2); const o = []; for (const [cx, cy, a] of [[x + w - r, y + r, -TAU / 4], [x + w - r, y + h - r, 0], [x + r, y + h - r, TAU / 4], [x + r, y + r, TAU / 2]]) for (let i = 0; i <= 4; i++) o.push([cx + r * Math.cos(a + i * TAU / 16), cy + r * Math.sin(a + i * TAU / 16), 1]); return curve(o, true, 14); };
  const wob = (q, amp, seed = 0, len = 46) => { let L = 0; return q.map((p, i) => { if (i) L += Math.hypot(p[0] - q[i - 1][0], p[1] - q[i - 1][1]); return [p[0] + amp * noise(L / len, seed), p[1] + amp * noise(L / len, seed + 9.1)]; }); };
  const trace = (c, q, closed = true) => { c.beginPath(); q.forEach((p, i) => i ? c.lineTo(p[0], p[1]) : c.moveTo(p[0], p[1])); if (closed) c.closePath(); };
  const span = q => { let a = 1e9, b = 1e9, x = -1e9, y = -1e9; for (const p of q) { a = Math.min(a, p[0]); b = Math.min(b, p[1]); x = Math.max(x, p[0]); y = Math.max(y, p[1]); } return [a, b, x - a, y - b]; };

  // ---- ผิวกระดาษกับรอยพู่กัน (สร้างครั้งเดียว) ----
  const canvas = (w, h) => { const k = document.createElement('canvas'); k.width = Math.ceil(w); k.height = Math.ceil(h); return k; }, store = {};
  const layer = (key, w, h, draw) => { if (!store[key]) { const k = canvas(w, h); draw(k.getContext('2d'), w, h); store[key] = k; } return store[key]; };
  const brush = () => layer('_brush', 900, 900, (c, W, H) => { c.fillStyle = '#808080'; c.fillRect(0, 0, W, H); const r = rnd(5); c.lineCap = 'round'; for (let i = 0; i < 2600; i++) { const x = r(0, W), y = r(0, H), l = r(60, 330), v = Math.round(r() < .5 ? r(40, 110) : r(146, 225)); c.strokeStyle = `rgba(${v},${v},${v},${r(.05, .17)})`; c.lineWidth = r(1, 9); for (const dx of [0, -W]) for (const dy of [0, -H]) { c.beginPath(); c.moveTo(x + dx, y + dy); c.quadraticCurveTo(x + dx + l / 2, y + dy + r(-5, 5), x + dx + l, y + dy + r(-7, 7)); c.stroke(); } } });
  const grain = () => layer('_grain', 640, 640, (c, W, H) => { const im = c.createImageData(W, H), r = rnd(9), v = new Float32Array(W * H).map(() => r(-1, 1)); for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) { const q = (dx, dy) => v[(y + dy + H) % H * W + (x + dx + W) % W], n = .55 * q(0, 0) + .5 * (q(1, 0) + q(0, 1) + q(-1, 0) + q(0, -1)) / 2, g = 128 + 46 * n, i = 4 * (y * W + x); im.data[i] = im.data[i + 1] = im.data[i + 2] = g; im.data[i + 3] = 255; } c.putImageData(im, 0, 0); });
  const pat = (c, k, dir = 0, s = 1, x = 0, y = 0) => { const p = c.createPattern(k, 'repeat'); p.setTransform(new DOMMatrix().translate(x, y).rotate(dir * 180 / Math.PI).scale(s)); return p; };

  /** ระบายรูปทรงหนึ่งชิ้น · tex รอยพู่กัน 0-1 · dir ทิศพู่กัน · edge ขอบเข้ม · sun [dx, dy, แรง] ด้านสว่าง · shadow [dx, dy, เบลอ, เข้ม] เงาที่ทอดลงพื้น · line เส้นดินสอ */
  function shape(c, q, color, o = {}) {
    const seed = o.seed ?? Math.round(q[0][0] * 3 + q[0][1] * 7 + q.length); if (o.wob !== 0) q = wob(q, o.wob ?? 1.3, seed); const [x, y, w, h] = span(q);
    c.save(); if (o.shadow) { const [dx, dy, b, a] = o.shadow, m = c.getTransform(), s = Math.hypot(m.a, m.b); c.shadowColor = `rgba(48,24,14,${a})`; c.shadowBlur = b * s; c.shadowOffsetX = dx * s; c.shadowOffsetY = dy * s; }
    trace(c, q); c.fillStyle = color; c.fill(); c.shadowColor = 'transparent';
    c.clip();
    if (o.sun !== 0) { const [dx, dy, k] = o.sun ?? [-1, -1, .16], L = Math.hypot(dx, dy) || 1, R = (w * Math.abs(dx / L) + h * Math.abs(dy / L)) / 2, mx = x + w / 2, my = y + h / 2, g = c.createLinearGradient(mx + dx / L * R, my + dy / L * R, mx - dx / L * R, my - dy / L * R); g.addColorStop(0, `rgba(255,236,190,${k})`); g.addColorStop(.45, 'rgba(255,236,190,0)'); g.addColorStop(.55, 'rgba(66,28,30,0)'); g.addColorStop(1, `rgba(66,28,30,${k * 1.25})`); c.fillStyle = g; c.fillRect(x - 2, y - 2, w + 4, h + 4); }
    if (o.paint) o.paint(c, x, y, w, h);
    if ((o.tex ?? .5) > 0) { c.globalCompositeOperation = 'soft-light'; c.globalAlpha = o.tex ?? .5; c.fillStyle = pat(c, brush(), o.dir ?? .5, o.grain ?? .7, seed % 400, seed % 300); c.fillRect(x - 2, y - 2, w + 4, h + 4); c.globalCompositeOperation = 'source-over'; }
    const e = o.edge ?? .16; if (e) { c.strokeStyle = dark(color, .75); c.lineJoin = 'round'; for (const [lw, a] of [[13, .30], [7, .40], [3, .55]]) { c.globalAlpha = e * a; c.lineWidth = lw * (o.edgeW ?? 1); trace(c, q); c.stroke(); } }
    c.restore(); if (o.line) pencil(c, q, { closed: true, wob: 0, ...o.line }); return q;
  }

  const leads = {}, lead = color => leads[color] ??= (() => { const k = canvas(256, 256), c = k.getContext('2d'), im = c.createImageData(256, 256), [R, G, B] = rgb(color), r = rnd(17), v = new Float32Array(65536).map(() => r()); for (let i = 0; i < 65536; i++) { const n = .6 * v[i] + .4 * (v[(i + 1) % 65536] + v[(i + 256) % 65536]) / 2; im.data[4 * i] = R; im.data[4 * i + 1] = G; im.data[4 * i + 2] = B; im.data[4 * i + 3] = 255 * clamp(.62 + .62 * n); } c.putImageData(im, 0, 0); return k; })();
  /** แถบเส้นที่หนาบางไม่เท่ากัน วาดเป็นชิ้นเดียว ไม่มีรอยต่อ */
  function ribbon(c, q, w, taper, seed) {
    const n = q.length - 1, a = [], b = [], shut = Math.hypot(q[0][0] - q[n][0], q[0][1] - q[n][1]) < .01; for (let i = 0; i <= n; i++) { const u = q[Math.max(0, i - 1)], v = q[Math.min(n, i + 1)], d = Math.hypot(v[0] - u[0], v[1] - u[1]) || 1, e = shut ? 1 : taper ? Math.min(1, .25 + i / 5, .25 + (n - i) / 5) : Math.min(1, .55 + i / 2, .55 + (n - i) / 2), k = w / 2 * (.92 + .30 * noise(i * .21, seed)) * e, x = -(v[1] - u[1]) / d * k, y = (v[0] - u[0]) / d * k; a.push([q[i][0] + x, q[i][1] + y]); b.unshift([q[i][0] - x, q[i][1] - y]); } trace(c, [...a, ...b]); c.fill();
  }
  /** เส้นดินสอ: หนักเบาไม่เท่ากัน มีเม็ดไส้ดินสอ · to 0-1 วาดไปถึงไหนแล้ว */
  function pencil(c, q, o = {}) {
    const w = o.w ?? 2.4, seed = o.seed ?? Math.round(q[0][0] + q[0][1] * 3), a = o.a ?? .8; if (o.closed) q = [...q, q[0]]; if (o.wob !== 0) { const z = wob(q, o.wob ?? 1.1, seed, 30); if (o.closed) z[z.length - 1] = z[0]; q = z; } const n = Math.max(1, Math.round((q.length - 1) * clamp(o.to ?? 1))); if (n < q.length - 1) q = q.slice(0, n + 1);
    c.save(); c.fillStyle = c.createPattern(lead(o.color ?? C.lead), 'repeat'); c.globalAlpha *= a; ribbon(c, q, w, o.taper, seed); if ((o.pass ?? 2) > 1) { c.globalAlpha *= .45; c.translate(.9, -.7); ribbon(c, wob(q, .8, seed + 5, 22), w * .7, 1, seed + 5); } c.restore();
  }
  const seg = (x0, y0, x1, y1, bend = 0) => curve([[x0, y0], [(x0 + x1) / 2 - (y1 - y0) * bend, (y0 + y1) / 2 + (x1 - x0) * bend], [x1, y1]], false, 4);

  /** แผ่นไม้ลายเสี้ยน */
  function wood(c, x, y, w, h, color, o = {}) {
    const r = rnd(o.seed ?? 3), up = o.up; c.save(); c.beginPath(); c.rect(x, y, w, h); c.clip(); c.fillStyle = color; c.fillRect(x, y, w, h); const L = up ? h : w, B = up ? w : h, n = Math.round(B / 5);
    for (let i = 0; i < n; i++) { const b = r(0, B), a = r(.05, .22), s = r() * 99, d = r() < .62; c.strokeStyle = d ? alpha(dark(color, .7), a) : alpha(light(color, .7), a * .7); c.lineWidth = r(.8, 4.2); c.beginPath(); for (let k = 0; k <= L + 26; k += 26) { const v = b + 7 * noise(k / 260, s) + 2 * noise(k / 60, s + 4); up ? (k ? c.lineTo(x + v, y + k) : c.moveTo(x + v, y + k)) : (k ? c.lineTo(x + k, y + v) : c.moveTo(x + k, y + v)); } c.stroke(); }
    for (let i = 0; i < (o.knots ?? Math.round(w * h / 260000)); i++) { const kx = x + r(.05, .95) * w, ky = y + r(.1, .9) * h, s = r(8, 20); for (let j = 4; j > 0; j--) { c.strokeStyle = alpha(dark(color, .7), .10 + .05 * (4 - j)); c.lineWidth = 3; c.beginPath(); c.ellipse(kx, ky, (up ? .55 : 1.7) * s * j / 2.4, (up ? 1.7 : .55) * s * j / 2.4, 0, 0, TAU); c.stroke(); } }
    c.globalCompositeOperation = 'soft-light'; c.globalAlpha = o.tex ?? .55; c.fillStyle = pat(c, brush(), up ? TAU / 4 : 0, 1.1, r(0, 500), r(0, 500)); c.fillRect(x, y, w, h); c.restore();
  }

  // ---- แสง ----
  const glow = (c, x, y, r, color, a, mode = 'screen') => { c.save(); c.globalCompositeOperation = mode; const g = c.createRadialGradient(x, y, 0, x, y, r); g.addColorStop(0, alpha(color, a)); g.addColorStop(.5, alpha(color, a * .35)); g.addColorStop(1, alpha(color, 0)); c.fillStyle = g; c.fillRect(x - r, y - r, 2 * r, 2 * r); c.restore(); };
  const beam = (c, q, color, a, blur = 14, mode = 'soft-light') => { c.save(); c.globalCompositeOperation = mode; c.globalAlpha = a; c.filter = `blur(${blur}px)`; c.fillStyle = color; trace(c, q); c.fill(); c.restore(); };
  const shade = (c, q, a, blur = 16, color = '#3a1d1c') => beam(c, q, color, a, blur, 'multiply');
  function dust(c, t, n, [x, y, w, h], color = '#ffe9b8', seed = 1) { const r = rnd(seed); c.save(); c.globalCompositeOperation = 'screen'; for (let i = 0; i < n; i++) { const px = x + (r() * w + 9 * t * r(.4, 1) + 26 * noise(t * .22 + i, i)) % w, py = y + ((r() * h - 7 * t * r(.3, 1) + 22 * noise(t * .19 + i, i + 40)) % h + h) % h, s = r(1.2, 3.6), k = .28 + .30 * noise(t * .5 + i * 3.1, i + 7); c.fillStyle = alpha(color, clamp(k)); c.beginPath(); c.arc(px, py, s, 0, TAU); c.fill(); } c.restore(); }
  /** ปิดงานทุกเฟรม: ผิวกระดาษ + ขอบภาพเข้มลงนิดเดียว */
  function finish(c, W, H, o = {}) {
    c.save(); c.setTransform(1, 0, 0, 1, 0, 0); c.globalCompositeOperation = 'soft-light'; c.globalAlpha = o.grain ?? .38; c.fillStyle = pat(c, grain()); c.fillRect(0, 0, W, H); c.globalAlpha = 1; c.globalCompositeOperation = 'multiply';
    const g = c.createRadialGradient(W / 2, H * .48, H * .45, W / 2, H * .5, W * .62); g.addColorStop(0, 'rgba(90,48,30,0)'); g.addColorStop(1, `rgba(90,48,30,${o.vig ?? .34})`); c.fillStyle = g; c.fillRect(0, 0, W, H); c.restore();
  }
  const at = (c, x, y, f, rot = 0, s = 1, sy = s) => { c.save(); c.translate(x, y); c.rotate(rot); c.scale(s, sy); f(c); c.restore(); };
  const text = (c, s, x, y, size, o = {}) => { c.save(); c.font = `${o.weight ?? 400} ${size}px ${o.font ?? 'Mali'}`; c.textAlign = o.align ?? 'center'; c.textBaseline = 'middle'; c.fillStyle = o.color ?? C.ink; c.globalAlpha *= o.a ?? 1; c.fillText(s, x, y); c.restore(); };
  return { TAU, clamp, lerp, ease, prog, soft, rnd, noise, hash, C, mix, dark, light, alpha, curve, oval, box, wob, trace, span, canvas, layer, brush, grain, pat, shape, pencil, seg, wood, glow, beam, shade, dust, finish, at, text };
})();
