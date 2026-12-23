"""สร้างวิดีโอจากบท
    python engine/build.py episodes/ep01-ledger --audio      เสียงทั้งตอน + เวลา + ซับไตเติล (ใช้ตอนลองบท)
    python engine/build.py episodes/ep01-ledger              ทำครบ: เสียง -> ภาพ -> MP4
    ... --only pier,ward     วาดใหม่เฉพาะฉากที่แก้ แล้วรวมเป็น MP4
    ... --from ward          (ใช้กับ --audio) ฟังเฉพาะตั้งแต่ฉากนี้ไป
    ... --tidy               ลบเสียงพูดของบรรทัดที่ไม่อยู่ในบทแล้ว
บทใน script.md คือต้นฉบับเดียว เวลาทุกอย่างคิดจากเสียงพูดจริง
"""
import hashlib, json, os, pathlib, re, subprocess, sys
import numpy as np, soundfile as sf

E = pathlib.Path(__file__).parent
VOICES = json.loads((E / "voices.json").read_text("utf8"))
TAGS = ("พัก", "ช้า", "เพลง", "บรรยากาศ", "เสียง", "ชื่อเรื่อง", "บนจอ")
MARK = re.compile(r"\[([^\]:]+?)\s*:\s*([^\]]+)\]")
VSR, FPS = 24000, 24


def parse(md):
    """บท -> dict(title, gap, tail, scenes=[dict(id, name, look, lines=[dict(who, text, marks, n)])])"""
    out = dict(title="", gap=.6, tail=6.0, scenes=[]); S = out["scenes"]
    def stop(n, m): raise SystemExit(f"script.md บรรทัด {n}: {m}")
    for n, s in enumerate(map(str.strip, md.splitlines()), 1):
        if m := re.match(r"#\s+(.+)", s): out["title"] = m[1]
        elif m := re.match(r"##\s*ฉาก\s*\d*\s*:\s*([\w-]+)(?:\s*\((.+)\))?", s): S.append(dict(id=m[1], name=m[2] or m[1], look="", lines=[]))
        elif s.startswith("##"): stop(n, "หัวฉากต้องเขียนแบบ '## ฉาก 1: ชื่อฉากภาษาอังกฤษ'")
        elif s.startswith(">"):
            if S and (m := re.match(r">\s*ภาพ\s*:\s*(.+)", s)): S[-1]["look"] = m[1]
        elif not S and (m := re.match(r"(จังหวะ|ท้าย)\s*:\s*([\d.]+)", s)): out["gap" if m[1] == "จังหวะ" else "tail"] = float(m[2])
        elif S and (m := re.match(r"([^:\[#>|]{1,30}?)\s*:\s*(.+)", s)):
            if m[1] not in VOICES: stop(n, f"ไม่มีเสียงของ '{m[1]}' ใน engine/voices.json (มี: {', '.join(VOICES)})")
            text, marks, last = "", [], 0
            for k in MARK.finditer(m[2]):
                if k[1] not in TAGS: stop(n, f"ไม่รู้จักป้าย [{k[1]}: ...] ใช้ได้: {', '.join(TAGS)}")
                text += m[2][last:k.start()] + " "; last = k.end(); marks.append((k[1], k[2].strip(), len(text.split())))
            S[-1]["lines"].append(dict(who=m[1], text=" ".join((text + m[2][last:]).split()), marks=marks, n=n))
        elif s and S: stop(n, f"อ่านไม่เข้าใจ: {s[:40]}")
    if not S: raise SystemExit("ไม่พบ '## ฉาก 1: ชื่อฉาก' ในบท")
    return out


def tag(ln, kind, default=None): return next((x for k, x, _ in ln["marks"] if k == kind), default)


