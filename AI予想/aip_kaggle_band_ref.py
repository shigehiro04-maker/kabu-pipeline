"""参考：本番の東証 時系列AI（mini＋急騰・急落の幅の直し）と、Kaggle の base・base_cov・large・large_cov の幅を同じ行で比べる（判定には使わない）。
直し方は各年の前に終わった実績だけで作る（aip_band2.py と同じ）。"""
import sys; sys.argv = ["x", "jp", "none"]
src = open("aip_band2.py", encoding="utf-8").read().rsplit("\n\n\n", 1)[0]; exec(src)
D = "../data/ai_yosou/kaggle_%s/out/bt_ts_%s_jp_%d.parquet"; cal = load_panel("jp")["close"].index
for h in HORIZONS:
    full = pd.read_parquet(O / f"band_bt_ts_{h}.parquet"); full = full[np.isfinite(full[["b10","b50","b90","r20"]].values).all(1)]; di = cal.get_indexer(full["date"])
    k = pd.read_parquet(D % ("A", "mini", h)).rename(columns=dict(q10="b10", q50="b50", q90="b90")).merge(full[["date","code","r20"]], on=["date","code"])
    out = []
    for yr in range(2022, 2027):
        q = k[(k.date >= f"{yr}-01-01") & (k.date < f"{yr+1}-01-01")].copy()
        if not len(q): continue
        st = cal.get_indexer([q.date.min()])[0]; U = fit(full.iloc[np.nonzero(di + h < st)[0]])
        q[["c10","c50","c90"]] = apply(q.b10.values, q.b50.values, q.b90.values, q.r20.values, U); out.append(q)
    k = pd.concat(out); L = lambda d, p: sum(pin(d.fwd, d[f"{p}{int(a*100)}"], a) for a in QS) / 3
    for s, t in (("A","base"),("A","base_cov"),("B","large"),("B","large_cov")):
        x = k.merge(pd.read_parquet(D % (s, t, h))[["date","code","q10","q50","q90"]], on=["date","code"]); x["d"] = L(x, "q") - L(x, "c"); g = x.groupby("date").d.mean(); up = x[x.r20 > np.log(1.5)]; ex = x[grp(x.r20.values) != MID].groupby("date").d.mean(); lag = max(1, int(np.ceil(h/20)))
        print(f"{h:2d}日 本番(mini+直し)→{t:9s} 損失差 {g.mean()/L(x,'c').mean():+.2%}（t{tstat(g,lag):.1f}） 急騰急落だけ t{tstat(ex,lag):.1f} | +50%超 {len(up)}件 上の端 {np.expm1(up.c90.median()):+.0%}→{np.expm1(up.q90.median()):+.0%}（実際{np.expm1(up.fwd.quantile(.9)):+.0%}） n={len(x)}", flush=True)
