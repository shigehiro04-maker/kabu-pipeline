#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
全銘柄データの毎回の点検（東証版・米国版で同じファイル。米国版かは us_fetch_stocks.py の有無で判断）  2026-12-22 作成

自動修正（東証 official_fix.py・reconcile_edinet.py・check_prices.py、米国 us_sec_fill.py・us_check_prices.py）が終わった
あとの表を、公式値（決算短信／SEC）・計算の整合・前回の値と比べ、残っている疑わしい値を数える。通信なし・十数秒。
直すのは上のプログラムで、これは見張り役。件数が急に増えたら logs/run_daily.log に「点検の合図」を1行残す。

出力:
  fundamentals/verify/data_check.csv          疑わしい値の一覧
  fundamentals/verify/data_check_history.csv  日ごと・種類ごとの件数
  data/charts/data_check.html                 結果のページ（直した件数・残っている件数・一覧）
"""
import html
import json
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parent
US = (BASE / "us_fetch_stocks.py").exists()
F = BASE / "fundamentals"
V = F / "verify"
RK = dict(dtype={"コード": str}, encoding="utf-8-sig", low_memory=False, keep_default_na=False, na_values=[""])
out = []


def read(p):
    try:
        return pd.read_csv(p, **RK)
    except (OSError, pd.errors.EmptyDataError):
        return pd.DataFrame()


def add(df, kind, a, b, note=""):
    """df の行を、種類 kind の疑わしい値として記録する。a・b は表の値・比べた値の列名"""
    for r in df.to_dict("records"):
        out.append(dict(コード=r["コード"], 銘柄名=r.get("銘柄名", ""), 種類=kind, 表の値=r.get(a), 比べた値=r.get(b) if b else "",
                        備考=note(r) if callable(note) else note, 時価総額=r.get("時価総額")))


def off(a, b, tol, floor=0.0):
    """a が b から tol（割合）と floor（絶対値）の両方を超えてずれているか"""
    return a.notna() & b.notna() & ((a - b).abs() > np.maximum(b.abs() * tol, floor))


def prices(codes):
    """1銘柄ずつ株価CSVの最後と、直近1年の異常を見る"""
    rows = []
    for c in codes:
        p = BASE / "data" / "prices" / f"{c}.csv"
        if not p.exists():
            rows.append((c, "", np.nan, "ファイルなし"))
            continue
        d = pd.read_csv(p, usecols=["date", "open", "high", "low", "close"])
        if d.empty:
            rows.append((c, "", np.nan, "空"))
            continue
        bad = "0以下の株価" if (d[["open", "high", "low", "close"]] <= 0).any().any() else ("日付の重複" if d["date"].duplicated().any() else "")
        rows.append((c, d["date"].iloc[-1], d["close"].iloc[-1], bad))
    return pd.DataFrame(rows, columns=["コード", "最新日", "終値", "異常"])


def official_jp(la):
    import official_fix as O
    fy, sh = O.load_docs()
    r = []
    for x in la.to_dict("records"):
        d = O.pick(fy.get((x["コード"], x["決算期"])), x["当期純利益"])
        s = sh.get(x["コード"])
        r.append(dict(売上_公=O.fl(d.get("Sales")) if d else np.nan, 純利益_公=O.fl(d.get("NP")) if d else np.nan,
                      EPS_公=O.fl(d.get("EPS")) if d else np.nan, 総資産_公=O.fl(d.get("TA")) if d else np.nan,
                      自己資本_公=O.fl(d.get("TA")) * O.fl(d.get("EqAR")) if d else np.nan, 比率_公=O.fl(d.get("EqAR")) if d else np.nan,
                      株数_公=s[2] if s else np.nan))
    la = pd.concat([la.reset_index(drop=True), pd.DataFrame(r)], axis=1)
    newest = {}
    for c, p in fy:
        newest[c] = max(newest.get(c, ""), str(p))
    la["新しい期"] = la["コード"].map(newest).fillna("")
    n = int(la["純利益_公"].notna().sum())
    fin = la["業種"].isin(["銀行業", "保険業", "証券、商品先物取引業", "その他金融業"])
    add(la[off(la["売上高"], la["売上_公"], 0.05, 2e7) & ~fin], "公式値とのずれ：売上高", "売上高", "売上_公")
    add(la[off(la["当期純利益"], la["純利益_公"], 0.05, 2e7)], "公式値とのずれ：純利益", "当期純利益", "純利益_公")
    add(la[off(la["総資産"], la["総資産_公"], 0.03, 2e7)], "公式値とのずれ：総資産", "総資産", "総資産_公")
    add(la[off(la["自己資本"], la["自己資本_公"], 0.05, 3e7) & (la["比率_公"].abs() > 0.03)], "公式値とのずれ：自己資本", "自己資本", "自己資本_公")
    ks = [1, 1.5, 2, 3, 4, 5, 10, 20]      # 分割比で割った値のどれとも合わないものだけを数える
    s = pd.read_csv(BASE / "data" / "splits.csv", dtype={"code": str})
    g = s[s["ex_date"] > (pd.Timestamp.today() - pd.Timedelta(days=800)).strftime("%Y-%m-%d")].groupby("code")["ratio"].prod()
    k0 = la["コード"].map(g).fillna(1.0)   # 直近の分割比（15分割・8分割など）
    m = la["EPS"].notna() & la["EPS_公"].notna()
    for k in (*ks, k0):
        m &= off(la["EPS"], la["EPS_公"] / k, 0.06, 0.5) & off(la["EPS"], la["EPS_公"] * k, 0.06, 0.5)
    add(la[m], "公式値とのずれ：EPS", "EPS", "EPS_公", "期末から株数が大きく増えた会社は、いまの株数で計算しているため違っていてよい")
    m = la["株数_公"].notna() & la["発行済株式総数"].notna()
    for k in (*ks, k0):
        m &= off(la["発行済株式総数"], la["株数_公"] * k, 0.05) & off(la["発行済株式総数"], la["株数_公"] / k, 0.05)
    add(la[m], "公式値とのずれ：株数", "発行済株式総数", "株数_公", "短信の後の増資・消却なら正しい")
    add(la[la["新しい期"] > la["決算期"].astype(str)], "決算が古い", "決算期", "新しい期")
    return n, "決算短信（J-Quants・TDnet）"


def official_us(la):
    p = BASE / "data" / "ai_yosou" / "ext" / "sec.parquet"
    if not p.exists():
        return 0, "SEC"
    S = pd.read_parquet(p)
    S["code"] = S["code"].astype(str)
    S = S.sort_values("filed")
    end = S.groupby("code")["end"].max()
    fye = S[S["form"] == "10-K"].groupby("code")["end"].max()
    k = S[S["form"] == "10-K"].merge(la[["コード", "決算期"]], left_on="code", right_on="コード")
    k = k[(pd.to_datetime(k["end"]) - pd.to_datetime(k["決算期"])).abs().dt.days <= 10].drop_duplicates("code", keep="last").set_index("code")
    la = la.copy()
    for c, s in (("純利益_公", "ni"), ("総資産_公", "ta"), ("自己資本_公", "eq")):
        la[c] = la["コード"].map(k[s])
    la["SEC期末"], la["SEC年度"] = la["コード"].map(end), la["コード"].map(fye)
    u = la[la["通貨"] == "USD"]
    n = int(u["純利益_公"].notna().sum())
    add(u[off(u["当期純利益"], u["純利益_公"], 0.3, 1e6)], "公式値とのずれ：純利益", "当期純利益", "純利益_公", "普通株主分と全体の違いのことがある")
    add(u[off(u["総資産"], u["総資産_公"], 0.03, 1e6)], "公式値とのずれ：総資産", "総資産", "総資産_公", "上場前の別会社の書類のことがある")
    add(u[off(u["自己資本"], u["自己資本_公"], 0.1, 1e6)], "公式値とのずれ：自己資本", "自己資本", "自己資本_公", "少数株主分を含むかの違いのことがある")
    for a, b, w in (("最新四半期", "SEC期末", "決算が古い：四半期"), ("決算期", "SEC年度", "決算が古い：年度")):
        g = (pd.to_datetime(u[b], errors="coerce") - pd.to_datetime(u[a], errors="coerce")).dt.days
        add(u[g > 20], w, a, b)
    return n, "SEC（10-K・10-Q）"


def main():
    la = read(F / "fundamentals_latest.csv")
    tick = pd.read_csv(BASE / "tickers" / ("us_tickers.csv" if US else "tse_tickers.csv"), dtype=str, keep_default_na=False, encoding="utf-8-sig")
    px = prices(tick["code"])
    day = px["最新日"].mode().iloc[0]
    nm = dict(zip(tick["code"], tick["name"]))
    px["銘柄名"] = px["コード"].map(nm)
    px["時価総額"] = px["コード"].map(la.set_index("コード")["時価総額"])
    add(px[px["異常"] != ""], "株価の異常", "異常", None)
    d = (pd.Timestamp(day) - pd.to_datetime(px["最新日"], errors="coerce")).dt.days
    add(px[d > 10], "株価が10日より古い", "最新日", None, "売買停止・上場廃止の手続き中のことがある")

    n_off, src = (official_us if US else official_jp)(la)

    # 計算の整合・ありえない値
    la["_px"] = la["コード"].map(px.set_index("コード")["終値"])
    add(la[off(la["株価"], la["_px"], 0.002)], "計算：株価が最新の終値と違う", "株価", "_px")
    if US:
        u = la[(la["通貨"] == "USD") & (la["当期純利益"] != 0)].copy()
        u["_per"] = u["時価総額"] / u["当期純利益"]
        u["_mc"] = u["株価"] * u["発行済株式数"]
        add(u[off(u["PER"], u["_per"], 0.03, 0.05)], "計算：PER", "PER", "_per")
        w = u[(u["指標の出どころ"] == "自前")]
        add(w[off(w["時価総額"], w["_mc"], 0.02)], "計算：時価総額", "時価総額", "_mc")
    else:
        la["_per"], la["_pbr"] = la["株価"] / la["EPS"], la["株価"] / la["BPS"]
        la["_mc"] = la["株価"] * la["発行済株式総数"]
        add(la[off(la["PER"], la["_per"], 0.03, 0.05) & (la["EPS"] != 0)], "計算：PER", "PER", "_per")
        add(la[off(la["PBR"], la["_pbr"], 0.03, 0.05) & (la["BPS"] != 0)], "計算：PBR", "PBR", "_pbr")
        add(la[off(la["時価総額"], la["_mc"], 0.01)], "計算：時価総額", "時価総額", "_mc")
        add(la[~la["通貨"].isin(["JPY"]) & la["通貨"].notna()], "通貨が円でない", "通貨", None)
    add(la[(la["EPS"] * la["当期純利益"] < 0) & (la["EPS"].abs() > 0.05)], "EPS と純利益の符号が逆", "EPS", "当期純利益")
    add(la[(la["PER"] > 0) & (la["PER"] < 1)], "PER が1倍未満", "PER", "EPS", "一時的な大きな利益なら正しい")
    add(la[la["配当利回り(%)"] > (30 if US else 12)], f"配当利回りが{30 if US else 12}%超", "配当利回り(%)", "一株配当", "特別配当なら正しい")

    # 前回からの急な変化（株価も決算期も大きく変わっていないのに、株数・PBR が 1.5倍超・2/3未満）
    pv = read(V / "data_check_prev.csv")
    cols = ["コード", "株価", "決算期", "発行済株式数", "PBR", "PER", "時価総額"]
    if len(pv):
        z = la[["コード", "銘柄名", *cols[1:]]].merge(pv, on="コード", suffixes=("", "_前回"))
        same = (z["決算期"] == z["決算期_前回"]) & (z["株価"] / z["株価_前回"]).between(0.7, 1.4)
        for k in ("発行済株式数", "PBR", "時価総額"):
            q = z[k] / z[k + "_前回"]
            add(z[same & q.notna() & ~q.between(0.67, 1.5)], f"前回から急に変わった：{k}", k, k + "_前回", "分割・増資・訂正なら正しい")
    V.mkdir(parents=True, exist_ok=True)
    la[cols].to_csv(V / "data_check_prev.csv", index=False, encoding="utf-8-sig")

    o = pd.DataFrame(out, columns=["コード", "銘柄名", "種類", "表の値", "比べた値", "備考", "時価総額"])
    o["時価総額"] = pd.to_numeric(o["時価総額"], errors="coerce")
    o = o.sort_values(["種類", "時価総額"], ascending=[True, False])
    o.to_csv(V / "data_check.csv", index=False, encoding="utf-8-sig")
    cnt = o.groupby("種類")["コード"].nunique()

    # 履歴と合図
    hp = V / "data_check_history.csv"
    h = pd.read_csv(hp, encoding="utf-8-sig") if hp.exists() else pd.DataFrame(columns=["日付", "種類", "銘柄数"])
    today = date.today().isoformat()
    past = h[h["日付"] < today]
    alert = []
    if past["日付"].nunique() >= 3:
        base = past[past["日付"].isin(sorted(past["日付"].unique())[-10:])].pivot_table(index="日付", columns="種類", values="銘柄数").fillna(0).median()
        for k, v in cnt.items():
            b = base.get(k, 0)
            if v > max(b * 1.5, b + 15):
                alert.append(f"{k} が {b:.0f} → {v} 銘柄")
    h = pd.concat([h[h["日付"] != today], pd.DataFrame({"日付": today, "種類": cnt.index, "銘柄数": cnt.values})], ignore_index=True)
    h = h[h["日付"] >= (pd.Timestamp(today) - pd.Timedelta(days=400)).strftime("%Y-%m-%d")]
    h.to_csv(hp, index=False, encoding="utf-8-sig")
    if alert:
        with open(BASE / "logs" / "run_daily.log", "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now():%F %T}] 点検の合図：データの疑わしい値が増えています（{'、'.join(alert)}）\n")

    # 直した件数
    fix = []
    for p, w in ((("sec_fix.csv", "SEC の値で補った・直した"), ("price_fix.csv", "株価を直した")) if US else
                 (("edinet_corrections.csv", "売上高・利益を有報・短信に合わせた"), ("official_fix.csv", "EPS・株数・配当・自己資本・CF を短信に合わせた"))):
        q = read(V / p)
        fix.append((w, q["コード"].nunique() if len(q) else 0, len(q)))
    page(o, cnt, fix, alert, n_off, len(la), len(px), src, day)
    print(f"データの点検: 公式値と照合 {n_off}/{len(la)} 銘柄、疑わしい値 {o['コード'].nunique()} 銘柄（" + "・".join(f"{k} {v}" for k, v in cnt.items()) + "）"
          + ("  合図: " + "、".join(alert) if alert else ""))


def show(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "—"
    try:
        x = float(v)
    except (TypeError, ValueError):
        return html.escape(str(v))
    for u, n in (((1e12, "兆"), (1e8, "億"), (1e4, "万")) if abs(x) >= 1e5 else ()):
        if abs(x) >= u:
            return f"{x / u:,.2f}{n}"
    return f"{x:,.2f}".rstrip("0").rstrip(".")


def page(o, cnt, fix, alert, n_off, n, npx, src, day):
    t = "米国株" if US else "東証"
    sec = []
    for k, g in o.groupby("種類"):
        rows = "".join(f"<tr><td><a href='one/{html.escape(r['コード'])}.html'>{html.escape(r['コード'])}</a> {html.escape(str(r['銘柄名'])[:24])}</td>"
                       f"<td class=n>{show(r['表の値'])}</td><td class=n>{show(r['比べた値'])}</td></tr>" for r in g.head(100).to_dict("records"))
        note = next((x for x in g["備考"] if isinstance(x, str) and x), "")
        sec.append(f"<details><summary>{html.escape(k)} <b>{cnt[k]}</b></summary>{'<p>' + html.escape(note) + '</p>' if note else ''}"
                   f"<table><tr><th>銘柄</th><th class=n>表の値</th><th class=n>比べた値</th></tr>{rows}</table>"
                   f"{'<p>時価総額の大きい順に100件まで</p>' if len(g) > 100 else ''}</details>")
    fx = "".join(f"<tr><td>{html.escape(w)}</td><td class=n>{a:,}銘柄</td><td class=n>{b:,}件</td></tr>" for w, a, b in fix)
    al = f"<p class=al>前回までより増えています：{html.escape('、'.join(alert))}</p>" if alert else ""
    s = f"""<!doctype html><html lang=ja><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>データ点検（{t}）</title><script>try{{var m=localStorage.getItem('fdb-theme');if(m)document.documentElement.dataset.theme=m}}catch(e){{}}</script>
