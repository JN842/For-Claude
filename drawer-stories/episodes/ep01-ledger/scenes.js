// ภาพจริงของตอนที่ 1 "สมุดที่ไม่เคยทวงใคร" · หนึ่งฟังก์ชันต่อหนึ่งฉาก: (c, t, s, T)
// เวลาทุกอย่างอ่านจากเสียงพูด: q('คำในบท').t0 · ห้ามใส่วินาทีเป็นตัวเลข จะได้แก้บทแล้วภาพตามเอง
const Scenes = (() => {
  const { C, TAU, lerp, clamp, ease, prog, noise, at, glow, dust, finish, shade, wood, shape, pencil, seg, curve, box, oval } = P, { cue, shots, soft, cam, set, to, hump, talk, speaking, wash, past, lamp } = Film;
  const W = 1920, H = 1080, G = Things, K = People, L = Places, V = K.VIS, end = c => finish(c, W, H);

  // ================= เครื่องมือของตอนนี้ =================
  const LEG = { PRAE: 330, IM: 268, MING: 312, ON: 304, SAMAN: 336 };
  /** จัดภาพใกล้: ให้กลางหน้าของคนนั้นอยู่ที่ (x, y) ขนาด z */
  const near = (c, n, x, y, z, o = {}, f) => { const ch = K.who[n], up = ch.torso + ch.neck + 70, h = (o.floor ? 30 : o.sit ?? ch.leg) + up; at(c, x, y + h * z, c => (f ?? K[n.toLowerCase()])(c, { bust: y + up * z > H + 60 ? 1 : 0, noShadow: 1, ...o }), 0, z); };
  const inside = (c, mode, open = 1, blur = 0, s = 1) => set(c, `in-${mode}-${open}`, c => L.inside(c, 0, mode, open), { blur, s });
  const shop = (c, blur = 0) => set(c, 'shop', L.shop, { blur, s: 1.25 });
  /** หลังตู้ขนม: ตู้กับแผงไข่ วาดทับคนที่ยืนข้างหลัง */
  const cabinet = (c, x0 = 560, x1 = 1580) => set(c, `cab${x0}-${x1}`, c => { L.cabinet(c, x0, x1, 716); L.eggtray(c, x1 - 190, 716); L.jar(c, x0 + 84, 716, 84, 118, '#d9a441'); L.jar(c, x0 + 178, 716, 72, 92, '#c4573c'); }, { s: 1.25 });
  /** โต๊ะตัวหน้า ขอบบนอยู่ที่ y */
  const table = (c, y, h = 64, col = '#b07a4e') => set(c, `table${y}${h}${col}`, c => { shade(c, [[0, y - 16], [W, y - 16], [W, y + 6], [0, y + 6]], .34, 12); wood(c, 0, y, W, h, col, { seed: 14 }); c.fillStyle = 'rgba(255,232,190,.42)'; c.fillRect(0, y, W, 5); L.planks(c, 0, y + h, W, H - y - h + 4, P.dark(col, .34), 8, 33); shade(c, [[0, y + h - 2], [W, y + h - 2], [W, y + h + 34], [0, y + h + 34]], .6, 12); });
  /** โต๊ะมองจากระดับสายตา เห็นหน้าโต๊ะลึกจาก y0 ถึง y1 */
  const deep = (c, y0, y1, col = '#b07a4e') => set(c, `deep${y0}-${y1}${col}`, c => { shade(c, [[0, y0 - 14], [W, y0 - 14], [W, y0 + 4], [0, y0 + 4]], .3, 12); wood(c, 0, y0, W, y1 - y0, P.light(col, .10), { seed: 15, knots: 0 }); L.fill(c, 0, y0, W, y1 - y0, [[0, 'rgba(60,28,18,.26)'], [1, 'rgba(255,232,190,.14)']]); c.fillStyle = 'rgba(255,232,190,.5)'; c.fillRect(0, y1, W, 5); wood(c, 0, y1 + 4, W, 56, P.dark(col, .12), { seed: 14 }); L.planks(c, 0, y1 + 60, W, H - y1, P.dark(col, .36), 8, 33); shade(c, [[0, y1 + 58], [W, y1 + 58], [W, y1 + 90], [0, y1 + 90]], .6, 12); });
  /** หน้าตู้ขนมตอนถ่ายใกล้ */
  const counter = c => set(c, 'counter-top', c => { shade(c, [[0, 770], [W, 770], [W, 800], [0, 800]], .4, 14); wood(c, 0, 790, W, 110, '#a87047', { seed: 11 }); c.fillStyle = 'rgba(255,232,190,.42)'; c.fillRect(0, 790, W, 6); c.fillStyle = 'rgba(50,22,12,.4)'; c.fillRect(0, 892, W, 10); c.fillStyle = '#5d3b29'; c.fillRect(0, 902, W, 178); c.fillStyle = 'rgba(220,236,230,.20)'; c.fillRect(60, 930, 1800, 150); });
  /** โต๊ะมองจากข้างบน */
  const desk = (c, col = '#a8744a', seed = 6) => c.drawImage(P.layer(`desk${col}`, 2720, 1600, c => { wood(c, 0, 0, 2720, 1600, col, { seed }); for (const y of [180, 528, 870, 1200, 1500]) { c.fillStyle = 'rgba(46,20,12,.34)'; c.fillRect(0, y, 2720, 4); c.fillStyle = 'rgba(255,226,170,.16)'; c.fillRect(0, y + 4, 2720, 2); } }), -400, -260);
  /** คนเดินผ่าน ก้าวตรงกับระยะที่ไปจริง · v พิกเซลต่อวินาที (ติดลบ = ไปทางซ้าย) */
  const stroll = (c, f, x0, y, z, v, t, o = {}) => { const d = v < 0 ? -1 : 1, go = Math.abs(v) * t / z, k = Math.sin(go * Math.PI / 128); at(c, x0 + v * t, y, c => f(c, { t, walk: go, dir: d, turn: .6 * d, L: [-72 + 26 * k, 196 - 8 * Math.abs(k)], R: [72 + 26 * k, 196 - 8 * Math.abs(k)], ...o }), 0, z); };
  const folk = i => (c, o) => K.folk(c, i, o);
  const ARMS = { cross: { L: [34, 86], R: [-34, 96], armL: { pose: 'hold', dir: -.4 }, armR: { pose: 'hold', dir: 3.5 } }, lap: { L: [-34, 126], R: [34, 126], armL: { dir: .5 }, armR: { dir: 2.6 } } };
  /** มือถือแนบหูขวาของภาพ */
  const CALL = { R: [66, -58], front: 'r', armR: { pose: 'hold', dir: -1.9 }, hold: { r: c => at(c, 0, -34, c => G.put(c, -13, -52, 26, 104, '#38332f', 7, { sun: [-1, -1, .3] }), .22) } };
  const morning = (c, t, k = .34) => { L.slats(c, t, k, { slope: .20, gap: 300, th: 170 }); glow(c, 140, 0, 1200, '#ffcf86', .22); dust(c, t, 34, [80, 120, 1760, 820]); };

  // ================= 1 ลิ้นชัก =================
  const ARTS = [{ name: 'fish', marks: 3, sun: 1, s: .84 }, { name: 'umbrella', marks: 7, sun: 1, s: .95 }, { name: 'scissors', marks: 1, sun: 1, s: .95 }, { name: 'rooster', marks: 5, sun: 1 }];
  function drawer(c, t, s, T) {
    const q = cue(s, T), [a, b, d] = q.lines;
    L.opening(c, t, { arts: ARTS, title: ['สมุดที่ไม่เคย', 'ทวงใคร'], flips: [[a.t0 + .5, 1], [lerp(a.t0, a.t1, .62), 1], [b.t0 + .2, 1], [lerp(b.t0, b.t1, .6), 1], [d.t0 - .3, -4]], write: d.t1 - .7, pen: 1.5, dur: s.t1 });
  }

  // ================= 2 ตลาด =================
  function market(c, t, s, T) {
    const q = cue(s, T), cut = w => q(w).t0 - .16;
    const sign = i => (c, t, k) => cam(c, k, [960, 540, 1], [960, 526, 1.03], c => {
      set(c, 'rival' + i, c => { L.rival(c, i); at(c, 960, 330, c => G.notice(c, L.HOUSE[i].sign, 900, 340, '#f3e8c8', '#a03c28', 98), [-.012, .014, -.008][i]); }, { s: 1.25 });
      at(c, 960, 1420, c => K.boss(c, i, { t: t + i * 2, bust: 1, ...ARMS.cross, smile: -.55, raise: -.3, worry: -.2, look: [to(t, -.9, [cut('งดเชื่อ') + i * 2 + 1, .9, .5]), 0], turn: to(t, -.16, [cut('งดเชื่อ') + i * 2 + 1, .16, .9]) }), 0, 1.36); set(c, 'rdesk' + i, c => L.rivalDesk(c, i));
    });
    shots(c, t, s, [
      [s.t0, 0, (c, t, k) => cam(c, k, [1180, 516, .816], [1200, 520, .85], c => {
        L.market(c, t); const u = t - s.t0; stroll(c, folk(4), 300, 744, .235, 13, u); stroll(c, folk(7), 1180, 744, .235, -11, u, { hold: { l: c => at(c, 0, 30, c => G.bag(c, 60, 70), 0, 1) } }); stroll(c, folk(9), 1650, 744, .235, 12, u + 3);
        at(c, 1500 - 21 * u, 930 + 3 * Math.sin(u * 1.1), c => { c.save(); c.globalAlpha = .26; c.fillStyle = '#24403c'; c.beginPath(); c.ellipse(0, 26, 215, 16, 0, 0, TAU); c.fill(); c.restore(); at(c, 96, 6, c => K.folk(c, 12, { t, bust: 1, sit: 60, turn: -.5, over: K.wearing('ngob'), L: [-96, 84], R: [-60, 118], armL: { pose: 'hold', dir: 2 }, armR: { pose: 'hold', dir: 2 } }), 0, .36); pencil(c, seg(40, -96, -34, 40), { color: '#8a6240', w: 6, a: 1, wob: 0, pass: 1 }); G.boat(c, 400, '#7a5236'); for (const [x, col] of [[-110, '#d9a441'], [-76, '#7f9a4a'], [-44, '#c4573c'], [-8, '#d9a441']]) shape(c, oval(x, -22, 20, 13), col, { tex: .5, edge: .34, seed: 5 }); }, .008 * Math.sin(u * .9), 1);
      })],
      [cut('งดเชื่อ'), 0, sign(0)], [cut('เชื่อวันนี้'), 0, sign(1)], [cut('จ่ายสด'), 0, sign(2)],
      [cut('แต่ร้านที่ห้า'), 0, (c, t, k) => cam(c, k, [960, 552, 1.04], [960, 560, 1.12], c => {
        L.shopfront(c, t); at(c, 960, 866, c => K.im(c, { t, bust: 1, smile: .75, turn: to(t, .25, [q('คนแถวนั้น').t0, -.05, 1.4]), ...ARMS.lap }), 0, .64); at(c, 425, 310, c => cabinetSmall(c), 0, .5);
        const u = t - cut('แต่ร้านที่ห้า'); stroll(c, folk(15), 1930, 1010, .92, -74, u, { smile: .6, hold: { l: c => at(c, 0, 34, c => G.eggbag(c, 3), 0, .8) } });
      })],
    ]); L.slats(c, t, .30, { slope: .16, gap: 330, th: 190, y: -160 }); glow(c, 160, 0, 1300, '#ffcf86', .20); end(c);
  }
  const cabinetSmall = c => set(c, 'cab-small', c => { L.cabinet(c, 560, 1580, 716); L.eggtray(c, 1390, 716); L.jar(c, 644, 716, 84, 118, '#d9a441'); });

  // ================= 3 ยายอิ่ม =================
  function im(c, t, s, T) {
    const q = cue(s, T), n = i => q.line(i).t0 - .2, push = q('ใครเงินหมด').t0 - .3;
    const yai = (c, x, y, z, o) => near(c, 'IM', x, y, z, talk(T, 'ยาย', t, { smile: .5, ...o })), tong = (c, x, y, z, o) => near(c, 'TONG', x, y, z, talk(T, 'โต้ง', t, { smile: .1, ...o }));
    const two = (c, k, o = {}, p = {}) => cam(c, k, [960, 540, 1], [980, 536, 1.035], c => { shop(c); yai(c, 1240, 452, 1.42, { turn: -.42, ...ARMS.lap, ...o }); cabinet(c, 760, 1780); tong(c, 470, 400, 1.62, { turn: .5, ...p }); });
    const face = (c, k, f) => cam(c, k, [960, 540, 1], [960, 528, 1.03], c => { shop(c, 7); f(c); });
    shots(c, t, s, [
      [s.t0, 0, (c, t, k) => cam(c, k, [960, 540, 1], [1010, 520, 1.06], c => { shop(c); const w = Math.sin(t * 1.7) * 60; yai(c, 1060, 452, 1.46, { smile: .75, turn: to(t, .3, [q('ทนไม่ได้').t0, -.4, .9]), look: [to(t, .4, [q('ทนไม่ได้').t0, -.9, .6]), 0], L: [-26, 128], R: [96 + w * .5, 118], armL: { dir: .5 }, armR: { dir: 1.2 } }); cabinet(c); at(c, 1060 + 140 + w * .73, 712, c => shape(c, curve([[-46, -6], [-20, -20], [20, -18], [48, -4], [40, 6], [-40, 6]]), '#d98d7a', { tex: .6, edge: .3, seed: 4 })); })],
      [n(1), 0, (c, t, k) => two(c, k, { look: [-.6, .3] }, { nod: .2, R: [118, 92], armR: { pose: 'hold', dir: -.3 }, hold: { r: c => { G.egg(c, 6, -22, .72, .2); G.egg(c, 34, -20, .72, -.2); } }, L: [-74, 200] })],
      [n(2), 0, (c, t, k) => face(c, k, c => yai(c, 980, 520, 2.25, { turn: -.25, look: [-.5, .1], smile: .55, raise: .5 }))],
      [n(3), 0, (c, t, k) => face(c, k, c => tong(c, 940, 520, 2.1, { turn: .2, nod: to(t, .1, [q('เงินผม').t0, .75, .6]), look: [to(t, .5, [q('เงินผม').t0, -.6, .5]), .5], worry: .75, smile: -.1, tilt: .03 }))],
      [n(4), 0, (c, t, k) => face(c, k, c => yai(c, 980, 520, 2.25, { turn: -.22, look: [-.4, .1], smile: to(t, .1, [q.line(4).t1 - .1, .6, .5]), raise: to(t, 0, [q('ว่าเงินออก').t0, .9, .4]), nod: .15 }))],
      [push, 0, (c, t, k) => cam(c, k, [960, 540, 1], [930, 546, 1.05], c => {      // ดันถุงไข่ไปให้
        shop(c, 5); const m = ease(prog(t, push + .8, 1.6)), g = ease(prog(t, push + 3.0, .9)), bx = lerp(1230, 955, m); yai(c, 1370, 330, 1.75, { turn: -.45, look: [-.7, .5 - .4 * m], smile: .65, R: [70, 176], L: [(bx + 74 - 1370) / 1.75, 168], armL: { dir: 2.7, bend: 1 }, armR: { dir: 1.9 } });
        counter(c); at(c, bx, 838, c => G.eggbag(c, 4), 0, 1.7); tong(c, 560, 290, 1.86, { turn: .45, look: [.7, .8 - .5 * g], nod: to(t, .35, [push + 3.4, .15, .8]), smile: to(t, 0, [push + 3.3, .7, .8]), worry: to(t, .5, [push + 3.2, .1, .8]), L: [-74, 200], R: [lerp(96, (bx - 60 - 560) / 1.86, g), lerp(204, 222, g)], armR: { dir: .2 } });
      })],
      [q('ยายก็ให้หยิบของ').t1 + .1, 0, (c, t, k) => two(c, k, { smile: .7, look: [-.6, .1] }, { smile: .75, nod: hump(t, q('ไม่เคยถาม').t0 + .2, .45, .5), hold: { l: c => at(c, 0, 96, c => G.eggbag(c, 4), 0, 1) }, L: [-84, 168] })],
      [q('กินข้าว').t0 - .5, 0, (c, t, k) => face(c, k, c => yai(c, 960, 520, 2.3, { turn: -.08, look: [-.1, 0], smile: .6, raise: .3 }))],
    ]); morning(c, t); end(c);
  }

  // ================= 4 ถุงเป็ด (วันเก่า) =================
  const OLD = { wear: K.wear.im50 };
  /** ขวดเรือกับถุงเป็ดวางบนตู้ */
  function duck(c, t, s, T) {
    const q = cue(s, T), n = i => q.line(i).t0 - .2, night = q.cue('บรรยากาศ', 'ค่ำ') - .1, kid = 'แพร (เด็ก)';
    const yai = (c, x, y, z, o) => near(c, 'IM', x, y, z, talk(T, 'ยาย', t, { ...OLD, smile: .5, ...o })), prae = (c, x, y, z, o) => near(c, 'KID', x, y, z, talk(T, kid, t, { smile: .3, ...o }), K.kid);
    const face = (c, k, f) => cam(c, k, [960, 540, 1], [960, 530, 1.03], c => { shop(c, 6); f(c); });
    if (t < night) shots(c, t, s, [
      [s.t0, 0, (c, t, k) => cam(c, k, [916, 540, 1.05], [866, 500, 1.11], c => {      // ปีนลังหยิบของ
        shop(c); const g = q('เป็นคนหยิบของ').t0, r = ease(prog(t, g - 1.6, 1.3)), b = ease(prog(t, g, 1)), y = 900; at(c, 800, y, c => G.crate(c, 300, 128)); if (r <= .9) at(c, 859.7, 249.2, G.duckpack, 0, .47); at(c, 800, y - 128, c => K.back.kid(c, { t, full: 1, tilt: .05, lean: .03 * r, L: [-34, lerp(120, 96, r)], R: [lerp(60, 46, r), lerp(100, -124, r) + 70 * b], armR: { pose: 'hold', dir: -1.5 }, hold: r > .9 ? { r: c => at(c, 6, -46, c => G.duckpack(c), 0, .42) } : undefined }), 0, 1.12);
      })],
      [n(1), 0, (c, t, k) => face(c, k, c => { yai(c, 980, 500, 2.2, { turn: -.4, look: [-.7, -.2], raise: .3 }); })],
      [n(2), 0, (c, t, k) => face(c, k, c => prae(c, 960, 430, 2.35, { turn: .12, look: [.4, 0], smile: -.1, raise: to(t, 0, [q('นี่มัน').t0, .8, .4]), L: [-64, 78], R: [64, 78], armL: { pose: 'hold', dir: .1, bend: 1 }, armR: { pose: 'hold', dir: 3.04, bend: -1 }, carry: (c, A) => at(c, 0, -208, c => G.duckpack(c), 0, .70) }))],
      [n(3), 0, (c, t, k) => face(c, k, c => { yai(c, 980, 500, 2.2, { turn: -.3, look: [-.5, .1], smile: .8 }); })],
      [n(4), .35, (c, t, k) => cam(c, k, [960, 540, 1], [980, 564, 1.05], c => {      // วางขวดเรือข้างถุงเป็ด
        shop(c, 5); const a = n(4) + .5, m = ease(prog(t, a, 1.1)); near(c, 'KID', 1010, 400, 1.9, talk(T, kid, t, { bust: 1, smile: to(t, .2, [q('ก็แปลออกเอง').t0, .8, .5]), look: [to(t, .2, [a + 2, 0, .4]), to(t, .9, [q('อยู่กับยาย').t0 + .4, 0, .4])], nod: to(t, .5, [q('อยู่กับยาย').t0 + .4, 0, .5]), R: [lerp(74, 104, m), lerp(70, 116, m)], armR: { pose: 'hold', dir: .2 }, L: [-52, 150], armL: { dir: 1.4 } }), K.kid);
        counter(c); at(c, 640, 804, c => G.duckpack(c), -.02, 1.36); at(c, lerp(1290, 1330, m), lerp(640, 838, m), c => G.boatbottle(c), .02 * (1 - m), 1.42);
      })],
    ]); else {
      const read = (c, near2, o = {}) => {};      // เด็กนั่งฝั่งตรงข้าม หนังสือพิมพ์อยู่กลางโต๊ะ ยายหันหลังให้คนดู
      const scene = (z, x, y, o = {}) => (c, t, k) => cam(c, k, [x, y, z], [o.x ?? x, o.y ?? y, z * (o.in ?? 1.03)], c => {
        const g = q('แว่นก็อยู่บนหัว'), pt = hump(t, g.t0 - .1, .4, g.t1 - g.t0 - .2, .5), touch = hump(t, q('อ้าว').t0, .8, .8, .8), reads = t > n(5) && t < n(6) || t > q('อ่านต่อสิ').t1;
        inside(c, 'night', 0, 3); const kidO = talk(T, kid, t, { sit: 120, bust: 1, smile: to(t, .3, [g.t0, .75, .3]), nod: to(t, .7, [q('ยายลืมแว่น').t0 + .3, 0, .4], [q('อ่านต่อสิ').t1, .75, .6]), look: [reads ? .5 * Math.sin(t * 1.3) : 0, reads ? .9 : 0], L: [lerp(-50, -146, pt), lerp(152, 26, pt)], R: [50, 152], armL: { pose: pt > .3 ? 'point' : 'rest', dir: lerp(1.2, 3.3, pt) }, armR: { dir: 1.9 } }); if (reads) kidO.mouth = [15 + 4 * noise(t * 5, 3), Math.max(0, 7 + 8 * noise(t * 6.3, 5)), 1];
        at(c, 1180, 992, c => K.kid(c, kidO), 0, 1.36); deep(c, 826, 930, '#9a6844'); at(c, 1130, 876, c => c.drawImage(P.layer('paper-flat', 700, 420, c => { c.translate(350, 210); G.newspaper(c, 600, 380); }), -350, -210), .02, 1.05, .25);
        at(c, 560, 1500, c => K.back.im(c, { t, ...OLD, tilt: .03 + .02 * noise(t * .8, 2) - .10 * touch, L: [-78, 186], R: [lerp(84, 62, touch), lerp(180, -96, touch)], armR: { dir: lerp(1.2, -1.9, touch) } }), 0, 1.72);
        at(c, 1010, 300, c => G.bulb(c, 320), .02 * Math.sin(t * .7)); lamp(c, W / 2 + (1010 - x) * z, H / 2 + (350 - y) * z, 1120 * z, '#241c34', .80);
      });
      shots(c, t, { ...s, t0: night }, [
        [night, 0, scene(1, 960, 540, { x: 990, in: 1.05 })],
        [n(6), 0, scene(1.24, 1010, 590)],
        [n(7) + .08, 0, scene(1.7, 1150, 590, { in: 1.02 })],
        [n(8), 0, scene(1.24, 940, 560)],
        [n(9), .6, scene(1.06, 960, 548, { y: 540, in: .945 })],
      ]);
    } past(c, t < night ? 1 : .62); end(c);
  }

  // ================= 5 ออฟฟิศ =================
  function office(c, t, s, T) {
    const q = cue(s, T), call = q.line(2).t0 - .5, crack = q.cue('เสียง', 'แกรก'), cup = q('ส่วนบนโต๊ะ').t0 - .3;
    const back = (c, b = 0) => set(c, 'office', L.office, { blur: b, s: 1.25 }), her = (c, x, y, z, o) => near(c, 'PRAE', x, y, z, talk(T, 'แพร', t, { tired: 1, smile: 0, ...o }));
    const things = c => { L.officeDesk(c); at(c, 470, 828, c => G.folders(c, 9, 2)); at(c, 690, 828, c => G.folders(c, 5, 4)); at(c, 1500, 830, c => G.desklamp(c), 0, 1.24); at(c, 1330, 756, G.noodles, 0, .84); };
    shots(c, t, s, [
      [s.t0, 0, (c, t, k) => cam(c, k, [960, 540, 1], [960, 516, 1.06], c => { back(c); her(c, 960, 566, 1.16, { look: [.2 * noise(t * .6, 1), .7], nod: .35, L: [-70, 150], R: [70, 150] }); set(c, 'office-desk', things); at(c, 960, 834, c => G.laptop(c), 0, .72); glow(c, 960, 640, 330, '#cfe0ee', .20); glow(c, 1500, 720, 420, '#ffd79a', .26); })],
      [q('งานจะยุ่ง').t0 - .25, .5, (c, t, k) => cam(c, k, [960, 540, 1], [1000, 545, 1.05], c => {      // โต๊ะมองจากข้างบน มือถือเตือนหกโมงเย็น
        const on = ease(prog(t, q('หกโมงเย็น').t0 - .5, .4)), h = ease(prog(t, q('โทรหายาย').t0 - .25, 1)); set(c, 'work', c => { wood(c, 0, 0, W, H, '#b9a27e', { seed: 8, knots: 1 }); at(c, 330, 420, c => { for (let i = 0; i < 4; i++) at(c, i * 9 - 10, i * -7, c => G.put(c, -230, -300, 460, 600, ['#c9a15a', '#7f9a90', '#b5674e', '#e9e0ca'][i], 5, { shadow: [9, 13, 16, .4] }), [.05, -.03, .02, -.015][i]); for (let i = 0; i < 13; i++) pencil(c, seg(-160, -220 + i * 36, 120 + 60 * noise(i * 1.7, 3), -220 + i * 36), { color: '#7a746a', w: 4, a: .5, pass: 1 }); }); G.put(c, 700, -40, 620, 250, '#7c8084', 14, { shadow: [9, 13, 16, .4] }); for (let j = 0; j < 4; j++) for (let i = 0; i < 12; i++) G.put(c, 724 + i * 48, -24 + j * 44, 40, 36, '#3f444c', 5, { tex: .2, wob: .3 }); at(c, 1650, 330, G.calculator, .10, 1.25); at(c, 690, 880, G.pen, -.4, 1.5); });
        at(c, 1080, 620, c => G.mobile(c, on > .02 ? (c, w, h) => { c.globalAlpha = on; G.remind(c, w, h); } : null, on > .02 ? 1 : 0), -.06, 1.75); glow(c, 1080, 620, 560, '#ffd79a', .34 * on); if (h > 0) at(c, lerp(1720, 1290, h), lerp(1240, 830, h), c => K.flat(c, 'PRAE', { sleeve: '#f0e6cf' }), -.62, 1.7);
      })],
      [call, .4, (c, t, k) => cam(c, k, [960, 540, 1], [960, 528, 1.05], c => { back(c, 8); const off = q('ไม่เป็นไร').t1; her(c, 940, 520, 2.05, { ...CALL, turn: -.12, look: [to(t, -.3, [q('แล้วเหนื่อยไหม').t0, .4, .5], [q('ไม่เป็นไร').t0, -.2, .4]), to(t, 0, [q('แล้วเหนื่อยไหม').t0 + .2, .7, .4], [q('ไม่เป็นไร').t0, 0, .4])], smile: to(t, .2, [q('กินข้าว').t0 + .3, .7, .5], [q('แล้วเหนื่อยไหม').t0 + .3, .35, .5], [q('ไม่เป็นไร').t0 - .1, .75, .4], [crack + .1, .1, .7]), raise: to(t, .2, [crack, .8, .3]), worry: to(t, .1, [crack, .5, .4]) }); })],
      [crack + .75, 0, (c, t, k) => cam(c, k, [960, 540, 1], [960, 545, 1.03], c => { back(c, 8); her(c, 900, 470, 2.05, { turn: .3, nod: .5, look: [.7, .8], worry: .4, smile: to(t, .05, [q('สัญญาณ').t0, -.15, .8]), R: [96, 118], armR: { pose: 'hold', dir: -1.2 }, hold: { r: c => at(c, 10, -44, c => G.put(c, -24, -58, 48, 116, '#38332f', 9, { sun: [-1, -1, .3] }), .1) } }); glow(c, 1130, 840, 260, '#cfe0ee', .22); })],
      [cup, .5, (c, t, k) => { const e = ease(prog(t, cup, 2.6)); cam(c, e, [960, 330, 1.04], [1010, 700, 1.10], c => { at(c, -384, -216, c => back(c, 8), 0, 1.4); near(c, 'PRAE', 700, 300, 1.75, { t, tired: 1, smile: -.1, nod: .55, look: [.3, 1], sit: 170, L: [-64, 212], R: [64, 212] }); L.officeDesk(c, 930, -200, 2200); at(c, 330, 940, c => G.folders(c, 11, 6), 0, 1.3); at(c, 1240, 830, G.noodles, 0, 1.7); }); }],
    ]); wash(c, '#51608c', .12, 'soft-light'); finish(c, W, H, { vig: .46 });
  }

  // ================= โรงพยาบาล =================
  const ward = (c, night = 0, blur = 0) => set(c, `ward${night}`, c => L.ward(c, night), { blur, s: 1.25 });
  /** ยายนั่งบนเตียง หัวเตียงอยู่ขวา */
  const bed = (c, o, x0 = 640, x1 = 1640, y = 770) => { set(c, `bedback${x0}`, c => L.bedBack(c, x0, x1, y), { s: 1.25 }); at(c, x1 - 260, y + 300, c => K.im(c, { bust: 1, wear: K.wear.gown, lean: .08, ...o }), 0, 1.25); set(c, `blanket${x0}`, c => L.blanket(c, x0, x1, y), { s: 1.25 }); };
  const pillow = c => set(c, 'pillow', c => { shape(c, curve([[620, 1100, 1], [612, 620], [700, 430], [980, 372], [1270, 430], [1350, 640], [1344, 1100, 1]]), '#f7f3e6', { tex: .6, edge: .26, seed: 3, shadow: [10, 14, 24, .3], sun: [-1, -1, .2] }); for (const q of [[[700, 700], [760, 800], [740, 940]], [[1270, 680], [1220, 790], [1250, 930]], [[820, 440], [960, 470], [1120, 440]]]) pencil(c, curve(q, false), { color: '#b9b09a', w: 5, a: .4, pass: 1, taper: 1 }); });

  // ================= 6 ล้ม =================
  function fall(c, t, s, T) {
    const q = cue(s, T), n = i => q.line(i).t0 - .2, go = q.line(10).t0 - .4, neat = q('ปิดบัญชีร้านชำ').t0 - .3, back = q('แล้วก็หันมา').t0 - .1;
    const yai = o => talk(T, 'ยาย', t, { wear: K.wear.gown, smile: .35, ...o }), prae = o => talk(T, 'แพร', t, { tired: .8, worry: .5, smile: 0, ...o });
    const two = (c, k, a, b) => cam(c, k, [1010, 520, 1.06], [1020, 522, 1.10], c => { ward(c); near(c, 'PRAE', 810, 262, 1.08, prae({ turn: .42, look: [.6, .3], L: [-12, 196], R: [12, 200], armL: { dir: 1.2 }, armR: { dir: 1.9 }, ...a })); bed(c, yai({ turn: -.5, look: [-.7, -.2], L: [-92, 158], R: [-4, 164], armR: { dir: 2.4 }, ...b })); });
    const yaiFace = (c, k, o) => cam(c, k, [960, 540, 1], [960, 530, 1.03], c => { ward(c, 0, 8); pillow(c); near(c, 'IM', 950, 500, 2.2, yai({ turn: -.2, look: [-.45, -.1], ...o })); }), praeFace = (c, k, o) => cam(c, k, [960, 540, 1], [960, 530, 1.03], c => { ward(c, 0, 8); near(c, 'PRAE', 970, 500, 2.05, prae({ turn: .22, look: [.4, .25], ...o })); });
    shots(c, t, s, [
      [s.t0, 0, (c, t, k) => cam(c, k, [960, 540, 1], [985, 560, 1.06], c => {      // พื้นเปียกหลังร้าน มองจากข้างบน
        set(c, 'wet', c => { wood(c, 0, 0, W, H, '#7d5a42', { up: true, seed: 34, knots: 2 }); for (let i = 1; i < 9; i++) { c.fillStyle = 'rgba(30,14,10,.5)'; c.fillRect(i * 214, 0, 5, H); } L.fill(c, 0, 0, W, H, 'rgba(40,34,52,.30)'); shape(c, curve([[420, 330], [700, 210], [1080, 250], [1330, 180], [1590, 330], [1560, 560], [1330, 640], [1180, 880], [820, 860], [660, 700], [430, 640]]), '#6f7f86', { tex: .5, edge: .2, wob: 8, seed: 5, sun: [-1, -1, .5] }); });
        c.save(); c.globalAlpha = .5; L.ripple(c, t, 480, 260, 1040, 560, 46, '#eaf4f2', .8); c.restore(); at(c, 470, 420, c => G.bucket(c, '#5f8f8c'), -1.75, 1.6); at(c, 1130, 560, c => G.flipflop(c, '#8f4a3a'), .9, 1.35); at(c, 1540, 850, c => G.flipflop(c, '#8f4a3a'), 2.6, 1.35);
        for (let i = 0; i < 3; i++) { const p = ((t * .55 + i / 3) % 1); c.save(); c.globalAlpha = .5 * (1 - p); c.strokeStyle = '#eef6f4'; c.lineWidth = 3; c.beginPath(); c.ellipse(760, 560, 20 + 150 * p, 12 + 90 * p, 0, 0, TAU); c.stroke(); c.restore(); } P.beam(c, [[1300, -40], [1700, -40], [1240, 1120], [760, 1120]], '#ffe7b4', .55, 30);
      })],
      [q.cue('บรรยากาศ', 'โรงพยาบาล') + .1, .5, (c, t, k) => two(c, k, {}, {})],
      [n(2), 0, (c, t, k) => yaiFace(c, k, { smile: to(t, .3, [n(2) + .5, .75, .5]) })],
      [n(3), 0, (c, t, k) => praeFace(c, k, { worry: .8, smile: -.15 })],
      [n(4), 0, (c, t, k) => yaiFace(c, k, { smile: .7, raise: .5, look: [.5, .1], turn: .1, R: [94, 34], armR: { pose: 'point', dir: -1.7 }, front: 'r' })],
      [n(5), 0, (c, t, k) => cam(c, k, [960, 540, 1], [980, 536, 1.03], c => { ward(c, 0, 6); near(c, 'DOCTOR', 1230, 380, 1.72, { t, smile: .1, worry: .45, turn: -.4, look: [-.6, .1], nod: .10 + .22 * Math.max(0, Math.sin((t - n(5)) * 2.4)) * prog(t, n(5) + .8, .5), L: [-52, 142], R: [56, 146], armL: { pose: 'hold', dir: .2, bend: 1 }, armR: { pose: 'hold', dir: 2.9, bend: -1 }, carry: c => at(c, 2, -392, c => { G.put(c, -54, -70, 108, 144, '#9a7450', 6, { shadow: [5, 8, 9, .34] }); G.put(c, -46, -58, 92, 124, '#f7f3e6', 3); G.put(c, -18, -78, 36, 18, '#8d9693', 4); }) }); at(c, 520, 1620, c => K.back.prae(c, { t, tilt: .03 }), 0, 1.98); })],
      [n(6), 0, (c, t, k) => praeFace(c, k, { worry: .6, smile: to(t, 0, [q('ยายไปอยู่กับหนู').t0, .4, .5]), look: [to(t, .4, [q('เราปิดร้าน').t0, .1, .3], [q('ยายไปอยู่').t0, .5, .3]), .2] })],
      [n(7), 0, (c, t, k) => cam(c, k, [1160, 372, 1.46], [1130, 370, 1.50], c => { ward(c); const a = n(7) + .3; bed(c, yai({ turn: to(t, -.35, [a, -1, 1], [back, .12, .9]), look: [to(t, -.4, [a, -1, .7], [back, .15, .7]), to(t, 0, [a, -.3, .8], [back, .1, .7])], smile: to(t, .3, [a + .4, -.1, 1.2], [back + .45, .7, .8]), worry: to(t, 0, [a + .6, .45, 1], [back, 0, .8]), L: [-92, 158], R: [-4, 164], armR: { dir: 2.4 } })); })],
      [n(8), 0, (c, t, k) => yaiFace(c, k, { smile: .7, turn: -.12 })],
      [n(9), 0, (c, t, k) => two(c, k, { smile: .7, worry: .1 }, { smile: .7 })],
      [go, .7, (c, t, k) => cam(c, k, [960, 540, 1], [960, 516, 1.06], c => {      // เปิดประตูร้านจากข้างใน
        const o = ease(prog(t, go + 1, 2.4)), gap = 520 - 4 * lerp(130, 34, o), r = Math.min(gap - 14, 150), done = ease(prog(t, go + 3.1, .9)); L.inside(c, t, 'day', o, c => { if (gap > 2) at(c, 960, 872, c => K.prae(c, { t, smile: .1, worry: .3, tired: .6, look: [.6 * Math.sin((t - go) * .9) * done, .1], turn: .3 * Math.sin((t - go) * .9 - .3) * done, L: [lerp(-Math.max(20, r), -76, done), lerp(70, 196, done)], R: [lerp(Math.max(20, r), 76, done), lerp(70, 196, done)], armL: { dir: lerp(3.0, 1.6, done) }, armR: { dir: lerp(.1, 1.5, done) } }), 0, 1.02); });
        shade(c, [[912, 836], [1008, 836], [1090, 1090], [830, 1090]], .42 * o, 16); c.fillStyle = `rgba(30,20,34,${.52 * (1 - o)})`; c.fillRect(-60, -60, W + 120, H + 120); if (o > .3) dust(c, t, 40, [420, 200, 1080, 800]);
      })],
      [neat, .5, (c, t, k) => cam(c, k, [960, 540, 1.02], [960, 532, 1.06], c => {      // จัดของเป็นระเบียบ งานถนัด
        desk(c); ledger(c, t, { x: 800, y: 560, z: .84, rows: 0 }); at(c, 1640, 470, G.calculator, 0, 1.45); const h = ease(prog(t, neat + .5, .9)), off = ease(prog(t, neat + 2.0, .9)), x = lerp(1960, 1500, h); at(c, x, 560, c => G.pen(c), Math.PI / 2 + lerp(.5, 0, h), 2.0); if (off < 1) at(c, x + 60 + 460 * off, 690 + 330 * off, c => K.flat(c, 'PRAE', { sleeve: '#f0e6cf' }), -.5, 1.5);
      })],
    ], (c, t, a) => { if (a >= go) morning(c, t, .2); else { L.slats(c, t, .14, { slope: .24, gap: 380, th: 210 }); glow(c, 400, 0, 1200, '#f4f0d8', .16); } }); end(c);
  }

  // ================= สมุดบัญชีของแพร =================
  const LIST = [['fish', '3'], ['umbrella', '7'], ['rooster', '5'], ['eggs', '2'], ['scissors', '1']], BLUE = '#35507c', RED = '#b8402f';
  /** เขียนตัวหนังสือทีละตัว · k 0-1 · คืนตำแหน่งปลายปากกา */
  function write(c, str, x, y, size, k, o = {}) { if (k <= 0) return null; k = clamp(k); c.save(); c.font = `600 ${size}px Mali`; const w = c.measureText(str).width, a = o.align === 'left' ? x : x - w / 2; c.beginPath(); c.rect(a - 10, y - size * 1.1, (w + 20) * k, size * 2.2); c.clip(); P.text(c, str, a, y, size, { align: 'left', weight: 600, color: o.color ?? BLUE }); c.restore(); return [a + w * k, y + size * (.12 + .2 * Math.sin(k * str.length * 3))]; }
  const tip = (c, str, x, y, size, left) => { c.save(); c.font = `600 ${size}px Mali`; const w = c.measureText(str).width; c.restore(); const a = left ? x : x - w / 2; return k => [a + w * k, y + size * (.12 + .2 * Math.sin(k * str.length * 3))]; }, along = q => k => q[Math.min(q.length - 1, Math.floor(clamp(k) * (q.length - 1)))], scribble = (x, y, rx, ry, n = 2) => k => [x + rx * Math.cos(k * n * TAU), y + ry * Math.sin(k * n * TAU)];
  /** มือที่กำลังเขียน: list = [[เริ่ม, กี่วินาที, k => ปลายปากกา], ...] ระหว่างช่วงมือเลื่อนไปหาจุดถัดไปเอง เข้าและออกตามแนวแขนจนพ้นจอเสมอ · long = ความยาวดินสอ */
  function hand(c, t, list, f, long = 270) {
    const n = list.length, end = i => list[i][0] + list[i][1], m = c.getTransform(), z = Math.hypot(m.a, m.b), go = (a, b, k) => a.map((v, i) => lerp(v, b[i], ease(k))); let p;
    const out = p => { const s = Math.max(200, Math.min((W + 30 - m.a * p[0] - m.c * p[1] - m.e) / .79, (H + 30 + .6 * long * z - m.b * p[0] - m.d * p[1] - m.f) / .61)); return [clamp(s / 760, .6, 1.6), [p[0] + .79 * s / z, p[1] + .61 * s / z]]; }, [i0, a0] = out(list[0][2](0)), [i1, a1] = out(list[n - 1][2](1)); if (t < list[0][0] - i0 || t > end(n - 1) + i1) return;
    if (t < list[0][0]) p = go(a0, list[0][2](0), prog(t, list[0][0] - i0, i0)); else if (t >= end(n - 1)) p = go(list[n - 1][2](1), a1, prog(t, end(n - 1), i1)); else for (let i = 0; i < n; i++) { if (t < end(i)) { p = list[i][2](prog(t, list[i][0], list[i][1])); break; } if (t < list[i + 1][0]) { p = go(list[i][2](1), list[i + 1][2](0), prog(t, end(i), list[i + 1][0] - end(i))); break; } } at(c, p[0], p[1], f);
  }
  const PEN = c => K.writer(c, 'PRAE', { pen: 1, tool: '#c4472f', sleeve: '#f0e6cf', long: 270 });
  const TICK = i => curve([[452, -202 + i * 120], [482, -172 + i * 120], [544, -242 + i * 120]], false, 4);
  /** ตารางของแพร ตีเส้นเรียบร้อย · rows วาดกี่แถว · row(i) => { ok: 0-1 ติ๊ก, baht: 0-1 เขียนว่าไม่ทราบจำนวน } · over(c) วาดเพิ่มบนกระดาษ */
  function ledger(c, t, o = {}) {
    at(c, o.x ?? 960, o.y ?? 540, c => {
      c.drawImage(P.layer("ledger", 1560, 1040, c => { c.translate(780, 520); G.put(c, -720, -470, 1440, 940, '#f6efdc', 4, { shadow: [12, 18, 24, .42], tex: .24, edge: .2 }); P.text(c, 'บัญชีเงินเชื่อ ร้านยายอิ่ม', -650, -398, 52, { align: 'left', weight: 600, color: C.ink }); c.fillStyle = '#e4d9ba'; c.fillRect(-660, -340, 1320, 74); for (let i = 0; i < 7; i++) { c.fillStyle = '#7f8f96'; c.fillRect(-660, [-340, -266, -146, -26, 94, 214, 334][i], 1320, i < 2 ? 4 : 2.4); } for (const x of [-660, -330, -130, 330, 658]) { c.fillStyle = '#7f8f96'; c.fillRect(x, -340, 3, 676); } for (const [s, x] of [['ลูกหนี้', -495], ['ขีด', -230], ['เป็นเงิน (บาท)', 100], ['ปิดบัญชี', 494]]) P.text(c, s, x, -302, 38, { weight: 600, color: C.ink }); P.text(c, 'รวมทั้งหมด', -560, 396, 40, { weight: 600, color: C.ink }); c.fillStyle = '#7f8f96'; c.fillRect(-130, 424, 460, 3); c.fillRect(-130, 432, 460, 3); }), -780, -520);
      LIST.slice(0, o.rows ?? 5).forEach(([n, k], i) => { const y = -206 + i * 120, r = o.row?.(i) ?? {}; at(c, -495, y, c => G.draw(c, n, 0, { seed: 5 + i * 3, pen: { color: BLUE, w: 7, wob: .8, pass: 1 } }), [.04, -.03, .02, 0, -.04][i], .29); P.text(c, k, -230, y + 2, 58, { weight: 600, color: BLUE }); if (r.ok > 0) pencil(c, TICK(i), { color: RED, w: 11, a: .95, to: r.ok, wob: .6 }); if (r.baht > 0) write(c, 'ไม่ทราบจำนวน', 100, y + 2, 50, r.baht, { color: RED }); }); o.over?.(c);
    }, o.rot ?? -.008, o.z ?? 1);
  }
  /** สมุดของยายเปิดอยู่บนโต๊ะ */
  const notebook = (c, t, k, arts, x, y, z, live, rot = .012) => at(c, x, y, c => G.openbook(c, t, k, arts, live), rot, z);

  // ================= 7 สมุด =================
  const PAGES = [{ name: 'moon', marks: 4, sun: 1 }, { name: 'pot', marks: 2, sun: 1 }, { name: 'bowl', marks: 6, sun: 1 }, { name: 'fish', marks: 3, sun: 1, s: .84 }, { name: 'umbrella', marks: 7, sun: 1, s: .95 }, { name: 'rooster', marks: 5, sun: 1 }];
  /** แพรนั่งที่โต๊ะ มองจากฝั่งผนัง ประตูอยู่ข้างหลังแพร · mode แสง · desk(c) ของบนโต๊ะ */
  function seat(c, t, o) {
    inside(c, o.mode ?? 'day', o.open ?? 1, o.blur ?? 4); const p = { t, sit: 170, L: [-88, 184], R: [88, 184], armL: { dir: 1.0 }, armR: { dir: 2.14 }, ...o.pose }, [x, y, z] = o.at ?? [960, 400, 1.7]; near(c, 'PRAE', x, y, z, { ...p, noArms: 1 }); deep(c, 806, 960); o.desk?.(c); near(c, 'PRAE', x, y, z, { ...p, only: 'arms' });
  }
  const tools = c => { at(c, 1560, 900, c => G.calculator(c), 1.4, 1.1, .42); at(c, 1330, 930, c => G.pen(c), -.10, 1.1, .7); };
  function ledgerScene(c, t, s, T) {
    const q = cue(s, T), n = i => q.line(i).t0 - .2, page = i => q.line(i).t0 - .25, up = q('พอเปิดเข้าจริง').t0, tv = q('แค่นี้ก่อนนะ').t0, who = q('เรื่องของใคร').t0 - .2, hang = q.line(12).t0 - .25;
    const F = [[q.line(2).t0 + .1, 1], [q.line(2).t0 + .8, 1], [q.line(2).t0 + 1.5, 1], [page(4), 1], [page(5), 1], [q('ใต้รูป').t0 - .1, -1], [q('ใต้รูป').t0 + .45, -1], [q('บางหน้าเจ็ด').t0 - .55, 1], [q('แล้วแทบทุกหน้า').t0 - .1, 1]], k = 1 + F.reduce((a, [f, d]) => a + d * ease(prog(t, f, .7)), 0), still = Math.abs(k - Math.round(k)) < 1e-4, K1 = still ? Math.round(k) : k;
    const book = (c, z0, z1, k2, y = 520) => cam(c, k2, [1180, y, z0], [1200, y + 6, z1], c => { desk(c); at(c, 300, 620, G.calculator, -.08, 1.35); at(c, 360, 250, c => G.pen(c), .12, 1.6); notebook(c, t, K1, PAGES, 960, 540, 1.32, still && t > F[2][0] + 1 ? { act: ease(prog(t, q.line(3).t0, .6)) } : undefined); });
    shots(c, t, s, [
      [s.t0, 0, (c, t, k) => cam(c, k, [960, 540, 1], [1010, 568, 1.06], c => { set(c, 'corner', c => L.corner(c, 9, 20), { s: 1.25 }); at(c, 560, 765, c => G.phone(c), 0, 1.3); L.hung(c, 1290, 250, .05 * Math.sin(t * .9)); })],
      [n(1), .4, (c, t, k) => cam(c, k, [960, 540, 1], [960, 530, 1.05], c => { const o = ease(prog(t, up - .4, 1.4)), z = prog(t, up + 1.1, .4), edge = k => { const e = G.lid(k); return [e[0] * .765, 199 + e[1] * .765]; }, mid = edge(.5), go = (a, b, k) => a.map((v, i) => lerp(v, b[i], ease(clamp(k)))); seat(c, t, {      // มือหนึ่งยกปก อีกมือรับไปวาง
        pose: { look: [0, 1], nod: .7, eyes: lerp(1, 1.12, z), raise: z * .9, smile: to(t, .25, [up + 1, 0, .4]), L: o < .5 ? go([-60, 172], mid, (o - .06) / .44) : go(edge(o), [-118, 186], (o - .62) / .38), R: go(edge(Math.min(o, .5)), [118, 186], (o - .44) / .56) }, desk: c => { tools(c); at(c, 960, 916, c => G.lying(c, o), 0, 1.3); } }); })],
      [n(2), .3, (c, t, k) => book(c, 1.12, 1.16, k)],
      [page(3), 0, (c, t, k) => book(c, 1.34, 1.36, k, 480)],
      [page(6), 0, (c, t, k) => book(c, 1.30, 1.36, k, 640)],
      [n(7), 0, (c, t, k) => cam(c, k, [960, 540, 1], [960, 528, 1.04], c => { const a = q('เพิ่งเคย').t0; seat(c, t, { pose: { look: [0, to(t, 1, [a + .3, 0, .35])], nod: to(t, .7, [a + .3, -.05, .5]), raise: to(t, 0, [a + .4, .7, .3]), smile: to(t, 0, [a + .6, -.25, .4]), L: [-118, 186], R: [118, 186] }, desk: c => { tools(c); at(c, 960, 916, c => G.lying(c), 0, 1.3); } }); })],
      [n(8) - .1, .5, (c, t, k) => cam(c, k, [960, 540, 1], [960, 528, 1.05], c => { seat(c, t, { pose: talk(T, 'แพร', t, { ...CALL, sit: 170, L: [-100, 186], armL: { dir: 1.0 }, worry: .5, smile: 0, turn: to(t, 0, [q('แล้วไก่นี่').t0 - .2, .12, .4]), look: [0, to(t, .2, [q('แล้วไก่นี่').t0 - .2, 1, .3], [q('แล้วไก่นี่').t1, .1, .4])], nod: to(t, .1, [q('แล้วไก่นี่').t0 - .2, .5, .3], [q('แล้วไก่นี่').t1, .1, .4]) }), desk: c => { tools(c); at(c, 860, 916, c => G.lying(c), 0, 1.3); } }); })],
      [who, 0, (c, t, k) => cam(c, k, [960, 540, 1], [945, 530, 1.03], c => {      // ยายรับสายไป ตาดูละครไป
        ward(c, 0, 8); pillow(c); const v = to(t, 0, [tv - .1, 1, .35]); near(c, 'IM', 950, 480, 2.1, talk(T, 'ยาย', t, { wear: K.wear.gown, ...CALL, smile: lerp(.6, .3, v), raise: .9 * v, look: [lerp(.2, -1, v), 0], turn: lerp(.1, -.55, v) })); glow(c, 0, 460, 900, '#bcd8ea', .16 + .08 * noise(t * 2.2, 3) * v);
      })],
      [hang, 0, (c, t, k) => cam(c, k, [980, 520, 1.06], [960, 522, 1.09], c => { ward(c); const v = ease(prog(t, hang + .4, 1.4)); bed(c, { t, turn: -.8, look: [-1, 0], smile: .1, raise: .8, lean: lerp(.02, -.13, v), mouth: v > .5 ? [12, 5, 0] : undefined, L: [-96, 158], R: [-30, 170], armR: { dir: 2.6 } }); set(c, 'tv', c => { G.put(c, 150, 300, 250, 330, '#4a4540', 16, { shadow: [12, 18, 24, .4], sun: [1, -1, .3] }); for (let i = 0; i < 9; i++) { c.fillStyle = 'rgba(20,16,14,.5)'; c.fillRect(182, 352 + i * 24, 130, 8); } G.put(c, 176, 628, 200, 20, '#8a7a66', 4); G.put(c, 262, 640, 26, 360, '#8a7a66', 4); }); glow(c, 460, 460, 620, '#c4deee', .24 + .09 * noise(t * 2.2, 3)); })],
    ], (c, t, a) => { if (a >= who) glow(c, 400, 0, 1200, '#f4f0d8', .14); else if (a < n(2) || a >= n(7)) morning(c, t, .24); else L.slats(c, t, .36, { slope: .22, gap: 330, th: 180 }); }); end(c);
  }

  // ================= 8 เดาแบบนักบัญชี =================
  function rule(c, t, s, T) {
    const q = cue(s, T), a = q('พระอาทิตย์คงแปลว่า').t0, b = q('ก็ปิดบัญชี').t0 - 1.3, last = q.line(1).t0 - .2, two = q('เพราะฉะนั้น').t0 - .3, one = q('ข้อแรก').t0, sec = q('ข้อสอง').t0;
    const END = [{ name: 'eggs', marks: 2, sun: 1 }, { name: 'scissors', marks: 1, sun: 1, s: .95 }, { name: 'suitcase', marks: 52 }];
    shots(c, t, s, [
      [s.t0, 0, (c, t, k) => cam(c, k, [960, 540, 1], [990, 535, 1.05], c => { desk(c); at(c, 1745, 760, G.calculator, .12, 1.3); ledger(c, t, { x: 880, y: 545, row: i => ({ ok: prog(t, b + i * .62, .42) }), over: c => {
        at(c, 230, -398, c => G.draw(c, 'sun', 0, { seed: 4, to: prog(t, a - .5, .7), pen: { color: RED, w: 7, pass: 1 } }), 0, .42); write(c, '= จ่ายแล้ว', 290, -398, 48, prog(t, a + .4, 1), { color: RED, align: 'left' }); hand(c, t, [[a - .5, .7, scribble(230, -398, 28, 26, 2.2)], [a + .4, 1, tip(c, '= จ่ายแล้ว', 290, -398, 48, 1)], ...LIST.map((_, i) => [b + i * .62, .42, along(TICK(i))])], PEN);
      } }); })],
      [last, .4, (c, t, k) => { const f = 2 + ease(prog(t, last + .5, .9)), st = f >= 3 || f <= 2; cam(c, ease(k), [1130, 540, 1.10], [1220, 548, 1.30], c => { desk(c); at(c, 250, 560, G.calculator, -.06, 1.3); notebook(c, t, st ? Math.round(f) : f, END, 960, 540, 1.3, st && f > 2.5 ? { act: 0 } : undefined); }); }],
      [two, .5, (c, t, k) => cam(c, k, [960, 540, 1], [945, 540, 1.04], c => {      // จดสองข้อที่ต้องรู้ก่อนวันจันทร์
        desk(c); notebook(c, t, 3, END, 1230, 520, 1.06, { act: 0 }, .03); at(c, 520, 560, c => {
          G.put(c, -430, -340, 860, 680, '#f6efdc', 4, { shadow: [10, 16, 20, .42], tex: .24, edge: .2, seed: 9 }); for (let i = 0; i < 6; i++) { c.fillStyle = 'rgba(94,122,142,.34)'; c.fillRect(-390, -226 + i * 104, 780, 2.4); }
          const h0 = q('ก่อนถึงวันจันทร์').t0 - .1, Q = seg(-142, 98, -150, 206, .02), p1 = prog(t, one + .05, .7), p3 = prog(t, sec + .55, .3); write(c, 'ก่อนวันจันทร์', -20, -272, 54, prog(t, h0, 1.1), { color: C.ink });
          if (t > one - .5) write(c, '1.', -350, -90, 76, prog(t, one - .5, .2), { align: 'left' }); if (p1 > 0) at(c, -140, -96, c => G.draw(c, 'suitcase', 0, { seed: 2, to: p1, pen: { color: BLUE, w: 7, pass: 1 } }), .02, .56); write(c, '= ใคร?', 150, -90, 84, prog(t, one + 1, .65));
          if (t > sec + .1) write(c, '2.', -350, 152, 76, prog(t, sec + .1, .18), { align: 'left' }); if (p3 > 0) pencil(c, Q, { color: BLUE, w: 9, to: p3 }); write(c, '= ? บาท', 170, 152, 84, prog(t, sec + 1.15, .9));
          hand(c, t, [[h0, 1.1, tip(c, 'ก่อนวันจันทร์', -20, -272, 54)], [one - .5, .2, tip(c, '1.', -350, -90, 76, 1)], [one + .05, .7, scribble(-140, -96, 60, 56)], [one + 1, .65, tip(c, '= ใคร?', 150, -90, 84)], [sec + .1, .18, tip(c, '2.', -350, 152, 76, 1)], [sec + .55, .3, along(Q)], [sec + 1.15, .9, tip(c, '= ? บาท', 170, 152, 84)]], PEN);
        }, -.02);
      })],
    ]); L.slats(c, t, .40, { slope: .22, gap: 330, th: 180 }); dust(c, t, 30, [100, 60, 1700, 960]); end(c);
  }

  // ================= ท่าถือของที่ใช้บ่อย =================
  /** กอดสมุด */
  const HUG = { L: [34, 76], R: [-34, 100], armL: { pose: 'hold', dir: -.5 }, armR: { pose: 'hold', dir: 3.6 }, carry: c => at(c, 2, -406, c => G.book(c), .05, .34) };
  /** กางสมุดอ่าน (นั่งพื้น) */
  const READ = { floor: 1, L: [-96, 190], R: [96, 190], armL: { pose: 'hold', dir: -1.2, bend: 1 }, armR: { pose: 'hold', dir: 4.3, bend: -1 }, carry: c => at(c, 0, -26, c => G.standing(c, 1, 114, 150)) };
  /** ถือแผ่นบัญชีกับปากกา */
  const NOTE = (leg = 330) => ({ L: [-34, 150], R: [46, 128], armL: { pose: 'hold', dir: .1 }, armR: { pose: 'hold', dir: 2.5 }, hold: { r: K.hold.pen }, carry: c => at(c, -2, -leg - 44, c => { G.put(c, -62, -66, 124, 146, '#9a7450', 5, { shadow: [5, 8, 9, .34] }); G.put(c, -54, -56, 108, 128, '#f6efdc', 3); for (let i = 0; i < 5; i++) { c.fillStyle = 'rgba(94,122,142,.5)'; c.fillRect(-44, -34 + i * 21, 88, 2); } }, -.05) });
  /** หน้าสมุดเทียบกับหน้าคนจริง: รูปอยู่ซ้าย ตัวจริงอยู่ขวา */
  const compare = (c, t, k, name, bg, who) => cam(c, k, [960, 540, 1], [975, 538, 1.045], c => { bg(c); who(c); at(c, 236, 700, c => G.openbook(c, t, PAGES.findIndex(p => p.name === name) + 1, PAGES, { act: .7 }), -.045, 1.40); });
  /** หน้าร้านยาย มียายนั่งอยู่หลังตู้ */
  const front = (c, t, o = {}) => { L.shopfront(c, t, o.sign ? { sign: o.sign } : {}); if (o.im !== 0) at(c, 960, 866, c => K.im(c, { t, bust: 1, ...ARMS.lap, ...o.im }), 0, .64); if (o.cab !== 0) at(c, 425, 310, c => cabinetSmall(c), 0, .5); };

  // ================= 9 ท่าน้ำ: ปลามีหนวด =================
  const pier = (c, t, mode = 'day', blur = 0) => { set(c, 'pier-' + mode, c => { L.pier(c, mode); if (mode === 'day') { at(c, 1390, 700, L.drying, 0, .86); L.post(c, 210, 700, 150); } }, { s: 1.25, blur }); if (!blur) { c.save(); c.beginPath(); c.rect(0, 380, W, 256); c.clip(); L.ripple(c, t, 0, 392, W, 236, 44, mode === 'day' ? '#ffffff' : '#dfe8e6', mode === 'day' ? .42 : .24); c.restore(); } };
  function pierScene(c, t, s, T) {
    const q = cue(s, T), n = i => q.line(i).t0 - .2, see = q('เห็นหน้าลุงปุ๊บ').t0 - .3, stroke = q('ลูบหนวด').t0 - .1, day4 = n(8), days = [n(7) - .1, q('แกก็ถามทุกวัน').t0 - .25, q('ลุงก็ตอบทุกวัน').t0 - .25], up = q('แล้วก็เงยขึ้นมา').t0;
    const ming = o => talk(T, 'ลุงมิ่ง', t, { floor: 1, smile: .35, ...o }), prae = o => talk(T, 'แพร', t, { floor: 1, smile: .1, ...o });
    const both = (c, k, a = {}, b = {}) => cam(c, k, [960, 540, 1], [970, 538, 1.035], c => { pier(c, t); near(c, 'PRAE', 650, 512, 1.5, prae({ turn: .42, look: [.6, .1], ...NOTE(30), ...a })); near(c, 'MING', 1260, 500, 1.5, ming({ turn: -.38, look: [-.6, .1], ...b })); at(c, 960, 1000, c => G.lying(c, 1, 170, 52), 0, 1); });
    const face = (c, k, f) => cam(c, k, [960, 540, 1], [960, 530, 1.03], c => { pier(c, t, 'day', 7); f(c); });
    shots(c, t, s, [
      [s.t0, 0, (c, t, k) => cam(c, k, [960, 540, 1], [990, 548, 1.05], c => {      // ลุงมิ่งนั่งซ่อมแห แพรเดินเข้ามา
        pier(c, t); at(c, 1010, 596 + 3 * Math.sin(t), c => G.boat(c, 430), .006 * Math.sin(t * .9)); const w = Math.sin(t * 2.3); near(c, 'MING', 1200, 584, 1.3, { t, floor: 1, smile: .1, nod: .75, look: [.1, .9], L: [-52, 150], R: [44 + 26 * w, 118 - 16 * w], armL: { pose: 'hold', dir: .4 }, armR: { pose: 'hold', dir: 2.4 }, carry: c => at(c, 8, -44, c => G.net(c, 260, 120)) });
        stroll(c, K.prae, -60, 996, 1.12, 128, t - s.t0, { ...HUG, look: [.9, .2], smile: .1 });
      })],
      [see, 0, (c, t, k) => compare(c, t, k, 'fish', c => pier(c, t, 'day', 6), c => near(c, 'MING', 1390, 470, 2.05, ming({ turn: -.35, nod: to(t, .5, [see + .9, 0, .6]), look: [to(t, -.2, [see + .9, -.8, .5]), to(t, .9, [see + .9, .1, .5])], raise: to(t, 0, [see + 1.2, .6, .5]), smile: 0 })))],
      [n(1), 0, (c, t, k) => cam(c, k, [960, 540, 1], [960, 520, 1.06], c => {      // ดูรูปอยู่นาน แล้วลูบหนวด
        pier(c, t, 'day', 7); const r = ease(prog(t, stroke, .8)), g = .5 + .5 * Math.sin((t - stroke) * 3.1 - 1.4), p = [lerp(96, -8 - 8 * g, r), lerp(190, -14 + 46 * g, r)]; near(c, 'MING', 960, 440, 1.95, ming({ ...READ, R: p, armR: { pose: 'hold', dir: lerp(4.3, 3.45 - .2 * g, r), bend: r > .3 ? undefined : -1 }, front: r > .3 ? 'r' : '', nod: to(t, .1, [q.line(1).t1 - .1, .6, .5], [n(3), .1, .5]), look: [0, to(t, .1, [q.line(1).t1 - .2, 1, .4], [n(3), 0, .4])], raise: to(t, .9, [q.line(1).t1 + .4, .1, .8], [n(3), .5, .4]), smile: to(t, .1, [stroke + 1.2, .75, 1.2]) }));
      })],
      [n(4), 0, (c, t, k) => both(c, k, {}, { nod: .1, L: [-60, 150], R: [lerp(56, 118, hump(t, n(5) + .1, .35, .9, .5)), lerp(150, 52, hump(t, n(5) + .1, .35, .9, .5)) + 10 * Math.sin(t * 9) * hump(t, n(5) + .3, .3, .6, .4)], armR: { dir: lerp(1.6, -1.0, hump(t, n(5) + .1, .35, .9, .5)) }, smile: to(t, .4, [q('จำได้แต่สามวันนั้น').t0, .0, .9]), look: [to(t, -.6, [q('จำได้แต่สามวันนั้น').t0, .5, .8]), .1] })],
      [n(6), .6, (c, t, k) => { cam(c, k, [978, 540, 1.02], [990, 530, 1.07], c => {      // ปีนั้นเรือจม
        pier(c, t, 'grey'); c.save(); c.beginPath(); c.rect(0, 200, W, 336 + 2 * Math.sin(t)); c.clip(); at(c, 1190, 560 + 3 * Math.sin(t * .8), c => G.boat(c, 620, '#6f5a48'), .20 + .01 * Math.sin(t * .8)); c.restore(); L.ripple(c, t, 860, 522, 700, 34, 18, '#eef4f0', .7); L.rain(c, t, 0, 0, W, H, .8, 4); at(c, 560, 1480, c => K.back.ming(c, { t, tilt: .03, lean: .02, L: [-76, 196], R: [76, 196], armL: { dir: 1.5 }, armR: { dir: 1.6 } }), 0, 1.45);
      }); past(c, .75); }],
      ...days.map((a, i) => [a, i ? .5 : .6, (c, t, k) => { cam(c, k, [960, 560, 1.06], [960, 560, 1.08], c => {      // เดินวนหน้าร้าน สามเย็น
        const d = i % 2 ? -1 : 1, x = [440, 1480, 400][i], X = x + d * 126 * (t - a); front(c, t, { im: { wear: K.wear.im60, turn: clamp((X - 960) / 420, -.8, .8), look: [clamp((X - 960) / 300, -1, 1), .1], worry: .4, raise: .3, smile: .1, mouth: hump(t, a + .5, .12, .5) > .5 ? [13, 5 + 5 * Math.sin(t * 14), 1] : undefined } }); stroll(c, K.ming, x, 1010, 1.0, d * 126, t - a, { nod: .7, look: [d * .2, .8], worry: .7, smile: -.2, tilt: .03 * d });
      }); wash(c, ['#f0a868', '#c88a92', '#7a80a8'][i], [.26, .34, .42][i]); past(c, .5); }]),
      [day4, .7, (c, t, k) => { cam(c, k, [980, 590, 1.16], [990, 592, 1.20], c => {      // วันที่สี่ ถอดหมวก
        front(c, t, { im: 0 }); const say = q('ว่าที่บ้าน').t0, w = .5 * Math.sin(t * .7); at(c, 750, 1012, c => K.ming(c, { t, turn: .5, nod: to(t, .55, [day4 + .4, .1, .8], [say, .85, 1.2]), look: [.5, to(t, .5, [day4 + .4, 0, .6], [say, .9, .9])], worry: .9, smile: -.25, L: [-78 + 3 * w, 176], R: [82 + 3 * w, 176], armL: { pose: 'hold', dir: .4 }, armR: { pose: 'hold', dir: 2.7 }, carry: c => at(c, 2 + 3 * w, -186, c => K.hats.ngob(c), 0, .86), noShadow: 0 }), 0, 1.0); at(c, 1150, 1004, c => K.im(c, { t, wear: K.wear.im60, turn: -.5, look: [-.7, -.2], raise: .1, worry: to(t, .2, [say, .7, 1]), smile: to(t, .1, [say + 1.6, .35, .9]), L: [lerp(-74, -138, ease(prog(t, say + .5, 1.1))), lerp(210, 124, ease(prog(t, say + .5, 1.1)))], armL: { dir: lerp(1.6, 2.9, ease(prog(t, say + .5, 1.1))) } }), 0, 1.04);
      }); wash(c, '#5d6496', .44); glow(c, 1010, 560, 760, '#ffc572', .30); past(c, .45); }],
      [n(9), .5, (c, t, k) => face(c, k, c => near(c, 'PRAE', 930, 440, 1.95, prae({ ...READ, turn: .2, look: [to(t, 0, [n(9) + .6, .5, .4]), to(t, .8, [n(9) + .5, 0, .4])], raise: .6, smile: .55 })))],
      [n(10), 0, (c, t, k) => face(c, k, c => near(c, 'MING', 990, 440, 1.95, ming({ turn: -.2, look: [-.4, 0], smile: to(t, .9, [q('อีกตั้งสองปี').t1 - .1, .5, .6]), tilt: .04, lean: -.03, L: [-60, 160], R: [60, 160] })))],
      [n(11), 0, (c, t, k) => cam(c, k, [960, 540, 1], [985, 540, 1.05], c => {      // หน้ากระเป๋า
        c.fillStyle = '#b08758'; c.fillRect(-200, -200, W + 400, H + 400); set(c, 'deck', c => { wood(c, 0, 0, W, H, '#b88f64', { seed: 131, knots: 2 }); for (let i = 1; i < 6; i++) { c.fillStyle = 'rgba(46,22,14,.42)'; c.fillRect(0, i * 196 - 30, W, 6); } }); const h = ease(prog(t, n(11) + .2, .8)); notebook(c, t, 1, [{ name: 'suitcase', marks: 52 }], 760, 540, 1.38, { act: 0 }, -.02); at(c, lerp(1500, 1300, h), lerp(1200, 640, h), c => K.flat(c, 'PRAE', { point: 1, sleeve: '#f0e6cf' }), -.72, 1.45); P.beam(c, [[1500, -40], [1900, -40], [1500, 1120], [1000, 1120]], '#ffe7b4', .4, 40);
      })],
      [n(12), 0, (c, t, k) => cam(c, k, [960, 540, 1], [960, 516, 1.08], c => { pier(c, t, 'day', 7); near(c, 'MING', 960, 440, 1.95, ming({ ...READ, nod: to(t, .7, [up, .0, .9]), look: [to(t, 0, [up, -.25, .7]), to(t, 1, [up, 0, .7])], raise: to(t, .1, [up + .5, .5, .8]), worry: to(t, 0, [up + .6, .45, .9]), smile: to(t, .1, [up + .8, .5, 1]) })); })],
      [n(14), 0, (c, t, k) => face(c, k, c => near(c, 'PRAE', 930, 470, 2.05, prae({ turn: .18, look: [.4, 0], smile: to(t, .75, [q.line(14).t1, .3, .5]), raise: .35, tired: .5 })))],
      [n(15), .4, (c, t, k) => cam(c, k, [960, 540, 1], [930, 545, 1.05], c => { pier(c, t); stroll(c, K.prae, 1560, 1004, 1.22, -118, t - n(15), { nod: to(t, .1, [q('ก็ได้ปลาช่อน').t0, .55, .5]), look: [-.5, to(t, .1, [q('ก็ได้ปลาช่อน').t0, 1, .4], [q('ก็ได้ปลาช่อน').t1, .1, .5])], smile: 0, L: [-128, 104], armL: { pose: 'hold', dir: 3.0 }, hold: { l: K.hold.fish } }); })],
    ]); L.slats(c, t, .14, { slope: .2, gap: 380, th: 230 }); glow(c, 1700, 0, 1300, '#fff2c8', .20); end(c);
  }

  // ================= 10 ร่มหกขา =================
  const alley = (c, blur = 0) => set(c, 'alley', L.alley, { s: 1.25, blur });
  /** ร้านหมูปิ้งของน้าอร */
  const stall = (c, t, o = {}) => { const w = Math.sin(t * 7), f = o.fan ?? 1; at(c, 1180, 452, c => G.umbrella(c, 470, 1, '#b5523a')); at(c, 1180, 1006, c => K.on(c, { t, L: [-86, 170], R: [104 - 8 * w * f, 96 + 14 * w * f], armL: { pose: 'hold', dir: 1.4 }, armR: { pose: 'hold', dir: -.9 + .25 * w * f }, hold: { r: K.hold.fan }, ...o }), 0, 1.15); at(c, 1180, 912, c => G.grill(c, t, 8), 0, 1.1); G.smoke(c, t, 1080, 780, { a: .22, drift: -90 }); };
  /** น้าอรกับลูกสองคนใต้ร่ม · low 1 = ร่มบังตัว เห็นแค่ขา · fold 0-1 หุบร่ม · carry อุ้มคนเล็ก */
  function family(c, t, o) {
    const f = o.fold ?? 0, on = { t, worry: .8, smile: -.05, noShadow: 1, look: [0, .05], tired: .3 }, bob = o.step ?? 0, B = i => -7 * Math.abs(Math.sin(bob * 4.2 + i)); c.save(); shade(c, [[-150, -8], [150, -8], [160, 14], [-160, 14]], .4, 10);
    at(c, -112, 6 + B(1.2), c => K.kid(c, { t: t + 3, wear: K.wear.boy, noShadow: 1, look: [.3, -.1], worry: .5, smile: -.1, turn: .2, L: [-46, 118], R: [56, 84], armR: { pose: 'hold', dir: -.6 } })); if (!o.carry) at(c, 112, 8 + B(2), c => K.kid(c, { t: t + 5, wear: K.wear.girl, noShadow: 1, look: [-.3, -.1], worry: .5, smile: -.1, turn: -.2 }), 0, .88);
    at(c, 0, B(0), c => K.on(c, { ...on, ...(o.carry ? { L: [66, 176], R: [-22, 132], armL: { pose: 'hold', dir: -.5 }, armR: { pose: 'hold', dir: 3.3 }, tilt: .05, carry: c => at(c, 44, -112, c => K.kid(c, { t: t + 5, wear: K.wear.girl, noShadow: 1, eyes: .25, worry: .7, smile: -.3, tilt: -.42, turn: -.3, L: [-44, 60], R: [30, 90] }), 0, .86) } : { R: [30, 60], armR: { pose: 'hold', dir: -1.4 } }), ...o.on }));
    const a = ease(clamp(f / .6)), b = ease(clamp((f - .6) / .4)), al = c.globalAlpha; if (b < .3) { c.globalAlpha = al * (1 - b / .3); at(c, lerp(0, 120, a), lerp(-250, -330, a), c => { c.scale(lerp(1, .16, a), lerp(2.15, 1.5, a)); G.umbrella(c, 300, 1, '#4f6f8c'); }, (o.sway ?? 0) * (1 - a)); } if (b > 0) { c.globalAlpha = al * Math.min(1, b / .15); at(c, lerp(120, 150, b), lerp(-330, -40, b), c => G.umbrella(c, 230, 0, '#4f6f8c'), .06 * b, lerp(1.5, 1, b), lerp(1.14, 1, b)); } c.restore();
  }
  function umbrella(c, t, s, T) {
    const q = cue(s, T), n = i => q.line(i).t0 - .2, rain = q.cue('บรรยากาศ', 'ฝน'), back = q.cue('บรรยากาศ', 'ตลาดเช้า', 1), walk = q('ร่มคันเดียว').t0 - .25, hard = q('วันนั้นตกหนัก').t0 - .2, fold = q('น้าเลยหุบร่ม').t0 - .1, come = q('แล้วก็เดินเข้าไป').t0 - .2, OLD60 = { wear: K.wear.im60 };
    const on = o => talk(T, 'น้าอร', t, { smile: .6, ...o }), prae = o => talk(T, 'แพร', t, { smile: .15, ...o });
    const face = (c, k, f) => cam(c, k, [960, 540, 1], [960, 530, 1.03], c => { alley(c, 7); f(c); }), onFace = (c, k, o) => face(c, k, c => { near(c, 'ON', 960, 470, 1.95, on({ turn: -.2, look: [-.4, 0], ...o })); G.smoke(c, t, 700, 1180, { a: .24, drift: 120, up: 700, r: 60, n: 11 }); });
    /** จากในร้าน มองออกไปเห็นร่มกลางฝน ยายหันหลังให้เรา */
    const rainy = (heavy, o = {}) => (c, t, k) => { cam(c, k, [960, 540, 1], [965, 520, o.z ?? 1.06], c => {
      const no = q('ไม่เป็นไรค่ะ').t0, u = hump(t, no, .3, 1.3, .6), f = o.day8 ? prog(t, fold, 1.6) : 0, w = o.day8 ? ease(prog(t, come, 3.4)) : 0, lit = ease(prog(t, come, 1.4)), sway = .018 * Math.sin(t * 1.3) + .05 * u * Math.sin((t - no) * 6.5) + (heavy > 1.4 ? .022 * noise(t * 2.3, 4) * (1 - f) : 0), fam = c => at(c, lerp(960, 930, w), lerp(806, 1010, w), c => family(c, t, { sway, fold: f, carry: o.day8, step: w * 3.4 * (1 - w), on: { look: [-.3 * w, .1], mouth: undefined } }), 0, lerp(.80, 1.16, w));
      L.inside(c, t, 'rain', 1, c => { c.save(); c.globalAlpha = .42; c.fillStyle = '#6d7d88'; c.fillRect(440, 150, 1040, 660); c.restore(); L.rain(c, t, 440, 150, 1040, 660, heavy * .7, 3); if (lit < 1) fam(c); L.rain(c, t, 440, 150, 1040, 660, heavy, 2); L.ripple(c, t, 560, 700, 800, 106, 30, '#e9f1f2', .55); }); c.fillStyle = 'rgba(26,28,52,.34)'; c.fillRect(-60, -60, W + 120, H + 120); soft(c, lit, fam);      // เดินพ้นม่านฝนเข้ามา ค่อยๆ สว่าง
      const call = hump(t, q('ยายเรียก').t0, .5, .9, .7) * (o.day8 ? 0 : 1), open = o.day8 ? ease(prog(t, come + .6, 1.2)) : 0, wag = call * 14 * Math.sin(t * 7); at(c, 392, 1420, c => K.back.im(c, { t, ...OLD60, tilt: .04, lean: .02, L: [lerp(-80, -96, open), lerp(186, 120, open)], R: [lerp(80, 150, Math.max(call, open)), lerp(186, 34, call) - 70 * open + wag], armR: { dir: lerp(1.6, -.8, Math.max(call, open)) } }), 0, 1.62);
    }); lamp(c, 520, 330, 1500, '#20264a', .46, '#ffc673', .30); };
    const pair = (c, k, a = {}, b = {}) => cam(c, k, [960, 560, 1.04], [975, 556, 1.09], c => { alley(c); stall(c, t, on({ turn: -.45, look: [-.7, 0], ...b })); at(c, 560, 1010, c => K.prae(c, prae({ turn: .5, look: [.7, 0], noShadow: 0, ...a })), 0, 1.10); });
    shots(c, t, s, [
      [s.t0, 0, (c, t, k) => cam(c, k, [960, 540, 1], [1012, 540, 1.06], c => { alley(c); stall(c, t, { smile: .5, nod: .3, look: [0, .7] }); stroll(c, K.prae, -40, 1012, 1.10, 122, t - s.t0, { ...HUG, look: [.9, 0], smile: .1 }); })],
      [n(1), 0, (c, t, k) => onFace(c, k, { nod: to(t, .7, [n(1) + .5, -.05, .4]), look: [to(t, 0, [n(1) + .6, -.4, .4]), to(t, 1, [n(1) + .5, 0, .4])], smile: to(t, .3, [n(1) + .5, .9, .4], [q('น้ากับลูก').t0, .7, .5]), raise: .7, L: [-94, 188], R: [94, 188], armL: { pose: 'hold', dir: -1.2, bend: 1 }, armR: { pose: 'hold', dir: 4.3, bend: -1 }, carry: c => at(c, 0, -300, c => G.standing(c, 1, 114, 150)) })],
      [walk, 0, (c, t, k) => cam(c, k, [960, 540, 1], [960, 516, 1.05], c => { alley(c, 9); at(c, 670, 640, c => G.openbook(c, t, 5, PAGES, { act: ease(prog(t, walk + .2, .5)) }), 0, 1.34); })],
      [rain - .1, .9, rainy(1)],
      [n(3), .4, (c, t, k) => { cam(c, k, [960, 540, 1], [960, 528, 1.05], c => { shop(c, 8); c.fillStyle = 'rgba(28,30,58,.46)'; c.fillRect(-60, -60, W + 120, H + 120); near(c, 'IM', 960, 500, 2.15, { t, ...OLD60, turn: .18, look: [.35, -.1], worry: .75, smile: -.05, raise: .1 }); }); glow(c, 1500, 380, 900, '#b9cbe0', .26); L.rain(c, t, 0, 0, W, H, .25, 9); }],
      [n(4), 0, (c, t, k) => face(c, k, c => near(c, 'PRAE', 940, 470, 1.95, prae({ turn: .2, look: [.45, 0], raise: .6, smile: .5, ...NOTE() })))],
      [n(5), 0, (c, t, k) => onFace(c, k, { smile: to(t, .5, [n(5) + .8, .1, .7]), nod: .05, look: [to(t, -.4, [n(5) + .8, .5, .6]), to(t, 0, [n(5) + .8, .3, .6])] })],
      [hard, .6, rainy(2.2, { day8: 1, z: 1.05 })],
      [n(7), .8, (c, t, k) => { cam(c, k, [960, 540, 1.04], [960, 530, 1.12], c => {      // ชั้นบน ไฟอุ่น
        L.upstairs(c, c => { at(c, 850, 1130, c => K.on(c, { t, turn: .3, look: [.4, .6], nod: .3, smile: .55, eyes: .8, L: [20, 140], R: [120, 130], armR: { dir: .3 } }), 0, 1.02); at(c, 1090, 960, c => K.kid(c, { t: t + 2, wear: K.wear.boy, turn: -.3, look: [-.4, 0], smile: .5 }), 0, .98); at(c, 1010, 930, c => K.kid(c, { t: t + 4, wear: K.wear.girl, eyes: 0, smile: .3, tilt: -.32, turn: -.3 }), 0, .80); }); L.rain(c, t, 0, 0, W, H, 1.1, 6);
      }); glow(c, 960, 520, 760, '#ffc673', .26); }],
      [back + .1, .6, (c, t, k) => pair(c, k, NOTE(), { smile: .55 })],
      [n(9), 0, (c, t, k) => onFace(c, k, { smile: to(t, .5, [q('ยายแกไม่ได้ขีดเงิน').t0, .75, .5]), tilt: .05, raise: .4, look: [to(t, .3, [q('ยายแกไม่ได้ขีดเงิน').t0, -.4, .4]), to(t, .6, [q('ยายแกไม่ได้ขีดเงิน').t0, 0, .4])], turn: to(t, .1, [q('ยายแกไม่ได้ขีดเงิน').t0, -.2, .5]) })],
      [n(10), .3, (c, t, k) => cam(c, k, [900, 400, 1.42], [930, 405, 1.48], c => { desk(c); const a = q('ไม่ทราบจำนวน').t0; ledger(c, t, { x: 880, y: 545, row: i => ({ ok: 1, baht: i === 0 ? 1 : i === 1 ? prog(t, a - .1, 1.2) : 0 }), over: c => { at(c, 230, -398, c => G.draw(c, 'sun', 0, { seed: 4, pen: { color: RED, w: 7, pass: 1 } }), 0, .42); write(c, '= จ่ายแล้ว', 290, -398, 48, 1, { color: RED, align: 'left' }); hand(c, t, [[a - .1, 1.2, tip(c, 'ไม่ทราบจำนวน', 100, -84, 50)]], PEN); } }); })],
      [n(11), 0, (c, t, k) => onFace(c, k, { smile: .6, raise: .3, turn: -.1, look: [-.2, 0] })],
      [n(12), .4, (c, t, k) => cam(c, k, [960, 540, 1], [930, 545, 1.05], c => { alley(c); stroll(c, K.prae, 1420, 1012, 1.18, -116, t - n(12), { nod: .1, look: [-.6, .1], smile: .05, L: [-112, 150], R: [104, 150], armL: { pose: 'hold', dir: 2.0 }, armR: { pose: 'hold', dir: 1.2 }, hold: { l: K.hold.fish, r: c => at(c, 2, 74, c => { for (const a of [-.24, -.08, .08, .24]) at(c, 0, 0, c => G.skewer(c, 3 + a * 10), Math.PI / 2 + a, .62); G.bag(c, 78, 118); }) } }); })],
    ], (c, t, a) => { if (![rain - .1, n(3), hard, n(7)].includes(a)) { L.slats(c, t, .24, { slope: .2, gap: 340, th: 200 }); glow(c, 200, 0, 1200, '#ffd58c', .20); } }); end(c);
  }

  // ================= 11 ทั่วตลาด =================
  const school = (c, blur = 0) => set(c, 'school', L.school, { s: 1.25, blur }), temple = (c, blur = 0) => set(c, 'temple', L.temple, { s: 1.25, blur });
  /** ใส่ตารางครบทุกแถวเท่าที่รู้ */
  const filled = (c, t, o) => ledger(c, t, { row: i => ({ ok: 1, baht: i < 4 ? 1 : 0 }), ...o, over: c => { at(c, 230, -398, c => G.draw(c, 'sun', 0, { seed: 4, pen: { color: RED, w: 7, pass: 1 } }), 0, .42); write(c, '= จ่ายแล้ว', 290, -398, 48, 1, { color: RED, align: 'left' }); o.over?.(c); } });
  function round(c, t, s, T) {
    const q = cue(s, T), n = i => q.line(i).t0 - .2, roost = q('ไก่เป่านกหวีด').t0 - .3, wh = q.cue('เสียง', 'นกหวีด'), all = q('แต่ทุกคนจำได้หมด').t0 - .1, eyes = q('ทุกคนก็มองหน้าแพร').t0 - .1, jack = q('แล้วก็ขนุน').t0 - .5;
    const coach = o => talk(T, 'ครูพละ', t, { smile: .3, ...o }), cook = o => talk(T, 'โต้ง', t, { smile: .6, ...o }), on = o => talk(T, 'น้าอร', t, { smile: .6, ...o }), puff = hump(t, wh - .12, .1, .42, .2);
    const ask = (bg, who, o) => (c, t, k) => cam(c, k, [960, 540, 1.02], [960, 536, 1.04], c => { bg(c, 7); near(c, who, 960, 490, 2.05, o()); });
    /** สี่คนยืนเรียงหน้ากระดาน */
    const crowd = (c, f) => [['MING', 330, 'up3', null], ['COACH', 750, 'up5', null], ['ON', 1180, 'up2', 'up5'], ['COOK', 1600, 'up2', null]].forEach(([w, x, r, l], i) => near(c, w, x, 400, 1.36, f(i, r, l)));
    shots(c, t, s, [
      [s.t0, 0, (c, t, k) => cam(c, k, [880, 556, 1.12], [930, 558, 1.17], c => { L.market(c, t); const u = t - s.t0; stroll(c, folk(4), 900, 744, .235, 12, u); stroll(c, folk(11), 1000, 744, .235, -11, u); stroll(c, K.prae, 420, 746, .245, 34, u, { ...HUG, look: [.8, 0] }); })],
      [roost, 0, (c, t, k) => compare(c, t, k, 'rooster', c => school(c, 6), c => near(c, 'COACH', 1400, 480, 1.95, { t, smile: 0, raise: .2, turn: -.45, look: [-.8, 0], lean: -.03 }))],
      [n(1), 0, (c, t, k) => cam(c, k, [960, 540, 1], [960, 528, 1.05], c => {      // ไม่เห็นจะเหมือนเลย แล้วก็เป่านกหวีด
        school(c, 3); for (let i = 0; i < 4; i++) at(c, 250 + i * 150 + (i > 1 ? 720 : 0), 760, c => K.kid(c, { t: t + i, wear: i % 2 ? K.wear.boy : undefined, smile: .4, look: [i > 1 ? -.6 : .6, 0] }), 0, .62); const w = ease(prog(t, wh - .75, .5)); near(c, 'COACH', 960, 410, 1.72, coach({ turn: to(t, .05, [wh - .8, -.55, .5]), look: [to(t, 0, [q('ไม่เห็นจะ').t0 - .1, -.2, .3], [wh - .8, -.8, .4]), to(t, .9, [q('ไม่เห็นจะ').t0 - .1, 0, .3])], nod: to(t, .5, [q('ไม่เห็นจะ').t0 - .1, 0, .4]), raise: to(t, .1, [q('โอ้โห').t0, .8, .2], [q('ไม่เห็นจะ').t0, .1, .5]), smile: to(t, .3, [q('ไม่เห็นจะ').t0, -.15, .4]), lean: -.05 * puff, mouth: undefined, ...(w > .02 ? { mouth: [8, 5, 0] } : {}), L: [lerp(-92, -96, w), lerp(150, 196, w)], R: [lerp(92, 6, w), lerp(150, -18, w)], armL: { pose: 'hold', dir: lerp(-1.2, 1.4, w), bend: 1 }, armR: { pose: 'hold', dir: lerp(4.3, 3.5, w) }, front: w > .5 ? 'r' : '', hold: w > .5 ? { r: K.hold.whistle } : undefined, carry: c => at(c, lerp(0, -112, w), lerp(-370, -318, w), c => w > .6 ? G.book(c) : G.standing(c, 1 - w, 112, 150), lerp(0, .2, w), w > .6 ? .26 : 1) }));
      })],
      [n(2), .4, (c, t, k) => cam(c, k, [960, 540, 1], [990, 545, 1.06], c => {      // ข้าวไข่เจียวหน้าวัด
        temple(c); const fl = (t - n(2)) % 2.6, h = fl < .8 ? Math.sin(fl / .8 * Math.PI) : 0; at(c, 1010, 1040, c => K.cook(c, cook({ nod: .45 - .5 * h, look: [.2, .8 - 1.2 * h], L: [-70, 150], R: [92, 146 - 20 * h], armL: { dir: 1 }, armR: { pose: 'hold', dir: .1 } })), 0, 1.24); set(c, 'cookstall', c => { wood(c, 560, 800, 960, 40, '#a87047', { seed: 21 }); L.planks(c, 590, 840, 900, 260, '#7fa08f', 7, 22); shade(c, [[590, 838], [1490, 838], [1490, 870], [590, 870]], .5, 10); at(c, 760, 800, c => G.foodbox(c), 0, .9); at(c, 760, 762, c => G.foodbox(c), 0, .9); L.eggtray(c, 1370, 800); });
        at(c, 1140, 790, c => G.pan(c, t, h > 0)); if (h > 0) at(c, 1140, 742 - 170 * h, G.omelet, .16 * Math.sin(fl / .8 * TAU), 1, Math.max(.16, Math.abs(Math.cos(fl / .8 * Math.PI)))); G.smoke(c, t, 1140, 740, { a: .16 }); at(c, 330, 1010, c => K.prae(c, { t, ...HUG, turn: .5, look: [.7, 0], smile: .2, noShadow: 0 }), 0, 1.08);
      })],
      [n(3), 0, (c, t, k) => cam(c, k, [960, 540, 1], [960, 530, 1.03], c => { temple(c, 7); const r = ease(prog(t, q('สองขีด').t0 - .3, .4)); near(c, 'COOK', 960, 480, 1.95, cook({ smile: .75, R: [lerp(80, 104, r), lerp(170, 0, r)], armR: { pose: r > .4 ? 'up2' : 'rest', dir: lerp(.6, -1.5, r) }, turn: -.1, look: [-.2, 0] })); })],
      [n(4), .3, (c, t, k) => cam(c, k, [960, 540, 1], [960, 532, 1.05], c => {      // จำเงินไม่ได้ แต่จำขีดได้
        alley(c, 6); crowd(c, (i, r, l) => { const a = all + .12 * i, u = ease(prog(t, a, .5)), no = (1 - u) * hump(t, n(4) + 1.2 + .2 * i, .4, 2.2, .5), up = (p, x) => ({ pos: [lerp(x * 84, x * 104, u), lerp(230, 2, u)], arm: { pose: u > .4 ? p : 'rest', dir: lerp(1.57, x < 0 ? -1.64 : -1.5, u) } }), R = up(r, 1), Lh = l ? up(l, -1) : null; return { t: t + i * 2, smile: lerp(.05, .75, u), raise: .3 + .3 * u, look: [no * .5 * Math.sin(t * 1.1 + i), lerp(-.7, 0, u) * (no > .1 || u > 0 ? 1 : 0)], turn: .34 * no * Math.sin(t * 3 + i * 1.3), R: R.pos, armR: R.arm, ...(Lh ? { L: Lh.pos, armL: Lh.arm } : {}) }; });
      })],
      [n(5), 0, (c, t, k) => cam(c, k, [960, 540, 1], [960, 528, 1.05], c => {      // ถามเรื่องกระเป๋า ทุกคนมองหน้าแพร
        alley(c, 6); crowd(c, i => { const u = ease(prog(t, eyes + .16 * i, .6)), d = (960 - [330, 750, 1180, 1600][i]) / 640; return { t: t + i * 2, turn: d * .5, look: [d * lerp(.7, .3, u), lerp(1, .05, u)], nod: lerp(.55, -.02, u), smile: lerp(.3, .35, u), worry: .55 * u, raise: .3 * u }; }); at(c, 960, 1700, c => K.back.prae(c, { t, tilt: .02 * Math.sin(t * .8) }), 0, 1.85);
      })],
      [n(6), 0, ask(school, 'COACH', () => coach({ smile: .4, worry: .3, turn: -.05 }))],
      [n(7), 0, ask(temple, 'COOK', () => cook({ smile: .5, worry: .3, turn: .05 }))],
      [n(8), 0, ask(alley, 'ON', () => on({ smile: .6, worry: .2, turn: -.05 }))],
      [n(9), .4, (c, t, k) => { const z = ease(prog(t, q('ได้ปลาช่อน').t0 - .9, 1.7)); cam(c, z, [950, 360, 1.62], [960, 540, 1.0], c => {      // เก็บหนี้สองวัน ได้ของเต็มมือ
        alley(c); const j = ease(prog(t, jack, 1.3)), down = 7 * j, gx = lerp(2260, 1560, ease(prog(t, jack - 1.5, 1.4))); at(c, 940, 1040, c => { K.prae(c, { t, smile: -.1, look: [to(t, 0, [jack - .2, .8, .4], [jack + 1.5, 0, .5]), to(t, 0, [jack - .2, .3, .4], [jack + 1.5, 0, .5])], raise: to(t, 0, [jack + .2, .5, .5]), tired: .3, eyes: 1, L: [-66, 172 + down], R: [66, 172 + down], armL: { pose: 'hold', dir: .4, bend: 1 }, armR: { pose: 'hold', dir: 2.7, bend: -1 }, noShadow: 0, hold: { l: K.hold.fish, r: c => at(c, 2, 74, c => { for (const a of [-.24, -.08, .08, .24]) at(c, 0, 0, c => G.skewer(c, 3 + a * 10), Math.PI / 2 + a, .62); G.bag(c, 78, 118); }) }, carry: c => { at(c, 0, -342 + down, c => G.foodbox(c), 0, .84); at(c, 0, -376 + down, c => G.foodbox(c), .02, .84); } }); at(c, lerp((gx - 1212) / 1.16, 0, j), lerp(-330, -356, j) - 70 * Math.sin(Math.PI * j) + down, c => G.jackfruit(c), lerp(.1, 0, j), 1.0); }, 0, 1.16);
        const g = lerp(0, 1, ease(prog(t, jack + 1.2, 1.0))); at(c, gx, 1040, c => K.folk(c, 7, { t, smile: .8, turn: -.45, look: [-.7, 0], nod: .1, L: [lerp(-190 + 40 * (1 - j), -70, g), lerp(110, 190, g)], R: [lerp(-150 + 40 * (1 - j), 70, g), lerp(150, 190, g)], armL: { dir: lerp(3.1, 1.6, g) }, armR: { dir: lerp(3.0, 1.6, g) }, noShadow: 0 }), 0, 1.12);
      }); }],
      [n(10), .4, (c, t, k) => cam(c, k, [960, 540, 1], [990, 545, 1.05], c => {      // ในบัญชีไม่มีช่องให้ลงขนุน
        desk(c); filled(c, t, { x: 800, y: 540, z: 1.0 }); at(c, 1290, 820, c => G.jackfruit(c), 1.18, 2.35); const w = [[0, 0], [150, 30], [300, 20]], u = (t - n(10)) / 1.1, i = Math.min(1, Math.floor(u)), f = ease(clamp(u - i)); at(c, 420 + lerp(w[i][0], w[i + 1][0], f), 850 + 14 * Math.sin(t * 1.6) + lerp(w[i][1], w[i + 1][1], f), PEN, 0, .95);
      })],
    ]); L.slats(c, t, .24, { slope: .2, gap: 340, th: 200 }); glow(c, 200, 0, 1200, '#ffd58c', .18); end(c);
  }

  // ================= 12 ร้านตัดผม =================
  const SHORT = { wear: K.wear.short };
  /** ผ้าคลุมตัดผม แขนอยู่ข้างใต้ */
  const CAPE = { noArms: 1, carry: (c, A) => { const U = ([x, y, k]) => [...A.up([x, y]), k]; shape(c, curve([[-26, -182, 1], [-62, -160], [-98, -86], [-122, 40], [-130, 150, 1], [130, 150, 1], [122, 40], [98, -86], [62, -160], [26, -182, 1], [0, -166]].map(U)), '#dfe6dc', { tex: .5, dir: 1.3, edge: .26, seed: 14, sun: [-1, -.6, .2] }); for (const q of [[[-50, -140], [-74, -40], [-84, 120]], [[48, -138], [70, -40], [82, 120]], [[-12, -150], [-20, -20], [-16, 130]]]) pencil(c, curve(q.map(U), false), { color: '#8fa39a', w: 3, a: .42, pass: 1, taper: 1 }); shape(c, K.tube([[-30, -184], [0, -170], [30, -184]].map(p => A.up(p)), [9, 10, 9]), '#f7f4ea', { tex: .3, edge: .26, seed: 15 }); } };
  const wife = c => K.person(c, { ...K.who.IM, seed: 41, skin: '#e0ae86', hair: '#b7aea2', browC: '#8d8478', age: .8, top: '#b98a9a', print: 'flower', kind: 'tee', sleeve: .32, cuff: 1.6, front: K.HAIRS.perm, back: K.HAIRS.permBack, extra: null, upper: K.plain }, { bust: 1, noShadow: 1, smile: .75, tilt: .04, t: 0 });
  const memorial = c => { at(c, 300, 720, c => G.photo(c, c => { L.fill(c, -76, -110, 152, 216, [[0, '#c9d2c0'], [1, '#e6dcbe']]); at(c, 0, 282, wife, 0, .62); }), -.03, .8); at(c, 306, 834, c => G.garland(c)); };
  /** ผนังร้านตัดผม มีกระจก · f(c) วาดคนในกระจก */
  function parlor(c, t, f) {
    set(c, 'barber', c => { L.barber(c); const B = (x, w, h, col, cap, label) => { G.put(c, x - w / 2, 838 - h, w, h, col, 7, { tex: .4, sun: [-1, -.3, .3], shadow: [6, 9, 10, .34] }); G.put(c, x - w * .2, 838 - h - 26, w * .4, 28, cap, 3); if (label) { G.put(c, x - w / 2 + 5, 838 - h * .66, w - 10, h * .36, '#f3ead0', 2); } }; B(1530, 56, 130, '#7fa58c', '#d8c48a', 1); B(1604, 50, 104, '#b5673f', '#efe3c0', 1); B(1674, 74, 74, '#e9dfc4', '#a8432f', 1); at(c, 1770, 838, c => G.glass(c, 104)); for (const [x, a, col] of [[1758, -.12, '#3d5a68'], [1780, .10, '#7a4a35']]) at(c, x, 800, c => G.put(c, -8, -100, 16, 120, col, 3), a); }, { s: 1.25 }); memorial(c);
    c.save(); c.beginPath(); c.rect(560, 96, 860, 640); c.clip(); set(c, 'reflect', c => L.reflected(c), { s: 1.25 }); f(c); c.globalCompositeOperation = 'screen'; c.globalAlpha = .10; c.fillStyle = '#ffffff'; for (const [x, w] of [[640, 120], [800, 46], [1230, 90]]) { c.beginPath(); c.moveTo(x, 80); c.lineTo(x + w, 80); c.lineTo(x + w - 260, 760); c.lineTo(x - 260, 760); c.fill(); } c.restore();
  }
  function barber(c, t, s, T) {
    const q = cue(s, T), n = i => q.line(i).t0 - .2, snip1 = q.cue('เสียง', 'กรรไกร'), snip2 = q.cue('เสียง', 'กรรไกร', 1), stop = q.line(3).t0 - .1, next = q('แล้ววันรุ่งขึ้น').t0 - .25, why = q('ทำไมยายถึงวาด').t0 - .2, hold = q.line(8).t1 + .4, wet = q('แค่ไม่มีใครพูด').t0;
    const saman = o => talk(T, 'ลุงสมาน', t, { smile: .15, ...o }), prae = o => talk(T, 'แพร', t, { smile: .05, ...o });
    /** แพรนั่งให้ตัดผม ลุงยืนข้างหลัง (ภาพในกระจก) */
    const pair = (c, cut, a = {}, b = {}) => parlor(c, t, c => {
      const w = cut ? Math.sin(t * 15) : 0, g = Math.sin(t * .9), S = saman({ turn: -.35, nod: .5, look: [-.5, .9], L: [-112 + 3 * g, 66 + 6 * g], R: [-84 + 5 * w, 132 + 4 * w], armL: { pose: 'hold', dir: 3.1, bend: -1 }, armR: { pose: 'hold', dir: 2.9 + .12 * w }, hold: { r: K.hold.shears, l: c => at(c, -14, 0, c => G.put(c, -8, -92, 16, 112, '#3d3a3a', 3), -.12) }, ...b }); near(c, 'SAMAN', 1130, 246, 1.24, { ...S, noArms: 1 }); near(c, 'PRAE', 890, 440, 1.45, prae({ ...CAPE, turn: .04, ...a })); near(c, 'SAMAN', 1130, 246, 1.24, { ...S, only: 'arms' });
      if (cut) for (let i = 0; i < 7; i++) { const p = (t * .8 + i / 7) % 1, x = 975 + 26 * P.hash(i * 3.1) + 22 * Math.sin(p * 5 + i), y = 560 + p * 210; at(c, x, y, c => pencil(c, curve([[-9, 0], [0, 4], [10, -1]], false), { color: '#3b2824', w: 3.4, a: .8 * (1 - p), pass: 1 }), i + p * 3); }
    });
    const uncle = (c, k, o) => cam(c, k, [960, 540, 1], [960, 530, 1.03], c => { set(c, 'barber-bare', c => L.barber(c, 1), { s: 1.25, blur: 6 }); near(c, 'SAMAN', 960, 500, 2.25, saman(o)); });
    shots(c, t, s, [
      [s.t0, 0, (c, t, k) => cam(c, k, [960, 540, 1], [985, 540, 1.05], c => {      // หน้ากรรไกร วางข้างกรรไกรจริง
        desk(c, '#b08c62', 17); notebook(c, t, 1, [{ name: 'scissors', marks: 1, sun: 1, s: .95 }], 760, 545, 1.34, { act: 0 }, -.02); at(c, 1560, 640, c => K.hold.shears(c), .5, 5.2); at(c, 1450, 260, c => { G.put(c, -190, -26, 380, 26, '#3d5a68', 6, { shadow: [6, 9, 10, .4] }); for (let i = 0; i < 34; i++) { c.fillStyle = '#3d5a68'; c.fillRect(-184 + i * 11, 0, 6, 46); } }, -.12, 1);
      })],
      [n(1), 0, (c, t, k) => cam(c, k, [975, 440, 1.52], [955, 436, 1.60], c => { const fr = ease(prog(t, stop, .4)), cut = t > snip1 && t < stop; pair(c, cut, { look: [to(t, 0, [n(2), .5, .4]), to(t, 0, [n(2), -.35, .4])], raise: to(t, 0, [n(2), .4, .4]) }, { nod: to(t, .5, [stop + .3, .25, .8]), look: [to(t, -.5, [stop + .4, -.1, 1]), to(t, .9, [stop + .4, .5, 1])], smile: to(t, .4, [stop, -.15, 1]), worry: .5 * fr }); })],
      [n(4), 0, (c, t, k) => uncle(c, k, { turn: to(t, -.1, [n(4) + .1, -.4, 1]), look: [to(t, 0, [n(4), -.9, .8]), .15], worry: .55, smile: to(t, 0, [q.line(4).t1, .3, .8]), nod: .1, L: [-70, 190], R: [64, 150], armR: { pose: 'hold', dir: 2.6 }, hold: { r: K.hold.shears } })],
      [n(5), .3, (c, t, k) => cam(c, k, [492, 676, 2.0], [462, 694, 2.12], c => parlor(c, t, () => {}))],
      [next, .8, (c, t, k) => { cam(c, k, [960, 540, 1.0], [960, 545, 1.03], c => {      // ร้องไห้อยู่ร้านยาย กล้องไกล ไม่มีใครพูดอะไร
        front(c, t, { im: 0 }); const sob = 2.4 * Math.max(0, Math.sin(t * 5.2)) * (.6 + .4 * Math.sin(t * .9)); for (const x of [800, 1068]) at(c, x, 1000, c => G.crate(c, 150, 120)); at(c, 800, 1000 + sob, c => K.saman(c, { t, sit: 140, wear: { top: '#3b3b42' }, nod: .95, eyes: .1, worry: 1, smile: -.6, turn: .12, lean: .10, tilt: .06, R: [2, -30], front: 'r', armR: { pose: 'hold', dir: 3.5 }, L: [-40, 176], armL: { dir: .6 } }), 0, .86); at(c, 1068, 1000, c => K.im(c, { t, sit: 140, wear: K.wear.im60, turn: -.45, look: [-.5, .2], worry: .5, smile: .05, L: [-34, 168], R: [34, 168], armL: { dir: .5 }, armR: { dir: 2.6 } }), 0, .92);
      }); wash(c, '#6b6f98', .40); glow(c, 960, 480, 700, '#ffc572', .22); past(c, .5); }],
      [snip2 - .1, .6, (c, t, k) => cam(c, k, [975, 440, 1.52], [955, 436, 1.58], c => pair(c, t > snip2 && t < snip2 + 2.4, { ...SHORT, worry: .6, tilt: .05, look: [to(t, -.4, [snip2 + 1.6, .5, .9]), to(t, .6, [snip2 + 1.6, -.4, .9])] }, {}))],
      [why, .3, (c, t, k) => cam(c, k, [1000, 550, 1.42], [1015, 560, 1.50], c => { desk(c, '#b08c62', 17); notebook(c, t, 1, [{ name: 'scissors', marks: 1, sun: 1, s: .95 }], 760, 545, 1.34, { act: 0 }, -.02); })],
      [n(7), 0, (c, t, k) => cam(c, k, [905, 440, 1.95], [905, 438, 2.05], c => pair(c, 0, { ...SHORT, worry: .3, smile: to(t, .1, [q('ก็ง่ายไปแล้ว').t0, .45, .4]), look: [to(t, .4, [q('ก็ง่ายไปแล้ว').t0, -.2, .4]), 0] }))],
      [n(8), 0, (c, t, k) => uncle(c, k, { turn: -.18, look: [-.35, .75], nod: .35, smile: .3, L: [-26 + 7 * Math.sin(t * 3), 128 + 4 * Math.sin(t * 3)], R: [52, 134], armL: { pose: 'hold', dir: .4 }, armR: { pose: 'hold', dir: 2.4 }, hold: { r: K.hold.shears, l: c => shape(c, curve([[-26, -16], [4, -22], [30, -10], [34, 18], [18, 44], [2, 30], [-14, 46], [-30, 20]]), '#e9e2cc', { tex: .5, edge: .3, seed: 8 }) } })],
      [hold, 0, (c, t, k) => cam(c, ease(k), [925, 420, 1.80], [895, 432, 2.30], c => pair(c, 0, { ...SHORT, turn: .02, smile: to(t, .3, [hold + .1, -.05, .8]), raise: to(t, .3, [hold, 1, .5], [wet, .2, 1.6]), eyes: to(t, 1, [hold, 1.1, .4], [wet, .92, 1.5]), worry: to(t, 0, [hold + 1.4, .55, 1.6], [wet, .9, 1.5]), look: [to(t, -.1, [hold + 2.2, .1, 1.2]), to(t, 0, [hold + 2.2, .55, 1.4], [wet + 1.2, .1, 1.2])], tear: ease(prog(t, wet + .2, 3.4)) }, { smile: .2, look: [-.3, to(t, .9, [q.line(9).t0 - .2, .5, .4])], nod: to(t, .5, [q.line(9).t0 - .2, .2, .4]), L: [-66, 206], R: [4, 172], armL: { pose: 'rest', dir: 1.7 }, armR: { pose: 'hold', dir: 1.8 }, hold: { r: K.hold.shears } }))],
    ]); L.slats(c, t, .16, { slope: .2, gap: 360, th: 220 }); glow(c, 200, 0, 1200, '#fff0c4', .16); end(c);
  }

  // ================= 13 แว่นตา (วันเก่า มองจากอีกฝั่ง) =================
  function glasses(c, t, s, T) {
    const q = cue(s, T), n = i => q.line(i).t0 - .2, bottle = q('ขวดเรือ').t0 - .15, sign = q('ร้านที่ไม่มีป้าย').t0 - .15, never = q('ยายไม่ได้ลืมแว่น').t0, push = q('ยายไม่เคยลืมแว่น').t0;
    const thing = f => (c, t, k) => cam(c, k, [960, 540, 1], [960, 536, 1.04], c => { shop(c, 7); counter(c); f(c); });
    /** โต๊ะกลางคืน เห็นหน้ายาย หลานหันหลังให้เรา */
    const night = (z, x, y, o = {}) => (c, t, k) => { cam(c, k, [x, y, z], [x + (o.dx ?? 0), y - 4, z * 1.04], c => {
      shop(c, 4); c.fillStyle = 'rgba(30,20,34,.40)'; c.fillRect(-60, -60, W + 120, H + 120); const at0 = t * .34, back = ease(clamp((at0 % 1 - .84) / .16)), line = ease(clamp(at0 % 1 / .84)) - back, fx = lerp(-92, 74, line), row = lerp(Math.floor(at0) % 3, Math.floor(at0 + 1) % 3, back), late = noise(t * .5 - .5, 7), up = hump(t, push, .8, .9, .8), pose = { t, ...OLD, sit: 150, nod: lerp(.75, .1, up), look: [lerp(-.8 + 1.6 * line, .1, up), lerp(.95, .2, up)], smile: .32 + .34 * clamp(.5 + late * 1.4), raise: .15 + .25 * clamp(late), L: [-108, 196], R: [lerp(fx, 62, up), lerp(192 + row * 7, -106, up)], armL: { dir: .9 }, armR: { pose: up > .3 ? 'hold' : 'point', dir: lerp(2.6, -1.9, up) }, front: up > .3 ? 'r' : '' };
      at(c, 1060, 1022, c => K.im(c, { ...pose, noShadow: 1, noArms: 1 }), 0, 1.36); deep(c, 838, 960, '#9a6844'); at(c, 1030, 900, c => c.drawImage(P.layer('paper-flat', 700, 420, c => { c.translate(350, 210); G.newspaper(c, 600, 380); }), -350, -210), .02, 1.10, .28); at(c, 1060, 1022, c => K.im(c, { ...pose, noShadow: 1, only: 'arms' }), 0, 1.36);
      at(c, o.kx ?? 560, 1310, c => K.back.kid(c, { t, tilt: .03 * Math.sin(t * .8), lean: .02, L: [-50, 110], R: [50, 110] }), 0, 1.9); at(c, 900, 250, c => G.bulb(c, 320), .02 * Math.sin(t * .7)); lamp(c, W / 2 + (900 - x) * z, H / 2 + (330 - y) * z, 1180 * z, '#241c34', .78);
    }); };
    shots(c, t, s, [
      [s.t0, 0, thing(c => at(c, 960, 640, c => G.duckpack(c), -.02, 2.3))],
      [bottle, .4, thing(c => at(c, 960, 640, c => G.boatbottle(c), .01, 2.3))],
      [sign, .4, (c, t, k) => cam(c, k, [960, 476, 1.14], [960, 452, 1.20], c => front(c, t, { im: { ...OLD, smile: .6 } }))],
      [n(1), .6, night(1.12, 900, 580, { dx: 14 })],
      [never - .3, .3, night(1.52, 1040, 642, { kx: 380 })],
      [n(4), .6, (c, t, k) => { cam(c, k, [960, 540, 1], [960, 528, 1.05], c => {      // หลานอ่านเสียงดัง ยายมองหลาน ไม่ได้มองหนังสือพิมพ์
        inside(c, 'night', 0, 4); const beat = noise(t * 2.1, 5); near(c, 'IM', 1220, 400, 1.62, { t, ...OLD, sit: 150, noArms: 1, turn: -.55, look: [-.9, .35], smile: .78, raise: .3, nod: .15, tilt: -.05 }); near(c, 'KID', 740, 450, 1.72, { t, sit: 120, noArms: 1, smile: .5, raise: .45 + .3 * beat, nod: .32 + .12 * beat, look: [.55 * Math.sin(t * 1.3), .7], mouth: [16 + 4 * noise(t * 5, 3), Math.max(1, 9 + 9 * noise(t * 6.3, 5)), 1] }, K.kid); deep(c, 838, 960, '#9a6844'); at(c, 800, 900, c => c.drawImage(P.layer('paper-flat', 700, 420, c => { c.translate(350, 210); G.newspaper(c, 600, 380); }), -350, -210), -.02, 1.10, .28); near(c, 'KID', 740, 450, 1.72, { t, sit: 120, only: 'arms', L: [-70, 150], R: [lerp(-20, 74, (Math.sin(t * 1.3) + 1) / 2), 146], armR: { pose: 'point', dir: 2.4 }, armL: { dir: .8 } }, K.kid); near(c, 'IM', 1220, 400, 1.62, { t, ...OLD, sit: 150, only: 'arms', L: [-60, 186], R: [70, 190], armL: { dir: .6 }, armR: { dir: 2.4 } });
        at(c, 960, 210, c => G.bulb(c, 320), .02 * Math.sin(t * .7)); lamp(c, W / 2, 330, 1240, '#241c34', .70);
      }); }],
    ]); past(c, .66); end(c);
  }

  // ================= 14 ห้าสิบสองขีด =================
  /** หนังสือสัญญาเช่าร้าน */
  const contract = (c, k = 1) => { G.put(c, -210, -290, 420, 580, '#fbf7ea', 3, { shadow: [9, 13, 16, .42], tex: .2, edge: .2 }); P.text(c, 'สัญญาเช่าร้าน', 0, -232, 42, { weight: 600, color: C.ink }); for (let i = 0; i < 11; i++) pencil(c, seg(-164, -164 + i * 32, 100 + 62 * noise(i * 1.9, 2), -164 + i * 32), { color: '#7a746a', w: 3.6, a: .5, pass: 1 }); P.text(c, 'ลงชื่อ', -122, 226, 28, { weight: 600, color: C.ink }); pencil(c, seg(-76, 236, 160, 236), { color: '#4a443c', w: 3, a: .8, pass: 1 }); };
  const BAG = [{ name: 'suitcase', marks: 52 }];
  /** ชี้ที่จุด P */
  const pointAt = (c, p, a, z, o = {}) => at(c, p[0] - 190 * z * Math.sin(a), p[1] + 190 * z * Math.cos(a), c => K.flat(c, 'PRAE', { point: 1, sleeve: '#f0e6cf', ...o }), a, z);
  /** ตำแหน่งขีดที่ i บนหน้ากระเป๋า (นับจากกลางสมุด) */
  const mark = i => [62 + (i % 13) * 25.5, -8 + Math.floor(i / 13) * 62];
  function six(c, t, s, T) {
    const q = cue(s, T), n = i => q.line(i).t0 - .2, bag = q('แต่ยังเหลือ').t0 - .2, bell = q.cue('เสียง', 'เตือน'), song = q.cue('เพลง', 'หกโมงเย็น'), PZ = 1.36;
    const props = c => { at(c, 1500, 902, c => { G.put(c, -150, -46, 300, 92, '#fbf7ea', 3, { shadow: [6, 9, 10, .4] }); for (let i = 0; i < 5; i++) pencil(c, seg(-120, -26 + i * 14, 90, -26 + i * 14), { color: '#7a746a', w: 3, a: .5, pass: 1 }); }, -.04); at(c, 1500, 916, c => G.pen(c), -.12, 1.1, .7); at(c, 420, 912, c => G.mobile(c, null, 0), 1.45, .62, .42); };
    const sit = (c, z, y, o) => seat(c, t, { mode: 'evening', at: [960, y, z], pose: { ...SHORT, tired: .4, L: [-116, 186], R: [116, 186], ...o }, desk: c => { props(c); at(c, 960, 916, c => G.lying(c), 0, 1.3); } });
    const top = (c, k, a, b, f) => cam(c, k, a, b, c => { desk(c); at(c, 285, 540, contract, -.04, 1.0); at(c, 330, 906, c => G.pen(c), -.2, 1.6); notebook(c, t, 1, BAG, 1090, 545, PZ, { act: 0 }, .01); f?.(c); });
    const up = n(4) + .35;
    shots(c, t, s, [
      [s.t0, 0, (c, t, k) => cam(c, k, [960, 540, 1], [960, 528, 1.05], c => sit(c, 1.7, 400, { nod: .5, look: [to(t, 0, [q('พรุ่งนี้ต้องเซ็น').t0 - .1, .9, .6]), to(t, 1, [q('พรุ่งนี้ต้องเซ็น').t0 - .1, .8, .6])], turn: to(t, 0, [q('พรุ่งนี้ต้องเซ็น').t0 - .1, .2, .7]), worry: .45, smile: -.1 }))],
      [bag, .3, (c, t, k) => top(c, k, [940, 540, 1.0], [975, 545, 1.05])],
      [n(1), .3, (c, t, k) => top(c, k, [1320, 640, 1.42], [1340, 650, 1.48], c => {      // นิ้วไล่นับทีละแถว
        const u = 4 * prog(t, n(1) + .15, q.line(2).t0 + .1 - n(1)), r = Math.min(3, Math.floor(u)), f = u >= 4 ? 1 : u - r, x = clamp(f / .76) * .5 + .5 * ease(clamp(f / .76)), y = r === 3 ? r : r + ease(clamp((f - .76) / .24)), p = [62 + 312 * (r % 2 ? 1 - x : x), 44 + 62 * y]; pointAt(c, [1090 + PZ * p[0], 545 + PZ * p[1]], -.62, 1.12);
      })],
      [bell - .15, .3, (c, t, k) => cam(c, k, [960, 540, 1], [985, 540, 1.05], c => {      // มือถือเตือน หกโมงเย็น
        desk(c); notebook(c, t, 1, BAG, 330, 560, 1.36, { act: 0 }, .01); const on = ease(prog(t, bell - .02, .25)), pul = .5 + .5 * Math.cos((t - bell) * 6), h = ease(prog(t, q('ได้เวลาโทร').t0 - .1, 1.2)); at(c, 1330, 540, c => G.mobile(c, (c, w, h) => { c.globalAlpha = on; G.remind(c, w, h); }, on), .05, 2.2); glow(c, 1330, 540, 720, '#ffcf8a', on * (.24 + .10 * pul * (1 - prog(t, bell + 2, .8)))); if (h > 0) at(c, lerp(1960, 1640, h), lerp(1360, 930, h), c => K.flat(c, 'PRAE', { sleeve: '#f0e6cf' }), -.62, 1.7);
      })],
      [n(4), 0, (c, t, k) => cam(c, ease(k), [960, 540, 1], [960, 500, 1.10], c => sit(c, 1.78, 410, { nod: to(t, .65, [up, -.08, .9]), look: [to(t, -.5, [up, 0, .7], [q('ยายนั่งรับสาย').t0, -.45, .8]), to(t, 1, [up, -.1, .8])], raise: to(t, 0, [up + .4, .75, .7]), eyes: to(t, 1, [up + .4, 1.08, .6]), worry: to(t, .2, [up + 1.2, .5, 1]), smile: 0, L: [-116, 186], R: [96, 190] }))],
      [n(5), .6, (c, t, k) => { const m = ease(prog(t, q.line(6).t0 - .55, 1.3)); cam(c, m, [860, 570, 1.14], [1060, 570, 1.14], c => {      // ที่ของยาย โทรศัพท์อยู่ซ้าย สมุดอยู่ขวา
        set(c, 'corner18', c => L.corner(c, 18, 0), { s: 1.25 }); at(c, 470, 772, c => G.phone(c), 0, 1.36); L.hung(c, 1450, 236, .03 * Math.sin(t * .9), .62, { gone: 1 }); at(c, 1420, 862, c => G.lying(c, 1, 230, 60), 0, 1.12); at(c, 960, 1560, c => K.back.prae(c, { t, ...SHORT, tilt: lerp(-.05, .05, m), L: [-88, 176], R: [88, 176] }), 0, 1.72); glow(c, 470, 740, 420, '#ffd28a', .42 * ease(prog(t, q.line(5).t0 - .3, .9)) * (1 - .6 * m)); glow(c, 1420, 830, 420, '#ffd28a', .46 * m);
      }); }],
      [song - .1, .5, (c, t, k) => cam(c, ease(k), [960, 540, 1], [960, 505, 1.09], c => { inside(c, 'evening', 1, 7); near(c, 'PRAE', 960, 500, 2.1, { t, ...SHORT, tired: .4, nod: .05, look: [to(t, .5, [song + .5, -.1, 1.2]), .15], raise: .5, worry: to(t, .5, [song + 1, .95, 1.4]), smile: -.15, mouth: to(t, 0, [song + 1.2, 1, .8]) > .5 ? [13, 4, 0] : undefined, tear: ease(prog(t, q('มันก็มีห้าสิบสอง').t0 - .4, 2.6)) }); })],
    ]); L.slats(c, t, .52, { slope: .24, gap: 250, th: 140 }); glow(c, 1600, 60, 1300, '#ff9e4f', .26); dust(c, t, 36, [100, 60, 1700, 900]); end(c);
  }

  // ================= 15 กระเป๋ามีขา =================
  /** กระเป๋าใบใหญ่จนเห็นแค่ขา เดินห่างออกไป · u นับก้าว */
  function luggage(c, u, still = 0) {
    for (const s of [-1, 1]) { const p = u * Math.PI + (s > 0 ? Math.PI : 0), up = still ? 0 : Math.max(0, Math.sin(p)), x = s * 27; shape(c, oval(x + 2, 0, 34, 7), 'rgba(50,34,50,.30)', { tex: 0, edge: 0, sun: 0, wob: 0 }); shape(c, curve([[x - 17, -4 - 24 * up, 1], [x - 16, -24 - 26 * up], [x, -30 - 26 * up], [x + 16, -24 - 26 * up], [x + 17, -4 - 24 * up, 1]]), '#7a4a35', { tex: .5, edge: .3, seed: 71 }); shape(c, K.tube([[x * .9, -150], [x, -84 - 8 * up], [x, -20 - 26 * up]], [27, 25, 21], 0), s > 0 ? '#426661' : '#4d7672', { tex: .62, dir: 1.4, edge: .26, seed: 61 + s, wob: .5, sun: [-1, -.4, .16] }); }
    at(c, 3 * Math.sin(u * Math.PI), -122 - 4 * Math.abs(Math.sin(u * Math.PI)), c => G.suitcase(c, 300, 350), .014 * Math.sin(u * Math.PI));
  }
  function suitcase(c, t, s, T) {
    const q = cue(s, T), draw = q.line(1).t0 - .5, alone = q.line(2).t0 - .3, D = [968, 640];
    shots(c, t, s, [
      [s.t0, 0, (c, t, k) => cam(c, k, [960, 540, 1.02], [964, 552, 1.09], c => {
        set(c, 'dawn', c => L.dawn(c), { s: 1.25 }); const w = prog(t, s.t0, draw + .9 - s.t0), y = lerp(960, 742, w ** .86), h = (y - 566) / 564, z = 1.62 * lerp(120, 820, h) / 820 * 1.05; at(c, 966, y, c => luggage(c, (t - s.t0) * 1.15), 0, z); L.mist(c, t, 600, 260, .26); L.mist(c, t, 860, 240, .20, '#f3e6dc', 5); const wave = hump(t, s.t0 + .6, .9, 2.4, 1.4); at(c, 380, 1520, c => K.back.im(c, { t, tilt: .04, lean: .01, R: [lerp(76, 118, wave), lerp(200, 20, wave) + 8 * Math.sin(t * 3.2) * wave], armR: { dir: lerp(1.6, -1.2, wave) } }), 0, 1.75);
      })],
      [draw, 1.1, (c, t, k) => cam(c, k, [960, 540, 1.0], [964, 536, 1.06], c => {      // กลายเป็นรูปในสมุด ยายวาดคืนนั้น
        desk(c, '#8f6244', 9); const z = 1.44, p = prog(t, draw + .7, 3.6), x = D[0] - 217 * z, y = D[1] + 92 * z - 40, tipAt = u => { const a = u * 34, legs = ease(clamp((u - .68) / .14)); return [217 + 104 * Math.cos(a * .37) * lerp(1, .5, legs), -92 + lerp(-40, 96, legs) + 74 * Math.sin(a * .53)]; }; notebook(c, t, 1, [{ name: 'suitcase', marks: 0 }], x, y, z, { act: 0, draw: p }, 0); const H = [draw + .7, 3.6, u => { const v = tipAt(u); return [x + z * v[0], y + z * v[1]]; }]; hand(c, t, [H], c => K.writer(c, 'IM', { long: 150 }), 150);
      })],
      [alone, .8, (c, t, k) => cam(c, k, [960, 540, 1.02], [960, 536, 1.05], c => { set(c, 'dawn', c => L.dawn(c), { s: 1.25 }); at(c, 960, 986, c => K.im(c, { t, look: [0, -.1], smile: .28, worry: .5, tear: .25, turn: .05 }), 0, .98); L.mist(c, t, 640, 260, .30); L.mist(c, t, 900, 200, .22, '#f3e6dc', 5); })],
    ], (c, t, a) => { if (a === draw) L.slats(c, t, .10); else wash(c, '#f3d6c4', .10, 'soft-light'); past(c, a === draw ? .2 : .42); }); end(c);
  }

  // ================= 16 หนึ่งขีด =================
  function marks(c, t, s, T) {
    const q = cue(s, T), n = i => q.line(i).t0 - .2, C3 = [0, 1, 2].map(i => q.cue('เสียง', 'ขีด', i)), N = [27, 40, 52], TOP = ['#c98a7a', '#8fa7b8', '#f0e6cf'], one = q('หนึ่งขีด คือ') .t0, sun = q('ยังไม่มีพระอาทิตย์').t0;
    /** หน้ากระเป๋า กำลังขีดเส้นที่ N */
    const page = (c, x, y, z, m, p, who = 1) => { notebook(c, t, 1, [{ name: 'suitcase', marks: m }], x, y, z, { act: 0, marks: (m - 1 + clamp(p)) / m }, 0); if (who) { const v = mark(m - 1); return [x + z * v[0], y + z * (v[1] + 42 * clamp(p))]; } };
    const pencilHand = c => K.writer(c, 'IM', { long: 150 });
    const listening = (c, z, y, o = {}, w = 0) => { inside(c, 'evening', 1, 5); const p = { t, sit: 150, smile: .2, ...o, L: [-96 + 3 * w, 178 + 6 * w], R: [62, -52], armL: { pose: 'hold', dir: 2.4 }, armR: { pose: 'hold', dir: -1.9 }, hold: { l: c => at(c, -4, 2, c => G.stub(c), 2.2, .34), r: c => at(c, -4, -30, c => G.handset(c), 1.42, .56) } }; near(c, 'IM', 960, y, z, { ...p, noArms: 1 }); deep(c, 806, 960); at(c, 1540, 900, c => G.phone(c, 1), 0, 1.1); at(c, 960 - 96 * z - 30, 924, c => G.lying(c, 1, 200, 62), 0, 1.15); near(c, 'IM', 960, y, z, { ...p, only: 'arms' }); };
    shots(c, t, s, [
      [s.t0, 0, (c, t, k) => {      // จอแบ่ง: ปลายสายสองฝั่ง สามอาทิตย์
        const i = t < q.line(1).t0 - .35 ? 0 : t < q.line(2).t0 - .35 ? 1 : 2, a = i ? q.line(i).t0 - .35 : -9, x = ease(prog(t, a, .8)); c.fillStyle = '#efe4c8'; c.fillRect(0, 0, W, H);
        const left = i => { set(c, 'office', L.office, { s: 1.25, blur: 8 }); c.fillStyle = ['rgba(255,190,130,.10)', 'rgba(60,70,130,.30)', 'rgba(24,24,60,.46)'][i]; c.fillRect(0, 0, W, H); near(c, 'PRAE', 480, 480, 1.75, talk(T, 'แพร', t, { ...CALL, wear: { top: TOP[i] }, tired: .35 + .32 * i, smile: [.6, .5, .3][i], worry: [.1, .35, .7][i], look: [[.2, .1], [-.2, .4], [.1, .6]][i], turn: -.08 })); }, right = i => { const m = N[i]; c.save(); c.translate(980, 0); desk(c, '#8f6244', 9); const v = page(c, 40, 470, 1.62, m, prog(t, C3[i], .26)); c.restore(); return [v[0] + 980, v[1]]; };
        c.save(); c.beginPath(); c.rect(24, 24, 914, H - 48); c.clip(); if (x < 1) { left(i - 1); c.globalAlpha = x; } left(i); c.restore(); c.save(); c.beginPath(); c.rect(982, 24, 914, H - 48); c.clip(); if (x < 1) { right(i - 1); c.globalAlpha = x; } right(i); c.globalAlpha = 1; const tp = j => { const v = mark(N[j] - 1), p = prog(t, C3[j], .26); return [980 + 40 + 1.62 * v[0], 470 + 1.62 * (v[1] + 42 * p)]; }, A = tp(i), B = i ? tp(i - 1) : [A[0] + 90, A[1] + 120], u = i ? x : ease(prog(t, C3[0] - .9, .7)); at(c, lerp(B[0], A[0], u), lerp(B[1], A[1], u) + (i ? -40 * Math.sin(Math.PI * u) : 0), pencilHand, 0, .95); c.restore(); L.slats(c, t, .12);
      }],
      [n(3), .5, (c, t, k) => cam(c, k, [960, 540, 1], [945, 528, 1.05], c => { const a = q('มันคือเสียงดินสอ').t0, w = hump(t, a - .1, .16, .1, .3), dn = ease(prog(t, a - 1.2, .8)) * (1 - ease(prog(t, a + 1, .8))); listening(c, 1.7, 400, { turn: lerp(.12, -.22, dn), nod: lerp(.1, .55, dn), look: [lerp(.3, -.7, dn), lerp(.1, .9, dn)], worry: .55, smile: .08 }, w); })],
      [n(4), .4, (c, t, k) => cam(c, ease(k), [1010, 640, 1.5], [1040, 660, 1.72], c => { desk(c, '#8f6244', 9); const v = page(c, 660, 520, 1.44, 52, prog(t, one - .05, .5)); hand(c, t, [[one - .05, .5, k => { const m = mark(51); return [660 + 1.44 * m[0], 520 + 1.44 * (m[1] + 42 * k)]; }]], pencilHand, 150); })],
      [n(5), .3, (c, t, k) => cam(c, k, [960, 540, 1], [960, 528, 1.05], c => { inside(c, 'evening', 1, 7); near(c, 'IM', 950, 500, 2.2, { t, turn: .1, look: [to(t, .3, [n(5) + .6, 0, .7]), to(t, 0, [n(5) + .6, .7, .8])], worry: .8, smile: to(t, -.05, [q.line(5).t1 - .2, .22, .8]), nod: .12, R: [62, -52], front: 'r', armR: { pose: 'hold', dir: -1.9 }, hold: { r: c => at(c, -4, -30, c => G.handset(c), 1.42, .56) } }); })],
      [n(6), .6, (c, t, k) => { cam(c, k, [960, 540, 1.0], [960, 530, 1.06], c => { front(c, t, { im: { smile: .4, look: [0, 0] } }); }); wash(c, '#7a6ea0', .30); glow(c, 960, 520, 760, '#ffc572', .34); }],
      [n(7), .6, (c, t, k) => cam(c, ease(k), [980, 470, 1.18], [to(t, 1000, [sun - .3, 1080, 1.8]), to(t, 600, [sun - .3, 440, 1.8]), 1.62], c => { desk(c, '#8f6244', 9); page(c, 660, 540, 1.44, 52, 1); })],
    ], (c, t, a) => { if (a >= n(3) && a < n(6)) { L.slats(c, t, .40, { slope: .24, gap: 260, th: 140 }); glow(c, 1600, 60, 1300, '#ff9e4f', .20); } }); end(c);
  }

  // ================= 17 หอผู้ป่วยตอนกลางคืน =================
  const GOWN = { wear: K.wear.gown };
  /** หอผู้ป่วยกลางคืน · sun 0-1 หน้าต่างค่อยๆ สว่าง */
  const nightWard = (c, blur = 0, sun = 0) => { ward(c, 1, blur); if (sun > 0) { c.save(); c.beginPath(); for (const x of [130, 760, 1390]) c.rect(x, 90, 380, 268); c.clip(); c.globalAlpha *= .60 * sun; ward(c, 0, blur); c.globalAlpha = .42 * sun; const g = c.createLinearGradient(0, 90, 0, 358); g.addColorStop(0, '#e9b9a4'); g.addColorStop(1, '#ffd9a0'); c.fillStyle = g; c.fillRect(0, 60, W, 320); c.restore(); } };
  const nightLamp = (c, x, y, r, sun = 0) => { lamp(c, x, y, r, '#1c2344', .78 - .40 * sun); };
  /** โต๊ะข้างเตียง ชามข้าวต้ม แก้วน้ำ ใบยา */
  const bedTable = (c, x = 1770, y = 800, bowl = 1) => { set(c, `bedtable${x}`, c => { G.put(c, x - 100, y, 200, 226, '#c3a884', 6, { shadow: [8, 6, 12, .34] }); G.put(c, x - 112, y - 12, 224, 22, '#d8c19b', 5, { dir: 0 }); G.put(c, x - 82, y + 30, 164, 76, '#b3966f', 4); shape(c, oval(x, y + 68, 7), '#7a6248', { tex: 0, edge: .3 }); at(c, x + 62, y - 12, c => G.glass(c, 70)); }, { s: 1.25 }); if (bowl) at(c, x - 26, y - 34, c => G.bowl(c, 1), 0, .8); };
  /** ยายกับแพรนั่งบนเตียงข้างกัน ผ้าห่มผืนเดียวกัน · dx ยายขยับไปทางขวา · pr: ท่าแพร (null = ไม่มี) */
  function bedside(c, im, pr, dx = 0) {
    const x0 = 640, x1 = 1640, y = 770, I = { bust: 1, noShadow: 1, ...GOWN, lean: .06, ...im }, Q = pr && { bust: 1, noShadow: 1, ...pr }, two = o => { at(c, x1 - 260 + dx, y + 282, c => K.im(c, { ...I, ...o }), 0, 1.18); if (Q) at(c, 1170, y + 349, c => K.prae(c, { ...Q, ...o }), 0, 1.16); };
    set(c, `bedback${x0}`, c => L.bedBack(c, x0, x1, y), { s: 1.25 }); two({ noArms: 1 }); set(c, `blanket${x0}`, c => L.blanket(c, x0, x1, y), { s: 1.25 }); two({ only: 'arms' });
  }
  /** มือกับท่อนแขนมองจากด้านข้าง ถือของ item · จากมุมล่างของจอ */
  const reach = (c, who, p, from, z, item, o = {}) => { const ch = K.who[who], a = Math.atan2(p[1] - from[1], p[0] - from[0]); shape(c, K.tube([from, [(from[0] + p[0]) / 2, (from[1] + p[1]) / 2], p], [15 * z, 13 * z, 9.6 * z], 0), ch.skin, { ...K.skin, seed: 31 }); if (o.sleeve) shape(c, K.tube([from, [lerp(from[0], p[0], .5), lerp(from[1], p[1], .5)]], [23 * z, 19 * z], 0), o.sleeve, { ...K.cloth, seed: 32 }); if (item && !o.over) at(c, p[0], p[1], item, 0, 1); K.hand(c, [p[0] + Math.cos(a) * 6 * z, p[1] + Math.sin(a) * 6 * z], o.dir ?? a, ch.skin, o.pose ?? 'hold', o.side ?? 1, z); if (item && o.over) at(c, p[0], p[1], item, 0, 1); };
  const quiltTop = c => set(c, 'quilttop', c => { shape(c, [[-60, -60], [W + 60, -60], [W + 60, H + 60], [-60, H + 60]], '#9dc0bc', { tex: .8, dir: .1, edge: 0, sun: 0 }); for (const q of [[[-40, 300], [500, 230], [980, 320], [1500, 240], [1980, 330]], [[-40, 830], [420, 900], [900, 800], [1460, 900], [1980, 810]], [[300, -20], [360, 400], [250, 800], [330, 1100]], [[1610, -20], [1560, 420], [1650, 760], [1580, 1100]]]) pencil(c, curve(q, false), { color: '#5f8682', w: 7, a: .34, pass: 1, taper: 1 }); }, { s: 1.25 });
  function wardScene(c, t, s, T) {
    const q = cue(s, T), n = i => q.line(i).t0 - .2, ring = q.cue('เสียง', 'ขีดวง'), habit = q('เหมือนทุกที').t0, far = q.line(4).t0 - .55, room = q('แค่ขยับตัว').t0 - .2, sit = room + 1.35, share = q('แล้วแบ่งข้าวต้ม').t0 - .1, empty = q('แพรกินจนหมด').t0 - .25, hit = q.line(10).t1 + .12, nurse = q('ยืมปากกา').t0 - .2, page = q('วาดวงกลม').t0 - .3, back = ring + 3.62, sun = ease(prog(t, q.line(13).t0 - .4, 5.4));
    const yai = o => talk(T, 'ยาย', t, { ...GOWN, smile: .35, ...o }), prae = o => talk(T, 'แพร', t, { ...SHORT, tired: .7, smile: 0, ...o });
    const yaiFace = (c, k, o, z = 1.03) => { cam(c, k, [960, 540, 1], [960, 530, z], c => { nightWard(c, 8, sun); pillow(c); near(c, 'IM', 950, 500, 2.2, yai({ turn: -.2, look: [-.45, 0], ...o })); }); nightLamp(c, 1010, 480, 1180, sun); }, praeFace = (c, k, o, z = 1.04) => { cam(c, k, [960, 540, 1], [960, 528, z], c => { nightWard(c, 8, sun); near(c, 'PRAE', 960, 490, 2.1, prae({ turn: .2, look: [.45, .15], ...o })); }); nightLamp(c, 1060, 470, 1180, sun); };
    const LAP = { L: [-46, 168], R: [46, 168], armL: { dir: .6 }, armR: { dir: 2.5 } }, YL = { L: [-84, 164], R: [10, 170], armL: { dir: 1.0 }, armR: { dir: 2.3 } }, two = (c, k, im, pr, a = [1200, 560, 1.40], b = [1210, 552, 1.46], dx = 70, over) => { cam(c, k, a, b, c => { nightWard(c, 3, sun); bedTable(c, 1790, 800, 0); bedside(c, yai({ turn: -.45, look: [-.7, .1], ...YL, ...im }), pr && prae({ turn: .5, look: [.75, -.05], ...LAP, ...pr }), dx); over?.(c); }); nightLamp(c, 1130, 420, 1240, sun); };
    shots(c, t, s, [
      [s.t0, 0, (c, t, k) => { cam(c, k, [980, 590, 1.24], [990, 596, 1.29], c => { nightWard(c); bedTable(c, 1770); const u = t - s.t0; stroll(c, K.prae, 236, 1016, 1.04, 78, u, { ...SHORT, ...HUG, worry: .5, tired: .7, look: [.8, 0] }); bed(c, yai({ turn: -.5, look: [-.8, -.1], smile: to(t, .3, [s.t0 + 1.8, .7, 1]), raise: to(t, 0, [s.t0 + 1.7, .5, .7]), L: [-92, 158], R: [-4, 164], armR: { dir: 2.4 } })); }); nightLamp(c, 1220, 470, 1250); }],
      [n(1), 0, (c, t, k) => yaiFace(c, k, { smile: .6, raise: .2 })],
      [n(2), 0, (c, t, k) => { const h = hump(t, habit - .95, .35, 1.3, .7); praeFace(c, k, { ...HUG, smile: to(t, 0, [n(2) + .2, .5, .6], [habit + .7, -.2, 1.1]), worry: to(t, .2, [habit + .8, .85, 1.1]), raise: to(t, .1, [n(2) + .2, .4, .5], [habit + .9, 0, .9]), look: [to(t, .5, [habit + .9, -.25, .9], [q.line(3).t0 - .5, .4, .5]), to(t, .05, [habit + .9, .75, .9], [q.line(3).t0 - .5, .15, .5])], nod: to(t, 0, [habit + .9, .35, 1], [q.line(3).t0 - .5, .12, .6]), ...(h > .05 ? { mouth: [15, 6.5 * h, 1] } : {}), tear: ease(prog(t, q.line(3).t0 + .2, 1.6)) }, 1.06); }],
      [far, 0, (c, t, k) => {      // กล้องถอยไปไกล ไม่เข้าไปยุ่งกับเขา
        const a = q.line(4).t0, sob = ease(prog(t, a + .5, .8)); cam(c, k, [960, 540, 1], [960, 540, 1.012], c => { nightWard(c); bedTable(c, 1770); at(c, 520, 1016 + 1.8 * sob * Math.sin(t * 7), c => K.prae(c, prae({ ...HUG, nod: to(t, .2, [a - .3, .95, 1.0]), look: [.2, .8], worry: 1, turn: to(t, .4, [a - .3, .15, 1]), lean: .03 * sob, tilt: .03 })), 0, 1.04); bed(c, yai({ turn: -.5, look: [-.8, 0], smile: .12, worry: .35, L: [-92, 158], R: [-4, 164], armR: { dir: 2.4 } })); }); nightLamp(c, 1000, 520, 1120); for (const [x, w] of [[-70, 250], [1760, 240]]) { c.save(); c.globalAlpha = .96; c.drawImage(P.layer('hangfar', 260, H + 40, c => { c.filter = 'blur(7px)'; for (let i = 0; i < 5; i++) { c.fillStyle = ['#1b2433', '#26324a', '#1d2738', '#2b3850', '#1a2231'][i]; c.fillRect(20 + i * 46, 0, 48, H + 40); } c.filter = 'none'; }), x, -20, w, H + 40); c.restore(); }
      }],
      [n(5), 0, (c, t, k) => yaiFace(c, k, { smile: to(t, .12, [n(5) + 1.4, .4, 1.6]), worry: .35, look: [-.5, to(t, .05, [q('ไม่ถามด้วยซ้ำ').t0 + .8, .3, .9])], nod: to(t, 0, [n(5) + .8, .22, .8], [n(5) + 1.9, .06, .9]), tilt: -.04 })],
      [room, 0, (c, t, k) => { const m = ease(prog(t, room + .2, 1.0)), pat = Math.max(0, Math.sin((t - room - .7) * 8)) * prog(t, room + .7, .1) * (1 - prog(t, room + 1.6, .2)); two(c, k, { smile: .4, L: [lerp(-84, -150, m), lerp(164, 168 - 14 * pat, m)], armL: { dir: lerp(1, 1.9, m) }, look: [-.75, -.1] }, null, [1200, 560, 1.36], [1204, 557, 1.38], 70 * m); }],
      [sit, .6, (c, t, k) => two(c, k, { smile: .4 }, { nod: .45, look: [.3, .8], worry: .7, tear: .8 }, [1204, 557, 1.38], [1208, 554, 1.40])],
      [share, .35, (c, t, k) => { cam(c, k, [960, 540, 1], [975, 545, 1.04], c => {      // แบ่งข้าวต้มคนละครึ่ง
        nightWard(c, 9, sun); set(c, 'quilt', c => { shape(c, curve([[-80, 700, 1], [300, 640], [900, 664], [1500, 636], [2000, 690, 1], [2000, 1200, 1], [-80, 1200, 1]]), '#9dc0bc', { tex: .7, dir: .1, edge: .3, sun: [-.2, -1, .26] }); wood(c, 330, 806, 1260, 40, '#c9a57c', { seed: 23 }); L.fill(c, 330, 846, 1260, 26, 'rgba(60,34,22,.42)'); shade(c, [[330, 872], [1590, 872], [1640, 930], [280, 930]], .4, 16); }); const u = t - share, go = ease(prog(t, share + .35, .75)), back = ease(prog(t, share + 1.5, .8)), f = go - back, done = ease(prog(t, share + 1.05, .3)), full = u > .25 && u < 1.2, dip = hump(t, share + .05, .15, 0, .15) + .8 * hump(t, share + 1.08, .16, .06, .2), x = lerp(760, 1176, f), y = 690 - 118 * Math.sin(Math.PI * f) + 26 * dip;
        at(c, 720, 780, c => G.bowl(c, 1 - .5 * done), 0, 2.3); at(c, 1220, 786, c => G.bowl(c, .06 + .5 * done, '#dfe6dc'), 0, 2.0); at(c, x, y, c => { K.writer(c, 'IM', { pen: 1, tool: '#b4b8b2', long: 214 }); shape(c, oval(-8, 8, 34, 19, -.25), '#c9ccc6', { tex: .2, edge: .4, sun: [-1, -1, .5] }); if (full) shape(c, oval(-8, 2, 28, 14, -.2), '#f2ead4', { tex: .5, edge: .2 }); }, 0, 1.0);
      }); nightLamp(c, 960, 560, 1260, sun); }],
      [n(6), .3, (c, t, k) => { const u = (t - n(6)) / 2.05, g = u - Math.floor(u), up = ease(clamp(g / .30)) * (1 - ease(clamp((g - .44) / .26))), chew = g > .46 && g < .95 ? Math.abs(Math.sin((g - .46) * 24)) : 0; praeFace(c, k, { turn: .02, nod: lerp(.5, .28, up), look: [0, lerp(.95, .6, up)], worry: .85, smile: -.1, tear: ease(prog(t, n(6), 2.4)), mouth: up > .55 ? [15, 11 * up, 1] : [16, 2.6 * chew, 0], wear: { short: 1, up: 100, fore: 90 }, L: [-32, 116], R: [lerp(52, 62, up), lerp(82, -40, up)], armL: { pose: 'hold', dir: .3 }, armR: { pose: 'hold', dir: lerp(3.3, 3.5, up) }, front: up > .2 ? 'r' : '', hold: { l: c => at(c, 24, -8, c => G.bowl(c, .5 - .08 * Math.floor(u), '#dfe6dc'), 0, .60), r: c => at(c, -52, -2, c => { G.spoon(c); if (g < .4) shape(c, oval(-10, -5, 17, 8), '#f2ead4', { tex: .4, edge: .2 }); }, lerp(.10, -.02, up), .62) } }, 1.05); }],
      [empty, .4, (c, t, k) => two(c, k, { smile: .45, look: [-.7, .25] }, { nod: to(t, .75, [q.line(7).t0 - .35, 0, .5]), look: [to(t, 0, [q.line(7).t0 - .35, .75, .5]), to(t, .9, [q.line(7).t0 - .35, -.05, .5])], turn: to(t, .2, [q.line(7).t0 - .35, .5, .5]), worry: .5, tear: .7, hold: { l: c => at(c, 20, -4, c => G.bowl(c, 0, '#dfe6dc'), 0, .62) }, L: [-26, 160], R: [44, 172], armL: { pose: 'hold', dir: .3 } })],
      [n(8), 0, (c, t, k) => yaiFace(c, k, { smile: .55, nod: .12, tilt: -.03 })],
      [n(9), 0, (c, t, k) => praeFace(c, k, { worry: .8, tear: .8, look: [.5, .05] })],
      [n(10), 0, (c, t, k) => yaiFace(c, k, { smile: .6, worry: .12, raise: .15 }, 1.05)],
      [hit, 0, (c, t, k) => praeFace(c, k, { worry: to(t, .5, [hit + .2, .95, .5]), raise: to(t, .5, [hit + .3, .1, .6]), tear: 1, smile: to(t, 0, [hit + .45, .3, .7]), look: [.45, .1] })],
      [n(11), 0, (c, t, k) => { const g = ease(prog(t, n(11) + .3, 1.2)); const bx = lerp(1262, 1392, g), by = lerp(646, 652, g) - 10 * Math.sin(Math.PI * g), off = ease(prog(t, n(11) + 1.15, .5)); two(c, k, { smile: .45, L: [(bx + 40 - 1450) / 1.18, 108], R: [(bx + 74 - 1450) / 1.18 + 20, 142], armL: { pose: 'hold', dir: 2.4 }, armR: { pose: 'hold', dir: 2.8 }, look: [-.6, .6] }, { worry: .4, tear: .6, smile: .2, look: [.6, lerp(.6, 0, off)], nod: .2, L: [-40, 160], R: [lerp((bx - 44 - 1170) / 1.16, 46, off), lerp(104, 168, off)], armL: { dir: .6 }, armR: { pose: off > .5 ? 'rest' : 'hold', dir: lerp(-.2, 2.5, off) } }, undefined, undefined, 70, c => at(c, bx, by, c => G.book(c), lerp(.08, -.05, g), .36)); }],
      [nurse, 0, (c, t, k) => { cam(c, k, [960, 540, 1], [960, 545, 1.03], c => {      // พยาบาลยื่นปากกามาให้
        quiltTop(c); const g = ease(prog(t, nurse + .05, .8)), took = ease(prog(t, nurse + .95, .5)), px = lerp(560, 930, g) + 150 * took, py = lerp(180, 505, g) + 110 * took; at(c, lerp(300, 742, g) - 260 * took, lerp(-40, 352, g) - 200 * took, c => K.flat(c, 'DOCTOR', { sleeve: '#f7f7f2' }), 2.2, 1.5); at(c, 1300 + 40 * took, 800 + 50 * took, c => K.flat(c, 'IM', {}), -.82, 1.6); at(c, px, py, c => G.pen(c, '#4a6f9f'), .55, 1.9);
      }); nightLamp(c, 960, 520, 1280, sun); }],
      [page, .3, (c, t, k) => { const u = t - ring, z = 1.44, x = 640, y = 560, SX = x + z * 356, SY = y - z * 196, zs = .62 * z, sunK = u <= 0 ? 0 : (clamp(u / 1.25) + [...Array(9).keys()].reduce((a, i) => a + clamp((u - 1.55 - .235 * i) / .12), 0)) / 10, m = ease(prog(t, page + .8, 3.0)); cam(c, m, [960, 540, 1.0], [1085, 392, 1.62], c => {
        quiltTop(c); notebook(c, t, 1, BAG, x, y, z, { act: 0 }, 0); at(c, SX, SY, c => G.draw(c, 'sun', t, { seed: 61, to: sunK, pen: { color: '#3b5f92', w: 5.4 } }), 0, zs);
        const rays = [...Array(9).keys()].map(i => { const a = i / 9 * TAU + .2, r = 1 + .16 * noise(i * 2.3, 4); return [ring + 1.55 + .235 * i, .12, k => [SX + zs * Math.cos(a) * lerp(56, 86 * r, k), SY + zs * Math.sin(a) * lerp(54, 84 * r, k)]]; }); hand(c, t, [[ring, 1.25, k => { const a = k * (TAU + .22); return [SX + zs * 40 * Math.cos(a), SY + zs * 38 * Math.sin(a)]; }], ...rays], c => K.writer(c, 'IM', { pen: 1, tool: '#4a6f9f', long: 250 }), 250);
      }); nightLamp(c, 960, 520, 1300, sun); }],
      [back, 0, (c, t, k) => praeFace(c, k, { worry: .6, tear: 1, smile: .28, look: [.45, .1] })],
      [n(13), 0, (c, t, k) => yaiFace(c, k, { smile: .55, look: [to(t, .7, [q('มันก็ไม่ได้สว่าง').t0 + .2, -.45, .7]), to(t, -.5, [q('มันก็ไม่ได้สว่าง').t0 + .2, 0, .7])], turn: to(t, .15, [q('มันก็ไม่ได้สว่าง').t0 + .2, -.22, .8]) }, 1.05)],
      [n(14), .6, (c, t, k) => two(c, k, { smile: .5, look: [-.6, .15], tilt: -.05 }, { smile: .4, worry: .25, tear: .5, lean: .17, tilt: .14, turn: .25, look: [.3, -.2], nod: .06 }, [1180, 552, 1.36], [1155, 556, 1.29])],
    ]); if (sun > 0) glow(c, 420, 60, 1200, '#ffd9a0', .22 * sun); end(c);
  }

  // ================= 18 ใบอธิบายวิธีกินยา =================
  function read(c, t, s, T) {
    const q = cue(s, T), n = i => q.line(i).t0 - .2, take = q.line(0).t1 - 1.0, touch = q.line(2).t0, on = q('ที่อยู่บนหัว').t0;
    const day = c => { glow(c, 380, 40, 1300, '#ffe2a8', .30); L.slats(c, t, .30, { slope: .2, gap: 320, th: 180 }); };
    shots(c, t, s, [
      [s.t0, 0, (c, t, k) => cam(c, k, [960, 540, 1], [985, 560, 1.07], c => {      // ข้างเตียง ใบยาพับไว้
        ward(c, 0, 9); set(c, 'nightstand', c => { shade(c, [[-60, 700], [W + 60, 700], [W + 60, 726], [-60, 726]], .3, 12); wood(c, -60, 716, W + 120, 240, '#cdb189', { seed: 27 }); L.fill(c, -60, 716, W + 120, 240, [[0, 'rgba(70,44,24,.24)'], [1, 'rgba(255,240,200,.16)']]); c.fillStyle = 'rgba(255,240,206,.5)'; c.fillRect(-60, 954, W + 120, 5); wood(c, -60, 958, W + 120, 180, '#a98a62', { seed: 28 }); }, { s: 1.25 }); at(c, 520, 850, c => G.glass(c, 96), 0, 2.5); at(c, 1390, 850, c => G.pills(c), 0, 2.5); const g = ease(prog(t, take, .7)), up = ease(prog(t, take + .85, .9)); if (up < 1) at(c, 950 + 90 * up, 838 - 420 * up, c => G.leaflet(c, 0), lerp(-.05, .10, up), lerp(2.7, 3.0, up), lerp(1.5, 2.9, up)); if (g > 0) reach(c, 'PRAE', [lerp(1500, 1140, g) + 90 * up, lerp(1240, 846, g) - 420 * up], [lerp(1980, 1640, g) + 90 * up, 1420 - 240 * up], 3.0, null, { sleeve: '#f0e6cf' });
      })],
      [n(1), .3, (c, t, k) => cam(c, k, [960, 540, 1], [960, 530, 1.04], c => { ward(c, 0, 8); const low = q('หนูอ่านให้ฟัง').t0 - .1; near(c, 'PRAE', 960, 470, 2.05, talk(T, 'แพร', t, { ...SHORT, tired: .3, smile: .6, turn: to(t, .22, [low, .05, .6]), look: [to(t, .5, [low, .1, .5]), to(t, -.45, [low, .75, .5])], nod: to(t, -.02, [low, .3, .6]), raise: to(t, .35, [low, 0, .5]), L: [-52, 128], R: [52, 128], armL: { pose: 'hold', dir: -.7 }, armR: { pose: 'hold', dir: 3.8 }, carry: c => at(c, 0, -412, c => { G.put(c, -50, -46, 100, 104, '#f4efe0', 2, { shadow: [4, 7, 8, .3], tex: .3, edge: .22 }); c.save(); c.globalAlpha = .22; for (let i = 0; i < 6; i++) { c.fillStyle = '#6b6256'; c.fillRect(38 - [70, 62, 74, 48, 66, 40][i], -34 + i * 14, [70, 62, 74, 48, 66, 40][i], 3); } c.restore(); pencil(c, seg(-50, 6, 50, 7), { color: '#a89c80', w: 2, a: .5, pass: 1 }); }) })); })],
      [n(2), 0, (c, t, k) => cam(c, k, [960, 540, 1], [960, 528, 1.06], c => { ward(c, 0, 8); pillow(c); const h = hump(t, touch + .1, .7, on + 1.35 - touch, .8), kn = q.line(3).t0; near(c, 'IM', 950, 520, 2.15, talk(T, 'ยาย', t, { ...GOWN, turn: to(t, 0, [on + .5, -.2, .7]), look: [to(t, .3, [on + .5, -.6, .6]), to(t, -.9, [on + .5, .05, .6])], raise: to(t, .3, [on, .7, .4], [kn, .25, .5]), smile: to(t, .2, [on + .9, .6, .7], [kn + .2, .82, .4]), nod: to(t, -.05, [kn, .12, .5]), L: [-70, 206], R: [lerp(70, 60, h), lerp(206, -112, h)], armR: { pose: h > .3 ? 'hold' : 'rest', dir: lerp(1.6, -1.95, h) }, front: h > .3 ? 'r' : '' })); })],
    ]); day(c); end(c);
  }

  // ================= 19 ตารางเวร =================
  /** ตารางเวรทั้งแผ่นเป็นรูปวาด: เจ็ดสีเจ็ดวัน วันละหกคน = สี่สิบสองคน ไม่มีตัวหนังสือสักตัว */
  const WEEK = [['#efcf58', 'fish pot boat banana cup key'], ['#eda3b1', 'umbrella pencil flower comb lamp basket'], ['#8fb878', 'rooster mango tree leaf broom corn'], ['#e99a50', 'eggs bowl candle chili bike drum'], ['#7eabd2', 'moon bell truck cloud kite needle'], ['#aa8cc6', 'scissors hat guitar mortar chair star'], ['#d8604c', 'house fan coconut ladder ball shoe']].map(([col, s]) => [col, s.split(' ')]);
  const cell = (d, r) => [-600 + d * 200, -262 + r * 130];
  /** act(d, r) ให้รูปขยับ · จุด (0, 0) กลางแผ่น กว้าง 1500 สูง 980 */
  function sheet(c, t, act = () => 0) {
    const doodle = (c, d, r, a) => { const n = WEEK[d][1][r], [x, y] = cell(d, r); at(c, x, y, c => G.draw(c, n, t, { seed: d * 17 + r * 5, act: a, pen: { color: '#3c4a63', w: 7 } }), [.03, -.04, .02, 0, -.02, .04][(d + r) % 6], n === 'pot' || n === 'fish' ? .37 : .42); }, live = [[0, 0], [1, 0]];
    c.drawImage(P.layer('roster', 1580, 1060, c => { c.translate(790, 530); G.put(c, -750, -490, 1500, 980, '#f7f0dc', 5, { shadow: [10, 16, 20, .4], tex: .24, edge: .2, seed: 9 }); WEEK.forEach(([col], d) => { const x = cell(d, 0)[0]; c.save(); c.globalAlpha = .20; c.fillStyle = col; c.fillRect(x - 96, -338, 192, 792); c.restore(); shape(c, box(x - 92, -444, 184, 92, 10), col, { tex: .6, edge: .28, seed: d + 3, sun: [-1, -1, .24] }); for (let i = 0; i <= d; i++) shape(c, oval(x + (i - d / 2) * 21, -398, 7), 'rgba(255,250,236,.85)', { tex: 0, edge: 0, sun: 0 }); }); for (let i = 0; i < 7; i++) { c.fillStyle = 'rgba(94,110,130,.42)'; c.fillRect(-700, -334 + i * 131, 1400, 2.6); } for (let i = 0; i < 8; i++) { c.fillStyle = 'rgba(94,110,130,.42)'; c.fillRect(-701 + i * 200, -444, 2.6, 898); } WEEK.forEach((w, d) => w[1].forEach((_, r) => { if (!live.some(q => q[0] === d && q[1] === r)) doodle(c, d, r, 0); })); for (const [x, y, a] of [[-732, -472, -.7], [732, -472, .7], [-732, 472, .7], [732, 472, -.7]]) at(c, x, y, c => { c.globalAlpha = .8; G.put(c, -48, -17, 96, 34, '#e3cf9c', 2, { shadow: [2, 3, 4, .2] }); }, a); }), -790, -530); for (const [d, r] of live) doodle(c, d, r, act(d, r));
  }
  /** คนทั้งตลาดยืนรอหน้าร้าน · f(i) ท่าเพิ่มของคนที่ i */
  const TOWN = [[K.boss, 0, 236, 930, .70], [folk(2), 0, 420, 926, .68], [K.boss, 1, 604, 932, .70], [folk(5), 0, 786, 926, .68], [folk(9), 0, 1140, 926, .68], [K.boss, 2, 1322, 932, .70], [folk(11), 0, 1506, 926, .68], [folk(13), 0, 1690, 930, .70], [K.on, 0, 330, 1016, .82], [K.cook, 0, 536, 1020, .82], [K.ming, 0, 744, 1018, .82], [K.saman, 0, 1186, 1018, .82], [K.coach, 0, 1396, 1020, .82], [folk(7), 0, 1612, 1018, .82]];
  /** ถือกับข้าวมาด้วยสองมือ */
  const BRING = { 8: 'skewers', 9: 'papaya', 10: 'mango', 11: 'omelette', 12: 'rice' }, bring = kind => ({ L: [-60, 120], R: [60, 120], armL: { pose: 'hold', dir: .35, bend: 1 }, armR: { pose: 'hold', dir: 2.8, bend: -1 }, carry: (c, A) => at(c, A.chest[0], A.chest[1] + 114, c => G.dish(c, kind), 0, .70) });
  function town(c, t, f = () => ({})) { TOWN.forEach(([k, b, x, y, z], i) => { const o = { t: t + i * 1.7, smile: .55, look: [clamp((960 - x) / 700, -.7, .7), .1], turn: clamp((960 - x) / 1500, -.4, .4), ...(BRING[i] ? bring(BRING[i]) : {}), ...f(i, x) }; at(c, x, y, c => k === K.boss ? K.boss(c, b, o) : k(c, i === 13 ? { ...o, L: [-86, 150], R: [86, 150], armL: { pose: 'hold', dir: .3, bend: 1 }, armR: { pose: 'hold', dir: 2.8, bend: -1 }, carry: c => at(c, 0, -330, c => G.jackfruit(c), 0, .92) } : o), 0, z); if (i === 9 || i === 11) at(c, i === 9 ? 640 : 1090, 1034, c => K.kid(c, { t: t + i, wear: i === 9 ? K.wear.boy : K.wear.girl, smile: .6, look: [i === 9 ? .5 : -.5, -.2], ...f(20 + i, i === 9 ? 640 : 1090) }), 0, .74); }); }
  const boards = c => set(c, 'planks', c => { for (let i = 0; i < 9; i++) wood(c, i * 220 - 30, -40, 220, H + 80, i % 2 ? '#a5764f' : '#9a6a48', { up: true, seed: 50 + i, knots: 1 }); for (let i = 1; i < 9; i++) { c.fillStyle = 'rgba(46,20,12,.45)'; c.fillRect(i * 220 - 32, -40, 5, H + 80); } }, { s: 1.25 });
  /** ถุงเป็ดกับขวดเรือวางข้างกันบนชั้น */
  const pairUp = (c, x, y, z) => { at(c, x - 74 * z, y, c => G.duckpack(c), -.02, .72 * z); at(c, x + 62 * z, y, c => G.boatbottle(c), 0, .72 * z); };
  function roster(c, t, s, T) {
    const q = cue(s, T), n = i => q.line(i).t0 - .2, pick = q('คนที่จะเช่า').t0 + .1, open = q('แต่ร้านเปิดทุกวัน').t0 - .15, each = (n(3) - open) / 3, fishy = q('ปลามีหนวด').t0, brolly = q('ร่มหกขา').t0, own = q('เป็นบัญชีแผ่นแรก').t0 - .2, say = q('แต่วันไหนไม่ไหว').t0, wait = q('ยายมองหน้าทุกคน').t0 - .2, land = q('ก็เลยมีที่ลง').t0 + .15;
    const keep = f => (c, t, k) => cam(c, k, [960, 540, 1], [960, 534, 1.04], c => { shop(c, 5); f(c); counter(c); });
    shots(c, t, s, [
      [s.t0, 0, (c, t, k) => cam(c, k, [960, 540, 1], [970, 532, 1.05], c => {      // เช้าวันจันทร์ โทรศัพท์เรื่องเช่าร้าน
        const g = ease(prog(t, pick, .7)); seat(c, t, { mode: 'day', at: [960, 410, 1.7], pose: { ...SHORT, tired: .2, smile: to(t, .3, [pick + .6, .15, .6]), look: [to(t, .8, [pick + .5, .1, .5]), to(t, .8, [pick + .5, .1, .5])], nod: to(t, .4, [pick + .4, .05, .6]), L: [-120, 188], R: [lerp(126, 66, g), lerp(180, -58, g)], armR: { pose: g > .05 ? 'hold' : 'rest', dir: lerp(1.8, -1.9, g) }, front: g > .4 ? 'r' : '', hold: g > .05 ? { r: c => at(c, 0, 0, CALL.hold.r, lerp(3.6, 0, g)) } : undefined }, desk: c => { at(c, 660, 912, c => contract(c), -.05, .62, .24); if (g <= .05) { at(c, 1190, 900, c => G.mobile(c, (c, w, h) => { c.fillStyle = '#cfe0d8'; c.fillRect(-w / 2, -h / 2, w, h); }, 1), 1.5, .62, .42); glow(c, 1190, 896, 150, '#dff0ea', .20 + .16 * Math.sin(t * 9)); } } });
      })],
      [n(1), 0, (c, t, k) => cam(c, k, [960, 540, 1], [960, 530, 1.04], c => { inside(c, 'day', 1, 7); near(c, 'PRAE', 950, 490, 2.1, talk(T, 'แพร', t, { ...SHORT, ...CALL, smile: .55, raise: .2, tired: .15, look: [to(t, .1, [q('ร้านนี้ไม่ว่าง').t0, .5, .4]), .05], turn: to(t, -.1, [q('ร้านนี้ไม่ว่าง').t0, .1, .6]) })); })],
      [n(2), .4, (c, t, k) => cam(c, k, [1080, 560, 1.22], [1100, 556, 1.27], c => {      // ยายพักขา เพื่อนบ้านวาดรูปเต็มเฝือก
        ward(c, 0, 2); bedTable(c, 1790, 800, 0); bedside(c, { t, turn: -.3, look: [-.5, .5], smile: .65, L: [-96, 158], R: [40, 168], armL: { dir: 1.2 }, armR: { dir: 2.2 } }, null, 40); shape(c, curve([[700, 700], [900, 652], [1010, 660], [1040, 724], [960, 772], [720, 778]]), '#f7f4e8', { tex: .6, edge: .26, shadow: [6, 9, 12, .4], sun: [-1, -1, .2], seed: 6 }); shape(c, K.tube([[1130, 742], [960, 712], [812, 684]], [46, 44, 40], 2), '#f4f1e4', { tex: .6, edge: .3, seed: 7, sun: [-.4, -1, .24], shadow: [5, 9, 10, .34] }); shape(c, K.tube([[812, 700], [796, 650], [792, 606]], [42, 34, 26], 2), '#f4f1e4', { tex: .6, edge: .3, seed: 8 }); for (let i = 0; i < 4; i++) shape(c, oval(772 + i * 13, 584 - (i === 0 ? 4 : 0), i ? 8 : 11, i ? 11 : 14), '#e2ad83', { tex: .4, edge: .3, seed: 9 + i }); for (const [x, y, k, r] of [[884, 700, 'fish', .17], [958, 712, 'flower', .2], [1028, 726, 'umbrella', .19], [1088, 738, 'star', .18]]) at(c, x, y, c => G.draw(c, k, 0, { pen: { color: ['#3b5f92', '#b8452f', '#4d7a4a', '#a3702a'][(x | 0) % 4], w: 12, pass: 1 } }), r, .17);
      })],
      [open, .4, keep(c => near(c, 'COACH', 960, 392, 1.62, { t, smile: .5, look: [.5 * Math.sin(t * 1.3), .2], turn: .12 * Math.sin(t * .9), ...ARMS.cross }))],
      [open + each, .4, keep(c => { const w = Math.sin(t * 6); at(c, 960, 1352, c => K.boss(c, 0, { t, bust: 1, noShadow: 1, smile: .55, nod: .35, look: [-.2, .9], L: [-44, 128], R: [38 + 14 * w, 116 + 8 * Math.cos(t * 6)], armL: { pose: 'hold', dir: .2 }, armR: { pose: 'hold', dir: 2.8 }, hold: { l: c => at(c, 24, 26, c => L.jar(c, 0, 24, 74, 104, '#d9a441')), r: c => shape(c, curve([[-22, -16], [6, -20], [24, 2], [12, 28], [-16, 24]]), '#e9e2cc', { tex: .5, edge: .3 }) } }), 0, 1.5); })],
      [open + 2 * each, .4, keep(c => { near(c, 'KID', 770, 520, 1.6, { t, smile: .7, wear: K.wear.boy, raise: .3, look: [.4, 0] }, K.kid); near(c, 'KID', 1130, 540, 1.55, { t: t + 2, smile: .75, wear: K.wear.girl, look: [-.5, 0], turn: -.15 }, K.kid); })],
      [n(3), 0, (c, t, k) => cam(c, k, [960, 540, 1], [970, 534, 1.04], c => {      // ถุงเป็ดอยู่ไหนเนี่ย
        shop(c, 3); G.put(c, 780, 512, 420, 20, '#8a5a3c', 3, { shadow: [4, 8, 9, .4], dir: 0 }); pairUp(c, 990, 422, 1.0); const a = q.line(4).t0; near(c, 'MING', 590, 400, 1.62, talk(T, 'ลุงมิ่ง', t, { wear: { apron: '#e8b85a', upper: K.plain, kind: 'shirt' }, smile: .05, worry: to(t, .5, [a + .5, 0, .4]), turn: to(t, -.4, [a + .15, .55, .4]), look: [to(t, -.9, [n(3) + .7, .2, .4], [n(3) + 1.0, -.6, .3], [a + .1, .95, .3]), to(t, -.3, [a + .1, .15, .3])], raise: to(t, .2, [a + .3, .7, .3]), R: [58, -46], front: 'r', armR: { pose: 'point', dir: -2.2 } })); near(c, 'ON', 1400, 400, 1.62, talk(T, 'น้าอร', t, { smile: .75, turn: -.4, look: [-.8, .1], L: [lerp(-70, -150, ease(prog(t, a - .15, .35))), lerp(206, 10, ease(prog(t, a - .15, .35)))], armL: { pose: 'point', dir: lerp(1.6, 3.2, ease(prog(t, a - .15, .35))) } })); counter(c);
      })],
      [n(5), 0, (c, t, k) => cam(c, k, [960, 540, 1], [960, 536, 1.05], c => { boards(c); at(c, 960, 542, c => sheet(c, t), -.006, 1.0); })],
      [fishy - .3, .5, (c, t, k) => cam(c, k, [500, 330, 2.05], [540, 330, 2.13], c => { boards(c); at(c, 960, 542, c => sheet(c, t, d => d ? hump(t, brolly - .1, .3, 1.3, .3) : hump(t, fishy - .1, .3, 1.1, .4)), -.006, 1.0); })],
      [own, .4, (c, t, k) => cam(c, k, [960, 540, 1], [960, 530, 1.05], c => {      // ยายถือแผ่นเดียวกัน อ่านเองทีละรูป
        ward(c, 0, 7); pillow(c); const f = (t - own) * .34, p = clamp(f), o = { t, ...GOWN, smile: to(t, .35, [q('ที่ยายอ่านออกเอง').t0 + .2, .8, 1]), nod: .5, look: [lerp(-.8, .8, ease(p)), .85], raise: .35, mouth: Math.sin(t * 5) > .2 && t < q('ที่ยายอ่านออกเอง').t0 + .6 ? [11, 4, 0] : undefined }; near(c, 'IM', 960, 372, 1.95, { ...o, L: [-138, 124], R: [138, 124] }); at(c, 960, 836, c => { c.drawImage(P.layer('sheetback', 1580, 1060, c => { c.translate(790, 530); G.put(c, -750, -490, 1500, 980, '#f3ebd3', 5, { shadow: [10, 16, 20, .4], tex: .3, edge: .2, seed: 9 }); c.globalAlpha = .20; WEEK.forEach(([col], d) => { c.fillStyle = col; c.fillRect(-cell(d, 0)[0] - 92, -444, 184, 898); }); c.globalAlpha = .16; c.scale(-1, 1); WEEK.forEach((w, d) => w[1].forEach((m, r) => at(c, ...cell(d, r), c => G.draw(c, m, 0, { seed: d * 17 + r * 5, pen: { color: '#3c4a63', w: 7, pass: 1 } }), 0, .4))); }), -790, -530); }, .01, .46); for (const e of [-1, 1]) K.hand(c, [960 + e * 338, 790], e < 0 ? .1 : Math.PI - .1, '#e2ad83', 'hold', e, 1.7);
      })],
      [n(6), .5, (c, t, k) => cam(c, k, [960, 540, 1], [975, 532, 1.05], c => {      // ที่ทำงาน แบ่งแฟ้มให้เพื่อนได้แล้ว
        set(c, 'office', L.office, { s: 1.25, blur: 4 }); const g = ease(prog(t, say + .1, 1.0)), x = lerp(690, 1290, g), y = 742 - 96 * Math.sin(Math.PI * g), mate = { t: t + 3, wear: { top: '#7f9ab5', print: null, apron: null, kind: 'shirt' }, smile: to(t, .3, [say + .5, .75, .5]), look: [to(t, 0, [say - .1, -.7, .4]), to(t, .8, [say - .1, 0, .4])], turn: to(t, 0, [say - .1, -.3, .5]), nod: to(t, .3, [say + .9, .5, .3], [say + 1.2, 0, .4]) }, me = { t, ...SHORT, smile: to(t, .25, [say + .4, .7, .5]), look: [to(t, 0, [say - .3, .75, .4]), to(t, .8, [say - .3, 0, .4])], turn: to(t, 0, [say - .3, .35, .5]), nod: to(t, .3, [say - .3, 0, .5]) }; near(c, 'PRAE', 640, 420, 1.45, { ...me, noArms: 1 }); at(c, 1310, 1256, c => K.folk(c, 3, { ...mate, bust: 1, noShadow: 1, noArms: 1 }), 0, 1.45); L.officeDesk(c, 800, -200, 2200); at(c, 420, 812, c => G.folders(c, 4, 4)); at(c, 1010, 806, c => { G.dish(c, 'rice', 1.0); }); at(c, 1150, 806, c => G.glass(c, 88)); at(c, x, y + 66, c => G.folders(c, 5, 2)); near(c, 'PRAE', 640, 420, 1.45, { ...me, only: 'arms', L: [-74, 172], R: [lerp(60, 168, g), 172], armL: { dir: .5 }, armR: { dir: lerp(2.5, .2, g) } }); at(c, 1310, 1256, c => K.folk(c, 3, { ...mate, bust: 1, noShadow: 1, only: 'arms', L: [lerp(-74, -58, g), 172], R: [74, 172], armL: { dir: .5 }, armR: { dir: 2.6 } }), 0, 1.45);
      })],
      [n(7), .6, (c, t, k) => cam(c, k, [960, 560, 1.03], [960, 552, 1.08], c => {      // ทั้งตลาดมายืนรอ
        front(c, t, { im: 0 }); town(c, t); at(c, 860, 1560, c => K.back.im(c, { t, L: [-60, 206], R: [96, 150], armR: { pose: 'hold', dir: 1.5 }, hold: { r: K.hold.cane } }), 0, 1.5); at(c, 1130, 1660, c => K.back.prae(c, { t, ...SHORT, tilt: -.03 }), 0, 1.5);
      })],
      [wait, 0, (c, t, k) => cam(c, k, [960, 540, 1], [960, 528, 1.05], c => { alley(c, 7); const a = q.line(8).t0; near(c, 'IM', 960, 510, 2.2, talk(T, 'ยาย', t, { look: [to(t, -.9, [wait + .3, .95, 2.0], [a - .35, 0, .4]), -.02], turn: to(t, -.22, [wait + .3, .22, 2.0], [a - .4, 0, .5]), smile: to(t, .15, [wait + 1.2, .5, 1.2], [a + .6, .75, .4]), worry: to(t, .3, [a - .2, 0, .5]), raise: to(t, .15, [a - .2, .4, .4]), tear: .34 * ease(prog(t, wait + .8, 1.6)) })); })],
      [n(9), 0, (c, t, k) => cam(c, k, [960, 640, 1.34], [960, 636, 1.38], c => { front(c, t, { im: 0 }); const a = q.line(9).t0, b = q.line(9).t1; town(c, t, i => { const d = .02 * (i % 4), on = t > a - .05 && t < b + .1; return { smile: .7, raise: .3, look: [0, .1], ...(on ? { mouth: K.lips(T, 'ทุกคน', t - d) } : {}) }; }); })],
      [n(10), .4, (c, t, k) => cam(c, k, [960, 550, 1.02], [960, 566, 1.07], c => {      // โต๊ะยาวหน้าร้าน เหลือที่ว่างตรงกลางพอดีขนุน
        alley(c, 5); const u = t - land, dn = ease(prog(t, land - .75, .75)), hop = u > 0 ? -9 * Math.exp(-u * 5) * Math.abs(Math.sin(u * 15)) : 0, eye = { smile: to(t, .5, [land + .15, .8, .4]), raise: to(t, .2, [land, .7, .25], [land + .7, .3, .5]) }, row = [['COACH', 170, 1.18], ['ON', 420, 1.18], ['IM', 672, 1.24], ['PRAE', 1246, 1.18, SHORT], ['MING', 1500, 1.18], ['COOK', 1748, 1.18]], sit = o => row.forEach(([w, x, z, p], i) => near(c, w, x, 372 + (w === 'IM' ? 34 : 0), z, { t: t + i * 1.3, ...p, ...eye, look: [clamp((960 - x) / 480, -.9, .9), .55], turn: clamp((960 - x) / 1300, -.5, .5), nod: .2, bust: 1, L: [-66, 188], R: [66, 188], ...o })), man = { t, smile: to(t, .3, [land + .2, .9, .4]), nod: lerp(.1, .55, dn), look: [0, .8], L: [-112, lerp(138, 196, dn)], R: [112, lerp(138, 196, dn)], armL: { pose: 'hold', dir: .5 }, armR: { pose: 'hold', dir: 2.6 }, bust: 1, noShadow: 1 };
        sit({ noArms: 1 }); at(c, 960, 372 + 600 * 1.22, c => K.folk(c, 7, { ...man, noArms: 1 }), 0, 1.22); set(c, 'feast', c => { shade(c, [[-60, 640], [W + 60, 640], [W + 60, 664], [-60, 664]], .4, 14); wood(c, -80, 656, W + 160, 300, '#b98a5c', { seed: 33 }); L.fill(c, -80, 656, W + 160, 300, [[0, 'rgba(60,28,18,.24)'], [1, 'rgba(255,232,190,.14)']]); c.fillStyle = 'rgba(255,232,190,.5)'; c.fillRect(-80, 954, W + 160, 6); wood(c, -80, 958, W + 160, 60, '#946a45', { seed: 34 }); L.planks(c, -80, 1018, W + 160, 120, '#6d4a32', 8, 33); shade(c, [[-80, 1016], [W + 80, 1016], [W + 80, 1050], [-80, 1050]], .6, 12); }, { s: 1.25 });
        const D = [['rice', 170, 730, .92], ['skewers', 420, 726, .96], ['soup', 640, 740, .9], ['veg', 1280, 736, .92], ['mango', 1500, 730, .92], ['papaya', 1748, 736, .94], ['fishcurry', 250, 868, 1.28], ['omelette', 560, 878, 1.28], ['papaya', 1370, 880, 1.26], ['fishcurry', 1690, 868, 1.28]]; D.forEach(([m, x, y, z], i) => at(c, x, y + hop * (1 - Math.abs(x - 960) / 1400) * (.7 + .3 * (i % 2)), c => G.dish(c, m), 0, z)); at(c, 960, lerp(668, 826, dn) + hop * .4, c => G.jackfruit(c), lerp(1.12, 1.42, dn), 1.34); sit({ only: 'arms' }); at(c, 960, 372 + 600 * 1.22, c => K.folk(c, 7, { ...man, only: 'arms' }), 0, 1.22);
      })],
    ], (c, t, a) => { if (a === n(6)) return; if (a < n(5) || a > n(6)) L.slats(c, t, .24, { slope: .2, gap: 330, th: 190 }); glow(c, 200, 0, 1250, '#ffd58c', .20); }); end(c);
  }

  // ================= 20 ป้ายแรกในรอบสี่สิบเอ็ดปี =================
  const SIGN = c => at(c, 960, 130, c => G.board(c, 1420, 560, ['ร้านยายอิ่ม', 'ยังเชื่ออยู่'], 156), -.006, .42);
  function sign(c, t, s, T) {
    const q = cue(s, T), n = i => q.line(i).t0 - .2, up = { nod: -.45, look: [0, -.95] };
    shots(c, t, s, [
      [s.t0, 0, (c, t, k) => cam(c, k, [960, 632, 1.24], [960, 616, 1.18], c => {      // เห็นแค่ขอบล่างของป้าย ทุกคนเงยหน้า
        front(c, t, { im: 0, sign: SIGN }); at(c, 1240, 1030, c => G.ladder(c, 640, 230)); at(c, 1240, 770, c => K.back.folk(c, 14, { t, full: 1, L: [-88, -70], R: [88, -70], armL: { pose: 'hold', dir: -1.4 }, armR: { pose: 'hold', dir: -1.7 }, lean: .02 * Math.sin(t * .9) }), 0, .92); at(c, 1470, 1034, c => K.ming(c, { t, smile: .5, turn: -.3, ...up, look: [-.4, -.9], L: [-128, 60], armL: { pose: 'hold', dir: 3.1 } }), 0, .96); at(c, 640, 1056, c => K.back.im(c, { t, full: 1, tilt: -.03, R: [92, 146], armR: { pose: 'hold', dir: 1.5 }, hold: { r: K.hold.cane } }), 0, 1.02); at(c, 420, 1050, c => K.back.prae(c, { t, full: 1, ...SHORT, tilt: .05 }), 0, .98);
      })],
      [n(1), 0, (c, t, k) => cam(c, k, [960, 540, 1], [960, 530, 1.04], c => { alley(c, 7); near(c, 'IM', 960, 520, 2.2, talk(T, 'ยาย', t, { smile: .4, raise: .5, ...up, look: [to(t, 0, [q('ยายลืมแว่น').t0, -.7, .5]), to(t, -.95, [q('ยายลืมแว่น').t0, -.1, .5])], nod: to(t, -.4, [q('ยายลืมแว่น').t0, 0, .5]), turn: to(t, 0, [q('ยายลืมแว่น').t0, -.25, .5]) })); })],
      [n(2), 0, (c, t, k) => cam(c, k, [960, 540, 1], [960, 536, 1.05], c => {      // ป้าย
        set(c, 'signwall', c => { for (let i = 0; i < 9; i++) wood(c, i * 220 - 30, 420, 220, 700, i % 2 ? '#8a5a40' : '#9c6c4a', { up: true, seed: 40 + i }); for (let i = 1; i < 9; i++) { c.fillStyle = 'rgba(46,20,12,.5)'; c.fillRect(i * 220 - 32, 420, 6, 700); } L.fill(c, -40, -40, W + 80, 480, '#a9a593'); L.zinc(c, -40, -40, W + 80, 470, '#aba792', 24, 5, 40); wood(c, -40, 424, W + 80, 44, '#6d452f', { seed: 72 }); shade(c, [[-40, 466], [W + 40, 466], [W + 40, 620], [-40, 620]], .5, 26); }, { s: 1.25 }); at(c, 960, 545, c => G.board(c, 1420, 560, ['ร้านยายอิ่ม', 'ยังเชื่ออยู่'], 156), -.006);
      })],
      [n(3), 0, (c, t, k) => cam(c, k, [960, 540, 1], [960, 526, 1.07], c => { alley(c, 7); const a = q.line(4).t0; near(c, 'PRAE', 1290, 420, 1.62, { t, ...SHORT, smile: .5, turn: -.35, look: [-.7, .1] }); near(c, 'IM', 730, 500, 1.95, talk(T, 'ยาย', t, { ...up, smile: to(t, .2, [n(3) + 1.0, .55, 1.4]), raise: .5, tear: .5 * ease(prog(t, n(3) + .6, 1.8)), nod: to(t, -.45, [a + .2, -.2, 1]), look: [0, to(t, -.95, [a + 1.0, -.4, .6])] })); })],
    ]); L.slats(c, t, .30, { slope: .18, gap: 330, th: 190 }); glow(c, 1650, 40, 1300, '#ffc27a', .24); end(c);
  }

  // ================= 21 สมุดเล่มใหม่ =================
  const FULL = [...PAGES, { name: 'eggs', marks: 2, sun: 1 }, { name: 'scissors', marks: 1, sun: 1, s: .95 }, { name: 'suitcase', marks: 52, sun: 1, pen: { color: '#3b5f92', w: 5.4 } }];
  /** สมุดเล่มใหม่: ปกสีอิฐ กระดาษขาวกว่า · draw วาดหัวยายถึงไหน, marks กี่ขีด, last ขีดสุดท้าย 0-1 */
  function fresh(c, t, o = {}) {
    c.drawImage(P.layer('fresh', 960, 700, c => { c.translate(480, 350); G.put(c, -452, -314, 904, 628, '#94432e', 12, { shadow: [12, 16, 20, .44], tex: .8 }); G.put(c, -14, -314, 28, 628, '#7a3424', 3); for (const k of [-1, 1]) { G.put(c, k < 0 ? -438 : 4, -298, 434, 596, '#f8f1de', 5, { tex: .24, edge: .16, seed: 6 }); for (let y = -224; y < 280; y += 38) pencil(c, seg(k < 0 ? -430 : 10, y, k < 0 ? -12 : 430, y), { color: '#9fb4bd', w: 1.3, a: .5, wob: .4, pass: 1 }); } const g = c.createLinearGradient(-60, 0, 60, 0); g.addColorStop(0, 'rgba(70,38,24,0)'); g.addColorStop(.5, 'rgba(70,38,24,.34)'); g.addColorStop(1, 'rgba(70,38,24,0)'); c.fillStyle = g; c.fillRect(-60, -298, 120, 596); }), -480, -350);
    at(c, 220, -92, c => G.draw(c, 'head', t, { seed: 5, to: o.draw ?? 1 }), 0, .96); const m = o.marks ?? 0; if (m) at(c, 220 - (m - 1) * 17, 118, c => G.tally(c, m, t, { len: 52, gap: 34, to: (m - 1 + (o.last ?? 1)) / m }));
  }
  /** เย็นวันอาทิตย์ แพรนั่งเก้าอี้ยาย ยายนั่งข้างๆ จานข้าวยังไม่ได้แตะ */
  function supper(c, t, me, yai, o = {}) {
    inside(c, 'evening', 1, 4); const A = { t, ...SHORT, sit: 170, L: [-70, 190], R: [70, 190], armL: { dir: 1 }, armR: { dir: 2.1 }, ...me }, B = { t, sit: 150, L: [-74, 180], R: [66, 184], armL: { dir: 1 }, armR: { dir: 2.2 }, ...yai }; near(c, 'PRAE', 640, 410, 1.62, { ...A, noArms: 1 }); near(c, 'IM', 1290, 440, 1.62, { ...B, noArms: 1 }); deep(c, 806, 960); at(c, 640, 932, c => { c.save(); G.lying(c, 1, 210, 64, ['#94432e', '#94432e']); c.restore(); }); at(c, o.px ?? 1130, 880, c => G.dish(c, 'rice', 1), 0, 1.06); if (!o.spoon) at(c, (o.px ?? 1130) + 49.3, 865, G.spoon, .06); at(c, 1610, 886, c => G.dish(c, 'fishcurry'), 0, .96); at(c, 1450, 852, c => G.glass(c, 84)); near(c, 'PRAE', 640, 410, 1.62, { ...A, only: 'arms' }); near(c, 'IM', 1290, 440, 1.62, { ...B, only: 'arms' });
  }
  function newbook(c, t, s, T) {
    const q = cue(s, T), n = i => q.line(i).t0 - .2, keepIt = q('แพรเก็บมันไว้').t0 - .35, shut = q.cue('เสียง', 'ลิ้นชักปิด'), rim = q('เป็นรูปแว่นตา').t0 - .1, now = q('ตอนนี้มีอยู่แล้ว').t0 - .2, tick = q.cue('เสียง', 'ขีด'), song = q.cue('เพลง', 'ปิดท้าย'), last = song + 1.95;
    shots(c, t, s, [
      [s.t0, 0, (c, t, k) => cam(c, k, [960, 540, 1], [980, 545, 1.05], c => { desk(c, '#8f6244', 9); let p = 1; for (let i = 0; i < 8; i++) p += ease(prog(t, s.t0 + .7 + i * .42, .40)); notebook(c, t, p >= 8.999 ? 9 : p, FULL, 950, 545, 1.42, { act: 0 }, .01); })],
      [keepIt, .4, (c, t, k) => {      // เก็บสมุดเล่มเก่าลงลิ้นชัก
        const put = ease(prog(t, keepIt + .1, .9)), sl = ease(prog(t, shut, .62)), off = ease(prog(t, keepIt + .95, .75)); cam(c, k, [960, 540, 1.02], [960, 536, 1.05], c => { L.drawer(c, t, 1 - sl, 'closing', c => { at(c, 372, 236, G.radio, -.07, .86); at(c, 356, 772, G.letter, .12, .94); at(c, 1612, 236, c => G.spool(c, C.brick), -.3, 1); at(c, 1650, 474, c => G.button(c, 25, '#d9b36a')); at(c, 1566, 806, c => G.button(c, 19, C.teal)); at(c, 1686, 700, c => G.button(c, 21, '#efe0ba')); at(c, 1480, 820, G.key, -.24, .95); }, c => { const x = lerp(1120, 960, put), y = lerp(760, 520, put); c.save(); c.shadowColor = 'rgba(26,8,6,.5)'; c.shadowBlur = lerp(50, 16, put); c.shadowOffsetX = lerp(40, 8, put); c.shadowOffsetY = lerp(50, 10, put); at(c, x, y, c => G.book(c), lerp(.10, .02, put), lerp(1.16, 1.0, put)); c.restore(); if (off < 1) at(c, x + 190 + 420 * off, y + 250 + 420 * off, c => K.flat(c, 'PRAE', { sleeve: '#f0e6cf' }), -.5, 1.5); }); }); L.slats(c, t, .34);
      }],
      [n(1), .5, (c, t, k) => cam(c, k, [960, 540, 1.0], [1010, 520, 1.10], c => {      // หน้าแรกของเล่มใหม่ แพรวาดหัวยายที่มีแว่นคาอยู่
        desk(c); const x = 720, y = 560, z = 1.42, zd = z * .96, O = [x + 220 * z, y - 92 * z], pt = (a, b) => [O[0] + zd * a, O[1] + zd * b], el = (cx, cy, rx, ry) => k => { const a = k * TAU; return pt(cx + rx * Math.cos(a), cy + ry * Math.sin(a)); }, sg = (a, b, d, e) => k => pt(lerp(a, d, k), lerp(b, e, k)), S = [[rim, .55, el(-36, -44, 31, 25)], [rim + .7, .55, el(36, -46, 31, 25)], [rim + 1.35, .12, sg(-6, -48, 6, -48)], [rim + 1.6, .16, sg(-66, -42, -88, -20)], [rim + 1.9, .16, sg(66, -44, 90, -22)]], done = (6 + S.reduce((a, [q0, d]) => a + prog(t, q0, d), 0)) / 11; at(c, x, y, c => fresh(c, t, { draw: done }), .008, z); hand(c, t, S, c => K.writer(c, 'PRAE', { sleeve: '#f0e6cf', long: 240 }), 240);
      })],
      [now, .6, (c, t, k) => cam(c, ease(k), [1000, 540, 1.10], [1030, 620, 1.34], c => { desk(c); at(c, 720, 560, c => fresh(c, t, { marks: 3 }), .008, 1.42); })],
      [n(2), .4, (c, t, k) => cam(c, k, [960, 540, 1], [965, 534, 1.05], c => { const a = q.line(3).t0; supper(c, t, talk(T, 'แพร', t, { smile: .45, turn: .4, look: [.8, .1], raise: to(t, .15, [a + .5, .7, .4]) }), talk(T, 'ยาย', t, { turn: to(t, .0, [a - .15, .42, .5]), look: [to(t, -.4, [a - .2, .9, .4]), to(t, .1, [a - .2, -.55, .4])], smile: .35, raise: .3 })); })],
      [tick - .75, 0, (c, t, k) => cam(c, k, [1030, 620, 1.34], [1040, 626, 1.40], c => { desk(c); const x = 720, y = 560, z = 1.42, p = prog(t, tick, .22), X = x + z * (220 - 51 + 102 + 1), Y = y + z * 119; at(c, x, y, c => fresh(c, t, { marks: 4, last: p }), 0, z); hand(c, t, [[tick, .22, k => [X, Y + z * 52 * k]]], c => K.writer(c, 'PRAE', { sleeve: '#f0e6cf', long: 240 }), 240); })],
      [song - .35, .6, (c, t, k) => cam(c, k, [960, 540, 1.03], [985, 538, 1.08], c => {      // จานเลื่อนมาตรงหน้า ยายยอมกินจนได้
        const g = ease(prog(t, song - .05, .7)), h = ease(prog(t, song + .75, .6)), e = h * (.5 + .5 * Math.sin((t - song - 1.1) * 3)); supper(c, t, { smile: .7, turn: .4, look: [.8, .3], R: [lerp(70, 210, hump(t, song - .3, .45, .4, .6)), 188], armR: { dir: lerp(2.1, .2, hump(t, song - .3, .45, .4, .6)) } }, { turn: to(t, .42, [song + .5, -.05, .6]), look: [to(t, .9, [song + .2, -.2, .5]), to(t, -.5, [song + .3, .8, .5])], smile: to(t, .3, [song + .6, .75, .6]), R: [lerp(66, 40, h), lerp(184, lerp(150, 60, e), h)], armR: { pose: h > .1 ? 'hold' : 'rest', dir: lerp(2.2, 3.3, h) }, hold: h > .1 ? { r: c => at(c, -44, 0, c => G.spoon(c), .06, .62) } : undefined }, { px: lerp(1130, 1270, g), spoon: h > .1 });
      })],
      [last, .9, (c, t, k) => cam(c, k, [960, 492, 1.10], [960, 540, 1], c => { front(c, t, { im: { smile: .6, turn: .2, look: [.5, 0] }, sign: c => at(c, 0, 16, SIGN) }); at(c, 1090, 862, c => K.prae(c, { t, bust: 1, ...SHORT, smile: .6, turn: -.25, look: [-.6, 0], ...ARMS.lap }), 0, .60); at(c, 425, 310, c => cabinetSmall(c), 0, .5); wash(c, '#7d6f96', .38); glow(c, 960, 520, 860, '#ffb95e', .62); glow(c, 960, 130, 560, '#ffd9a0', .34); })],
    ], (c, t, a) => { if (a >= n(2) && a < last) { L.slats(c, t, .42, { slope: .24, gap: 260, th: 140 }); glow(c, 1600, 60, 1300, '#ff9e4f', .20); } }); end(c); const f = ease(prog(t, s.t1 - 1.75, 1.6)); if (f > 0) { c.save(); c.setTransform(1, 0, 0, 1, 0, 0); c.fillStyle = `rgba(22,12,14,${f})`; c.fillRect(0, 0, W, H); c.restore(); }
  }

  return { drawer, market, im, duck, office, fall, ledger: ledgerScene, rule, pier: pierScene, umbrella, round, barber, glasses, six, suitcase, marks, ward: wardScene, read, roster, sign, newbook };
})();
