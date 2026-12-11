"""Tách người nói nhẹ, chạy cục bộ: ECAPA (speechbrain, không cần token) + gom cụm.
Chạy bằng python của runtime/diar-venv:
  diarize.py <audio> <segments.json> <out.json> [num_speakers]
segments.json: [[start_s, end_s], ...] (từng câu SRT). out.json: ["S0","S1",...] (S0 = người nói nhiều nhất = Thầy).
"""
import sys, json, os
from collections import Counter
import numpy as np, soundfile as sf, torch

def main(audio, seg_path, out_path, k=None):
    from speechbrain.inference.speaker import EncoderClassifier
    from sklearn.cluster import AgglomerativeClustering
    wav, sr = sf.read(audio, dtype='float32')
    if wav.ndim > 1: wav = wav.mean(1)
    assert sr == 16000
    segs = json.load(open(seg_path))
    enc = EncoderClassifier.from_hparams('speechbrain/spkrec-ecapa-voxceleb',
        savedir=os.path.join(os.environ.get('VIDEOLINGO_LOCAL_ROOT', os.getcwd()), 'models', 'spkrec-ecapa'), run_opts={'device': 'cpu'})
    # mỗi câu: lấy tối đa 6s giữa câu; câu < 0.8s thì không đủ tin, kế thừa câu gần nhất
    embs, idx = [], []
    for i, (s, e) in enumerate(segs):
        if e - s < 0.8: continue
        mid = (s + e) / 2; a = max(s, mid - 3); b = min(e, mid + 3)
        x = torch.from_numpy(wav[int(a*sr):int(b*sr)])[None]
        if x.abs().mean() < 1e-4: continue
        embs.append(enc.encode_batch(x)[0, 0].numpy()); idx.append(i)
    E = np.array(embs); E /= np.linalg.norm(E, axis=1, keepdims=True)
    cl = AgglomerativeClustering(n_clusters=k, metric='cosine', linkage='average') if k else \
         AgglomerativeClustering(n_clusters=None, distance_threshold=float(os.environ.get('DIAR_TH','0.6')), metric='cosine', linkage='average')
    lab = cl.fit_predict(E)
    # cụm nhỏ (<3% thời lượng nói, hoặc chỉ 1 câu) là nhiễu/câu ngắn: gộp vào cụm lớn gần nhất
    dur = np.array([segs[i][1]-segs[i][0] for i in idx])
    for _ in range(50):
        cs = sorted(set(lab), key=lambda c: dur[lab==c].sum())
        small = [c for c in cs if dur[lab==c].sum() < 0.03*dur.sum() or (lab==c).sum() < 2]
        big = [c for c in cs if c not in small]
        if not small or not big: break
        c = small[0]; m = E[lab==c].mean(0)
        tgt = max(big, key=lambda b: float(m @ E[lab==b].mean(0)))
        # chỉ gộp khi đủ giống; còn không thì giữ (người nói thật nhưng nói ít)
        if (lab==c).sum() >= 2 and float(m @ E[lab==tgt].mean(0)) < 0.5: break
        lab[lab==c] = tgt
    order = [c for c, _ in sorted(((c, sum(segs[idx[j]][1]-segs[idx[j]][0] for j in range(len(idx)) if lab[j]==c))
                                   for c in set(lab)), key=lambda t: -t[1])]
    name = {c: f'S{n}' for n, c in enumerate(order)}
    out = [None]*len(segs)
    for j, i in enumerate(idx): out[i] = name[lab[j]]
    cnt = Counter(v for v in out if v)
    out = [v if v is None or cnt[v] >= 3 or v == 'S0' else 'S0' for v in out]  # người nói chỉ 1–2 câu: coi là nhiễu, giữ giọng Thầy
    last = 'S0'
    for i in range(len(out)):  # câu ngắn: theo câu trước
        if out[i] is None: out[i] = last
        last = out[i]
    json.dump(out, open(out_path, 'w'))
    print(Counter(out))

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]) if len(sys.argv) > 4 else None)
