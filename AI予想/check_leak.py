"""先読みの確認。 python check_leak.py jp|us
ある日より後の株価を消しても、その日の材料（特徴量）が変わらないことを確かめる。時系列AIは「1本だけ」と「まとめて」で予測が同じかを aip_ts_backtest.py の cross_learning=False で担保。"""
import sys, numpy as np, pandas as pd
from aip_data import *
m = sys.argv[1]
codes = {f.stem for f in sorted((CFG[m]["base"] / "data" / "prices").glob("*.csv"))[::9]}
P = load_panel(m, codes); bad = 0
for cut in (900, 1500, 2200):
    d = P["close"].index[cut]; Q = {k: v.iloc[:cut + 1] for k, v in P.items()}
    a, la = stock_features(m, P); b, lb = stock_features(m, Q)
    for k in a:
        x, y = a[k].iloc[cut].values, b[k].iloc[-1].values
        # rolling の丸め誤差（約1e-4 以下）は許す
        if not np.allclose(x, y, rtol=2e-3, atol=2e-3, equal_nan=True):
            bad += 1; print("不一致", d.date(), k, np.nanmax(np.abs(x - y)))
    print(d.date(), "材料", len(a), "項目・", len(codes), "銘柄 → 一致" if not bad else "→ 不一致あり")
    f = fwd_returns(P["close"])[20].iloc[cut]; g = np.log(P["close"].iloc[cut + 20] / P["close"].iloc[cut])
    assert np.allclose(f, g, atol=1e-5, equal_nan=True)
print("結果:", "先読みなし" if not bad else f"{bad} 件の不一致")
