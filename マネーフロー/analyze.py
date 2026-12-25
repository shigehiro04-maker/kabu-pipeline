"""マネーフローの計算：資金の偏重・金利・相関・流動性・局面・1ヶ月先予測"""
import warnings

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

import config

warnings.filterwarnings("ignore")
H = config.HORIZON
CLASSES = list(config.ASSETS)
RISK = [c for c in CLASSES if c != "現金"]
CORE = [c for c in RISK if c != config.CRYPTO]  # 暗号資産を1クラスに：現金スコアと従来4資産の予測は、これまでどおりこの4つで計算


def tz(s, win=252):
    """時系列のzスコア（過去1年の中でどれくらい極端か）"""
    m = s.rolling(win, min_periods=60).mean()
    sd = s.rolling(win, min_periods=60).std()
    return ((s - m) / sd).clip(-3, 3)


def align(prices, fred):
    base = prices["Close"]["SPY"].dropna().index
    P = {k: v.reindex(base).ffill(limit=5) for k, v in prices.items()}
    F = fred.reindex(fred.index.union(base)).ffill().reindex(base)
    return P, F


# ------------------------------------------------------------ 1. 資金の流れスコア
def ticker_flow(P):
    C, Hh, L, V = P["Close"], P["High"], P["Low"], P["Volume"]
    cash = C[["BIL"]].pct_change().mean(axis=1)
    cash_cum = lambda n: (1 + cash).rolling(n).apply(np.prod, raw=True) - 1  # noqa
    rel = {n: C.pct_change(n).sub(cash_cum(n), axis=0) for n in (5, 21, 63)}
    mom = 0.2 * rel[5] + 0.5 * rel[21] + 0.3 * rel[63]

    rngp = (Hh - L).replace(0, np.nan)
    mfv = (((C - L) - (Hh - C)) / rngp) * V
    cmf = mfv.rolling(20).sum() / V.rolling(20).sum()

    dv = C * V
    for t in [t for t in config.SPOT if t in dv]:
        dv[t] = V[t]   # 現物の出来高はもともとドル建て
    surge = np.log(dv.rolling(20).mean() / dv.rolling(120).mean()) * np.sign(rel[21])

    score = pd.DataFrame(index=C.index)
    parts = {}
    for t in C.columns:
        m, c, s = tz(mom[t]), tz(cmf[t]), tz(surge[t])
        c = c.fillna(0)
        s = s.fillna(0)
        score[t] = 0.55 * m + 0.25 * c + 0.20 * s
        parts[t] = {"勢い": m, "売買の偏り(CMF)": c, "売買代金の膨らみ": s}
    return score, parts


def class_flow(P, F, tscore):
    cs = pd.DataFrame(index=tscore.index)
    for c in RISK:
        tick = [t for t, _ in config.ASSETS[c] if t in tscore and tscore[t].notna().any()]
        cs[c] = tscore[tick].mean(axis=1)
    # 現金：リスク資産が弱い＋短期金利が上がる（現金の魅力↑）ほどプラス
    rate_pull = tz(F["DGS3MO"].diff(63)).fillna(0)
    cs["現金"] = -0.7 * cs[CORE].mean(axis=1) + 0.3 * rate_pull
    cs = cs[CLASSES]
    w = np.exp(0.6 * cs.clip(-3, 3))
    tilt = w.div(w.sum(axis=1), axis=0) * 100  # %（中立は 100÷クラス数）
    return cs, tilt


def class_returns(P):
    r = P["Close"].pct_change()
    out = pd.DataFrame(index=r.index)
    for c in CLASSES:
        tick = [t for t, _ in config.ASSETS[c] if t in r]
        if c == config.CRYPTO:
            tick = [t for t in config.SPOT if t in r]   # 履歴の長い現物でそろえる
        out[c] = r[tick].mean(axis=1)
    return out


# ------------------------------------------------------------ 1b. 推定純買い額（ドル）
def ticker_dollar_flow(P):
    """銘柄ごとのマネーフロー額（ドル）。円建て（.T）はドルに直す"""
    C, Hh, L, V = P["Close"], P["High"], P["Low"], P["Volume"]
    clv = (((C - L) - (Hh - C)) / (Hh - L).replace(0, np.nan)).fillna(0)
    mf = clv * C * V
    if "JPY=X" in C:
        fx = C["JPY=X"].ffill()
        for t in [t for t in mf.columns if str(t).endswith(".T")]:
            mf[t] = mf[t] / fx
    return mf


