"""深層学習の比較で採用したモデル（model.json）の検証結果を bt_ml_<h>.parquet に反映する。 python aip_dl_adopt.py jp|us
LightGBM のときの結果は bt_lgb_<h>.parquet に残す。比較は 2021年〜なので、それより前の行は使わない。"""
import sys, json, shutil
import pandas as pd
from aip_data import *

m = sys.argv[1]; O = out_dir(m); MD = json.load(open(HERE / "model.json"))[m]; BLOCK = {1: "short", 5: "short", 20: "long", 60: "long"}
COL = {"LightGBMとMLPの平均": "LightGBMとMLPの平均", "1次元CNN": "1次元CNNに置き換え"}
for h in HORIZONS:
    k = MD[BLOCK[h]]
    if k == "LightGBM": print(m, h, "LightGBM のまま"); continue
    src = O / f"bt_lgb_{h}.parquet"
    if not src.exists(): shutil.copy2(O / f"bt_ml_{h}.parquet", src)
    r = pd.read_parquet(O / f"dl_{h}.parquet")
    o = pd.DataFrame(dict(date=r["date"], code=r["code"], p_rel=r[COL[k]].astype(float), p_abs=.5, fwd=r["fwd"]))
    o.to_parquet(O / f"bt_ml_{h}.parquet"); print(m, h, k, len(o), o["date"].min().date(), o["date"].max().date())
