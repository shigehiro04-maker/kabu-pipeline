"""AI予想：株価以外の材料（決算・需給・アナリスト）。
考え方：材料は「いつから知ることができたか（eff）」つきの出来事の表にし、日付 t では eff≦t の最新だけを使う。
eff の決め方（遅めに見積もって先読みを防ぐ）
  東証の決算：15時より前の発表＝その日、15時以降＝翌営業日 ／ 大口空売り・信用残（JPX）＝翌々営業日
  米国の決算（SEC 提出日）＝翌営業日 ／ 空売り残高（FINRA）＝基準日の9営業日後 ／ アナリストの変更＝翌営業日"""
import json, sys
import numpy as np, pandas as pd
from aip_data import *

clip = lambda x, a: np.clip(x, -a, a)


def num(v):
    try: return float(v)
    except (TypeError, ValueError): return np.nan


def bday(s, cal, lag):
    """日付の文字列 → 営業日カレンダー上の位置（その日以降の最初の営業日）＋lag"""
    return cal.searchsorted(pd.to_datetime(s)) + lag


# ---------- 東証：決算 ----------
def jp_events(cal):
    F = CFG["jp"]["base"] / "fundamentals"; L = {}
    fs = {}
    for d in ("jq_summary", "jq_summary_tdnet"):      # 同じ日付は J-Quants を優先し、足りない開示を TDnet で補う
        for p in sorted((F / d).glob("*.json")): fs.setdefault(p.stem, []).append((d, p))
    seen = set()
    for day in sorted(fs):
        for d, p in fs[day]:
            for x in json.load(open(p)):
                k = (x["Code"], x["DiscDate"], x.get("DocType", "")[:14], x.get("CurPerType"))
                if k in seen: continue
                seen.add(k); L.setdefault(x["Code"][:4], []).append(x)
    sp = pd.read_csv(CFG["jp"]["base"] / "data" / "splits.csv", dtype={"code": str}); SP = {c: list(zip(g["ex_date"], g["ratio"].astype(float))) for c, g in sp.groupby("code")}
    out = []
    for c, xs in L.items():
        xs.sort(key=lambda x: (x["DiscDate"], x.get("DiscTime") or "")); hist = {}; fy_np = fy_eq = None; prevF = {}; st = {}
        for x in xs:
            g = lambda k: num(x.get(k)); ty = x.get("CurPerType"); fin = "FinancialStatements" in x.get("DocType", "")
            adj = np.prod([1 / r for e, r in SP.get(c, []) if e > x["DiscDate"]] or [1.0])
            is_fy = fin and ty == "FY"
            fnp, feps, fop = (g("NxFNp"), g("NxFEPS"), g("NxFOP")) if is_fy else (g("FNP"), g("FEPS"), g("FOP"))
            fye = x.get("NxtFYEn") if is_fy else x.get("CurFYEn"); eq = g("Eq")
            o = dict(st); o["rev"] = 0.0
            if np.isfinite(eq) and eq > 0: fy_eq = eq
            sc = fy_eq if fy_eq else np.nan
            if fin:
                q = {"1Q": 1, "2Q": 2, "3Q": 3, "FY": 4}.get(ty, np.nan); np_, op, od, sa = g("NP"), g("OP"), g("OdP"), g("Sales")
                p = hist.get((ty, (x.get("CurPerEn") or "")[:4] and str(int(x["CurPerEn"][:4]) - 1) + x["CurPerEn"][4:7]))
                o["yoy_np"] = clip((np_ - p[0]) / sc, 1) if p else np.nan
                o["yoy_op"] = clip((op - p[1]) / sc, 1) if p else np.nan
                o["yoy_sa"] = clip(sa / p[2] - 1, 2) if p and p[2] > 0 else np.nan
                if x.get("CurPerEn"): hist[(ty, x["CurPerEn"][:7])] = (np_, op, sa)
                o["bps"] = g("BPS") * adj if np.isfinite(g("BPS")) else o.get("bps", np.nan); o["roe"] = clip(np_ / sc * 4 / q, 1); o["fin"] = 1; o["eqar"] = g("EqAR")
                a, b = (od, g("FOdP")) if np.isfinite(g("FOdP")) else (op, g("FOP"))
                o["prog"] = clip(a / b - q / 4, 1) if not is_fy and b > 0 else (0.0 if is_fy else np.nan)
                if is_fy: fy_np = np_
            else: o["fin"] = 0
            if np.isfinite(fnp):
                if fye in prevF: o["rev"] = float(clip((fnp - prevF[fye]) / sc, 1))
                prevF[fye] = fnp; o["fgr"] = float(clip((fnp - fy_np) / sc, 1)) if fy_np is not None else np.nan
            if np.isfinite(feps): o["feps"] = feps * adj
            dv = g("NxFDivAnn") if is_fy else g("FDivAnn")
            if np.isfinite(dv): o["fdiv"] = dv * adj
            st = {k: v for k, v in o.items() if k not in ("rev", "fin")}
            late = (x.get("DiscTime") or "23:59") >= "15:00"
            i = cal.searchsorted(pd.Timestamp(x["DiscDate"])); i += int(late and i < len(cal) and cal[i] == pd.Timestamp(x["DiscDate"]))
            out.append(dict(code=c, eff=i, disc=x["DiscDate"], **o))
    return pd.DataFrame(out)