def destinations(P, F):
    """『市場の外』の行き先の候補：ETF（不動産・暗号資産・地域別の株）の推定買い（平常比）と、
    MMF・銀行預金の実際の残高の変化"""
    mf = ticker_dollar_flow(P)
    rows = []
    wall = mf.resample("W-FRI").sum()
    if len(mf) and mf.index[-1] < wall.index[-1]:
        wall = wall.rename(index={wall.index[-1]: mf.index[-1]})
    for g, lst in config.DESTS.items():
        for t, n in lst:
            if t not in mf or P["Close"][t].dropna().shape[0] < 150:
                continue
            s = mf[t]
            first = P["Close"][t].first_valid_index()
            s = s.loc[first:]
            roll = s.rolling(21).sum()
            base = roll.iloc[-273:-21].dropna()
            usd = (s.iloc[-21:].sum() - base.mean()) / 1e8
            w = wall[t].loc[first:]
            wk = w.iloc[-13:]; wb = w.iloc[-65:-13]
            z = ((wk - wb.mean()) / wb.std()).clip(-3, 3) if len(wb) > 10 else wk * np.nan
            rows.append({"group": g, "ticker": t, "name": n, "usd21": usd,
                         "amt": ((wk - wb.mean()) / 1e8).tolist(), "z": z.tolist(),
                         "r1m": (P["Close"][t].dropna().iloc[-1] / P["Close"][t].dropna().iloc[-22] - 1) * 100})
    weeks = [f"{d.month}/{d.day}" for d in wall.index[-13:]]
    parked = []
    for sid, nm in [("WRMFNS", "個人向けMMF"), ("DPSACBW027SBOG", "米銀行預金")]:
        if sid not in F or F[sid].dropna().empty:
            continue
        s = F[sid].dropna()
        s = s[~s.index.duplicated()]
        wk = s.resample("W").last().dropna()
        if len(wk) < 60:
            continue
        chg4 = wk.diff(4)
        parked.append({"name": nm, "id": sid, "last": float(wk.iloc[-1]), "date": wk.index[-1].strftime("%Y-%m-%d"),
                       "chg4": float(chg4.iloc[-1]) * 10, "normal": float(chg4.iloc[-56:-4].mean()) * 10,
                       "hist": {"x": [d.strftime("%Y-%m-%d") for d in wk.index[-104:]], "y": [float(v) for v in wk.iloc[-104:]]}})
    return {"rows": rows, "weeks": weeks, "parked": parked}


def dollar_flow(P):
    """マネーフロー額：売買代金 ×（引けが高値寄りなら＋、安値寄りなら−）。ETFの推定純買い額。"""
    C, Hh, L, V = P["Close"], P["High"], P["Low"], P["Volume"]
    clv = (((C - L) - (Hh - C)) / (Hh - L).replace(0, np.nan)).fillna(0)
    mf = clv * C * V
    # 東証のETF（1306.T など）は円建てなのでドルに直す
    if "JPY=X" in C:
        fx = C["JPY=X"].ffill()
        for t in [t for t in mf.columns if str(t).endswith(".T")]:
            mf[t] = mf[t] / fx
    out = pd.DataFrame(index=C.index)
    for c in CLASSES:
        tick = [t for t, _ in config.ASSETS[c] if t in mf and t not in config.SPOT]
        out[c] = mf[tick].sum(axis=1)
    return out


OUTSIDE = "市場の外"


def net_flow(df, n):
    """直近n営業日の推定純買い額 −「過去1年の平常のn営業日」"""
    roll = df.rolling(n).sum()
    return df.iloc[-n:].sum() - roll.iloc[-(252 + n):-n].mean()


