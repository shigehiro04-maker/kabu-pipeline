"""センチメントページ（東証版。data/charts/sentiment.html）と、株式分析ダッシュボード用の銘柄ごとの要約
（data/sentiment/per/<コード>.json）を作る。通信なし・数秒。米国版 ~/米国株分析/sentiment/make_sentiment.py と同じ作り。
入力：jp_fetch_market_sentiment.py・jp_fetch_news_sentiment.py・jp_fetch_filing_sentiment.py の出力。
"""
import csv, json, datetime as dt, os, sys, unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
SD = ROOT / "data" / "sentiment"
SITE = Path(os.environ["SENT_OUT"]) if os.environ.get("SENT_OUT") else ROOT / "data" / "charts"
PER = SD / "per"; PER.mkdir(parents=True, exist_ok=True)
LISTS = ("n225", "y333", "topix")

# ページの設定（型 sentiment_template.html は米国版と共通）
CFG = {"key": "jp", "reddit": False, "md": False, "idx": "TOPIX", "erLabel": "決算短信", "mdLabel": "",
       "groups": [["all", "すべて"], ["n225", "日経225"], ["y333", "読売333"], ["topix", "TOPIX"]],
       "note": ("<b>市場の心理</b>：CNN の Fear &amp; Greed Index と同じ考え方を日本株に当てはめ、TOPIX・プライム市場の銘柄の日足・"
                "日経平均VI・東証の空売り比率・信用買い残の評価損益率・投資部門別売買状況（海外投資家）の無料データから自前で計算した指数です。"
                "信用買い残の評価損益率は目安（−20%で0点、−3%で100点）、ほかは直近1年の中での位置で点数にしています。<br>"
                "<b>ニュース</b>：Google ニュースの見出しだけ（本文は取っていません）を日本語の言語モデル（金融文書で学習したモデルと、中立を見分けるモデルの組み合わせ）で"
                " −1（弱気）〜＋1（強気）に点数化し、直近7日で平均しました。前週比は7〜13日前の平均との差。日経225・読売333 の採用銘柄は毎日、それ以外は週1回の更新です。"
                "見出しの内容が銘柄と関係ない・言い回しが曖昧なときは点数が外れることがあります。<br>"
                "<b>決算短信</b>：TDnet の決算短信に添付される「経営成績等の概況」などの文章を文ごとに点数化した平均（論調）。変化は前回の決算短信との差です。")}


def nk(s):
    return unicodedata.normalize("NFKC", s or "").strip()


def jload(p, d=None):
    try: return json.load(open(p, encoding="utf-8"))
    except Exception: return d


def prior_week(daily):
    today = dt.date.today(); s = n = 0
    for d, a, k in daily:
        age = (today - dt.date.fromisoformat(d)).days
        if 7 <= age < 14: s += a * k; n += k
    return round(s / n, 3) if n >= 5 else None


def main():
    names = {r["code"]: nk(r["name"]) for r in csv.DictReader(open(ROOT / "tickers" / "tse_tickers.csv", encoding="utf-8-sig"))}
    members = {x["k"]: set(x["c"]) for x in jload(ROOT / "data" / "index_members.json", {"lists": []})["lists"]}
    mk = jload(SD / "market_sentiment.json", {})
    codes = sorted({p.stem for p in (SD / "news").glob("*.json")} | {p.stem for p in (SD / "filings").glob("*.json")})
    codes = [c for c in codes if c in names]
    rows = []
    for c in codes:
        nw = jload(SD / "news" / f"{c}.json"); fl = jload(SD / "filings" / f"{c}.json")
        d7 = (nw or {}).get("d7") or {}
        pw = prior_week(nw["daily"]) if nw else None
        er = (fl or {}).get("er") or {}
        rows.append([c, names[c][:40], d7.get("avg"), d7.get("n", 0), d7.get("pos", 0), d7.get("neg", 0),
                     round(d7["avg"] - pw, 3) if d7.get("avg") is not None and pw is not None else None,
                     None, None, er.get("last"), er.get("chg"), None, None,
                     ",".join(k for k in LISTS if c in members.get(k, ())), (nw or {}).get("built", "")[:10]])
        per = {"code": c,
               "news": None if not nw else {"d1": nw["d1"], "d7": d7, "d30": nw["d30"], "pw": pw,
                                            "daily": nw["daily"][-30:], "built": nw["built"],
                                            "h": [{k: x[k] for k in ("t", "src", "url", "ts", "s")} for x in nw["h"][:12]]},
               "reddit": None, "reddit_date": None, "noReddit": True,
               "filings": None if not fl else {"er": er, "md": {}, "erLabel": "決算短信", "docs": [
                   {k: d.get(k) for k in ("form", "kind", "date", "period", "url", "tone", "pos", "neg", "n")} |
                   {"tp": (d.get("top_pos") or [None])[0], "tn": (d.get("top_neg") or [None])[0]} for d in fl["docs"]]},
               "mkt": {"total": mk.get("total"), "label": mk.get("label"), "asof": mk.get("asof")}}
        json.dump(per, open(PER / f"{c}.json", "w"), ensure_ascii=False, separators=(",", ":"))
    data = {"mkt": mk, "rows": rows, "built": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "cfg": CFG}
    tmpl = (HERE / "sentiment_template.html").read_text(encoding="utf-8").replace("__SITE__", "東証株分析")
    head = ""
    try:
        sys.path.insert(0, str(ROOT)); import make_home
        t = make_home.TMPL; head = t[t.index("<script>(function(){var m="):t.index("</style>") + len("</style>")]
    except Exception as ex:
        print("トップ画面の見た目を読めませんでした:", ex)
    page = tmpl.replace("__HEAD__", head).replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    SITE.mkdir(parents=True, exist_ok=True)
    (SITE / "sentiment.html").write_text(page, encoding="utf-8")
    json.dump({"asof": mk.get("asof"), "total": mk.get("total"), "label": mk.get("label"), "prev": mk.get("prev")},
              open(SITE / "sentiment_summary.json", "w"), ensure_ascii=False)
    print(f"センチメントページ（東証）: {SITE/'sentiment.html'}（{len(rows)}銘柄・{(SITE/'sentiment.html').stat().st_size/1024:.0f} KB）")


if __name__ == "__main__":
    main()
