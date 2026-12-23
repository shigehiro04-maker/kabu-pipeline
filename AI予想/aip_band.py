"""予想の幅を分位点回帰で直す（PREREG_予想の幅.md）。
  python aip_band.py jp|us bt        検証（2022年〜、年ごと）→ band_bt_<s>_<h>.parquet・band_bt.json・band_judge.json
  python aip_band.py jp|us train     全期間で学習 → models/band_<s>_<h>_<q>.txt
  python aip_band.py jp|us latest    最新日の幅を latest_ml.parquet・latest_ts.parquet に書き込む（判定で合格したものだけ）"""
import sys, json, time, gc
import numpy as np, pandas as pd, lightgbm as lgb
from aip_data import *
from aip_ml_backtest import build
from aip_eval import tstat

m, mode = sys.argv[1], sys.argv[2]; O = out_dir(m); MD = O / "models"
F = ["r5", "r20", "r60", "r250", "vol20", "vol60", "hi250", "lo250", "max20", "rng20", "turn20"]
SRC = {"ml": ["p_rel"], "ts": ["q10", "q50", "q90", "p_ts"]}
QS = (.1, .5, .9); STEP = 5
PRM = dict(objective="quantile", learning_rate=.05, num_leaves=31, min_data_in_leaf=500, feature_fraction=.6, bagging_fraction=.8, bagging_freq=1,
           max_bin=127, verbose=-1, num_threads=7)


def pin(y, q, a): e = y - q; return np.maximum(a * e, (a - 1) * e)


def p_from_q(q10, q50, q90):
    """0 が3点のどこに入るかを線でつなぎ、外は端の傾きで伸ばして上昇確率に（0.02〜0.98）"""
    lo = .1 + .4 * (0 - q10) / np.maximum(q50 - q10, 1e-6); hi = .5 + .4 * (0 - q50) / np.maximum(q90 - q50, 1e-6)
    cdf = np.where(0 <= q50, lo, hi); return np.clip(1 - cdf, .02, .98)


def feats(X, rows):
    cal = X["r20"].index; di = cal.get_indexer(rows["date"]); ci = X["r20"].columns.get_indexer(rows["code"]); ok = (di >= 0) & (ci >= 0)
    out = np.full((len(rows), len(F)), np.nan, "float32")
    for j, k in enumerate(F):
        v = X[k].values; out[ok, j] = v[di[ok], ci[ok]]
    return out, di


def base_band(m, h, r, X):
    if "q10" in r: return r["q10"].values, r["q50"].values, r["q90"].values
    meta = json.load(open(MD / "meta.json")); k = meta["calib"][str(h)]
    v = X["vol60"]; cal = v.index; di = cal.get_indexer(r["date"]); ci = v.columns.get_indexer(r["code"])
    s = v.values[di, ci] * np.sqrt(h); z = np.array(k["z"])[np.digitize(r["p_rel"], k["edges"])]
    return z[:, 0] * s, z[:, 1] * s, z[:, 2] * s


def rows_of(s, h):
    r = pd.read_parquet(O / f"bt_{s}_{h}.parquet"); return r.dropna(subset=["fwd"]).reset_index(drop=True)


