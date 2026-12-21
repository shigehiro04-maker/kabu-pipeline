"""市場全体の心理（東証版。2026-12-21）。米国版 fetch_market_sentiment.py と同じ考え方で、日本株向けの7つの材料を
手元の無料データ（株価指数・需給分析・プライム銘柄の日足）から計算し、0（極度の恐怖）〜100（極度の強欲）の総合点にする。通信なし・数十秒。

材料（利用者が選択 2026-12-21）：
 1 株価の勢い          TOPIX ÷ 125日線 − 1                              （高いほど強欲）
 2 新高値・新安値       プライム銘柄の52週高値数 − 52週安値数             （高いほど強欲）
 3 騰落レシオ          プライム銘柄の値上がり数÷値下がり数（25日）×100   （高いほど強欲）
 4 空売り比率          東証全体の空売り比率の5日平均                     （低いほど強欲）
 5 日経平均VI          日経平均VI ÷ 50日平均                             （低いほど強欲）
 6 信用買い残の評価損益率 東証の信用買い残の評価損益率                    （高いほど強欲。目安：−3%前後で天井圏、−20%前後で底値圏）
 7 海外投資家の売買     プライム市場の海外投資家の差し引き（4週累計、億円）（買い越しが多いほど強欲）
6 は手元の記録が短いので、1年の中での位置ではなく目安（−20%→0点、−3%→100点）で点数にする。ほかは直近1年（252営業日）の中での位置。
出力：data/sentiment/market_sentiment.json（ページ用）、data/sentiment/market_history.csv
"""
import json, datetime as dt
from pathlib import Path
import numpy as np, pandas as pd

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "sentiment"; OUT.mkdir(parents=True, exist_ok=True)
IX = ROOT / "株価指数" / "data"; JK = ROOT / "需給分析" / "data"
WIN = 252


def idx(name):
    d = pd.read_csv(IX / f"{name}.csv", usecols=["Date", "Close"])
    return d.set_index(pd.to_datetime(d["Date"]))["Close"].astype(float).sort_index()


def jcsv(name, date_col):
    d = pd.read_csv(JK / name, encoding="utf-8-sig")
    d[date_col] = pd.to_datetime(d[date_col].astype(str), errors="coerce")
    return d.dropna(subset=[date_col]).set_index(date_col).sort_index()


def breadth():
    """プライム銘柄の 52週高値・安値の数、値上がり・値下がりの数（日足から）"""
    codes = pd.read_csv(ROOT / "tickers" / "prime_tickers.csv", dtype=str, encoding="utf-8-sig")["code"]
    since = pd.Timestamp.today() - pd.Timedelta(days=365 * 3 + 30)
    cl = {}
    for c in codes:
        p = ROOT / "data" / "prices" / f"{c}.csv"
        if p.exists():
            s = pd.read_csv(p, usecols=["date", "close"]); s = s.set_index(pd.to_datetime(s["date"]))["close"]
            cl[c] = s[s.index >= since]
    df = pd.DataFrame(cl).sort_index()
    df = df[df.notna().sum(1) >= len(cl) * 0.5]          # 銘柄がそろっていない日（休場日の行など）は除く
    hi = (df >= df.rolling(252, min_periods=200).max()).sum(1)
    lo = (df <= df.rolling(252, min_periods=200).min()).sum(1)
    ch = df.diff()
    up, dn = (ch > 0).sum(1), (ch < 0).sum(1)
    adr = up.rolling(25).sum() / dn.rolling(25).sum().replace(0, np.nan) * 100
    print(f"広がり: プライム {df.shape[1]}銘柄")
    return hi, lo, adr


def pct_rank(s, invert=False):
    r = s.rolling(WIN, min_periods=120).apply(lambda a: (a[:-1] < a[-1]).mean() * 100 + (a[:-1] == a[-1]).mean() * 50, raw=True)
    return 100 - r if invert else r


def label(v):
    if v is None or pd.isna(v): return "—"
    return "極度の恐怖" if v < 25 else "恐怖" if v < 45 else "中立" if v <= 55 else "強欲" if v <= 75 else "極度の強欲"


