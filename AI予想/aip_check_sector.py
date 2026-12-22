"""毎月の点検の合図の再検証（PREREG_業種の偏り.md）。 python aip_check_sector.py us ／ python aip_check_sector.py jp_short"""
import sys, json
import numpy as np, pandas as pd
from aip_data import *
from aip_eval import tstat
from aip_extra import sectors

STEP = 5; arg = sys.argv[1]


def us():
    O = out_dir("us"); R = {}; secs = None
    for h in HORIZONS:
        r = pd.read_parquet(O / f"bt_ml_{h}.parquet"); r = r[r["date"] >= "2021-01-01"].copy()
        if secs is None:
            u = r["code"].unique(); secs = dict(zip(u, sectors("us", u)))
        r["ind"] = r["code"].map(secs).replace("", np.nan); r = r[r["ind"].notna()]
        r["n"] = r.groupby(["date", "ind"])["code"].transform("size"); r = r[r["n"] >= 5]
        r["frel"] = r["fwd"] - r.groupby(["date", "ind"])["fwd"].transform("median")
        r["neu"] = r.groupby(["date", "ind"])["p_rel"].rank(pct=True)
        rows = []
        for d, q in r.groupby("date"):
            fr = q["fwd"].rank(); md = q["fwd"].median()
            t0 = q["p_rel"].rank(pct=True) > .9; t1 = q["neu"].rank(pct=True, method="first") > .9
            rows.append((d, q["p_rel"].rank().corr(q["frel"].rank()), float((q.loc[t0, "frel"] > 0).mean()),
                         q["p_rel"].rank().corr(fr), q["neu"].rank().corr(fr), float((q.loc[t0, "fwd"] > md).mean()), float((q.loc[t1, "fwd"] > md).mean()),
                         float((q.loc[t0, "ind"] == "Banks - Regional").mean()), float((q.loc[t1, "ind"] == "Banks - Regional").mean())))
        x = pd.DataFrame(rows, columns=["d", "ic_rel", "beat_ind", "ic0", "ic1", "b0", "b1", "bank0", "bank1"]).set_index("d"); lag = max(1, int(np.ceil(h / STEP)))
        di, db = x["ic1"] - x["ic0"], x["b1"] - x["b0"]
        R[h] = dict(days=len(x), ic_rel=float(x.ic_rel.mean()), t_rel=float(tstat(x.ic_rel, lag)), beat_ind=float(x.beat_ind.mean()),
                    ic0=float(x.ic0.mean()), ic1=float(x.ic1.mean()), b0=float(x.b0.mean()), b1=float(x.b1.mean()), d_ic=float(di.mean()), t_ic=float(tstat(di, lag)),
                    d_beat=float(db.mean()), t_beat=float(tstat(db, lag)), bank0=float(x.bank0.mean()), bank1=float(x.bank1.mean()),
                    bank_yr={str(k): round(float(v), 3) for k, v in x.bank0.groupby(x.index.year).mean().items()})
        q = R[h]; print(f"### {h:2d}日 業種内 IC {q['ic_rel']:+.4f}(t{q['t_rel']:.1f}) 上位1割が業種の真ん中超え {q['beat_ind']:.1%} | 業種内の順位版 IC {q['ic0']:+.4f}→{q['ic1']:+.4f}(差t{q['t_ic']:.1f}) 勝率 {q['b0']:.1%}→{q['b1']:.1%}(差t{q['t_beat']:.1f}) 地銀の割合 {q['bank0']:.0%}→{q['bank1']:.0%} 年ごと{q['bank_yr']}", flush=True)
    J = {"診断": all(R[h]["ic_rel"] > 0 and R[h]["t_rel"] >= 1.65 and R[h]["beat_ind"] > .5 for h in (20, 60))}
    for bk, hs in (("short", (1, 5)), ("long", (20, 60))):
        q = [R[h] for h in hs]; d = np.mean([x["d_ic"] for x in q]); w = np.mean([x["d_beat"] for x in q]); ts = [x["t_ic"] for x in q]
        J[bk] = dict(ic=round(float(d), 4), t=[round(t, 1) for t in ts], beat=round(float(w), 4), ok=bool(d > 0 and max(ts) >= 1.65 and min(ts) > -1 and w >= 0))
    print("判定", J); json.dump(dict(r=R, judge=J), open(O / "check_sector.json", "w"), ensure_ascii=False, indent=1)


def jp_short():
    from aip_extra import jp_short as js
    C = load_panel("jp")["close"]; cal = C.index; q = js(cal); last = q.sort_values("eff").groupby("code").last()
    last = last[last["ls"] > 0]
    L = pd.read_parquet(out_dir("jp") / "latest_ml.parquet").set_index("code")
    P = load_panel("jp"); P = {k: v.iloc[-420:] for k, v in P.items()}; X, _ = stock_features("jp", P)
    F = pd.DataFrame({"大口空売りの割合": last["ls"], "報告者の数": last["ls_n"], "値動きの荒さ（60日）": X["vol60"].iloc[-1], "売買代金（20日）": X["turn20"].iloc[-1],
                      "1か月の値動き": X["r20"].iloc[-1], "予想 翌営業日": L["rel1"], "予想 1か月先": L["rel20"]}).dropna(subset=["大口空売りの割合"])
    c = F.corr(method="spearman")["大口空売りの割合"].round(2); print("報告のある銘柄", len(F)); print(c)
    json.dump(dict(n=len(F), corr=c.to_dict()), open(out_dir("jp") / "check_short.json", "w"), ensure_ascii=False, indent=1)


{"us": us, "jp_short": jp_short}[arg]()
