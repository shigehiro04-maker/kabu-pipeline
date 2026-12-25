"""AI予想のページ（data/charts/ai_yosou.html）・要約・銘柄ごとの JSON を作る。通信なし。
  python aip_page.py jp|us          AIP_OUT=<フォルダ> で見本だけ作る
入力：latest_ml.parquet（機械学習）, latest_ts.parquet（時系列AI）, idx_*.parquet, bt_summary.json, idx_summary.json"""
import sys, os, json, csv, unicodedata, datetime as dt
import numpy as np, pandas as pd
from aip_data import *
from aip_predict import GROUP
from aip_index import IDX

CF = {"jp": dict(site="東証株分析", names="tse_tickers.csv", groups=[["liq", "売買が十分な銘柄"], ["n225", "日経225"], ["y333", "読売333"], ["topix", "TOPIX"], ["all", "すべて"]], own="jp", cur="円"),
      "us": dict(site="米国株分析", names="us_tickers.csv", groups=[["liq", "売買が十分な銘柄"], ["sp500", "S&P500"], ["ndx", "NASDAQ100"], ["dow", "NYダウ"], ["sox", "SOX指数"], ["all", "すべて"]], own="us", cur="ドル")}
r3 = lambda x, n=3: None if x is None or not np.isfinite(x) else round(float(x), n)


def jload(p, d=None):
    try: return json.load(open(p, encoding="utf-8"))
    except Exception: return d


def history(m, L):
    """予想を日付ごとに残し、期間が過ぎたものを採点する（公開後の本当の成績）"""
    H = out_dir(m) / "history"; H.mkdir(exist_ok=True)
    d = pd.Timestamp(L["date"].iloc[0]).date()
    cols = ["code", "liquid", "close"] + [f"{k}{h}" for h in HORIZONS for k in ("p", "rel", "t", "raw")] + ["ref"]
    L[[c for c in cols if c in L]].to_parquet(H / f"{d}.parquet")
    files = sorted(H.glob("*.parquet")); out = {"since": files[0].stem, "days": len(files), "h": {}}
    if len(files) < 2:
        return out
    C = load_panel(m)["close"]
    for h in HORIZONS:
        a = []
        for f in files:
            t = pd.Timestamp(f.stem)
            if t not in C.index: continue
            i = C.index.get_loc(t)
            if i + h >= len(C): continue
            q = pd.read_parquet(f).set_index("code"); q = q[q["liquid"]]
            fw = np.log(C.iloc[i + h] / C.iloc[i]).reindex(q.index); ok = fw.notna(); q, fw = q[ok], fw[ok]
            if len(q) < 50: continue
            top = q[f"rel{h}"].rank(pct=True) > .9; tt = q[f"raw{h}"].rank(pct=True) > .9
            a.append([f.stem, float((fw[top] > fw.median()).mean()), float((fw[tt] > fw.median()).mean()), float(((q[f"p{h}"] > .5) == (fw > 0)).mean()), float((fw > 0).mean())])
        if a:
            out["h"][h] = dict(n=len(a), ml=r3(np.mean([x[1] for x in a])), ts=r3(np.mean([x[2] for x in a])), hit=r3(np.mean([x[3] for x in a])), up=r3(np.mean([x[4] for x in a])))
    return out


def index_block(m):
    ml = pd.read_parquet(out_dir(m) / "idx_ml_latest.parquet"); ts = pd.read_parquet(out_dir(m) / "idx_ts_latest.parquet"); out = []
    for k, nm, mk in IDX:
        p = CFG[m]["idx"] / f"{k}.csv"
        if not p.exists(): continue
        s = read_index(p); a = ml[ml.k == k].set_index("h"); b = ts[ts.k == k].set_index("h")
        if a.empty or b.empty: continue
        f = lambda t: {h: [r3(t.loc[h, c], 4) for c in ("p", "lo", "md", "hi")] for h in HORIZONS if h in t.index}
        out.append(dict(k=k, n=nm, mk=mk, d=str(s.index[-1].date()), px=r3(s.iloc[-1], 2), chg=r3(s.iloc[-1] / s.iloc[-2] - 1, 4), c=[r3(v, 1) for v in s.iloc[-60:]], ml=f(a), ts=f(b)))
    return sorted(out, key=lambda x: x["mk"] != CF[m]["own"])


