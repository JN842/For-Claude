// วาดทุกเฟรมด้วย Chromium แล้วส่งให้ ffmpeg ทีละฉาก (เรื่องยาว ทำทีละฉาก แก้ฉากไหนวาดใหม่เฉพาะฉากนั้น)
//   node engine/render.cjs <ตอน>                       ทั้งตอน (ไม่มีเสียง) -> out/video.mp4
//   node engine/render.cjs <ตอน> --only pier,ward      วาดใหม่เฉพาะฉากที่แก้ แล้วต่อทั้งตอน
//   node engine/render.cjs <ตอน> --still 0.5,63        ภาพนิ่งตามวินาที
//   node engine/render.cjs <ตอน> --sheet 0.5,8,16      หลายเฟรมรวมในภาพเดียว (--cols 3) -> out/sheet.jpg
//   node engine/render.cjs <ตอน> --check               เดินทุกเฟรมทั้งตอน หาแขนที่กระโดดในเฟรมเดียว กับกล้องที่เลยขอบฉาก (ครึ่งนาที)
//   node engine/render.cjs <ตอน> --look drawer,cast    ภาพทดลองใน look.js (ถ้าทำเสียงร่างแล้ว ใช้เวลาจาก window.T ได้)   --look drawer --clip 12 = ทำเป็นคลิปยาว 12 วินาที
const fs = require('fs'), path = require('path'), { spawn, spawnSync } = require('child_process'), { once } = require('events');
const { chromium } = require('playwright');
const E = __dirname, ep = path.resolve(process.argv[2]), out = path.join(ep, 'out'), opt = n => { const i = process.argv.indexOf('--' + n); return i < 0 ? null : process.argv[i + 1]; };
const look = opt('look'), tl = path.join(out, 'timeline.json'), T = { fps: 24, width: 1920, height: 1080, lines: [], cues: [], ...(look && !fs.existsSync(tl) ? {} : JSON.parse(fs.readFileSync(tl, 'utf8'))), ...(look ? { scenes: [] } : {}) };
const FADE = .9;      // วินาทีที่ภาพสองฉากซ้อนกันตอนเปลี่ยนฉาก
const css = ['Mali', 'Trirong'].flatMap(f => [400, 600].flatMap(w => [['thai', 'U+0E01-0E5B,U+200C-200D,U+25CC'], ['latin', 'U+0000-00FF,U+2000-206F']].map(([s, r]) => `@font-face{font-family:${f};font-weight:${w};unicode-range:${r};src:url(data:font/woff2;base64,${fs.readFileSync(path.join(E, `fonts/${f.toLowerCase()}-${s}-${w}-normal.woff2`)).toString('base64')})}`))).join('');
const files = [...['paint.js', 'film.js', 'things.js', 'people.js', 'places.js'].map(f => path.join(E, f)), path.join(ep, look ? 'look.js' : 'scenes.js')].filter(f => fs.existsSync(f));

if (!look && !fs.existsSync(path.join(ep, 'scenes.js'))) { console.error('ยังไม่มี scenes.js ในตอนนี้ (วาดหลังผู้ใช้อนุมัติบท) ระหว่างนี้ใช้ --look หรือ build.py --audio'); process.exit(1); }

