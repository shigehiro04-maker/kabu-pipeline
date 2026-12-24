"""Kaggle に送る時系列AI用のデータを作る（GitHub Actions で動かす。2026-12-24）。 python aip_kaggle_data.py <出力フォルダ>
株価（始値は使わない：終値・出来高・高値・安値）、市場の指数（自国・相手国）、業種。どれも公開データか株価から作ったもの。
J-Quants の決算などは入れない（利用規約の確認前）。"""
import sys, os
import numpy as np, pandas as pd
from aip_data import *

out = sys.argv[1]; os.makedirs(out, exist_ok=True)
IDX = {"jp": (CFG["jp"]["idx"] / "topix.csv", CFG["jp"]["idx"] / "sp500.csv"), "us": (CFG["us"]["idx"] / "sp500.csv", CFG["us"]["idx"] / "nikkei225.csv")}
for m in ("jp", "us"):
    P = load_panel(m)
    for k in ("close", "volume", "high", "low"):
        P[k].astype("float32").to_parquet(f"{out}/{k}_{m}.parquet")
    own, oth = (read_index(p) for p in IDX[m])
    pd.DataFrame({"own": own}).to_parquet(f"{out}/idx_own_{m}.parquet"); pd.DataFrame({"other": oth}).to_parquet(f"{out}/idx_other_{m}.parquet")
    codes = P["close"].columns
    if m == "jp":
        d = pd.read_csv(JP / "tickers" / "sectors.csv", dtype=str, encoding="utf-8-sig").drop_duplicates("code").set_index("code")["sector33"]
    else:
        d = pd.read_csv(US / "tickers" / "us_sectors.csv", dtype=str, encoding="utf-8-sig", keep_default_na=False).drop_duplicates("code").set_index("code")
        n = d["industry"].value_counts(); d = d["industry"].where(d["industry"].map(n) >= 8, d["sector"])
    pd.DataFrame({"code": codes, "sector": pd.Series(codes).map(d).fillna("").values}).to_csv(f"{out}/sector_{m}.csv", index=False)
    print(m, P["close"].shape, P["close"].index[-1].date(), "指数", own.index[-1].date(), oth.index[-1].date(), flush=True)