# ---------- 東証：需給 ----------
def jp_short(cal):
    out = []
    for p in sorted((CFG["jp"]["base"] / "需給分析/data/short_positions").glob("*.csv")):
        d = pd.read_csv(p, dtype={"コード": str}); d["残高割合"] = pd.to_numeric(d["残高割合"], errors="coerce")
        d["who"] = d["報告者"].fillna("") + "|" + d["委託者"].fillna("") + "|" + d["ファンド"].fillna(""); d["f"] = p.stem
        out.append(d[["コード", "who", "残高割合", "f"]])
    a = pd.concat(out); R = []
    for c, g in a.groupby("コード"):       # 報告者ごとの最新を足し合わせる。0.5%を割った報告（最後の報告）で消える
        cur = {}
        for f, h in g.groupby("f"):
            for w, v in zip(h["who"], h["残高割合"]):
                if v >= .005: cur[w] = v
                else: cur.pop(w, None)
            R.append((c, bday(f, cal, 1), sum(cur.values()) * 100, len(cur)))
    return pd.DataFrame(R, columns=["code", "eff", "ls", "ls_n"])


def jp_margin(cal):
    out = []
    for p in sorted((CFG["jp"]["base"] / "需給分析/data/margin").glob("*.csv")):
        d = pd.read_csv(p, dtype={"コード": str}); out.append(pd.DataFrame(dict(code=d["コード"], eff=bday(p.stem, cal, 2), mb=d["買残"], ms=d["売残"], mbr=d["買残上場比"], msr=d["売残上場比"])))
    return pd.concat(out)


# ---------- 米国 ----------
def us_events(cal):
    r = pd.read_parquet(out_dir("us") / "ext" / "sec.parquet"); r["eff"] = cal.searchsorted(pd.to_datetime(r["filed"])) + 1
    r = r.sort_values(["code", "eff", "end"]); ta = r["ta"].where(r["ta"] > 0); k = np.where(r["form"] == "10-K", 1.0, 4.0)
    o = pd.DataFrame(dict(code=r["code"], eff=r["eff"], disc=r["filed"]))
    o["yoy_np"] = clip((r["ni"] - r["ni_p"]) / ta * k, 1); o["yoy_op"] = clip((r["op"] - r["op_p"]) / ta * k, 1)
    o["yoy_sa"] = clip(r["rev"] / r["rev_p"].where(r["rev_p"] > 0) - 1, 2); o["acc_sa"] = o["yoy_sa"] - o.groupby("code")["yoy_sa"].shift(1)
    o["roa"] = clip(r["ni"] / ta * k, 1); o["margin"] = clip(r["op"] / r["rev"].where(r["rev"] > 0), 2); o["lev"] = clip(r["eq"] / ta, 1)
    o["sh"] = r["sh"].where(r["sh"] > 1e4)          # 書類に書かれた当時の株数のまま使う（株価も当時の値に戻して掛ける）
    o["ni_a"], o["eq"] = r["ni"] * k, r["eq"]; o["fin"] = 1
    return o


