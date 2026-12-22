"""AI予想：まだ記録が短い材料の「いまの時点での試し」。  python aip_trial.py jp|us
材料の値の大きい順に並べたとき、その後の値動きの順とどれくらい合うか（順位相関 IC）を日ごとに計算する。
日数が増えるほど正確になるので、毎日の更新で計算し直して画面の数字も更新する。→ data/ai_yosou/trial.json
eff（知ることができた日）は aip_extra.py と同じ考え方で遅めに取る。値動きは eff の日の終値から。"""
import sys, json, glob
import numpy as np, pandas as pd
from aip_data import *
from aip_extra import bday, jp_margin, jp_short
from aip_eval import tstat

m = sys.argv[1]; B = CFG[m]["base"]
P = load_panel(m); C, V = P["close"], P["volume"]; cal = C.index
liq = ((C * V).rolling(20, min_periods=10).mean() >= CFG[m]["min_turn"]) & (C >= CFG[m]["min_price"]); lc = np.log(C)
OUT = []


def daily_ic(name, src, W, sign, note=""):
    """W: 日付の位置 → {銘柄: 値}（Series）"""
    r = dict(name=name, src=src, sign=sign, note=note, h={})
    for h in HORIZONS:
        x = []
        for i, s in sorted(W.items()):
            if i + h >= len(cal): continue
            s = s[s.index.isin(C.columns)].dropna(); s = s[liq.iloc[i][s.index].values]; f = (lc.iloc[i + h] - lc.iloc[i])[s.index]; ok = f.notna(); s, f = s[ok], f[ok]
            if len(s) < 40 or s.nunique() < 5: continue
            k = s.rank(pct=True) * sign; top = k > k.quantile(.8)
            x.append((i, k.corr(f.rank()), float((f[top] > f.median()).mean()), len(s)))
        if x:
            d = pd.DataFrame(x, columns=["i", "ic", "bt", "n"]); gap = np.median(np.diff(d["i"])) if len(d) > 1 else 1
            ind = (d["i"].max() - d["i"].min()) / h + 1   # 重ならない期間がいくつ分あるか
            r["h"][h] = dict(days=len(d), ind=round(float(min(len(d), ind)), 1), ic=round(float(d.ic.mean()), 4), beat=round(float(d.bt.mean()), 4), n=int(d.n.mean()),
                             t=round(float(tstat(d.ic, int(np.ceil(h / max(gap, 1))))), 1) if len(d) >= 8 else None)
    OUT.append(r); print(name, r["h"])


def event_ic(name, src, E, note=""):
    """出来事ごと（決算文章の論調）：同じ月の中での順位と、その後の値動き（市場の真ん中との差）"""
    r = dict(name=name, src=src, sign=1, note=note, h={}); mk = lc.where(liq); pos = {c: i for i, c in enumerate(C.columns)}; a = lc.values
    E = E[E["code"].isin(pos)]
    for h in HORIZONS:
        x = []
        for c, i, v in zip(E["code"], E["eff"], E["v"]):
            if 0 <= i and i + h < len(cal): x.append((i, v, a[i + h, pos[c]] - a[i, pos[c]], cal[i].to_period("M")))
        d = pd.DataFrame(x, columns=["i", "v", "f", "mon"]).dropna()
        if len(d) < 100: continue
        md = {i: np.nanmedian((mk.iloc[i + h] - mk.iloc[i]).values) for i in d["i"].unique()}; d["f"] -= d["i"].map(md)
        g = [(q["v"].rank().corr(q["f"].rank()), len(q)) for _, q in d.groupby("mon") if len(q) >= 20]; w = np.array([n for _, n in g]); ic = np.array([z for z, _ in g])
        top = d[d["v"] > d.groupby("mon")["v"].transform(lambda z: z.quantile(.8))]
        n = len(d); v = float((ic * w).sum() / w.sum()); r["h"][h] = dict(days=len(g), ind=len(g), ic=round(v, 4), beat=round(float((top["f"] > 0).mean()), 4), n=n, t=round(v * np.sqrt(w.sum()), 1))
    OUT.append(r); print(name, r["h"])


