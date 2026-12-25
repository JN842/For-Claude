"""สร้างวิดีโอจากบท
    python engine/build.py episodes/ep01-ledger --audio      เสียงทั้งตอน + เวลา + ซับไตเติล (ใช้ตอนลองบท)
    python engine/build.py episodes/ep01-ledger              ทำครบ: เสียง -> ภาพ -> MP4
    ... --only pier,ward     วาดใหม่เฉพาะฉากที่แก้ แล้วรวมเป็น MP4
    ... --from ward          (ใช้กับ --audio) ฟังเฉพาะตั้งแต่ฉากนี้ไป
    ... --tidy               ลบเสียงพูดของบรรทัดที่ไม่อยู่ในบทแล้ว
บทใน script.md คือต้นฉบับเดียว เวลาทุกอย่างคิดจากเสียงพูดจริง
"""
import functools, hashlib, json, os, pathlib, re, subprocess, sys
import numpy as np, soundfile as sf

E = pathlib.Path(__file__).parent
VOICES, MOODS = (json.loads((E / f"{n}.json").read_text("utf8")) for n in ("voices", "moods"))
TAGS = ("พัก", "น้ำเสียง", "เพลง", "บรรยากาศ", "เสียง", "ชื่อเรื่อง", "บนจอ")
MARK = re.compile(r"\[([^\]:]+?)\s*:\s*([^\]]+)\]")
VSR, FPS = 48000, 24


def parse(md):
    """บท -> dict(title, gap, tail, scenes=[dict(id, name, look, lines=[dict(who, text, marks, n)])])"""
    out = dict(title="", gap=.6, tail=6.0, must=[], say={}, scenes=[]); S = out["scenes"]
    def stop(n, m): raise SystemExit(f"script.md บรรทัด {n}: {m}")
    for n, s in enumerate(map(str.strip, md.splitlines()), 1):
        if m := re.match(r"#\s+(.+)", s): out["title"] = m[1]
        elif m := re.match(r"##\s*ฉาก\s*\d*\s*:\s*([\w-]+)(?:\s*\((.+)\))?", s): S.append(dict(id=m[1], name=m[2] or m[1], look="", lines=[]))
        elif s.startswith("##"): stop(n, "หัวฉากต้องเขียนแบบ '## ฉาก 1: ชื่อฉากภาษาอังกฤษ'")
        elif s.startswith(">"):
            if S and (m := re.match(r">\s*ภาพ\s*:\s*(.+)", s)): S[-1]["look"] = m[1]
        elif not S and (m := re.match(r"(จังหวะ|ท้าย)\s*:\s*([\d.]+)", s)): out["gap" if m[1] == "จังหวะ" else "tail"] = float(m[2])
        elif not S and (m := re.match(r"ต้องชัด\s*:\s*(.+)", s)): out["must"] = m[1].split()
        elif not S and (m := re.match(r"อ่านว่า\s*:\s*(.+)", s)): out["say"] = {a.strip(): b.strip() for a, b in (q.split("=") for q in m[1].split(","))}
        elif S and (m := re.match(r"([^:\[#>|]{1,30}?)\s*:\s*(.+)", s)):
            if m[1] not in VOICES: stop(n, f"ไม่มีเสียงของ '{m[1]}' ใน engine/voices.json (มี: {', '.join(VOICES)})")
            text, marks, last = "", [], 0
            for k in MARK.finditer(m[2]):
                if k[1] not in TAGS: stop(n, f"ไม่รู้จักป้าย [{k[1]}: ...] ใช้ได้: {', '.join(TAGS)}")
                if k[1] == "น้ำเสียง" and k[2].strip() not in MOODS: stop(n, f"ไม่รู้จักน้ำเสียง '{k[2].strip()}' ใช้ได้: {', '.join(MOODS)} (เพิ่มได้ใน engine/moods.json)")
                text += m[2][last:k.start()] + " "; last = k.end(); marks.append((k[1], k[2].strip(), len(text.split())))
            text = " ".join((text + m[2][last:]).split()); S[-1]["lines"].append(dict(who=m[1], text=text, marks=marks, n=n, must=[w for w in out["must"] if w in text], say={a: b for a, b in out["say"].items() if a in text}))
        elif s and S: stop(n, f"อ่านไม่เข้าใจ: {s[:40]}")
    if not S: raise SystemExit("ไม่พบ '## ฉาก 1: ชื่อฉาก' ในบท")
    return out