def voice(ln, who=None):
    """คืน (ค่าที่ใช้พูด, ค่าที่ใช้ตอนผสมเสียง) ของหนึ่งบรรทัด"""
    v = dict(VOICES[who or ln["who"]])
    if "same" in v: v = {**VOICES[v.pop("same")], **v}
    fx = {k: v.pop(k) for k in ("far", "choir") if k in v}
    if x := tag(ln, "ช้า"): v["speed"] = round(v.get("speed", 1) * float(x), 3)
    return v, fx


# ---------- เสียงพูดที่เลือกแล้วเก็บไว้ใน <ตอน>/voice รันกี่ครั้งก็ได้เสียงเดิม พูดใหม่เฉพาะบรรทัดที่แก้ ----------
def key(text, v): return hashlib.sha1(json.dumps([text, v], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]
def index(ep): f = pathlib.Path(ep) / "voice/index.json"; return json.loads(f.read_text("utf8")) if f.exists() else {}


def keep(ep, k, text, r, **more):
    """เก็บเสียงหนึ่งบรรทัด (รันพร้อมกันหลายตัวได้: ล็อกไฟล์ก่อนเขียนดัชนี)"""
    import fcntl
    d = pathlib.Path(ep) / "voice"; d.mkdir(exist_ok=True); g = max(1.0, float(np.abs(r["audio"]).max()) / .99); sf.write(d / f"{k}.flac", r["audio"] / g, VSR, subtype="PCM_16")
    with open(d / ".lock", "w") as L:
        fcntl.flock(L, fcntl.LOCK_EX); I = index(ep); rnd = lambda q: [[round(a, 3), round(b, 3), c] for a, b, c in q]
        I[k] = dict(text=text, gain=round(g, 4), phrases=rnd(r["phrases"]), visemes=rnd(r["visemes"]), **more)
        (d / "index.json").write_text("{\n" + ",\n".join(f"{json.dumps(a)}: {json.dumps(b, ensure_ascii=False, default=float)}" for a, b in I.items()) + "\n}\n", "utf8")


def take(ep, text, v):
    k = key(text, v); f = pathlib.Path(ep) / f"voice/{k}.flac"
    if k not in (I := index(ep)) or not f.exists():
        from speak import speak
        old = {q: x for q, x in I.get(k, {}).items() if q in ("heard", "miss", "sure", "at")}      # ไฟล์เสียงหายแต่ดัชนียังอยู่: พูดใหม่ด้วยความเร็วที่เคยเลือกไว้ ได้จังหวะเดิม
        keep(ep, k, text, speak(text, **dict(v, speed=v.get("speed", 1) * old.get("at", 1))), **old); I = index(ep)
    return dict(I[k], audio=sf.read(f, dtype="float32")[0] * I[k]["gain"])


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
    (d / "index.json").write_text("{\n" + ",\n".join(f"{json.dumps(a)}: {json.dumps(b, ensure_ascii=False)}" for a, b in I.items()) + "\n}\n", "utf8"); print(f"เก็บ {len(I)} บรรทัด ลบ {len(old)}")


def timeline(ep, S, say=say):
    """เรียงทุกบรรทัดลงเวลา -> (timeline, [(เวลาเริ่ม, เสียง 24k, ค่าผสมเสียง, คนพูด)])"""
    tl = dict(title=S["title"], fps=FPS, width=1920, height=1080, scenes=[], lines=[], cues=[]); stems, t, last = [], 0.0, {}
    for i, sc in enumerate(S["scenes"]):
        for j, ln in enumerate(sc["lines"]):
            r, fx = say(ep, ln); P = r["phrases"]; a0, a1 = max(0, P[0][0] - .03), P[-1][1] + .10; g = float(tag(ln, "พัก", S["gap"])); t += g
            if j == 0: tl["scenes"].append(dict(id=sc["id"], t0=0 if i == 0 else round(t - max(.3, min(g - .6, 2.2)), 3)))      # ภาพเปลี่ยนก่อนพูด เผื่อให้คนดูมองฉากใหม่
            sh = lambda x: round(x - a0 + t, 3); h = min(a0, .06)      # เสียงจริงเริ่มก่อนเวลาที่โมเดลบอกราว 60 ms
            x = r["audio"][int((a0 - h) * VSR): int((a1 + (.2 if "choir" in fx else 0)) * VSR)].copy(); f = int(.02 * VSR); x[-f:] *= np.linspace(1, 0, f); x[:f] *= np.linspace(0, 1, f)
            stems.append((t - h, x, fx, ln["who"]))
            tl["lines"].append(dict(who=ln["who"], scene=i, text=ln["text"], t0=sh(P[0][0]), t1=sh(P[-1][1]), phrases=[[sh(a), sh(b), c] for a, b, c in P], visemes=[[sh(a), sh(b), c] for a, b, c in r["visemes"]]))
            for k, x, q in ln["marks"]:
                if k in ("พัก", "ช้า"): continue
                at = sh(P[q][0] if q < len(P) else P[-1][1])
                if m := re.fullmatch(r"(.+?)\s*([+-]\d*\.?\d+)", x): x = m[1]; at = round(max(0, at + float(m[2])), 3)      # [เสียง: ขีด +0.5] = ช้ากว่าตรงนั้น .5 วิ
                if k in ("เพลง", "บรรยากาศ"): at = last[k] = round(max(at, last.get(k, -1) + .05), 3)      # เพลงใหม่ต้องมาหลังเพลงก่อนหน้าในบทเสมอ ไม่งั้น 'เงียบ' ของฉากก่อนจะมาทับ
                tl["cues"].append(dict(t=at, kind=k, name=x))
            t = sh(P[-1][1])
    tl["duration"] = round(t + S["tail"], 2); tl["spoken"] = round(t, 2); tl["cues"].sort(key=lambda c: c["t"])
    for a, b in zip(tl["scenes"], tl["scenes"][1:] + [dict(t0=tl["duration"])]): a["t1"] = b["t0"]
    return tl, stems


def subtitles(tl):
    """ซับไตเติล .srt อัปขึ้น YouTube ได้เลย"""
    ts = lambda t: "{:02d}:{:02d}:{:02d},{:03d}".format(int(t // 3600), int(t // 60 % 60), int(t % 60), int(round(t % 1 * 1000)) % 1000); L = tl["lines"]; out = []
    for i, l in enumerate(L):
        end = min(l["t1"] + .7, L[i + 1]["t0"] - .08 if i + 1 < len(L) else 9e9); out.append(f"{i + 1}\n{ts(max(0, l['t0'] - .05))} --> {ts(max(end, l['t0'] + .5))}\n{l['text']}\n")
    return "\n".join(out)


clock = lambda t: f"{int(t // 60)}:{t % 60:04.1f}"


def main(ep, audio_only=False, only=None, first=None):
    import sound
    ep = pathlib.Path(ep); out = ep / "out"; out.mkdir(parents=True, exist_ok=True); S = parse((ep / "script.md").read_text("utf8"))
    if "--tidy" in sys.argv: return tidy(ep, S)
    if first:
        k = next((i for i, s in enumerate(S["scenes"]) if s["id"] == first), None)
        if k is None: raise SystemExit(f"ไม่มีฉาก {first}")
        S["scenes"] = S["scenes"][k:]
    tl, stems = timeline(ep, S); name = "part-" + first if first else ep.name
    (out / "timeline.json").write_text(json.dumps(tl, ensure_ascii=False, indent=1), "utf8"); (out / f"{name}.srt").write_text(subtitles(tl), "utf8")
    for s in tl["scenes"]: print(f"{clock(s['t0'])} - {clock(s['t1'])}  {s['id']}")
    print(f"พูด {len(tl['lines'])} บรรทัด จบที่ {clock(tl['spoken'])} ทั้งตอน {clock(tl['duration'])}", flush=True)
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