def main():
    topix, vi, nk, usd = idx("topix"), idx("nikkei_vi"), idx("nikkei225"), idx("usdjpy")
    hi, lo, adr = breadth()
    short = jcsv("short_market.csv", "日付")["空売り比率(%)"].astype(float)
    mg = jcsv("market_daily.csv", "申込日")
    margin = mg["信用買い評価損益率(%)"].astype(float)
    ratio = mg["信用倍率(倍)"].astype(float)
    inv = jcsv("investor_weekly.csv", "週末")
    fr = inv[inv["市場"] == "プライム"]["海外投資家"].astype(float) / 1e5     # 千円 → 億円
    fr4 = fr.rolling(4, min_periods=2).sum()
    days = topix.index[topix.index >= pd.Timestamp.today() - pd.Timedelta(days=365 * 3)]
    raw = pd.DataFrame({
        "momentum": (topix / topix.rolling(125).mean() - 1).reindex(days),
        "hilo": (hi - lo).reindex(days),
        "adr": adr.reindex(days),
        "short": short.rolling(5, min_periods=3).mean().reindex(days),
        "vi": (vi / vi.rolling(50).mean()).reindex(days),
        "margin": margin.reindex(days),
        "foreign": fr4.reindex(days, method="ffill"),
    }, index=days)
    raw[["hilo", "adr", "short", "vi", "margin"]] = raw[["hilo", "adr", "short", "vi", "margin"]].ffill(limit=3)
    sc = pd.DataFrame({k: pct_rank(raw[k], invert=k in ("short", "vi")) for k in raw if k != "margin"})
    sc["margin"] = ((raw["margin"] + 20) / 17 * 100).clip(0, 100)
    sc = sc[list(raw.columns)]
    sc["total"] = sc.mean(1, skipna=True).where(sc.notna().sum(1) >= 5)
    ext = pd.DataFrame({"hi": hi, "lo": lo, "vi": vi, "ratio": ratio, "usd": usd, "nk": nk}).reindex(days).ffill(limit=3)
    hist = pd.concat([sc.add_prefix("s_"), raw.add_prefix("r_"), ext.add_prefix("x_")], axis=1).dropna(subset=["s_total"])
    hist.round(4).rename_axis("date").to_csv(OUT / "market_history.csv")
    last = hist.index[-1]; L = hist.loc[last]

    def ago(n):
        i = max(0, len(hist) - 1 - n); return round(float(hist["s_total"].iloc[i]), 1)
    names = {"momentum": "株価の勢い", "hilo": "新高値・新安値", "adr": "騰落レシオ", "short": "空売り比率",
             "vi": "日経平均VI", "margin": "信用買い残の評価損益率", "foreign": "海外投資家の売買"}
    n2 = lambda v, f: "—" if v is None or pd.isna(v) else f(v)
    fmt = {"momentum": lambda v: f"125日線比 {v*100:+.1f}%",
           "hilo": lambda v: f"高値{int(L['x_hi'])}・安値{int(L['x_lo'])}（差 {v:+.0f}）",
           "adr": lambda v: f"25日 {v:.0f}%", "short": lambda v: f"5日平均 {v:.1f}%",
           "vi": lambda v: f"VI {L['x_vi']:.1f}（50日平均比 {(v-1)*100:+.0f}%）",
           "margin": lambda v: f"{v:.1f}%（信用倍率 {L['x_ratio']:.1f}倍）",
           "foreign": lambda v: f"4週累計 {v:+,.0f}億円"}
    desc = {"momentum": "TOPIX が125日移動平均よりどれだけ上か下か。上にあるほど強気（強欲）。",
            "hilo": "プライム市場の銘柄のうち52週高値を付けた数と52週安値を付けた数の差。高値が多いほど強欲。",
            "adr": "プライム市場の値上がり銘柄数÷値下がり銘柄数（25日合計）。120%以上は過熱、70%以下は売られすぎの目安。",
            "short": "東証全体の売買のうち空売りの割合の5日平均。空売りが多いほど恐怖（下落に備える売り）。",
            "vi": "日経平均VI（日経平均の予想変動率）とその50日平均の比。VI が平均より高いほど恐怖。",
            "margin": "信用で買った人の含み損益の割合。−3%前後は天井圏（強欲）、−20%前後は底値圏（恐怖）の目安。",
            "foreign": "プライム市場での海外投資家の買い越し・売り越し（4週累計）。買い越しが多いほど強欲。"}
    charts = {
        "momentum": {"lines": [{"s": "sp", "c": "fg"}, {"s": "sp125", "c": "mut", "dash": 1}], "leg": "━ TOPIX　┅ 125日移動平均"},
        "hilo": {"lines": [{"s": "hi", "c": "up", "bar": 1}, {"s": "lo", "c": "dn", "bar": 1, "neg": 1}], "ref": 0, "refl": "0",
                 "leg": "上：52週高値の数　下：52週安値の数"},
        "adr": {"lines": [{"s": "r.adr", "c": "fg"}], "ref": 100, "refl": "100%", "u": "%", "leg": "━ 騰落レシオ（25日）"},
        "short": {"lines": [{"s": "r.short", "c": "fg"}], "ref": "avg", "d": 1, "leg": "━ 空売り比率の5日平均　┅ 平均"},
        "vi": {"lines": [{"s": "vi", "c": "fg"}, {"s": "vi50", "c": "mut", "dash": 1}], "leg": "━ 日経平均VI　┅ 50日移動平均"},
        "margin": {"lines": [{"s": "r.margin", "c": "fg"}], "ref": -10, "refl": "−10%", "d": 1, "u": "%", "leg": "━ 信用買い残の評価損益率"},
        "foreign": {"lines": [{"s": "r.foreign", "c": "sign", "bar": 1}], "ref": 0, "refl": "0", "u": "億", "leg": "海外投資家の差し引き（4週累計、億円）"}}
    comp = []
    for k in names:
        v = L.get(f"s_{k}")
        comp.append({"k": k, "t": names[k], "desc": desc[k], "chart": charts[k],
                     "s": None if pd.isna(v) else round(float(v), 1), "lab": label(v),
                     "raw": n2(L[f"r_{k}"], fmt[k])})
    ser = lambda s, nd=2: [None if pd.isna(x) else round(float(x), nd) for x in s]
    j = {"asof": last.strftime("%Y-%m-%d"), "built": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
         "total": round(float(L["s_total"]), 1), "label": label(L["s_total"]),
         "prev": {"前日": ago(1), "1週間前": ago(5), "1か月前": ago(21), "1年前": ago(245)},
         "comp": comp,
         "refs": [{"t": "日経平均", "v": float(L["x_nk"]), "d": 0}, {"t": "日経平均VI", "v": float(L["x_vi"]), "d": 1},
                  {"t": "ドル円", "v": float(L["x_usd"]), "d": 2, "note": "円安ほど輸出株に追い風"},
                  {"t": "信用倍率", "v": None if pd.isna(L["x_ratio"]) else float(L["x_ratio"]), "d": 2, "u": "倍"}],
         "hist": {"d": [d.strftime("%Y-%m-%d") for d in hist.index], "total": ser(hist["s_total"], 1),
                  "sp": ser(topix.reindex(hist.index)), "sp125": ser(topix.rolling(125).mean().reindex(hist.index)),
                  "vi": ser(vi.reindex(hist.index)), "vi50": ser(vi.rolling(50).mean().reindex(hist.index)),
                  "hi": ser(hist["x_hi"], 0), "lo": ser(hist["x_lo"], 0),
                  "r": {k: ser(hist[f"r_{k}"], 4) for k in names}, "s": {k: ser(hist[f"s_{k}"], 1) for k in names}}}
    json.dump(j, open(OUT / "market_sentiment.json", "w"), ensure_ascii=False)
    print(f"市場の心理（東証）{j['asof']}: {j['total']}（{j['label']}）", {c['t']: c['s'] for c in comp})


if __name__ == "__main__":
    main()
