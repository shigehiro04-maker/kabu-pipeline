"""AI予想（時系列AI Chronos）の検証と予測。専用の環境 ~/.cache/ai_yosou_venv で動かす。
  python aip_ts_backtest.py jp|us            過去の検証（4週おきの日付。bt_ml と同じ日付の中から）
  python aip_ts_backtest.py jp|us --latest   最新日の予測
  python aip_ts_backtest.py jp --speed       速さの確認
学習済みモデルをそのまま使う（こちらのデータでは学習しない）。入力は対数株価の直近 CTX 日。
出力 bt_ts_<h>.parquet：date, code, p_ts（上昇確率）, q10,q50,q90（対数の騰落率）, fwd"""
import sys, time, os
import numpy as np, pandas as pd, torch
from aip_data import *

MODEL = os.environ.get("TS_MODEL", "amazon/chronos-3-synth-mini")
CTX = 512
BATCH = 32
QS = [.05, .1, .2, .3, .4, .5, .6, .7, .8, .9, .95]


def load_model():
    from chronos import BaseChronosPipeline
    # クラウド（GitHub の Mac）は GPU が見えても Metal のコンパイルに失敗するので CPU（2026-12-22）
    dev = "mps" if torch.backends.mps.is_available() and not os.environ.get("TS_CPU") and not os.environ.get("KABU_CLOUD") else "cpu"
    if dev == "mps":   # Chronos-3 の1関数だけ float64 を使い、Mac の GPU では動かないので CPU で計算する
        import chronos.chronos3.text_layers as tl
        if not getattr(tl, "_mps_ok", False):
            f0 = tl.context_scale_features
            tl.context_scale_features = lambda c, sc: f0(c.cpu(), sc.cpu()).to(c.device)
            tl._mps_ok = True
    if dev == "cpu":
        torch.set_num_threads(os.cpu_count())
    return BaseChronosPipeline.from_pretrained(MODEL, device_map=dev), dev


def forecast(pipe, W):
    """重要：cross_learning=False。初期値の True では、まとめて渡した系列どうしが互いを見るので、
    同じ銘柄の別の時点を一緒に渡すと未来が漏れる（2026-12-21 に指数の検証で的中率87%になって判明）。
    W: 本数×CTX の対数株価（欠けは NaN）→ 本数×期間×分位 の対数騰落率"""
    base = W[:, -1:].copy()
    Z = W - base
    out = []
    for i in range(0, len(Z), BATCH):
        with torch.inference_mode():
            q, _ = pipe.predict_quantiles(torch.tensor(Z[i:i + BATCH, None, :] if "bolt" not in MODEL else Z[i:i + BATCH]),
                                          prediction_length=max(HORIZONS), quantile_levels=QS,
                                          batch_size=BATCH, cross_learning=False)
        q = torch.stack(list(q)) if isinstance(q, (list, tuple)) else q
        q = q.float().cpu().numpy().reshape(len(Z[i:i + BATCH]), -1, len(QS))
        out.append(q[:, [h - 1 for h in HORIZONS], :])
        if i % (BATCH * 16) == 0 and torch.backends.mps.is_available():
            torch.mps.empty_cache()   # Mac のメモリ（8GB）を使い切らないように毎回返す
    return np.sort(np.concatenate(out), axis=2)


def prob_up(Q):
    """分位点から P(騰落率>0)。分位の間は直線、外側は端の2点の傾きでのばし 2〜98% に収める"""
    qs = np.array(QS); p = np.empty(Q.shape[0])
    for i, q in enumerate(Q):
        if q[0] >= 0 or q[-1] <= 0:
            a, b, x, y = (q[0], q[1], qs[0], qs[1]) if q[0] >= 0 else (q[-2], q[-1], qs[-2], qs[-1])
            c = x + (0 - a) / max(b - a, 1e-9) * (y - x)
        else:
            c = np.interp(0, q, qs)
        p[i] = 1 - c
    return np.clip(p, .02, .98)


