"""1か月・3か月先の値幅だけを材料つき時系列AI（Chronos-3 synth base＋共変量）に替える案の検証（PREREG_予想の幅3.md）。
  python aip_band3.py <mini と base_cov の結果のフォルダ> <書き出す JSON の名前>
比べる相手はサイトの今の幅：東証＝mini＋急騰・急落の直し（aip_band2.py、各年の前に終わった実績だけで作り直す。2022年〜）、米国＝mini のまま（2020年〜）。
案 raw＝下の端・真ん中・上の端とも base_cov の値。案 ctr＝真ん中は今のまま、真ん中から端までの長さだけ base_cov。"""
import sys, json
import numpy as np, pandas as pd
DIR, OUTN = sys.argv[1], sys.argv[2]
sys.argv = ["x", "jp", "none"]; exec(open("aip_band2.py", encoding="utf-8").read().rsplit("\n\n\n", 1)[0])
L3 = lambda d, p: sum(pin(d.fwd, d[f"{p}{int(a*100)}"], a) for a in QS) / 3
RES = {}
for m in ("jp", "us"):
    C = load_panel(m)["close"]; cal = C.index; lc = np.log(C); R20 = (lc - lc.shift(20)).stack().rename("r20"); R20.index.names = ["date", "code"]; O = out_dir(m); RES[m] = {}
    for h in (20, 60):
        k = pd.read_parquet(f"{DIR}/bt_ts_mini_{m}_{h}.parquet").rename(columns=dict(q10="b10", q50="b50", q90="b90")).join(R20, on=["date", "code"]).dropna(subset=["r20"])
        if m == "jp":
            full = pd.read_parquet(O / f"band_bt_ts_{h}.parquet"); full = full[np.isfinite(full[["b10", "b50", "b90", "r20"]].values).all(1)]; di = cal.get_indexer(full["date"]); out = []
            for yr in range(2022, 2027):
                q = k[(k.date >= f"{yr}-01-01") & (k.date < f"{yr+1}-01-01")].copy()
                st = cal.get_indexer([q.date.min()])[0]; U = fit(full.iloc[np.nonzero(di + h < st)[0]])
                q[["c10", "c50", "c90"]] = apply(q.b10.values, q.b50.values, q.b90.values, q.r20.values, U); out.append(q)
            k = pd.concat(out)
        else: k[["c10", "c50", "c90"]] = k[["b10", "b50", "b90"]]
        x = k.merge(pd.read_parquet(f"{DIR}/bt_ts_base_cov_{m}_{h}.parquet")[["date", "code", "q10", "q50", "q90"]], on=["date", "code"])
        x["raw10"], x["raw50"], x["raw90"] = x.q10, x.q50, x.q90
        x["ctr50"] = x.c50; x["ctr10"] = x.c50 - (x.q50 - x.q10); x["ctr90"] = x.c50 + (x.q90 - x.q50)
        lag = max(1, int(np.ceil(h / 20))); up = x.r20 > np.log(1.5); ex = grp(x.r20.values) != MID; cov = lambda d, p: float(((d.fwd >= d[f"{p}10"]) & (d.fwd <= d[f"{p}90"])).mean()); RES[m][h] = {}
        for p in ("raw", "ctr"):
            x["d"] = L3(x, p) - L3(x, "c"); g = x.groupby("date").d.mean(); e = x[ex].groupby("date").d.mean(); yr = g.groupby(g.index.year).mean()
            RES[m][h][p] = r = dict(rows=len(x), days=len(g), d=float(g.mean() / L3(x, "c").mean()), t=float(tstat(g, lag)), t_ex=float(tstat(e, lag)), n_up=int(up.sum()), years_better=f"{int((yr<0).sum())}/{len(yr)}",
                cov=[cov(x, "c"), cov(x, p)], cov_up=[cov(x[up], "c"), cov(x[up], p)], out_lo=[float((x.fwd < x["c10"]).mean()), float((x.fwd < x[f"{p}10"]).mean())], out_hi=[float((x.fwd > x["c90"]).mean()), float((x.fwd > x[f"{p}90"]).mean())],
                up=[float(np.expm1(x.c90[up].median())), float(np.expm1(x[f"{p}90"][up].median())), float(np.expm1(x.fwd[up].quantile(.9)))], sign=float((np.sign(x[f"{p}50"]) != np.sign(x.c50)).mean()))
            print(m, h, p, {a: ([round(z, 3) for z in b] if isinstance(b, list) else round(b, 4) if isinstance(b, float) else b) for a, b in r.items()}, flush=True)
json.dump(RES, open(out_dir("jp") / OUTN, "w"), ensure_ascii=False, indent=1)
