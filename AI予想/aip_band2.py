"""予想の幅：急騰・急落した銘柄だけ直す（PREREG_予想の幅2.md）。
  python aip_band2.py jp|us bt       検証 → band2_bt.json・band2_judge.json（band_bt_<s>_<h>.parquet の b10/b50/b90 と r20 を使う）
  python aip_band2.py jp|us train    全期間の実績で組ごとの直し方 → AI予想/band2_<市場>.json（設定としてクラウドへ送る）
  python aip_band2.py jp|us latest   最新日の幅を latest_ml.parquet・latest_ts.parquet に反映（合格したものだけ）"""
import sys, json
import numpy as np, pandas as pd
from aip_data import *
from aip_eval import tstat

m, mode = sys.argv[1], sys.argv[2]; O = out_dir(m); QS = (.1, .5, .9)
EDGES = [-np.inf, np.log(.5), np.log(.7), np.log(1.3), np.log(1.5), np.log(2.0), np.inf]; MID = 2


def grp(r20): return np.digitize(r20, EDGES[1:-1])


def pin(y, q, a): e = y - q; return np.maximum(a * e, (a - 1) * e)


def fit(d):
    """組ごとの u の 10・50・90%点（行が300未満の組は無し）"""
    w = (d.b90 - d.b10).clip(lower=1e-4); u = (d.fwd - d.b50) / w; g = grp(d.r20.values); out = {}
    for k in range(len(EDGES) - 1):
        if k == MID: continue
        x = u[g == k]
        if len(x) >= 300: out[k] = [float(x.quantile(q)) for q in QS]
    return out


def apply(b10, b50, b90, r20, U):
    g = grp(r20); w = np.maximum(b90 - b10, 1e-4); n = np.c_[b10, b50, b90].astype(float)
    for k, u in U.items():
        s = g == int(k); n[s] = b50[s, None] + np.array(u)[None, :] * w[s, None]
    return n


