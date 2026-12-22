"""AI予想（機械学習）：本番の学習と、最新日の予想。
  python aip_predict.py jp|us --train     全期間で学習し直す（月1回。モデルは data/ai_yosou/models/）
  python aip_predict.py jp|us             最新日の予想（学習なし・直近の株価だけ読む）→ latest_ml.parquet
上昇確率の作り方：
  1) LightGBM が「その日の全銘柄の真ん中より上がる確率」p_rel を出す（検証で効いていたのはこの相対の部分だけ。
     市場全体の向きを当てる学習は、検証で過去の上昇率を使うより悪かったので使わない）
  2) 検証期間の「学習に使っていない予想」と結果の関係から、p_rel を上昇確率 p_up に直す（20組の実績をつなぐ）
  3) 値幅は、その銘柄の荒さ（60日）× 検証期間の実際の散らばり（p_rel の5区分ごと）
深層学習（model.json）：東証は短期を「LightGBMとMLPの平均」（日ごとの順位の平均）、長期を「1次元CNN」（直近120日の値動きだけ）に
  2026-12-22 から切り替え（PREREG_深層学習.md の比較で合格）。その場合 p_rel はそのモデルの値で、bt_ml_<h> も同じモデルの検証結果"""
import sys, json, gc, time, datetime as dt
from pathlib import Path
MODEL = json.load(open(Path(__file__).with_name("model.json")))
# 深層学習（torch）は別の起動で動かす：Mac では lightgbm と torch を同じプログラムで使うと止まる・落ちる（2026-12-22）。
#   --train-nn（学習）・--nn（最新日の予想 → latest_nn.parquet）のときだけ torch を読み込み、lightgbm の学習・予想はしない。
NN = any(a in sys.argv for a in ("--train-nn", "--nn"))
if NN:
    import torch, aip_nn
SEG_NAMES = ["値動きの形（直近1週間）", "値動きの形（2〜4週間前）", "値動きの形（1〜3か月前）", "値動きの形（3〜6か月前）"]
import numpy as np, pandas as pd, lightgbm as lgb
from aip_data import *
from aip_ml_backtest import PARAM, ROUNDS, build, rows
from aip_extra import features, JA2

GROUP = {"勢い（1〜2週間）": ["r2", "r5", "r10", "k_r5", "rsi14", "ma25", "k_ma25"], "直近の1日": ["r1", "k_r1", "gap", "pos"],
         "1〜3か月の流れ": ["r20", "r60", "k_r20", "k_r60", "ma75"], "半年〜1年の流れ": ["r120", "r250", "k_r250", "ma200"],
         "高値・安値からの位置": ["hi250", "lo250"], "値動きの荒さ": ["vol20", "vol60", "volr", "k_vol60", "rng20", "max20"],
         "出来高": ["volr5", "vshock", "k_volr5"], "売買代金の大きさ": ["turn20", "k_turn20"]}
ADOPT = json.load(open(HERE / "adopt.json"))   # 検証で良くなった材料だけ（aip_ext_backtest.py の結果で決める）


BLOCK = {1: "short", 5: "short", 20: "long", 60: "long"}


def extra_cols(m, C, V, D, S):
    """採用した材料の列。返り値は 名前の一覧・行列・{まとまり: 列名}"""
    want = sorted({g for b in ADOPT[m].values() for g in b})
    G = features(m, C, D, S, V, want) if want else {}; G = {g: G[g] for g in want}; n = [k for f in G.values() for k in f]
    A = np.stack([v for f in G.values() for v in f.values()], axis=1) if n else np.empty((len(D), 0), "float32")
    return n, A, {g: list(f) for g, f in G.items()}


logit = lambda p: np.log(np.clip(p, .01, .99) / (1 - np.clip(p, .01, .99)))
sig = lambda x: 1 / (1 + np.exp(-x))


def fit_logit(x, y, it=30):
    X = np.c_[np.ones(len(x)), x]; b = np.zeros(2)
    for _ in range(it):
        p = sig(X @ b); g = X.T @ (y - p); H = (X * (p * (1 - p))[:, None]).T @ X
        b += np.linalg.solve(H, g)
    return b


