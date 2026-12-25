"""時系列AIのモデルの比較（PREREG_時系列AI_small.md）。 python aip_ts_compare.py <結果のフォルダ> [基準 比べる]
ts_bt.yml の artifact（bt_ts_<tag>_p<i>_<h>.parquet）を集めて、同じ日付・同じ銘柄で比べる。→ data/ai_yosou/ts_compare.json"""
import sys, json, glob, re
import numpy as np, pandas as pd
from aip_data import *
from aip_eval import tstat

D = sys.argv[1]; A, B = (sys.argv[2:4] if len(sys.argv) > 3 else ("mini", "small")); QS = (.1, .5, .9)
pin = lambda y, q, a: np.maximum(a * (y - q), (a - 1) * (y - q))
OUT = {}
for m in [x for x in ("jp", "us") if glob.glob(f"{D}/ts_{x}_*/")]:
    C = pd.read_parquet(f"/tmp/tspanel/close_{m}.parquet"); lc = np.log(C); r20 = (lc - lc.shift(20)).stack().rename("r20"); r20.index.names = ["date", "code"]
    R = {}
    for h in HORIZONS:
        get = lambda t: pd.concat([pd.read_parquet(f) for f in glob.glob(f"{D}/**/bt_ts_{t}_p*_{h}.parquet", recursive=True)
                                   if re.search(rf"/ts_{m}_\d+/", f)]).set_index(["date", "code"])
        a, b = get(A), get(B); x = a.join(b, lsuffix="_a", rsuffix="_b", how="inner").join(r20, how="left").reset_index()
        x["fwd"] = x["fwd_a"]; rows = []
        for d, q in x.groupby("date"):
            fr = q.fwd.rank(); md = q.fwd.median(); o = [d]
            for s in ("a", "b"):
                top = q[f"p_ts_{s}"].rank(pct=True) > .9
                o += [q[f"p_ts_{s}"].rank().corr(fr), float((q.fwd[top] > md).mean()), float(((q[f"p_ts_{s}"] > .5) == (q.fwd > 0)).mean()),
                      float(np.mean([pin(q.fwd, q[f"q{int(k*100)}_{s}"], k).mean() for k in QS]))]
            rows.append(o)
        g = pd.DataFrame(rows, columns=["d", "ic_a", "bt_a", "hit_a", "L_a", "ic_b", "bt_b", "hit_b", "L_b"]).set_index("d"); lag = max(1, int(np.ceil(h / 20)))
        cov = lambda q, s: float(((q.fwd >= q[f"q10_{s}"]) & (q.fwd <= q[f"q90_{s}"])).mean()); up = x[x.r20 > np.log(1.5)]
        R[h] = dict(days=len(g), rows=len(x), ic=[float(g.ic_a.mean()), float(g.ic_b.mean())], t_ic=float(tstat(g.ic_b - g.ic_a, lag)), beat=[float(g.bt_a.mean()), float(g.bt_b.mean())],
                    hit=[float(g.hit_a.mean()), float(g.hit_b.mean())], loss=[float(g.L_a.mean()), float(g.L_b.mean())], t_loss=float(tstat(g.L_b - g.L_a, lag)),
                    cov=[cov(x, "a"), cov(x, "b")], cov50=[cov(up, "a"), cov(up, "b")], up50=[float(np.expm1(up.q90_a.median())), float(np.expm1(up.q90_b.median())), float(np.expm1(up.fwd.quantile(.9)))])
        q = R[h]; print(f"### {m} {h:2d}日 {A}→{B} IC {q['ic'][0]:+.4f}→{q['ic'][1]:+.4f}（差t{q['t_ic']:.1f}） 上位1割 {q['beat'][0]:.1%}→{q['beat'][1]:.1%} 的中 {q['hit'][0]:.1%}→{q['hit'][1]:.1%} | 損失 {q['loss'][0]:.4f}→{q['loss'][1]:.4f}（t{q['t_loss']:.1f}） 80%に入る {q['cov'][0]:.1%}→{q['cov'][1]:.1%} +50%超 {q['cov50'][0]:.1%}→{q['cov50'][1]:.1%} 上の端 {q['up50'][0]:+.0%}→{q['up50'][1]:+.0%}（実際 {q['up50'][2]:+.0%}）（{q['days']}日・{q['rows']}行）", flush=True)
    J = {}
    for bk, hs in (("short", (1, 5)), ("long", (20, 60))):
        q = [R[h] for h in hs]; d = np.mean([x["ic"][1] - x["ic"][0] for x in q]); w = np.mean([x["beat"][1] - x["beat"][0] for x in q]); ts = [x["t_ic"] for x in q]
        J[bk] = dict(ic=round(float(d), 4), t=[round(t, 1) for t in ts], beat=round(float(w), 4), ok=bool(d > 0 and max(ts) >= 1.65 and min(ts) > -1 and w >= 0))
    better = sum(R[h]["loss"][1] < R[h]["loss"][0] and R[h]["t_loss"] <= -1.65 for h in HORIZONS); worse = any(R[h]["t_loss"] >= 1 for h in HORIZONS)
    covok = .75 <= np.mean([R[h]["cov"][1] for h in HORIZONS]) <= .85
    J["band"] = dict(better=int(better), worse=bool(worse), cov=bool(covok), ok=bool(better >= 3 and not worse and covok))
    print("判定", m, J, flush=True); OUT[m] = dict(r=R, judge=J)
json.dump(OUT, open(out_dir("jp") / __import__("os").environ.get("AIP_COMPARE_OUT", "ts_compare.json"), "w"), ensure_ascii=False, indent=1)
