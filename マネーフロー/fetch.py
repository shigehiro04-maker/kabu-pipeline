"""データ取得：Yahoo Finance（yfinance）と FRED（APIキー不要のCSV）。
--demo のときはネット不要の合成データを作る（動作確認用・数字に意味はない）。"""
import io
import time
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

import config

DATA = Path(__file__).parent / "data"


def all_tickers():
    t = [x for v in config.ASSETS.values() for x, _ in v]
    t += [x for x, _ in config.EXTRA] + [x for x, _ in config.SECTORS]
    t += [x for v in config.DESTS.values() for x, _ in v]
    return t


# ---------------------------------------------------------------- 実データ
def fetch_prices(start=config.START):
    import yfinance as yf

    tick = all_tickers()
    df = yf.download(tick, start=start, auto_adjust=True, progress=False,
                     group_by="column", threads=True)
    out = {}
    for f in ["Close", "High", "Low", "Volume"]:
        x = df[f].reindex(columns=tick)
        out[f] = x[x.index.dayofweek < 5]   # 暗号資産を1クラスに：土日の行は使わない
    missing = [t for t in tick if out["Close"][t].dropna().empty]
    if missing:
        print("  取得できなかった銘柄:", ", ".join(missing))
    return out


YAHOO_RATES = {"DGS3MO": "^IRX", "DGS10": "^TNX", "DGS30": "^TYX", "VIXCLS": "^VIX"}  # FREDが取れない時の代わり


def _get(url, tries=5):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Macintosh) moneyflow/1.0",
                                                       "Accept": "text/csv,*/*"})
            raw = urllib.request.urlopen(req, timeout=60).read()
            if raw[:2] == b"\x1f\x8b":  # gzip で返ってきた場合
                import gzip
                raw = gzip.decompress(raw)
            return raw.decode("utf-8", errors="replace")
        except Exception as e:  # noqa
            last = e
            time.sleep(min(30, 3 * 2 ** i))
    raise last


def _parse(raw):
    df = pd.read_csv(io.StringIO(raw), index_col=0, parse_dates=True, na_values=".")
    return df.apply(pd.to_numeric, errors="coerce")


