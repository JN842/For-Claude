"""ฟังเสียงพูดแทนคน: ให้ตัวฟังภาษาไทยเขียนตามที่ได้ยิน แล้วเทียบกับบท (Claude ฟังเสียงเองไม่ได้)
พูดแต่ละบรรทัดหลายแบบ เร็วช้าต่างกันนิดเดียว เก็บแบบที่ฟังตรงบทที่สุดไว้ใน voice/ บรรทัดที่ยังฟังไม่ตรงจะพิมพ์ออกมา ให้แก้คำอ่านใน readings.json หรือเปลี่ยนคำในบท

    pip install torch transformers                       ครั้งแรก (ตัวฟังโหลดเองครั้งเดียว 1.2 GB)
    python engine/listen.py episodes/ep01-ledger         ทุกบรรทัดที่ยังไม่เคยฟัง
    python engine/listen.py episodes/ep01-ledger pier,rain:2   ฟังใหม่ทั้งฉาก pier กับบรรทัดที่ 2 ของฉาก rain (นับจาก 0)
    ... --part 0/2                                        แบ่งงานเป็นสองส่วน รันพร้อมกันได้
"""
import json, os, pathlib, re, sys, time, warnings

warnings.filterwarnings("ignore")
import numpy as np, soundfile as sf
from reading import read, twice
from speak import speak, SR

EAR = os.environ.get("EAR", "airesearch/wav2vec2-large-xlsr-53-th")
TRY = (1, .97, 1.03, .94, 1.06, .91)      # ความเร็วที่ลอง เทียบกับความเร็วของบรรทัดนั้น
_ear = None


def hear(x):
    """คลื่นเสียง -> (ตัวหนังสือที่ได้ยิน, ความมั่นใจเฉลี่ยของตัวที่ลังเลที่สุด)"""
    global _ear
    import torch
    from scipy.signal import resample_poly
    if _ear is None:
        from transformers import Wav2Vec2ForCTC
        from transformers.utils import logging; logging.set_verbosity_error(); logging.disable_progress_bar()
        m = Wav2Vec2ForCTC.from_pretrained(EAR).eval(); f = pathlib.Path(EAR) / "vocab.json"
        if not f.exists(): from huggingface_hub import hf_hub_download; f = hf_hub_download(EAR, "vocab.json")
        _ear = m, {v: k for k, v in json.loads(pathlib.Path(f).read_text("utf8")).items()}
    m, V = _ear; y = resample_poly(np.pad(x, SR // 5), 2, 3).astype(np.float32); y = (y - y.mean()) / (y.std() + 1e-7)
    with torch.inference_mode(): p = m(torch.from_numpy(y)[None]).logits.softmax(-1)[0].numpy()
    g = p.argmax(1); keep = [i for i in range(len(g)) if V[g[i]] != "[PAD]" and (i == 0 or g[i] != g[i - 1])]
    c = sorted(float(p[i, g[i]]) for i in keep if V[g[i]] != "|")
    return "".join(V[g[i]] for i in keep).replace("|", " ").strip(), float(np.mean(c[:5])) if c else 0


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


def trim(r):
    """ช่วงเดียวกับที่ build.py ใช้จริงในวิดีโอ"""
    return r["audio"][int(max(0, r["phrases"][0][0] - .09) * SR): int((r["phrases"][-1][1] + .10) * SR)]


def best(text, v, tries=TRY, stop=0):
    out = []
    for k in tries:
        r = speak(text, **dict(v, speed=v.get("speed", 1) * k)); h, sure = hear(trim(r)); m = miss(text, h); out.append((m - sure + .8 * abs(k - 1), m, sure, k, h, r))
        if m <= stop and sure > .55: break
    return min(out, key=lambda q: q[0]), len(out)


def main():
    import build
    ep = pathlib.Path(sys.argv[1]); part = sys.argv[sys.argv.index("--part") + 1] if "--part" in sys.argv else "0/1"; i, n = map(int, part.split("/")); want = {}
    for q in (sys.argv[2].split(",") if len(sys.argv) > 2 and not sys.argv[2].startswith("-") else []): a, _, b = q.partition(":"); want.setdefault(a, set()).add(int(b) if b else None)
    d = ep / "voice"; d.mkdir(exist_ok=True); I = build.index(ep); jobs, seen = [], set()
    for sc in build.parse((ep / "script.md").read_text("utf8"))["scenes"]:
        for j, ln, who in ((j, ln, w) for j, ln in enumerate(sc["lines"]) for w in build.voice(ln)[1].get("choir") or [ln["who"]]):      # เสียงหมู่ตรวจทีละคน
            v = build.voice(ln, who)[0]; key = build.key(ln["text"], v); pick = sc["id"] in want and (None in want[sc["id"]] or j in want[sc["id"]])
            if key in seen or (not pick if want else key in I and "heard" in I[key] and (d / f"{key}.flac").exists()): continue
            seen.add(key); jobs.append((sc["id"], j, dict(ln, who=who), v, key))
    jobs = jobs[i::n]; t0 = time.time(); bad = []; print(f"ฟัง {len(jobs)} บรรทัด", flush=True)
    for q, (sc, j, ln, v, key) in enumerate(jobs):
        (_, m, sure, k, h, r), c = best(ln["text"], v); build.keep(ep, key, ln["text"], r, heard=h, miss=m, sure=round(sure, 2), at=k)
        if m: bad.append((m, sc, j, ln, h))
        print(f"{q + 1:3d}/{len(jobs)} {sc}:{j} {ln['who']} ลอง {c} แบบ ใช้ x{k} ผิด {m} | {ln['text']}" + (f"  ได้ยินว่า  {h}" if m else ""), flush=True)
    print(f"\nฟังตรงบท {len(jobs) - len(bad)}/{len(jobs)} บรรทัด {time.time() - t0:.0f} วินาที")
    for m, sc, j, ln, h in sorted(bad, key=lambda q: -q[0]): print(f"  {m:4.1f}  {sc}:{j} {ln['who']}: {ln['text']}\n        ได้ยินว่า {h}")


if __name__ == "__main__": main()
