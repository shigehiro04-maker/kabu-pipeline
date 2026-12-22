"""AI予想：検証の集計（画面の「的中率」に出す数字）。 python aip_summary.py jp|us → data/ai_yosou/bt_summary.json
・2つの方法を同じ日・同じ銘柄（時系列AIの検証日＝約4週おき）で比べる
・確率の直し方（20組の実績をつなぐ）は、その年より前の検証結果だけで決める。だから成績は2021年〜"""
import sys, json
import numpy as np, pandas as pd
from aip_data import *
from aip_eval import auc, tstat
from aip_predict import fit_iso

f4 = lambda x: None if x is None or not np.isfinite(x) else round(float(x), 4)


def wf_calib(r, col):
    """年ごとに、前の年までの結果で確率を直す"""
    y = r["date"].dt.year.values; x = r[col].values.astype(float); up = (r["fwd"] > 0).values.astype(float)
    p = np.full(len(r), np.nan); base = np.full(len(r), np.nan)
    for yy in np.unique(y)[1:]:
        tr = y < yy; te = y == yy; p[te] = np.interp(x[te], *fit_iso(x[tr], up[tr])); base[te] = up[tr].mean()
    return p, base


def score(r, p, raw):
    """r: date, fwd。p: 直した上昇確率、raw: 並べる順の元"""
    g = r.assign(p=p, raw=raw); g = g[g["p"].notna()]
    up = (g["fwd"] > 0); ret = np.expm1(g["fwd"].clip(-3, 1.5))
    med = g.groupby("date")["fwd"].transform("median"); beat = g["fwd"] > med
    rk = g.groupby("date")["raw"].rank(pct=True); dec = np.minimum((rk * 10).astype(int), 9)
    mk = ret.groupby(g["date"]).transform("mean"); ex = ret - mk
    D = []
    for d, q in g.groupby("date"):
        if len(q) >= 100:
            t = rk.loc[q.index] > .9
            D.append((d, q["raw"].rank().corr(q["fwd"].rank()), beat.loc[q.index][t].mean(), ex.loc[q.index][t].mean()))
    D = pd.DataFrame(D, columns=["d", "ic", "bt", "ex"]).set_index("d")
    b = pd.cut(g["p"], np.r_[0, np.arange(.30, .71, .04), 1], labels=False)
    cal = [[f4(g["p"][b == k].mean()), f4(up[b == k].mean()), int((b == k).sum())] for k in sorted(b.dropna().unique()) if (b == k).sum() >= 500]
    return g, D, dict(n=int(len(g)), days=int(g["date"].nunique()), hit=f4(((g["p"] > .5) == up).mean()), up=f4(up.mean()),
                      cal=cal, dec_beat=[f4(beat[dec == k].mean()) for k in range(10)], dec_ex=[f4(ex[dec == k].mean()) for k in range(10)],
                      dec_up=[f4(up[dec == k].mean()) for k in range(10)], ic=f4(D.ic.mean()), top_beat=f4(D.bt.mean()), top_ex=f4(D.ex.mean()),
                      yr=[[int(y), f4(v.bt.mean()), f4(v.ic.mean())] for y, v in D.groupby(D.index.year)])


