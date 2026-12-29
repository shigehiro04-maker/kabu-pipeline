"""1か月・3か月先の値幅（時系列AI）を、材料つきの Chronos-3 synth base で作った長さに替える（PREREG_予想の幅3.md で合格した市場・期間だけ。2026-12-25、利用者の了承）。
  python aip_band3_daily.py jp|us run     最新日のデータを Kaggle の非公開データに置き、無料 GPU で計算して結果を data/ai_yosou/band3_raw.parquet に取る（10分前後）
  python aip_band3_daily.py jp|us apply   latest_ts.parquet の下の端・上の端を替える（真ん中・上昇確率・順位はそのまま）
替えるのは 東証＝3か月、米国＝1か月・3か月の、売買が十分な銘柄だけ。うまくいかない日は何も替えない（今までの幅のまま）。
急騰・急落の直し（aip_band2.py）がすでに効いている組は替えない：東証の3か月で、今の直しと比べると良くならず（+50〜100%の組の上の端 +44%→+66%、実際 +45%）、
検証（PREREG_予想の幅3.md）は各年の前の実績だけで作った弱い直しと比べていたため（2026-12-25 の試運転で判明）。
Kaggle に送るのは株価・出来高・指数・業種だけ（J-Quants の決算は送らない）。鍵は環境変数 KAGGLE_API_TOKEN（GitHub の Secrets）。"""
import sys, os, re, json, time, shutil, subprocess, tempfile, uuid
import numpy as np, pandas as pd
from aip_data import *

USE = {"jp": [60], "us": [20, 60]}
USER = os.environ.get("KAGGLE_USERNAME", "genogeno4"); KG = os.environ.get("KAGGLE_BIN", os.path.expanduser("~/.cache/kaggle_venv/bin/kaggle"))
KEEP, LIMIT = 760, 25 * 60          # 送る日数（モデルが見るのは直近512日）、待つ上限（秒）
m, mode = sys.argv[1], sys.argv[2]; O = out_dir(m); RAW, LAST = O / "band3_raw.parquet", O / "band3_last.json"


def kg(*a, check=True):
    r = subprocess.run([KG, *a], capture_output=True, text=True, timeout=600); t = (r.stdout + r.stderr).strip()
    if check and r.returncode: raise SystemExit(f"kaggle {' '.join(a[:2])} に失敗：{t[-300:]}")
    return t


def fresh(s, sym, asof, before):
    """指数の最新が足りないとき、Yahoo の直近の値動きで足す（東証の更新は、主要指数の取得より先にここが動くため）"""
    try:
        import yfinance as yf
        y = yf.Ticker(sym).history(period="1mo", auto_adjust=True)["Close"].dropna(); y.index = y.index.tz_localize(None).normalize()
        r = np.log(y).diff().dropna(); r = r[(r.index > s.index[-1]) & ((r.index < asof) if before else (r.index <= asof))]
        if len(r) and r.abs().max() < .15 and s.index[-1] in y.index:
            s = pd.concat([s, pd.Series(s.iloc[-1] * np.exp(r.cumsum().values), index=r.index)]); print("指数を足した", sym, [str(d.date()) for d in r.index])
    except Exception as e: print("指数を足せませんでした", sym, e)
    return s


def data(D):
    P = load_panel(m); asof = P["close"].index[-1]
    for k in ("close", "volume", "high", "low"): P[k].iloc[-KEEP:].astype("float32").to_parquet(f"{D}/{k}_{m}.parquet")
    I = CFG[m]["idx"]; own, oth = (read_index(I / f) for f in (("topix.csv", "sp500.csv") if m == "jp" else ("sp500.csv", "nikkei225.csv")))
    if own.index[-1] < asof: own = fresh(own, "1306.T" if m == "jp" else "^GSPC", asof, False)
    if m == "jp": oth = fresh(oth, "^GSPC", asof, True)
    pd.DataFrame({"own": own}).to_parquet(f"{D}/idx_own_{m}.parquet"); pd.DataFrame({"other": oth}).to_parquet(f"{D}/idx_other_{m}.parquet")
    codes = P["close"].columns
    if m == "jp": d = pd.read_csv(JP / "tickers" / "sectors.csv", dtype=str, encoding="utf-8-sig").drop_duplicates("code").set_index("code")["sector33"]
    else:
        d = pd.read_csv(US / "tickers" / "us_sectors.csv", dtype=str, encoding="utf-8-sig", keep_default_na=False).drop_duplicates("code").set_index("code")
        n = d["industry"].value_counts(); d = d["industry"].where(d["industry"].map(n) >= 8, d["sector"])
    pd.DataFrame({"code": codes, "sector": pd.Series(codes).map(d).fillna("").values}).to_csv(f"{D}/sector_{m}.csv", index=False)
    print(m, P["close"].shape, asof.date(), "指数", own.index[-1].date(), oth.index[-1].date(), flush=True)
    return asof