def bt():
    C, X, M, Y, liq = build(m); cal = C.index; R = {}; J = {}
    for s in ("ml", "ts"):
        R[s] = {}
        for h in HORIZONS:
            r = rows_of(s, h); A, di = feats(X, r); A = np.c_[A, r[SRC[s]].values.astype("float32")]; y = r["fwd"].values
            b10, b50, b90 = base_band(m, h, r, X); r20 = A[:, F.index("r20")]
            out = []
            for yr in range(2022, 2027):
                a = pd.Timestamp(f"{yr}-01-01"); te = np.nonzero((r["date"] >= a) & (r["date"] < pd.Timestamp(f"{yr + 1}-01-01")))[0]
                if not len(te): continue
                start = cal.get_indexer([r["date"].iloc[te].min()])[0]; tr = np.nonzero(di + h < start)[0]
                if len(tr) < 5000: continue
                P = np.column_stack([lgb.train({**PRM, "alpha": q}, lgb.Dataset(A[tr], y[tr]), 300).predict(A[te]) for q in QS]); P.sort(axis=1)
                out.append(pd.DataFrame(dict(i=te, n10=P[:, 0], n50=P[:, 1], n90=P[:, 2])))
            o = pd.concat(out); te = o["i"].values; d = r.iloc[te].reset_index(drop=True)
            d = d.assign(n10=o["n10"].values, n50=o["n50"].values, n90=o["n90"].values, b10=b10[te], b50=b50[te], b90=b90[te], r20=r20[te])
            d.to_parquet(O / f"band_bt_{s}_{h}.parquet")
            ok = np.isfinite(d[["b10", "b50", "b90"]].values).all(1); d = d[ok]
            d["Ln"] = sum(pin(d.fwd, d[f"n{int(q*100)}"], q) for q in QS) / 3; d["Lb"] = sum(pin(d.fwd, d[f"b{int(q*100)}"], q) for q in QS) / 3
            g = d.groupby("date")[["Ln", "Lb"]].mean(); diff = g["Ln"] - g["Lb"]; lag = max(1, int(np.ceil(h / (STEP if s == "ml" else 20))))
            cov = lambda q, a: float(((q.fwd >= q[f"{a}10"]) & (q.fwd <= q[f"{a}90"])).mean())
            sub = {"全体": d, "+30%超": d[d.r20 > np.log(1.3)], "+50%超": d[d.r20 > np.log(1.5)]}
            R[s][h] = dict(days=len(g), loss_new=float(g.Ln.mean()), loss_base=float(g.Lb.mean()), d=float(diff.mean()), t=float(tstat(diff, lag)),
                           cov={k: [cov(q, "n"), cov(q, "b"), len(q)] for k, q in sub.items()},
                           med={k: [float(np.expm1(q.n50.median())), float(np.expm1(q.b50.median())), float(np.expm1(q.fwd.median()))] for k, q in sub.items()},
                           up={k: [float(np.expm1(q.n90.median())), float(np.expm1(q.b90.median())), float(np.expm1(q.fwd.quantile(.9)))] for k, q in sub.items()})
            q = R[s][h]; print(f"### {m} {s} {h:2d}日 損失 {q['loss_base']:.4f}→{q['loss_new']:.4f}（差t{q['t']:.1f}） 80%に入る割合 全体 {q['cov']['全体'][1]:.1%}→{q['cov']['全体'][0]:.1%}・+50%超 {q['cov']['+50%超'][1]:.1%}→{q['cov']['+50%超'][0]:.1%}（{q['cov']['+50%超'][2]}件） 上の端 +50%超 {q['up']['+50%超'][1]:+.0%}→{q['up']['+50%超'][0]:+.0%}（実際 {q['up']['+50%超'][2]:+.0%}）", flush=True)
            gc.collect()
        q = R[s]; better = sum(q[h]["t"] <= -1.65 and q[h]["d"] < 0 for h in HORIZONS); worse = any(q[h]["t"] >= 1 for h in HORIZONS)
        covok = 0.75 <= np.mean([q[h]["cov"]["全体"][0] for h in HORIZONS]) <= 0.85 and all(q[h]["cov"]["+50%超"][0] >= .70 for h in (20, 60))
        J[s] = dict(better=int(better), worse=bool(worse), cov=bool(covok), ok=bool(better >= 3 and not worse and covok)); print("判定 幅", s, J[s], flush=True)
    # 時系列AIの補正（上昇確率・順位）
    T = {}
    for h in HORIZONS:
        d = pd.read_parquet(O / f"band_bt_ts_{h}.parquet"); d["pc"] = p_from_q(d.n10.values, d.n50.values, d.n90.values); rows = []
        for dd, q in d.groupby("date"):
            fr = q.fwd.rank(); md = q.fwd.median()
            t0 = q.p_ts.rank(pct=True) > .9; t1 = q.n50.rank(pct=True) > .9
            rows.append((dd, q.p_ts.rank().corr(fr), q.n50.rank().corr(fr), float((q.fwd[t0] > md).mean()), float((q.fwd[t1] > md).mean()),
                         float(((q.p_ts > .5) == (q.fwd > 0)).mean()), float(((q.pc > .5) == (q.fwd > 0)).mean())))
        x = pd.DataFrame(rows, columns=["d", "ic0", "ic1", "b0", "b1", "h0", "h1"]).set_index("d"); di_, db = x.ic1 - x.ic0, x.b1 - x.b0; lag = max(1, int(np.ceil(h / 20)))
        T[h] = dict(days=len(x), ic0=float(x.ic0.mean()), ic1=float(x.ic1.mean()), d_ic=float(di_.mean()), t_ic=float(tstat(di_, lag)), b0=float(x.b0.mean()), b1=float(x.b1.mean()),
                    d_beat=float(db.mean()), hit0=float(x.h0.mean()), hit1=float(x.h1.mean()))
        q = T[h]; print(f"### {m} 時系列AIの補正 {h:2d}日 IC {q['ic0']:+.4f}→{q['ic1']:+.4f}（差t{q['t_ic']:.1f}） 上位1割の勝率 {q['b0']:.1%}→{q['b1']:.1%} 的中率 {q['hit0']:.1%}→{q['hit1']:.1%}", flush=True)
    for bk, hs in (("short", (1, 5)), ("long", (20, 60))):
        q = [T[h] for h in hs]; dd = np.mean([x["d_ic"] for x in q]); w = np.mean([x["d_beat"] for x in q]); ts = [x["t_ic"] for x in q]
        J[f"ts_rank_{bk}"] = dict(ic=round(float(dd), 4), t=[round(t, 1) for t in ts], beat=round(float(w), 4), ok=bool(dd > 0 and max(ts) >= 1.65 and min(ts) > -1 and w >= 0))
        print("判定 時系列AIの補正", bk, J[f"ts_rank_{bk}"], flush=True)
    json.dump(dict(band=R, ts_rank=T), open(O / "band_bt.json", "w"), ensure_ascii=False, indent=1); json.dump(J, open(O / "band_judge.json", "w"), ensure_ascii=False, indent=1)


