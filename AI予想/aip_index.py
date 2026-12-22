"""AI予想：指数。長い歴史（あるものは1970年〜）を使う。
  main venv : python aip_index.py ml            機械学習の検証（年ごとに学習し直す）→ data/ai_yosou/idx_ml.parquet と最新日の予想
  ts venv   : python aip_index.py ts            時系列AIの検証と最新日の予想 → idx_ts.parquet
対象は両サイト共通。東証版の指数は、東証の引け時点で分かる値だけを使う。"""
import sys
import numpy as np, pandas as pd
from aip_data import *

MK = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] in CFG else "jp"   # どちらのフォルダのデータで計算するか
JPI = CFG[MK]["idx"]; LATEST = "--latest" in sys.argv
IDX = [("nikkei225", "日経平均", "jp"), ("topix", "TOPIX", "jp"), ("dow", "NYダウ", "us"), ("sp500", "S&P500", "us"),
       ("nasdaq", "NASDAQ総合", "us"), ("nasdaq100", "NASDAQ100", "us"), ("sox", "SOX指数", "us"), ("russell2000", "ラッセル2000", "us")]
START = "2000-01-01"


def series():
    S = {}   # TOPIX は東証版のフォルダにだけある
    for k, _, _ in IDX:
        p = JPI / f"{k}.csv"
        if p.exists():
            s = read_index(p); S[k] = s[s.index >= "1975-01-01"]
    return S


def feats(k, S, mk):
    s = np.log(S[k]); r = s.diff(); F = pd.DataFrame(index=s.index)
    for n in (1, 5, 20, 60, 120, 250):
        F[f"r{n}"] = s.diff(n) / (r.rolling(250, min_periods=120).std() * np.sqrt(n))
    v = r.rolling(20).std(); F["volr"] = np.log(v / r.rolling(250, min_periods=120).std())
    F["ma200"] = (s - s.rolling(200).mean()) / (v * np.sqrt(200))
    F["hi"] = s - s.rolling(250, min_periods=120).max()
    sp = np.log(S["sp500"]).diff()
    for nm, x in (("sp1", sp / sp.rolling(250).std()), ("sp20", sp.rolling(20).sum() / (sp.rolling(250).std() * np.sqrt(20)))):
        if mk == "jp":
            x = x.copy(); x.index = x.index + pd.Timedelta(days=1)
        F[nm] = x.reindex(F.index, method="ffill", tolerance=pd.Timedelta(days=10))
    y = read_index(JPI / "us10y.csv").diff(20)
    if mk == "jp":
        y.index = y.index + pd.Timedelta(days=1)
    F["y20"] = y.reindex(F.index, method="ffill", tolerance=pd.Timedelta(days=10))
    F["vol60"] = r.rolling(60).std()
    return F


def run_ml():
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    from sklearn.pipeline import make_pipeline
    S = series(); parts = []
    for k, _, mk in IDX:
        if k not in S: continue
        F = feats(k, S, mk); s = np.log(S[k]); F["k"] = k; F["pos"] = np.arange(len(F))
        for h in HORIZONS:
            F[f"f{h}"] = s.shift(-h) - s
        parts.append(F[F["r250"].notna()])
    A = pd.concat(parts); A.index.name = "date"; A = A.reset_index()
    cols = [c for c in A.columns if c not in ("date", "k", "pos", "vol60") and not c.startswith("f")]
    A[cols] = A[cols].clip(-5, 5).fillna(0)
    out = []; last = []
    for h in HORIZONS:
        for y in ([2027] if LATEST else range(2000, 2028)):
            te = A["date"].dt.year == y
            latest = y == 2027   # 最後の回＝最新日の予想（全期間で学習）
            if latest:
                te = A.groupby("k")["date"].transform("max") == A["date"]
            cut = pd.Timestamp(f"{y}-01-01") - pd.Timedelta(days=int(h * 1.6) + 5)
            tr = (A["date"] < cut) & A[f"f{h}"].notna()
            if te.sum() == 0 or tr.sum() < 2000:
                continue
            m = make_pipeline(StandardScaler(), LogisticRegression(C=0.002, max_iter=500)).fit(A.loc[tr, cols], A.loc[tr, f"f{h}"] > 0)
            g = A.loc[tr].groupby("k")[f"f{h}"].agg(lambda x: (x > 0).mean())
            z = A.loc[tr, f"f{h}"] / (A.loc[tr, "vol60"] * np.sqrt(h)); q = z.quantile([.1, .5, .9]).values
            d = A.loc[te, ["date", "k", "vol60"]].copy(); d["h"] = h; d["p"] = m.predict_proba(A.loc[te, cols])[:, 1]
            d["base"] = d["k"].map(g).fillna(.52); d["fwd"] = A.loc[te, f"f{h}"]
            for nm, qq in zip(("lo", "md", "hi"), q):
                d[nm] = qq * d["vol60"] * np.sqrt(h)
            (last if latest else out).append(d)
    if out:
        pd.concat(out).to_parquet(out_dir(MK) / "idx_ml.parquet")
    pd.concat(last).to_parquet(out_dir(MK) / "idx_ml_latest.parquet")


