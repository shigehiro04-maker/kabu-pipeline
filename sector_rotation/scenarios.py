"""3ヶ月シナリオの自動設定（2026-12-21 追加）。sector_rotation.py が毎回呼ぶ。

考え方
  ・変化の大きさ … 各指標の直近52週の週次変化から出した「3ヶ月で普通に動く幅（1σ）」の何倍か、で決める
  ・確率         … 過去の頻度。2007年以降の各週について、その後3ヶ月の動きがどのシナリオに一番近かったかを数える（stat_probs）
  ・市場のサイン（金利・200日線・VIX など）は参考表示だけで、確率には使わない。2012年以降の検証で、サインの採点表は頻度より
    誤差が約15%大きく、回帰や似た時期を探す方法も頻度を上回らなかったため（2026-12-21、利用者の了承で置き換え）
固定の前提に戻したいときは sector_rotation.py の SCENARIO_MODE を "fixed" にする。
"""
import json
import os

import numpy as np
import pandas as pd

LIM = {"rate": (0.20, 0.80), "oil": (8, 25), "fx": (2.5, 8), "cuau": (4, 14), "mkt": (4, 14)}
#        1σ の何倍動くか
MULT = {
    "S2 強気：金利低下・株高":     {"rate": -0.7, "oil": -0.5, "fx": -0.5, "cuau": 0.5, "mkt": 1.0},
    "S3 弱気：金利急騰":         {"rate": 1.0, "oil": 0.7, "fx": -0.5, "cuau": -0.5, "mkt": -1.0},
    "S4 弱気：景気後退・リスクオフ": {"rate": -1.0, "oil": -1.0, "fx": -1.0, "cuau": -1.0, "mkt": -1.3},
}
HIST = ["^TNX", "CL=F", "JPY=X", "HG=F", "GC=F", "^GSPC"]
KEYS = ["S1", "S2", "S3", "S4"]
FALLBACK = {"prob": [0.63, 0.11, 0.09, 0.17], "band": [[0.55, 0.70], [0.08, 0.16], [0.04, 0.14], [0.11, 0.24]],
            "meta": {"from": "2007-07-13", "to": "2026-09-18", "weeks": 1002}}      # 2026-12-21 の計算値
CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output", "cache", "scenario_freq.json")