async function open(browser) {
  const page = await browser.newPage({ viewport: { width: 640, height: 360 } });
  page.on('pageerror', e => { console.error('หน้าเพจผิดพลาด:', e.message); process.exitCode = 1; }); page.on('console', m => m.type() === 'error' && console.error(m.text()));
  await page.setContent(`<style>${css}</style><canvas id=c width=${T.width} height=${T.height}></canvas>`); for (const f of files) await page.addScriptTag({ path: f });
  await page.evaluate(async ([T, FADE]) => {
    await Promise.all(['Mali', 'Trirong'].flatMap(f => [400, 600].map(w => document.fonts.load(`${w} 60px ${f}`, 'กข A1')))); window.T = T; const W = T.width, H = T.height, c = document.getElementById('c').getContext('2d'); let B;
    const paint = (x, f) => { x.setTransform(1, 0, 0, 1, 0, 0); x.globalAlpha = 1; x.globalCompositeOperation = 'source-over'; x.filter = 'none'; x.clearRect(0, 0, W, H); f(x); };
    for (const s of T.scenes) if (!Scenes[s.id]) throw Error('ไม่มีฉากชื่อ ' + s.id + ' ใน scenes.js');
    window.frame = t => { const i = Math.max(0, T.scenes.findLastIndex(s => t >= s.t0 - 1e-6)), s = T.scenes[i], k = i ? P.prog(t, s.t0, FADE) : 1; paint(c, x => Scenes[s.id](x, t, s, T)); if (k < 1) { B ??= P.canvas(W, H); const p = T.scenes[i - 1]; paint(B.getContext('2d'), x => Scenes[p.id](x, t, p, T)); c.setTransform(1, 0, 0, 1, 0, 0); c.globalAlpha = 1 - P.ease(k); c.drawImage(B, 0, 0); c.globalAlpha = 1; } };
    window.sheet = (ts, cols, w = Math.round(1920 / cols)) => { const h = Math.round(w * H / W), S = document.createElement('canvas'), x = S.getContext('2d'); S.width = cols * w; S.height = Math.ceil(ts.length / cols) * h; ts.forEach((t, i) => { frame(t); const X = i % cols * w, Y = Math.floor(i / cols) * h; x.drawImage(c.canvas, X, Y, w, h); x.fillStyle = 'rgba(20,14,14,.7)'; x.fillRect(X, Y, 78, 24); x.fillStyle = '#fff'; x.font = '17px sans-serif'; x.fillText(t, X + 7, Y + 18); }); return S.toDataURL('image/jpeg', .9).split(',')[1]; };
    window.check = id => {      // เดินทุกเฟรมโดยไม่ระบายสี แล้วจดเวลาที่แขนกระโดด กับเวลาที่ฉากหลังไม่เต็มจอ
      for (const k of ['fill', 'stroke', 'clip', 'drawImage', 'fillRect', 'strokeRect', 'clearRect', 'fillText', 'strokeText', 'putImageData']) CanvasRenderingContext2D.prototype[k] = () => {};
      const s = T.scenes.find(s => s.id === id), arms = [], edges = [], rel = (p, i, o) => o ? [p[i][0] - p[o][0], p[i][1] - p[o][1]] : p[i], far = (a, b, i, o) => { const p = rel(a, i, o), q = rel(b, i, o); return Math.hypot(p[0] - q[0], p[1] - q[1]); }; let now, sets, was = [];
      window.onSet = (c, w, h) => { const m = c.getTransform(), q = [[0, 0], [w, 0], [0, h], [w, h]].map(([x, y]) => [m.a * x + m.c * y + m.e, m.b * x + m.d * y + m.f]), X = q.map(p => p[0]), Y = q.map(p => p[1]); if (c.canvas.id === 'c' && Math.max(...X) - Math.min(...X) > W - 1) sets.push(Math.min(...X) < .6 && Math.min(...Y) < .6 && Math.max(...X) > W - .6 && Math.max(...Y) > H - .6); };
      window.onArm = (c, who, ...p) => { const m = c.getTransform(); now.push([who, ...p.map(([x, y]) => [m.a * x + m.c * y + m.e, m.b * x + m.d * y + m.f])]); };
      for (let i = Math.round(s.t0 * T.fps); i < s.t1 * T.fps; i++) { now = []; sets = []; paint(c, x => Scenes[id](x, i / T.fps, s, T)); if (sets.length && !sets.includes(true)) edges.push(+(i / T.fps).toFixed(2)); if (now.some(a => { const b = was.find(b => a[0] === b[0] && far(a, b, 1) < 46); return b && (far(a, b, 2, 1) > 100 || far(a, b, 3, 1) > 130); })) arms.push(+(i / T.fps).toFixed(2)); was = now; }
      return { arms, edges };
    };
    window.lookAt = (n, t) => { if (!Look[n]) throw Error('ไม่มีภาพทดลองชื่อ ' + n + ' มี: ' + Object.keys(Look)); paint(c, x => Look[n](x, t, W, H)); };
  }, [T, FADE]); return page;
}
const grab = (page, call, arg, type, q) => page.evaluate(([call, arg, type, q]) => { window[call](...arg); return document.getElementById('c').toDataURL(type, q).split(',')[1]; }, [call, arg, type, q]).then(s => Buffer.from(s, 'base64'));

/** วาดเฟรม [a, b) แล้วบีบเป็นไฟล์เดียว  (crf 22: ลายกระดาษยังครบ ตอนยาว 12 นาทีไม่เกิน 400 MiB ส่งในแชตได้ ถ้าเปลี่ยนค่านี้ต้องวาดใหม่ทุกฉาก) */
async function film(page, file, a, b, call, args) {
  const ff = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-c:v', 'mjpeg', '-framerate', T.fps, '-i', '-', '-vf', 'scale=in_color_matrix=bt601:in_range=full:out_color_matrix=bt709:out_range=tv,format=yuv420p', '-c:v', 'libx264', '-preset', 'medium', '-crf', '22', '-threads', '1', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-video_track_timescale', '24000', file], { stdio: ['pipe', 'inherit', 'inherit'] }), end = once(ff, 'close');
  for (let i = a; i < b; i++) if (!ff.stdin.write(await grab(page, call, args(i / T.fps), 'image/jpeg', .96))) await once(ff.stdin, 'drain');
  ff.stdin.end(); if ((await end)[0]) throw Error('ffmpeg ทำ ' + file + ' ไม่สำเร็จ');
}
const join = (list, file) => { const l = path.join(out, '_list.txt'); fs.writeFileSync(l, list.map(f => `file '${f}'`).join('\n')); const r = spawnSync('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', l, '-c', 'copy', file], { stdio: 'inherit' }); fs.rmSync(l); if (r.status) throw Error('ต่อวิดีโอไม่สำเร็จ'); };

