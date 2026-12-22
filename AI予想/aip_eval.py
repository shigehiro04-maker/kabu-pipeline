"""検証結果の集計（確認用）。 python aip_eval.py jp|us"""
import sys
import numpy as np, pandas as pd
from aip_data import *


def auc(p, y):
    r = pd.Series(p).rank().values; n1 = y.sum(); n0 = len(y) - n1
    return (r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0) if n1 and n0 else np.nan


def daily(r, col):
    """日ごと：順位相関、上位1割−下位1割の騰落率"""
    o = []
    for d, g in r.groupby("date"):
        if len(g) < 100: continue
        k = g[col].rank(pct=True)
        o.append((d, g[col].rank().corr(g["fwd"].rank()), g.loc[k > .9, "fwd"].mean() - g.loc[k <= .1, "fwd"].mean(),
                  g.loc[k > .9, "fwd"].mean() - g["fwd"].mean(), auc(g[col].values, (g["fwd"] > g["fwd"].median()).values.astype(int))))
    return pd.DataFrame(o, columns=["date", "ic", "ls", "top", "auc"]).set_index("date")


def tstat(x, lag):
    """重なりを考えた t（Newey-West）"""
    x = np.asarray(x.dropna()); n = len(x); e = x - x.mean(); s = (e @ e) / n
    for l in range(1, lag + 1):
        if l < n: s += 2 * (1 - l / (lag + 1)) * (e[l:] @ e[:-l]) / n
    return x.mean() / np.sqrt(max(s, 1e-12) / n)


if __name__ == "__main__":
    m = sys.argv[1]
    for h in HORIZONS:
        r = pd.read_parquet(out_dir(m) / f"bt_ml_{h}.parquet"); r["up"] = (r["fwd"] > 0).astype(int)
        sets = [("ml", r, ["p_rel", "p_abs"], max(1, int(np.ceil(h / 5))))]
        f = out_dir(m) / f"bt_ts_{h}.parquet"
        if f.exists():
            t = pd.read_parquet(f); t["up"] = (t["fwd"] > 0).astype(int)
            j = t.merge(r[["date", "code", "p_rel", "p_abs"]], on=["date", "code"])
            sets.append(("同じ日付", j, ["p_ts", "p_rel", "p_abs"], max(1, int(np.ceil(h / 20)))))
        for nm, x, cols, lag in sets:
            for c in cols:
                D = daily(x, c); hit = ((x[c] > .5) == (x["up"] == 1)).mean(); hb = max(x["up"].mean(), 1 - x["up"].mean())
                brier = ((x[c] - x["up"]) ** 2).mean(); b0 = ((x["up"].mean() - x["up"]) ** 2).mean()
                late = D[D.index >= "2024"]
                print(f"{m} h={h:2d} {nm} {c}: 日数{len(D)} IC {D.ic.mean():+.4f}(t{tstat(D.ic,lag):.1f}) 24年以降 {late.ic.mean():+.4f}(t{tstat(late.ic,lag):.1f}) AUC {D.auc.mean():.3f} "
                      f"上下差 {D.ls.mean()*100:+.2f}%(t{tstat(D.ls,lag):.1f}) 上位超過 {D.top.mean()*100:+.2f}%(t{tstat(D.top,lag):.1f}) 的中 {hit*100:.1f}% 上昇率 {x['up'].mean()*100:.1f}% Brier改善 {(1-brier/b0)*100:+.2f}%")