def us_short(cal):
    r = pd.read_parquet(out_dir("us") / "ext" / "si.parquet"); r = r.sort_values(["code", "date"]); r["eff"] = bday(r["date"], cal, 9)
    r["si_dtc"] = np.log1p((r["si"] / r["adv"].where(r["adv"] > 0)).clip(0, 100)); p = r.groupby("code")["si"].shift(1); p3 = r.groupby("code")["si"].shift(6)
    r["si_ch"] = np.log((r["si"] + 1) / (p + 1)).clip(-1, 1); r["si_ch3"] = np.log((r["si"] + 1) / (p3 + 1)).clip(-2, 2)
    return r[["code", "eff", "si", "si_dtc", "si_ch", "si_ch3"]]


def us_analyst(cal):
    """アナリストの変更1件ずつ（Yahoo の履歴）"""
    out = []; t0 = cal[0].timestamp()
    for p in (US / "fundamentals" / "raw_analyst").glob("*.json"):
        try: d = json.load(open(p))
        except Exception: continue
        s = [d]; h = None
        while s and h is None:
            x = s.pop()
            if isinstance(x, dict):
                if "upgradeDowngradeHistory" in x: h = (x["upgradeDowngradeHistory"] or {}).get("history") or []
                else: s += list(x.values())
            elif isinstance(x, list): s += x
        for x in h or []:
            e = x.get("epochGradeDate") or 0
            if e < t0: continue
            a, b = x.get("currentPriceTarget") or 0, x.get("priorPriceTarget") or 0
            out.append((p.stem, e, {"up": 1, "down": -1}.get(x.get("action"), 0), float(clip(np.log(a / b), .7)) if a > 0 and b > 0 else np.nan))
    r = pd.DataFrame(out, columns=["code", "e", "ud", "pt"]); d = pd.to_datetime(r["e"], unit="s", utc=True).dt.tz_convert("America/New_York").dt.tz_localize(None).dt.normalize()
    r["eff"] = cal.searchsorted(d) + 1; return r.drop(columns="e")


# ---------- 日付×銘柄の行に当てる ----------
def asof(ev, cols, codes, D, S, maxage):
    """各行（日付の位置 D・銘柄の位置 S）に、eff≦D の最新の値。maxage 営業日より古いものは使わない。age も返す"""
    pos = {c: i for i, c in enumerate(codes)}; ev = ev[ev["code"].isin(pos)].copy(); ev["s"] = ev["code"].map(pos)
    ev = ev.sort_values(["s", "eff"], kind="stable"); key = ev["s"].values.astype("int64") * 100000 + ev["eff"].values
    k = S.astype("int64") * 100000 + D; i = np.searchsorted(key, k, side="right") - 1
    ok = (i >= 0); i0 = np.maximum(i, 0); ok &= ev["s"].values[i0] == S; age = D - ev["eff"].values[i0]; ok &= age <= maxage
    R = {c: np.where(ok, ev[c].values[i0].astype("float32"), np.nan).astype("float32") for c in cols}
    R["_age"] = np.where(ok, age, np.nan).astype("float32"); return R


def window(ev, col, codes, D, S, n, how="sum"):
    """直近 n 営業日の合計・平均・件数"""
    pos = {c: i for i, c in enumerate(codes)}; e = ev[ev["code"].isin(pos) & ev[col].notna()].copy(); e["s"] = e["code"].map(pos); e = e.sort_values(["s", "eff"], kind="stable")
    key = e["s"].values.astype("int64") * 100000 + e["eff"].values; cs = np.r_[0, np.cumsum(e[col].values)]; k = S.astype("int64") * 100000
    b = np.searchsorted(key, k + D, side="right"); a = np.searchsorted(key, k + np.maximum(D - n + 1, 0), side="left"); c = b - a; v = cs[b] - cs[a]
    return (np.where(c > 0, v / np.maximum(c, 1), np.nan) if how == "mean" else c if how == "count" else v).astype("float32")


