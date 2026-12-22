"""AI予想：株価CSV → 特徴量（東証・米国共通）。通信なし。
先読みを防ぐ決まり：日付 t の特徴量は t の引けまでに分かる値だけ。
東証は、米国の指数・金利・為替を「t より前の日付」の値で使う（t の米国の引けは東証の引けの後）。"""
from pathlib import Path
import os
import numpy as np, pandas as pd

HERE = Path(__file__).resolve().parent
JP = HERE.parent
HOME = Path.home()
US = Path(os.environ.get("US_DIR", HOME / "米国株分析"))
HORIZONS = [1, 5, 20, 60]
CFG = {
    "jp": dict(base=JP, idx=JP / "株価指数" / "data", main="nikkei225", min_turn=5e7, min_price=0),
    "us": dict(base=US, idx=US / "主要指数" / "data", main="sp500", min_turn=1e6, min_price=1.0),
}


def out_dir(m):
    d = CFG[m]["base"] / "data" / "ai_yosou"
    d.mkdir(parents=True, exist_ok=True)
    return d


def read_index(path):
    d = pd.read_csv(path)
    d.columns = [c.lower() for c in d.columns]
    s = pd.Series(pd.to_numeric(d["close"], errors="coerce").values, index=pd.to_datetime(d["date"]))
    s = s[s > 0]
    return s[~s.index.duplicated(keep="last")].sort_index()


def load_panel(m, codes=None):
    """日付×銘柄の float32 表。日付は、銘柄の2割以上に値がある日"""
    c = CFG[m]
    files = sorted((c["base"] / "data" / "prices").glob("*.csv"))
    if codes:
        files = [f for f in files if f.stem in codes]
    parts = {}
    for f in files:
        try:
            d = pd.read_csv(f, usecols=["date", "open", "high", "low", "close", "volume"],
                            dtype={k: "float32" for k in ("open", "high", "low", "close", "volume")})
        except Exception:
            continue
        if len(d) < 30:
            continue
        d["date"] = pd.to_datetime(d["date"], errors="coerce")
        d = d.dropna(subset=["date"]).drop_duplicates("date", keep="last").set_index("date")
        d.loc[~(d["close"] > 0), :] = np.nan
        parts[f.stem] = d
    cnt = pd.concat([p["close"].notna().astype("int32") for p in list(parts.values())[::10]], axis=1).sum(axis=1)
    cal = cnt.index[cnt >= max(1, 0.2 * cnt.max())].sort_values()
    P = {}
    for k in ("open", "high", "low", "close", "volume"):
        P[k] = pd.DataFrame({s: d[k].reindex(cal) for s, d in parts.items()}, index=cal).astype("float32")
    P["close"] = P["close"].ffill(limit=5)
    P["volume"] = P["volume"].fillna(0)
    return P


def _roll(x, n, f, mp=None):
    r = x.rolling(n, min_periods=mp or max(2, int(n * .8)))
    return getattr(r, f)()


def market_features(m, cal, C):
    """市場全体の材料（全銘柄共通）"""
    idx = CFG[m]["idx"]
    F = pd.DataFrame(index=cal)

    def get(name):
        return read_index(idx / f"{name}.csv")

    def align(s, foreign):
        # foreign=True は、東証では t より前の日付の値だけ
        if foreign and m == "jp":
            s = s.copy(); s.index = s.index + pd.Timedelta(days=1)
        return s.reindex(cal, method="ffill", tolerance=pd.Timedelta(days=10))

    main = get(CFG[m]["main"])
    lr = np.log(main).diff()
    for n in (1, 5, 20, 60, 250):
        F[f"mkt_r{n}"] = align(lr.rolling(n).sum(), False)
    F["mkt_vol20"] = align(lr.rolling(20).std(), False)
    F["mkt_ma200"] = align(np.log(main / main.rolling(200).mean()), False)
    if m == "jp":
        s = np.log(get("sp500")).diff()
        F["us_r1"] = align(s, True); F["us_r5"] = align(s.rolling(5).sum(), True)
        vi = get("nikkei_vi")
    else:
        vi = get("vix")
    F["vi"] = align(vi, False); F["vi_d5"] = align(np.log(vi).diff(5), False)
    y = get("us10y"); F["y10_d20"] = align(y.diff(20), True)
    fx = get("usdjpy"); F["fx_d20"] = align(np.log(fx).diff(20), True)
    ma = _roll(C, 25, "mean")
    F["breadth25"] = (C > ma).where(ma.notna()).mean(axis=1)
    F["med_r5"] = np.log(C).diff(5).median(axis=1)
    return F.astype("float32")