def train():
    C, X, M, Y, liq = build(m)
    for s in ("ml", "ts"):
        for h in HORIZONS:
            r = rows_of(s, h); A, _ = feats(X, r); A = np.c_[A, r[SRC[s]].values.astype("float32")]
            for q in QS:
                lgb.train({**PRM, "alpha": q}, lgb.Dataset(A, r["fwd"].values), 300).save_model(str(MD / f"band_{s}_{h}_{int(q*100)}.txt"))
            print("学習 幅", m, s, h, len(r), flush=True)


def latest():
    J = json.load(open(O / "band_judge.json")); P = load_panel(m); P = {k: v.iloc[-420:] for k, v in P.items()}; X, _ = stock_features(m, P)
    last = pd.DataFrame({k: X[k].iloc[-1] for k in F})
    for s, f, cols in (("ml", "latest_ml.parquet", {"p_rel": "rel"}), ("ts", "latest_ts.parquet", None)):
        if not J.get(s, {}).get("ok") and not (s == "ts" and (J.get("ts_rank_short", {}).get("ok") or J.get("ts_rank_long", {}).get("ok"))): continue
        L = pd.read_parquet(O / f); idx = L["code"].values; A0 = last.reindex(idx).values.astype("float32")
        for h in HORIZONS:
            if s == "ml": E = L[[f"rel{h}"]].values
            else: E = np.c_[L[f"lo{h}"], L[f"md{h}"], L[f"hi{h}"], L[f"p{h}"]]
            A = np.c_[A0, E.astype("float32")]
            Q = np.column_stack([lgb.Booster(model_file=str(MD / f"band_{s}_{h}_{int(q*100)}.txt")).predict(A) for q in QS]); Q.sort(axis=1)
            if J.get(s, {}).get("ok"): L[f"lo{h}"], L[f"md{h}"], L[f"hi{h}"] = Q[:, 0], Q[:, 1], Q[:, 2]
            if s == "ts" and J.get("ts_rank_" + ("short" if h <= 5 else "long"), {}).get("ok"):
                L[f"p{h}"] = p_from_q(Q[:, 0], Q[:, 1], Q[:, 2]); L[f"rk{h}"] = Q[:, 1]
        L.to_parquet(O / f); print("幅を直した", m, s, len(L), flush=True)


{"bt": bt, "train": train, "latest": latest}[mode]()
