"""AI予想：株価以外の材料を足すと良くなるかの検証。  python aip_ext_backtest.py jp|us
同じ行・同じ期間・同じ設定で「株価だけ」と「材料を足したもの」を学習し、日ごとの成績の差を調べる。
東証は決算が2024年7月〜なので、2025年7月から四半期ごと。米国は2020年から年ごと。乱数の当たり外れをならすため種を変えて平均する。
出力：ext_<h>.parquet（各方法の予想）, ext_summary.json"""
import sys, json, time, gc
import numpy as np, pandas as pd, lightgbm as lgb
from aip_data import *
from aip_ml_backtest import PARAM, ROUNDS, build, rows
from aip_extra import features
from aip_eval import tstat

# 使い方は PREREG_材料追加.md。 python aip_ext_backtest.py jp A ／ jp B ／ us A
m, stage = sys.argv[1], sys.argv[2]; STEP = 5; BLOCK = {1: "short", 5: "short", 20: "long", 60: "long"}
AD = json.load(open(HERE / "adopt.json"))
P0 = load_panel(m); VOL = P0["volume"]; del P0
C, X, M, Y, liq = build(m); names = list(X); cal = C.index
didx = np.arange(260, len(cal), STEP); A, D, S = rows(X, M, liq, didx, names, []); del X; gc.collect()
t = time.time(); W = {("jp", "A"): ["業種・ベータ", "割安・質"], ("jp", "B"): ["業種・ベータ", "割安・質", "決算", "需給", "信用残"], ("us", "A"): None}[(m, stage)]
G = features(m, C, D, S, VOL, W); G.pop("信用残", None); print("材料", {g: list(f) for g, f in G.items()}, f"{time.time()-t:.0f}s", flush=True); del VOL
late = D >= len(cal) - 60
for g, f in G.items(): print(g, "直近で値がある割合", {k: round(float(np.isfinite(v[late]).mean()), 2) for k, v in f.items()}, "| 2021年", {k: round(float(np.isfinite(v[cal.year.values[D] == 2021]).mean()), 2) for k, v in list(f.items())[:3]}, flush=True)
cols = names + [k for f in G.values() for k in f]; A = np.concatenate([A] + [v[:, None] for f in G.values() for v in f.values()], axis=1)
grp = {g: [cols.index(k) for k in f] for g, f in G.items()}; b0 = list(range(len(names))); al = lambda gs: [i for g in gs for i in grp[g]]
def variants(h):
    if stage == "B":
        base = b0 + al(AD.get(m, {}).get(BLOCK[h], [])); return {"株価だけ": base, "＋決算": base + al(["決算"]), "＋需給": base + al(["需給"]), "＋決算＋需給": base + al(["決算", "需給"])}
    V = {"株価だけ": b0, **{"＋" + g: b0 + al([g]) for g in grp}}; V["＋全部"] = b0 + al(list(grp)); return V