def allocate(net):
    """流出側から流入側へ比例配分で『どこからどこへ』を推定。
    受け手（出し手）が足りない分は『市場の外』＝ETFからの売り越し（外からの買い越し）として残す。"""
    src = net[net < 0]; dst = net[net > 0]
    out_tot = float(-src.sum()); in_tot = float(dst.sum())
    rows = []
    matched = min(out_tot, in_tot)
    if matched > 0:
        for a, va in src.items():
            for b, vb in dst.items():
                rows.append({"from": a, "to": b, "usd": matched * (-va / out_tot) * (vb / in_tot)})
    if out_tot > in_tot:
        for a, va in src.items():
            rows.append({"from": a, "to": OUTSIDE, "usd": (out_tot - in_tot) * (-va / out_tot)})
    elif in_tot > out_tot:
        for b, vb in dst.items():
            rows.append({"from": OUTSIDE, "to": b, "usd": (in_tot - out_tot) * (vb / in_tot)})
    return sorted(rows, key=lambda r: -r["usd"])


# ------------------------------------------------------------ 2. 金利
def rates_table(F):
    cols = ["DFF", "DGS3MO", "DGS2", "DGS10", "DGS30", "T10Y2Y", "DFII10", "T10YIE",
            "BAMLC0A0CM", "BAMLH0A0HYM2", "VIXCLS", "NFCI"]
    rows = []
    for c in cols:
        if c not in F or F[c].dropna().empty:
            continue
        s = F[c].dropna()
        last = s.iloc[-1]
        ago = lambda n: last - s.iloc[-1 - n] if len(s) > n else np.nan  # noqa
        pct = (s.iloc[-756:] < last).mean() * 100
        rows.append({"id": c, "名称": config.FRED[c], "現在": last, "1週": ago(5),
                     "1ヶ月": ago(21), "3ヶ月": ago(63), "3年内の位置%": pct})
    return pd.DataFrame(rows)


# ------------------------------------------------------------ 3. 関係（相関）
def relations(P, F, cret):
    d = cret[["株式", "債券", "コモディティ", "金", "暗号資産", "現金"]].copy()
    if "UUP" in P["Close"]:
        d["ドル"] = P["Close"]["UUP"].pct_change()
    d["10年金利"] = F["DGS10"].diff()
    d["実質金利"] = F["DFII10"].diff()
    d["信用スプレッド"] = F["BAMLH0A0HYM2"].diff()
    d = d.dropna(how="all")
    now = d.iloc[-63:].corr()
    year = d.iloc[-315:-252].corr() if len(d) > 320 else now * np.nan
    roll = pd.DataFrame({
        "株式×債券": d["株式"].rolling(63).corr(d["債券"]),
        "株式×10年金利": d["株式"].rolling(63).corr(d["10年金利"]),
        "金×実質金利": d["金"].rolling(63).corr(d["実質金利"]),
        "コモディティ×ドル": d["コモディティ"].rolling(63).corr(d.get("ドル", d["現金"])),
        "株式×信用スプレッド": d["株式"].rolling(63).corr(d["信用スプレッド"]),
    })
    return now, year, roll


# ------------------------------------------------------------ 4. 流動性
def to_trillion(s):
    """FREDの単位（百万ドル／十億ドル）の違いを桁から判定して兆ドルにそろえる"""
    mx = s.abs().max() if s.notna().any() else 0   # 全期間の最大値で判定（RRPは近年ほぼ0のため）
    if mx > 2e5:       # 百万ドル（例 WALCL 最大約9,000,000、WTREGEN 百万ドル表記で約1,800,000）
        return s / 1e6
    if mx > 50:        # 十億ドル（例 RRP 最大約2,550、TGA 十億ドル表記で約1,800）
        return s / 1e3
    return s           # すでに兆ドル、またはごく小さい値


def net_liquidity(F):
    return (to_trillion(F["WALCL"]) - to_trillion(F["WTREGEN"]).fillna(0)
            - to_trillion(F["RRPONTSYD"]).fillna(0))


def liquidity(F, P):
    w = F[["WALCL", "WTREGEN", "RRPONTSYD"]].resample("W-WED").last().ffill()
    net = net_liquidity(w)
    spx = P["Close"]["SPY"].resample("W-WED").last()
    df = pd.DataFrame({"FRB総資産": to_trillion(w["WALCL"]), "TGA": to_trillion(w["WTREGEN"]),
                       "リバースレポ": to_trillion(w["RRPONTSYD"]).fillna(0), "純流動性": net,
                       "S&P500(SPY)": spx}).dropna(subset=["純流動性"])
    df["純流動性13週変化"] = df["純流動性"].diff(13)
    return df