<style>:root{{--b:#f6f7f9;--c:#fff;--t:#1c2430;--s:#647082;--l:#dfe3e9;--a:#1f6feb}}:root[data-theme=dark]{{--b:#10141a;--c:#181e26;--t:#e7ebf0;--s:#98a3b3;--l:#2b3440;--a:#6ea8ff}}
body{{margin:0;background:var(--b);color:var(--t);font:15px/1.6 -apple-system,"Hiragino Sans",sans-serif}}main{{max-width:860px;margin:auto;padding:16px 14px 60px}}
h1{{font-size:20px;margin:4px 0}}h2{{font-size:16px;margin:22px 0 8px}}p{{color:var(--s);margin:4px 0;font-size:13px}}a{{color:var(--a);text-decoration:none}}
table{{width:100%;border-collapse:collapse;font-size:14px}}td,th{{padding:6px 4px;border-top:1px solid var(--l);text-align:left}}th{{color:var(--s);font-weight:500;border:0}}
.n{{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}}details,.c{{background:var(--c);border:1px solid var(--l);border-radius:8px;padding:10px 12px;margin:8px 0}}
summary{{cursor:pointer}}summary b{{float:right}}.al{{color:#c0392b;font-size:14px}}</style></head><body><main>
<a href="index.html">‹ トップ</a><h1>データ点検（{t}）</h1><p>{datetime.now():%Y-%m-%d %H:%M} 点検・株価 {html.escape(str(day))} 時点。{npx:,}銘柄のうち決算のある{n:,}銘柄を点検し、{n_off:,}銘柄を{src}と照合</p>{al}
<h2>自動で直したもの</h2><div class=c><table>{fx}</table></div>
<h2>残っている疑わしい値（{o['コード'].nunique():,}銘柄）</h2><p>誤りとは限りません。押すと一覧が開きます。</p>{''.join(sec) or '<p>ありません</p>'}</main></body></html>"""
    c = BASE / "data" / "charts"
    c.mkdir(parents=True, exist_ok=True)
    (c / "data_check.html").write_text(s, encoding="utf-8")


if __name__ == "__main__":
    main()
