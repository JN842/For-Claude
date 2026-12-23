"""เพลง บรรยากาศ และเสียงประกอบ สังเคราะห์เองทั้งหมด (ไม่มีลิขสิทธิ์ใคร) แล้วผสมกับเสียงพูด
หลักของช่องนี้: เสียงพูดมาก่อน เพลงเบามาก ไม่มีเสียงวืด ป๊อบ หรือเสียงลม เปลี่ยนฉากด้วยเสียงของสถานที่แทน

    python engine/sound.py พระอาทิตย์ 30 out/test.wav      ลองฟังเพลง บรรยากาศ หรือเสียงประกอบทีละชื่อ
"""
import functools, hashlib, pathlib, re, subprocess, sys
import numpy as np, soundfile as sf
from scipy.ndimage import maximum_filter1d, minimum_filter1d
from scipy.signal import butter, fftconvolve, lfilter, resample_poly, sosfilt

SR = 48000                                             # เสียงพูดกับไฟล์ที่ส่งออก
FS = 24000                                             # เพลง บรรยากาศ เสียงประกอบ ทำที่ 24 kHz พอ (เบาและนุ่มอยู่แล้ว)
db = lambda x: 10 ** (x / 20)
T = lambda d: np.arange(int(d * FS)) / FS
hz = lambda m: 440 * 2 ** ((m - 69) / 12)
dice = lambda name: np.random.default_rng(int(hashlib.sha1(name.encode()).hexdigest()[:8], 16))      # สุ่มแบบเดิมทุกครั้ง เสียงจะไม่เปลี่ยนเองตอนทำใหม่
_f = lambda x, w, kind, o, fs: sosfilt(butter(o, w, kind, fs=fs, output="sos"), x)
low, high, band = (lambda x, f, o=2, fs=FS: _f(x, f, "low", o, fs)), (lambda x, f, o=2, fs=FS: _f(x, f, "high", o, fs)), (lambda x, a, b, o=2, fs=FS: _f(x, [a, b], "band", o, fs))
up, down = (lambda x: resample_poly(x, 2, 1, axis=-1)), (lambda x: resample_poly(x, 1, 2, axis=-1))
rms = lambda x: float(np.sqrt((np.asarray(x, float) ** 2).mean()) + 1e-12)
def top(x): x = np.atleast_2d(x); w = int(.03 * FS); return float(np.sqrt(max(np.convolve((q ** 2), np.ones(w) / w, "same").max() for q in x)) + 1e-12)      # ช่วง 30 ms ที่ดังที่สุด ใช้ตั้งความดังของเสียงสั้นๆ


def fade(x, a=.004, b=.03):
    n, m = max(1, int(a * FS)), max(1, int(b * FS)); x = np.array(x, float); x[:n] *= np.linspace(0, 1, n); x[-m:] *= np.linspace(1, 0, m); return x


# ---------- เครื่องดนตรี ----------
@functools.lru_cache(None)
def piano(m):
    """เปียโนรองสักหลาด หัวเสียงนุ่ม ไม่แหลม"""
    f0 = hz(m); t = T(5.0 if m < 60 else 4.0 if m < 74 else 3.0); y = np.zeros_like(t); r = dice(f"piano{m}"); B = 3e-4 * 2 ** ((m - 60) / 14); warm = 3.0 - (m - 60) * .025; life = 2.4 * 2 ** (-(m - 50) / 19)
    for k in range(1, 13):
        f = k * f0 * np.sqrt(1 + B * k * k)
        if f > 7000: break
        a = np.exp(-(k - 1) / warm) * abs(np.sin(np.pi * k * .14)) / np.sin(np.pi * .14) / k ** .5; s = life / (1 + .32 * (k - 1)); e = .7 * np.exp(-t / (s * .4)) + .3 * np.exp(-t / (s * 1.7))
        for cent in (-.5, .6): y += .5 * a * e * np.sin(2 * np.pi * f * 2 ** (cent / 1200) * t + r.uniform(0, 6.28))
    y *= np.minimum(1, t / .010) ** 1.4; h = band(r.normal(0, 1, len(t)), 140, 700) * np.exp(-t / .016)
    return fade(y / np.abs(y).max() + .05 * h / np.abs(h).max(), .001, .5)


