"""หน้าอ่านบท: แตะบรรทัดไหนก็ฟังเสียงร่างจากตรงนั้น จดจุดที่อยากแก้ไว้ใต้บรรทัดได้ ใช้ตอนให้ผู้ใช้อนุมัติบทก่อนวาดฉาก
    python engine/build.py episodes/ep01-ledger --audio      ทำเสียงร่างก่อน
    python engine/review.py episodes/ep01-ledger             ได้ out/review/index.html กับ draft.mp3
    ... --extra โฟลเดอร์      แทรกเนื้อหาเพิ่ม: hero.html ข้างชื่อเรื่อง · links.html ปุ่มไปแต่ละส่วน · top.html ก่อนบท · bottom.html ท้ายหน้า
                             รูป เสียง และคลิปในโฟลเดอร์นั้นถูกคัดลอกไปด้วย
เผยแพร่เป็นหน้าเว็บส่วนตัว (artifact) แล้วประกาศความสามารถ db ที่จดไว้จะอยู่ในคอลเลกชัน notes ให้ Claude เปิดอ่านได้
"""
import hashlib, html, json, pathlib, re, shutil, subprocess, sys
import build

E = pathlib.Path(__file__).parent
mmss = lambda t: f"{int(t // 60)}:{int(t % 60):02d}"


def scenes(S, tl):
    """บทเป็น HTML ทีละฉาก รหัสของบรรทัดผูกกับคำพูด แก้บรรทัดอื่นแล้วที่จดไว้ไม่ย้ายที่"""
    out, L, q = [], tl["lines"], lambda s: html.escape(str(s), quote=True)
    for i, sc in enumerate(S["scenes"]):
        li, seen = [], {}
        for l in (l for l in L if l["scene"] == i):
            h = hashlib.sha1(l["text"].encode()).hexdigest()[:6]; seen[h] = seen.get(h, 0) + 1; tell = l["who"] == "ผู้เล่า"
            li.append(f'<li data-id="{sc["id"]}-{h}{"-" + str(seen[h]) if seen[h] > 1 else ""}" data-t="{l["t0"]}" data-scene="{sc["id"]}" data-name="{q(sc["name"])}" data-who="{q(l["who"])}" data-text="{q(l["text"])}">'
                      f'<button type="button"><time>{mmss(l["t0"])}</time><span>{"" if tell else f"<b>{q(l["who"])}</b>"}{q(l["text"])}</span></button></li>')
        out.append(f'<article class="scene" id="{sc["id"]}"><header><h3>{q(sc["name"])}</h3><span>ฉาก {i + 1} เริ่ม {mmss(tl["scenes"][i]["t0"])}</span><p>ภาพ: {q(sc["look"])}</p></header><ol class="lines">\n' + "\n".join(li) + "\n</ol></article>")
    return "\n".join(out)


def main(ep, extra=None):
    ep = pathlib.Path(ep); md = (ep / "script.md").read_text("utf8"); S = build.parse(md); tl = json.loads((ep / "out/timeline.json").read_text("utf8")); out = ep / "out/review"
    if [l["text"] for l in tl["lines"]] != [l["text"] for s in S["scenes"] for l in s["lines"]]: raise SystemExit("บทถูกแก้หลังทำเสียงร่าง รัน build.py --audio ใหม่ก่อน")
    shutil.rmtree(out, ignore_errors=True); out.mkdir(parents=True); x = pathlib.Path(extra) if extra else None
    slot = lambda n: (x / f"{n}.html").read_text("utf8").strip() if x and (x / f"{n}.html").exists() else ""
    for f in (x.iterdir() if x else []):
        if f.suffix in (".mp4", ".mp3", ".png", ".jpg"): shutil.copy(f, out / f.name)
    story = re.search(r"^>\s*เรื่องย่อ\s*:\s*(.+)$", md, re.M)
    put = dict(title=html.escape(S["title"]), story=html.escape(story[1]) if story else "", length=mmss(round(tl["duration"])), seconds=tl["duration"], ep=ep.name, first=html.escape(S["scenes"][0]["name"]), scenes=scenes(S, tl), **{n: slot(n) for n in ("hero", "links", "top", "bottom")})
    (out / "index.html").write_text(re.sub(r"\{\{(\w+)\}\}", lambda m: str(put[m[1]]), (E / "review.html").read_text("utf8")), "utf8")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", ep / "out/mix.wav", "-b:a", "96k", out / "draft.mp3"], check=True)
    print("หน้าอ่านบท ->", out / "index.html")


if __name__ == "__main__": main(sys.argv[1], sys.argv[sys.argv.index("--extra") + 1] if "--extra" in sys.argv else None)