def bt():
    C = load_panel(m)["close"]; cal = C.index; R = {}; J = {}
    for s in ("ml", "ts"):
        R[s] = {}
        for h in HORIZONS:
            d = pd.read_parquet(O / f"band_bt_{s}_{h}.parquet"); d = d[np.isfinite(d[["b10", "b50", "b90", "r20"]].values).all(1)].reset_index(drop=True)
            allr = d.copy(); di = cal.get_indexer(d["date"]); out = np.full((len(d), 3), np.nan)
            # 学習には 2022年より前の行も要るので、元の検証結果（bt_<s>_<h>）から作った今の幅を使う
            src = pd.read_parquet(O / f"band_bt_{s}_{h}.parquet")
            for yr in range(2022, 2027):
                te = np.nonzero((d["date"] >= f"{yr}-01-01") & (d["date"] < f"{yr + 1}-01-01"))[0]
                if not len(te): continue
                st = cal.get_indexer([d["date"].iloc[te].min()])[0]; tr = d.iloc[np.nonzero(di + h < st)[0]]
                U = fit(tr); q = d.iloc[te]; out[te] = apply(q.b10.values, q.b50.values, q.b90.values, q.r20.values, U)
            d["c10"], d["c50"], d["c90"] = out[:, 0], out[:, 1], out[:, 2]; d = d.dropna(subset=["c10"])
            d["Lc"] = sum(pin(d.fwd, d[f"c{int(q*100)}"], q) for q in QS) / 3; d["Lb"] = sum(pin(d.fwd, d[f"b{int(q*100)}"], q) for q in QS) / 3
            ex = grp(d.r20.values) != MID; lag = max(1, int(np.ceil(h / (5 if s == "ml" else 20))))
            ga = d.groupby("date")[["Lc", "Lb"]].mean(); gx = d[ex].groupby("date")[["Lc", "Lb"]].mean()
            cov = lambda q, a: float(((q.fwd >= q[f"{a}10"]) & (q.fwd <= q[f"{a}90"])).mean())
            up = d[d.r20 > np.log(1.5)]
            R[s][h] = dict(all_d=float((ga.Lc - ga.Lb).mean()), all_t=float(tstat(ga.Lc - ga.Lb, lag)), ex_d=float((gx.Lc - gx.Lb).mean()), ex_t=float(tstat(gx.Lc - gx.Lb, lag)),
                           n_ex=int(ex.sum()), cov_ex=[cov(d[ex], "c"), cov(d[ex], "b")], cov_all=[cov(d, "c"), cov(d, "b")],
                           up50=[float(np.expm1(up.c90.median())), float(np.expm1(up.b90.median())), float(np.expm1(up.fwd.quantile(.9)))],
                           md50=[float(np.expm1(up.c50.median())), float(np.expm1(up.b50.median())), float(np.expm1(up.fwd.median()))])
            q = R[s][h]; print(f"### {m} {s} {h:2d}日 直した組（{q['n_ex']}件）損失の差 {q['ex_d']:+.4f}（t{q['ex_t']:.1f}）全体 {q['all_d']:+.5f}（t{q['all_t']:.1f}） 80%に入る割合 直した組 {q['cov_ex'][1]:.1%}→{q['cov_ex'][0]:.1%} 全体 {q['cov_all'][1]:.1%}→{q['cov_all'][0]:.1%} | +50%超 上の端 {q['up50'][1]:+.0%}→{q['up50'][0]:+.0%}（実際 {q['up50'][2]:+.0%}） 中央 {q['md50'][1]:+.0%}→{q['md50'][0]:+.0%}（実際 {q['md50'][2]:+.0%}）", flush=True)
        q = R[s]; better = sum(q[h]["ex_d"] < 0 and q[h]["ex_t"] <= -1.65 for h in HORIZONS); worse = any(q[h]["all_t"] >= 1 for h in HORIZONS)
        covok = all(.72 <= q[h]["cov_ex"][0] <= .88 for h in (20, 60))
        J[s] = dict(better=int(better), worse=bool(worse), cov=bool(covok), ok=bool(better >= 3 and not worse and covok)); print("判定 幅2", m, s, J[s], flush=True)
    json.dump(R, open(O / "band2_bt.json", "w"), ensure_ascii=False, indent=1); json.dump(J, open(O / "band2_judge.json", "w"), ensure_ascii=False, indent=1); json.dump(J, open(HERE / f"band2_judge_{m}.json", "w"), ensure_ascii=False)


def train():
    out = {}
    for s in ("ml", "ts"):
        for h in HORIZONS:
            d = pd.read_parquet(O / f"band_bt_{s}_{h}.parquet"); d = d[np.isfinite(d[["b10", "b50", "b90", "r20"]].values).all(1)]
            out[f"{s}_{h}"] = fit(d)
    json.dump(out, open(HERE / f"band2_{m}.json", "w"), ensure_ascii=False); print("学習 幅2", m, {k: list(v) for k, v in out.items()})


def latest():
    J = json.load(open(HERE / f"band2_judge_{m}.json")); U = json.load(open(HERE / f"band2_{m}.json"))
    P = load_panel(m); C = P["close"]; lc = np.log(C); r20 = (lc.iloc[-1] - lc.iloc[-21])
    for s, f in (("ml", "latest_ml.parquet"), ("ts", "latest_ts.parquet")):
        if not J.get(s, {}).get("ok"): continue
        L = pd.read_parquet(O / f); x = r20.reindex(L["code"]).values
        for h in HORIZONS:
            ok = np.isfinite(x) & np.isfinite(L[f"lo{h}"].values)
            n = apply(L[f"lo{h}"].values, L[f"md{h}"].values, L[f"hi{h}"].values, np.nan_to_num(x), U[f"{s}_{h}"])
            for j, c in enumerate(("lo", "md", "hi")): L[f"{c}{h}"] = np.where(ok, n[:, j], L[f"{c}{h}"].values)
        L.to_parquet(O / f); print("幅2を反映", m, s, flush=True)


{"bt": bt, "train": train, "latest": latest}[mode]()