def run():
    if not os.environ.get("KAGGLE_API_TOKEN") or not os.path.exists(KG): raise SystemExit("Kaggle の鍵か道具が無い")
    os.environ["KAGGLE_USERNAME"] = USER; t0 = time.time(); left = lambda: LIMIT - (time.time() - t0); W = tempfile.mkdtemp(); D = f"{W}/data"; os.makedirs(D)
    asof = data(D)
    def take(o, ok):   # 結果のフォルダから今日の結果を取る
        try: st = json.load(open(f"{o}/result.json")).get("stamp") or ""
        except Exception: return False
        if not ok(st): return False
        x = pd.read_parquet(f"{o}/bt_ts_latest_{m}.parquet"); x["stamp"] = st; x.to_parquet(RAW); print("結果", len(x), "銘柄", st, f"{time.time()-t0:.0f}s", flush=True); return True
    RAW.unlink(missing_ok=True); os.makedirs(f"{W}/p"); kg("kernels", "output", f"{USER}/kabu-ts-daily-{m}", "-p", f"{W}/p", "-q", check=False); ds0 = f"{USER}/kabu-ts-day-{m}"
    if take(f"{W}/p", lambda s: s.startswith(f"{asof:%Y%m%d}-")): print("同じ日の計算が Kaggle に残っていたので、それを使う"); return   # 夕方の更新で間に合わなかった分を夜に使う
    f0 = kg("datasets", "files", ds0, "--page-size", "50", check=False); st0 = kg("kernels", "status", f"{USER}/kabu-ts-daily-{m}", check=False).lower(); print("前の計算の状態", st0[-80:])
    same = re.search(rf"stamp_({asof:%Y%m%d}-[0-9a-f]+)\.txt", f0); again = bool(same) and ("queued" in st0 or "running" in st0)   # 夕方に送った計算がまだ終わっていない
    if again: print("同じ日の計算が Kaggle で続いているので、送り直さずに待つ", same.group(1), flush=True)
    stamp = same.group(1) if again else f"{asof:%Y%m%d}-{uuid.uuid4().hex[:8]}"; ds = f"{USER}/kabu-ts-day-{m}"; kid = f"{USER}/kabu-ts-daily-{m}"
    open(f"{D}/stamp_{stamp}.txt", "w").write(stamp); json.dump(dict(title=ds.split("/")[1], id=ds, licenses=[{"name": "other"}]), open(f"{D}/dataset-metadata.json", "w"))
    if again: pass
    elif "ready" in kg("datasets", "status", ds, check=False).lower(): kg("datasets", "version", "-p", D, "-m", stamp, "-q", "-d")
    else: kg("datasets", "create", "-p", D, "-q")
    while stamp not in kg("datasets", "files", ds, "--page-size", "50", check=False) or "ready" not in kg("datasets", "status", ds, check=False).lower():   # 新しい版が使えるまで
        if left() < 15 * 60: raise SystemExit("Kaggle のデータが使えるようになりません")
        time.sleep(10)
    print("データ", stamp, f"{time.time()-t0:.0f}s", flush=True); K = f"{W}/k"; os.makedirs(K)
    cfg = dict(mode="latest", markets=[m], batch=64, stamp=stamp, variants=[dict(model="amazon/chronos-3-synth-base", cov=True, tag="latest")])
    open(f"{K}/ts_kaggle.py", "w", encoding="utf-8").write((HERE / "kaggle" / "ts_kaggle.py").read_text(encoding="utf-8").replace("__CONFIG__", json.dumps(cfg)))
    json.dump(dict(id=kid, title=kid.split("/")[1], code_file="ts_kaggle.py", language="python", kernel_type="script", is_private=True, enable_gpu=True, enable_internet=True,
                   dataset_sources=[ds], competition_sources=[], kernel_sources=[]), open(f"{K}/kernel-metadata.json", "w"))
    p = "" if again else kg("kernels", "push", "-p", K); print(p[-300:], flush=True)
    if "error" in p.lower(): raise SystemExit("Kaggle に送れませんでした")
    bad = 0; seen = ""
    while left() > 0:
        time.sleep(20); s = kg("kernels", "status", kid, check=False).lower()
        if s[-60:] != seen: seen = s[-60:]; print(f"{time.time()-t0:.0f}s", s[-120:], flush=True)
        if "complete" in s or "error" in s or "cancel" in s:
            shutil.rmtree(f"{W}/o", ignore_errors=True); os.makedirs(f"{W}/o"); kg("kernels", "output", kid, "-p", f"{W}/o", "-q", check=False)
            if "complete" in s and take(f"{W}/o", lambda q: q == stamp): return
            bad += 1   # 送った直後は前の回の状態が見えることがあるので、少し待つ
            if bad >= 6: raise SystemExit(f"Kaggle の計算に失敗：{s[-200:]}")
    raise SystemExit(f"Kaggle の計算が時間内に終わりませんでした（最後の状態：{seen}）")