@functools.lru_cache(None)
def guitar(m):
    """กีตาร์สายไนลอน ดีดด้วยเนื้อนิ้ว"""
    f = hz(m); n = int(FS / f - .5); r = dice(f"guitar{m}"); d = 2.6 if m < 62 else 2.0; x = np.zeros(int(d * FS)); p = low(r.uniform(-1, 1, n * 3), 1900)[-n:]; x[:n] = p - .8 * np.roll(p, int(n * .21))
    a = np.zeros(n + 2); a[0] = 1; a[n] = a[n + 1] = -.4985 * (.997 if m < 60 else .994); y = lfilter([1], a, x); q = np.arange(len(y)); y = np.interp(q * f * (n + .5) / FS, q, y)
    y = y + .5 * band(y, 90, 230) ; y = low(y, 3600) * np.exp(-T(d) * 1.1); return fade(y / np.abs(y).max(), .003, .3)


@functools.lru_cache(None)
def khim(m):
    """ขิม ตีเบาๆ ด้วยไม้หุ้มหนัง"""
    f0 = hz(m); t = T(2.4); y = np.zeros_like(t); r = dice(f"khim{m}")
    for k in range(1, 9):
        f = k * f0 * np.sqrt(1 + 6e-5 * k * k)
        if f > 8000: break
        a = k ** -1.25 * (.55 + .45 * abs(np.sin(np.pi * k * .11)))
        for cent in (-1.6, 0, 1.4): y += a * np.exp(-t * (1.7 + .75 * k)) * np.sin(2 * np.pi * f * 2 ** (cent / 1200) * t + r.uniform(0, 6.28))
    y *= np.minimum(1, t / .003); return fade(low(y / np.abs(y).max(), 4200), .001, .4)


def strings(notes, d):
    """เครื่องสายหมู่เล่นเบาๆ รองพื้น"""
    t = T(d + 2.2); y = np.zeros_like(t); r = dice(f"strings{notes}{d:.2f}"); e = np.minimum(1, t / 1.6) ** 1.5 * np.clip((d + 2.2 - t) / 2.2, 0, 1) ** 1.3
    for m in notes:
        for cent in (-7, 0, 6):
            ph = 2 * np.pi * np.cumsum(hz(m) * 2 ** (cent / 1200) * (1 + .0022 * np.sin(2 * np.pi * r.uniform(4.2, 5.4) * t + r.uniform(0, 6)))) / FS + r.uniform(0, 6.28)
            for k in range(1, 9):
                if k * hz(m) > 2600: break
                y += np.exp(-(k * hz(m) / 950) ** 1.2) / k * np.sin(k * ph)
    return .22 * y / len(notes) * e


@functools.lru_cache(None)
def _hall(d=2.6, tone=2600):
    t = T(d); r = dice("hall"); n = int(.022 * FS); out = []
    for _ in range(2): x = low(r.normal(0, 1, len(t)), tone) * np.exp(-t * 6.9 / d); x[:n] = 0; out.append(x / np.sqrt((x ** 2).sum()))
    return np.stack(out)


def hall(x, wet, d=2.6, tone=2600): return x + wet * np.stack([fftconvolve(x[i], h)[: x.shape[1]] for i, h in enumerate(_hall(d, tone))])


PLAY = dict(p=(piano, .55, -.08), g=(guitar, .60, .22), k=(khim, .30, -.30))      # เครื่อง: (ฟังก์ชัน, ความดัง, ซ้ายขวา)


# ---------- ทำนอง: ทุกเพลงในตอนมาจากทำนองเดียวกัน (ลา ที เร / ฟา# มี เร) คนดูจะรู้สึกว่าเคยได้ยิน ----------
CH = dict(D=(50, 57, 62, 64, 66), Bm=(47, 54, 59, 62, 66), G=(43, 50, 59, 62, 66), As=(45, 52, 57, 62, 64), A=(45, 52, 57, 61, 64), DF=(42, 50, 57, 62, 66), Em=(40, 52, 55, 59, 62), F=(42, 49, 57, 61, 64), Gm=(43, 50, 58, 62, 67))
THEME = [("D", ((0, 69), (1, 71), (2, 74))), ("Bm", ((0, 78), (1.5, 76), (2, 74))), ("G", ((0, 71), (1, 74), (2, 76))), ("As", ((0, 76),)),
         ("DF", ((0, 69), (1, 71), (2, 74), (3, 78))), ("G", ((0, 81), (1.5, 78), (2, 76))), ("Em", ((0, 74), (1, 71), (2, 76), (3, 73))), ("D", ((0, 74),))]
