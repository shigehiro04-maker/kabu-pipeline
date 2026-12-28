#!/usr/bin/env python3
"""銘柄CSVから、期間切替つきインタラクティブHTMLチャートを作る。

期間ごとの設定:
    5日    …日足5本   / SMA 5・25・50日    / BB 25日 ±1〜3σ
    10日   …日足10本  / SMA 5・25・50日    / BB 25日 ±1〜3σ
    1ヶ月  …日足21本  / SMA 5・25・50日    / BB 25日 ±1〜3σ
    2ヶ月  …日足42本  / SMA 5・25・50日    / BB 25日 ±1〜3σ
    3ヶ月  …日足63本  / SMA 5・25・50日    / BB 25日 ±1〜3σ
    6ヶ月  …日足126本 / SMA 5・25・75日    / BB 25日 ±1〜3σ
    1年    …週足52本  / SMA 13・26・52週   / BB 26週 ±1〜3σ
    2年    …週足104本 / SMA 13・26・52週   / BB 26週 ±1〜3σ
    3年    …週足156本 / SMA 13・26・52週   / BB 26週 ±1〜3σ
    5年    …月足60本  / SMA 9・24・60月    / BB 26週 ±1〜3σ（週足で計算し月足に重ねる）
    10年   …月足120本 / SMA 18・48・120月  / BB 26週 ±1〜3σ（同上）
    最大   …月足 全期間 / SMA 18・48・120月 / BB 26週 ±1〜3σ（同上）

表示する指標はページ上の「トレンド系」「オシレーター系」ボタンで選ぶ
（選択はブラウザに保存され、全銘柄のページで共通）。
「売買サイン」ボタンでは、移動平均・MACD・RSIなどの条件を満たした足に ▲買い／▼売り を付ける（種類ごとにチェックで表示／非表示）。
    トレンド系（チャートに重ねる）: 単純/指数/加重移動平均・ボリンジャー・一目均衡表・パラボリック・
        エンベロープ・HLバンド・回帰トレンド・ピボット・フィボナッチ・価格帯別出来高
    オシレーター系（チャートの下）: 出来高・MACD・RSI・RCI・ストキャス・スローストキャス・DMI/ADX・
        移動平均乖離率・モメンタム・ROC・サイコロジカル・%R・CCI・ATR・強弱レシオ・アルーン・UOS・ボリュームレシオ

使い方:
    python3 make_chart_html.py 7203
    python3 make_chart_html.py 7203 6758 9984
出力: data/charts/<code>.html （ダブルクリックでブラウザ表示）
"""
import argparse, csv, json, os
import html as _html
import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
PRICES = os.path.join(BASE, "data", "prices")
OUTDIR = os.path.join(BASE, "data", "charts")

# 画面の型は chart_page_template.html（2026-12-22 作り直し。描画は自前の canvas、外部の部品なし。以前の型は make_chart_html.py.pre_tv）
IS_US = os.path.exists(os.path.join(BASE, "us_fetch_stocks.py"))


with open(os.path.join(BASE, "color_pref.js"), encoding="utf-8") as _fh:
    COLOR_JS = _fh.read()          # 色の設定（上げ・下げの色を選ぶ。分析ダッシュボードと共通。2026-12-28）


def _split_template(t):
    """公開サイズを抑えるため、全銘柄で共通の CSS / JS を data/charts/assets/ に1つだけ置く"""
    import hashlib
    s0, s1 = t.index("<style>"), t.index("</style>")
    css = t[s0 + 7:s1]
    k = t.index("__INTRA__<script>")
    e = t.rindex("</script>")
    js = t[k + len("__INTRA__<script>"):e]
    v = lambda x: hashlib.md5(x.encode()).hexdigest()[:8]
    page = (t[:s0] + f'<link rel="stylesheet" href="assets/chart.css?v={v(css)}"><script src="assets/color.js?v={v(COLOR_JS)}"></script>' + t[s1 + 8:k]
            + f'__INTRA__<script src="assets/chart.js?v={v(js)}"></script>' + t[e + 9:])
    return page, css, js


