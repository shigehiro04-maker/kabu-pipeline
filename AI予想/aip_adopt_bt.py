"""採用した材料での検証結果を、画面の成績・確率の直し方の元になる bt_ml_<h>.parquet に反映する。 python aip_adopt_bt.py jp|us
株価だけの元の結果は bt_price_<h>.parquet に残す。年によって使えた材料が違うので「その時点で使えた材料」での成績になる。"""
import sys, json, shutil
import pandas as pd
from aip_data import *

m = sys.argv[1]; O = out_dir(m); AD = json.load(open(HERE / "adopt.json"))[m]; BLOCK = {1: "short", 5: "short", 20: "long", 60: "long"}
B_ONLY = {"決算", "需給"} if m == "jp" else set()
lab = lambda g, n: "株価だけ" if not g else "＋全部" if n > 1 and len(g) == n else "＋" + "＋".join(g)
for h in HORIZONS:
    src = O / f"bt_price_{h}.parquet"
    if not src.exists(): shutil.copy2(O / f"bt_ml_{h}.parquet", src)
    r = pd.read_parquet(src); g = AD.get(BLOCK[h], []); a = [x for x in g if x not in B_ONLY]; b = [x for x in g if x in B_ONLY]
    A = pd.read_parquet(O / f"ext_A_{h}.parquet"); nA = len([c for c in A.columns if c.startswith("＋") and c != "＋全部"]); parts = [r[r["date"] < A["date"].min()]]
    A = A.assign(p_rel=A[lab(a, nA)])[["date", "code", "p_rel", "fwd"]]
    if b:
        q = pd.read_parquet(O / f"ext_B_{h}.parquet"); q = q.assign(p_rel=q["＋" + "＋".join(b)])[["date", "code", "p_rel", "fwd"]]; A = A[A["date"] < q["date"].min()]; parts += [A, q]
    else: parts.append(A)
    o = pd.concat(parts); o["p_abs"] = o["p_abs"].fillna(.5); o.to_parquet(O / f"bt_ml_{h}.parquet"); print(m, h, g or "株価だけ", len(o), o["date"].min().date(), o["date"].max().date())