folds = list(pd.date_range("2025-07-01", cal[-1], freq="QS")) if stage == "B" else [pd.Timestamp(f"{y}-01-01") for y in range(2021, 2027)]
SEED = (7, 17) if stage == "B" else (7,)
R = {}
for h in HORIZONS:
    V = variants(h)
    f = Y[h].values[D, S]; ok = np.isfinite(f); med = pd.Series(np.where(ok, f, np.nan)).groupby(D).transform("median").values; y = (f > med).astype("int8"); out = []
    for i, a in enumerate(folds):
        b = folds[i + 1] if i + 1 < len(folds) else cal[-1] + pd.Timedelta(days=1); te = np.nonzero((cal[D] >= a) & (cal[D] < b) & ok)[0]
        if not len(te): continue
        tr = np.nonzero((D + h < D[te].min()) & ok)[0]; r = pd.DataFrame(dict(d=D[te], s=S[te], fwd=f[te])); t = time.time()
        for v, ix in V.items():
            p = 0
            ds = A[np.ix_(tr, ix)]; dt_ = A[np.ix_(te, ix)]
            for sd in SEED: p = p + lgb.train({**PARAM, "seed": sd}, lgb.Dataset(ds, y[tr]), ROUNDS).predict(dt_)
            r[v] = (p / len(SEED)).astype("float32")
        out.append(r); print(h, a.date(), len(tr), len(te), f"{time.time()-t:.0f}s", flush=True)
    r = pd.concat(out); r["date"] = cal[r["d"]]; r["code"] = C.columns.values[r["s"]]; r.drop(columns=["d", "s"]).to_parquet(out_dir(m) / f"ext_{stage}_{h}.parquet")
    dd = {v: [] for v in V}
    for d, q in r.groupby("date"):
        fr = q["fwd"].rank(); md = q["fwd"].median(); e = np.expm1(q["fwd"].clip(-3, 1.5))
        for v in V:
            top = q[v].rank(pct=True) > .9; dd[v].append((d, q[v].rank().corr(fr), (q["fwd"][top] > md).mean(), e[top].mean() - e.mean()))
    T = {v: pd.DataFrame(x, columns=["d", "ic", "bt", "ex"]).set_index("d") for v, x in dd.items()}; lag = max(1, int(np.ceil(h / STEP))); R[h] = {}
    for v, x in T.items():
        df = x["ic"] - T["株価だけ"]["ic"]; db = x["bt"] - T["株価だけ"]["bt"]
        R[h][v] = dict(days=len(x), ic=float(x.ic.mean()), beat=float(x.bt.mean()), ex=float(x.ex.mean()), d_ic=float(df.mean()), t_ic=float(tstat(df, lag)) if v != "株価だけ" else None, win=float((df > 0).mean()), d_beat=float(db.mean()), t_beat=float(tstat(db, lag)) if v != "株価だけ" else None)
        q = R[h][v]; print(f"### {m} {h:2d}日 {v:8s} 日数{q['days']} IC {q['ic']:+.4f} 上位1割の勝率 {q['beat']*100:.1f}% 上乗せ {q['ex']*100:+.2f}% | 差 IC {q['d_ic']:+.4f}(t{q['t_ic'] or 0:.1f}) 勝率 {q['d_beat']*100:+.2f}pt(t{q['t_beat'] or 0:.1f})", flush=True)
json.dump(R, open(out_dir(m) / f"ext_{stage}.json", "w"), ensure_ascii=False, indent=1); print("完了", m)

# 事前に決めた基準で判定
J = {}
for bk, hs in (("short", (1, 5)), ("long", (20, 60))):
    best = None
    for v in R[hs[0]]:
        if v == "株価だけ": continue
        q = [R[h][v] for h in hs]; d = np.mean([x["d_ic"] for x in q]); w = np.mean([x["d_beat"] for x in q]); ts = [x["t_ic"] for x in q]; ok = d > 0 and max(ts) >= 1.65 and min(ts) > -1 and w >= 0
        J[f"{bk} {v}"] = dict(ic=round(float(d), 4), t=[round(x, 1) for x in ts], beat=round(float(w), 4), ok=bool(ok)); print("判定", bk, v, J[f"{bk} {v}"])
        if ok and (best is None or d > best[0]): best = (d, v)
    now = list(AD.get(m, {}).get(bk, [])) if stage == "B" else []
    add = [] if best is None else (list(grp) if best[1] == "＋全部" else [g for g in best[1].split("＋") if g])
    AD.setdefault(m, {}) if isinstance(AD.get(m), dict) else AD.__setitem__(m, {}); AD[m][bk] = now + add; print("採用", m, bk, AD[m][bk])
json.dump(AD, open(HERE / "adopt.json", "w"), ensure_ascii=False); json.dump(J, open(out_dir(m) / f"ext_{stage}_judge.json", "w"), ensure_ascii=False, indent=1)