HIGH = [("G", ((0, 78), (1, 81), (2, 83))), ("DF", ((0, 81), (1.5, 78), (2, 74))), ("Em", ((0, 76), (1, 78), (2, 79))), ("A", ((0, 78), (1.5, 76), (2, 73))),
        ("Bm", ((0, 74), (1, 76), (2, 78), (3, 81))), ("G", ((0, 83), (1.5, 81), (2, 78))), ("Em", ((0, 76), (1, 74), (2, 71), (3, 73))), ("D", ((0, 74),))]
ARP = ((0, 0), (.5, 1), (1, 2), (1.5, 3), (2, 4), (2.5, 3), (3, 2), (3.5, 1))


def arp(b, c, g=.34, inst="p", steps=ARP, shift=0): return [(b + s, inst, CH[c][i] + shift, g * (1.25 if i == 0 else .85)) for s, i in steps]
def tune(b, notes, g=.8, inst="p", shift=0): return [(b + s, inst, m + shift, g * (1.06 if s == 0 else 1)) for s, m in notes]


def m_drawer(turn):      # เปิดลิ้นชัก: เปียโนตัวเดียว เริ่มโปร่งมาก จบเอง ไม่วน
    ev = []
    for i, (c, n) in enumerate(THEME): ev += tune(4 * i, n, .78) + (arp(4 * i, c, .30, steps=((0, 0), (1, 1), (2, 2)) if i < 3 else ARP[::1] if i < 7 else ((0, 0), (.4, 1), (.8, 2), (1.2, 4))))
    return ev, 60 / 78, 32, False


def m_old(turn):         # วันเก่า: ขิมสามจังหวะ
    ev = []; mel = [("G", (74, 76, 79)), ("Em", (83, 81, 79)), ("G", (76, 79, 81)), ("A", (81, None, None)), ("DF", (74, 76, 79)), ("G", (83, 81, 79)), ("Em", (76, 74, 71)), ("G", (74, None, None))]
    for i, (c, n) in enumerate(mel): ev += [(3 * i + j, "k", m - 5, .8 if j == 0 else .62) for j, m in enumerate(n) if m] + [(3 * i, "g", CH[c][0], .50), (3 * i + 1, "g", CH[c][2], .30), (3 * i + 2, "g", CH[c][3], .30)]
    return ev, 60 / 104, 24, True


def m_riddle(turn):      # ปริศนา: กีตาร์ย่องทีละก้าว ขิมแอบถาม
    ev = [(b, "g", m, g) for b, m, g in ((0, 52, .6), (1, 59, .3), (1.5, 67, .5), (2.5, 59, .28), (3, 71, .5), (4, 52, .5), (4.5, 69, .45), (5.5, 67, .45), (6, 59, .28), (8, 47, .6), (9, 54, .3), (9.5, 66, .5), (10.5, 54, .28), (11, 69, .5), (12, 47, .5), (12.5, 74, .5), (13.5, 71, .4), (14, 54, .28))]
    return ev + [(b, "k", m, .3) for b, m in ((6.5, 76), (7, 79), (14.5, 78), (15, 74))], 60 / 96, 16, True


def m_walk(turn):        # เดินหา: กีตาร์ก้าวเท้า แต่ละครั้งที่กลับมามีเครื่องเพิ่มหนึ่งอย่าง
    ev = []; mel = (((0, 74), (.5, 76), (1.5, 78)), ((.5, 76), (1, 74), (2.5, 71)), ((0, 71), (.5, 74), (1.5, 76)), ((0, 76), (2, 73)))
    for i, c in enumerate(("D", "Bm", "G", "A") * 2):
        b = 4 * i; ev += [(b, "g", CH[c][0], .62), (b + 1, "g", CH[c][2], .34), (b + 1.5, "g", CH[c][3], .30), (b + 2, "g", CH[c][1], .50), (b + 3, "g", CH[c][3], .34), (b + 3.5, "g", CH[c][2], .28)]
        if i >= (0 if turn else 4): ev += tune(b, mel[i % 4], .50, "k" if turn == 1 else "p", 0)
    return ev, 60 / 108, 32, True


