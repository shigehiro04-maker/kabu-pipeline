"""AI予想（機械学習）のウォークフォワード検証。  python aip_ml_backtest.py jp|us
・LightGBM で「その日の全銘柄の真ん中より上がるか」（相対）と「上がるか」（絶対）を学習
・テスト年ごとに、それより前（予想期間ぶんの間をあける）だけで学習し直す
・出力 data/ai_yosou/bt_ml_<h>.parquet：date, code, p_rel, p_abs, fwd"""
import sys, time, gc
import numpy as np, pandas as pd, lightgbm as lgb
from aip_data import *

PARAM = dict(objective="binary", learning_rate=.04, num_leaves=31, min_data_in_leaf=2000, feature_fraction=.6,
             bagging_fraction=.6, bagging_freq=1, lambda_l2=20, max_bin=127, verbose=-1, seed=7, num_threads=7)
ROUNDS = 250
YEARS = range(2020, 2027)
STEP = 5   # 学習・検証とも5営業日おきの日付を使う


def build(m):
    t = time.time()
    P = load_panel(m); C = P["close"]
    X, liq = stock_features(m, P)
    M = market_features(m, C.index, C)
    Y = fwd_returns(C)
    traded = P["volume"] > 0
    print(m, C.shape, C.index[0].date(), C.index[-1].date(), f"{time.time()-t:.0f}s", flush=True)
    return C, X, M, Y, liq & traded


def rows(X, M, liq, didx, names, mnames):
    """選んだ日付の行を縦に積む"""
    mask = liq.values[didx] & np.isfinite(X["r60"].values[didx])
    A = np.empty((int(mask.sum()), len(names) + len(mnames)), dtype="float32")
    for j, k in enumerate(names):
        A[:, j] = X[k].values[didx][mask]
    di, ci = np.nonzero(mask)
    mv = M[mnames].values[didx]
    for j in range(len(mnames)):
        A[:, len(names) + j] = mv[di, j]
    return A, np.asarray(didx)[di], ci


if __name__ == "__main__":
    m = sys.argv[1]
    C, X, M, Y, liq = build(m)
    cal = C.index; names = list(X); mnames = list(M.columns)
    didx = np.arange(260, len(cal), STEP)
    A, D, S = rows(X, M, liq, didx, names, mnames)
    del X; gc.collect()
    print("行", A.shape, flush=True)
    yr = cal.year.values[D]
    nrel = len(names)
    for h in HORIZONS:
        fwd = Y[h].values[D, S]
        ok = np.isfinite(fwd)
        med = pd.Series(np.where(ok, fwd, np.nan)).groupby(D).transform("median").values
        yrel = (fwd > med).astype("int8"); yabs = (fwd > 0).astype("int8")
        res = []
        for y in YEARS:
            te = np.nonzero((yr == y) & ok)[0]
            if not len(te):
                continue
            first = D[te].min()
            tr = np.nonzero((D + h < first) & ok)[0]
            t = time.time()
            b1 = lgb.train(PARAM, lgb.Dataset(A[tr, :nrel], yrel[tr]), ROUNDS)
            b2 = lgb.train(PARAM, lgb.Dataset(A[tr], yabs[tr]), ROUNDS)
            res.append(pd.DataFrame(dict(date=cal[D[te]], code=C.columns.values[S[te]],
                                         p_rel=b1.predict(A[te, :nrel]).astype("float32"),
                                         p_abs=b2.predict(A[te]).astype("float32"), fwd=fwd[te])))
            print(h, y, len(tr), len(te), f"{time.time()-t:.0f}s", flush=True)
        pd.concat(res).to_parquet(out_dir(m) / f"bt_ml_{h}.parquet")
    print("完了", m, flush=True)