def main(m):
    R = {"m": m, "h": {}}
    for h in HORIZONS:
        a = pd.read_parquet(out_dir(m) / f"bt_ml_{h}.parquet"); t = pd.read_parquet(out_dir(m) / f"bt_ts_{h}.parquet")
        a = a.reset_index(drop=True); t = t.reset_index(drop=True)
        pa, ba = wf_calib(a, "p_rel"); a["pc"] = pa; a["base"] = ba
        pt, bt = wf_calib(t, "p_ts"); t["pc"] = pt
        j = t.merge(a[["date", "code", "p_rel", "pc", "base"]].rename(columns={"pc": "pm"}), on=["date", "code"]).reset_index(drop=True)
        j = j[j["pm"].notna() & j["pc"].notna()].reset_index(drop=True)
        lag = max(1, int(np.ceil(h / 20))); o = {}
        up = (j["fwd"] > 0).astype(float); br = lambda p: ((p - up) ** 2).mean()
        both = (j["p_rel"].groupby(j["date"]).rank(pct=True) + j["p_ts"].groupby(j["date"]).rank(pct=True)) / 2
        for nm, p, raw in (("ml", j["pm"], j["p_rel"]), ("ts", j["pc"], j["p_ts"]), ("both", (j["pm"] + j["pc"]) / 2, both)):
            _, D, s = score(j, p, raw); s["t_ic"] = f4(tstat(D.ic, lag)); s["t_ex"] = f4(tstat(D.ex, lag)); s["brier"] = f4(1 - br(p) / br(j["base"])); o[nm] = s
        o["ts"]["brier_raw"] = f4(1 - br(j["p_ts"]) / br(j["base"])); o["ts"]["cover"] = f4(((j.fwd >= j.q10) & (j.fwd <= j.q90)).mean())
        # 機械学習だけは日付が多い検証も（5営業日おき）
        _, D, s = score(a, a["pc"], a["p_rel"]); s["t_ic"] = f4(tstat(D.ic, max(1, int(np.ceil(h / 5))))); o["ml_all"] = s
        o["ts_calib"] = fit_iso(t["p_ts"].values.astype(float), (t["fwd"] > 0).values.astype(float))
        o["corr"] = f4(j.groupby("date").apply(lambda g: g["p_rel"].rank().corr(g["p_ts"].rank())).mean())
        o["from"], o["to"] = str(j["date"].min().date()), str(j["date"].max().date())
        R["h"][h] = o
        for nm in ("ml", "ts", "both", "ml_all"):
            s = o[nm]; print(m, h, nm, "n", s["n"], "日", s["days"], "IC", s["ic"], "t", s["t_ic"], "上位1割の勝率", s["top_beat"], "超過", s["top_ex"], "的中", s["hit"], "上昇率", s["up"], "Brier", s.get("brier"))
        print("   TS 幅80%", o["ts"]["cover"], "生Brier", o["ts"]["brier_raw"], "相関", o["corr"])
    json.dump(R, open(out_dir(m) / "bt_summary.json", "w"), ensure_ascii=False)


def main_idx():
    """指数：同じ日で比べる。確率は両方とも過去の結果で直さず、そのまま"""
    d = out_dir("jp"); a = pd.read_parquet(d / "idx_ml.parquet").rename(columns={"p": "pm", "lo": "ml", "hi": "mh"})[["date", "k", "h", "pm", "base", "ml", "mh"]]
    b = pd.read_parquet(d / "idx_ts.parquet").merge(a, on=["date", "k", "h"]); b = b[b["fwd"].notna()]; R = {}
    for k in ["all"] + list(b["k"].unique()):
        for h in HORIZONS:
            g = b[(b.h == h) & ((b.k == k) | (k == "all"))]; up = (g.fwd > 0).astype(float); br = lambda p: ((p - up) ** 2).mean()
            R.setdefault(k, {})[h] = dict(n=int(len(g)), up=f4(up.mean()), hit_ml=f4(((g.pm > .5) == (up == 1)).mean()), hit_ts=f4(((g.p > .5) == (up == 1)).mean()),
                                          bs_ml=f4(1 - br(g.pm) / br(g.base)), bs_ts=f4(1 - br(g.p) / br(g.base)), auc_ml=f4(auc(g.pm.values, up.values.astype(int))), auc_ts=f4(auc(g.p.values, up.values.astype(int))),
                                          cov_ml=f4(((g.fwd >= g.ml) & (g.fwd <= g.mh)).mean()), cov_ts=f4(((g.fwd >= g.lo) & (g.fwd <= g.hi)).mean()), frm=str(g.date.min().date()))
            if k == "all": print("指数", h, R[k][h])
    for k in ("jp", "us"):
        json.dump(R, open(out_dir(k) / "idx_summary.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main_idx() if sys.argv[1] == "idx" else main(sys.argv[1])
