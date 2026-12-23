"""ห้องอัดเสียง: ให้นักพากย์ (actor.py) พูดทุกบรรทัดหลายแบบ แล้วให้ตัวฟังภาษาไทยตรวจแทนคน (Claude ฟังเสียงเองไม่ได้)
แต่ละบรรทัดเก็บแบบที่ฟังตรงบทที่สุด จังหวะพอดี เสียงเป็นคนเดิม และมีชีวิตชีวาไว้ใน voice/ บรรทัดที่ยังฟังไม่ตรงจะพิมพ์ออกมาท้ายสุด

    python engine/listen.py episodes/ep01-ledger                 อัดทุกบรรทัดที่ยังไม่มีเสียง
    python engine/listen.py episodes/ep01-ledger pier,ward:2     อัดใหม่ทั้งฉาก pier กับบรรทัดที่ 2 ของฉาก ward (นับจาก 0) เก็บของใหม่เฉพาะเมื่อดีกว่าเดิม
    python engine/listen.py episodes/ep01-ledger --fix           อัดใหม่เฉพาะบรรทัดที่ยังฟังผิด เนือย เร็วไป หรือเงียบกลางประโยคนานไป
    ... --takes 4                                                ลองบรรทัดละกี่แบบ (ปกติ 2)
    python engine/listen.py --audition ป้าแดง "คำบรรยายเสียง" "ประโยคที่คนนี้น่าจะพูด"
                                                                 แต่งเสียงตัวละครใหม่ 6 แบบไว้ใน engine/cast/audition/ เลือกแล้วใช้ --cast
    python engine/listen.py --cast ป้าแดง engine/cast/audition/ป้าแดง-3.flac [1.2]
                                                                 ตั้งเป็นเสียงประจำตัว แล้วเพิ่มชื่อใน engine/voices.json
                                                                 ตัวเลขท้าย = เร่งเสียงต้นแบบ ตัวละครจะติดจังหวะนั้นไปทุกบรรทัด (แก้เสียงเนือยได้ผลที่สุด)
"""
import functools, json, os, pathlib, re, sys, time, warnings

warnings.filterwarnings("ignore")
import numpy as np
from reading import read, sound, split, twice

E = pathlib.Path(__file__).parent
SR = 48000
EAR = os.environ.get("EAR", "airesearch/wav2vec2-large-xlsr-53-th")
VISEME = {c: v for chars, v in (("mpb", "M"), ("fv", "F"), ("aɐʌɑæ", "A"), ("eɛəɤ", "E"), ("iɪɨɯ", "I"), ("oɔ", "O"), ("uʊw", "U"), ("ln", "L"), ("sʃzʒtdkɡgŋʨʣʥʦcjrɾhʔʰ", "S")) for c in chars}      # หน่วยเสียง -> รูปปาก
VOWEL = set("aeiouɯɤɔɛə"); SILENT = set("→↘↗↑↓ʰʲˈˌ. ")
_ear = None


