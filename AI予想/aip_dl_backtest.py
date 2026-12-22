"""AI予想：深層学習（MLP・1次元CNN）と LightGBM の比較。 python aip_dl_backtest.py jp|us  （PREREG_深層学習.md）"""
import sys, json, time, gc, warnings, faulthandler
faulthandler.enable()
if len(sys.argv) > 2 and sys.argv[2] != "gbm":
    import torch
import numpy as np, pandas as pd
from aip_data import *
from aip_ml_backtest import PARAM, ROUNDS, build, rows
from aip_extra import features
from aip_eval import tstat
warnings.simplefilter("ignore")

m = sys.argv[1]; MODE = sys.argv[2]; STEP = 5; SEQ = 120; BLOCK = {1: "short", 5: "short", 20: "long", 60: "long"}
AD = json.load(open(HERE / "adopt.json"))[m]
if MODE == "gbm":
    import lightgbm as lgb
else:
    import torch, torch.nn as nn; dev = "mps" if torch.backends.mps.is_available() else "cpu"; torch.set_num_threads(6)
P0 = load_panel(m); VOL = P0["volume"]; del P0
C, X, M, Y, liq = build(m); names = list(X); cal = C.index
didx = np.arange(260, len(cal), STEP); A, D, S = rows(X, M, liq, didx, names, []); del X; gc.collect()
want = sorted({g for b in AD.values() for g in b}); G = features(m, C, D, S, VOL, want) if want else {}; del VOL
gc_ = {g: list(G[g]) for g in want}; cols = names + [k for g in want for k in gc_[g]]
A = np.concatenate([A] + [G[g][k][:, None] for g in want for k in gc_[g]], axis=1).astype("float32"); del G; gc.collect()
use = {h: list(range(len(names))) + [cols.index(k) for g in AD.get(BLOCK[h], []) for k in gc_[g]] for h in HORIZONS}
print(m, MODE, "行", A.shape, {h: len(u) for h, u in use.items()}, flush=True)
R = np.nan_to_num(pd.DataFrame(A).groupby(D).rank(pct=True).values.astype("float32") - .5)
lc = np.log(C.values.astype("float32")); r = np.clip(np.diff(lc, axis=0, prepend=np.nan), -.5, .5)
med = np.nanmedian(np.where(liq.values, r, np.nan), axis=1); rx = np.nan_to_num((r - med[:, None]) * 10).astype("float32"); del r, lc
Q = np.zeros((len(D), SEQ), "float16")
for d in np.unique(D):
    ix = np.nonzero(D == d)[0]; Q[ix] = rx[d - SEQ + 1:d + 1][:, S[ix]].T
del rx; gc.collect(); print("系列", Q.shape, flush=True)


if MODE != "gbm":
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


    def fit(make, Xtr, ytr, Xte, ep, seed, bs=4096):
        torch.manual_seed(seed); net = make().to(dev); opt = torch.optim.AdamW(net.parameters(), 1e-3, weight_decay=1e-4); lf = nn.BCEWithLogitsLoss()
        Xt, yt, n = torch.from_numpy(Xtr), torch.from_numpy(ytr.astype("float32")), len(Xtr); g = torch.Generator().manual_seed(seed)
        for e in range(ep):
            net.train(); p = torch.randperm(n, generator=g)
            for i in range(0, n, bs):
                b = p[i:i + bs]; opt.zero_grad(); l = lf(net(Xt[b].to(dev).float()), yt[b].to(dev)); l.backward(); opt.step()
        net.eval(); o = []
        with torch.no_grad():
            for i in range(0, len(Xte), 32768): o.append(torch.sigmoid(net(torch.from_numpy(Xte[i:i + 32768]).to(dev).float())).cpu().numpy())
        return np.concatenate(o)