# ------------------------------------------------------------ 5. 局面
REG_NAMES = {
    (1, 0): "ゴルディロックス（景気↑・物価↓）",
    (1, 1): "リフレ（景気↑・物価↑）",
    (0, 1): "スタグフレーション（景気↓・物価↑）",
    (0, 0): "デフレ・景気後退（景気↓・物価↓）",
}
REG_SHORT = {(1, 0): "ゴルディロックス", (1, 1): "リフレ", (0, 1): "スタグフレ", (0, 0): "後退"}
REG_FAVOR = {
    "ゴルディロックス": "株式（特にハイテク・グロース）、社債",
    "リフレ": "株式（景気敏感・小型）、コモディティ",
    "スタグフレ": "金・コモディティ・現金、物価連動債",
    "後退": "長期国債・現金・金",
}


def regimes(P, F, cret):
    C = P["Close"]
    g = tz(C["SPY"].pct_change(63) - C["IEF"].pct_change(63))
    be = tz(F["T10YIE"].diff(63))
    infl = (0.5 * be + 0.5 * tz(C["DBC"].pct_change(63))) if be.notna().any() else tz(C["DBC"].pct_change(63))
    if be.notna().any():
        infl = infl.fillna(tz(C["DBC"].pct_change(63)))
    df = pd.DataFrame({"景気": g, "物価": infl}).dropna()
    df["局面"] = [REG_SHORT[(int(a > 0), int(b > 0))] for a, b in zip(df["景気"], df["物価"])]
    m = df["局面"].resample("ME").last().dropna()
    names = list(REG_FAVOR)
    T = pd.DataFrame(1.0, index=names, columns=names)  # ラプラス平滑化
    for a, b in zip(m.iloc[:-1], m.iloc[1:]):
        T.loc[a, b] += 1
    T = T.div(T.sum(axis=1), axis=0)
    # 局面ごとの資産クラス平均月次リターン
    mr = (1 + cret).resample("ME").prod() - 1
    lab = df["局面"].resample("ME").last().shift(1)  # 前月末の局面→当月リターン
    perf = mr.join(lab.rename("局面")).dropna(subset=["局面", "株式"]).groupby("局面").mean() * 100
    return df, T, perf.reindex(names)


# ------------------------------------------------------------ 6. 予測（1ヶ月先）
def features(P, F, cscore):
    C = P["Close"]
    X = pd.DataFrame(index=C.index)
    X["カーブ(10-2年)"] = F["T10Y2Y"]
    X["10年金利1ヶ月変化"] = F["DGS10"].diff(21)
    X["実質金利1ヶ月変化"] = F["DFII10"].diff(21)
    X["期待インフレ1ヶ月変化"] = F["T10YIE"].diff(21)
    X["HYスプレッド"] = F["BAMLH0A0HYM2"]
    X["HYスプレッド1ヶ月変化"] = F["BAMLH0A0HYM2"].diff(21)
    X["VIX"] = F["VIXCLS"]
    X["金融環境(NFCI)"] = F["NFCI"]
    if "UUP" in C:
        X["ドル1ヶ月"] = C["UUP"].pct_change(21)
    X["純流動性3ヶ月変化"] = net_liquidity(F).diff(63)
    for c in CLASSES:
        X[f"流れ:{c}"] = cscore[c]
    return X