# ---------- ตัวฟัง ----------
def ear(x):
    """คลื่นเสียง 48k -> คะแนนของทุกตัวอักษร ทีละ 20 ms (เริ่มก่อนเสียง .2 วินาที)"""
    global _ear
    import torch
    from scipy.signal import resample_poly
    if _ear is None:
        from transformers import Wav2Vec2ForCTC
        from transformers.utils import logging; logging.set_verbosity_error(); logging.disable_progress_bar()
        m = Wav2Vec2ForCTC.from_pretrained(EAR).eval(); f = pathlib.Path(EAR) / "vocab.json"
        if not f.exists(): from huggingface_hub import hf_hub_download; f = hf_hub_download(EAR, "vocab.json")
        _ear = m, json.loads(pathlib.Path(f).read_text("utf8"))
    y = resample_poly(np.pad(x, SR // 5), 1, 3).astype(np.float32); y = (y - y.mean()) / (y.std() + 1e-7)
    with torch.inference_mode(): return _ear[0](torch.from_numpy(y)[None]).logits.log_softmax(-1)[0].numpy()


def spell(L):
    """คะแนน -> (ตัวหนังสือที่ได้ยิน, ความมั่นใจเฉลี่ยของตัวที่ลังเลที่สุด)"""
    N = {v: k for k, v in _ear[1].items()}; g = L.argmax(1); keep = [i for i in range(len(g)) if N[g[i]] != "[PAD]" and (i == 0 or g[i] != g[i - 1])]
    c = sorted(float(np.exp(L[i, g[i]])) for i in keep if N[g[i]] != "|"); return "".join(N[g[i]] for i in keep).replace("|", " ").strip(), float(np.mean(c[:5])) if c else 0


def hear(x): return spell(ear(x))


def units(text):
    """คำอ่านเป็นหน่วยเสียงล้วน ใช้เทียบโดยไม่สนใจตัวสะกดที่ต่างแต่อ่านเหมือนกัน (กฎ/กด เก้า/ก้าว)"""
    return [c for w in twice(text).split() for c in re.sub(r"[ .ʔ]", "", read(w))]


def dist(a, b, w=lambda c: 1):
    d = [0.0]
    for c in b: d.append(d[-1] + w(c))
    for x in a:
        p, d[0] = d[0], d[0] + w(x)
        for j, y in enumerate(b, 1): p, d[j] = d[j], min(d[j] + w(x), d[j - 1] + w(y), p + (0 if x == y else 1))
    return d[-1]


def miss(want, got):
    """ฟังผิดกี่หน่วย: เอาค่าที่น้อยกว่าระหว่างเทียบตัวหนังสือ (ไม่นับวรรค) กับเทียบเสียงอ่าน (สระสั้นยาวผิด นับ .3)"""
    full = lambda s: re.sub(r"\s", "", twice(s))
    return round(min(dist(full(want), full(got)), dist(units(want), units(got), lambda c: .3 if c == "ː" else 1)), 1)


# ---------- เวลาของคำกับรูปปาก ----------
def align(L, text):
    """เวลา (วินาที) ที่ได้ยินตัวอักษรแต่ละตัวของบท: หาเส้นทางที่เข้ากับเสียงจริงที่สุด"""
    V = _ear[1]; C = [(i, V[c]) for i, c in enumerate(text) if c in V and not c.isspace()]; n = 2 * len(C) + 1; hush = np.logaddexp(L[:, V["[PAD]"]], L[:, V["|"]])
    S = np.empty((len(L), n)); S[:, ::2] = hush[:, None]; S[:, 1::2] = L[:, [c for _, c in C]]; D = np.full(n, -np.inf); D[:2] = S[0, :2]; back = np.zeros((len(L), n), np.int8)
    jump = np.zeros(n, bool); jump[3::2] = [a[1] != b[1] for a, b in zip(C, C[1:])]      # ข้ามช่วงเงียบระหว่างตัวอักษรที่ต่างกันได้
    for t in range(1, len(L)):
        c = np.stack([D, np.concatenate([[-np.inf], D[:-1]]), np.where(jump, np.concatenate([[-np.inf] * 2, D[:-2]]), -np.inf)]); back[t] = c.argmax(0); D = c.max(0) + S[t]
    k = n - 1 if D[-1] >= D[-2] else n - 2; at = {}
    for t in range(len(L) - 1, -1, -1):
        if k % 2: at.setdefault(k // 2, []).append(t)
        k -= int(back[t, k])
    return {C[j][0]: (min(f) * .02 - .19, max(f) * .02 - .17) for j, f in at.items()}


def timing(x, text, L=None):
    """-> (phrases [[เริ่ม, จบ, ช่วงคำ]], visemes [[เริ่ม, จบ, รูปปาก]])"""
    P = text.split(); full = [twice(p).replace(" ", "") for p in P]; at = align(ear(x) if L is None else L, "".join(full)); n = SR // 100; m = len(x) // n; e = np.sqrt((x[: m * n].reshape(m, n) ** 2).mean(1)); loud = e > max(e.max() * .035, 1e-4)
    first, q = [], 0
    for p in full: first.append(q); q += len(p)
    T = lambda i, j, end: next((at[k][end] for k in (range(j - 1, i - 1, -1) if end else range(i, j)) if k in at), None); span = [[T(i, i + len(p), 0), T(i, i + len(p), 1)] for i, p in zip(first, full)]
    for i, s in enumerate(span):
        if s[0] is None: s[0] = span[i - 1][1] if i else 0.0
        if s[1] is None: s[1] = s[0] + .1
    for i, s in enumerate(span):      # ขยายไปถึงจุดที่เสียงเริ่มจริงและจบจริง
        lo = span[i - 1][1] if i else 0; hi = span[i + 1][0] - .03 if i + 1 < len(span) else len(x) / SR; k = int(s[0] * 100)
        while k > max(0, lo * 100, s[0] * 100 - 30) and loud[min(k - 1, m - 1)]: k -= 1
        s[0] = max(0, min(s[0], k / 100)); k = int(s[1] * 100)
        while k < min(m - 1, hi * 100, s[1] * 100 + 60) and loud[k]: k += 1
        s[1] = min(len(x) / SR, max(s[1], k / 100))
    vis = []
    for (a, b), p, f, i in zip(span, P, full, first):
        W = list(split(p)); W = W if "".join(W) == f else [f]; q, S = i, []
        for w in W: S.append(T(q, q + len(w), 0)); q += len(w)
        S[0] = a; S = [s if s is not None else S[k - 1] for k, s in enumerate(S)] + [b]
        for w, s, t in zip(W, S, S[1:]):
            ph = [c for c in sound([w]) if c not in SILENT]; g = [1.5 if c == "ː" else 1.6 if c in VOWEL else .8 for c in ph]; u = np.concatenate([[0], np.cumsum(g)]) / max(sum(g), 1e-6) * max(t - s, .02) + s
            for c, j, k in zip(ph, u, u[1:]):
                v = vis[-1][2] if c == "ː" and vis else VISEME.get(c, "S")
                if vis and vis[-1][2] == v and j - vis[-1][1] < .03: vis[-1][1] = float(k)
                else: vis.append([float(j), float(k), v])
    return [[float(a), float(b), p] for (a, b), p in zip(span, P)], vis


# ---------- คัดแบบที่ดีที่สุด ----------
def pitch(x):
    """เสียงสูงต่ำทีละ 10 ms เป็นครึ่งเสียง (เทียบ 100 Hz) เฉพาะช่วงที่มีเสียงก้อง"""
    import pyworld as pw
    from scipy.signal import resample_poly
    y = resample_poly(x, 1, 3).astype(np.float64); f, _ = pw.dio(y, 16000, f0_floor=65, f0_ceil=520, frame_period=10); f = f[f > 0]; return 12 * np.log2(f / 100) if len(f) > 8 else np.zeros(1)


def tone(x):
    """โทนเสียงเฉลี่ย 26 ช่วงความถี่ ใช้ดูว่ายังเป็นคนเดิมไหม"""
    n = 2048; x = np.pad(x, (0, max(0, 3 * n - len(x)))); F = np.abs(np.fft.rfft(np.lib.stride_tricks.sliding_window_view(x, n)[::n // 2] * np.hanning(n))) ** 2; e = F.sum(1); F = F[e >= np.percentile(e, 45)].mean(0)
    k = np.geomspace(120, 9000, 27) * n / SR; b = np.array([10 * np.log10(F[int(np.ceil(a)): max(int(np.ceil(a)) + 1, int(np.ceil(c)))].mean() + 1e-12) for a, c in zip(k, k[1:])]); return b - b.mean()


@functools.lru_cache(None)
def face(ref): import soundfile as sf; return tone(sf.read(E / "cast" / ref, dtype="float32")[0])
def like(x, v): return round(float(np.corrcoef(tone(x), face(v["ref"]))[0, 1]), 2) if v.get("ref") else 1.0      # 1 = เหมือนเสียงประจำตัวเป๊ะ (คนละคนมักได้ต่ำกว่า .85)
@functools.lru_cache(None)
def syllables(text): return sum(c in VOWEL for c in re.sub("(?<=[aeiouɯɤɔɛə])[aeiouɯɤɔɛə]", "", "".join(units(text))))


def judge(x, text, v={}):
    """ตรวจหนึ่งแบบ -> dict(miss, sure, heard, pace, hush, move, high, hiss, like, phrases, visemes)"""
    L = ear(x); h, sure = spell(L); m = miss(text, h); P, V = timing(x, text, L); n = SR // 100; a, b = int(P[0][0] * 100), int(P[-1][1] * 100); e = np.sqrt((x[: len(x) // n * n].reshape(-1, n) ** 2).mean(1)); quiet = e[a:b] < e.max() * .03
    runs = [len(r) / 100 for r in np.split(np.arange(len(quiet)), np.flatnonzero(np.diff(quiet.astype(int))) + 1) if len(r) and quiet[r[0]]]; talk = max(.1, (~quiet).sum() / 100)
    st = pitch(x[int(P[0][0] * SR): int(P[-1][1] * SR)]); hiss = 20 * np.log10((np.percentile(e, 5) + 1e-7) / np.sqrt((x[np.abs(x) > .1 * np.abs(x).max()] ** 2).mean()))
    return dict(miss=m, sure=round(sure, 2), heard=h, pace=round(float(syllables(text) / talk), 2), hush=round(max(runs, default=0), 2), move=round(float(st.std()), 2), high=round(float(np.median(st)), 1), hiss=round(float(hiss)), like=like(x, v), phrases=P, visemes=V)


def lost(r, text, v): h = r["heard"].replace(" ", ""); t = text.replace(" ", ""); return [w for w in v.get("must", ()) if h.count(w) < t.count(w)] if r["miss"] else []      # คำสำคัญของเรื่องที่ยังฟังไม่ชัด
def far(r, v): return abs(r["high"] - v["home"]) if "home" in v else 0      # ห่างจากระดับเสียงปกติของตัวนี้กี่ครึ่งเสียง


def score(r, text, v):
    """คะแนนรวมของหนึ่งแบบ ยิ่งน้อยยิ่งดี: ฟังผิด + คำสำคัญไม่ชัด + เนือยหรือเร็วไป + เงียบกลางประโยค + เสียงหลุดเป็นคนอื่น + เสียงซ่า - น้ำเสียงที่ขยับ"""
    lo, hi = v.get("pace", (4.3, 6.2)); long = syllables(text) > 4; off = max(0, lo - r["pace"], r["pace"] - hi) if long else 0
    return round(r["miss"] + 1.5 * len(lost(r, text, v)) - .8 * r["sure"] + 1.2 * off + 2.5 * max(0, r["hush"] - .7) + .7 * max(0, far(r, v) - 2.5) + (4 if long else 2) * max(0, .88 - r.get("like", 1)) + .1 * max(0, r["hiss"] + 36) - .25 * min(r["move"], 5) * long, 2)


def weak(r, text, v):
    """บรรทัดที่ควรอัดใหม่: ฟังผิดเกินที่ตัวฟังพลาดเองตามปกติ คำสำคัญไม่ชัด จังหวะไม่ดี หรือเสียงไม่ใช่คนเดิม"""
    slip = max(1.5, .03 * len(text)); return r["miss"] > slip or bool(lost(r, text, v)) or score(r, text, v) > slip - .4 or far(r, v) > 4.5 or r.get("like", 1) < (.72 if syllables(text) > 4 else .5)


def clean(x, text, v):
    """ตรวจ + ถ้าโมเดลพูดเกินบทก่อนหรือหลังประโยค ตัดส่วนเกินทิ้งแล้วตรวจใหม่ -> (ผล, เสียง)"""
    r = judge(x, text, v)
    if r["miss"] > 1:
        y = x[max(0, int((r["phrases"][0][0] - .15) * SR)): int((r["phrases"][-1][1] + .3) * SR)]
        if len(x) - len(y) > .35 * SR and len(y) > .3 * SR and score(q := judge(y, text, v), text, v) < score(r, text, v): return q, y
    return r, x


def aloud(text, v):
    """คำที่นักพากย์อ่านผิด เขียนตามเสียงให้อ่าน (หัวบท อ่านว่า: น้าอร = น้าออน) ซับไตเติลยังสะกดตามบท"""
    for a, b in v.get("say", {}).items(): text = text.replace(a, b)
    return text


def record(ep, jobs, takes=2, keep=False):
    """jobs = [(ป้ายบอกตำแหน่ง, ข้อความ, ค่าเสียง)] อัดทีเดียวทั้งหมด เก็บแบบที่ดีที่สุดของแต่ละบรรทัด · keep = ของเดิมอยู่ในการแข่งขันด้วย"""
    import build
    from actor import Actor
    I = build.index(ep); W = []; t0 = time.time()
    for k in range(takes):
        for i, (_, text, v) in enumerate(jobs): W.append((i, dict(text=aloud(text, v), ask=v.get("ask"), ref=v.get("ref") and str(E / "cast" / v["ref"]), seed=1 + k + (I.get(build.key(text, v), {}).get("tried", 0) if keep else 0), most=int(len(text) * .7) + 24)))
    W.sort(key=lambda w: -len(w[1]["text"])); got, left = {}, [takes] * len(jobs); bad = []; done = 0; print(f"อัด {len(jobs)} บรรทัด บรรทัดละ {takes} แบบ", flush=True); A = Actor()
    for j, x in A.say([w for _, w in W]):
        i = W[j][0]; tag, text, v = jobs[i]; r, x = clean(x, text, v); r["seed"] = W[j][1]["seed"]; left[i] -= 1
        if i not in got or score(r, text, v) < score(got[i][0], text, v): got[i] = r, x
        if left[i]: continue
        r, x = got.pop(i); key = build.key(text, v); old = I.get(key) if keep else None; done += 1; win = not old or score(r, text, v) < score(old, text, v); tried = takes + (old or {}).get("tried", 0)
        if win: build.keep(ep, key, text, x, **{q: z for q, z in r.items()}, tried=tried)
        else: build.keep(ep, key, text, None, tried=tried)
        s = r if win else old
        if weak(s, text, v): bad.append((score(s, text, v), tag, text, f"{s['heard']}  (เร็ว {s['pace']} เสียงห่างจากปกติ {far(s, v):.1f} เหมือนตัวเอง {s.get('like', 1)})"))
        print(f"{done:3d}/{len(jobs)} {time.time() - t0:4.0f} วิ  {tag}  ผิด {s['miss']} เร็ว {s['pace']} ขยับ {s['move']} เงียบ {s['hush']}{'' if win else ' (ของเดิมดีกว่า)'} | {text}", flush=True)
    print(f"\nผ่าน {len(jobs) - len(bad)}/{len(jobs)} บรรทัด {time.time() - t0:.0f} วินาที")
    for m, tag, text, h in sorted(bad, reverse=True): print(f"  {m:4.1f}  {tag}: {text}\n        ได้ยินว่า {h}")


def neat(x, text):
    """เสียงตัวอย่างของตัวละคร: ตัดหัวท้ายที่เงียบ ปรับความดังให้เท่ากันทุกตัว"""
    P, _ = timing(x, text); x = x[max(0, int((P[0][0] - .08) * SR)): int((P[-1][1] + .25) * SR)].copy(); n = SR // 50; x[:n] *= np.linspace(0, 1, n); x[-4 * n:] *= np.linspace(1, 0, 4 * n)
    return x * min(.1 / np.sqrt((x[np.abs(x) > .1 * np.abs(x).max()] ** 2).mean()), .9 / np.abs(x).max())


def audition(name, ask, text, takes=6):
    """แต่งเสียงตัวละครใหม่หลายแบบตามคำบรรยาย เรียงจากที่ตัวฟังฟังชัดที่สุด"""
    import soundfile as sf
    from actor import Actor
    d = E / "cast/audition"; d.mkdir(parents=True, exist_ok=True); R = []
    for j, x in Actor().say([dict(text=text, ask=ask, seed=100 + k, most=int(len(text) * .7) + 24) for k in range(takes)]): r = judge(x, text); f = d / f"{name}-{j + 1}.flac"; sf.write(f, neat(x, text), SR, subtype="PCM_16"); R.append((r["miss"] - r["sure"], f, r))
    for _, f, r in sorted(R, key=lambda q: q[0]): print(f"{f}  ผิด {r['miss']} มั่นใจ {r['sure']} เร็ว {r['pace']} ระดับเสียง {100 * 2 ** (r['high'] / 12):.0f} Hz  ได้ยินว่า {r['heard']}")


def main():
    import build
    if sys.argv[1] == "--audition": return audition(*sys.argv[2:5])
    if sys.argv[1] == "--cast":
        import subprocess, tempfile
        name, src, k = sys.argv[2], sys.argv[3], float((sys.argv[4:] or [1])[0])
        with tempfile.TemporaryDirectory() as d: t = f"{d}/a.flac"; subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-af", f"atempo={k}", "-ar", str(SR), "-ac", "1", "-sample_fmt", "s16", t], check=True); (E / "cast").mkdir(exist_ok=True); (E / f"cast/{name}.flac").write_bytes(pathlib.Path(t).read_bytes())
        return print("ตั้งเสียงของ", name, "แล้ว")
    ep = pathlib.Path(sys.argv[1]); opt = lambda k, d: type(d)(sys.argv[sys.argv.index(k) + 1]) if k in sys.argv else d; want = {}
    for q in (sys.argv[2].split(",") if len(sys.argv) > 2 and not sys.argv[2].startswith("-") else []): a, _, b = q.partition(":"); want.setdefault(a, set()).add(int(b) if b else None)
    I = build.index(ep); jobs, seen = [], set()
    for sc in build.parse((ep / "script.md").read_text("utf8"))["scenes"]:
        for j, ln, who in ((j, ln, w) for j, ln in enumerate(sc["lines"]) for w in build.voice(ln)[1].get("choir") or [ln["who"]]):      # เสียงหมู่ตรวจทีละคน
            v = build.voice(ln, who)[0]; key = build.key(ln["text"], v); pick = sc["id"] in want and (None in want[sc["id"]] or j in want[sc["id"]])
            have = key in I and (ep / f"voice/{key}.flac").exists(); fix = "--fix" in sys.argv
            if key in seen or (not pick if want else have and not (fix and weak(I[key], ln["text"], v))): continue
            seen.add(key); jobs.append((f"{sc['id']}:{j} {who}", ln["text"], v))
    if jobs: record(ep, jobs, opt("--takes", 2), bool(want) or "--fix" in sys.argv)
    else: print("ทุกบรรทัดมีเสียงแล้ว")


if __name__ == "__main__": main()