GB = {} if MODE == "gbm" else {h: None for h in HORIZONS}
rk = lambda d, x: pd.Series(x).groupby(d).rank(pct=True).values
VN = ["LightGBM", "MLPに置き換え", "1次元CNNに置き換え", "LightGBMとMLPの平均"]; RES = {}
folds = [pd.Timestamp(f"{y}-01-01") for y in range(2021, 2027)]
for h in HORIZONS:
    if MODE != "gbm":
        g = pd.read_parquet(out_dir(m) / f"dl_gbm_{h}.parquet"); GB[h] = {k: x["LightGBM"].values for k, x in g.groupby("fold")}
    f = Y[h].values[D, S]; ok = np.isfinite(f); md = pd.Series(np.where(ok, f, np.nan)).groupby(D).transform("median").values; y = (f > md).astype("int8"); out = []; u = use[h]
    for i, a in enumerate(folds):
        b = folds[i + 1] if i + 1 < len(folds) else cal[-1] + pd.Timedelta(days=1); te = np.nonzero((cal[D] >= a) & (cal[D] < b) & ok)[0]
        if not len(te): continue
        tr = np.nonzero((D + h < D[te].min()) & ok)[0]; t = time.time(); o = pd.DataFrame(dict(d=D[te], s=S[te], fwd=f[te]))
        if MODE == "gbm":
            o["fold"] = i; o["LightGBM"] = lgb.train(PARAM, lgb.Dataset(A[np.ix_(tr, u)], y[tr]), ROUNDS).predict(A[np.ix_(te, u)]); out.append(o); print(h, a.year, len(tr), len(te), f"{time.time()-t:.0f}s", flush=True); continue
        o["LightGBM"] = GB[h][i]
        Rtr, Rte = R[np.ix_(tr, u)], R[np.ix_(te, u)]; print(" mlp", flush=True)
        o["MLPに置き換え"] = np.mean([fit(lambda: MLP(len(u)), Rtr, y[tr], Rte, 8, s) for s in (1, 2, 3)], axis=0); del Rtr, Rte
        print(" cnn", flush=True); o["1次元CNNに置き換え"] = fit(CNN, Q[tr], y[tr], Q[te], 6, 1)
        o["LightGBMとMLPの平均"] = (rk(o["d"], o["LightGBM"].values) + rk(o["d"], o["MLPに置き換え"].values)) / 2
        out.append(o); print(h, a.year, len(tr), len(te), f"{time.time()-t:.0f}s", flush=True); gc.collect()
    if MODE == "gbm":
        pd.concat(out).to_parquet(out_dir(m) / f"dl_gbm_{h}.parquet"); continue
    r = pd.concat(out); r["date"] = cal[r["d"]]; r["code"] = C.columns.values[r["s"]]; r.drop(columns=["d", "s"]).to_parquet(out_dir(m) / f"dl_{h}.parquet")
    dd = {v: [] for v in VN}
    for d, q in r.groupby("date"):
        fr = q["fwd"].rank(); mm = q["fwd"].median(); e = np.expm1(q["fwd"].clip(-3, 1.5))
        for v in VN:
            top = q[v].rank(pct=True) > .9; dd[v].append((d, q[v].rank().corr(fr), (q["fwd"][top] > mm).mean(), e[top].mean() - e.mean()))
    T = {v: pd.DataFrame(x, columns=["d", "ic", "bt", "ex"]).set_index("d") for v, x in dd.items()}; lag = max(1, int(np.ceil(h / STEP))); RES[h] = {}
    for v, x in T.items():
        di, db = x["ic"] - T["LightGBM"]["ic"], x["bt"] - T["LightGBM"]["bt"]
        RES[h][v] = dict(days=len(x), ic=float(x.ic.mean()), beat=float(x.bt.mean()), ex=float(x.ex.mean()), d_ic=float(di.mean()), t_ic=float(tstat(di, lag)) if v != "LightGBM" else 0.0,
                         d_beat=float(db.mean()), t_beat=float(tstat(db, lag)) if v != "LightGBM" else 0.0)
        q = RES[h][v]; print(f"### {m} {h:2d}日 {v:14s} IC {q['ic']:+.4f} 上位1割の勝率 {q['beat']*100:.1f}% 上乗せ {q['ex']*100:+.2f}% | 差 IC {q['d_ic']:+.4f}(t{q['t_ic']:.1f}) 勝率 {q['d_beat']*100:+.2f}pt(t{q['t_beat']:.1f})", flush=True)
if MODE == "gbm": print("完了 gbm", m); sys.exit()
J = {}
for bk, hs in (("short", (1, 5)), ("long", (20, 60))):
    best = None
    for v in VN[1:]:
        q = [RES[h][v] for h in hs]; d = np.mean([x["d_ic"] for x in q]); w = np.mean([x["d_beat"] for x in q]); ts = [x["t_ic"] for x in q]
        okk = bool(d > 0 and max(ts) >= 1.65 and min(ts) > -1 and w >= 0); J[f"{bk} {v}"] = dict(ic=round(float(d), 4), t=[round(x, 1) for x in ts], beat=round(float(w), 4), ok=okk)
        print("判定", bk, v, J[f"{bk} {v}"])
        if okk and (best is None or d > best[0]): best = (d, v)
    J[bk] = best[1] if best else "LightGBM"; print("採用", m, bk, J[bk])
json.dump(RES, open(out_dir(m) / "dl.json", "w"), ensure_ascii=False, indent=1); json.dump(J, open(out_dir(m) / "dl_judge.json", "w"), ensure_ascii=False, indent=1); print("完了", m)