def main(m):
    cf = CF[m]; B = CFG[m]["base"]; D = out_dir(m)
    SITE = Path(os.environ["AIP_OUT"]) if os.environ.get("AIP_OUT") else B / "data" / "charts"; SITE.mkdir(parents=True, exist_ok=True)
    nk = lambda s: unicodedata.normalize("NFKC", s or "").strip()
    names = {r["code"]: nk(r["name"]) for r in csv.DictReader(open(B / "tickers" / cf["names"], encoding="utf-8-sig"))}
    mem = {x["k"]: set(x["c"]) for x in jload(B / "data" / "index_members.json", {"lists": []})["lists"]}
    GN = list(jload(D / "models" / "meta.json").get("groups", GROUP)); bt = jload(D / "bt_summary.json"); ih = jload(D / "idx_summary.json")
    L = pd.read_parquet(D / "latest_ml.parquet"); T = pd.read_parquet(D / "latest_ts.parquet")
    if L["date"].iloc[0] != T["date"].iloc[0]:
        print("注意：機械学習と時系列AIの日付が違います", L["date"].iloc[0], T["date"].iloc[0])
    L = L[L["code"].isin(names)].merge(T.drop(columns="date").rename(columns={f"{a}{h}": f"t{'' if a == 'p' else a}{h}" for a in ("p", "lo", "md", "hi") for h in HORIZONS}), on="code", how="left")
    for h in HORIZONS:   # 時系列AIの確率も、検証の結果で同じように直す
        L[f"raw{h}"] = L[f"t{h}"]; L[f"t{h}"] = np.where(L[f"raw{h}"].notna(), np.interp(L[f"raw{h}"].fillna(.5), *bt["h"][str(h)]["ts_calib"]), np.nan)
        L[f"rk{h}"] = L[f"rel{h}"].where(L["liquid"]).rank(ascending=False)   # ETF などを除いた銘柄の中で付け直す
        L[f"trk{h}"] = L[f"raw{h}"].where(L["liquid"]).rank(ascending=False)
    RF = (jload(D / "ref.json") or {}).get("r", {}); sc = {c: (sum(x[3] > 0 for x in v), sum(x[3] < 0 for x in v)) for c, v in RF.items()}
    L["ref"] = L["code"].map(lambda c: sc[c][0] - sc[c][1] if c in sc else np.nan)      # 参考材料（追い風−向かい風）。後で検証するため毎日残す
    AD = jload(HERE / "adopt.json")[m]; used = sorted({g for b in AD.values() for g in b})
    hist = history(m, L) if not os.environ.get("AIP_OUT") or os.environ.get("AIP_HIST") else {"since": str(L["date"].iloc[0].date()), "days": 1, "h": {}}
    nl = int(L["liquid"].sum()); rows = []; PER = (SITE if os.environ.get("AIP_OUT") else D) / "per"; PER.mkdir(exist_ok=True)
    asof = str(L["date"].iloc[0].date())
    for _, r in L.iterrows():
        c = r["code"]; H = {}
        cell = []
        for h in HORIZONS:
            g = np.array([r[f"c{h}_{j}"] for j in range(len(GN))]); o = np.argsort(-np.abs(g))[:3]
            why = [int(j) + 1 if g[j] > 0 else -int(j) - 1 for j in o]
            v = [r3(r[f"p{h}"]), None if not r["liquid"] else int(r[f"rk{h}"]), r3(r[f"t{h}"]), None if not np.isfinite(r[f"trk{h}"]) else int(r[f"trk{h}"]), r3(r[f"lo{h}"]), r3(r[f"hi{h}"]), r3(r[f"tlo{h}"]), r3(r[f"thi{h}"]), why]
            cell.append(v); H[h] = v + [r3(r[f"md{h}"]), r3(r[f"tmd{h}"])]
        ls = ",".join(k for k, _ in cf["groups"] if c in mem.get(k, ()))
        rows.append([c, names[c][:44], r3(r["close"], 2), 1 if r["liquid"] else 0, ls, cell, list(sc.get(c, (0, 0)))])
        json.dump(dict(asof=asof, cur=cf["cur"], px=r3(r["close"], 4), liq=bool(r["liquid"]), n=nl, h=H, g=GN, ref=RF.get(c, []), used=used,
                       bt={h: [bt["h"][str(h)][k][x] for k in ("ml", "ts") for x in ("top_beat", "hit", "up")] for h in HORIZONS}),
                  open(PER / f"{c}.json", "w"), ensure_ascii=False, separators=(",", ":"))
    b3 = jload(D / "band3_last.json") or {}
    data = dict(b3=b3.get("h", []) if b3.get("asof") == str(T["date"].iloc[0].date()) else [], rv=jload(D / "review.json"), mdl={int(k): v for k, v in jload(D / "models" / "meta.json").get("model", {}).items()}, m=m, cur=cf["cur"], asof=asof, built=dt.datetime.now().strftime("%Y-%m-%d %H:%M"), idx=index_block(m), ih=ih, rows=rows, nl=nl, g=GN, bt=bt, groups=cf["groups"], hist=hist, used=used, adopt=AD, ext={s: dict(j=jload(D / f"ext_{s}_judge.json"), r=jload(D / f"ext_{s}.json")) for s in ("A", "B") if (D / f"ext_{s}_judge.json").exists()}, trial=jload(D / "trial.json"))
    tm = (HERE / "aip_template.html").read_text(encoding="utf-8"); head = ""
    try:
        sys.path.insert(0, str(B)); import make_home
        t = make_home.TMPL; head = t[t.index("<script>(function(){var m="):t.index("</style>") + len("</style>")]
    except Exception as ex:
        print("トップ画面の見た目を読めませんでした:", ex)
    (SITE / "ai_yosou.html").write_text(tm.replace("__SITE__", cf["site"]).replace("__HEAD__", head).replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":"))), encoding="utf-8")
    # 主要指数ダッシュボード・スクリーニング用（ページが開いたときに読む）
    json.dump(dict(asof=asof, m=m, cur=cf["cur"], idx=[{k: x[k] for k in ("k", "n", "d", "px", "ml", "ts")} for x in data["idx"]], ih=ih["all"]), open(SITE / "ai_yosou_idx.json", "w"), ensure_ascii=False, separators=(",", ":"))
    json.dump(dict(asof=asof, g=GN, rows=[[r[0], r[3], r[5], r[6]] for r in rows], bt={h: [bt["h"][str(h)][k]["top_beat"] for k in ("ml", "ts")] for h in HORIZONS}), open(D / "screen.json" if not os.environ.get("AIP_OUT") else SITE / "screen.json", "w"), ensure_ascii=False, separators=(",", ":"))
    top = L[L["liquid"]].nsmallest(3, "rk20")
    json.dump(dict(asof=asof, top=[[c, names[c]] for c in top["code"]], idx=[[x["n"], x["ml"].get(20, [None])[0], x["ts"].get(20, [None])[0]] for x in data["idx"][:2]]), open(SITE / "ai_yosou_summary.json", "w"), ensure_ascii=False)
    print("AI予想ページ", m, asof, len(rows), f"{(SITE/'ai_yosou.html').stat().st_size/1e6:.1f}MB")


if __name__ == "__main__":
    main(sys.argv[1])
