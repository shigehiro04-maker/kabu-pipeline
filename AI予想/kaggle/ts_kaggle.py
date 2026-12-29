"""Kaggle の GPU で時系列AI（Chronos-3 synth）を動かす（2026-12-24）。kaggle_ts.yml が CONFIG を書き換えて送る。
mode="probe"：1日分・512銘柄で、モデルと材料の組み合わせごとの速さを測る。
mode="run"：検証（aip_ts_backtest.py と同じ日付・同じ銘柄の選び方）。shard で日付を分ける。frac<1 なら決まった種で銘柄を間引く。
材料（共変量。どれもその日の引けまでに分かる値だけ）：
  mkt＝自国の指数、oth＝相手国の指数（東証は「その日より前の米国の終値」、米国は「その日までの日本の終値」）、
  sec＝同じ業種の売買が十分な銘柄の平均の値動き（累積）、turn＝売買代金（対数）、rng＝日中の値幅（対数）。
重要：cross_learning=False（True だと一緒に渡した系列どうしが参照し合い、未来が漏れる）。"""
import os, sys, json, time, glob, subprocess
CONFIG = json.loads('''__CONFIG__''')
if CONFIG.get("stamp") and not glob.glob(f"/kaggle/input/**/stamp_{CONFIG['stamp']}.txt", recursive=True) and not os.environ.get("KDATA"):   # 毎日の予想：今日のデータか確かめる
    print("データが今日のものではありません", flush=True); sys.exit(1)
if CONFIG["mode"] == "latest":   # 毎日の予想は30分で必ず終わる（止まったまま無料枠を使い続けないように。2026-12-29）
    import threading; _w = threading.Timer(1800, lambda: (print("30分を過ぎたので終わります", flush=True), os._exit(1))); _w.daemon = True; _w.start()
if not os.environ.get("SKIP_PIP"): subprocess.run([sys.executable, "-m", "pip", "install", "-q", "chronos-forecasting==3.0.0"], check=True)
NG = int(os.environ.get("KNGPU", "0") or 0)
if CONFIG["mode"] in ("run", "latest") and not os.environ.get("CHILD") and NG == 0:
    import torch as _t; NG = _t.cuda.device_count()
    if NG > 1:   # GPU ごとに子のプロセスを起動して、日付を分けて計算する（2026-12-24）
        me = os.path.abspath(__file__) if "__file__" in globals() else sys.argv[0]
        src = open(me, encoding="utf-8").read() if os.path.exists(me) else None
        ps = [subprocess.Popen([sys.executable, me], env={**os.environ, "CHILD": str(g), "CUDA_VISIBLE_DEVICES": str(g), "SKIP_PIP": "1", "KNGPU": str(NG)}) for g in range(NG)]
        rc = [p.wait() for p in ps]; print("子のプロセス", rc, flush=True)
        import glob as _g, pandas as _pd, json as _j
        out = os.environ.get("KOUT", "/kaggle/working"); res = {}
        for f in sorted(_g.glob(f"{out}/bt_ts_*_g0.parquet")):
            parts = sorted(_g.glob(f.replace("_g0.parquet", "_g*.parquet")))
            _pd.concat([_pd.read_parquet(x) for x in parts]).to_parquet(f.replace("_g0.parquet", ".parquet")); [os.remove(x) for x in parts]
        for f in _g.glob(f"{out}/result_g*.json"): res.update(_j.load(open(f))); os.remove(f)
        if all(x == 0 for x in rc) and CONFIG.get("stamp"): res["stamp"] = CONFIG["stamp"]
        _j.dump(res, open(f"{out}/result.json", "w"), indent=1); print("完了（まとめ）", res, flush=True); sys.exit(0 if all(x == 0 for x in rc) else 1)
import numpy as np, pandas as pd, torch
from chronos import BaseChronosPipeline
CHILD = os.environ.get("CHILD")

D = os.environ.get("KDATA") or os.path.dirname(glob.glob("/kaggle/input/**/close_*.parquet", recursive=True)[0]); OUT = os.environ.get("KOUT", "/kaggle/working")
DEV = os.environ.get("KDEV", "cuda"); sync = (lambda: torch.cuda.synchronize()) if DEV == "cuda" else (lambda: None)
CTX, BATCH, HZ = 512, CONFIG.get("batch", 64), [1, 5, 20, 60]
QS = [.05, .1, .2, .3, .4, .5, .6, .7, .8, .9, .95]
MIN_TURN = {"jp": 5e7, "us": 1e6}; MIN_PRICE = {"jp": 0, "us": 1.0}
print("torch", torch.__version__, torch.cuda.is_available(), torch.cuda.device_count(), "データ", D, flush=True)


