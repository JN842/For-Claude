"""นักพากย์: พูดบทด้วยโมเดล VoxCPM2 (OpenBMB, Apache-2.0 ใช้หารายได้ได้ พูดไทยได้ กำกับอารมณ์เป็นคำอธิบายได้)

โมเดลต้นฉบับพูดทีละประโยค บนซีพียูช้าราว 5 เท่าของเสียงจริง ที่นี่พูดพร้อมกันหลายประโยคในรอบเดียว เลยเร็วขึ้นหลายเท่า
    A = Actor(); A.say([dict(text="กินข้าวหรือยัง", ask="gentle old woman, warm", ref="engine/cast/ยาย.flac", seed=1), ...]) -> ทยอยคืน (ลำดับงาน, คลื่นเสียง 48k)
ask = คำกำกับการแสดง (อังกฤษหรือจีน โมเดลเข้าใจดีสุด) · ref = เสียงตัวอย่างของตัวละคร ถ้าไม่ใส่ โมเดลจะแต่งเสียงใหม่ตาม ask
"""
import os, pathlib, sys, time

SR = 48000
MODEL = os.environ.get("ACTOR", "openbmb/VoxCPM2")


class Actor:
    def __init__(self, slots=8, room=1024, steps=10, cfg=2.0):
        import torch
        if not hasattr(torch.jit, "script"): torch.jit.script = lambda f: f       # PyTorch รุ่นใหม่ตัดคำสั่งนี้ออกแล้ว แต่แพ็กเกจยังเรียกใช้
        from voxcpm.model.voxcpm2 import VoxCPM2Model
        path = MODEL if os.path.isdir(MODEL) else __import__("huggingface_hub").snapshot_download(MODEL)
        self.t = torch; self.m = m = VoxCPM2Model.from_local(path, optimize=False); self.dev, self.kind = m.device, m._dtype(); self.slots, self.steps, self.cfg, self.refs = slots, steps, cfg, {}
        for lm in (m.base_lm, m.residual_lm): lm.setup_cache(slots, room, self.dev, self.kind)
        if str(self.dev) == "cpu" and self.kind == torch.bfloat16: self._pack()
        self.room = room; s = torch.linspace(1, 0, steps + 1, device=self.dev, dtype=self.kind); self.span = s + (torch.cos(torch.pi / 2 * s) - 1 + s)

    def _pack(self):
        """บนซีพียู: จัดเรียงน้ำหนักของโมเดลไว้ล่วงหน้าครั้งเดียว ไม่ต้องเรียงใหม่ทุกจังหวะ"""
        t = self.t; mk = t.ops.mkldnn
        for q in self.m.modules():
            if not isinstance(q, t.nn.Linear) or q.weight.numel() < 1 << 20: continue
            try: w = mk._reorder_linear_weight(q.weight.data, 64)
            except Exception: return      # เครื่องนี้ไม่มีคำสั่งนี้ ใช้แบบปกติ
            q.forward = lambda x, w=w, b=q.bias: mk._linear_pointwise(x.contiguous(), w, b, "none", [], "")
            q.weight.data = t.empty(0, dtype=self.kind)

    def _start(self, job, slot):
        """อ่านบทหนึ่งประโยคเข้าช่องที่ slot"""
        t, m = self.t, self.m; ask = job.get("ask"); ids = m.text_tokenizer((f"({ask})" if ask else "") + job["text"]); D = m.audio_vae.latent_dim
        text = t.tensor(ids + [m.audio_start_token], dtype=t.int32); feat = t.zeros((len(text), m.patch_size, D)); tm = t.ones(len(text)); am = t.zeros(len(text))
        if ref := job.get("ref"):
            if ref not in self.refs: self.refs[ref] = m._encode_wav(str(ref))
            a, b, c, d = m._make_ref_prefix(self.refs[ref], "cpu"); text, feat, tm, am = t.cat([a, text]), t.cat([b, feat]), t.cat([c, tm]), t.cat([d, am])
        feat = feat[None].to(self.dev, self.kind); tm, am = (q[None, :, None].to(self.dev, self.kind) for q in (tm, am))
        e = m.enc_to_lm_proj(m.feat_encoder(feat)); h, kv = m.base_lm(inputs_embeds=tm * m.base_lm.embed_tokens(text[None].to(self.dev)) + am * e, is_causal=True)
        h = m.fsq_layer(h) * am + h * tm; r, rv = m.residual_lm(inputs_embeds=m.fusion_concat_proj(t.cat((h, am * e), -1)), is_causal=True)
        for lm, q in ((m.base_lm, kv), (m.residual_lm, rv)):
            for i, (k, v) in enumerate(q): lm.kv_cache.kv_cache[0, i, slot, :, :len(text)] = k[0]; lm.kv_cache.kv_cache[1, i, slot, :, :len(text)] = v[0]
        return dict(h=h[0, -1], r=r[0, -1], cond=feat[0, -1], pos=len(text), out=[], gen=t.Generator().manual_seed(job.get("seed", 1)), most=min(job.get("most", 9999), self.room - len(text) - 1))

    def _step(self, lm, x, pos):
        """คำนวณหนึ่งจังหวะของทุกช่องพร้อมกัน แต่ละช่องอยู่คนละตำแหน่งได้"""
        t = self.t; from voxcpm.modules.minicpm4.model import apply_rotary_pos_emb
        B = len(x); K, V = lm.kv_cache.kv_cache[0], lm.kv_cache.kv_cache[1]; top = int(pos.max()) + 1; rows = t.arange(B, device=x.device); mask = (t.arange(top, device=x.device)[None] <= pos[:, None])[:, None, None]
        turn = tuple(q[:, None, None] for q in lm.rope_emb(pos)) if lm.rope_emb is not None else None
        for i, L in enumerate(lm.layers):
            a = L.self_attn; y = L.input_layernorm(x); q, k, v = (f(y).view(B, 1, n, a.head_dim).transpose(1, 2) for f, n in ((a.q_proj, a.num_heads), (a.k_proj, a.num_key_value_heads), (a.v_proj, a.num_key_value_heads)))
            if turn: q, k = apply_rotary_pos_emb(q, k, *turn)
            K[i][rows, :, pos] = k[:, :, 0]; V[i][rows, :, pos] = v[:, :, 0]
            o = t.nn.functional.scaled_dot_product_attention(q, K[i][:B, :, :top], V[i][:B, :, :top], attn_mask=mask, enable_gqa=True)
            x = x + a.o_proj(o.transpose(1, 2).reshape(B, -1)); x = x + L.mlp(L.post_attention_layernorm(x))
        return lm.norm(x)

    def say(self, jobs):
        import numpy as np
        t, m = self.t, self.m; todo = list(enumerate(jobs))[::-1]; live = []
        with t.inference_mode():
            while todo or live:
                while todo and len(live) < self.slots: i, job = todo.pop(); live.append((i, self._start(job, len(live))))
                S = [s for _, s in live]; h, r = (t.stack([s[k] for s in S]) for k in "hr"); cond = t.stack([s["cond"] for s in S])
                z = t.stack([t.randn((m.feat_dim, m.patch_size), generator=s["gen"]) for s in S]).to(self.dev, self.kind)
                p = m.feat_decoder.solve_euler(x=z, t_span=self.span, mu=t.cat((m.lm_to_dit_proj(h), m.res_to_dit_proj(r)), -1), cond=cond.transpose(1, 2).contiguous(), cfg_value=self.cfg).transpose(1, 2)
                e = m.enc_to_lm_proj(m.feat_encoder(p[:, None]))[:, 0]; end = m.stop_head(m.stop_actn(m.stop_proj(h))).argmax(-1).tolist()
                pos = t.tensor([s["pos"] for s in S], device=self.dev); h = m.fsq_layer(self._step(m.base_lm, e, pos)); r = self._step(m.residual_lm, m.fusion_concat_proj(t.cat((h, e), -1)), pos); keep = []
                for b, (i, s) in enumerate(live):
                    s["out"].append(p[b]); s.update(h=h[b], r=r[b], cond=p[b], pos=s["pos"] + 1); n = len(s["out"])
                    if (end[b] and n > 3) or n >= s["most"]: yield i, m.audio_vae.decode(t.cat(s["out"]).T[None].to(t.float32)).reshape(-1).cpu().numpy().astype(np.float32)
                    else: keep.append(b)
                if len(keep) < len(live):      # ปิดช่องที่พูดจบ เลื่อนช่องที่เหลือมาชิดกัน
                    for lm in (m.base_lm, m.residual_lm): lm.kv_cache.kv_cache[:, :, :len(keep)] = lm.kv_cache.kv_cache[:, :, keep].clone()
                    live = [live[b] for b in keep]


if __name__ == "__main__":      # python engine/actor.py งาน.json โฟลเดอร์   งาน = [{"id": ..., "text": ..., "ask": ..., "ref": ..., "seed": ...}]
    import json, soundfile as sf
    J = json.load(open(sys.argv[1])); O = pathlib.Path(sys.argv[2]); O.mkdir(parents=True, exist_ok=True); J = [j for j in J if not (O / f"{j['id']}.wav").exists()]
    s = time.time(); A = Actor(slots=int(os.environ.get("SLOTS", 8))); print("โหลด %.0f วิ" % (time.time() - s), flush=True); s = time.time(); n = 0
    for i, w in A.say(J): sf.write(O / f"{J[i]['id']}.wav", w, SR); n += len(w) / SR; print("%s %.1f วิ  (รวม %.0f วิ ใช้เวลา %.0f วิ)" % (J[i]["id"], len(w) / SR, n, time.time() - s), flush=True)
