"""AI予想：銘柄ごとの参考材料（決算・需給・アナリスト・ニュース）を、追い風・中立・向かい風に分ける。 python aip_ref.py jp|us
向き（多いほど良い・悪い）は、クオンツ戦略の検証と一般に知られた関係で先に決めたもの。区切りは売買が十分な銘柄の中で上位3割・下位3割。
→ data/ai_yosou/ref.json：{code: [[材料, まとまり, 値の表示, +1/0/-1], …]}。毎日の予想と一緒に history に残し、後で検証する"""
import sys, json
import numpy as np, pandas as pd
from aip_data import *
from aip_extra import features


def build(m, sent=None):
    B = CFG[m]["base"]; P = load_panel(m); C, V = P["close"], P["volume"]; n = C.shape[1]; codes = C.columns
    G = features(m, C, np.full(n, len(C) - 1), np.arange(n), V, ["決算", "需給", "信用残", "アナリスト"])
    F = {k: pd.Series(v, index=codes) for f in G.values() for k, v in f.items()}
    liq = (((C * V).rolling(20, min_periods=10).mean().iloc[-1]) >= CFG[m]["min_turn"]) & (C.iloc[-1] >= CFG[m]["min_price"]); liq = liq[liq].index
    R = {}
    pct = lambda d=1: (lambda v: f"{v*100:+.{d}f}%")
    def add(name, grp, s, sign, fmt, cut=None):
        s = pd.to_numeric(s, errors="coerce").astype(float); s = s[~s.index.duplicated()].dropna(); q = s[s.index.isin(liq)]
        if len(q) < 30: return
        lo, hi = cut if cut else (q.quantile(.3), q.quantile(.7))
        for c, v in s.items():
            if c in codes: R.setdefault(c, []).append([name, grp, fmt(v), sign * (1 if v > hi else -1 if v < lo else 0)])
    a = pd.read_csv(B / "fundamentals/analyst.csv", dtype={"コード": str}, encoding="utf-8-sig", keep_default_na=False, na_values=[""]).set_index("コード"); a = a[pd.to_numeric(a["アナリスト人数"], errors="coerce") >= 3]
    if m == "jp":
        add("会社予想の修正（60日）", "決算", F["e_rev60"], 1, lambda v: "上方修正" if v > .002 else "下方修正" if v < -.002 else "修正なし", (-.002, .002))
        add("営業利益の前年同期比", "決算", F["e_yoy_op"], 1, lambda v: "増益" if v > 0 else "減益" if v < 0 else "横ばい", (-1e-6, 1e-6))
        add("通期予想の達成率", "決算", F["e_prog"], 1, lambda v: f"標準より{v*100:+.0f}pt")
        add("大口の空売り", "需給", F["s_ls"], -1, lambda v: f"{v:.1f}%" if v > 0 else "報告なし", (.0001, 1.0))
        add("信用買い残（発行株数比）", "需給", F["m_mbr"] * 100, -1, lambda v: f"{v:.1f}%")
        k = pd.read_csv(B / "fundamentals/jukyu.csv", dtype={"コード": str}, encoding="utf-8-sig").set_index("コード")
        add("信用倍率", "需給", k["信用倍率(倍)"], -1, lambda v: f"{v:.1f}倍")
    else:
        add("純利益の前年同期比", "決算", F["e_yoy_np"], 1, lambda v: "増益" if v > 0 else "減益" if v < 0 else "横ばい", (-1e-6, 1e-6))
        add("売上高の前年同期比", "決算", F["e_yoy_sa"], 1, pct())
        add("空売り比率", "需給", F["s_sir"], -1, lambda v: f"{v*100:.1f}%")
        add("空売りの増減（前回比）", "需給", F["s_ch"], -1, lambda v: f"{(np.exp(v)-1)*100:+.0f}%")
        add("格上げ−格下げ（60日）", "アナリスト", F["a_ud60"][F["a_n60"] > 0], 1, lambda v: f"{v:+.0f}件", (-.5, .5))
        add("目標株価の変更（60日平均）", "アナリスト", F["a_pt60"], 1, pct(), (-.005, .005))
    add("目標株価までの余地", "アナリスト予想", a["上昇余地(%)"], 1, lambda v: f"{v:+.0f}%")
    add("利益予想の修正（30日）", "アナリスト予想", a["今期EPS修正_30日(%)"], 1, lambda v: f"{v:+.1f}%", (-.5, .5))
    SD = Path(sent) if sent else B / "data/sentiment"; N, T = {}, {}
    for p in (SD / "news").glob("[!.]*.json"):
        d = (json.load(open(p)).get("d7") or {})
        if (d.get("n") or 0) >= 3 and d.get("avg") is not None: N[p.stem] = d["avg"]
    for p in (SD / "filings").glob("[!.]*.json"):
        d = (json.load(open(p)).get("er") or {})
        if d.get("last") is not None: T[p.stem] = d["last"]
    add("ニュース見出し（7日）", "ニュース", pd.Series(N, dtype=float), 1, lambda v: f"{v:+.2f}", (-.1, .1)); add("決算の文章の論調", "ニュース", pd.Series(T, dtype=float), 1, lambda v: f"{v:+.2f}")
    return str(C.index[-1].date()), R


if __name__ == "__main__":
    m = sys.argv[1]; d, R = build(m, sys.argv[2] if len(sys.argv) > 2 else None)
    json.dump(dict(asof=d, r=R), open(out_dir(m) / "ref.json", "w"), ensure_ascii=False, separators=(",", ":"))
    k = "7203" if m == "jp" else "AAPL"; print("参考材料", m, d, len(R), "銘柄"); print(k, R.get(k))