def prob_up(Q):
    qs = np.array(QS); p = np.empty(Q.shape[0])
    for i, q in enumerate(Q):
        if q[0] >= 0 or q[-1] <= 0:
            a, b, x, y = (q[0], q[1], qs[0], qs[1]) if q[0] >= 0 else (q[-2], q[-1], qs[-2], qs[-1])
            c = x + (0 - a) / max(b - a, 1e-9) * (y - x)
        else:
            c = np.interp(0, q, qs)
        p[i] = 1 - c
    return np.clip(p, .02, .98)


def load(m):
    C, V, H, L = (pd.read_parquet(f"{D}/{k}_{m}.parquet") for k in ("close", "volume", "high", "low"))
    cal = C.index; lc = np.log(C).values.astype("float32")
    own = np.log(pd.read_parquet(f"{D}/idx_own_{m}.parquet")["own"]); oth = np.log(pd.read_parquet(f"{D}/idx_other_{m}.parquet")["other"])
    mkt = own.reindex(cal, method="ffill").values.astype("float32")
    if m == "jp":   # 米国の終値は「その日より前」の日付のものだけ（その日の米国の引けは東証の引けの後）
        oth.index = oth.index + pd.Timedelta(days=1)
    other = oth.reindex(cal, method="ffill").values.astype("float32")
    t20 = (C * V).rolling(20, min_periods=10).mean()
    liq = ((t20 >= MIN_TURN[m]) & (C >= MIN_PRICE[m]) & (V > 0)).values
    sec = pd.read_csv(f"{D}/sector_{m}.csv", dtype=str, keep_default_na=False).set_index("code")["sector"].reindex(C.columns).fillna("").values
    r = np.clip(np.diff(lc, axis=0, prepend=np.nan), -.5, .5); rl = np.where(liq, r, np.nan); S = {}
    for g in np.unique(sec):
        if not g: continue
        with np.errstate(all="ignore"): x = np.nanmean(rl[:, sec == g], axis=1)
        S[g] = np.cumsum(np.nan_to_num(x)).astype("float32")
    sc = np.stack([S.get(g, np.full(len(cal), np.nan, "float32")) for g in sec], axis=1)
    turn = np.log(np.maximum(np.nan_to_num((C * V).values), 1)).astype("float32"); turn[~np.isfinite(lc)] = np.nan
    rng = np.log(np.maximum(H.values / L.values, 1)).astype("float32")
    enough = np.isfinite(lc).cumsum(axis=0) >= 120
    return C, lc, liq, enough, mkt, other, sc, turn, rng


def win(a, i):   # 日付×銘柄（2次元）または日付（1次元）の直近 CTX 日
    w = a[max(0, i - CTX + 1):i + 1]
    pad = CTX - len(w)
    if pad: w = np.concatenate([np.full((pad,) + w.shape[1:], np.nan, "float32"), w])
    return w


def items(dat, i, sel, cov):
    C, lc, liq, enough, mkt, other, sc, turn, rng = dat
    T = win(lc, i)[:, sel]; T = (T - T[-1]).T
    if not cov: return [t for t in T]
    mk, ot = win(mkt, i), win(other, i); S = win(sc, i)[:, sel]; TU = win(turn, i)[:, sel].T; RG = win(rng, i)[:, sel].T
    mk = mk - mk[-1]; ot = ot - ot[-1]; S = (S - S[-1]).T
    return [{"target": T[k], "past_covariates": {"mkt": mk, "oth": ot, "sec": S[k], "turn": TU[k], "rng": RG[k]}} for k in range(len(sel))]


def forecast(pipe, X):
    out = []
    for j in range(0, len(X), BATCH):
        with torch.inference_mode():
            q, _ = pipe.predict_quantiles(X[j:j + BATCH], prediction_length=max(HZ), quantile_levels=QS, batch_size=CONFIG.get("inner", BATCH * 6), cross_learning=False)
        q = torch.stack([x[0] if x.dim() == 3 else x for x in q]).float().cpu().numpy()
        out.append(q[:, [h - 1 for h in HZ], :])
    return np.sort(np.concatenate(out), axis=2)


def dates(C):
    return [i for i in np.arange(260, len(C), 5)[::4] if C.index[i].year >= 2020 and i < len(C) - 1]