with open(os.path.join(BASE, "chart_page_template.html"), encoding="utf-8") as _fh:
    PAGE_TEMPLATE, CHART_CSS, CHART_JS = _split_template(_fh.read())
DAILY_YEARS = 2   # これより前は週×月でまとめる
_ASSETS_DONE = False

def _write_assets():
    global _ASSETS_DONE
    if _ASSETS_DONE:
        return
    d = os.path.join(OUTDIR, "assets")
    os.makedirs(d, exist_ok=True)
    for name, body in (("chart.css", CHART_CSS), ("chart.js", CHART_JS), ("color.js", COLOR_JS)):
        fp = os.path.join(d, name)
        old = open(fp, encoding="utf-8").read() if os.path.exists(fp) else None
        if old != body:
            with open(fp, "w", encoding="utf-8") as fh:
                fh.write(body)
    _ASSETS_DONE = True


INTRA_DIR = os.path.join(BASE, "data", "intraday")      # fetch_intraday.py が保存する5分足
INTRA_DAYS = 12                                         # チャートに載せる営業日数（10日表示＋指標の助走2日）
INTRA_TZ = "米東部時間" if os.path.exists(os.path.join(BASE, "us_fetch_stocks.py")) else "日本時間"


def _write_intra(code):
    """直近 INTRA_DAYS 営業日の5分足を data/charts/intra/<コード>.js に書き、読み込みタグを返す（無ければ空）。"""
    src = os.path.join(INTRA_DIR, f"{code}.csv")
    out = os.path.join(OUTDIR, "intra", f"{code}.js")
    if not os.path.exists(src):
        if os.path.exists(out):
            os.remove(out)
        return ""
    try:
        df = pd.read_csv(src, dtype={"dt": str})
    except Exception:
        return ""
    if df.empty:
        return ""
    days = sorted(df["dt"].str[:10].unique())[-INTRA_DAYS:]
    df = df[df["dt"].str[:10].isin(days)]
    di = {d: i for i, d in enumerate(days)}
    nd = lambda v: round(float(v), 4 if abs(float(v)) < 1 else 2)
    rows = [[di[t[:10]], int(t[11:13] + t[14:16]), nd(o), nd(h), nd(l), nd(c), int(v)]
            for t, o, h, l, c, v in df[["dt", "o", "h", "l", "c", "v"]].itertuples(index=False)]
    js = "var INTRA=" + json.dumps({"tz": INTRA_TZ, "d": days, "r": rows}, ensure_ascii=False, separators=(",", ":")) + ";\n"
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(js)
    return f'<script src="intra/{code}.js?v={days[-1].replace("-", "")}{len(rows)}"></script>\n'

