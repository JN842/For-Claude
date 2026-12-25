// ภาพทดลองลุคของช่อง ก่อนวาดฉากจริง:  node engine/render.cjs episodes/ep01-ledger --look drawer@9,cast,pages
const Look = (() => {
  const { TAU, C, box, seg, shape, pencil, noise, soft, prog, ease, clamp, lerp, at, text, finish, glow, dust } = P, T = Things;

  /** ภาพเปิดช่อง (ฉาก 1 ของตอนนี้) เวลาทั้งหมดมาจากเสียงร่าง ถ้ายังไม่ทำเสียงใช้เวลาประมาณ */
  const ARTS = [{ name: 'fish', marks: 3, sun: 1, s: .84 }, { name: 'umbrella', marks: 7, sun: 1, s: .95 }, { name: 'scissors', marks: 1, sun: 1, s: .95 }, { name: 'rooster', marks: 5, sun: 1 }];
  const drawer = (c, t) => {
    const L = window.T.lines.filter(l => l.scene === 0), [a, b, d] = L.length ? L : [{ t0: 2.8, t1: 8 }, { t0: 8.6, t1: 13 }, { t0: 13.8, t1: 17 }], write = window.T.cues.find(q => q.kind === 'ชื่อเรื่อง')?.t ?? d.t1 + .4;
    Places.opening(c, t, { arts: ARTS, title: ['สมุดที่ไม่เคย', 'ทวงใคร'], flips: [[a.t0 + .5, 1], [lerp(a.t0, a.t1, .62), 1], [b.t0 + .2, 1], [lerp(b.t0, b.t1, .6), 1], [d.t0 - .3, -4]], write, dur: write + 4 });
  };

  /** ลายมือยาย: รูปในสมุดที่ใช้แทนชื่อคน */
  function pages(c, t, W, H) {
    c.fillStyle = '#5a3a28'; c.fillRect(0, 0, W, H); P.wood(c, 0, 0, W, H, '#6d452c', { seed: 6 }); const L = [['fish', 3, 1], ['umbrella', 7, 1], ['rooster', 5, 1], ['scissors', 1, 1], ['suitcase', 26, 0]];
    L.forEach(([n, k, sun], i) => { const x = [330, 960, 1590, 640, 1280][i], y = [278, 268, 280, 806, 800][i]; at(c, x, y, c => { T.page(c, 560, 470, { seed: i + 5, shadow: [10, 14, 18, .5] }); at(c, n === 'suitcase' ? 0 : 6, -62, c => T.draw(c, n, t, { seed: i * 17 }), 0, .92); at(c, -(Math.min(k, 13) - 1) * 13.5 - (sun ? 46 : 0), 118, c => T.tally(c, k, t, { len: 38, row: 48 })); if (sun) at(c, (Math.min(k, 13) - 1) * 13.5 + 34, 138, c => T.draw(c, 'sun', t, { seed: 60 + i }), 0, .52); }, [-.03, .02, .035, .025, -.02][i]); });
    Places.slats(c, t, .6, { slope: .22, gap: 300, th: 170 }); finish(c, W, H);
  }
  /** ตัวละครทุกคนของตอนนี้ ยืนหน้าร้านยายอิ่ม */
  function cast(c, t, W, H) {
    const K = People.hold, V = People.VIS; Places.shopfront(c, t); Places.slats(c, t, .5, { slope: .16, gap: 330, th: 210, y: -120 });
    const L = [['prae', 330, 1016, 1.12, { carry: c => at(c, 2, -424, c => T.book(c), .05, .34), l: [34, -404], r: [-34, -380], armL: { pose: 'hold', dir: -.5 }, armR: { pose: 'hold', dir: 3.6 }, turn: .22, tilt: .05, smile: .5 }], ['ming', 640, 996, 1.12, { hold: { r: K.fish }, r: [92, -262], turn: .18, smile: .45 }], ['im', 960, 1024, 1.16, { hold: { r: K.cane }, r: [84, -248], l: [-26, -262], armL: { dir: .4 }, smile: .7 }], ['on', 1286, 998, 1.12, { hold: { r: K.skewers }, r: [104, -404], l: [-20, -300], armL: { dir: .3 }, smile: .95, mouth: V.E, turn: -.12 }], ['saman', 1604, 1012, 1.10, { hold: { l: K.shears }, l: [-86, -404], armL: { dir: -1.9 }, turn: -.22, smile: .35 }]];
    for (const [n, x, y, z, o] of L) at(c, x, y, c => People[n](c, { t, ...o }), 0, z);
    Places.slats(c, t, .16, { slope: .16, gap: 330, th: 210, y: -120 }); glow(c, 200, 0, 1300, '#ffcf86', .30); dust(c, t, 34, [80, 260, 1760, 700]); finish(c, W, H);
  }
  /** ภาพปกคลิป: ยายกอดสมุด กับหน้าบัญชีที่มีแต่รูปวาด · มุมขวาล่างเว้นไว้ให้เวลาของ YouTube */
  function cover(c, t, W, H) {
    const say = (s, x, y, size, col) => { c.save(); c.font = `600 ${size}px Mali`; c.textAlign = 'left'; c.textBaseline = 'alphabetic'; c.lineJoin = 'round'; c.shadowColor = 'rgba(30,10,6,.55)'; c.shadowBlur = 26; c.shadowOffsetY = 12; c.strokeStyle = '#43201a'; c.lineWidth = size * .17; c.strokeText(s, x, y); c.shadowColor = 'transparent'; c.fillStyle = col; c.fillText(s, x, y); c.restore(); };
    Film.set(c, 'cover', c => Places.inside(c, 0, 'evening', 1), { blur: 6, s: 1.1 }); glow(c, 1420, 380, 900, '#ffd48a', .34); const g = c.createLinearGradient(0, 0, 1150, 0); g.addColorStop(0, 'rgba(58,24,16,.62)'); g.addColorStop(1, 'rgba(58,24,16,0)'); c.fillStyle = g; c.fillRect(0, 0, W, H);
    at(c, 1440, 1880, c => People.im(c, { t, bust: 1, noShadow: 1, smile: .75, turn: -.22, look: [-.35, .05], raise: .2, tilt: -.03, L: [38, 104], R: [-38, 130], armL: { pose: 'hold', dir: -.5 }, armR: { pose: 'hold', dir: 3.6 }, carry: c => at(c, 2, -300, c => T.book(c), .06, .36) }), 0, 2.55);
    at(c, 590, 556, c => { T.page(c, 560, 470, { seed: 5, shadow: [14, 20, 26, .6] }); at(c, 12, -62, c => T.draw(c, 'fish', 0, { seed: 5, pen: { color: '#453c37', w: 7.6 } }), 0, 1.19); at(c, -122, 134, c => T.tally(c, 3, 0, { len: 66, gap: 40 })); at(c, 92, 134, c => T.draw(c, 'sun', 0, { seed: 9, pen: { color: '#453c37', w: 7 } }), 0, .74); }, -.05, 1.10);
    say('41 ปี', 84, 236, 196, '#ffd76e'); say('ไม่เคยทวงใคร', 84, 1012, 178, '#fff4dc'); finish(c, W, H);
  }
  return { drawer, pages, cast, cover };
})();