res = {}
for spec in CONFIG["variants"]:   # 例 {"model": "amazon/chronos-3-synth-base", "cov": true, "tag": "base_cov"}
    t0 = time.time(); pipe = BaseChronosPipeline.from_pretrained(spec["model"], device_map=DEV); print("読み込み", spec["model"], f"{time.time()-t0:.0f}s", flush=True)
    for m in CONFIG["markets"]:
        dat = load(m); C, lc, liq, enough = dat[:4]; ds = dates(C)
        if CONFIG["mode"] == "probe":
            i = ds[-3]; sel = np.nonzero(liq[i] & enough[i])[0][:512]; X = items(dat, i, sel, spec["cov"])
            forecast(pipe, X[:BATCH]); sync(); t = time.time(); q = forecast(pipe, X); sync(); dt = time.time() - t
            res[f"{spec['tag']}_{m}"] = dict(per_sec=len(X) / dt, n=len(X), p20=float(np.mean(prob_up(q[:, 2]) > .5)), q90_60=float(np.median(q[:, 3, 9])),
                                             gpu_mem_gb=torch.cuda.max_memory_allocated() / 1e9 if DEV == "cuda" else 0)
            print(spec["tag"], m, f"{len(X) / dt:.1f} 本/秒", res[f"{spec['tag']}_{m}"], flush=True); continue
        if CONFIG["mode"] == "latest":   # 最新日だけ（aip_band3_daily.py。2026-12-25）
            i = len(C) - 1; sel = np.nonzero(liq[i] & enough[i])[0]; suf = f"_g{CHILD}" if CHILD is not None else ""
            if CHILD is not None: sel = sel[int(CHILD)::NG]
            t = time.time(); q = forecast(pipe, items(dat, i, sel, spec["cov"])); r = dict(date=C.index[i], code=C.columns.values[sel])
            for k, h in enumerate(HZ): r[f"q10_{h}"], r[f"q50_{h}"], r[f"q90_{h}"] = q[:, k, 1], q[:, k, 5], q[:, k, 9]
            pd.DataFrame(r).to_parquet(f"{OUT}/bt_ts_{spec['tag']}_{m}{suf}.parquet"); res[f"{spec['tag']}_{m}{suf}"] = dict(sec=time.time() - t, rows=len(sel)); print(m, C.index[i].date(), len(sel), f"{time.time() - t:.0f}s", flush=True); continue
        a, b = map(int, CONFIG["shard"].split("/")); ds = ds[a::b]
        if CHILD is not None: ds = ds[int(CHILD)::NG]
        acc = {h: [] for h in HZ}; t = time.time(); suf = f"_g{CHILD}" if CHILD is not None else ""
        for n, i in enumerate(ds):
            sel = np.nonzero(liq[i] & enough[i])[0]
            if CONFIG.get("frac", 1) < 1:   # 決まった種で銘柄を間引く（全部のモデルで同じ銘柄）
                rs = np.random.RandomState(int(C.index[i].strftime("%Y%m%d"))); pick = np.sort(rs.choice(sel, int(len(sel) * CONFIG["frac"]), replace=False))
                sel = np.setdiff1d(sel, pick) if CONFIG.get("rest") else pick   # rest＝選ばれなかった残りの銘柄（PREREG_予想の幅3.md）
            q = forecast(pipe, items(dat, i, sel, spec["cov"]))
            for k, h in enumerate(HZ):
                if i + h >= len(C): continue
                acc[h].append(pd.DataFrame(dict(date=C.index[i], code=C.columns.values[sel], p_ts=prob_up(q[:, k]).astype("float32"),
                                                q10=q[:, k, 1], q50=q[:, k, 5], q90=q[:, k, 9], fwd=lc[i + h, sel] - lc[i, sel])))
            print(spec["tag"], m, n, len(ds), C.index[i].date(), len(sel), f"{time.time() - t:.0f}s", flush=True)
        for h in HZ:
            r = pd.concat(acc[h]); r[np.isfinite(r["fwd"])].to_parquet(f"{OUT}/bt_ts_{spec['tag']}_{m}_{h}{suf}.parquet")
        res[f"{spec['tag']}_{m}{suf}"] = dict(sec=time.time() - t, dates=len(ds), rows=int(sum(len(x) for x in acc[1])))
    del pipe
    if DEV == "cuda": torch.cuda.empty_cache()
if CHILD is None and CONFIG.get("stamp"): res["stamp"] = CONFIG["stamp"]
json.dump(res, open(f"{OUT}/result{'_g' + CHILD if CHILD is not None else ''}.json", "w"), indent=1); print("完了", res, flush=True)
