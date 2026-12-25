// กล้องกับจังหวะ: แบ่งช็อตในฉาก เลื่อนกล้องช้าๆ ท่าทางตามเสียงพูด และโทนสีของแต่ละเวลา
// เวลาทุกอย่างมาจาก timeline: const q = Film.cue(s, T); q('มีหนวด').t0 = วินาทีที่พูดคำนั้น
const Film = (() => {
  const { clamp, lerp, ease, prog, noise } = P, W = 1920, H = 1080;

  /** หาเวลาจากคำในบท: q('คำ') วลีแรกในฉากที่มีคำนั้น · q.line(n) บรรทัดที่ n · q.cue('เสียง', 'แกรก', ครั้งที่) เวลาของเสียงประกอบ */
  function cue(s, T) {
    const i = T.scenes.indexOf(s), L = T.lines.filter(l => l.scene === i), q = (w, n = 0) => { const f = L.flatMap(l => l.phrases.map(p => ({ t0: p[0], t1: p[1], text: p[2], line: l }))).filter(p => p.text.includes(w)), g = f[n] ?? (n ? null : L.find(l => l.text.includes(w))); if (!g) throw Error(`ฉาก ${s.id} ไม่มีคำว่า "${w}"`); return g; };
    q.line = n => L.at(n) ?? (() => { throw Error(`ฉาก ${s.id} ไม่มีบรรทัดที่ ${n}`); })(); q.lines = L; q.cue = (k, name, n = 0) => { const z = T.cues.filter(c => c.kind === k && c.name === name && c.t >= s.t0 - 1 && c.t < s.t1 + .5)[n]; if (!z) throw Error(`ฉาก ${s.id} ไม่มี [${k}: ${name}]`); return z.t; }; return q;
  }

  /** หลายช็อตในหนึ่งฉาก: list = [[เวลาเริ่ม, วินาทีที่ซ้อนกับช็อตก่อน (0 = ตัดตรง), วาด(c, t, k)], ...] · k 0-1 ตลอดช็อต
   *  light(c, t, a) = แสงที่ทาทับช็อตที่เริ่มวินาที a ใช้เมื่อแต่ละช็อตแสงไม่เหมือนกัน แสงจะละลายไปพร้อมช็อตของมัน (เช็ก t เองข้างนอก แสงจะเปลี่ยนวูบในเฟรมเดียว) */
  let spare; function shots(c, t, s, list, light) {
    list = list.filter(Boolean); let i = list.findLastIndex(q => t >= q[0] - 1e-6); if (i < 0) i = 0; const run = (x, i) => { const a = i ? list[i][0] : s.t0, b = list[i + 1]?.[0] ?? s.t1; x.save(); list[i][2](x, t, (t - a) / (b - a)); x.restore(); if (light) { x.save(); light(x, t, a); x.restore(); } }; run(c, i);
    const fade = list[i][1], k = fade ? (t - list[i][0]) / fade : 1; if (i && k < 1) { spare ??= P.canvas(W, H); const x = spare.getContext('2d'); x.setTransform(1, 0, 0, 1, 0, 0); x.globalAlpha = 1; x.globalCompositeOperation = 'source-over'; x.filter = 'none'; x.clearRect(0, 0, W, H); run(x, i - 1); c.save(); c.setTransform(1, 0, 0, 1, 0, 0); c.globalAlpha = 1 - ease(k); c.drawImage(spare, 0, 0); c.restore(); }
  }
  /** วาดทั้งกลุ่มเป็นภาพเดียวก่อน แล้วค่อยทาด้วยความทึบ a: ค่อยๆ ปรากฏโดยไม่เห็นของข้างในทะลุกัน */
  let group; function soft(c, a, draw) { if (a <= 0) return; if (a >= 1) return draw(c); group ??= P.canvas(W, H); const x = group.getContext('2d'); x.setTransform(1, 0, 0, 1, 0, 0); x.globalAlpha = 1; x.globalCompositeOperation = 'source-over'; x.filter = 'none'; x.clearRect(0, 0, W, H); x.save(); x.setTransform(c.getTransform()); draw(x); x.restore(); c.save(); c.setTransform(1, 0, 0, 1, 0, 0); c.globalAlpha *= a; c.drawImage(group, 0, 0); c.restore(); }
  /** กล้อง: มองที่ (x, y) ขยาย z · เลื่อนจาก a ไป b ตาม k · depth น้อยกว่า 1 = ฉากหลังขยับช้ากว่า */
  function cam(c, k, a, b, draw, depth = 1) { b ??= a; const x = lerp(a[0], b[0], k), y = lerp(a[1], b[1], k), z = lerp(a[2], b[2], k), z0 = a[2], q = z0 * (1 + (z / z0 - 1) * depth), X = a[0] + (x - a[0]) * depth, Y = a[1] + (y - a[1]) * depth; c.save(); c.translate(W / 2, H / 2); c.scale(q, q); c.translate(-X, -Y); draw(c); c.restore(); }
  /** ฉากหลังที่วาดครั้งเดียวแล้วเก็บไว้ · s ความละเอียด · blur ให้ดูอยู่ไกลจากคน */
  const set = (c, key, draw, { s = 1, blur = 0, w = W, h = H } = {}) => { globalThis.onSet?.(c, w, h); const base = P.layer(`${key}@${s}`, w * s, h * s, c => { c.scale(s, s); draw(c, w, h); }); c.drawImage(blur ? P.layer(`${key}@${s}~${blur}`, w * s, h * s, c => { c.filter = `blur(${blur * s}px)`; c.drawImage(base, 0, 0); c.filter = 'none'; c.globalCompositeOperation = 'destination-over'; c.drawImage(base, 0, 0); }) : base, 0, 0, w, h); };

  /** ค่าที่เปลี่ยนตามเวลา: to(t, เริ่มต้น, [เวลา, ค่าใหม่, ใช้กี่วินาที], ...) ค่าเป็นเลขหรือ [x, y] ก็ได้ */
  function to(t, v, ...steps) { for (const [a, w, d = .7] of steps) { const k = ease(prog(t, a, d)); if (k <= 0) continue; v = Array.isArray(v) ? v.map((x, i) => lerp(x, w[i], k)) : lerp(v, w, k); } return v; }
  const hump = (t, a, up, hold, down = up) => ease(prog(t, a, up)) * (1 - ease(prog(t, a + up + hold, down)));      // ขึ้น ค้าง แล้วลง
  const speaking = (T, who, t) => { let k = 0; for (const l of T.lines) if (l.who.startsWith(who)) k = Math.max(k, ease(prog(t, l.t0 - .15, .3)) * (1 - ease(prog(t, l.t1 - .05, .4)))); return k; };
  /** หน้าของคนที่มีบทพูด: ปากตามเสียง หัวขยับเบาๆ ตอนพูด นิ่งตอนฟัง */
  function talk(T, who, t, o = {}) { const k = speaking(T, who, t), s = who.length * 3.7; return { t, ...o, mouth: k > .02 ? People.lips(T, who, t) : o.mouth, nod: (o.nod ?? 0) + k * .16 * noise(t * 1.9, s) + .03 * noise(t * .4, s + 2), tilt: (o.tilt ?? 0) + k * .022 * noise(t * 1.35, s + 4), turn: (o.turn ?? 0) + k * .07 * noise(t * .9, s + 6) }; }

  // ---- โทนสีทั้งภาพ ----
  const wash = (c, color, a, mode = 'multiply') => { c.save(); c.setTransform(1, 0, 0, 1, 0, 0); c.globalCompositeOperation = mode; c.globalAlpha = a; c.fillStyle = color; c.fillRect(0, 0, W, H); c.restore(); };
  /** วันเก่า: สีซีดลงเหมือนรูปถ่าย ขอบภาพจางเป็นสีครีม */
  function past(c, k = 1) { wash(c, '#8a8172', .46 * k, 'saturation'); wash(c, '#ffe9c0', .16 * k, 'soft-light'); wash(c, '#f2dcae', .13 * k, 'screen'); c.save(); c.setTransform(1, 0, 0, 1, 0, 0); const g = c.createRadialGradient(W / 2, H / 2, H * .50, W / 2, H / 2, W * .60); g.addColorStop(0, 'rgba(246,232,200,0)'); g.addColorStop(1, `rgba(246,232,200,${.72 * k})`); c.fillStyle = g; c.fillRect(0, 0, W, H); c.restore(); }
  /** ไฟดวงเดียวตอนกลางคืน: รอบนอกมืด รอบดวงไฟอุ่น · (x, y) ตำแหน่งบนจอ */
  function lamp(c, x, y, r, dark = '#1b1f3a', a = .82, warm = '#ffc673', w = .34) { c.save(); c.setTransform(1, 0, 0, 1, 0, 0); const k = P.layer(`lamp${dark}`, 480, 480, c => { const g = c.createRadialGradient(240, 240, 20, 240, 240, 240); g.addColorStop(0, P.alpha(dark, 0)); g.addColorStop(.36, P.alpha(dark, .30)); g.addColorStop(.72, P.alpha(dark, .82)); g.addColorStop(1, P.alpha(dark, 1)); c.fillStyle = g; c.fillRect(0, 0, 480, 480); }); c.globalCompositeOperation = 'multiply'; c.globalAlpha = a; c.drawImage(k, x - r, y - r, 2 * r, 2 * r); c.globalAlpha = 1; c.fillStyle = P.alpha(dark, a); const X0 = Math.max(0, x - r), X1 = Math.min(W, x + r), Y0 = Math.max(0, y - r), Y1 = Math.min(H, y + r); c.fillRect(0, 0, W, Y0); c.fillRect(0, Y1, W, H - Y1); c.fillRect(0, Y0, X0, Y1 - Y0); c.fillRect(X1, Y0, W - X1, Y1 - Y0); c.restore(); c.save(); c.setTransform(1, 0, 0, 1, 0, 0); P.glow(c, x, y, r * .8, warm, w, 'soft-light'); P.glow(c, x, y, r * .55, warm, w * .5); c.restore(); }
  return { cue, shots, soft, cam, set, to, hump, speaking, talk, wash, past, lamp, W, H };
})();
