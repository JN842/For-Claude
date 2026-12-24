// ภาพจริงของตอนที่ 1 "สมุดที่ไม่เคยทวงใคร" · หนึ่งฟังก์ชันต่อหนึ่งฉาก: (c, t, s, T)
// เวลาทุกอย่างอ่านจากเสียงพูด: q('คำในบท').t0 · ห้ามใส่วินาทีเป็นตัวเลข จะได้แก้บทแล้วภาพตามเอง
const Scenes = (() => {
  const { C, TAU, lerp, clamp, ease, prog, noise, at, glow, dust, finish, shade, wood, shape, pencil, seg, curve, box, oval } = P, { cue, shots, cam, set, to, hump, talk, speaking, wash, past, lamp } = Film;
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
    const sign = i => (c, t, k) => cam(c, k, [960, 540, 1], [960, 520, 1.03], c => {
      set(c, 'rival' + i, c => { L.rival(c, i); at(c, 960, 330, c => G.notice(c, L.HOUSE[i].sign, 900, 340, '#f3e8c8', '#a03c28', 104), [-.012, .014, -.008][i]); }, { s: 1.25 });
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
      [s.t0, 0, (c, t, k) => cam(c, k, [960, 560, 1], [1010, 520, 1.06], c => { shop(c); const w = Math.sin(t * 1.7) * 60; yai(c, 1060, 452, 1.46, { smile: .75, turn: to(t, .3, [q('ทนไม่ได้').t0, -.4, .9]), look: [to(t, .4, [q('ทนไม่ได้').t0, -.9, .6]), 0], L: [-26, 128], R: [96 + w * .5, 118], armL: { dir: .5 }, armR: { dir: 1.2 } }); cabinet(c); at(c, 1060 + 140 + w * .73, 712, c => shape(c, curve([[-46, -6], [-20, -20], [20, -18], [48, -4], [40, 6], [-40, 6]]), '#d98d7a', { tex: .6, edge: .3, seed: 4 })); })],
      [n(1), 0, (c, t, k) => two(c, k, { look: [-.6, .3] }, { nod: .2, R: [118, 92], armR: { pose: 'hold', dir: -.3 }, hold: { r: c => { G.egg(c, 6, -22, .72, .2); G.egg(c, 34, -20, .72, -.2); } }, L: [-74, 200] })],
      [n(2), 0, (c, t, k) => face(c, k, c => yai(c, 980, 520, 2.25, { turn: -.25, look: [-.5, .1], smile: .55, raise: .5 }))],
      [n(3), 0, (c, t, k) => face(c, k, c => tong(c, 940, 520, 2.1, { turn: .2, nod: to(t, .1, [q('เงินผม').t0, .75, .6]), look: [to(t, .5, [q('เงินผม').t0, -.6, .5]), .5], worry: .75, smile: -.1, tilt: .03 }))],
      [n(4), 0, (c, t, k) => face(c, k, c => yai(c, 980, 520, 2.25, { turn: -.22, look: [-.4, .1], smile: to(t, .1, [q.line(4).t1 - .1, .6, .5]), raise: to(t, 0, [q('ว่าเงินออก').t0, .9, .4]), nod: .15 }))],
      [push, 0, (c, t, k) => cam(c, k, [980, 540, 1], [930, 546, 1.05], c => {      // ดันถุงไข่ไปให้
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
      [s.t0, 0, (c, t, k) => cam(c, k, [900, 540, 1.05], [860, 500, 1.11], c => {      // ปีนลังหยิบของ
        shop(c); const g = q('เป็นคนหยิบของ').t0, r = ease(prog(t, g - 1.6, 1.3)), b = ease(prog(t, g, 1)), y = 900; at(c, 800, y, c => G.crate(c, 300, 128)); at(c, 800, y - 128, c => K.back.kid(c, { t, full: 1, tilt: .05, lean: .03 * r, L: [-34, lerp(120, 96, r)], R: [lerp(60, 46, r), lerp(100, -124, r) + 70 * b], armR: { pose: 'hold', dir: -1.5 }, hold: r > .9 ? { r: c => at(c, 6, -46, c => G.duckpack(c), 0, .42) } : undefined }), 0, 1.12);
      })],
      [n(1), 0, (c, t, k) => face(c, k, c => { yai(c, 980, 500, 2.2, { turn: -.4, look: [-.7, -.2], raise: .3 }); })],
      [n(2), 0, (c, t, k) => face(c, k, c => prae(c, 960, 430, 2.35, { turn: .12, look: [.4, 0], smile: -.1, raise: to(t, 0, [q('นี่มัน').t0, .8, .4]), L: [-64, 78], R: [64, 78], armL: { pose: 'hold', dir: .1, bend: 1 }, armR: { pose: 'hold', dir: 3.04, bend: -1 }, carry: (c, A) => at(c, 0, -208, c => G.duckpack(c), 0, .70) }))],
      [n(3), 0, (c, t, k) => face(c, k, c => { yai(c, 980, 500, 2.2, { turn: -.3, look: [-.5, .1], smile: .8 }); })],
      [n(4), .35, (c, t, k) => cam(c, k, [960, 560, 1], [980, 572, 1.05], c => {      // วางขวดเรือข้างถุงเป็ด
        shop(c, 5); const a = n(4) + .5, m = ease(prog(t, a, 1.1)); near(c, 'KID', 1010, 400, 1.9, talk(T, kid, t, { smile: to(t, .2, [q('ก็แปลออกเอง').t0, .8, .5]), look: [to(t, .2, [a + 2, 0, .4]), to(t, .9, [q('อยู่กับยาย').t0 + .4, 0, .4])], nod: to(t, .5, [q('อยู่กับยาย').t0 + .4, 0, .5]), R: [lerp(74, 104, m), lerp(70, 116, m)], armR: { pose: 'hold', dir: .2 }, L: [-52, 150], armL: { dir: 1.4 } }), K.kid);
        counter(c); at(c, 640, 804, c => G.duckpack(c), -.02, 1.36); at(c, lerp(1290, 1330, m), lerp(640, 838, m), c => G.boatbottle(c), .02 * (1 - m), 1.42);
      })],
    ]); else {
      const read = (c, near2, o = {}) => {};      // เด็กนั่งฝั่งตรงข้าม หนังสือพิมพ์อยู่กลางโต๊ะ ยายหันหลังให้คนดู
      const scene = (z, x, y, o = {}) => (c, t, k) => cam(c, k, [x, y, z], [o.x ?? x, o.y ?? y, z * (o.in ?? 1.03)], c => {
        const g = q('แว่นก็อยู่บนหัว'), pt = hump(t, g.t0 - .1, .4, g.t1 - g.t0 - .2, .5), touch = hump(t, q('อ้าว').t0 + .1, .5, 1.0, .7), reads = t > n(5) && t < n(6) || t > q('อ่านต่อสิ').t1;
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
        [n(9), .6, scene(1.06, 960, 548, { in: .945 })],
      ]);
    } past(c, t < night ? 1 : .62); end(c);
  }

  // ================= 5 ออฟฟิศ =================
  function office(c, t, s, T) {
    const q = cue(s, T), call = q.line(2).t0 - .5, crack = q.cue('เสียง', 'แกรก'), cup = q('ส่วนบนโต๊ะ').t0 - .3;
    const back = (c, b = 0) => set(c, 'office', L.office, { blur: b, s: 1.25 }), her = (c, x, y, z, o) => near(c, 'PRAE', x, y, z, talk(T, 'แพร', t, { tired: 1, smile: 0, ...o }));
    const things = c => { L.officeDesk(c); at(c, 470, 828, c => G.folders(c, 9, 2)); at(c, 690, 828, c => G.folders(c, 5, 4)); at(c, 1500, 830, c => G.desklamp(c), 0, 1.24); at(c, 1330, 756, G.noodles, 0, .84); };
    shots(c, t, s, [
      [s.t0, 0, (c, t, k) => cam(c, k, [960, 500, 1], [960, 516, 1.06], c => { back(c); her(c, 960, 566, 1.16, { look: [.2 * noise(t * .6, 1), .7], nod: .35, L: [-70, 150], R: [70, 150] }); set(c, 'office-desk', things); at(c, 960, 834, c => G.laptop(c), 0, .72); glow(c, 960, 640, 330, '#cfe0ee', .20); glow(c, 1500, 720, 420, '#ffd79a', .26); })],
      [q('งานจะยุ่ง').t0 - .25, .5, (c, t, k) => cam(c, k, [960, 540, 1], [1000, 545, 1.05], c => {      // โต๊ะมองจากข้างบน มือถือเตือนหกโมงเย็น
        const on = ease(prog(t, q('หกโมงเย็น').t0 - .5, .4)), h = ease(prog(t, q('โทรหายาย').t0 - .25, 1)); set(c, 'work', c => { wood(c, 0, 0, W, H, '#b9a27e', { seed: 8, knots: 1 }); at(c, 330, 420, c => { for (let i = 0; i < 4; i++) at(c, i * 9 - 10, i * -7, c => G.put(c, -230, -300, 460, 600, ['#c9a15a', '#7f9a90', '#b5674e', '#e9e0ca'][i], 5, { shadow: [9, 13, 16, .4] }), [.05, -.03, .02, -.015][i]); for (let i = 0; i < 13; i++) pencil(c, seg(-160, -220 + i * 36, 120 + 60 * noise(i * 1.7, 3), -220 + i * 36), { color: '#7a746a', w: 4, a: .5, pass: 1 }); }); G.put(c, 700, -40, 620, 250, '#7c8084', 14, { shadow: [9, 13, 16, .4] }); for (let j = 0; j < 4; j++) for (let i = 0; i < 12; i++) G.put(c, 724 + i * 48, -24 + j * 44, 40, 36, '#3f444c', 5, { tex: .2, wob: .3 }); at(c, 1650, 330, G.calculator, .10, 1.25); at(c, 690, 880, G.pen, -.4, 1.5); });
        at(c, 1080, 620, c => G.mobile(c, on > .02 ? (c, w, h) => { c.globalAlpha = on; G.remind(c, w, h); } : null, on > .02 ? 1 : 0), -.06, 1.75); glow(c, 1080, 620, 560, '#ffd79a', .34 * on); if (h > 0) at(c, lerp(1720, 1290, h), lerp(1240, 830, h), c => K.flat(c, 'PRAE', { sleeve: '#f0e6cf' }), -.62, 1.7);
      })],
      [call, .4, (c, t, k) => cam(c, k, [960, 540, 1], [960, 528, 1.05], c => { back(c, 8); const off = q('ไม่เป็นไร').t1; her(c, 940, 520, 2.05, { ...CALL, turn: -.12, look: [to(t, -.3, [q('แล้วเหนื่อยไหม').t0, .4, .5], [q('ไม่เป็นไร').t0, -.2, .4]), to(t, 0, [q('แล้วเหนื่อยไหม').t0 + .2, .7, .4], [q('ไม่เป็นไร').t0, 0, .4])], smile: to(t, .2, [q('กินข้าว').t0 + .3, .7, .5], [q('แล้วเหนื่อยไหม').t0 + .3, .35, .5], [q('ไม่เป็นไร').t0 - .1, .75, .4], [crack + .1, .1, .7]), raise: to(t, .2, [crack, .8, .3]), worry: to(t, .1, [crack, .5, .4]) }); })],
      [crack + .75, 0, (c, t, k) => cam(c, k, [960, 540, 1], [960, 545, 1.03], c => { back(c, 8); her(c, 900, 470, 2.05, { turn: .3, nod: .5, look: [.7, .8], worry: .4, smile: to(t, .05, [q('สัญญาณ').t0, -.15, .8]), R: [96, 118], armR: { pose: 'hold', dir: -1.2 }, hold: { r: c => at(c, 10, -44, c => G.put(c, -24, -58, 48, 116, '#38332f', 9, { sun: [-1, -1, .3] }), .1) } }); glow(c, 1130, 840, 260, '#cfe0ee', .22); })],
      [cup, .5, (c, t, k) => { const e = ease(prog(t, cup, 2.6)); cam(c, e, [960, 330, 1.04], [1010, 700, 1.10], c => { back(c, 8); near(c, 'PRAE', 700, 300, 1.75, { t, tired: 1, smile: -.1, nod: .55, look: [.3, 1], sit: 170, L: [-64, 212], R: [64, 212] }); L.officeDesk(c, 930, -200, 2200); at(c, 330, 940, c => G.folders(c, 11, 6), 0, 1.3); at(c, 1240, 830, G.noodles, 0, 1.7); }); }],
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
    ]); if (t > go) morning(c, t, .2); else { L.slats(c, t, .14, { slope: .24, gap: 380, th: 210 }); glow(c, 400, 0, 1200, '#f4f0d8', .16); } end(c);
  }

  // ================= สมุดบัญชีของแพร =================
  const LIST = [['fish', '3'], ['umbrella', '7'], ['rooster', '5'], ['eggs', '2'], ['scissors', '1']], BLUE = '#35507c', RED = '#b8402f';
  /** เขียนตัวหนังสือทีละตัว · k 0-1 · คืนตำแหน่งปลายปากกา */
  function write(c, str, x, y, size, k, o = {}) { if (k <= 0) return null; k = clamp(k); c.save(); c.font = `600 ${size}px Mali`; const w = c.measureText(str).width, a = o.align === 'left' ? x : x - w / 2; c.beginPath(); c.rect(a - 10, y - size * 1.1, (w + 20) * k, size * 2.2); c.clip(); P.text(c, str, a, y, size, { align: 'left', weight: 600, color: o.color ?? BLUE }); c.restore(); return [a + w * k, y + size * (.12 + .2 * Math.sin(k * str.length * 3))]; }
  const tip = (c, str, x, y, size, left) => { c.save(); c.font = `600 ${size}px Mali`; const w = c.measureText(str).width; c.restore(); const a = left ? x : x - w / 2; return k => [a + w * k, y + size * (.12 + .2 * Math.sin(k * str.length * 3))]; }, along = q => k => q[Math.min(q.length - 1, Math.floor(clamp(k) * (q.length - 1)))], scribble = (x, y, rx, ry, n = 2) => k => [x + rx * Math.cos(k * n * TAU), y + ry * Math.sin(k * n * TAU)];
  /** มือที่กำลังเขียน: list = [[เริ่ม, กี่วินาที, k => ปลายปากกา], ...] ระหว่างช่วงมือเลื่อนไปหาจุดถัดไปเอง เข้าและออกทางมุมขวาล่าง */
  function hand(c, t, list, f, away = [1000, 900], io = .8) {
    const n = list.length, end = i => list[i][0] + list[i][1]; if (t < list[0][0] - io || t > end(n - 1) + io) return; let p; const go = (a, b, k) => a.map((v, i) => lerp(v, b[i], ease(k)));
    if (t < list[0][0]) p = go(away, list[0][2](0), prog(t, list[0][0] - io, io)); else if (t >= end(n - 1)) p = go(list[n - 1][2](1), away, prog(t, end(n - 1), io)); else for (let i = 0; i < n; i++) { if (t < end(i)) { p = list[i][2](prog(t, list[i][0], list[i][1])); break; } if (t < list[i + 1][0]) { p = go(list[i][2](1), list[i + 1][2](0), prog(t, end(i), list[i + 1][0] - end(i))); break; } } at(c, p[0], p[1], f);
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
    const q = cue(s, T), n = i => q.line(i).t0 - .2, page = i => q.line(i).t0 - .25, up = q('พอเปิดเข้าจริง').t0, tv = q('แค่นี้ก่อนนะ').t0, hang = q.line(12).t0 - .25;
    const F = [[q.line(2).t0 + .1, 1], [q.line(2).t0 + .8, 1], [q.line(2).t0 + 1.5, 1], [page(4), 1], [page(5), 1], [q('ใต้รูป').t0 - .1, -1], [q('ใต้รูป').t0 + .45, -1], [q('บางหน้าเจ็ด').t0 - .55, 1], [q('แล้วแทบทุกหน้า').t0 - .1, 1]], k = 1 + F.reduce((a, [f, d]) => a + d * ease(prog(t, f, .7)), 0), still = Math.abs(k - Math.round(k)) < 1e-4, K1 = still ? Math.round(k) : k;
    const book = (c, z0, z1, k2, y = 520) => cam(c, k2, [1180, y, z0], [1200, y + 6, z1], c => { desk(c); at(c, 300, 620, G.calculator, -.08, 1.35); at(c, 360, 250, c => G.pen(c), .12, 1.6); notebook(c, t, K1, PAGES, 960, 540, 1.32, still && t > F[2][0] + 1 ? { act: ease(prog(t, q.line(3).t0, .6)) } : undefined); });
    shots(c, t, s, [
      [s.t0, 0, (c, t, k) => cam(c, k, [930, 560, 1], [1010, 580, 1.06], c => { set(c, 'corner', c => L.corner(c, 9, 20), { s: 1.25 }); at(c, 560, 765, c => G.phone(c), 0, 1.3); L.hung(c, 1290, 250, .05 * Math.sin(t * .9)); })],
      [n(1), .4, (c, t, k) => cam(c, k, [960, 540, 1], [960, 530, 1.05], c => { const o = ease(prog(t, up - .3, 1.1)), z = prog(t, up + 1.1, .4); seat(c, t, { pose: { look: [0, 1], nod: .7, eyes: lerp(1, 1.12, z), raise: z * .9, smile: to(t, .25, [up + 1, 0, .4]), L: [lerp(-60, -118, o), lerp(172, 186, o)], R: [lerp(60, 118, o), lerp(172, 186, o)] }, desk: c => { tools(c); at(c, 960, 916, c => G.lying(c, o), 0, 1.3); } }); })],
      [n(2), .3, (c, t, k) => book(c, 1.12, 1.16, k)],
      [page(3), 0, (c, t, k) => book(c, 1.34, 1.36, k, 480)],
      [page(6), 0, (c, t, k) => book(c, 1.30, 1.36, k, 640)],
      [n(7), 0, (c, t, k) => cam(c, k, [960, 540, 1], [960, 528, 1.04], c => { const a = q('เพิ่งเคย').t0; seat(c, t, { pose: { look: [0, to(t, 1, [a + .3, 0, .35])], nod: to(t, .7, [a + .3, -.05, .5]), raise: to(t, 0, [a + .4, .7, .3]), smile: to(t, 0, [a + .6, -.25, .4]), L: [-118, 186], R: [118, 186] }, desk: c => { tools(c); at(c, 960, 916, c => G.lying(c), 0, 1.3); } }); })],
      [n(8) - .1, .5, (c, t, k) => cam(c, k, [960, 540, 1], [960, 528, 1.05], c => { seat(c, t, { pose: talk(T, 'แพร', t, { ...CALL, sit: 170, L: [-100, 186], armL: { dir: 1.0 }, worry: .5, smile: 0, turn: to(t, 0, [q('แล้วไก่นี่').t0 - .2, .12, .4]), look: [0, to(t, .2, [q('แล้วไก่นี่').t0 - .2, 1, .3], [q('แล้วไก่นี่').t1, .1, .4])], nod: to(t, .1, [q('แล้วไก่นี่').t0 - .2, .5, .3], [q('แล้วไก่นี่').t1, .1, .4]) }), desk: c => { tools(c); at(c, 860, 916, c => G.lying(c), 0, 1.3); } }); })],
      [q('เรื่องของใคร').t0 - .2, 0, (c, t, k) => cam(c, k, [960, 540, 1], [945, 530, 1.03], c => {      // ยายรับสายไป ตาดูละครไป
        ward(c, 0, 8); pillow(c); const v = to(t, 0, [tv - .1, 1, .35]); near(c, 'IM', 950, 480, 2.1, talk(T, 'ยาย', t, { wear: K.wear.gown, ...CALL, smile: lerp(.6, .3, v), raise: .9 * v, look: [lerp(.2, -1, v), 0], turn: lerp(.1, -.55, v) })); glow(c, 0, 460, 900, '#bcd8ea', .16 + .08 * noise(t * 2.2, 3) * v);
      })],
      [hang, 0, (c, t, k) => cam(c, k, [980, 520, 1.06], [960, 522, 1.09], c => { ward(c); const v = ease(prog(t, hang + .4, 1.4)); bed(c, { t, turn: -.8, look: [-1, 0], smile: .1, raise: .8, lean: lerp(.02, -.13, v), mouth: v > .5 ? [12, 5, 0] : undefined, L: [-96, 158], R: [-30, 170], armR: { dir: 2.6 } }); set(c, 'tv', c => { G.put(c, 150, 300, 250, 330, '#4a4540', 16, { shadow: [12, 18, 24, .4], sun: [1, -1, .3] }); for (let i = 0; i < 9; i++) { c.fillStyle = 'rgba(20,16,14,.5)'; c.fillRect(182, 352 + i * 24, 130, 8); } G.put(c, 176, 628, 200, 20, '#8a7a66', 4); G.put(c, 262, 640, 26, 360, '#8a7a66', 4); }); glow(c, 460, 460, 620, '#c4deee', .24 + .09 * noise(t * 2.2, 3)); })],
    ]); if (t < n(2) || t > n(7) && t < q('เรื่องของใคร').t0 - .2) morning(c, t, .24); else if (t >= q('เรื่องของใคร').t0 - .2) glow(c, 400, 0, 1200, '#f4f0d8', .14); else { L.slats(c, t, .36, { slope: .22, gap: 330, th: 180 }); } end(c);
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
          const h0 = q('ก่อนถึงวันจันทร์').t0 - .1, Q = seg(-142, 98, -150, 206, .02), p1 = prog(t, one, .9), p3 = prog(t, sec, .4); write(c, 'ก่อนวันจันทร์', -20, -272, 54, prog(t, h0, 1.1), { color: C.ink });
          if (t > one - .3) write(c, '1.', -350, -90, 76, prog(t, one - .3, .2), { align: 'left' }); if (p1 > 0) at(c, -140, -96, c => G.draw(c, 'suitcase', 0, { seed: 2, to: p1, pen: { color: BLUE, w: 7, pass: 1 } }), .02, .56); write(c, '= ใคร?', 150, -90, 84, prog(t, one + 1, .9));
          if (t > sec - .3) write(c, '2.', -350, 152, 76, prog(t, sec - .3, .2), { align: 'left' }); if (p3 > 0) pencil(c, Q, { color: BLUE, w: 9, to: p3 }); write(c, '= ? บาท', 170, 152, 84, prog(t, sec + .6, 1.2));
          hand(c, t, [[h0, 1.1, tip(c, 'ก่อนวันจันทร์', -20, -272, 54)], [one - .3, .2, tip(c, '1.', -350, -90, 76, 1)], [one, .9, scribble(-140, -96, 60, 56)], [one + 1, .9, tip(c, '= ใคร?', 150, -90, 84)], [sec - .3, .2, tip(c, '2.', -350, 152, 76, 1)], [sec, .4, along(Q)], [sec + .6, 1.2, tip(c, '= ? บาท', 170, 152, 84)]], PEN);
        }, -.02);
      })],
    ]); L.slats(c, t, .40, { slope: .22, gap: 330, th: 180 }); dust(c, t, 30, [100, 60, 1700, 960]); end(c);
  }

  return { drawer, market, im, duck, office, fall, ledger: ledgerScene, rule };
})();