def m_six(turn):         # หกโมงเย็น: โน้ตเดียวซ้ำเหมือนนับอาทิตย์ แล้วทำนองค่อยๆ มา
    ev = []; ch = ("Bm", "G", "D", "As", "Bm", "G", "Em", "A", "Bm", "G", "DF", "Em", "G", "As", "D", "D")
    for i, c in enumerate(ch):
        b = 4 * i; ev += [(b + q, "p", 69 if c not in ("G", "Em") else 71, .30 if q else .38) for q in range(4)] + [(b, "p", CH[c][0], .5), (b + 2, "p", CH[c][1], .26)]
        if i >= 3: ev.append((b, "s", CH[c][1:4], (.30 + .04 * min(6, i - 3), 4)))
        if 6 <= i < 14: ev += tune(b, THEME[i - 6][1], .56)
    return ev, 60 / 62, 64, True


def m_sun(turn):         # พระอาทิตย์: ทำนองเต็มครั้งแรกของเรื่อง
    ev = [(0, "s", CH["D"][1:4], (.45, 8))] + arp(0, "D", .30) + arp(4, "D", .30)
    for i, (c, n) in enumerate(THEME + HIGH):
        b = 8 + 4 * i; ev += tune(b, n, .80 if i < 8 else .88) + arp(b, c, .32) + [(b, "s", CH[c][1:4] if i < 8 else CH[c][1:5], (.5 if i < 8 else .72, 4))]
    return ev, 60 / 66, 72, True


def m_home(turn):        # กลับบ้าน: กีตาร์เดินสบาย เปียโนร้องทำนอง ขิมแทรก
    ev = []; st = ((0, 0), (.5, 2), (1, 3), (1.5, 4), (2, 1), (2.5, 3), (3, 4), (3.5, 2))
    for i, (c, n) in enumerate([("D", ()), ("G", ())] + THEME + HIGH):
        b = 4 * i; ev += arp(b, c, .44, "g", st) + tune(b, n, .70) + [(b, "s", CH[c][1:4], (.38, 4))]
        if i >= 6 and i % 2: ev += [(b + 2.5, "k", CH[c][3] + 12, .34), (b + 3, "k", CH[c][4] + 12, .34)]
    return ev, 60 / 94, 72, True


def m_close(turn):       # ปิดท้าย: วรรคสุดท้ายของทำนอง ช้าลงจนหยุด
    ev = [(0, "p", 74, .7), (1.05, "p", 71, .62), (2.15, "p", 76, .66), (3.35, "p", 73, .58), (0, "p", 40, .4), (.5, "p", 55, .3), (2.15, "p", 45, .4), (2.7, "p", 57, .3)]
    return ev + [(4.9 + .13 * i, "p", m, g) for i, (m, g) in enumerate(((38, .5), (50, .4), (57, .4), (62, .42), (66, .44), (74, .66)))] + [(4.9, "s", (50, 57, 62), (.4, 4))], .82, 14, False


MUSIC = {"ลิ้นชัก": m_drawer, "วันเก่า": m_old, "ปริศนา": m_riddle, "เดินหา": m_walk, "หกโมงเย็น": m_six, "พระอาทิตย์": m_sun, "กลับบ้าน": m_home, "ปิดท้าย": m_close}
LOUD = {"หกโมงเย็น": -1.5, "ปริศนา": -1.0, "เดินหา": -1.0, "พระอาทิตย์": 1.5, "ปิดท้าย": 2.0, "ลิ้นชัก": 1.5}      # dB เทียบกับเพลงอื่น


def song(name, n, turn=0):
    """เล่นเพลงยาว n samples (เพลงที่วนได้จะวนต่อเอง) สเตอริโอ ระดับกลางๆ เท่ากันทุกเพลง"""
    ev, spb, beats, loop = MUSIC[name](turn); y = np.zeros((2, n + FS)); r = dice(name + str(turn)); k = 0
    while k * beats * spb * FS < n and (k == 0 or loop):
        for b, inst, m, g in ev:
            b = b + k * beats; s = int((b * spb + .035 * spb * np.sin(2 * np.pi * b / 16) + abs(r.normal(0, .007)) + .02) * FS)
            if s >= n: continue
            if inst == "s": x = strings(tuple(m), g[1] * spb) * g[0]; pan = .0
            else: f, v, pan = PLAY[inst]; x = f(m) * v * g * r.uniform(.9, 1.06)
            e = min(y.shape[1], s + len(x)); y[0, s:e] += x[: e - s] * (1 - max(0, pan)); y[1, s:e] += x[: e - s] * (1 + min(0, pan))
        k += 1
    y = hall(y[:, :n], .42); on = np.abs(y).max(0) > 1e-3; return y * db(-36 + LOUD.get(name, 0)) / rms(y[:, on])


