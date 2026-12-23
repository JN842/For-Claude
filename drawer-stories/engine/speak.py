"""ข้อความไทย -> เสียงพูด + จังหวะปาก (viseme) + เวลาของแต่ละช่วงคำ

ใช้โมเดล MakHam ตัวใหญ่ของ PyThaiNLP (Apache-2.0 รันในเครื่อง ไม่ต้องมี API key) โหลดครั้งแรกครั้งเดียว 325 MB
โมเดลมีเสียงจริงสองคน หญิงกับชาย ตัวละครแต่ละตัวคือส่วนผสมของสองเสียงนี้ 1 = หญิงล้วน 0 = ชายล้วน
`mix` ผสมเนื้อเสียง (ใครเป็นคนพูด) · `tone` ผสมทำนองพูด (สูงต่ำ จังหวะ) ไม่ใส่ = เท่ากับ mix
ผสมในโมเดลแล้วเสียงยังเป็นธรรมชาติ ต่างจากการดัดเสียงทีหลังที่ทำให้พยัญชนะเพี้ยน
"""
import os, pathlib, re, warnings
import numpy as np

warnings.filterwarnings("ignore")
HOP = 600          # 1 หน่วยความยาวของโมเดล = 600 samples = 25 ms
SR = 24000
E = pathlib.Path(__file__).parent
REPO, FILES = "pythainlp/MakHamTTS", ("fastthaig2p_model/kokoro_thai.onnx", "fastthaig2p_model/newvoice_female.npy", "fastthaig2p_model/newvoice_male.npy", "fastthaig2p_model/config.json")

# หน่วยเสียง -> รูปปาก
VISEME = {}
for chars, v in [("mpb", "M"), ("fv", "F"), ("aɐʌɑæ", "A"), ("eɛəɤ", "E"), ("iɪɨɯ", "I"),
                 ("oɔ", "O"), ("uʊw", "U"), ("ln", "L"), ("sʃzʒtdkɡgŋʨʣʥʦcjrɾhʔʰ", "S")]:
    for c in chars: VISEME[c] = v
HOLD = set("ː→↘↗↑↓ʰʲˈˌ.")   # ไม่ใช่เสียงใหม่: ให้ปากค้างรูปเดิม
VOWEL = set("aeiouɯɤɔɛə")

_model = None


def _files():
    d = pathlib.Path(os.environ.get("MAKHAM", E / "models")); out = []
    for f in FILES:
        p = d / f if (d / f).exists() else d / pathlib.Path(f).name
        if not p.exists():
            from huggingface_hub import hf_hub_download
            print(f"กำลังโหลดเสียงพูด {f} (ครั้งแรกครั้งเดียว)", flush=True)
            try: hf_hub_download(REPO, f, local_dir=d)
            except Exception as e: raise SystemExit(f"โหลดโมเดลเสียงพูดจาก huggingface.co ไม่ได้: {e}\nต่อเน็ตแล้วรันใหม่ (บรรทัดที่เคยพูดแล้วอยู่ใน voice/ ไม่ต้องใช้โมเดล)")
            p = d / f
        out.append(p)
    return out


def _load():
    global _model
    if _model is None:
        import json, onnx, onnxruntime as ort
        big, fem, mal, cfg = _files(); g = onnx.load(str(big)); cut = "/Cast_3_output_0"
        # แทรกตัวคุมความยาวต่อหน่วยเสียง: ยาวอย่างน้อย floor หน่วย
        at = next(i for i, n in enumerate(g.graph.node) if cut in n.output)
        for n in g.graph.node: n.input[:] = ["dur1" if x == cut else x for x in n.input]
        g.graph.node.insert(at + 1, onnx.helper.make_node("Max", [cut, "floor"], ["dur1"]))
        g.graph.input.append(onnx.helper.make_tensor_value_info("floor", onnx.TensorProto.INT64, [1, "n"]))
        o = ort.SessionOptions(); o.intra_op_num_threads = int(os.environ.get("OMP_NUM_THREADS", "0") or 0)
        ses = ort.InferenceSession(g.SerializeToString(), o, providers=["CPUExecutionProvider"])
        _model = ses, json.loads(cfg.read_text("utf8"))["vocab"], np.load(fem)[0], np.load(mal)[0]
    return _model