def stock_features(m, P):
    """銘柄ごとの材料。返り値は {名前: 日付×銘柄 の表}, 売買が十分ある印"""
    O, H, L, C, V = (P[k] for k in ("open", "high", "low", "close", "volume"))
    lc = np.log(C)
    r = lc.diff().clip(-.7, .7)
    X = {}
    for n in (1, 2, 5, 10, 20, 60, 120, 250):
        X[f"r{n}"] = lc.diff(n).clip(-3, 3)
    X["vol20"] = _roll(r, 20, "std"); X["vol60"] = _roll(r, 60, "std")
    X["volr"] = X["vol20"] / X["vol60"]
    up = _roll(r.clip(lower=0), 14, "mean"); dn = _roll((-r).clip(lower=0), 14, "mean")
    X["rsi14"] = up / (up + dn)
    for n in (25, 75, 200):
        X[f"ma{n}"] = lc - np.log(_roll(C, n, "mean"))
    X["hi250"] = lc - np.log(_roll(C, 250, "max", 120)); X["lo250"] = lc - np.log(_roll(C, 250, "min", 120))
    X["pos"] = ((C - L) / (H - L)).where(H > L, .5)
    X["gap"] = (np.log(O) - lc.shift(1)).clip(-.7, .7)
    X["rng20"] = _roll(np.log(H / L).clip(0, 1), 20, "mean")
    X["max20"] = _roll(r, 20, "max")
    t20 = _roll(C * V, 20, "mean", 10)
    X["turn20"] = np.log1p(t20)
    X["volr5"] = np.log((_roll(V, 5, "mean", 3) + 1) / (_roll(V, 60, "mean", 30) + 1))
    X["vshock"] = np.log((V + 1) / (_roll(V, 20, "mean", 10) + 1))
    X = {k: v.astype("float32").replace([np.inf, -np.inf], np.nan) for k, v in X.items()}
    for k in ("r1", "r5", "r20", "r60", "r250", "vol60", "ma25", "volr5", "turn20"):
        X["k_" + k] = X[k].rank(axis=1, pct=True).astype("float32")
    liquid = (t20 >= CFG[m]["min_turn"]) & (C * raw_factor(m, C) >= CFG[m]["min_price"])
    return X, liquid


def raw_factor(m, C):
    """当時の株価 ＝ 調整後の株価 × この表。後から行われた分割・併合の比率の積（米国だけ。東証は splits.csv で別に直している）。
    先読みを防ぐため、株数・株価の水準を使う所は必ず当時の値に戻す（2026-12-21、併合が過去の空売り比率に混ざる不具合を修正）"""
    f = pd.DataFrame(np.ones(C.shape, "float32"), index=C.index, columns=C.columns); p = out_dir("us") / "ext" / "splits.parquet"
    if m != "us" or not p.exists(): return f
    a = f.values.copy(); pos = {c: i for i, c in enumerate(C.columns)}
    for c, d, r in pd.read_parquet(p).itertuples(index=False):
        # 月足の日付（月初）しか分からないので、実際の権利落ち日は株価の段差では探さず、その月の終わりまでを「前」とみなす
        if c in pos: a[:C.index.searchsorted(pd.Timestamp(d) + pd.offsets.MonthEnd(0), side="right"), pos[c]] *= r
    f.iloc[:, :] = a; return f


def fwd_returns(C):
    lc = np.log(C)
    return {h: (lc.shift(-h) - lc).astype("float32") for h in HORIZONS}


JA = {  # 根拠の表示に使う名前
    "r1": "前日の値動き", "r2": "2日間の値動き", "r5": "1週間の値動き", "r10": "2週間の値動き", "r20": "1か月の値動き",
    "r60": "3か月の値動き", "r120": "半年の値動き", "r250": "1年の値動き", "vol20": "1か月の値動きの荒さ",
    "vol60": "3か月の値動きの荒さ", "volr": "荒さの変化", "rsi14": "RSI（14日）", "ma25": "25日線からの離れ",
    "ma75": "75日線からの離れ", "ma200": "200日線からの離れ", "hi250": "1年の高値までの距離", "lo250": "1年の安値からの距離",
    "pos": "当日の引け位置", "gap": "当日の寄り付きの窓", "rng20": "1日の値幅", "max20": "1か月で最大の上げ",
    "turn20": "売買代金", "volr5": "出来高の増減", "vshock": "当日の出来高の急増",
}