# ---------- クオンツ戦略：業種・ベータ（両市場）、割安・質（東証） ----------
def sectors(m, codes):
    if m == "jp":
        d = pd.read_csv(JP / "tickers" / "sectors.csv", dtype=str, encoding="utf-8-sig").set_index("code")["sector33"]
    else:
        d = pd.read_csv(US / "tickers" / "us_sectors.csv", dtype=str, encoding="utf-8-sig", keep_default_na=False).set_index("code")
        n = d["industry"].value_counts(); d = d["industry"].where(d["industry"].map(n) >= 8, d["sector"])   # 小さい業種は大分類で
    return pd.Series(codes).map(d[~d.index.duplicated()]).fillna("").values


def quant_price(m, C, V, D, S):
    """業種の勢い・業種に対する相対の値動き・ベータ。すべて日付 t までの株価だけ"""
    lc = np.log(C.values.astype("float32")); r = np.clip(np.diff(lc, axis=0, prepend=np.nan), -.7, .7); T, N = r.shape
    t20 = (C * V).rolling(20, min_periods=10).mean().values; liq = np.nan_to_num(t20) >= CFG[m]["min_turn"]; del t20
    sec = sectors(m, C.columns); names = sorted(set(sec) - {""}); rl = np.where(liq, r, np.nan)
    with np.errstate(all="ignore"):
        import warnings; warnings.simplefilter("ignore")
        IR = np.stack([np.nanmean(rl[:, sec == n], axis=1) for n in names], axis=1); MR = np.nanmean(rl, axis=1)
    del rl; IR = np.nan_to_num(IR); MR = np.nan_to_num(MR); CI = np.vstack([np.zeros(IR.shape[1]), IR.cumsum(axis=0)]); CM = np.r_[0, MR.cumsum()]
    si = np.array([names.index(x) if x else -1 for x in sec])[S]; ok = si >= 0
    ind = lambda n: np.where(ok, CI[D + 1, si] - CI[np.maximum(D + 1 - n, 0), si], np.nan) - (CM[D + 1] - CM[np.maximum(D + 1 - n, 0)])
    own = lambda n: lc[D, S] - lc[np.maximum(D - n, 0), S] - (CM[D + 1] - CM[np.maximum(D + 1 - n, 0)])
    F = {"q_ind250": ind(250), "q_ind20": ind(20)}
    for n in (5, 20, 250): F[f"q_rel{n}"] = np.clip(own(n) - F.get(f"q_ind{n}", ind(n)), -3, 3)
    beta = np.full(len(D), np.nan, "float32"); iv = beta.copy(); u = np.unique(D); order = np.argsort(D, kind="stable"); st = np.searchsorted(D[order], u); en = np.r_[st[1:], len(D)]
    for d, a, b in zip(u, st, en):
        ix = order[a:b]; w = slice(max(1, d - 249), d + 1); x = r[w][:, S[ix]]; y = MR[w][:, None]; g = np.isfinite(x); n = g.sum(axis=0); x = np.nan_to_num(x)
        my = (g * y).sum(0) / np.maximum(n, 1); mx = x.sum(0) / np.maximum(n, 1); vy = (g * y ** 2).sum(0) / np.maximum(n, 1) - my ** 2; vx = (x ** 2).sum(0) / np.maximum(n, 1) - mx ** 2
        be = ((x * y).sum(0) / np.maximum(n, 1) - mx * my) / np.maximum(vy, 1e-9); q = n >= 120; beta[ix] = np.where(q, be, np.nan); iv[ix] = np.where(q, np.sqrt(np.maximum(vx - be ** 2 * vy, 0)), np.nan)
    F["q_beta"], F["q_ivol"] = beta, iv
    return F


def neutral(x, D, sec):
    """同じ日・同じ業種の真ん中との差"""
    d = pd.DataFrame(dict(x=x, d=D, s=sec)); return (d["x"] - d.groupby(["d", "s"])["x"].transform("median")).where(d["s"] != "").values.astype("float32")