# ---------- บรรยากาศของสถานที่: ต้องเบาจนแทบไม่รู้ตัว ----------
def hum(n, r, f, g): t = np.arange(n) / FS; return sum(a * np.sin(2 * np.pi * f * k * t + r.uniform(0, 6)) for k, a in enumerate(g, 1))
def slow(n, r, a, b, sec):      # ระดับที่ค่อยๆ ขึ้นลงเอง
    k = int(n / FS / sec) + 3; return np.interp(np.arange(n), np.linspace(0, n, k), r.uniform(a, b, k))
def air(n, r, a, b): return np.stack([band(r.normal(0, 1, n), a, b) for _ in range(2)])


def scatter(n, r, every, make, dist=.6):
    """โปรยเสียงเล็กๆ ลงไปแบบสุ่ม ห่างกันเฉลี่ย every วินาที"""
    y = np.zeros((2, n)); t = r.uniform(.3, every)
    while t * FS < n - 10:
        x = make(r); s = int(t * FS); e = min(n, s + len(x)); p = r.uniform(.2, .8); g = r.uniform(.45, 1); y[0, s:e] += x[: e - s] * g * np.sqrt(1 - p); y[1, s:e] += x[: e - s] * g * np.sqrt(p); t += r.exponential(every * .7) + every * .3
    return hall(y, dist)


def bird(r):
    f = r.uniform(2300, 3900); out = []
    for _ in range(r.integers(2, 6)):
        d = r.uniform(.05, .12); t = T(d); f1 = f * r.uniform(.85, 1.2); out += [np.sin(2 * np.pi * np.cumsum(f1 * (1 + r.uniform(-.18, .22) * np.sin(np.pi * t / d))) / FS) * np.sin(np.pi * t / d) ** 1.5, np.zeros(int(r.uniform(.03, .12) * FS))]
    return np.concatenate(out)


def drip(r): t = T(.09); f = r.uniform(420, 1000); return np.sin(2 * np.pi * np.cumsum(f * (1 + 2.2 * t / .09)) / FS) * np.exp(-t * r.uniform(45, 80)) * np.minimum(1, t / .003)
def lap(r): return np.concatenate([np.concatenate([drip(r) * r.uniform(.3, 1), np.zeros(int(r.uniform(.01, .10) * FS))]) for _ in range(r.integers(2, 6))])
def wood(r): t = T(.12); return sum(a * np.sin(2 * np.pi * f * r.uniform(.96, 1.04) * t) * np.exp(-t * q) for f, a, q in ((310, 1, 45), (640, .6, 60), (1130, .3, 90))) * np.minimum(1, t / .002)
def beep(r): t = T(.14); return np.sin(2 * np.pi * 860 * t) * np.sin(np.pi * t / .14) ** .5


def crickets(n, r):
    y = np.zeros((2, n)); t = np.arange(n) / FS
    for f, per, pan, g in ((4350, .52, .3, 1), (4720, .61, .72, .6), (3980, .83, .5, .4)):
        e = np.zeros(n); q = r.uniform(0, per)
        while q < n / FS - .2:
            for p in range(4): s = int((q + p * .036) * FS); w = int(.022 * FS); e[s:s + w] += np.hanning(w)[: max(0, min(w, n - s))]
            q += per * r.uniform(.96, 1.05) + (r.uniform(.6, 1.6) if r.random() < .06 else 0)
        x = g * e * np.sin(2 * np.pi * f * t); y += np.stack([x * np.sqrt(1 - pan), x * np.sqrt(pan)])
    return y


def rain(n, r):
    y = .5 * air(n, r, 900, 6500) + .35 * air(n, r, 250, 900); d = np.zeros((2, n)); k = r.integers(0, n, int(n / FS * 70)); d[r.integers(0, 2, len(k)), k] = r.uniform(.4, 3, len(k)) * r.choice([-1, 1], len(k))
    return y * slow(n, r, .8, 1.1, 5) + 5 * np.stack([band(q, 1300, 4600) for q in d]) + 1.1 * scatter(n, r, .55, drip, .3)


def murmur(n, r, talk):
    """เสียงคนคุยกันไกลๆ: เอาเสียงพูดของตัวละครมาเล่นถอยหลัง ซ้อนกันหลายคน แล้วกรองให้อู้ ฟังไม่เป็นคำ"""
    y = np.zeros((2, n))
    if not talk: return y
    for v in range(5):
        t = r.uniform(0, 2); p = r.uniform(.15, .85)
        while t * FS < n: x = talk[r.integers(len(talk))][::-1]; s = int(t * FS); e = min(n, s + len(x)); y[0, s:e] += x[: e - s] * np.sqrt(1 - p); y[1, s:e] += x[: e - s] * np.sqrt(p); t += len(x) / FS + r.uniform(.4, 3)
    return hall(np.stack([low(high(q, 160), 750) for q in y]), 1.2)