def windows(lc, i, sel):
    w = lc[max(0, i - CTX + 1):i + 1, sel].T
    if w.shape[1] < CTX:
        w = np.concatenate([np.full((w.shape[0], CTX - w.shape[1]), np.nan, "float32"), w], axis=1)
    return w.astype("float32")


if __name__ == "__main__":
    m = sys.argv[1]; mode = sys.argv[2] if len(sys.argv) > 2 else ""
    pipe, dev = load_model(); print(MODEL, dev, flush=True)
    if os.environ.get("AIP_PANEL"):   # クラウドでの比較用：固めた株価（close・volume の parquet）を使う（2026-12-23）
        PD = os.environ["AIP_PANEL"]; C = pd.read_parquet(f"{PD}/close_{m}.parquet"); V = pd.read_parquet(f"{PD}/volume_{m}.parquet")
    else:
        P = load_panel(m); C = P["close"]; V = P["volume"]
    lc = np.log(C).values.astype("float32")
    t20 = (C * V).rolling(20, min_periods=10).mean()
    liq = ((t20 >= CFG[m]["min_turn"]) & (C >= CFG[m]["min_price"]) & (V > 0)).values
    enough = np.isfinite(lc).cumsum(axis=0) >= 120
    if mode == "--speed":
        i = len(C) - 61; sel = np.nonzero(liq[i] & enough[i])[0][:1024]
        w = windows(lc, i, sel); t = time.time(); q = forecast(pipe, w)
        print(q.shape, f"{len(w)/(time.time()-t):.0f} 本/秒"); print(q[0]); print(prob_up(q[:, 2])[:10]); sys.exit()
    if mode == "--latest":
        i = len(C) - 1; sel = np.nonzero(np.isfinite(lc[i]) & (np.isfinite(lc).sum(axis=0) >= 60))[0]
        q = forecast(pipe, windows(lc, i, sel)); r = pd.DataFrame(dict(code=C.columns.values[sel]))
        for k, h in enumerate(HORIZONS):
            r[f"p{h}"] = prob_up(q[:, k]); r[f"lo{h}"], r[f"md{h}"], r[f"hi{h}"] = q[:, k, 1], q[:, k, 5], q[:, k, 9]
        r["date"] = C.index[i]; r.to_parquet(out_dir(m) / "latest_ts.parquet"); print(len(r), "銘柄"); sys.exit()
    didx = [i for i in np.arange(260, len(C), 5)[::4] if C.index[i].year >= 2020 and i < len(C) - 1]
    SH = os.environ.get("AIP_SHARD")   # "i/n"：日付を n 個に分けた i 番目だけ（クラウドで同時に計算するため）
    if SH:
        a, b = map(int, SH.split("/")); didx = didx[a::b]
    OUTD = Path(os.environ["AIP_OUT_DIR"]) if os.environ.get("AIP_OUT_DIR") else out_dir(m); TAG = os.environ.get("AIP_TAG", "")
    acc = {h: [] for h in HORIZONS}; t = time.time()
    for n, i in enumerate(didx):
        sel = np.nonzero(liq[i] & enough[i])[0]
        q = forecast(pipe, windows(lc, i, sel))
        for k, h in enumerate(HORIZONS):
            if i + h >= len(C):
                continue
            acc[h].append(pd.DataFrame(dict(date=C.index[i], code=C.columns.values[sel], p_ts=prob_up(q[:, k]).astype("float32"),
                                            q10=q[:, k, 1], q50=q[:, k, 5], q90=q[:, k, 9], fwd=lc[i + h, sel] - lc[i, sel])))
        if n % 10 == 0:
            print(n, len(didx), C.index[i].date(), len(sel), f"{time.time()-t:.0f}s", flush=True)
    for h in HORIZONS:
        r = pd.concat(acc[h]); r[np.isfinite(r["fwd"])].to_parquet(OUTD / f"bt_ts{TAG}_{h}.parquet")
    print("完了", m, flush=True)