def fetch_fred(start=config.START):
    ids = list(config.FRED)
    got = {}
    # 1) まとめて1回で取る（接続回数を減らすと切られにくい）
    try:
        df = _parse(_get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={','.join(ids)}&cosd={start}", tries=1))
        for c in df.columns:
            if c in ids and df[c].notna().any():
                got[c] = df[c]
    except Exception as e:  # noqa
        print("  FREDはまとめて取れなかったため、1系列ずつ取ります")
    # 2) 足りない分を1系列ずつ（間をあけて）
    for sid in [i for i in ids if i not in got]:
        try:
            got[sid] = _parse(_get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd={start}")).iloc[:, 0]
        except Exception as e:  # noqa
            print(f"  FRED {sid} 取得失敗: {e}")
        time.sleep(1.5)
    fred = pd.DataFrame(got).sort_index()
    # 3) まだ足りないものは前回の保存分 → Yahoo の代わりの系列で埋める
    old = DATA / "fred.csv"
    if old.exists():
        prev = pd.read_csv(old, index_col=0, parse_dates=True)
        for sid in ids:
            if (sid not in fred or fred[sid].dropna().empty) and sid in prev and prev[sid].notna().any():
                fred[sid] = prev[sid]
                print(f"  FRED {sid}: 前回の保存分を使います（{prev[sid].dropna().index[-1].date()}まで）")
    miss = [sid for sid in YAHOO_RATES if sid not in fred or fred[sid].dropna().empty]
    if miss:
        try:
            import yfinance as yf
            y = yf.download([YAHOO_RATES[m] for m in miss], start=start, auto_adjust=False, progress=False)["Close"]
            if isinstance(y, pd.Series):
                y = y.to_frame(YAHOO_RATES[miss[0]])
            for m in miss:
                s = y[YAHOO_RATES[m]].dropna()
                if not s.empty:
                    fred[m] = s.reindex(fred.index.union(s.index)) if len(fred) else s
                    print(f"  FRED {m}: Yahoo {YAHOO_RATES[m]} で代用")
        except Exception as e:  # noqa
            print(f"  Yahoo での代用にも失敗: {e}")
    fred = fred.sort_index()
    for sid in ids:  # 取れなかった系列も列だけは用意（計算側で飛ばす）
        if sid not in fred:
            fred[sid] = np.nan
    if fred.get("T10Y2Y") is not None and fred["T10Y2Y"].dropna().empty and fred["DGS10"].notna().any():
        fred["T10Y2Y"] = fred["DGS10"] - fred["DGS2"]
    return fred[ids]


# ---------------------------------------------------------------- 合成データ
def demo_data(years=12, seed=7):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=252 * years)
    n = len(idx)
    # 景気・インフレ・リスク選好の3因子（ゆっくり動く局面つき）
    regime = np.cumsum(rng.normal(0, 0.03, (n, 3)), axis=0)
    regime = regime - pd.DataFrame(regime).rolling(500, min_periods=1).mean().values
    shocks = rng.normal(0, 1, (n, 3)) * 0.006 + regime * 0.0004
    growth, infl, risk = shocks.T

    beta = {  # (景気, インフレ, リスク, 個別ボラ, 年率ドリフト)
        "BIL": (0, 0, 0, 0.0003, 0.02), "SHV": (0, 0, 0, 0.0004, 0.02),
        "SPY": (1.0, -0.2, 1.0, 0.004, 0.08), "QQQ": (1.2, -0.4, 1.3, 0.006, 0.10),
        "IWM": (1.3, 0.0, 1.2, 0.006, 0.06), "EFA": (0.9, 0.1, 0.9, 0.005, 0.05),
        "EEM": (1.0, 0.4, 1.1, 0.007, 0.04), "1306.T": (0.8, 0.0, 0.8, 0.006, 0.05),
        "SHY": (-0.1, -0.1, -0.1, 0.001, 0.02), "IEF": (-0.4, -0.5, -0.4, 0.002, 0.03),
        "TLT": (-0.8, -1.0, -0.7, 0.004, 0.03), "TIP": (-0.2, 0.3, -0.2, 0.002, 0.03),
        "LQD": (-0.2, -0.5, 0.1, 0.002, 0.04), "HYG": (0.4, -0.2, 0.6, 0.002, 0.05),
        "DBC": (0.5, 1.2, 0.3, 0.006, 0.02), "USO": (0.6, 1.6, 0.4, 0.012, 0.0),
        "CPER": (0.8, 0.8, 0.4, 0.008, 0.02), "DBA": (0.1, 0.9, 0.0, 0.005, 0.01),
        "GLD": (-0.2, 0.8, -0.5, 0.006, 0.06), "SLV": (0.2, 1.0, -0.1, 0.012, 0.04),
        "UUP": (-0.1, -0.2, -0.5, 0.003, 0.0), "JPY=X": (0.3, 0.2, 0.5, 0.004, 0.01),
    }
    for t in [x for v in config.DESTS.values() for x, _ in v]:
        b = rng.uniform(0.5, 1.4)
        beta[t] = (b, rng.uniform(-0.5, 0.8), b, 0.008, 0.05)
    for t, _ in config.ASSETS[config.CRYPTO]:
        beta[t] = (1.0, 0.2, 2.5, 0.02, 0.20)
    for t, _ in config.SECTORS:
        b = rng.uniform(0.6, 1.3)
        beta[t] = (b, rng.uniform(-0.5, 1.0), b, 0.006, 0.07)

    close, high, low, vol = {}, {}, {}, {}
    for t in all_tickers():
        g, i, r, sd, mu = beta[t]
        ret = g * growth + i * infl + r * risk + rng.normal(0, sd, n) + mu / 252
        p = 100 * np.exp(np.cumsum(ret))
        rngd = np.abs(rng.normal(0, sd + 0.004, n))
        close[t] = p
        u = np.clip(0.5 - ret / (sd + 0.004) * 0.35 + rng.normal(0, 0.15, n), 0.02, 0.98)
        high[t] = p * (1 + rngd * u * 2)
        low[t] = p * (1 - rngd * (1 - u) * 2)
        flowbias = 1 + 0.6 * np.tanh(pd.Series(ret).rolling(20, min_periods=1).sum() * 20)
        vol[t] = (1e6 * {'SPY':60,'QQQ':40,'IWM':25,'EEM':30,'TLT':25,'HYG':20,'GLD':10,'BIL':8,'IEF':8,'LQD':10,'USO':6,'SLV':15}.get(t,4) * flowbias * np.exp(rng.normal(0, 0.3, n))).values
    prices = {
        "Close": pd.DataFrame(close, idx), "High": pd.DataFrame(high, idx),
        "Low": pd.DataFrame(low, idx), "Volume": pd.DataFrame(vol, idx),
    }

    lvl = lambda base, sd, s: base + np.cumsum(rng.normal(0, sd, n)) * 0.3 + s  # noqa
    cg, ci = np.cumsum(growth), np.cumsum(infl)
    y10 = np.clip(lvl(3.0, 0.03, 20 * ci + 10 * cg), 0.5, 6)
    y2 = np.clip(y10 - 0.3 + np.cumsum(rng.normal(0, 0.02, n)) * 0.2, 0.1, 6)
    fred = pd.DataFrame({
        "DGS3MO": np.clip(y2 - 0.2, 0, 6), "DGS2": y2, "DGS10": y10, "DGS30": y10 + 0.3,
        "T10Y2Y": y10 - y2, "T10YIE": np.clip(2.2 + 15 * ci, 0.5, 3.5),
        "DFF": np.clip(y2 - 0.1, 0, 6),
        "BAMLH0A0HYM2": np.clip(4 - 30 * np.cumsum(risk) / np.sqrt(n) * 5 + rng.normal(0, .05, n), 2.5, 10),
        "BAMLC0A0CM": np.clip(1.3 - 6 * np.cumsum(risk) / np.sqrt(n) * 5, 0.7, 4),
        "VIXCLS": np.clip(18 - 200 * pd.Series(risk).rolling(20, min_periods=1).mean().values + rng.normal(0, 1, n), 10, 60),
        "WALCL": 7e6 + np.cumsum(rng.normal(0, 3000, n)),
        "WTREGEN": 700 + np.cumsum(rng.normal(0, 8, n)),
        "RRPONTSYD": np.clip(500 + np.cumsum(rng.normal(0, 10, n)), 0, 2500),
        "NFCI": -0.4 - 20 * np.cumsum(risk) / np.sqrt(n),
        "WRMFNS": 2000 + np.cumsum(rng.normal(1, 6, n)),
        "DPSACBW027SBOG": 17000 + np.cumsum(rng.normal(2, 20, n)),
    }, idx)
    fred["DFII10"] = fred["DGS10"] - fred["T10YIE"]
    return prices, fred


# ---------------------------------------------------------------- 入出力
def load(demo=False, refresh=True):
    DATA.mkdir(exist_ok=True)
    if demo:
        return demo_data()
    if refresh:
        print("価格を取得中（Yahoo Finance）…")
        prices = fetch_prices()
        for k, v in prices.items():
            v.to_csv(DATA / f"prices_{k}.csv")
        print("金利・流動性を取得中（FRED）…")
        fred = fetch_fred()
        fred.to_csv(DATA / "fred.csv")
    else:
        prices = {k: pd.read_csv(DATA / f"prices_{k}.csv", index_col=0, parse_dates=True)
                  for k in ["Close", "High", "Low", "Volume"]}
        fred = pd.read_csv(DATA / "fred.csv", index_col=0, parse_dates=True)
    return prices, fred