def forecast(P, F, cret, cscore, step=5, refit=63, warmup=756):
    X = features(P, F, cscore)
    X = X.ffill()
    # 履歴が短い入力（例：FREDの社債スプレッドは直近3年だけ）は学習期間を縮めるので外す
    cut = X.index[-1] - pd.DateOffset(years=8)
    keep = [c for c in X.columns if X[c].first_valid_index() is not None and X[c].first_valid_index() <= cut]
    dropped = sorted(set(X.columns) - set(keep))
    if dropped:
        print("  予測の入力から外した（履歴が短い）:", ", ".join(dropped))
    X = X[keep]
    cum = lambda r: (1 + r).rolling(H).apply(np.prod, raw=True) - 1  # noqa
    fwd = pd.DataFrame({c: cum(cret[c]).shift(-H) for c in CLASSES})
    excess = fwd.sub(fwd["現金"], axis=0)

    res, hist, imp = {}, {}, {}
    for c in RISK:
        own = X.copy() if c == config.CRYPTO else X.drop(columns=f"流れ:{config.CRYPTO}", errors="ignore")
        tick = [t for t, _ in config.ASSETS[c]]
        own["自身1ヶ月"] = cret[c].rolling(21).sum()
        own["自身3ヶ月"] = cret[c].rolling(63).sum()
        own["自身6ヶ月"] = cret[c].rolling(126).sum()
        own["自身ボラ"] = cret[c].rolling(21).std() * np.sqrt(252)
        y = excess[c]
        lo, hi = own.quantile(0.01), own.quantile(0.99)   # 極端な値で確率が0や100%に振れないよう端を丸める
        own = own.clip(lo, hi, axis=1)
        data = own.join(y.rename("y")).dropna(subset=list(own.columns))
        data = data.iloc[60:]
        dates = data.index
        preds = pd.Series(np.nan, index=dates)
        epred = pd.Series(np.nan, index=dates)
        last_fit = -10**9
        clf = reg = None
        for i in range(warmup, len(dates), step):
            if i - last_fit >= refit or clf is None:
                cutoff = i - H  # 結果が確定している点だけで学習（先読みなし）
                tr = data.iloc[:cutoff:step].dropna(subset=["y"])
                if len(tr) < 150:
                    continue
                clf = make_pipeline(StandardScaler(), LogisticRegression(C=0.3, max_iter=500))
                clf.fit(tr.drop(columns="y"), (tr["y"] > 0).astype(int))
                reg = make_pipeline(StandardScaler(), Ridge(alpha=30))
                reg.fit(tr.drop(columns="y"), tr["y"])
                last_fit = i
            xi = data.iloc[[i]].drop(columns="y")
            preds.iloc[i] = clf.predict_proba(xi)[0, 1]
            epred.iloc[i] = reg.predict(xi)[0]
        # 最新：確定済み全データで学習して今日を予測
        tr = data.dropna(subset=["y"]).iloc[::step]
        clf = make_pipeline(StandardScaler(), LogisticRegression(C=0.3, max_iter=500))
        clf.fit(tr.drop(columns="y"), (tr["y"] > 0).astype(int))
        reg = make_pipeline(StandardScaler(), Ridge(alpha=30))
        reg.fit(tr.drop(columns="y"), tr["y"])
        xnow = data.iloc[[-1]].drop(columns="y")
        p_now = clf.predict_proba(xnow)[0, 1]
        e_now = reg.predict(xnow)[0]
        coef = pd.Series(clf[-1].coef_[0], index=xnow.columns)
        contrib = coef * clf[0].transform(xnow)[0]
        imp[c] = contrib.sort_values(key=abs, ascending=False).head(5)

        ev = pd.DataFrame({"p": preds, "e": epred, "y": data["y"]}).dropna()
        hit = ((ev["p"] > 0.5) == (ev["y"] > 0)).mean() if len(ev) else np.nan
        base = max((ev["y"] > 0).mean(), 1 - (ev["y"] > 0).mean()) if len(ev) else np.nan
        brier = ((ev["p"] - (ev["y"] > 0)) ** 2).mean() if len(ev) else np.nan
        strong = ev[(ev["p"] > 0.6) | (ev["p"] < 0.4)]
        hit_strong = ((strong["p"] > 0.5) == (strong["y"] > 0)).mean() if len(strong) else np.nan
        res[c] = {"確率": p_now, "期待超過リターン%": e_now * 100,
                  "1ヶ月前の確率": preds.dropna().iloc[-5] if preds.notna().sum() >= 5 else np.nan,
                  "的中率": hit, "常に多数派を当てた場合": base, "Brier": brier,
                  "自信がある時の的中率": hit_strong, "検証数": len(ev)}
        hist[c] = preds

    # 現金：リスク資産どれも負けそうなほど現金へ
    tab = pd.DataFrame(res).T
    tab.loc["現金"] = {"確率": float(1 - tab["確率"].max()), "期待超過リターン%": 0.0}
    return tab, pd.DataFrame(hist), imp