# アナリスト予想（毎日の控え）
S = {}
for p in sorted((B / "fundamentals/analyst_history").glob("*.csv.gz")):
    d = pd.read_csv(p, dtype={"コード": str}, keep_default_na=False, na_values=[""], encoding="utf-8-sig").set_index("コード"); d = d[~d.index.duplicated()]
    d = d[pd.to_numeric(d["アナリスト人数"], errors="coerce") >= 3]; i = bday(pd.Timestamp(p.name[:10]) + pd.Timedelta(days=1), cal, 0)
    if i < len(cal): S[i] = d.apply(pd.to_numeric, errors="coerce")
for nm, c, s in [("目標株価までの上昇余地", "上昇余地(%)", 1), ("今期の利益予想の修正（30日）", "今期EPS修正_30日(%)", 1), ("投資判断の強さ", "投資判断(1強い買い〜5強い売り)", -1)]:
    daily_ic(nm, "アナリスト予想", {i: d[c] for i, d in S.items()}, s, "3人以上が担当する銘柄")
# ニュースの見出し：直近7日の件数で重みづけした平均
SD = B / "data/sentiment"
if len(sys.argv) > 2: SD = Path(sys.argv[2])
N = []
for p in (SD / "news").glob("[!.]*.json"):
    for d, a, k in json.load(open(p)).get("daily", []): N.append((p.stem, d, a, k))
N = pd.DataFrame(N, columns=["code", "d", "a", "k"])
if len(N):
    N["i"] = cal.searchsorted(pd.to_datetime(N["d"]) + pd.Timedelta(days=1)); W = {}
    for i in sorted(N["i"].unique()):
        if i >= len(cal): continue
        q = N[(N["i"] <= i) & (N["i"] > i - 5)]; g = q.assign(w=q.a * q.k).groupby("code")[["w", "k"]].sum(); W[i] = g["w"] / g["k"]
    daily_ic("ニュース見出しの強気・弱気", "ニュース", W, 1, "日経225・読売333" if m == "jp" else "S&P500など主要指数の銘柄")
# 決算の文章の論調
E = []
for p in (SD / "filings").glob("[!.]*.json"):
    for d in json.load(open(p)).get("docs", []): E.append((p.stem, d["date"], d["tone"], d.get("form")))
E = pd.DataFrame(E, columns=["code", "date", "v", "form"])
if len(E):
    E["eff"] = cal.searchsorted(pd.to_datetime(E["date"]) + pd.Timedelta(days=1)); E = E[E["date"] >= str(cal[0].date())]
    event_ic("決算の文章の論調", "センチメント", E.dropna(subset=["v"]), "決算短信" if m == "jp" else "決算発表文・10-K/10-Q")
if m == "jp":
    q = jp_margin(cal); q["r"] = np.log((q["ms"] + 100) / (q["mb"] + 100)); W1 = {i: g.set_index("code")["mbr"] for i, g in q.groupby("eff")}; W2 = {i: g.set_index("code")["r"] for i, g in q.groupby("eff")}
    daily_ic("信用買い残の少なさ（上場株数比）", "需給", W1, -1); daily_ic("信用倍率の低さ（売り残が多い）", "需給", W2, 1)
    q = jp_short(cal); T = {}; cur = {}
    for i, g in q.sort_values("eff").groupby("eff"):
        cur.update(zip(g["code"], g["ls"]))
        if i >= q["eff"].min() + 20: T[i] = pd.Series({c: v for c, v in cur.items() if v > 0})
    daily_ic("大口空売りの少なさ", "需給", T, -1, "0.5%以上の報告がある銘柄どうし")
json.dump(dict(asof=str(cal[-1].date()), rows=OUT), open(out_dir(m) / "trial.json", "w"), ensure_ascii=False, indent=1)
