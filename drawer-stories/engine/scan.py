"""ตรวจภาพจากไฟล์ที่เรนเดอร์แล้ว: รวมเฟรมของแต่ละฉากไว้ในภาพเดียว แล้วบอกวินาทีที่มีอะไรวูบ กระโดด หรือค้าง

    python engine/scan.py episodes/<ตอน>                       ทุกฉาก ได้ out/sheets/<ฉาก>.jpg
    python engine/scan.py episodes/<ตอน> pier,ward             เฉพาะบางฉาก
    python engine/scan.py episodes/<ตอน> --frames 294.4,315    หกเฟรมติดกันรอบวินาทีนั้น (ไม่เกินหกจุด) ได้ out/sheets/frames.jpg

วูบ = แสงหรือสีเปลี่ยนทั้งภาพในเฟรมเดียวโดยไม่ได้ตัดช็อต ต้องแก้ · ค้าง = ไม่มีอะไรขยับเลยเกินวินาทีครึ่ง
กระโดด = มีของขยับแรงแค่เฟรมเดียว (มือเขียนหนังสือหรือพลิกหน้ากระดาษเป็นปกติ อย่างอื่นให้เปิดเฟรมดู)
"""
import json, os, pathlib, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np

W, H = 160, 90


def ffmpeg(*a, **k):
    return subprocess.run(["ffmpeg", "-v", "error", "-y", "-threads", "2", *map(str, a)], check=True, **k)


def video(raw, w, h):
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3)


def moments(a):
    """เฟรมของหนึ่งฉาก -> ลำดับเฟรมที่ควรเปิดดู"""
    a = a.astype(np.float32)
    d = np.abs(np.diff(a, axis=0)).mean(3)                                     # เฟรมติดกันต่างกันแค่ไหน
    m, wide, b = d.mean((1, 2)), (d > 1.2).mean((1, 2)), d.reshape(-1, 9, 10, 20, 8).mean((2, 4))
    g = np.diff(a.mean(3), axis=2)                                             # ขอบของสิ่งของ: แสงเปลี่ยน ขอบอยู่ที่เดิม ตัดช็อต ขอบไปหมด
    same = (g[1:] * g[:-1]).sum((1, 2)) / np.sqrt((g[1:] ** 2).sum((1, 2)) * (g[:-1] ** 2).sum((1, 2)) + 1)
    flash, jump, stuck, still = [], [], [], 0
    for i in range(len(m)):
        still = still + 1 if m[i] < .05 else 0
        if still == 36: stuck.append(i - 35)
        if not 2 <= i < len(m) - 2 or same[i] < .8: continue
        base = max(m[i - 2], m[i + 2], min(m[i - 1], m[i + 1])) if same[i - 1] >= .8 and same[i - 2] >= .8 else m[i + 1]
        if m[i] > 1.8 and wide[i] > .35 and m[i] > 1.8 * base: flash.append(i); continue
        if min(same[i - 2:i + 3]) < .8: continue
        rest = np.maximum(np.maximum(b[i - 2], b[i + 2]), np.minimum(b[i - 1], b[i + 1]))
        if ((b[i] > 7) & (b[i] > 3.5 * np.maximum(rest, 1.2))).sum() > 2: jump.append(i)
    return {"วูบ": flash, "กระโดด": jump, "ค้าง": stuck}


def spans(frames, t0, fps):
    """ลำดับเฟรม -> วินาที จุดที่อยู่ติดกันรวมเป็นช่วงเดียว"""
    out = []
    for i in frames:
        t = t0 + (i + 1) / fps
        if out and t - out[-1][1] < .5: out[-1][1] = t
        else: out.append([t, t])
    return " ".join(f"{a:.2f}" + (f"-{b:.2f}" if b > a else "") for a, b in out)


def scan(s, i, ep, fps):
    n = round(s["t1"] * fps) - round(s["t0"] * fps)
    every = -(-n // 30)
    label = f"drawtext=text='%{{eif\\:{s['t0']:.2f}+t\\:d}}':x=6:y=5:fontsize=18:fontcolor=white:box=1:boxcolor=black@0.6"
    raw = ffmpeg("-i", ep / "scenes" / f"{i}-{s['id']}.mp4", "-filter_complex", f"scale=384:216:flags=area,split[a][b];[a]select=not(mod(n\\,{every})),{label},tile=6x{-(-n // every) // 6 + 1}[sheet];[b]scale={W}:{H}:flags=area,format=rgb24[small]",
                 "-map", "[sheet]", "-frames:v", 1, "-q:v", 3, ep / "sheets" / f"{s['id']}.jpg", "-map", "[small]", "-f", "rawvideo", "-", capture_output=True).stdout
    a = video(raw, W, H)
    return s["id"], len(a) - n, {k: spans(v, s["t0"], fps) for k, v in moments(a).items()}


def main(ep, only=None, at=None):
    ep = pathlib.Path(ep) / "out"
    T = json.loads((ep / "timeline.json").read_text("utf8"))
    fps, S = T["fps"], T["scenes"]
    (ep / "sheets").mkdir(exist_ok=True)
    if at:
        rows = []
        for t in [float(x) for x in at.split(",")][:6]:
            i = next(i for i in reversed(range(len(S))) if t >= S[i]["t0"] - 1e-6)
            k = max(0, round(t * fps) - round(S[i]["t0"] * fps) - 3)
            r = np.hstack(video(ffmpeg("-ss", f"{(k + .1) / fps:.4f}", "-i", ep / "scenes" / f"{i}-{S[i]['id']}.mp4", "-frames:v", 6, "-vf", "scale=480:270:flags=area,format=rgb24", "-f", "rawvideo", "-", capture_output=True).stdout, 480, 270))
            rows.append(np.pad(r, ((0, 6), (0, 2880 - r.shape[1]), (0, 0))))
        img, f = np.vstack(rows), ep / "sheets" / "frames.jpg"
        ffmpeg("-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"2880x{len(img)}", "-i", "-", "-q:v", 3, f, input=img.tobytes())
        return print(f)
    todo = [(s, i) for i, s in enumerate(S) if not only or s["id"] in only.split(",")]
    with ThreadPoolExecutor(max(1, (os.cpu_count() or 2) - 1)) as pool:
        for name, extra, found in pool.map(lambda x: scan(*x, ep, fps), todo):
            print(f"{name:10s}", " · ".join(f"{k} {v}" for k, v in found.items() if v) or "เรียบ", f" · จำนวนเฟรมผิดไป {extra}" if extra else "", flush=True)
    print("ภาพรวมของแต่ละฉากอยู่ที่", ep / "sheets")


if __name__ == "__main__":
    a = sys.argv[1:]
    at = a.pop(a.index("--frames") + 1) if "--frames" in a else None
    main(*[x for x in a if x != "--frames"][:2], at=at) if len([x for x in a if x != "--frames"]) else print(__doc__)
