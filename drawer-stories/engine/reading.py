"""คำอ่าน: ข้อความไทย -> หน่วยเสียง
ตัวตัดคำที่มากับโมเดลหยิบคำยาวสุดก่อน "อีกรอบ" เลยอ่านเป็น "อี-กรอบ" ที่นี่เลือกแบบที่คนไทยใช้คำพวกนั้นบ่อยที่สุดแทน
คำไหนยังอ่านไม่ถูก ใส่คำอ่านใน engine/readings.json

    python engine/reading.py episodes/ep01-ledger          ก่อนทำเสียง: จุดที่เสี่ยงอ่านผิดในบท
    python engine/reading.py episodes/ep01-ledger --all    คำอ่านของทุกช่วงคำ
"""
import functools, json, math, pathlib, re, sys

E = pathlib.Path(__file__).parent
MARK = set("ะัาำิีึืฺุู็่้๊๋์ํๅๆ")          # ตัวที่ขึ้นต้นคำไม่ได้


@functools.lru_cache(None)
def _tools():
    from pythaitts.pretrained.fastthaig2p.g2p import G2P
    from pythainlp.corpus import tnc, ttc
    g = G2P(custom_dict=json.loads((E / "readings.json").read_text("utf8")))
    a, b = dict(tnc.unigram_word_freqs()), dict(ttc.unigram_word_freqs()); na, nb = sum(a.values()), sum(b.values())
    return g, lambda w: 0.0 if w in g._custom_ipa else math.log((a.get(w, 0) / na + b.get(w, 0) / nb) / 2 + 1e-8)   # คำที่เรากำหนดคำอ่านเอง ได้สิทธิ์ก่อนเสมอ


def twice(text):
    """เขียนไม้ยมกออกมาเต็มๆ: ขีดแฉกรอบๆ -> ขีดแฉกรอบ รอบ (ตัดคำก่อน ไม่ให้ซ้ำผิดคำเป็น "กรอบ")"""
    return re.sub(r"([\u0E01-\u0E45\u0E47-\u0E4E]+)\s*ๆ", lambda m: f"{m[1]} {_ways(m[1])[0][1][-1]}", text)


def _norm(text):
    from pythaitts.pretrained.fastthaig2p.normalizer import normalize
    g, _ = _tools(); return re.sub(r"(?<=[\u0E00-\u0E7F]) (?=[\u0E00-\u0E7F])", "", normalize(twice(text), custom_dict=g._custom_dict)).strip()


def _ways(t, keep=1):
    """แบบตัดคำที่น่าจะเป็นที่สุด keep แบบ: [(คะแนน, (คำ, ...)), ...]"""
    g, lp = _tools(); known = lambda w: w in g._custom_ipa or w in g._ipa; n = len(t)
    @functools.lru_cache(None)
    def go(i):
        if i == n: return [(0.0, ())]
        out = []; latin = re.match(r"[A-Za-z']+|[^\u0E00-\u0E7F]", t[i:])
        for j in [i + latin.end()] if latin else range(i + 1, min(n, i + 24) + 1):
            if j < n and t[j] in MARK: continue
            w = t[i:j]; s = 0.0 if latin else lp(w) if known(w) else -20 - 4 * (j - i)        # คำที่ไม่มีในพจนานุกรม อ่านตามกฎสะกด
            out += [(s + r, (w,) + ws) for r, ws in go(j)]
        out.sort(key=lambda q: -q[0]); best, seen = [], set()
        for s, ws in out:
            k = ws if keep == 1 else sound(ws)
            if k not in seen: seen.add(k); best.append((s, ws))
            if len(best) == keep: break
        return best
    return go(0)


def _ipa(w):
    from pythaitts.pretrained.fastthaig2p.en_g2p import en_g2p
    from pythaitts.pretrained.fastthaig2p.fallback import fallback_g2p
    g, _ = _tools(); return g._custom_ipa.get(w) or g._ipa.get(w) or (en_g2p(w) if re.fullmatch(r"[A-Za-z']+", w) else fallback_g2p(w))


def sound(words):
    from pythaitts.pretrained.fastthaig2p.kokoro import ipa_to_kokoro
    return ipa_to_kokoro(" ".join(_ipa(w) for w in words if w.strip())).strip()


@functools.lru_cache(None)
def split(text): return _ways(_norm(text))[0][1]


@functools.lru_cache(None)
def read(text):
    """หน่วยเสียงของช่วงคำหนึ่งช่วง (ไม่มีเว้นวรรค)"""
    return sound(split(text))


def doubts(text):
    """จุดเสี่ยงของช่วงคำนี้: ตัดคำได้อีกแบบที่เป็นไปได้พอกัน หรือคำที่พจนานุกรมอ่านไม่ตรงกับกฎสะกด หรือคำที่ไม่มีในพจนานุกรม"""
    from pythaitts.pretrained.fastthaig2p.fallback import fallback_g2p
    from pythaitts.pretrained.fastthaig2p.kokoro import ipa_to_kokoro
    g, _ = _tools(); W = _ways(_norm(text), 2); out = []; flat = lambda s: re.sub(r"[ː.ʔ ]", "", s)
    if len(W) > 1 and W[0][0] - W[1][0] < 4 and flat(sound(W[0][1])) != flat(sound(W[1][1])): out.append(f"ตัดได้อีกแบบ: {'-'.join(W[1][1])}")
    for w in W[0][1]:
        if w in g._custom_ipa or not re.search(r"[\u0E00-\u0E7F]", w): continue
        if w not in g._ipa: out.append(f"ไม่มีในพจนานุกรม: {w} อ่านตามกฎว่า {sound([w])}")
        elif flat(sound([w])) != flat(r := ipa_to_kokoro(fallback_g2p(w)).strip()): out.append(f"{w} อ่านว่า {sound([w])} แต่กฎสะกดว่า {r}")
    return out


if __name__ == "__main__":
    from build import parse
    seen = {}
    for sc in parse((pathlib.Path(sys.argv[1]) / "script.md").read_text("utf8"))["scenes"]:
        for ln in sc["lines"]:
            for p in ln["text"].split(): seen.setdefault(p, sc["id"])
    bad = 0
    for p, sc in seen.items():
        d = doubts(p); bad += bool(d)
        if d or "--all" in sys.argv: print(f"{sc:10s} {'-'.join(split(p))}   {read(p)}" + "".join(f"\n{'':13s}⚠ {x}" for x in d))
    print(f"{len(seen)} ช่วงคำ ควรดู {bad} (อ่านผิดให้ใส่คำอ่านใน engine/readings.json)")