def fit_iso(p, y, k=20):
    """予想の値 → 実際に上がった割合。20等分した組の実績を、下がらない並びにそろえて直線でつなぐ。
    いちばん上・下の組の実績より外の確率は出さない（1次式だと上位が実績より強気に出たため。2026-12-21）"""
    o = np.argsort(p, kind="stable"); X = [b.mean() for b in np.array_split(p[o], k)]; v = []
    for b in np.array_split(y[o], k):
        v.append([b.mean(), 1])
        while len(v) > 1 and v[-2][0] >= v[-1][0]:
            a, n = v.pop(); c, q = v.pop(); v.append([(a * n + c * q) / (n + q), n + q])
    return [round(float(x), 5) for x in X], [round(float(a), 5) for a, n in v for _ in range(n)]


def calib_tables(m, vol):
    """検証の予想（学習に使っていない年）から、p_rel→上昇確率 と 値幅の倍率を作る"""
    K = {}
    for h in HORIZONS:
        r = pd.read_parquet(out_dir(m) / f"bt_ml_{h}.parquet")
        v = vol.stack().rename("v"); v.index.names = ["date", "code"]
        r = r.merge(v.reset_index(), on=["date", "code"], how="left")
        xy = fit_iso(r["p_rel"].values.astype(float), (r["fwd"] > 0).values.astype(float))
        z = r["fwd"] / (r["v"] * np.sqrt(h)); edges = r["p_rel"].quantile([.2, .4, .6, .8]).tolist()
        g = np.digitize(r["p_rel"], edges)
        qz = [z[(g == k) & np.isfinite(z)].quantile([.1, .5, .9]).round(4).tolist() for k in range(5)]
        K[h] = dict(x=xy[0], y=xy[1], edges=edges, z=qz, base=float((r["fwd"] > 0).mean()))
    return K


def train(m):
    V = load_panel(m)["volume"] if any(ADOPT[m].values()) else None
    C, X, M, Y, liq = build(m)
    names = list(X); md = out_dir(m) / "models"; md.mkdir(exist_ok=True)
    K = calib_tables(m, X["vol60"])
    didx = np.arange(260, len(C), 5)
    A, D, S = rows(X, M, liq, didx, names, []); del X; gc.collect()
    n2, A2, g2 = extra_cols(m, C, V, D, S); A = np.concatenate([A, A2], axis=1); del A2
    allc = names + n2; use = {h: names + [c for g in ADOPT[m].get(BLOCK[h], []) for c in g2[g]] for h in HORIZONS}
    GR = {**GROUP, **{JA2[g]: c for g, c in g2.items()}}
    if "1次元CNN" in MODEL.get(m, {}).values():
        GR.update({k: [] for k in SEG_NAMES})
    for h in HORIZONS:
        ix = [allc.index(c) for c in use[h]]; f = Y[h].values[D, S]; ok = np.isfinite(f); kind = MODEL.get(m, {}).get(BLOCK[h], "LightGBM")
        med = pd.Series(np.where(ok, f, np.nan)).groupby(D).transform("median").values; y = (f[ok] > med[ok]).astype("int8")
        if kind != "1次元CNN":
            lgb.train(PARAM, lgb.Dataset(A[np.ix_(ok, ix)], y), ROUNDS).save_model(str(md / f"ml_{h}.txt"))
    json.dump(dict(names=names, ext=n2, use=use, groups=GR, model={h: MODEL.get(m, {}).get(BLOCK[h], "LightGBM") for h in HORIZONS}, calib=K, trained=str(C.index[-1].date()), rows=int(len(A))), open(md / "meta.json", "w"), ensure_ascii=False)
    print("学習", m, A.shape, C.index[-1].date())