def jp_value(C):
    """当時分かっていた財務（決算期末＋3か月。クオンツ戦略の fund_pit.pkl、2016-08〜2026-09）。
    その後は fundamentals_by_year.csv から同じ決まりで足す。値は「いまの株数」での1株あたりにそろえる"""
    cal = C.index; W = JP / "ポートフォリオ最適化/改善_中_20261001/work/株分析/ポートフォリオ最適化/スマートベータ_20260925/smartbeta_mv/cache"
    keep = out_dir("jp") / "value_hist.parquet"      # クラウドでも使えるように、必要な列だけ写しておく
    if not keep.exists():
        f = pd.read_pickle(W / "fund_pit.pkl"); mc = pd.read_pickle(W / "panel.pkl")["mcap"]; f["code"] = f["コード"].astype(str)
        k = mc.stack().rename("mc"); k.index.names = ["date", "code"]; k = k.reset_index(); k["code"] = k["code"].astype(str); f = f.merge(k, on=["date", "code"]); i = np.minimum(cal.searchsorted(f["date"], side="right") - 1, len(cal) - 1)
        pos = {c: j for j, c in enumerate(C.columns)}; j = f["code"].map(pos); g = j.notna(); f, i = f[g], i[g.values]; px = C.values[i, j[g].astype(int)]; ps = px / (f["mc"].values * 1e8); ta = f["総資産"].where(f["総資産"] > 0)
        pd.DataFrame(dict(code=f["code"].values, date=f["date"].values, eps=f["当期純利益"].values * ps, bps=f["自己資本"].values * ps, dps=f["一株配当"].values * f["発行済株式数"].values * ps,
                          roe=clip((f["当期純利益"] / f["自己資本"].where(f["自己資本"] > 0)).values, 1), cfoa=clip((f["営業CF"] / ta).values, 1), eqr=(f["自己資本比率(%)"] / 100).values)).to_parquet(keep)
    h = pd.read_parquet(keep); y = pd.read_csv(JP / "fundamentals" / "fundamentals_by_year.csv", dtype={"コード": str}, encoding="utf-8-sig")
    y["av"] = pd.to_datetime(y["決算期"], errors="coerce") + pd.DateOffset(months=3); y = y[y["av"] > h["date"].max()]; ta = y["総資産"].where(y["総資産"] > 0)
    n = pd.DataFrame(dict(code=y["コード"].values, date=y["av"].values, eps=y["EPS"].values, bps=y["BPS"].values, dps=y["一株配当"].values, roe=clip((y["当期純利益"] / y["自己資本"].where(y["自己資本"] > 0)).values, 1), cfoa=clip((y["営業CF"] / ta).values, 1), eqr=(y["自己資本比率(%)"] / 100).values))
    e = pd.concat([h, n]); e["eff"] = cal.searchsorted(pd.to_datetime(e["date"])) + 1
    return e