def stat_probs():
    """過去の頻度と95%の幅。(確率, 幅, 期間)。取得できないときは前回の保存分、それも無ければ FALLBACK"""
    try:
        import yfinance as yf
        px = yf.download(HIST, start="2003-01-01", auto_adjust=True, progress=False)["Close"]
        px.index = pd.to_datetime(px.index).tz_localize(None)
        if any(px[c].dropna().empty or px[c].dropna().index[0].year > 2007 for c in HIST):
            raise ValueError("過去の株価がそろいません")
        w = px[px.index.dayofweek < 5].ffill().resample("W-FRI").last()
        w = w[w.index <= px.index[-1]]                     # 終わっていない週は使わない
        F = ["rate", "oil", "fx", "cuau", "mkt"]
        lv = pd.DataFrame({"rate": w["^TNX"], "oil": 100 * np.log(w["CL=F"].clip(lower=5)), "fx": 100 * np.log(w["JPY=X"]),
                           "cuau": 100 * np.log(w["HG=F"] / w["GC=F"]), "mkt": 100 * np.log(w["^GSPC"])})
        sd = lv.diff().rolling(52).std() * np.sqrt(13)
        z = ((lv.shift(-13) - lv) / sd).loc["2007-07-13":].dropna()
        cen = np.array([[0, 0, 0, 0, 0.25]] + [[m[f] for f in F] for m in MULT.values()])
        y = ((z.values[:, None, :] - cen[None]) ** 2).sum(2).argmin(1)
        n = len(y)
        if n < 900:
            raise ValueError(f"使える週が少なすぎます（{n}）")
        rng = np.random.default_rng(0)                    # 26週ずつまとめて選び直し（重なった期間の影響を入れる）
        bs = []
        for _ in range(1000):
            s = y[(rng.integers(0, n - 26, n // 26 + 1)[:, None] + np.arange(26)).ravel()[:n]]
            bs.append(np.bincount(s, minlength=4) / n)
        bs = np.array(bs)
        pr = [round(float((y == k).mean()), 2) for k in range(4)]
        pr[0] = round(1 - sum(pr[1:]), 2)
        d = {"prob": pr, "band": [[round(float(v), 2) for v in np.percentile(bs[:, k], [2.5, 97.5])] for k in range(4)],
             "meta": {"from": str(z.index[0].date()), "to": str(z.index[-1].date()), "weeks": n}}
        json.dump(d, open(CACHE, "w"))
    except Exception as e:
        print("  シナリオの頻度の計算に失敗（保存分を使用）:", e)
        d = json.load(open(CACHE)) if os.path.exists(CACHE) else FALLBACK
    return dict(zip(KEYS, d["prob"])), dict(zip(KEYS, d["band"])), d["meta"]


def _rnd(f, v):
    return round(round(v / 0.05) * 0.05, 2) if f == "rate" else round(round(v * 2) / 2, 1)


def _chg5(s, n=63, diff=False):
    """n日変化の直近5営業日平均"""
    s = s.dropna()
    c = s.diff(n) if diff else (s / s.shift(n) - 1) * 100
    return float(c.iloc[-5:].mean())


def build(px, fac, hikes):
    """px: 日次終値, fac: 週次ファクター, hikes: 直近3ヶ月に利上げした中央銀行の名前の一覧
    戻り値: (シナリオ dict, 説明 dict)"""
    sd = {f: float(np.clip(fac[f].dropna().iloc[-52:].std() * np.sqrt(13), *LIM[f])) for f in LIM}
    m = px.ffill()
    cuau = m["HG=F"] / m["GC=F"]
    c3 = {"rate": _chg5(m["^TNX"], diff=True), "oil": _chg5(m["CL=F"]), "fx": _chg5(m["JPY=X"]), "cuau": _chg5(cuau)}
    credit = _chg5(m["HYG"] / m["IEF"])
    curve = float((m["^TNX"] - m["^IRX"]).dropna().iloc[-5:].mean())
    vix = float(m["^VIX"].dropna().iloc[-5:].mean())
    sp = m["^GSPC"].dropna()
    above = bool((sp / sp.rolling(200).mean()).iloc[-5:].mean() > 1)
    prob, band, meta = stat_probs()
    why = {"S2": [], "S3": [], "S4": []}             # 参考表示だけ（確率には使わない）

    def add(k, cond, text):
        if cond:
            why[k].append(text)
    add("S2", c3["rate"] <= -0.25, "米10年金利が3ヶ月で低下")
    add("S2", above, "S&P500が200日線より上")
    add("S3", c3["rate"] >= 0.25, "米10年金利が3ヶ月で上昇")
    add("S3", bool(hikes), "・".join(hikes) + "が3ヶ月以内に利上げ")
    add("S3", c3["oil"] >= 10, "原油が3ヶ月で10%以上上昇")
    add("S4", not above, "S&P500が200日線割れ")
    add("S4", credit < -2, "ハイイールド債が国債に3ヶ月で2%超負け")
    add("S4", c3["cuau"] < -5, "銅/金レシオが3ヶ月で5%超低下")
    add("S4", curve < 0, "米長短金利が逆転")
    add("S4", vix > 25, "VIXが25超")
    out = {}
    s1 = {f: _rnd(f, float(np.clip(0.25 * c3[f], -0.5 * sd[f], 0.5 * sd[f]))) for f in c3}
    s1["mkt"] = 2.0                                  # 株式の長期平均（年8%程度）の3ヶ月ぶん
    s1["prob"] = prob["S1"]
    out["S1 ベース：いまの流れが弱まりながら続く"] = s1
    for nm, mu in MULT.items():
        r = {f: _rnd(f, mu[f] * sd[f]) for f in mu}
        r["prob"] = prob[nm[:2]]
        out[nm] = r
    return out, {"sd": sd, "why": why, "chg3": c3, "vix5": vix, "above200": above, "mode": "auto", "band": band, "meta": meta}
