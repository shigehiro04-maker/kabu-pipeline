"""AI予想の深層学習（MLP・1次元CNN）。比較の結果（PREREG_深層学習.md、dl_judge.json）で合格したものだけ使う。
注意：Mac では torch を lightgbm より先に読み込まないと止まる・落ちる（2026-12-22）。この部品を lightgbm より先に import する。"""
import json
import numpy as np, pandas as pd, torch, torch.nn as nn
from aip_data import HERE

SEQ = 120
MODEL = json.load(open(HERE / "model.json"))   # {市場: {short|long: "LightGBM"|"LightGBMとMLPの平均"|"1次元CNN"}}
SEG = [("値動きの形（直近1週間）", -5, None), ("値動きの形（2〜4週間前）", -20, -5), ("値動きの形（1〜3か月前）", -60, -20), ("値動きの形（3〜6か月前）", -120, -60)]
dev = "mps" if torch.backends.mps.is_available() else "cpu"


class MLP(nn.Module):
    def __init__(s, k):
        super().__init__(); L = []; a = k
        for b in (32, 16, 8): L += [nn.Linear(a, b), nn.BatchNorm1d(b), nn.ReLU(), nn.Dropout(.2)]; a = b
        s.f = nn.Sequential(*L, nn.Linear(a, 1))
    def forward(s, x): return s.f(x).squeeze(-1)


class CNN(nn.Module):
    def __init__(s):
        super().__init__()
        s.f = nn.Sequential(nn.Conv1d(1, 16, 5, padding=2), nn.ReLU(), nn.Conv1d(16, 16, 5, stride=2, padding=2), nn.ReLU(),
                            nn.Conv1d(16, 32, 5, stride=2, padding=2), nn.ReLU(), nn.AdaptiveAvgPool1d(1), nn.Flatten(), nn.Dropout(.3), nn.Linear(32, 1))
    def forward(s, x): return s.f(x.unsqueeze(1)).squeeze(-1)


def fit(net, X, y, ep, seed, bs=4096):
    """比較のときと同じ学習（AdamW 0.001・重み減衰 1e-4・周回数固定）"""
    torch.manual_seed(seed); net = net.to(dev); opt = torch.optim.AdamW(net.parameters(), 1e-3, weight_decay=1e-4); lf = nn.BCEWithLogitsLoss()
    Xt, yt, n = torch.from_numpy(X), torch.from_numpy(y.astype("float32")), len(X); g = torch.Generator().manual_seed(seed)
    for _ in range(ep):
        net.train(); p = torch.randperm(n, generator=g)
        for i in range(0, n, bs):
            b = p[i:i + bs]; opt.zero_grad(); lf(net(Xt[b].to(dev).float()), yt[b].to(dev)).backward(); opt.step()
    return net.cpu().eval()


def logits(net, X):
    with torch.no_grad():
        return np.concatenate([net(torch.from_numpy(X[i:i + 32768]).float()).numpy() for i in range(0, len(X), 32768)]) if len(X) else np.zeros(0, "float32")


def rank_rows(A, D):
    """材料を日ごとの順位（−0.5〜0.5、欠けは0）に直す。学習の行は売買が十分な銘柄だけ"""
    return np.nan_to_num(pd.DataFrame(A).groupby(D).rank(pct=True).values.astype("float32") - .5)


def rank_last(A, liq):
    """最新日：売買が十分な銘柄の中での順位。それ以外の銘柄は、その並びのどこに入るかで付ける"""
    A = np.asarray(A, "float64"); out = np.zeros(A.shape, "float32")
    for j in range(A.shape[1]):
        ref = np.sort(A[liq & np.isfinite(A[:, j]), j]); x = A[:, j]; ok = np.isfinite(x)
        if len(ref):
            lo = np.searchsorted(ref, x[ok], "left"); hi = np.searchsorted(ref, x[ok], "right"); out[ok, j] = ((lo + hi) / 2 + .5) / len(ref) - .5
    return np.clip(out, -.5, .5)


def rel_returns(C, liq):
    """日次リターンから、その日の売買が十分な銘柄の真ん中を引いて10倍したもの（日付×銘柄）"""
    lc = np.log(C.values.astype("float32")); r = np.clip(np.diff(lc, axis=0, prepend=np.nan), -.5, .5)
    med = np.nanmedian(np.where(liq.values, r, np.nan), axis=1)
    return np.nan_to_num((r - med[:, None]) * 10).astype("float32")


def seqs(rx, D, S):
    Q = np.zeros((len(D), SEQ), "float16")
    for d in np.unique(D):
        ix = np.nonzero(D == d)[0]; Q[ix] = rx[d - SEQ + 1:d + 1][:, S[ix]].T
    return Q


def occlusion(net, Q, k=8, seed=0):
    """1次元CNNの根拠：期間ごとに、その銘柄の値動きを他の銘柄の同じ期間の値動き（無作為に8回）に入れ替えたとき、
    予想（logit）がどれだけ下がるか。0に置き換えると「まったく動かない」形になり、穏やかな値動きを好むこのモデルでは
    根拠が見えなくなったため、入れ替えにした（2026-12-22）"""
    base = logits(net, Q); out = []; rng = np.random.default_rng(seed)
    for _, a, b in SEG:
        acc = np.zeros(len(Q))
        for _ in range(k):
            Z = Q.copy(); Z[:, a:b] = Q[rng.permutation(len(Q)), a:b]; acc += logits(net, Z)
        out.append(base - acc / k)
    return np.stack(out, axis=1)