def run_ts():
    from aip_ts_backtest import load_model, forecast, prob_up, windows
    pipe, _ = load_model(); S = series(); out = []; last = []
    for k, _, _ in IDX:
        if k not in S: continue
        s = np.log(S[k]); lc = s.values.astype("float32")[:, None]
        ii = [i for i in range(300, len(s)) if s.index[i] >= pd.Timestamp(START)][::5] if not LATEST else []
        W = np.concatenate([windows(lc, i, [0]) for i in ii + [len(s) - 1]])
        Q = forecast(pipe, W)
        for j, h in enumerate(HORIZONS):
            q = Q[:, j]; ix = ii + [len(s) - 1]
            f = [s.iloc[i + h] - s.iloc[i] if i + h < len(s) else np.nan for i in ix]
            d = pd.DataFrame(dict(date=s.index[ix], k=k, h=h, p=prob_up(q), lo=q[:, 1], md=q[:, 5], hi=q[:, 9], fwd=f))
            out.append(d.iloc[:-1]); last.append(d.iloc[-1:])
        print(k, len(ii), flush=True)
    if not LATEST:
        pd.concat(out).to_parquet(out_dir(MK) / "idx_ts.parquet")
    pd.concat(last).to_parquet(out_dir(MK) / "idx_ts_latest.parquet")


def report():
    from aip_eval import auc
    a = pd.read_parquet(out_dir("jp") / "idx_ml.parquet"); f = out_dir("jp") / "idx_ts.parquet"
    b = pd.read_parquet(f).merge(a[["date", "k", "h", "p", "base"]].rename(columns={"p": "pm"}), on=["date", "k", "h"]) if f.exists() else None
    for nm, x, c in [("ML全日", a, "p")] + ([("ML同日", b, "pm"), ("TS同日", b, "p")] if b is not None else []):
        x = x[x["fwd"].notna()]
        for h in HORIZONS:
            g = x[x.h == h]; up = (g.fwd > 0).astype(int)
            br = lambda p, m: ((p[m] - up[m]) ** 2).mean()
            al = np.ones(len(g), bool); L = (g.date >= "2013").values
            cov = ((g.fwd >= g.lo) & (g.fwd <= g.hi)).mean()
            print(f"{nm} h={h:2d} n={len(g)} AUC {auc(g[c].values, up.values):.3f} 的中 {((g[c]>.5)==(up==1)).mean()*100:.1f}% 常に上昇 {up.mean()*100:.1f}% "
                  f"Brier改善(対 過去の上昇率) {100*(1-br(g[c],al)/br(g['base'],al)):+.2f}% / 2013〜 {100*(1-br(g[c],L)/br(g['base'],L)):+.2f}% 幅80%の実際 {cov*100:.0f}%")


if __name__ == "__main__":
    {"ml": run_ml, "ts": run_ts, "report": report}[sys.argv[1]]()
