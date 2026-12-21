"""日米の政策金利を公式データから取得（無料・登録不要）と、会合の日程（2026-12-21 追加）。
  日銀 : 時系列統計データ検索サイト API の無担保コールO/N（平均）→ 0.25%刻みに丸めて誘導目標とみなす
  FRB  : ニューヨーク連銀 Markets Data API の FF 金利誘導目標（上限）
取得できないときは、日銀は market_phase.py の BOJ_POLICY、FRB は前回の保存分を使う。
"""
import os

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "output", "cache")
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"}

# 会合の日程（公式発表。年に1回、翌年分を足す。日銀は7月末、FRB は夏〜秋に公表）
MEETINGS = {
    "日銀金融政策決定会合": ["2027-01-22", "2027-03-18", "2027-04-28", "2027-06-11", "2027-07-22", "2027-09-22", "2027-10-29", "2027-12-17"],
    "FOMC": ["2027-01-27", "2027-03-17", "2027-04-28", "2027-06-09", "2027-07-28", "2027-09-15", "2027-11-17"],
}


def boj_detect(known):
    """known: [(日付, 金利)…]。最後の決定より後に、コールレートが別の水準へ2日続けて移っていれば足す"""
    import requests
    known = list(known)
    try:
        d0 = pd.Timestamp(known[-1][0])
        r = requests.get("https://www.stat-search.boj.or.jp/api/v1/getDataCode", headers=UA, timeout=30,
                         params={"format": "json", "lang": "jp", "db": "FM01", "code": "STRDCLUCON", "startDate": d0.strftime("%Y%m")})
        r.raise_for_status()
        v = r.json()["RESULTSET"][0]["VALUES"]
        s = pd.Series(v["VALUES"], index=pd.to_datetime([str(x) for x in v["SURVEY_DATES"]]), dtype=float).dropna()
        s = s[s.index > d0 + pd.Timedelta(days=5)]           # 決定から適用までの数日は除く
        q = (s * 4).round() / 4
        for i in range(1, len(q)):
            if q.iloc[i] == q.iloc[i - 1] != known[-1][1]:
                known.append((str(q.index[i - 1].date()), float(q.iloc[i])))
    except Exception as e:
        print("  日銀のコールレート取得失敗（登録済みの政策金利を使用）:", e)
    return known


def fed_target():
    """FF 金利誘導目標の上限（日次）。失敗時は前回の保存分"""
    import requests
    p = os.path.join(CACHE, "fed_target.csv")
    try:
        end = pd.Timestamp.today()
        r = requests.get("https://markets.newyorkfed.org/api/rates/unsecured/effr/search.json", headers=UA, timeout=30,
                         params={"startDate": str((end - pd.Timedelta(days=300)).date()), "endDate": str(end.date())})
        r.raise_for_status()
        s = pd.Series({pd.Timestamp(x["effectiveDate"]): float(x["targetRateTo"]) for x in r.json()["refRates"]
                       if x.get("targetRateTo") not in (None, "")}).sort_index()
        if len(s):
            s.rename("value").to_csv(p)
            return s
    except Exception as e:
        print("  FF金利の誘導目標 取得失敗（保存分を使用）:", e)
    return pd.read_csv(p, index_col=0, parse_dates=True).iloc[:, 0] if os.path.exists(p) else None


def changes(boj, fed, asof, days=92):
    """直近 days 日の政策金利の変更 [(銀行, 日付, 前, 後)]"""
    t1 = pd.Timestamp(asof); t0 = t1 - pd.Timedelta(days=days)
    out = [("日銀", d, boj[i - 1][1], v) for i, (d, v) in enumerate(boj) if i and t0 <= pd.Timestamp(d) <= t1]
    if fed is not None and len(fed):
        ch = fed[fed.diff().fillna(0) != 0]
        out += [("FRB", str(d.date()), float(fed.shift(1)[d]), float(v)) for d, v in ch.items() if t0 <= d <= t1]
    return out


def next_meetings(asof, n=2):
    t = pd.Timestamp(asof)
    return {k: [d for d in v if pd.Timestamp(d) > t][:n] for k, v in MEETINGS.items()}
