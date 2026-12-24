"""需給分析ダッシュボード（data/charts/jukyu.html）と、銘柄ごとのデータ（data/charts/jukyu/<コード>.js）、
トップ画面のカード用の要約（data/charts/jukyu_summary.json）を書く。analyze_jukyu.py から呼ばれる。

銘柄ごとのデータは <script> で読む（file:// で開いても動くように。sig/<コード>.js と同じ方式）。
ページ本体（HTML・JS）は jukyu_template.html、見た目（CSS）は jukyu_style.css にあり、/*CSS*/ /*DATA*/ などを差し込む。"""
from __future__ import annotations

import html
import json
import math
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

DIR = Path(__file__).resolve().parent
SITE = DIR.parent / "data" / "charts"
TEMPLATE = DIR / "jukyu_template.html"

CSS = (DIR / "jukyu_style.css").read_text(encoding="utf-8")   # 見た目はこのファイル


def _e(s) -> str:
    return html.escape("" if s is None else str(s))


def _c(v, nd=2):
    """JSONに入れる値（NaN→None、小数を丸める）"""
    if v is None:
        return None
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (float, np.floating)):
        if math.isnan(v) or math.isinf(v):
            return None
        return round(float(v), nd) if nd else int(round(float(v)))
    if isinstance(v, (pd.Timestamp, datetime)):
        return v.strftime("%Y-%m-%d")
    return v


LIST_FIELDS = [
    ("コード", 0), ("銘柄名", 0), ("市場", 0), ("業種", 0), ("終値", 1), ("需給判定", 0), ("需給スコア", 0),
    ("信用買残(株)", 0), ("信用売残(株)", 0), ("信用倍率(倍)", 2), ("買残前日比(株)", 0), ("買残5日変化(%)", 1),
    ("買残回転日数(日)", 1), ("売残回転日数(日)", 2), ("信用買い評価損益率(%)", 1), ("貸借倍率(倍)", 2),
    ("逆日歩(円)", 2), ("大口空売り比率(%)", 2), ("出来高倍率(当日/25日)", 2), ("売買代金25日平均(百万円)", 0),
    ("上値出来高比率(%)", 0), ("規制等", 0), ("需給メモ", 0), ("信用区分", 0), ("5日騰落率(%)", 1),
    ("20日騰落率(%)", 1), ("買残上場比(%)", 2), ("売残前日比(株)", 0), ("大口空売り報告数", 0),
    ("信用売り評価損益率(%)", 1), ("逆日歩(年率%)", 1), ("日証金差引(株)", 0), ("大口空売り30日変化(%pt)", 2),
    ("一般信用買残比率(%)", 0), ("価格帯別出来高最多価格(円)", 1), ("最多価格帯からの乖離(%)", 1),
    ("出来高(株)", 0), ("売残上場比(%)", 2),
    ("買い方の平均建値(円)", 1), ("売り方の平均建値(円)", 1), ("買い方の損益(%)", 1), ("売り方の損益(%)", 1), ("前日比(%)", 2),
    ("買残5日差(株)", 0), ("売残5日差(株)", 0), ("買残20日差(株)", 0), ("売残20日差(株)", 0),
]


def fix_days(m):
    """JPXの当日公表値が欠けていて、翌日の「前日比」で直された日（例 2026-10-20 は全体の約3割が欠けていた）を直す。
    株数は 翌日の残高−翌日の前日比、約定金額は分からないので空欄（平均建値はその日だけ出さない）。"""
    m = m.copy()
    P = {k: m.pivot_table(index="申込日", columns="コード", values=k, aggfunc="last")
         for k in ("買残", "売残", "買残前日比", "売残前日比")}
    days = P["買残"].index
    for a, b in zip(days[:-1], days[1:]):
        true = P["買残"].loc[b] - P["買残前日比"].loc[b]
        now = P["買残"].loc[a]
        ok = true.notna() & now.notna()
        if ok.sum() and ((true - now)[ok].abs() > 0).mean() > .3 and abs(now[ok].sum() / true[ok].sum() - 1) > .05:
            sel = m["申込日"] == a
            for k in ("買残", "売残"):
                t = m.loc[sel, "コード"].map(P[k].loc[b] - P[k + "前日比"].loc[b])
                m.loc[sel, k] = t.where(t.notna() & (t >= 0), m.loc[sel, k])
            m.loc[sel, ["買残金額", "売残金額"]] = np.nan
            print(f"※ {a:%Y-%m-%d} の信用残は当日公表値が欠けていたため、翌日の前日比から直しました", flush=True)
    return m


def add_entry(d, px):
    """市場平均建値＝JPXの約定金額÷株数（買残・売残それぞれ）。損益は最新の終値との差。"""
    d = d.copy()
    b, k = d["信用買残(株)"], d["信用売残(株)"]
    d["買い方の平均建値(円)"] = (d["買残金額"] / b).where((b > 0) & (d["買残金額"] > 0))
    d["売り方の平均建値(円)"] = (d["売残金額"] / k).where((k > 0) & (d["売残金額"] > 0))
    d["買い方の損益(%)"] = (d["終値"] / d["買い方の平均建値(円)"] - 1) * 100
    d["売り方の損益(%)"] = (1 - d["終値"] / d["売り方の平均建値(円)"]) * 100
    d["前日比(%)"] = [((p["close"].iat[-1] / p["close"].iat[-2] - 1) * 100) if (p := px.get(c)) is not None else None
                      for c in d["コード"]]
    return d