def load_names():
    path = os.path.join(BASE, "tickers", "prime_tickers.csv")
    names = {}
    try:
        with open(path, encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                names[str(row["code"]).strip()] = row["name"].strip()
    except Exception:
        pass
    return names

PRICE_MAX = 1_000_000   # 1株100万円超は日本株ではあり得ないので異常値とみなす
JPX = os.path.join(BASE, "jpx_prices")          # スタンダード・グロースのデータ置き場
_CATALOG = None


def _market(m):
    for k in ("プライム", "スタンダード", "グロース"):
        if k in str(m):
            return k
    return str(m).strip()


def catalog():
    """コード → {name, market, sector, path} の一覧を作る（全市場）。

    価格CSVは data/prices（東証全市場ぶん）を優先し、無いものだけ
    jpx_prices/data/prices から拾う。
    """
    global _CATALOG
    if _CATALOG is not None:
        return _CATALOG
    cat = {}

    def put(code, name, market, path):
        if not code or not os.path.exists(path):
            return
        cat[code] = {"name": (name or code).strip(), "market": _market(market),
                     "sector": "", "path": path}

    # 1) 東証全市場の銘柄リスト（新しい取得スクリプトが作るもの）
    for fn in ("tse_tickers.csv", "prime_tickers.csv"):
        tp = os.path.join(BASE, "tickers", fn)
        if not os.path.exists(tp):
            continue
        with open(tp, encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                code = str(row.get("code", "")).strip()
                if code in cat:
                    continue
                put(code, row.get("name", ""), row.get("market", "プライム"),
                    os.path.join(PRICES, f"{code}.csv"))

    # 2) スタンダード・グロース側のリスト（data/prices に無い銘柄だけ補う）
    tj = os.path.join(JPX, "data", "tickers.csv")
    if os.path.exists(tj):
        with open(tj, encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                code = str(row.get("code", "")).strip()
                if code in cat:
                    continue
                put(code, row.get("name", ""), row.get("market", ""),
                    os.path.join(JPX, "data", "prices", f"{code}.csv"))

    # 3) どのリストにも無いCSVも拾っておく
    for d in (PRICES, os.path.join(JPX, "data", "prices")):
        if not os.path.isdir(d):
            continue
        for f in os.listdir(d):
            if f.endswith(".csv"):
                cat.setdefault(f[:-4], {"name": f[:-4], "market": "", "sector": "",
                                        "path": os.path.join(d, f)})

    # 4) JPXの全市場一覧で 銘柄名・市場区分・業種 を補完・上書き
    ts = os.path.join(BASE, "tickers", "sectors.csv")
    if os.path.exists(ts):
        with open(ts, encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                code = str(row.get("code", "")).strip()
                if code not in cat:
                    continue
                nm = (row.get("name") or "").strip()
                if nm and (not cat[code]["name"] or cat[code]["name"] == code):
                    cat[code]["name"] = nm
                sec = (row.get("sector33") or "").strip()
                if sec:
                    cat[code]["sector"] = sec
                mk = _market(row.get("market", ""))
                if mk:
                    cat[code]["market"] = mk

    _CATALOG = cat
    return cat


def load_prices(code):
    """価格CSVを読み込み、異常値（0以下・極端に大きい値）の行を除外して返す。

    データ元が上場廃止期間などに負値やスケールの壊れた値を返すことがあるため、
    そのまま指標計算に入れるとRSIなどが機能しなくなる。
    戻り値: (DataFrame, 除外した行数)
    """
    info = catalog().get(str(code))
    src = info["path"] if info else os.path.join(PRICES, f"{code}.csv")
    if not os.path.exists(src):
        return None, 0
    df = pd.read_csv(src)
    df.columns = [c.strip().lower() for c in df.columns]
    if "adjclose" in df.columns:
        # 調整後終値に合わせてOHLCも遡及調整（分割・配当）。プライム側のCSVと揃える
        f = (df["adjclose"] / df["close"]).replace([float("inf"), float("-inf")], 1).fillna(1)
        for c in ("open", "high", "low"):
            df[c] = df[c] * f
        df["close"] = df["adjclose"]
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values("date")
    cols = ["open", "high", "low", "close"]
    ok = (df[cols] > 0).all(axis=1) & (df[cols] <= PRICE_MAX).all(axis=1)
    dropped = int((~ok).sum())
    return df[ok].reset_index(drop=True), dropped


_PROFILE = None


def profile():
    """コード → (事業概要, 会社URL)。ファイルが無ければ空（会社概要の欄を出さないだけ）"""
    global _PROFILE
    if _PROFILE is None:
        import csv
        _PROFILE = {}
        fp = os.path.join(BASE, "fundamentals", "company_profile.csv")
        if os.path.exists(fp):
            with open(fp, encoding="utf-8-sig", newline="") as fh:
                for r in csv.DictReader(fh):
                    _PROFILE[str(r.get("コード", "")).strip()] = ((r.get("事業概要") or "").strip(),
                                                                  (r.get("会社URL") or "").strip())
    return _PROFILE


def biz_html(code):
    import html as _h
    biz, url = profile().get(str(code), ("", ""))
    if not url.lower().startswith(("http://", "https://")):
        url = ""
    if not biz and not url:
        return ""
    host = url.split("://", 1)[-1].rstrip("/") if url else ""
    link = (f'<a href="{_h.escape(url)}" target="_blank" rel="noopener noreferrer"><b>公式サイト ↗</b><span>{_h.escape(host)}</span></a>'
            if url else "")
    return (f'<section class="biz" aria-label="会社概要">' + (f'<p>{_h.escape(biz)}</p>' if biz else '')
            + link + '</section>')


def build(code, names=None, years=0):
    df, dropped = load_prices(code)
    if df is None:
        print(f"[skip] {code}: CSVがありません"); return None
    if len(df) < 10:
        print(f"[skip] {code}: 有効なデータが{len(df)}行しかありません"); return None
    if years:
        df = df[df["date"] >= df["date"].max() - pd.DateOffset(years=years)]
    # 直近 DAILY_YEARS 年は日足のまま。それより前は「同じ週・同じ月」の日をまとめた足にする（米国株版 2026-11-14）。
    # 週足・月足は週の月曜／月で集計し直すので、まとめた足からでも日足から作ったのと同じ値になる（公開サイズ削減のため）。
    cut = df["date"].max() - pd.DateOffset(years=DAILY_YEARS)
    old, new = df[df["date"] < cut], df[df["date"] >= cut]
    rows = []
    if len(old):
        o2 = old.copy()
        o2["wk"] = (o2["date"] - pd.to_timedelta(o2["date"].dt.weekday, unit="D")).dt.strftime("%Y-%m-%d")
        o2["mo"] = o2["date"].dt.strftime("%Y-%m")
        o2["amt"] = o2["close"].round(2) * o2["volume"]   # ページ側の「終値×出来高」とそろえる
        for _, g in o2.groupby(["wk", "mo"], sort=True):
            rows.append([g["date"].iloc[-1].strftime("%Y-%m-%d"), round(float(g["open"].iloc[0]), 2),
                         round(float(g["high"].max()), 2), round(float(g["low"].min()), 2),
                         round(float(g["close"].iloc[-1]), 2), int(g["volume"].sum()), round(float(g["amt"].sum()))])
        rows.sort(key=lambda r: r[0])
    rows += [[d.strftime("%Y-%m-%d"), round(float(o), 2), round(float(h), 2),
              round(float(l), 2), round(float(c), 2), int(v)]
             for d, o, h, l, c, v in new[["date","open","high","low","close","volume"]].itertuples(index=False)]
    dnote = ("" if not dropped else
             f" ※元CSVに異常値（負の株価など）が{dropped:,}行あったため、その期間を除外して描画しています。"
             f"正しい履歴が必要な場合は {code} のデータを取り直してください。")
    info = catalog().get(str(code), {})
    name = info.get("name") or (names or {}).get(str(code), "")
    # 株式分析ダッシュボード（make_one_screen.py が dashboards/one/ に作る）がある銘柄だけリンクを出す。
    # ファンダ画面のiframe内で開かれても全画面で移動できるよう target="_top"。
    has_dash = any(os.path.exists(os.path.join(BASE, d, "one", f"{code}.html"))
                   for d in ("dashboards", os.path.join("data", "charts")))
    dashlink = (f'<a class="dash" href="./one/{code}.html" target="_top" '
                f'title="シグナル・チャート・ファンダを1画面で">分析ダッシュボード</a>' if has_dash else "")
    _write_assets()
    intra_tag = _write_intra(code)
    esc = lambda s: _html.escape(str(s or ""), quote=True)
    info_js = json.dumps({"nm": name, "mk": info.get("market", ""), "sc": info.get("sector", "")}, ensure_ascii=False).replace("</", "<\\/")
    html = (PAGE_TEMPLATE.replace("__INTRA__", intra_tag).replace("__DATANOTE__", dnote)
                    .replace("__US__", "true" if IS_US else "false")
                    .replace("__INFO__", info_js)
                    .replace("__DASHLINK__", dashlink)
                    .replace("__BIZ__", biz_html(code))
                    .replace("__DATA__", json.dumps(rows, separators=(",", ":")))
                    .replace("__CODE__", str(code))
                    .replace("__NAME__", esc(name)))
    os.makedirs(OUTDIR, exist_ok=True)
    out = os.path.join(OUTDIR, f"{code}.html")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(html)
    print(f"[ok] {out}  ({len(rows)}本, {os.path.getsize(out)//1024}KB)")
    return out

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("codes", nargs="+")
    ap.add_argument("--years", type=int, default=0, help="0=CSV全期間")
    a = ap.parse_args()
    names = load_names()
    for c in a.codes:
        build(c, names, a.years)