def features(m, C, D, S, V=None, want=None):
    """{まとまり: {材料名: 行の値}}。C・V は終値・出来高の表、D・S は行の位置。want で必要なまとまりだけ"""
    need = lambda g: want is None or g in want
    cal, codes = C.index, C.columns; cl = C.values; px = cl[D, S]; lc = np.log(cl); G = {}; sec = sectors(m, codes)[S]; raw = px * raw_factor(m, C).values[D, S]
    if need("業種・ベータ"): G["業種・ベータ"] = quant_price(m, C, V, D, S)
    if m == "jp" and need("割安・質"):
        a = asof(jp_value(C), ["eps", "bps", "dps", "roe", "cfoa", "eqr"], codes, D, S, 400); z = {"bp": clip(a["bps"] / px, 5), "ep": clip(a["eps"] / px, 1), "dy": clip(a["dps"] / px, .2)}
        G["割安・質"] = {**{f"v_{k}": v for k, v in z.items()}, **{f"v_{k}_i": neutral(v, D, sec) for k, v in z.items()}, "v_roe": a["roe"], "v_cfoa": a["cfoa"], "v_eqr": a["eqr"]}
    if want is not None and not set(want) & {"決算", "需給", "信用残", "アナリスト"}: return {g: {k: np.asarray(v, dtype="float32") for k, v in f.items()} for g, f in G.items()}
    ev = (jp_events if m == "jp" else us_events)(cal)
    # 発表の翌日（知ることができた最初の日）の値動き。市場の真ん中との差
    mr = np.nanmedian(np.diff(lc, axis=0, prepend=np.nan), axis=1); pos = {c: i for i, c in enumerate(codes)}; ev = ev[ev["code"].isin(pos)].copy()
    i, s = ev["eff"].values, ev["code"].map(pos).values; ok = (i > 0) & (i < len(cal)); rc = np.full(len(ev), np.nan); rc[ok] = lc[i[ok], s[ok]] - lc[i[ok] - 1, s[ok]] - mr[i[ok]]; ev["react"] = clip(rc, .5)
    if m == "jp":
        a = asof(ev, ["yoy_np", "yoy_op", "yoy_sa", "roe", "eqar", "prog", "fgr", "feps", "bps", "fdiv", "react"], codes, D, S, 130)
        E = {f"e_{k}": a[k] for k in ("yoy_np", "yoy_op", "yoy_sa", "roe", "eqar", "prog", "fgr", "react")}; E["e_age"] = a["_age"]
        E["e_ep"], E["e_bp"], E["e_dy"] = (clip(a["feps"] / px, .5), clip(a["bps"] / px, 5), clip(a["fdiv"] / px, .2)); E["e_rev60"] = window(ev, "rev", codes, D, S, 60)
        G["決算"] = E
        q = jp_short(cal); a = asof(q, ["ls", "ls_n"], codes, D, S, 400); st = q["eff"].min(); on = D >= st + 20
        b = asof(q, ["ls"], codes, D - 20, S, 400); z = np.nan_to_num(a["ls"])
        G["需給"] = {"s_ls": np.where(on, z, np.nan), "s_ls_n": np.where(on, np.nan_to_num(a["ls_n"]), np.nan), "s_ls20": np.where(D >= st + 40, z - np.nan_to_num(b["ls"]), np.nan)}
        q = jp_margin(cal); a = asof(q, ["mb", "ms", "mbr", "msr"], codes, D, S, 6); b = asof(q, ["mb"], codes, D - 5, S, 6)
        G["信用残"] = {"m_mbr": a["mbr"], "m_msr": a["msr"], "m_ratio": np.log((a["ms"] + 100) / (a["mb"] + 100)), "m_ch5": clip(np.log((a["mb"] + 100) / (b["mb"] + 100)), 2)}
    else:
        a = asof(ev, ["yoy_np", "yoy_op", "yoy_sa", "acc_sa", "roa", "margin", "lev", "sh", "ni_a", "eq", "react"], codes, D, S, 130)
        E = {f"e_{k}": a[k] for k in ("yoy_np", "yoy_op", "yoy_sa", "acc_sa", "roa", "margin", "lev", "react")}; E["e_age"] = a["_age"]; mc = a["sh"] * raw
        E["e_ep"], E["e_bp"] = clip(a["ni_a"] / mc, 1), clip(a["eq"] / mc, 5); E["e_ep_i"], E["e_bp_i"] = neutral(E["e_ep"], D, sec), neutral(E["e_bp"], D, sec); G["決算"] = E
        q = us_short(cal); b = asof(q, ["si", "si_dtc", "si_ch", "si_ch3"], codes, D, S, 25)
        G["需給"] = {"s_sir": np.clip(b["si"] / a["sh"], 0, 1), "s_dtc": b["si_dtc"], "s_ch": b["si_ch"], "s_ch3": b["si_ch3"]}
        q = us_analyst(cal); G["アナリスト"] = {"a_ud20": window(q, "ud", codes, D, S, 20), "a_ud60": window(q, "ud", codes, D, S, 60), "a_pt20": window(q, "pt", codes, D, S, 20, "mean"),
                                       "a_pt60": window(q, "pt", codes, D, S, 60, "mean"), "a_n60": window(q, "ud", codes, D, S, 60, "count")}
    return {g: {k: np.asarray(v, dtype="float32") for k, v in f.items()} for g, f in G.items()}


JA2 = {"業種・ベータ": "業種の勢い・ベータ", "割安・質": "割安さ・財務の質", "決算": "決算・割安さ", "需給": "空売り", "信用残": "信用残", "アナリスト": "アナリストの変更"}