def _floors(toks):
    """ความยาวขั้นต่ำ (หน่วยละ 25 ms) ให้พยัญชนะท้ายกับสระยาวชัด: สระสั้นมีตัวสะกด 2 · อาย/อาว 5 · สระยาวมีตัวสะกด 4 · สระยาวเปิด 3"""
    need = np.zeros(len(toks), np.int64); i = 0
    while i < len(toks):
        if toks[i] not in VOWEL:
            if toks[i] == "ʔ" and i + 1 < len(toks) and toks[i + 1] in VOWEL: need[i] = 2
            i += 1; continue
        j = i
        while j < len(toks) and (toks[j] in VOWEL or toks[j] == "ː"): j += 1
        coda = j < len(toks) and toks[j] in "jwmnŋptk"
        if j - i > 1:
            n = 5 if coda and toks[i] == "a" and toks[j] in "jw" else 4 if coda else 3
            for q in range(i, j): need[q] = max(need[q], (n + (j - i) - 1 - (q - i)) // (j - i))
        elif coda: need[i] = 2
        if coda: need[j] = max(need[j], 2)
        i = j
    return need


def _warp(x, pitch, formant, range_, breath, shake):
    """ดัดเสียงเพิ่มเฉพาะตัวละครที่จำเป็น (คนแก่ เด็ก) ผู้เล่ากับตัวเอกไม่ผ่านขั้นนี้"""
    if pitch == 1 and formant == 1 and range_ == 1 and not (breath or shake): return x
    import pyworld as pw
    x = x.astype(np.float64); f0, t = pw.harvest(x, SR, f0_floor=70, f0_ceil=600); f0 = pw.stonemask(x, f0, t, SR)
    # ช่วงปากปิดสนิท (เบากว่าสระข้างๆ เกิน 20 dB) ต้องเงียบจริง ไม่งั้น "ป้า" ฟังเป็น "บ้า"
    sq = np.concatenate([[0], np.cumsum(x ** 2)]); at = lambda q: np.clip((q * SR).astype(int), 0, len(x)); a, b = at(t - .004), at(t + .004) + 1
    e = np.sqrt((sq[np.minimum(b, len(x))] - sq[a]) / np.maximum(1, b - a)) + 1e-7
    quiet = e < np.lib.stride_tricks.sliding_window_view(np.pad(e, 24, "edge"), 49).max(1) * .1
    f0[quiet] = 0; sp = pw.cheaptrick(x, f0, t, SR); ap = pw.d4c(x, f0, t, SR); sp[quiet] *= .16; v = f0 > 0
    if v.any(): mean = np.exp(np.log(f0[v]).mean()); f0[v] = mean * pitch * (f0[v] / mean) ** range_
    if shake: f0 = f0 * (1 + shake * (.6 * np.sin(2 * np.pi * 4.7 * t) + .4 * np.sin(2 * np.pi * 6.3 * t + 1)))
    if breath: ap = ap + breath * (1 - ap)
    if formant != 1:
        n = sp.shape[1]; src = np.clip(np.arange(n) / formant, 0, n - 1); lo = np.floor(src).astype(int); hi = np.minimum(lo + 1, n - 1); w = src - lo
        sp = np.exp(np.log(sp[:, lo] + 1e-16) * (1 - w) + np.log(sp[:, hi] + 1e-16) * w); ap = ap[:, lo] * (1 - w) + ap[:, hi] * w
    y = pw.synthesize(f0, np.ascontiguousarray(sp), np.ascontiguousarray(np.clip(ap, 0, 1)), SR)
    return y[: len(x)].astype(np.float32)


def _stop_dead(y, toks, edge, rest):
    """คนไทยไม่ปล่อยลมหลังตัวสะกด ก ด บ กับหลังสระสั้น (นะ ค่ะ สิ) แต่โมเดลปล่อย เลยได้ยิน "ครับพึ" "นะฮะ" ตัดเสียงหลังปากปิดทิ้งทุกจุดที่มีจังหวะหยุด
    rest = ลำดับของเว้นวรรคในบท (เว้นวรรคอื่นใน toks คือรอยต่อคำ พูดติดกัน)"""
    y = y.copy(); tone = "→↘↗↑↓"; at = lambda t: int(max(0, t) * SR)
    for k in range(len(toks) - 1):
        if toks[k] not in "ptkʔ" or toks[k + 1] not in tone or (k + 2 < len(toks) and k + 2 not in rest): continue
        end = at(edge[k + 4] - .10) if k + 3 < len(toks) else len(y)      # เสียงจริงของคำถัดไปเริ่มก่อนเวลาที่โมเดลบอกไม่เกิน .1 วิ
        if toks[k] == "ʔ": i, n = at(edge[k + 1] - .01), int(.07 * SR)
        else: n = int(.008 * SR); a = at(edge[k + 1] - .07); i = a + int(np.convolve(y[a: a + int(.17 * SR)] ** 2, np.ones(n) / n, "same").argmin())
        if end - i - n < .02 * SR: continue
        y[i: i + n] *= np.cos(np.linspace(0, np.pi / 2, len(y[i: i + n]))) ** 2; y[i + n: end] = 0
        if end < len(y): f = int(.01 * SR); y[end: end + f] *= np.linspace(0, 1, f)
    return y


FADE = .045
END = re.compile("(คะ|ค่ะ|นะ|สิ|ล่ะ|จ้ะ|จ๊ะ|เถอะ)$")      # คำลงท้ายเสียงสั้น จบประโยคในตัวเอง


def _join(R, gap):
    """ต่อประโยคที่แยกกันพูดกลับเป็นบรรทัดเดียว เว้นหายใจราว .16 วินาที + gap"""
    out, vis, phr, t = [], [], [], 0.0; f = int(.015 * SR)
    for i, r in enumerate(R):
        P = r["phrases"]; a = int(max(0, P[0][0] - .08) * SR) if i else 0; b = int((P[-1][1] + .08) * SR) if i < len(R) - 1 else len(r["audio"]); x = r["audio"][a:b].copy(); off = t - a / SR
        if i: x[:f] *= np.linspace(0, 1, f); x = np.concatenate([np.zeros(int(gap * SR), x.dtype), x]); off += int(gap * SR) / SR
        if i < len(R) - 1: x[-f:] *= np.linspace(1, 0, f)
        out.append(x); t += len(x) / SR; vis += [[p + off, q + off, c] for p, q, c in r["visemes"]]; phr += [[p + off, q + off, c] for p, q, c in r["phrases"]]
    return dict(audio=np.concatenate(out), sr=SR, visemes=vis, phrases=phr, phonemes=" ".join(r["phonemes"] for r in R), drift=max((r["drift"] for r in R), key=abs))


def _breathe(y, toks, edge, rest, gap):
    """เติมความเงียบ gap วินาทีตรงเว้นวรรคในบท เฉพาะจุดที่เสียงเบาลงจริง (จุดที่พูดติดกันปล่อยไว้ ตัดแล้วจะสะดุด)
    ยกเว้นหลังสระสั้นกลางประโยค (โต๊ะ จะ) หยุดได้เสมอ เพราะคนไทยปิดคอตรงนั้นอยู่แล้ว
    สั่งให้โมเดลยืดช่องว่างเองไม่ได้ มันจะเติมเสียงแปลกปลอมเข้ามา"""
    n, f = int(.012 * SR), int(.012 * SR); e = np.sqrt(np.convolve(y ** 2, np.ones(n) / n, "same") + 1e-12); cut, soft, late = [], set(), np.zeros(len(edge))
    for i in sorted(rest):
        a, b = int(max(0, edge[i + 1] - .10) * SR), int((edge[i + 2] - .11) * SR)       # เสียงซ่าของ ส ซ ฟ คำถัดไปเริ่มก่อนเวลาที่โมเดลบอก .1 วิ ห้ามตัดกลางเสียงนั้น
        if i > 1 and toks[i - 2] == "ʔ" and i + 1 < len(toks) and toks[i + 1] in "jwrlmnŋh":      # โต๊ะ|มี เสียงก้องต่อกันไม่มีจุดเงียบ: ตัดตรงที่เบาที่สุดรอบรอยต่อ
            a = int((edge[i + 1] - .055) * SR); b = a + int(.055 * SR); m = a + int(e[a:b].argmin()); cut.append(m); soft.add(m); late[i + 2:] += gap; continue
        if b - a < n: continue
        m = a + int(e[a:b].argmin())
        if e[m] < .1 * min(e[max(0, a - SR // 4): a + 1].max(), e[b: b + SR // 4].max()): cut.append(m); late[i + 2:] += gap
    if not (gap and cut): return y, edge
    y = y.copy(); hush = np.zeros(int(gap * SR), y.dtype)
    for m in cut: q = int(FADE * SR) if m in soft else f; y[m - q: m] *= np.cos(np.linspace(0, np.pi / 2, q)) ** 1.5; y[m: m + f] *= np.linspace(0, 1, f)      # หลังสระสั้นค่อยๆ เบาลง ถ้าตัดฉับจะฟังเป็น "คัด"
    return np.concatenate([q for x in np.split(y, cut) for q in (x, hush)][:-1]), edge + late


def speak(text, mix=1.0, tone=None, speed=1.0, pitch=1.0, formant=1.0, range_=1.0, breath=0.0, shake=0.0, gap=0.0, say=None):
    """คืน dict: audio(float32 24k), visemes[[t0,t1,รูปปาก]], phrases[[t0,t1,คำ]]
    gap = วินาทีของความเงียบที่เติมตรงเว้นวรรคในบท · say = คำอ่านพิเศษของบรรทัดนี้ (ใช้แทน text ตอนออกเสียง แบ่งช่วงเท่ากัน)"""
    from reading import read
    ses, vocab, fem, mal = _load(); parts = text.split(); heard = (say or text).split()
    if len(heard) != len(parts): raise SystemExit(f"คำอ่านพิเศษต้องมีจำนวนช่วงเท่าบท: {text} / {say}")
    # "นะคะ ร้านนี้" พูดรวดเดียวเสียงจะกลืนเป็น "นาคราน" ตัดกลางก็ฟังเป็น "นะคัด" เลยแยกพูดเป็นสองประโยคแล้วต่อกัน
    if at := [i for i in range(1, len(parts)) if END.search(heard[i - 1]) and read(heard[i])[0] in "jwrlmnŋh"]:
        own = dict(mix=mix, tone=tone, speed=speed, pitch=pitch, formant=formant, range_=range_, breath=breath, shake=shake, gap=gap); cut = [0, *at, len(parts)]
        return _join([speak(" ".join(parts[a:b]), **own, say=" ".join(heard[a:b])) for a, b in zip(cut, cut[1:])], gap)
    toks, owner = [], []
    for i, p in enumerate(heard):
        if i: toks.append(" "); owner.append(-1)
        for c in read(p):
            if c in vocab: toks.append(c); owner.append(i)
    rest = {i for i, o in enumerate(owner) if o < 0}
    ids = np.array([[0] + [vocab[c] for c in toks] + [0]], np.int64); pad = lambda q: np.concatenate([[0], q, [0]]).astype(np.int64)[None]
    w = np.repeat([mix, mix if tone is None else tone], 128)          # 128 ตัวแรกคือเนื้อเสียง 128 ตัวหลังคือทำนองพูด
    out = ses.run(None, {"input_ids": ids, "ref_s": (w * fem.reshape(256) + (1 - w) * mal.reshape(256)).astype(np.float32)[None], "speed": np.array([speed], np.float32),
                         "floor": pad(_floors(toks))})
    audio = np.asarray(out[0]).reshape(-1).astype(np.float32); edge = np.concatenate([[0], np.cumsum(np.asarray(out[1]).reshape(-1).astype(int))]) * HOP / SR
    drift = len(audio) / SR - float(edge[-1]); audio, edge = _breathe(_stop_dead(_warp(audio, pitch, formant, range_, breath, shake), toks, edge, rest), toks, edge, rest, gap)
    vis, phr = [], [[None, None, p] for p in parts]
    for k, c in enumerate(toks):
        t0, t1, o = float(edge[k + 1]), float(edge[k + 2]), owner[k]
        if o >= 0: phr[o][0] = t0 if phr[o][0] is None else phr[o][0]; phr[o][1] = t1
        if c in HOLD and vis: vis[-1][1] = t1; continue
        s = VISEME.get(c, "X")
        if vis and vis[-1][2] == s: vis[-1][1] = t1
        else: vis.append([t0, t1, s])
    return dict(audio=audio, sr=SR, visemes=vis, phrases=phr, phonemes="".join(toks), drift=drift)


if __name__ == "__main__":
    import argparse, json, soundfile as sf
    a = argparse.ArgumentParser(); a.add_argument("text"); a.add_argument("-o", default="out.wav")
    for k, d in (("mix", 1.0), ("tone", None), ("speed", 1.0), ("pitch", 1.0), ("formant", 1.0), ("range_", 1.0), ("breath", 0.0), ("shake", 0.0), ("gap", 0.0)): a.add_argument("--" + k.strip("_"), dest=k, type=float, default=d)
    a = a.parse_args(); kw = vars(a); o = kw.pop("o"); r = speak(**kw); sf.write(o, r["audio"], r["sr"])
    print(json.dumps({k: r[k] for k in ("phonemes", "phrases", "drift")}, ensure_ascii=False))