def tag(ln, kind, default=None): return next((x for k, x, _ in ln["marks"] if k == kind), default)


def voice(ln, who=None):
    """คืน (ค่าที่ใช้พูด, ค่าที่ใช้ตอนผสมเสียง) ของหนึ่งบรรทัด"""
    v = dict(VOICES[who or ln["who"]])
    if "same" in v: v = {**VOICES[v.pop("same")], **v}
    fx = {k: v.pop(k) for k in ("far", "choir") if k in v}
    if x := tag(ln, "น้ำเสียง"): v.update(MOODS[x] if isinstance(MOODS[x], dict) else {"ask": MOODS[x]})      # คำกำกับการแสดง กับช่วงความเร็วที่ยอมรับ (พยางค์ต่อวินาที)
    v.update({k: ln[k] for k in ("must", "say") if ln.get(k)})
    return v, fx


# ---------- เสียงพูดที่เลือกแล้วเก็บไว้ใน <ตอน>/voice รันกี่ครั้งก็ได้เสียงเดิม พูดใหม่เฉพาะบรรทัดที่แก้ ----------
@functools.lru_cache(None)
def face(ref): return hashlib.sha1((E / "cast" / ref).read_bytes()).hexdigest()[:8]      # เปลี่ยนเสียงตัวอย่างของตัวละคร = อัดใหม่ทุกบรรทัดของตัวนั้น
def key(text, v): return hashlib.sha1(json.dumps([text, face(v["ref"]), v.get("ask")], ensure_ascii=False).encode()).hexdigest()[:12]
def index(ep): f = pathlib.Path(ep) / "voice/index.json"; return json.loads(f.read_text("utf8")) if f.exists() else {}


def keep(ep, k, text, x, **more):
    """เก็บเสียงหนึ่งบรรทัด (x = None: แก้แค่ข้อมูล) รันพร้อมกันหลายตัวได้ ล็อกไฟล์ก่อนเขียนดัชนี"""
    import fcntl
    d = pathlib.Path(ep) / "voice"; d.mkdir(exist_ok=True); rnd = lambda q: [[round(a, 3), round(b, 3), c] for a, b, c in q]
    if x is not None: sf.write(d / f"{k}.flac", x / max(1.0, float(np.abs(x).max()) / .99), VSR, subtype="PCM_16"); more = {q: rnd(z) if q in ("phrases", "visemes") else z for q, z in more.items()}
    with open(d / ".lock", "w") as L: fcntl.flock(L, fcntl.LOCK_EX); I = index(ep); I[k] = {**I.get(k, {}), "text": text, **more}; save(ep, I)


def save(ep, I): (pathlib.Path(ep) / "voice/index.json").write_text("{\n" + ",\n".join(f"{json.dumps(a)}: {json.dumps(b, ensure_ascii=False, default=float)}" for a, b in I.items()) + "\n}\n", "utf8")


def take(ep, text, v):
    k = key(text, v); I = index(ep); f = pathlib.Path(ep) / f"voice/{k}.flac"
    if k not in I or not f.exists(): raise SystemExit(f"ยังไม่มีเสียงของ: {text}\nรัน python engine/listen.py {ep} ก่อน")
    lo, hi = v.get("pace", (4.3, 6.2)); soft = lo <= 4      # ช่วงซึ้งปล่อยให้หายใจ ช่วงเล่าปกติกระชับกว่า
    return steady(snug(dict(I[k], audio=sf.read(f, dtype="float32")[0]), .30 if soft else .18), lo + (hi - lo) * (.5 if soft else .65), hi, 1.10 if soft else 1.17)