def apply():
    T = pd.read_parquet(O / "latest_ts.parquet"); asof = pd.Timestamp(T["date"].iloc[0]); X = pd.read_parquet(RAW); n0 = len(X)
    if pd.Timestamp(X["date"].iloc[0]) != asof: raise SystemExit(f"日付が違うので替えません（{X['date'].iloc[0]}・{asof}）")
    X = X.set_index("code").reindex(T["code"]); info = dict(asof=str(asof.date()), h=[], n=n0, w={}); new = {}
    C = load_panel(m)["close"]; r20 = (np.log(C.iloc[-1]) - np.log(C.iloc[-21])).reindex(T["code"]).values
    try: J2 = json.load(open(HERE / f"band2_judge_{m}.json")).get("ts", {}).get("ok"); U2 = json.load(open(HERE / f"band2_{m}.json"))
    except FileNotFoundError: J2, U2 = False, {}
    G = np.digitize(np.nan_to_num(r20), [np.log(x) for x in (.5, .7, 1.3, 1.5, 2.0)])   # aip_band2.py の EDGES と同じ組
    for h in USE[m]:
        fixed = np.isin(G, [int(k) for k in U2.get(f"ts_{h}", {})]) if J2 else np.zeros(len(T), bool)
        a, b, c = (X[f"q{k}_{h}"].values.astype(float) for k in (10, 50, 90)); dn, up = b - a, c - b; ok = np.isfinite(dn) & np.isfinite(up) & (dn > 0) & (up > 0) & np.isfinite(T[f"md{h}"].values)
        w0, w1 = float(np.median((T[f"hi{h}"] - T[f"lo{h}"]).values[ok])) if ok.any() else np.nan, float(np.median((dn + up)[ok])) if ok.any() else np.nan
        if ok.sum() < .9 * n0 or n0 < 800 or not .5 < w1 / w0 < 1.5: raise SystemExit(f"{h}日先の幅がおかしいので替えません（{int(ok.sum())}/{n0}、幅の比 {w1 / w0:.2f}）")
        new[h] = (np.where(ok, T[f"md{h}"] - dn, T[f"lo{h}"]), np.where(ok, T[f"md{h}"] + up, T[f"hi{h}"]), T[f"hi{h}"].values.copy(), ok); ok &= ~fixed; new[h] = (np.where(ok, new[h][0], T[f"lo{h}"]), np.where(ok, new[h][1], T[f"hi{h}"]), new[h][2], ok); info["h"].append(h); info["w"][h] = [round(w0, 4), round(w1, 4)]
    for h, (lo, hi, old, ok) in new.items():
        T[f"lo{h}"], T[f"hi{h}"] = lo, hi; s = ok & (r20 > np.log(1.5))
        print(f"{m} {h}日先 {int(ok.sum())}銘柄の幅を替えた（急騰・急落の直しが効いている銘柄は今のまま）：幅の真ん中の値 {info['w'][h][0]:.3f}→{info['w'][h][1]:.3f}" + (f"、直前20日+50%超 {int(s.sum())}銘柄の上の端 {np.expm1(np.median(old[s])):+.0%}→{np.expm1(np.median(hi[s])):+.0%}" if s.any() else ""))
        for i in np.nonzero(s)[0][:8]: print("   ", T["code"].iloc[i], f"直前20日{np.expm1(r20[i]):+.0%} 上の端 {np.expm1(old[i]):+.0%}→{np.expm1(hi[i]):+.0%}")
    T.to_parquet(O / "latest_ts.parquet"); json.dump(info, open(LAST, "w"), ensure_ascii=False)


{"run": run, "apply": apply}[mode]()