# ------------------------------------------------------------ 業種
def sector_flow(tscore):
    rows = []
    for t, n in config.SECTORS:
        if t in tscore and tscore[t].notna().any():
            s = tscore[t].dropna()
            rows.append({"ticker": t, "業種": n, "スコア": s.iloc[-1],
                         "1ヶ月前": s.iloc[-22] if len(s) > 22 else np.nan})
    return pd.DataFrame(rows).sort_values("スコア", ascending=False)


# ------------------------------------------------------------ 文章
def headline(cs, tilt, rates, rel_now, liq, reg, T, fc):
    last = cs.iloc[-1].sort_values(ascending=False)
    top, bot = last.index[0], last.index[-1]
    lines = []
    lines.append(f"資金は「{top}」に最も偏重し、「{bot}」から最も離れています。")
    prev = cs.iloc[-22]
    mv = (last - prev).sort_values()
    lines.append(f"この1ヶ月で流入が強まったのは「{mv.index[-1]}」、弱まったのは「{mv.index[0]}」。")
    r = rates.set_index("id")
    if "DGS10" in r.index:
        d = r.loc["DGS10", "1ヶ月"]
        lines.append(f"米10年金利は{r.loc['DGS10','現在']:.2f}%（1ヶ月で{d:+.2f}pt）"
                     + ("、金利上昇＝債券からの資金流出圧力。" if d > 0.1 else
                        "、金利低下＝債券への資金流入を後押し。" if d < -0.1 else "、横ばい。"))
    sb = rel_now.loc["株式", "債券"]
    lines.append("株と債券は同じ方向に動いています（分散が効きにくい＝インフレ・金利主導の相場）。"
                 if sb > 0.2 else
                 "株と債券は逆方向に動いています（債券が株の下落クッションとして機能）。"
                 if sb < -0.2 else "株と債券の連動は弱め（中立）。")
    l13 = liq["純流動性13週変化"].dropna()
    if len(l13):
        lines.append(f"ドルの純流動性（FRB総資産−TGA−リバースレポ）は3ヶ月で{l13.iloc[-1]*10000:+,.0f}億ドル"
                     +("（増加＝リスク資産に追い風）。" if l13.iloc[-1] > 0 else "（減少＝リスク資産に逆風）。"))
    cur = reg["局面"].iloc[-1]
    nxt = T.loc[cur].sort_values(ascending=False)
    lines.append(f"局面は「{cur}」。来月も続く確率{T.loc[cur,cur]*100:.0f}%、"
                 f"移るなら「{nxt.drop(cur).index[0]}」({nxt.drop(cur).iloc[0]*100:.0f}%)。")
    f = fc.drop("現金")["確率"].sort_values(ascending=False)
    lines.append(f"1ヶ月先に現金を上回る確率が最も高いのは「{f.index[0]}」({f.iloc[0]*100:.0f}%)、"
                 f"最も低いのは「{f.index[-1]}」({f.iloc[-1]*100:.0f}%)。")
    return top, bot, lines


def run(prices, fred):
    P, F = align(prices, fred)
    tscore, parts = ticker_flow(P)
    cs, tilt = class_flow(P, F, tscore)
    cret = class_returns(P)
    rates = rates_table(F)
    rel_now, rel_year, rel_roll = relations(P, F, cret)
    liq = liquidity(F, P)
    reg, T, perf = regimes(P, F, cret)
    fc, fc_hist, imp = forecast(P, F, cret, cs)
    sec = sector_flow(tscore)
    dflow = dollar_flow(P)
    dest = destinations(P, fred)   # 残高は公表日のまま使う（前の値で埋めない）
    top, bot, lines = headline(cs, tilt, rates, rel_now, liq, reg, T, fc)
    return dict(P=P, F=F, tscore=tscore, parts=parts, cs=cs, tilt=tilt, cret=cret,
                rates=rates, rel_now=rel_now, rel_year=rel_year, rel_roll=rel_roll,
                liq=liq, reg=reg, T=T, perf=perf, fc=fc, fc_hist=fc_hist, imp=imp,
                sec=sec, dflow=dflow, dest=dest, top=top, bot=bot, lines=lines)
