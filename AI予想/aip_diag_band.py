"""予想の幅（80%の範囲）が、急騰・急落した銘柄で合っているかの診断（2026-12-23）。 python aip_diag_band.py jp|us
直前20日の値動きで10組に分け、組ごとに「上の端（q90）を超えた割合」「下の端（q10）を割った割合」「中央の予想と実際の中央」を出す。"""
import sys, json
import numpy as np, pandas as pd
from aip_data import *

m = sys.argv[1]; O = out_dir(m); C = load_panel(m)["close"]; lc = np.log(C)
r20 = (lc - lc.shift(20)); v60 = lc.diff().clip(-.7, .7).rolling(60, min_periods=48).std()
meta = json.load(open(O / "models" / "meta.json")); out = {}
st = lambda s: s.stack().rename("x").reset_index().rename(columns={"level_0": "date", "level_1": "code"})
R20 = r20.stack().rename("r20"); V60 = v60.stack().rename("v60"); R20.index.names = V60.index.names = ["date", "code"]
for h in (5, 20, 60):
    res = {}
    t = pd.read_parquet(O / f"bt_ts_{h}.parquet").join(R20, on=["date", "code"]).dropna(subset=["r20", "fwd"])
    t["g"] = t.groupby("date")["r20"].transform(lambda s: pd.qcut(s.rank(method="first"), 10, labels=False))
    res["ts"] = t.groupby("g").apply(lambda q: pd.Series(dict(上抜け=(q.fwd > q.q90).mean(), 下抜け=(q.fwd < q.q10).mean(), 予想中央=q.q50.median(), 実際中央=q.fwd.median(), 上の端=q.q90.median(), 実際90=q.fwd.quantile(.9)))).round(3)
    k = meta["calib"][str(h)]; r = pd.read_parquet(O / f"bt_ml_{h}.parquet").join(R20, on=["date", "code"]).join(V60, on=["date", "code"]).dropna(subset=["r20", "fwd", "v60"])
    z = np.array(k["z"])[np.digitize(r["p_rel"], k["edges"])]; s = r["v60"].values * np.sqrt(h)
    r["lo"], r["md"], r["hi"] = z[:, 0] * s, z[:, 1] * s, z[:, 2] * s
    r["g"] = r.groupby("date")["r20"].transform(lambda s: pd.qcut(s.rank(method="first"), 10, labels=False))
    res["ml"] = r.groupby("g").apply(lambda q: pd.Series(dict(上抜け=(q.fwd > q.hi).mean(), 下抜け=(q.fwd < q.lo).mean(), 予想中央=q.md.median(), 実際中央=q.fwd.median(), 上の端=q.hi.median(), 実際90=q.fwd.quantile(.9)))).round(3)
    for k2, d in res.items():
        print(f"=== {m} {h}日 {k2}（組0＝直前20日で最も下げた、組9＝最も上げた）"); print(d.to_string())
    out[h] = {k2: d.to_dict() for k2, d in res.items()}
json.dump(out, open(O / "diag_band.json", "w"), ensure_ascii=False, indent=1)