def snug(r, most):
    """หายใจกลางประโยคไม่ให้นานเกินไป: ช่วงเงียบที่ยาวกว่า most วินาที ส่วนที่เกินเหลือ 40% เวลาของคำกับรูปปากเลื่อนตาม"""
    x = r["audio"]; n = VSR // 100; e = np.sqrt((x[: len(x) // n * n].reshape(-1, n) ** 2).mean(1)); quiet = e < e.max() * .03; a, b = r["phrases"][0][0], r["phrases"][-1][1]; cut = []
    for q in np.split(np.arange(len(quiet)), np.flatnonzero(np.diff(quiet.astype(int))) + 1):
        s, t = q[0] / 100, (q[-1] + 1) / 100; drop = (t - s - most) * .6
        if quiet[q[0]] and drop > .02 and s > a and t < b: cut.append(((s + t - drop) / 2, (s + t + drop) / 2))
    if not cut: return r
    y, last, f = [], 0, VSR // 200; ramp = np.linspace(0, 1, f, dtype=np.float32)
    for s, t in cut: i, j = int(s * VSR), int(t * VSR); y += [x[last:i], x[i:i + f] * (1 - ramp) + x[j:j + f] * ramp]; last = j + f
    when = lambda t: float(t - sum(min(max(t - s, 0), q - s) for s, q in cut)); move = lambda L: [[when(s), when(t), c] for s, t, c in L]
    return dict(r, audio=np.concatenate(y + [x[last:]]), phrases=move(r["phrases"]), visemes=move(r["visemes"]))


def steady(r, goal, top, most):
    """จังหวะสม่ำเสมอทั้งเรื่อง: บรรทัดที่ช้ากว่า goal (พยางค์ต่อวินาที) เร่งขึ้นไม่เกิน most เท่า บรรทัดที่รัวเกิน top ผ่อนลงไม่เกิน 14% ระดับเสียงเท่าเดิม"""
    p = r["pace"]; k = min(most, goal / p) if p < goal else max(.86, min(1, top / p))
    if abs(k - 1) < .02 or len(r["text"]) < 12: return r
    y = subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "f32le", "-ar", str(VSR), "-ac", "1", "-i", "-", "-af", f"atempo={k:.4f}", "-f", "f32le", "-"], input=r["audio"].astype(np.float32).tobytes(), capture_output=True, check=True).stdout
    fast = lambda L: [[a / k, b / k, c] for a, b, c in L]; return dict(r, audio=np.frombuffer(y, np.float32).copy(), phrases=fast(r["phrases"]), visemes=fast(r["visemes"]))