def place(name, n, talk):
    r = dice("place" + name); u = lambda x, g: x * g / rms(x)         # u = ตั้งความดังของแต่ละชั้น
    if name == "ห้องเงียบ": y = u(air(n, r, 60, 380), 1)
    elif name == "ตลาดเช้า": y = u(murmur(n, r, talk), 1) + u(air(n, r, 90, 500), .5) + u(scatter(n, r, 2.6, bird), .45) + u(scatter(n, r, 6, wood), .30)
    elif name == "ค่ำ": y = u(crickets(n, r), 1) + u(air(n, r, 60, 380), .5)
    elif name == "ออฟฟิศ": y = u(np.stack([hum(n, r, 100, (1, .5, .15))] * 2), .6) + u(air(n, r, 120, 900) * slow(n, r, .8, 1.1, 6), 1)
    elif name == "ท่าน้ำ": y = u(scatter(n, r, 1.1, lap, .3), 1) + u(air(n, r, 120, 520) * slow(n, r, .5, 1.2, 2.5), .7) + u(scatter(n, r, 3.5, bird), .5) + u(scatter(n, r, 9, wood), .35)
    elif name == "ฝน": y = u(rain(n, r), 1.7)
    elif name == "ร้านตัดผม": y = u(np.stack([hum(n, r, 50, (.6, 1, .3, .3, .1))] * 2) * slow(n, r, .9, 1.05, 3), .9) + u(air(n, r, 90, 420), .6) + u(scatter(n, r, 5, bird), .25)
    elif name == "เย็น": y = u(scatter(n, r, 3.2, bird), .7) + u(crickets(n, r), .35) + u(air(n, r, 60, 420), .7)
    elif name == "โรงพยาบาล": y = u(np.stack([hum(n, r, 100, (1, .35))] * 2), .4) + u(air(n, r, 90, 500), .9) + u(scatter(n, r, 3.4, beep, 1.0), .35)
    else: raise SystemExit(f"ไม่รู้จักบรรยากาศ '{name}' ใช้ได้: {', '.join(PLACES)}")
    return y * db(-47)


PLACES = ("ห้องเงียบ", "ตลาดเช้า", "ค่ำ", "ออฟฟิศ", "ท่าน้ำ", "ฝน", "ร้านตัดผม", "เย็น", "โรงพยาบาล")


# ---------- เสียงประกอบ: ของที่จับต้องได้จริงในเรื่อง ----------
def ring(x, modes): return sum(g * lfilter([1 - q], [1, -2 * q * np.cos(2 * np.pi * f / FS), q * q], x) for f, q, g in modes)
WOOD = ((165, .990, 1.0), (290, .986, .9), (470, .980, .7), (760, .972, .5), (1240, .960, .3))


def slide(d, r, up):
    """ไม้ครูดไม้: สะดุดถี่ๆ ผ่านเนื้อไม้"""
    n = int(d * FS); x = np.zeros(n); t = 0.0
    while t < d: v = np.sin(np.pi * (t / d) ** (.7 if up else 1.4)) ** .8 + .08; x[int(t * FS)] = r.uniform(.4, 1) * v; t += r.uniform(.007, .013) / v ** .5
    return ring(x, WOOD) * 3 + .10 * band(r.normal(0, 1, n), 300, 1500) * np.sin(np.pi * np.arange(n) / n) ** 1.2


def knock(r, g=1): x = np.zeros(int(.35 * FS)); x[:40] = np.hanning(40); return g * ring(x, ((120, .992, 1.4),) + WOOD) * 2.2
def join(*parts):      # [(เวลาเริ่ม, เสียง), ...]
    y = np.zeros(max(int(t * FS) + len(x) for t, x in parts))
    for t, x in parts: y[int(t * FS): int(t * FS) + len(x)] += x
    return y