def train_nn(m):
    """深層学習の学習（model.json で使う期間だけ）。行と材料は LightGBM の学習と同じ"""
    kinds = {h: MODEL.get(m, {}).get(BLOCK[h], "LightGBM") for h in HORIZONS}
    if all(k == "LightGBM" for k in kinds.values()): return
    V = load_panel(m)["volume"] if any(ADOPT[m].values()) else None
    C, X, M, Y, liq = build(m); names = list(X); md = out_dir(m) / "models"
    A, D, S = rows(X, M, liq, np.arange(260, len(C), 5), names, []); del X; gc.collect()
    n2, A2, g2 = extra_cols(m, C, V, D, S); A = np.concatenate([A, A2], axis=1); del A2
    allc = names + n2; use = {h: names + [c for g in ADOPT[m].get(BLOCK[h], []) for c in g2[g]] for h in HORIZONS}
    rx = aip_nn.rel_returns(C, liq) if "1次元CNN" in kinds.values() else None
    for h, kind in kinds.items():
        if kind == "LightGBM": continue
        ix = [allc.index(c) for c in use[h]]; f = Y[h].values[D, S]; ok = np.isfinite(f); t = time.time()
        med = pd.Series(np.where(ok, f, np.nan)).groupby(D).transform("median").values; y = (f[ok] > med[ok]).astype("int8")
        if kind == "LightGBMとMLPの平均":
            R = aip_nn.rank_rows(A[:, ix], D)[ok]
            for sd in (1, 2, 3):
                torch.save(aip_nn.fit(aip_nn.MLP(len(ix)), R, y, 8, sd).state_dict(), md / f"mlp_{h}_{sd}.pt")
            del R
        else:
            torch.save(aip_nn.fit(aip_nn.CNN(), aip_nn.seqs(rx, D[ok], S[ok]), y, 6, 1).state_dict(), md / f"cnn_{h}.pt")
        print("深層学習の学習", m, h, kind, f"{time.time()-t:.0f}s", flush=True); gc.collect()


def prep(m):
    md = out_dir(m) / "models"; meta = json.load(open(md / "meta.json"))
    P = load_panel(m); CF, VF = P["close"], P["volume"]
    P = {k: v.iloc[-420:] for k, v in P.items()}
    X, liq = stock_features(m, P); C = P["close"]
    last = {k: v.iloc[-1] for k, v in X.items()}
    A = pd.DataFrame(last)[meta["names"]]
    keep = C.iloc[-1].notna() & A["r20"].notna()
    if meta.get("ext"):
        n2, A2, _ = extra_cols(m, CF, VF, np.full(CF.shape[1], len(CF) - 1), np.arange(CF.shape[1]))
        A = A.join(pd.DataFrame(A2, index=CF.columns, columns=n2))
    names, GR = meta["names"] + meta.get("ext", []), meta.get("groups", GROUP); A = A[names]
    A = A[keep]; out = pd.DataFrame(index=A.index)
    out["date"] = C.index[-1]; out["close"] = C.iloc[-1][A.index]
    out["liquid"] = (liq.iloc[-1] & (P["volume"].iloc[-1] > 0))[A.index]; out["short"] = A["r60"].isna()
    return md, meta, A, out, C, liq, P, names, GR


def predict_nn(m):
    """深層学習だけの最新日の予想 → latest_nn.parquet（MLP の上昇の見込み、1次元CNN の見込みと期間ごとの根拠）"""
    if all(v == "LightGBM" for v in MODEL.get(m, {}).values()): return
    md, meta, A, out, C, liq, P, names, GR = prep(m); base = (out["liquid"] & ~out["short"]).values; o = pd.DataFrame(index=A.index); Q = None
    for h in HORIZONS:
        kind = meta.get("model", {}).get(str(h), "LightGBM"); u = meta.get("use", {}).get(str(h), names)
        if kind == "LightGBMとMLPの平均":
            R = aip_nn.rank_last(A[u].values, base); lg = []
            for sd in (1, 2, 3):
                net = aip_nn.MLP(len(u)); net.load_state_dict(torch.load(md / f"mlp_{h}_{sd}.pt")); net.eval(); lg.append(sig(aip_nn.logits(net, R)))
            o[f"mlp{h}"] = np.mean(lg, axis=0)
        elif kind == "1次元CNN":
            if Q is None:
                rx = aip_nn.rel_returns(C.iloc[-(aip_nn.SEQ + 1):], liq.iloc[-(aip_nn.SEQ + 1):])[1:]
                Q = np.ascontiguousarray(rx[:, [C.columns.get_loc(c) for c in A.index]].T).astype("float16")
            net = aip_nn.CNN(); net.load_state_dict(torch.load(md / f"cnn_{h}.pt")); net.eval()
            o[f"cnn{h}"] = sig(aip_nn.logits(net, Q)); sg = aip_nn.occlusion(net, Q)
            for q in range(sg.shape[1]): o[f"s{h}_{q}"] = sg[:, q]
    o["date"] = C.index[-1]; o.index.name = "code"; o.reset_index().to_parquet(out_dir(m) / "latest_nn.parquet"); print("深層学習の予想", m, o.shape, C.index[-1].date())