def say(ep, ln):
    """หนึ่งบรรทัด -> (เสียง, ค่าผสมเสียง) เสียงหมู่ = ทุกคนพูดคำเดียวกันเหลื่อมกันนิดเดียว"""
    v, fx = voice(ln)
    if "choir" not in fx: return take(ep, ln["text"], v), fx
    R = [take(ep, ln["text"], voice(ln, w)[0]) for w in fx["choir"]]; y = np.zeros(max(len(r["audio"]) for r in R) + VSR // 4)
    for r, late in zip(R, (0, .05, .11, .03, .08, .14)): x = r["audio"]; i = int(late * VSR); y[i: i + len(x)] += .06 * x / np.sqrt((x[np.abs(x) > .02] ** 2).mean())
    return dict(R[0], audio=y), fx


def tidy(ep, S):
    """เหลือเสียงใน voice/ เท่าที่บทตอนนี้ใช้"""
    used = {key(ln["text"], voice(ln, w)[0]) for sc in S["scenes"] for ln in sc["lines"] for w in (voice(ln)[1].get("choir") or [None])}; I = index(ep); d = pathlib.Path(ep) / "voice"; old = [k for k in I if k not in used]
    for k in old: (d / f"{k}.flac").unlink(missing_ok=True); del I[k]
    for f in d.glob("*.flac"): f.stem in I or f.unlink()
    save(ep, I); print(f"เก็บ {len(I)} บรรทัด ลบ {len(old)}")


def timeline(ep, S, say=say):
    """เรียงทุกบรรทัดลงเวลา -> (timeline, [(เวลาเริ่ม, เสียง 48k, ค่าผสมเสียง, คนพูด)])"""
    tl = dict(title=S["title"], fps=FPS, width=1920, height=1080, scenes=[], lines=[], cues=[]); stems, t, last = [], 0.0, {}
    for i, sc in enumerate(S["scenes"]):
        for j, ln in enumerate(sc["lines"]):
            r, fx = say(ep, ln); P = r["phrases"]; a0, a1 = P[0][0], P[-1][1] + .24; g = float(tag(ln, "พัก", S["gap"])); t += g
            if j == 0: tl["scenes"].append(dict(id=sc["id"], t0=0 if i == 0 else round(t - max(.3, min(g - .6, 2.2)), 3)))      # ภาพเปลี่ยนก่อนพูด เผื่อให้คนดูมองฉากใหม่
            sh = lambda x: round(x - a0 + t, 3); h = min(a0, .07)      # เผื่อลมหายใจก่อนคำแรกกับหางเสียงคำสุดท้าย
            x = r["audio"][int((a0 - h) * VSR): int((a1 + (.2 if "choir" in fx else 0)) * VSR)].copy(); f, b = int(.012 * VSR), min(len(x), int(.18 * VSR)); x[:f] *= np.linspace(0, 1, f); x[-b:] *= np.cos(np.linspace(0, np.pi / 2, b)) ** 1.5
            stems.append((t - h, x, fx, ln["who"]))
            tl["lines"].append(dict(who=ln["who"], scene=i, text=ln["text"], t0=sh(P[0][0]), t1=sh(P[-1][1]), phrases=[[sh(a), sh(b), c] for a, b, c in P], visemes=[[sh(a), sh(b), c] for a, b, c in r["visemes"]]))
            for k, x, q in ln["marks"]:
                if k in ("พัก", "น้ำเสียง"): continue
                at = sh(P[q][0] if q < len(P) else P[-1][1])
                if m := re.fullmatch(r"(.+?)\s*([+-]\d*\.?\d+)", x): x = m[1]; at = round(max(0, at + float(m[2])), 3)      # [เสียง: ขีด +0.5] = ช้ากว่าตรงนั้น .5 วิ
                if k in ("เพลง", "บรรยากาศ"): at = last[k] = round(max(at, last.get(k, -1) + .05), 3)      # เพลงใหม่ต้องมาหลังเพลงก่อนหน้าในบทเสมอ ไม่งั้น 'เงียบ' ของฉากก่อนจะมาทับ
                tl["cues"].append(dict(t=at, kind=k, name=x))
            t = sh(P[-1][1])
    tl["duration"] = round(t + S["tail"], 2); tl["spoken"] = round(t, 2); tl["cues"].sort(key=lambda c: c["t"])
    for a, b in zip(tl["scenes"], tl["scenes"][1:] + [dict(t0=tl["duration"])]): a["t1"] = b["t0"]
    return tl, stems


def subtitles(tl):
    """ซับไตเติล .srt อัปขึ้น YouTube ได้เลย บรรทัดยาวแบ่งตรงเว้นวรรค ขึ้นพร้อมคำที่พูด"""
    ts = lambda t: "{:02d}:{:02d}:{:02d},{:03d}".format(*(lambda m: (m // 3600000, m // 60000 % 60, m // 1000 % 60, m % 1000))(int(round(t * 1000)))); L = []
    for l in tl["lines"]:      # เลือกจุดตัดที่ดีที่สุดทั้งประโยค: ตัดตรงที่คนพูดเว้นนาน ไม่ตัดหน้าคำที่ต้องต่อกับคำก่อน ไม่เกิน 42 ตัวอักษร ไม่มีช่องที่สั้นหรือแวบหายเร็ว
        p = l["phrases"]; best = [(0, [])]
        for j in range(1, len(p) + 1):
            can = []
            for i in range(j):
                x = " ".join(q[2] for q in p[i:j]); nxt = p[j][2] if j < len(p) else ""; bad = max(0, .5 - p[j][0] + p[j - 1][1]) * 5 + (3.5 if p[j - 1][2].endswith(nxt) or nxt.startswith(("คือ", "อยู่บน", "อยู่ใน")) else .8 * nxt.startswith(("ว่า", "ที่", "กับ"))) if nxt else 0
                if len(x) <= 42 or i == j - 1: can.append((best[i][0] + 1 + max(0, 16 - len(x)) / 6 + max(0, 1.2 - p[j - 1][1] + p[i][0]) * 2 + bad, best[i][1] + [(p[i][0], p[j - 1][1], x)]))
            best.append(min(can, key=lambda c: c[0]))
        L += best[-1][1]
    return "\n".join(f"{i + 1}\n{ts(max(0, a - .05))} --> {ts(max(min(b + .7, L[i + 1][0] - .08 if i + 1 < len(L) else 9e9), a + .4))}\n{x}\n" for i, (a, b, x) in enumerate(L))


clock = lambda t: f"{int(t // 60)}:{t % 60:04.1f}"


def main(ep, audio_only=False, only=None, first=None):
    import sound
    ep = pathlib.Path(ep); out = ep / "out"; out.mkdir(parents=True, exist_ok=True); S = parse((ep / "script.md").read_text("utf8"))
    if "--tidy" in sys.argv: return tidy(ep, S)
    if first:
        k = next((i for i, s in enumerate(S["scenes"]) if s["id"] == first), None)
        if k is None: raise SystemExit(f"ไม่มีฉาก {first}")
        S["scenes"] = S["scenes"][k:]
    import listen
    new = {key(ln["text"], v): (f"{sc['id']}:{j} {w or ln['who']}", ln["text"], v) for sc in S["scenes"] for j, ln in enumerate(sc["lines"]) for w in (voice(ln)[1].get("choir") or [None]) for v in [voice(ln, w)[0]]}; I = index(ep)
    if new := [q for k, q in new.items() if k not in I or not (ep / f"voice/{k}.flac").exists()]: listen.record(ep, new)      # บรรทัดที่แก้หรือเพิ่ม อัดเสียงให้เอง
    tl, stems = timeline(ep, S); name = "part-" + first if first else ep.name
    (out / "timeline.json").write_text(json.dumps(tl, ensure_ascii=False, indent=1), "utf8"); (out / f"{name}.srt").write_text(subtitles(tl), "utf8")
    for s in tl["scenes"]: print(f"{clock(s['t0'])} - {clock(s['t1'])}  {s['id']}")
    print(f"พูด {len(tl['lines'])} บรรทัด จบที่ {clock(tl['spoken'])} ทั้งตอน {clock(tl['duration'])} เงียบ {100 - 100 * sum(l['t1'] - l['t0'] for l in tl['lines']) / tl['spoken']:.0f}%", flush=True)
    shots = None if audio_only else subprocess.Popen(["node", E / "render.cjs", ep, *(["--only", only] if only else [])])      # วาดภาพไปพร้อมกับผสมเสียง
    y = sound.mix(tl, stems, out); sf.write(out / "mix.wav", y, sound.SR, subtype="PCM_24")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", out / "mix.wav", "-c:a", "libmp3lame", "-b:a", "128k", out / f"{name}.mp3"], check=True); print("เสียง ->", out / f"{name}.mp3")
    if audio_only: return
    if shots.wait(): raise SystemExit("วาดภาพไม่สำเร็จ ดูข้อความด้านบน")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", out / "video.mp4", "-i", out / "mix.wav", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", str(tl["duration"]), "-movflags", "+faststart", out / f"{name}.mp4"], check=True)
    print("เสร็จ ->", out / f"{name}.mp4")


if __name__ == "__main__":
    opt = lambda k: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else None
    main(sys.argv[1], "--audio" in sys.argv, opt("--only"), opt("--from"))