def pencil(d, r, soft=1.0):
    """ดินสอลากบนกระดาษ: เม็ดกระดาษเล็กๆ จำนวนมาก + โต๊ะไม้ก้องเบาๆ"""
    n = int(d * FS); e = np.sin(np.pi * np.linspace(.04, .97, n) ** .75) ** .7; grain = (r.random(n) < .14) * r.normal(0, 1, n) * e
    return fade(band(grain, 1500, 5200) + .5 * band(grain, 500, 1500) + .9 * ring(grain * .12, WOOD[:3]), .006, .04) * soft


def fx_circle(r): return join((0, pencil(1.25, r, .8)), *[(1.55 + .235 * i + r.uniform(-.02, .02), pencil(r.uniform(.10, .14), r, .9)) for i in range(8)])
def fx_snips(r):
    out = []; t = 0.0
    for i in range(6):
        x = np.zeros(int(.12 * FS)); x[:30] = r.normal(0, 1, 30) * np.hanning(30); a = ring(x, ((3150, .93, 1), (4700, .95, .8), (7300, .95, .5), (1450, .93, .5))); b = np.zeros(len(a)); q = int(.045 * FS); b[q:] = a[:-q]
        out.append((t, (.55 * a + b) * r.uniform(.7, 1))); t += r.choice((.34, .36, .62))
    return join(*out)
def fx_alarm(r): return join(*[(t + q, khim(m)[: int(1.4 * FS)] * g) for t in (0, 1.05) for q, m, g in ((0, 81, .8), (.18, 86, .7))])
def fx_whistle(r):
    t = T(.42); a = np.minimum(1, t / .02) * np.clip((.42 - t) / .06, 0, 1) * (1 - .35 * np.sin(2 * np.pi * 38 * t) ** 2); return a * np.sin(2 * np.pi * np.cumsum(2650 + 90 * np.sin(2 * np.pi * 38 * t)) / FS)


SFX = {"ลิ้นชัก": (lambda r: join((0, slide(1.25, r, True)), (1.22, knock(r, .10))), -25, .5), "ลิ้นชักปิด": (lambda r: join((0, slide(.62, r, False)), (.60, knock(r, .16))), -22, .5),
       "กรรไกร": (fx_snips, -29, .35), "ขีด": (lambda r: pencil(.24, r), -28, .15), "ขีดวง": (fx_circle, -29, .15), "แกรก": (lambda r: band(pencil(.26, r), 420, 3000, 3), -30, .05), "เตือน": (fx_alarm, -26, .5), "นกหวีด": (fx_whistle, -29, .7)}      # ชื่อ: (ฟังก์ชัน, ความดัง dB, ก้อง)


# ---------- ผสม ----------
def polish(v):
    """เสียงพูด 48k: ตัดเสียงอู้ เติมความชัดนิดเดียว กดเสียง ส ซ ที่แหลมเกิน หรี่เสียงซ่าระหว่างคำ อัดให้ดังสม่ำเสมอ"""
    k = 1 - 1 / (.007 * SR); env = lambda x, a=k: np.sqrt(lfilter([1 - a], [1, -a], x ** 2) + 1e-12)
    v = high(v, 75, fs=SR); v = v * db(-20) / rms(v[np.abs(v) > .15 * np.abs(v).max()]); v = v + .15 * band(v, 2300, 5000, fs=SR); s = high(v, 5600, fs=SR); v = v - s * (1 - np.minimum(1, (env(s, 1 - 1 / (.003 * SR)) / db(-32)) ** -.6))
    e = env(v); v = v * np.minimum(1, (np.maximum(e, env(v[::-1])[::-1]) / db(-44)) ** .7) * np.minimum(1, (e / db(-23)) ** -.4); return v * db(-19) / rms(v[np.abs(v) > .15 * np.abs(v).max()])


def phone(v): v = band(v, 380, 3000, 3, SR); v = np.tanh(3 * v / (np.abs(v).max() + 1e-9)); return v * db(-22) / rms(v[np.abs(v) > .05])


def lanes(cues, kind, N, make, cross):
    """เรียงเพลง/บรรยากาศตามคิว ตัวเก่าค่อยๆ หาย ตัวใหม่ค่อยๆ มา ชื่อ 'เงียบ' = ปล่อยให้เงียบ"""
    C = [(max(0, int(c["t"] * FS)), c["name"]) for c in cues if c["kind"] == kind]; y = np.zeros((2, N)); turn = {}; f = int(cross * FS)
    for i, (s, name) in enumerate(C):
        if name == "เงียบ": continue
        e = min(N, (C[i + 1][0] if i + 1 < len(C) else N) + f); x = make(name, e - s, turn.get(name, 0)); turn[name] = turn.get(name, 0) + 1
        a = min(f if kind == "บรรยากาศ" else int(.03 * FS), e - s); x[:, :a] *= np.sin(np.linspace(0, np.pi / 2, a)); b = min(f, e - s)
        if e < N or kind == "บรรยากาศ": x[:, -b:] *= np.cos(np.linspace(0, np.pi / 2, b))
        y[:, s:e] += x
    return y


