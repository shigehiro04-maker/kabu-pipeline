"""出力：HTMLダッシュボード（1ファイル）＋ Excel ＋ CSV"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

import config

OUT = Path(__file__).parent / "output"
CLASSES = list(config.ASSETS)
NAMES = {t: n for v in config.ASSETS.values() for t, n in v}
NAMES.update(dict(config.EXTRA)); NAMES.update(dict(config.SECTORS))


def _clean(o):
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, (np.floating, float)):
        return None if not np.isfinite(o) else round(float(o), 4)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (pd.Timestamp,)):
        return o.strftime("%Y-%m-%d")
    return o


def ser(s, tail=None, freq=None):
    s = s.dropna()
    if freq:
        s = s.resample(freq).last().dropna()
    if tail:
        s = s.iloc[-tail:]
    return {"x": [d.strftime("%Y-%m-%d") for d in s.index], "y": list(s.values)}


def payload(r, demo):
    cs, tilt, F, C = r["cs"], r["tilt"], r["F"], r["P"]["Close"]
    asof = cs.index[-1].strftime("%Y-%m-%d")
    # 資産ごとの表
    rows = []
    ts = r["tscore"]
    for c in CLASSES:
        for t, n in config.ASSETS[c]:
            if t not in ts or ts[t].dropna().empty:
                continue
            p = C[t].dropna()
            parts = r["parts"][t]
            rows.append({"class": c, "ticker": t, "name": n, "score": ts[t].dropna().iloc[-1],
                         "score1m": ts[t].dropna().iloc[-22] if len(ts[t].dropna()) > 22 else None,
                         "r1m": (p.iloc[-1] / p.iloc[-22] - 1) * 100 if len(p) > 22 else None,
                         "r3m": (p.iloc[-1] / p.iloc[-64] - 1) * 100 if len(p) > 64 else None,
                         "mom": parts["勢い"].dropna().iloc[-1] if parts["勢い"].notna().any() else None,
                         "cmf": parts["売買の偏り(CMF)"].dropna().iloc[-1] if parts["売買の偏り(CMF)"].notna().any() else None,
                         "dv": parts["売買代金の膨らみ"].dropna().iloc[-1] if parts["売買代金の膨らみ"].notna().any() else None})
    fc = r["fc"]
    reg = r["reg"]
    yr = reg.iloc[-252:].resample("ME").last()
    import analyze as A
    df = r["dflow"]
    roll = df.rolling(21).sum()
    norm = roll.iloc[-273:-21].mean()          # 過去1年の「いつもの1ヶ月」
    raw21 = df.iloc[-21:].sum()
    n21 = raw21 - norm                          # いつもより多い／少ない分
    n21_prev = roll.iloc[-22] - norm
    wall = df.resample("W-FRI").sum()
    if len(df) and df.index[-1] < wall.index[-1]:      # 途中の週の日付は、その週の最終データ日にする
        wall = wall.rename(index={wall.index[-1]: df.index[-1]})
    wk = wall.iloc[-13:]
    base = wall.iloc[-65:-13]
    wz = ((wk - base.mean()) / base.std()).clip(-3, 3)
    ax = CLASSES + [A.OUTSIDE]
    mat = pd.DataFrame(0.0, index=ax, columns=ax)
    for row in A.allocate(n21):
        mat.loc[row["from"], row["to"]] = row["usd"]
    d = {
        "demo": demo,
        "usd21": (n21 / 1e8).to_dict(),
        "usd21_raw": (raw21 / 1e8).to_dict(),
        "usd21_prev": (n21_prev / 1e8).to_dict(),
        "flows": [{**x, "usd": x["usd"] / 1e8} for x in A.allocate(n21)],
        # サンキー図用：期間ごとの流れ（暗号資産を1クラスに）
        "sankey": {k: {"net": (A.net_flow(df, n) / 1e8).to_dict(),
                       "flows": [{**x, "usd": x["usd"] / 1e8} for x in A.allocate(A.net_flow(df, n))]}
                   for k, n in (("w1", 5), ("m1", 21), ("m3", 63))},
        "flow_mat": (mat / 1e8).values.tolist(), "flow_axis": ax,
        "dest": r["dest"],
        "week": {"x": [f"{d.month}/{d.day}" for d in wk.index],
                 "amt": ((wk - base.mean()) / 1e8).T.values.tolist(), "z": wz.T.values.tolist()}, "asof": asof, "lines": r["lines"], "top": r["top"], "bot": r["bot"],
        "classes": CLASSES, "colors": config.CLASS_COLORS,
        "tilt_now": tilt.iloc[-1].to_dict(), "tilt_1m": tilt.iloc[-22].to_dict(),
        "tilt_3m": tilt.iloc[-64].to_dict(),
        "tilt_hist": {c: ser(tilt[c], freq="W-FRI", tail=156) for c in CLASSES},
        "score_hist": {c: ser(cs[c], tail=260) for c in CLASSES},
        "score_now": cs.iloc[-1].to_dict(),
        "assets": rows,
        "sectors": r["sec"].to_dict("records"),
        "rates": r["rates"].to_dict("records"),
        "yields": {k: ser(F[k], freq="W-FRI", tail=260) for k in ["DFF", "DGS3MO", "DGS2", "DGS10", "DGS30"] if k in F},
        "spreads": {k: ser(F[k], freq="W-FRI", tail=260) for k in ["T10Y2Y", "BAMLH0A0HYM2", "BAMLC0A0CM"] if k in F},
        "real": {k: ser(F[k], freq="W-FRI", tail=260) for k in ["DFII10", "T10YIE"] if k in F},
        "gold": ser(C["GLD"], freq="W-FRI", tail=260),
        "fred_names": config.FRED,
        "corr_now": {"cols": list(r["rel_now"].columns), "z": r["rel_now"].values.tolist()},
        "corr_year": {"cols": list(r["rel_year"].columns), "z": r["rel_year"].values.tolist()},
        "roll": {k: ser(r["rel_roll"][k], freq="W-FRI", tail=520) for k in r["rel_roll"]},
        "liq": {k: ser(r["liq"][k], tail=260) for k in ["純流動性", "FRB総資産", "TGA", "リバースレポ", "S&P500(SPY)"]},
        "regime_now": reg["局面"].iloc[-1],
        "regime_path": {"x": list(yr["景気"]), "y": list(yr["物価"]),
                        "t": [d.strftime("%y/%m") for d in yr.index]},
        "regime_hist": {"x": [d.strftime("%Y-%m-%d") for d in reg.index[-756::5]],
                        "y": list(reg["局面"].iloc[-756::5])},
        "T": {"names": list(r["T"].index), "z": r["T"].values.tolist()},
        "perf": {"names": list(r["perf"].index), "cols": list(r["perf"].columns),
                 "z": r["perf"].values.tolist()},
        "favor": __import__("analyze").REG_FAVOR,
        "fc": {c: fc.loc[c].to_dict() for c in fc.index},
        "fc_hist": {c: ser(r["fc_hist"][c], tail=150) for c in r["fc_hist"]},
        "imp": {c: [{"k": k, "v": v} for k, v in s.items()] for c, s in r["imp"].items()},
    }
    return _clean(d)


VIEWS = ["main", "dest", "tilt", "rates", "rel", "liq", "regime", "fc", "guide"]


def page_name(v):
    return "moneyflow.html" if v == "main" else f"moneyflow_{v}.html"


def write_html(r, demo=False, inline_js=False):
    OUT.mkdir(exist_ok=True)
    pl = payload(r, demo)
    if inline_js:
        import plotly, os
        js = Path(os.path.dirname(plotly.__file__), "package_data", "plotly.min.js").read_text()
        script = f"<script>{js}</script>"
    else:
        script = '<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>'
    here = Path(__file__).parent
    tpl = (here / "moneyflow_template.html").read_text()
    html = (tpl.replace("<!--KBHEAD-->", (here / "kb_head_template.html").read_text())
               .replace("<!--KBBTN-->", (here / "kb_btn_template.html").read_text())
               .replace("/*TOKENS*/", (here / "kb_tokens.css").read_text())
               .replace("<!--PLOTLY-->", script))
    pages = {}
    for v in VIEWS:
        pl["view"] = v
        pages[page_name(v)] = html.replace("/*DATA*/null", json.dumps(pl, ensure_ascii=False))
    for name, h in pages.items():
        (OUT / name).write_text(h, encoding="utf-8")
    return OUT / "moneyflow.html", pages


def write_site(r, pages, site):
    """株分析サイト（data/charts）へ公開用のページ（まとめ＋詳しい図）と、トップ画面のカード用の要約を書く"""
    site = Path(site)
    site.mkdir(parents=True, exist_ok=True)
    for name, h in pages.items():
        (site / name).write_text(h, encoding="utf-8")
    fc = r["fc"].drop("現金")["確率"].sort_values(ascending=False)
    df = r["dflow"]
    n21 = df.iloc[-21:].sum() - df.rolling(21).sum().iloc[-273:-21].mean()
    summ = {"asof": r["cs"].index[-1].strftime("%Y-%m-%d"), "top": r["top"], "bot": r["bot"],
            "tilt_top": round(float(r["tilt"].iloc[-1][r["top"]]), 1),
            "regime": r["reg"]["局面"].iloc[-1], "best": fc.index[0], "best_p": round(float(fc.iloc[0]) * 100),
            "usd21": {k: round(float(v) / 1e8) for k, v in n21.items()}, "lines": r["lines"]}
    (site / "moneyflow_summary.json").write_text(json.dumps(summ, ensure_ascii=False), encoding="utf-8")


def write_excel(r):
    OUT.mkdir(exist_ok=True)
    path = OUT / "moneyflow.xlsx"
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        pd.DataFrame({"要点": r["lines"]}).to_excel(xw, sheet_name="要点", index=False)
        pd.DataFrame({"偏重%(今)": r["tilt"].iloc[-1], "偏重%(1ヶ月前)": r["tilt"].iloc[-22],
                      "流れスコア": r["cs"].iloc[-1]}).round(2).to_excel(xw, sheet_name="資金の偏重")
        r["fc"].round(3).to_excel(xw, sheet_name="1ヶ月先予測")
        r["rates"].round(3).to_excel(xw, sheet_name="金利", index=False)
        r["rel_now"].round(2).to_excel(xw, sheet_name="相関(直近3ヶ月)")
        r["T"].round(3).to_excel(xw, sheet_name="局面の遷移確率")
        r["perf"].round(2).to_excel(xw, sheet_name="局面別平均月次%")
        r["sec"].round(2).to_excel(xw, sheet_name="米業種", index=False)
        r["tilt"].resample("W-FRI").last().round(2).to_excel(xw, sheet_name="偏重の推移(週)")
        r["liq"].round(3).to_excel(xw, sheet_name="流動性(週)")
    return path


def write_csv(r):
    OUT.mkdir(exist_ok=True)
    r["cs"].round(3).to_csv(OUT / "flow_score_daily.csv")
    r["tilt"].round(2).to_csv(OUT / "tilt_daily.csv")
    r["fc"].round(4).to_csv(OUT / "forecast_latest.csv")
    # 予測の記録（毎回追記：あとで当たり外れを検証できる）
    log = OUT / "forecast_log.csv"
    row = r["fc"]["確率"].rename(r["cs"].index[-1].strftime("%Y-%m-%d")).to_frame().T
    if log.exists():
        old = pd.read_csv(log, index_col=0)
        row = pd.concat([old[~old.index.isin(row.index)], row])
    row.round(4).to_csv(log)
