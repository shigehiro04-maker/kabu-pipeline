# -*- coding: utf-8 -*-
"""
fallback_sources.py — FRED が取れないときの予備の取得元（2026-12-21。無料・登録なし・いずれも公式）

  DGS1・DGS2・DGS10 … 米財務省 Daily Treasury Par Yield Curve（FRED の元データ）
  VIXCLS            … CBOE の VIX 日足
  EFFR              … ニューヨーク連銀
  CPI・雇用統計     … 米労働統計局の公開API（v1、直近3年）
  DEXJPUS           … 手元の四本値（Yahoo）の終値
"""
import io
import json
from datetime import date
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
TSY = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/"
       "{y}/all?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv")
VIX = "https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv"
EFFR = "https://markets.newyorkfed.org/api/rates/unsecured/effr/last/60.json"
TCOL = {"DGS1": "1 Yr", "DGS2": "2 Yr", "DGS10": "10 Yr"}
BLS = "https://api.bls.gov/publicAPI/v1/timeseries/data/{}"
BLS_ID = {"CPIAUCNS": "CUUR0000SA0", "CPILFENS": "CUUR0000SA0L1E", "CPIAUCSL": "CUSR0000SA0",
          "CPILFESL": "CUSR0000SA0L1E", "PAYEMS": "CES0000000001", "UNRATE": "LNS14000000",
          "CES0500000003": "CES0500000003"}
_cache = {}


def _treasury(http_get, y):
    if y not in _cache:
        d = pd.read_csv(io.BytesIO(http_get(TSY.format(y=y))))
        d.columns = [str(c).strip() for c in d.columns]
        d["date"] = pd.to_datetime(d["Date"], format="%m/%d/%Y")
        _cache[y] = d
    return _cache[y]


def fetch(sid, col, start, end, http_get):
    """date と col の2列を返す。予備が無い系列は LookupError"""
    if sid in TCOL:
        ys = range(date.fromisoformat(start[:10]).year, min(date.fromisoformat(end[:10]), date.today()).year + 1)
        d = pd.concat([_treasury(http_get, y) for y in ys])
        d[col] = pd.to_numeric(d[TCOL[sid]], errors="coerce")
    elif sid == "VIXCLS":
        d = pd.read_csv(io.BytesIO(http_get(VIX)))
        d["date"], d[col] = pd.to_datetime(d["DATE"], format="%m/%d/%Y"), pd.to_numeric(d["CLOSE"], errors="coerce")
    elif sid == "EFFR":
        d = pd.DataFrame(json.loads(http_get(EFFR))["refRates"])
        d["date"], d[col] = pd.to_datetime(d["effectiveDate"]), pd.to_numeric(d["percentRate"], errors="coerce")
    elif sid in BLS_ID:
        r = json.loads(http_get(BLS.format(BLS_ID[sid])))["Results"]
        r = (r[0] if isinstance(r, list) else r)["series"][0]["data"]
        d = pd.DataFrame([(f"{x['year']}-{x['period'][1:]}-01", x["value"]) for x in r if "M01" <= x["period"] <= "M12"],
                         columns=["date", col])
        d["date"], d[col] = pd.to_datetime(d["date"]), pd.to_numeric(d[col], errors="coerce")
    elif sid == "DEXJPUS":
        d = pd.read_csv(HERE / "usdjpy_ohlc.csv")
        d["date"], d[col] = pd.to_datetime(d["date"]), d["close"].round(2)
    else:
        raise LookupError(sid)
    d = d[["date", col]].dropna().sort_values("date")
    d = d[(d["date"] >= start) & (d["date"] <= end)].reset_index(drop=True)
    if d.empty:
        raise ValueError(f"{sid}: 予備の取得元に値がありません")
    return d
