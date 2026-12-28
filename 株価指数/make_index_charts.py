#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""主要指数のチャート（data/charts/idx/<キー>.html。東証版・米国版で共用。2026-12-23）

主要指数ダッシュボードのカードを押すと開く。画面は個別チャートと同じ型（~/株分析/chart_page_template.html）で、
足の切り替え（5分〜年）・指標・売買サイン・線の道具が使える。make_dashboard.py の build() から呼ばれる。
  日足: <outdir>/<キー>.csv（fetch_indices.py が全期間をためたもの）。直近 DAILY_YEARS 年は日足、それより前は「同じ週・同じ月」でまとめる
  5分足: Yahoo Finance（無料）の直近1か月から DAYS5 日分 → idx/intra/<キー>.js。取れないときは前回分（環境変数 KB_IDX_NO5=1 で取らない）
  共通の CSS/JS: idx/assets/（個別チャートの assets とは別に置く。更新の順番に左右されないように）
"""
import hashlib, json, os
from pathlib import Path
from zoneinfo import ZoneInfo
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent      # ~/株分析
DAILY_YEARS, DAYS5 = 5, 12
NY, JST = ZoneInfo("America/New_York"), ZoneInfo("Asia/Tokyo")
# キー → (Yahoo の記号, 時刻の地域, 1時間足などの区切りの始まり（分）, その地域の取引時間だけにするときの範囲)
SYM = {"nikkei225": ("^N225", JST, 540, None), "topix": ("1306.T", JST, 540, None), "nikkei_vi": ("^NKVI.OS", JST, 540, None),
       "dow": ("^DJI", NY, 570, None), "sp500": ("^GSPC", NY, 570, None), "nasdaq": ("^IXIC", NY, 570, None),
       "nasdaq100": ("^NDX", NY, 570, None), "sox": ("^SOX", NY, 570, None), "russell2000": ("^RUT", NY, 570, None),
       "vix": ("^VIX", NY, 570, (570, 975)), "us10y": ("^TNX", NY, 500, None),
       "usdjpy": ("JPY=X", JST, 0, None), "wti": ("CL=F", JST, 0, None), "gold": ("GC=F", JST, 0, None), "btc": ("BTC-USD", JST, 0, None)}
DP = {"btc": 0, "us10y": 3}


COLOR_JS = (ROOT / "color_pref.js").read_text(encoding="utf-8")   # 色の設定（個別チャートと共通。2026-12-28）


def split_template():
    t = (ROOT / "chart_page_template.html").read_text(encoding="utf-8")
    s0, s1, k, e = t.index("<style>"), t.index("</style>"), t.index("__INTRA__<script>"), t.rindex("</script>")
    css, js = t[s0 + 7:s1], t[k + len("__INTRA__<script>"):e]
    v = lambda x: hashlib.md5(x.encode()).hexdigest()[:8]
    page = (t[:s0] + f'<link rel="stylesheet" href="assets/chart.css?v={v(css)}"><script src="assets/color.js?v={v(COLOR_JS)}"></script>' + t[s1 + 8:k]
            + f'__INTRA__<script src="assets/chart.js?v={v(js)}"></script>' + t[e + 9:])
    for a, b in (('<title>__CODE__ __NAME__｜チャート</title>', '<title>__NAME__｜チャート</title>'),
                 ('href="./list.html" title="一覧へ" aria-label="一覧へ"', 'href="../indices.html" title="主要指数へ" aria-label="主要指数へ"'),
                 ('<b>__CODE__</b> __NAME__', '__NAME__')):
        if a not in page:
            raise ValueError("chart_page_template.html の形が変わりました: " + a)
        page = page.replace(a, b)
    return page.replace("銘柄の情報", "指数の情報"), css, js


def load_daily(path, dp):
    """四本値の欠け・上下の食い違い（取得元の古い記録に少しある）を直して返す"""
    d = pd.read_csv(path, parse_dates=["Date"]).dropna(subset=["Close"]).sort_values("Date").drop_duplicates("Date", keep="last")
    for c in ("Open", "High", "Low"):
        d[c] = pd.to_numeric(d[c], errors="coerce").fillna(d["Close"])
    bad = (d["Open"] <= 0) & (d["Close"] > 0)
    d.loc[bad, "Open"] = d.loc[bad, "Close"]
    bad = (d["Low"] <= 0) & (d[["Open", "Close"]].min(axis=1) > 0)
    d.loc[bad, "Low"] = d.loc[bad, ["Open", "Close"]].min(axis=1)
    d["High"] = d[["Open", "High", "Low", "Close"]].max(axis=1)
    d["Low"] = d[["Open", "Low", "Close"]].min(axis=1)
    d["Volume"] = pd.to_numeric(d["Volume"], errors="coerce").fillna(0).clip(lower=0)
    n = max(dp, 2)
    d[["Open", "High", "Low", "Close"]] = d[["Open", "High", "Low", "Close"]].round(n)
    return d


def rows_of(d):
    cut = d["Date"].max() - pd.DateOffset(years=DAILY_YEARS)
    old, new, rows = d[d["Date"] < cut], d[d["Date"] >= cut], []
    if len(old):
        wk = (old["Date"] - pd.to_timedelta(old["Date"].dt.weekday, unit="D")).dt.strftime("%Y-%m-%d")
        g = old.groupby([wk, old["Date"].dt.strftime("%Y-%m")], sort=True)
        o = g.agg(D=("Date", "last"), o=("Open", "first"), h=("High", "max"), l=("Low", "min"), c=("Close", "last"), v=("Volume", "sum")).sort_values("D")
        rows = [[a.strftime("%Y-%m-%d"), o_, h, l, c, int(v), 0] for a, o_, h, l, c, v in o.itertuples(index=False)]
    return rows + [[a.strftime("%Y-%m-%d"), o_, h, l, c, int(v)]
                   for a, o_, h, l, c, v in new[["Date", "Open", "High", "Low", "Close", "Volume"]].itertuples(index=False)]


def fetch5(key, daily):
    """直近1か月の5分足 → INTRA の形。TOPIX は Yahoo に無いので ETF（1306.T）の形を、その日の指数の終値に合わせる"""
    import yfinance as yf
    sym, tz, op, lim = SYM[key]
    df = yf.Ticker(sym).history(period="1mo", interval="5m", auto_adjust=False)[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
    if df.empty:
        return None
    df.index = df.index.tz_convert(tz)
    if lim:
        m = df.index.hour * 60 + df.index.minute
        df = df[(m >= lim[0]) & (m <= lim[1])]
    day = df.index.strftime("%Y-%m-%d")
    if key == "topix":
        cl = dict(zip(daily["Date"].dt.strftime("%Y-%m-%d"), daily["Close"]))
        last = df["Close"].groupby(day).last()
        k = pd.Series(day, index=df.index).map(lambda d: cl[d] / last[d] if d in cl else float("nan"))
        for c in ("Open", "High", "Low", "Close"):
            df[c] = df[c] * k
        df = df.dropna(subset=["Close"]); day = df.index.strftime("%Y-%m-%d"); df["Volume"] = 0
    days = sorted(set(day))[-DAYS5:]
    di, n = {d: i for i, d in enumerate(days)}, max(DP.get(key, 2), 2)
    rows = [[di[d], t.hour * 100 + t.minute, round(o, n), round(h, n), round(l, n), round(c, n), int(v or 0)]
            for d, t, (o, h, l, c, v) in zip(day, df.index, df.itertuples(index=False)) if d in di]
    return dict(tz="米東部時間" if tz is NY else "日本時間", d=days, r=rows) if rows else None


def build(outdir, site, indices, market="jp"):
    out = Path(site) / "idx"
    for s in ("assets", "intra"):
        (out / s).mkdir(parents=True, exist_ok=True)
    page, css, js = split_template()
    (out / "assets" / "chart.css").write_text(css, encoding="utf-8")
    (out / "assets" / "chart.js").write_text(js, encoding="utf-8")
    (out / "assets" / "color.js").write_text(COLOR_JS, encoding="utf-8")
    n = n5 = 0
    for key, name, region, kind in indices:
        src = Path(outdir) / f"{key}.csv"
        if key not in SYM or not src.exists():
            continue
        dp = DP.get(key, 2)
        d = load_daily(src, dp)
        if len(d) < 30:
            continue
        f5 = out / "intra" / f"{key}.js"
        if not os.environ.get("KB_IDX_NO5"):
            try:
                q = fetch5(key, d)
                if q:
                    f5.write_text("var INTRA=" + json.dumps(q, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8"); n5 += 1
            except Exception as ex:  # noqa: BLE001
                print(f"{key}: 5分足は取れませんでした（前回分を使います） {ex}")
        tag = f'<script src="intra/{key}.js?v={hashlib.md5(f5.read_bytes()).hexdigest()[:8]}"></script>\n' if f5.exists() else ""
        info = dict(nm=name, mk=region, sc="", ix=1, dp=dp, op=SYM[key][2])
        if kind == "rate":
            info["pt"] = 1
        if kind in ("rate", "fear"):
            info["nx"] = 1
        note = (f" ※日足は {d['Date'].iloc[0].year}年から。取引中の値は主要指数のカードに出ます（このチャートは最後の更新までの値）。"
                + ("5分足は連動するETF（1306）の動きを指数の終値に合わせたものです。" if key == "topix" else ""))
        esc = name.replace("&", "&amp;")
        html = (page.replace("__INTRA__", tag).replace("__DATANOTE__", note).replace("__US__", "true" if market == "us" else "false")
                .replace("__INFO__", json.dumps(info, ensure_ascii=False)).replace("__DASHLINK__", "").replace("__BIZ__", "")
                .replace("__DATA__", json.dumps(rows_of(d), separators=(",", ":"))).replace("__CODE__", "ix-" + key).replace("__NAME__", esc))
        (out / f"{key}.html").write_text(html, encoding="utf-8"); n += 1
    print(f"指数のチャート: {n}ページ（5分足 {n5}）→ {out}")
    return n