def mix(tl, stems, out=None):
    """timeline + เสียงพูดทุกบรรทัด -> สเตอริโอ 48k ดังมาตรฐาน YouTube"""
    N = int(tl["duration"] * FS); vo = np.zeros(2 * N); wet = np.zeros(2 * N); talk = []
    for t0, x, fx, who in stems:
        x = polish(x.astype(float)); talk += [down(x)] if len(x) > SR else []; x = phone(x) if fx.get("far") else x; s = int(t0 * SR); e = min(2 * N, s + len(x)); vo[s:e] += x[: e - s]; wet[s:e] += x[: e - s] * (.05 if who.startswith("ผู้เล่า") else .16)
    names = {c["name"] for c in tl["cues"] if c["kind"] == "เพลง"} - set(MUSIC) - {"เงียบ"} | {c["name"] for c in tl["cues"] if c["kind"] == "เสียง"} - set(SFX)
    if names: raise SystemExit(f"ไม่รู้จักเพลง/เสียง {', '.join(names)} · เพลงที่มี: {', '.join(MUSIC)} · เสียงที่มี: {', '.join(SFX)}")
    wet = down(np.stack([wet, wet])); voice = vo + up(hall(wet, 1.0, .5, 3200) - wet)
    mu = lanes(tl["cues"], "เพลง", N, song, 2.4); am = lanes(tl["cues"], "บรรยากาศ", N, lambda name, n, _: place(name, n, talk), 1.4)
    fx = np.zeros((2, N))
    for i, c in enumerate(q for q in tl["cues"] if q["kind"] == "เสียง"):
        f, g, room = SFX[c["name"]]; x = f(dice(f"{c['name']}{i}")); x = np.concatenate([x, np.zeros(int(.8 * FS))]); x = hall(np.stack([x, x]), room, 1.1, 3000); x *= db(g) / top(x); s = max(0, int(c["t"] * FS)); e = min(N, s + x.shape[1]); fx[:, s:e] += x[:, : e - s]
    lv = maximum_filter1d(np.abs(vo[: N // 240 * 480]).reshape(-1, 480).max(1), 61); k = np.hanning(75); duck = np.convolve(np.pad(np.clip(lv / .06, 0, 1), 37, "edge"), k / k.sum(), "valid"); duck = np.interp(np.arange(N), np.arange(len(duck)) * 240 + 120, duck)      # หรี่เพลงนุ่มๆ ก่อนพูดและคืนหลังพูดจบ
    mu *= db(-6 * duck); am *= db(-2.5 * duck); y = voice + up(mu + am + fx)
    if out:
        for n, x in (("voice", voice), ("music", mu), ("place", am), ("fx", fx)): sf.write(pathlib.Path(out) / f"stem-{n}.flac", (x / max(1, np.abs(x).max())).T.astype(np.float32), SR if n == "voice" else FS)
    return master(y.T, pathlib.Path(out or "."))


def lufs(f): return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(f), "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True).stderr)[-1])


def master(y, tmp, target=-14.0, ceil=-1.5):
    f = tmp / "_m.wav"; sf.write(f, y, SR, subtype="FLOAT"); y = y * db(target - lufs(f)); f.unlink(); n = int(.004 * SR); w = np.hanning(n) / np.hanning(n).sum()
    for _ in range(2): g = minimum_filter1d(np.minimum(1, db(ceil) / (np.abs(y).max(1) + 1e-9)), n); y = y * np.convolve(np.pad(g, n, mode="edge"), w, "same")[n:-n, None]
    return y.astype(np.float32)


if __name__ == "__main__":
    name, d, o = sys.argv[1], float(sys.argv[2]), sys.argv[3]; n = int(d * FS)
    y = song(name, n) if name in MUSIC else place(name, n, []) * 8 if name in PLACES else (lambda x: np.stack([x, x]) * db(SFX[name][1]) / top(x))(SFX[name][0](dice(name)))
    sf.write(o, (y / max(1, np.abs(y).max())).T, FS); print(o, f"{y.shape[1] / FS:.1f} วินาที")