def short_series(g, dates):
    """dates の各日に分かっている大口空売り（0.5%以上）の合計％と件数。g は1銘柄の報告（計算日順）"""
    ev = list(zip(g["計算日"], g["報告者"] + "|" + g["委託者"] + "|" + g["ファンド"], g["残高割合"]))
    cur, k, tot, cnt = {}, 0, [], []
    for x in dates:
        while k < len(ev) and ev[k][0] <= x:
            cur[ev[k][1]] = ev[k][2]
            k += 1
        v = [a for a in cur.values() if a >= 0.005]
        tot.append(round(sum(v) * 100, 2))
        cnt.append(len(v))
    return tot, cnt


def taisyaku_series() -> dict:
    """日証金の融資残・貸株残・逆日歩の日ごとの値 {コード: [(日付, 融資, 貸株, 逆日歩), ...]}（直近60日分）"""
    base, out = DIR / "data", {}
    for f in sorted((base / "taisyaku").glob("????-??-??.csv"))[-60:]:
        t = pd.read_csv(f, encoding="utf-8-sig", dtype={"コード": str}, usecols=["コード", "融資残", "貸株残"])
        g, h = {}, base / "shina" / f.name
        if h.exists():
            q = pd.read_csv(h, encoding="utf-8-sig", dtype={"コード": str}, usecols=["コード", "逆日歩"])
            g = dict(zip(q["コード"], q["逆日歩"]))
        for c, a, b in zip(t["コード"], t["融資残"], t["貸株残"]):
            out.setdefault(c, []).append((f.stem, _c(a, 0), _c(b, 0), _c(g.get(c), 2)))
    return out


def stock_files(d, m, px, vps, sp, only=None) -> int:
    """銘柄ごとのデータ jukyu/<コード>.js"""
    out = SITE / "jukyu"
    out.mkdir(parents=True, exist_ok=True)
    groups = {c: g for c, g in m.sort_values("申込日").groupby("コード")}
    sps = {} if sp.empty else {c: g for c, g in sp.sort_values(["計算日", "公表日"]).groupby("コード")}
    tz = taisyaku_series()
    n = 0
    for c in d["コード"]:
        if only and c not in only:
            continue
        g, p = groups.get(c), px.get(c)
        obj = {"code": c}
        if g is not None:
            b, k = g["買残"], g["売残"]
            obj["m"] = {"d": [x.strftime("%Y-%m-%d") for x in g["申込日"]],
                        "b": [_c(x, 0) for x in b], "s": [_c(x, 0) for x in k],
                        "ab": [_c(x, 1) for x in (g["買残金額"] / b).where((b > 0) & (g["買残金額"] > 0))],
                        "as": [_c(x, 1) for x in (g["売残金額"] / k).where((k > 0) & (g["売残金額"] > 0))],
                        "bg": _c(g["買残一般"].iat[-1], 0), "sg": _c(g["売残一般"].iat[-1], 0)}
        if p is not None:
            q = p.iloc[-120:]
            obj["pr"] = {"d": [x.strftime("%Y-%m-%d") for x in q.index],
                         **{a: [_c(x, 1) for x in q[f]] for a, f in
                            (("o", "open"), ("h", "high"), ("l", "low"), ("c", "close"))},
                         "v": [_c(x, 0) for x in q["volume"]]}
            if c in sps:
                obj["sh"], obj["shn"] = short_series(sps[c], q.index)
        if c in vps:
            obj["vp"] = {"lo": vps[c]["lo"], "hi": vps[c]["hi"], "h": [_c(x, 0) for x in vps[c]["h"]]}
        if c in sps:
            z = sps[c].drop_duplicates(["報告者", "委託者", "ファンド"], keep="last")
            z = z[z["残高割合"] >= 0.005].sort_values("残高割合", ascending=False)
            obj["sp"] = [[r.報告者 + (f"（{r.ファンド}）" if r.ファンド else ""), _c(r.残高割合 * 100, 2), _c(r.計算日),
                          _c(r.前回残高割合 * 100 if pd.notna(r.前回残高割合) else None, 2), _c(r.残高数量, 0)]
                         for r in z.itertuples()][:15]
        if c in tz:
            t = tz[c]
            obj["tz"] = {"d": [x[0] for x in t], "l": [x[1] for x in t], "s": [x[2] for x in t], "g": [x[3] for x in t]}
        (out / f"{c}.js").write_text(
            f"window.JK_LOAD({json.dumps(obj, ensure_ascii=False, separators=(',', ':'))});", encoding="utf-8")
        n += 1
    return n