(async () => {
  fs.mkdirSync(out, { recursive: true }); const browser = await chromium.launch(), still = opt('still'), W = Math.min(4, require('os').cpus().length);
  const crew = async (jobs, work) => { const q = [...jobs]; await Promise.all([...Array(Math.min(W, q.length)).keys()].map(async () => { const page = await open(browser); while (q.length) await work(page, q.shift()); })); };
  if (look && opt('clip')) { const n = Math.round(opt('clip') * T.fps), k = Math.ceil(n / W), name = look.split(',')[0], part = i => path.join(out, `_${name}${i}.mp4`), jobs = [...Array(W).keys()].filter(i => i * k < n); await crew(jobs, (p, i) => film(p, part(i), i * k, Math.min(n, (i + 1) * k), 'lookAt', t => [name, t])); join(jobs.map(part), path.join(out, `look_${name}.mp4`)); jobs.forEach(i => fs.rmSync(part(i))); console.log(path.join(out, `look_${name}.mp4`)); }
  else if (look) await crew(look.split(','), async (p, q) => { const [n, t = 0] = q.split('@'), f = path.join(out, `look_${q.replace('@', '_')}.png`); fs.writeFileSync(f, await grab(p, 'lookAt', [n, +t], 'image/png')); console.log(f); });
  else if (still) await crew(still.split(',').map(Number), async (p, t) => { const f = path.join(out, `still_${t.toFixed(2)}.png`); fs.writeFileSync(f, await grab(p, 'frame', [t], 'image/png')); console.log(f); });
  else if (process.argv.includes('--check')) {
    const got = { arms: [], edges: [] }, span = l => l.sort((a, b) => a - b).reduce((r, t) => { const q = r[r.length - 1]; if (q && t - q[1] < .06) q[1] = t; else r.push([t, t]); return r; }, []).map(([a, b]) => a === b ? a : `${a}-${b}`).join(' '); await crew(T.scenes, async (p, s) => { const r = await p.evaluate(id => check(id), s.id); for (const k in got) got[k].push(...r[k]); });
    console.log(got.arms.length ? 'แขนกระโดดที่วินาที ' + span(got.arms) + '  (ถ้าตรงกับจังหวะเปลี่ยนช็อตถือว่าปกติ)' : 'แขนลื่นทุกเฟรม'); console.log(got.edges.length ? 'กล้องเลยขอบฉากที่วินาที ' + span(got.edges) + '  (ถ้ามีโต๊ะหรือของบังขอบอยู่ถือว่าปกติ)' : 'ฉากหลังเต็มจอทุกเฟรม');
  }
  else if (opt('sheet')) { const f = path.join(out, 'sheet.jpg'), p = await open(browser); fs.writeFileSync(f, Buffer.from(await p.evaluate(([ts, cols]) => sheet(ts, cols), [opt('sheet').split(',').map(Number), +(opt('cols') ?? 3)]), 'base64')); console.log(f); }
  else {
    const dir = path.join(out, 'scenes'), only = opt('only')?.split(','), F = t => Math.round(t * T.fps), file = s => path.join(dir, `${T.scenes.indexOf(s)}-${s.id}.mp4`); fs.mkdirSync(dir, { recursive: true });
    const miss = only?.filter(n => !T.scenes.some(s => s.id === n)); if (miss?.length) throw Error('ไม่มีฉาก ' + miss);
    const todo = T.scenes.filter(s => !only || only.includes(s.id) || !fs.existsSync(file(s))).sort((a, b) => b.t1 - b.t0 - a.t1 + a.t0), n = Math.ceil(W / Math.max(1, todo.length));      // แก้ไม่กี่ฉาก: แบ่งฉากละ n ท่อน จะได้ใช้ครบทุกหน้าต่าง
    const jobs = todo.flatMap(s => { const a = F(s.t0), b = F(s.t1), at = i => a + Math.round((b - a) * i / n), parts = [...Array(n).keys()].map(i => n > 1 ? file(s).replace('.mp4', `.part${i}.mp4`) : file(s)), t0 = Date.now(); let left = n; return parts.map((f, i) => async p => { await film(p, f, at(i), at(i + 1), 'frame', t => [t]); if (--left) return; if (n > 1) { join(parts, file(s)); parts.forEach(f => fs.rmSync(f)); } console.log(`${s.id} ${b - a} เฟรม ${((Date.now() - t0) / 1000).toFixed(0)} วินาที`); }); });
    await crew(jobs, (p, job) => job(p)); join(T.scenes.map(file), path.join(out, 'video.mp4'));
  }
  await browser.close();
})().catch(e => { console.error(e.message || e); process.exit(1); });
