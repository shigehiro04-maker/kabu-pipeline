"""AI予想の毎月の点検（PDCA の Check。2026-12-22）。 python aip_review.py jp|us
月1回の学習し直し（ai_train.yml）の前に動かす。結果は data/ai_yosou/review.json（最新）と review_log.json（毎回の要約）。
点検すること（基準はこのファイルに固定。変えるときは理由と日付を残す）：
  1) 公開後の成績：history/ の毎日の予想を実際の値動きで採点し、過去の検証（bt_summary.json）と比べる。
     重ならない期間が6回分以上あり、上位1割の勝率が検証より低く、その差の t が −1.65 以下なら「成績の低下」。
  2) 記録の短い材料（trial.json）：1か月先で重ならない期間が12回分以上・t が 1.65 以上なら「再検証の候補」。
     東証の決算・需給（ext_B、2025-07〜）は記録が18か月を超えたら「再検証の候補」。
  3) 偏り：最新の1か月先の上位1割（売買が十分な銘柄）のうち、1つの業種が30%を超えたら「偏り」。
合図（alerts）は日次更新の run_daily_ai.sh が一度だけ run_daily.log に書く。手法を変えるかどうかは、合図を見て人が決める
（変えるときは PREREG を書いてから検証し、合格したものだけ採用する）。"""
import sys, json, datetime as dt
import numpy as np, pandas as pd
from aip_data import *
from aip_eval import tstat
from aip_extra import sectors

m = sys.argv[1]; D = out_dir(m); H = D / "history"
jl = lambda p, d=None: json.load(open(p)) if p.exists() else d
r3 = lambda x: None if x is None or not np.isfinite(x) else round(float(x), 4)
bt = jl(D / "bt_summary.json", {"h": {}}); alerts = []; live = {}

# 1) 公開後の成績
files = sorted(H.glob("*.parquet")) if H.exists() else []
C = load_panel(m)["close"] if files else None
for h in HORIZONS:
    rows = []
    for f in files:
        t = pd.Timestamp(f.stem)
        if t not in C.index: continue
        i = C.index.get_loc(t)
        if i + h >= len(C): continue
        q = pd.read_parquet(f).set_index("code"); q = q[q["liquid"]]
        fw = np.log(C.iloc[i + h] / C.iloc[i]).reindex(q.index); ok = fw.notna(); q, fw = q[ok], fw[ok]
        if len(q) < 50 or f"rel{h}" not in q: continue
        top = q[f"rel{h}"].rank(pct=True) > .9
        rows.append((t, float((fw[top] > fw.median()).mean()), float(q[f"rel{h}"].rank().corr(fw.rank()))))
    b = (bt["h"].get(str(h)) or {}); b = b.get("ml_all") or b.get("ml") or {}
    ref_beat, ref_ic = b.get("top_beat"), b.get("ic")
    if not rows:
        live[h] = dict(days=0, ind=0.0, ref_beat=ref_beat, ref_ic=ref_ic); continue
    x = pd.DataFrame(rows, columns=["d", "beat", "ic"]).set_index("d")
    ind = len(x) / h; tt = float(tstat(x["beat"] - ref_beat, max(1, h))) if ref_beat is not None and len(x) > 2 else None
    live[h] = dict(days=len(x), ind=round(ind, 1), since=str(x.index[0].date()), beat=r3(x["beat"].mean()), ic=r3(x["ic"].mean()),
                   ref_beat=ref_beat, ref_ic=ref_ic, t=r3(tt) if tt is not None else None)
    if ind >= 6 and tt is not None and x["beat"].mean() < ref_beat and tt <= -1.65:
        alerts.append(f"成績の低下：{h}日先の上位1割の勝率が公開後 {x['beat'].mean():.1%}（検証 {ref_beat:.1%}、t {tt:.1f}、重ならない期間 {ind:.0f}回分）。原因を調べて再検証の計画を")

# 2) 記録の短い材料（段階Bで検証済みのもの＝東証の大口空売りは、同じデータでやり直さないので除く。PREREG_業種の偏り.md、2026-12-22）
COVERED = {"大口空売りの少なさ"} if m == "jp" else set()
cand = []
for r in (jl(D / "trial.json", {}) or {}).get("rows", []):
    g = r.get("h", {}).get("20") or {}
    ind, t = g.get("ind") or 0, g.get("t")
    st = dict(name=r["name"], src=r.get("src"), ind=ind, t=t, beat=g.get("beat"))
    if r["name"] in COVERED: st["covered"] = "段階Bで検証済み（ext_B の18か月の見直しで扱う）"
    elif ind >= 12 and t is not None and t >= 1.65:
        st["ready"] = True; alerts.append(f"再検証の候補：{r['name']}（{r.get('src')}）。1か月先で重ならない期間 {ind:.0f}回分・t {t:.1f}・上位の勝率 {g.get('beat', 0):.1%}")
    cand.append(st)
if m == "jp" and (D / "ext_B.json").exists():
    months = (dt.date.today().year - 2025) * 12 + dt.date.today().month - 7
    cand.append(dict(name="決算・需給（ext_B）", src="東証", months=months, ready=months >= 18))
    if months >= 18: alerts.append(f"再検証の候補：東証の決算・需給の材料（2025-07〜、記録 {months}か月）。PREREG_材料追加.md の段階Bをやり直す")

# 3) 偏り
conc = None
L = D / "latest_ml.parquet"
if L.exists():
    q = pd.read_parquet(L); q = q[q["liquid"]]
    top = q[q["rel20"].rank(pct=True) > .9]
    s = pd.Series(sectors(m, top["code"].values)).replace("", "不明").value_counts(normalize=True)
    conc = dict(asof=str(pd.Timestamp(q["date"].iloc[0]).date()), n=int(len(top)), top=[[k, round(float(v), 3)] for k, v in s.head(5).items()])
    if len(s) and s.iloc[0] > .3: alerts.append(f"偏り：1か月先の上位1割の {s.iloc[0]:.0%} が「{s.index[0]}」（{len(top)}銘柄中）。業種をそろえた比較で効いているか確かめる（aip_check_sector.py）")

out = dict(m=m, asof=str(dt.date.today()), live=live, materials=cand, concentration=conc, alerts=alerts, notified=False)
old = jl(D / "review.json")
if old and old.get("alerts") == alerts: out["notified"] = old.get("notified", False)
json.dump(out, open(D / "review.json", "w"), ensure_ascii=False, indent=1)
log = jl(D / "review_log.json", []) or []
log = [x for x in log if x.get("asof") != out["asof"]] + [dict(asof=out["asof"], live={h: {k: v.get(k) for k in ("days", "ind", "beat", "ic")} for h, v in live.items()}, alerts=alerts)]
json.dump(log[-36:], open(D / "review_log.json", "w"), ensure_ascii=False, indent=1)
print(f"点検 {m} {out['asof']}"); [print(" ", h, v) for h, v in live.items()]; print("  偏り", conc); [print("  合図:", a) for a in alerts] or print("  合図なし")
