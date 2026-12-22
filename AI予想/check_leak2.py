"""足した材料の先読みの確認：ある日より後の株価を消しても、その日の材料が変わらないか。 python check_leak2.py jp|us"""
import sys, numpy as np
from aip_data import *
from aip_extra import features
m = sys.argv[1]; P = load_panel(m, {f.stem for f in sorted((CFG[m]["base"] / "data/prices").glob("*.csv"))[::5]}); C, V = P["close"], P["volume"]; bad = 0
for cut in (1700, 2100, 2450):
    n = C.shape[1]; D, S = np.full(n, cut), np.arange(n); a = features(m, C, D, S, V); b = features(m, C.iloc[:cut + 1], D, S, V.iloc[:cut + 1])
    for g in a:
        for k in a[g]:
            ok = np.allclose(a[g][k], b[g][k], rtol=3e-3, atol=3e-3, equal_nan=True); bad += not ok
            if not ok: print("不一致", C.index[cut].date(), g, k, int((~np.isclose(a[g][k], b[g][k], rtol=3e-3, atol=3e-3, equal_nan=True)).sum()))
    print(C.index[cut].date(), sum(len(f) for f in a.values()), "項目")
print("結果:", "先読みなし" if not bad else f"{bad} 件の不一致")