def write_all(*, d, m, days, px, vps, sp, sector, mk, mkw, smk, ss, inv, sp_top, M, only=None) -> None:
    SITE.mkdir(parents=True, exist_ok=True)
    d = add_entry(d, px)
    n = stock_files(d, fix_days(m), px, vps, sp, only)

    fields = [f for f, _ in LIST_FIELDS if f in d.columns]
    nd = dict(LIST_FIELDS)
    srt = d.sort_values("需給スコア", ascending=False)
    rows = [[_c(v, nd[f]) for f, v in zip(fields, r)] for r in srt[fields].itertuples(index=False, name=None)]

    # 市場全体の系列
    mkt = {}
    if not mkw.empty:
        w = mkw.copy()
        w["申込日"] = pd.to_datetime(w["申込日"])
        w = w[w["申込日"] >= w["申込日"].max() - timedelta(days=365 * 10)]
        mkt["w"] = {"d": [x.strftime("%Y-%m-%d") for x in w["申込日"]],
                    "b": [_c(x / 1e6, 2) for x in w["買残金額"]],             # 百万円 → 兆円
                    "s": [_c(x / 1e6, 2) for x in w["売残金額"]],
                    "r": [_c(b / s if s else None, 2) for b, s in zip(w["買残金額"], w["売残金額"])]}
    if not mk.empty:
        mkt["d"] = {k: [_c(x, 2) for x in mk[c]] for k, c in
                    (("b", "買残(億円)"), ("s", "売残(億円)"), ("r", "信用倍率(倍)"), ("pl", "信用買い評価損益率(%)"),
                     ("spl", "信用売り評価損益率(%)"))}
        mkt["d"]["d"] = list(mk["申込日"])
    if not smk.empty:
        s = smk.sort_values("日付").tail(260)
        r = s["空売り比率(%)"]
        mkt["ss"] = {"d": list(s["日付"]), "r": [_c(x, 1) for x in r],
                     "ma": [_c(x, 1) for x in r.rolling(25, min_periods=5).mean()]}
    if not inv.empty:
        p = inv[inv["市場"] == "プライム"].sort_values("週末").tail(104)
        keys = ["海外投資家", "個人", "信託銀行", "投資信託", "事業法人", "自己", "生保・損保", "都銀・地銀等",
                "その他法人等", "その他金融機関", "証券会社", "個人現金", "個人信用"]
        mkt["inv"] = {"d": list(p["週末"]), **{k: [_c(x, 0) for x in p[k]] for k in keys if k in p.columns}}

    sec_rows = [[_e(i)] + [_c(v, 2) for v in r] for i, r in sector.iterrows()]
    sec_cols = list(sector.columns)

    def last(k, sub):
        try:
            v = mkt[sub][k]
            return next((x for x in reversed(v) if x is not None), None)
        except (KeyError, IndexError):
            return None

    summary = {"asof": M.strftime("%Y-%m-%d"), "生成": datetime.now().strftime("%Y-%m-%d %H:%M"),
               "信用倍率": last("r", "d"), "評価損益率": last("pl", "d"),
               "空売り比率": last("r", "ss"), "空売り比率25日": last("ma", "ss"), "空売り日付": last("d", "ss"),
               "海外": last("海外投資家", "inv"), "個人": last("個人", "inv"), "週": last("d", "inv"),
               "踏み上げ候補": [[r["コード"], r["銘柄名"]] for _, r in
                           d[d["需給判定"] == "踏み上げ候補"].sort_values("需給スコア", ascending=False).head(5).iterrows()],
               "判定": {k: int(v) for k, v in d["需給判定"].value_counts().items()}}
    (SITE / "jukyu_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")

    from analyze_jukyu import GUIDE
    guide = "".join(f"<tr><th>{_e(k)}</th><td>{_e(v)}</td></tr>" for k, v in GUIDE)
    payload = json.dumps({"f": fields, "r": rows, "mkt": mkt, "sec": {"c": sec_cols, "r": sec_rows},
                          "sum": summary, "days": len(days),
                          "dl": [pd.Timestamp(x).strftime("%Y-%m-%d") for x in days],          # 信用残の申込日（古い順）
                          "pxd": max((p.index.max() for p in px.values() if len(p)), default=pd.NaT).strftime("%Y-%m-%d")
                          if px else None},                                                   # 株価の最終日
                         ensure_ascii=False, separators=(",", ":"))
    payload = payload.replace("</", "<\\/")
    page = TEMPLATE.read_text(encoding="utf-8")
    page = page.replace("/*CSS*/", CSS).replace("/*DATA*/", payload).replace("<!--GUIDE-->", guide) \
        .replace("__ASOF__", M.strftime("%Y-%m-%d")).replace("__GEN__", datetime.now().strftime("%Y-%m-%d %H:%M")) \
        .replace("__DAYS__", str(len(days)))
    (SITE / "jukyu.html").write_text(page, encoding="utf-8")
    print(f"ダッシュボード: data/charts/jukyu.html（銘柄データ {n:,}件）", flush=True)