def predict(m):
    md, meta, A, out, C, liq, P, names, GR = prep(m)
    vol = A["vol60"].fillna(A["vol20"]); gi = None; base = (out["liquid"] & ~out["short"]).values; NNo = None
    if any(v != "LightGBM" for v in meta.get("model", {}).values()):
        NNo = pd.read_parquet(out_dir(m) / "latest_nn.parquet").set_index("code")
        if NNo["date"].iloc[0] != C.index[-1]: raise SystemExit(f"latest_nn.parquet の日付 {NNo['date'].iloc[0].date()} が株価 {C.index[-1].date()} と違います（--nn を先に）")
        NNo = NNo.reindex(A.index)
    for h in HORIZONS:
        k = meta["calib"][str(h)]; kind = meta.get("model", {}).get(str(h), "LightGBM"); u = meta.get("use", {}).get(str(h), names); seg = None
        if kind == "1次元CNN":
            raw = NNo[f"cnn{h}"].values; seg = NNo[[f"s{h}_{q}" for q in range(len(SEG_NAMES))]].values; ct = np.zeros((len(A), len(u) + 1))
        else:
            b = lgb.Booster(model_file=str(md / f"ml_{h}.txt")); ct = b.predict(A[u].values, pred_contrib=True); raw = sig(ct.sum(axis=1))
        if kind == "LightGBMとMLPの平均":   # 日ごとの順位の平均（検証と同じ。売買が十分な銘柄の中の順位）
            X2 = np.c_[raw, NNo[f"mlp{h}"].values]; pc = np.zeros(X2.shape)
            for j in range(2):
                ref = np.sort(X2[base, j]); pc[:, j] = (np.searchsorted(ref, X2[:, j], "left") + np.searchsorted(ref, X2[:, j], "right")) / 2 / len(ref)
            raw = pc.mean(axis=1)
        out[f"rel{h}"] = raw; out[f"p{h}"] = np.interp(raw, k["x"], k["y"])
        g = np.digitize(raw, k["edges"]); z = np.array(k["z"])[g]
        s = (vol * np.sqrt(h)).values
        out[f"lo{h}"], out[f"md{h}"], out[f"hi{h}"] = z[:, 0] * s, z[:, 1] * s, z[:, 2] * s
        gi = {g: [u.index(c) for c in cs if c in u] for g, cs in GR.items()}; G = np.stack([ct[:, ix].sum(axis=1) if ix else np.zeros(len(ct)) for ix in gi.values()], axis=1)
        if seg is not None:
            for q, nm in enumerate(SEG_NAMES):
                G[:, list(gi).index(nm)] = seg[:, q]
        for j, nm in enumerate(gi):
            out[f"c{h}_{j}"] = G[:, j].astype("float32")
        out[f"rk{h}"] = pd.Series(np.where(out["liquid"], raw, np.nan), index=out.index).rank(ascending=False)
    out.index.name = "code"; out.reset_index().to_parquet(out_dir(m) / "latest_ml.parquet")
    print("予想", m, len(out), int(out["liquid"].sum()), C.index[-1].date())


if __name__ == "__main__":
    m = sys.argv[1]
    if "--train" in sys.argv:
        train(m)
    if "--train-nn" in sys.argv:
        train_nn(m)
    if "--nn" in sys.argv:
        predict_nn(m)
    if any(a in sys.argv for a in ("--train", "--train-nn", "--nn")): sys.exit()
    if "--calib" in sys.argv:   # 確率と値幅の直し方だけ作り直す
        C = load_panel(m)["close"]; v = np.log(C).diff().clip(-.7, .7).rolling(60, min_periods=48).std()
        f = out_dir(m) / "models" / "meta.json"; J = json.load(open(f)); J["calib"] = calib_tables(m, v); json.dump(J, open(f, "w"), ensure_ascii=False)
    predict(m)
