#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
EPS・PER・株数・自己資本・CF・配当・外貨建ての会社を、決算短信の公式値で点検して直す（東証版）  2026-12-22 作成

run_fundamentals.sh が reconcile_edinet.py の直後に毎営業日呼ぶ。CSV は毎回 Yahoo の元データから作り直されるので、
この点検・修正も毎回かかる（決算が新しくなれば、新しい短信の値で自動的に直る）。通信は外貨の為替だけ（保存して使い回す）。

なぜ必要か（2026-12-22 の全銘柄点検で見つかったもの）:
  1. Yahoo の EPS が誤っている（6302 は 257円 が 5,331円、4502 は赤字なのにプラス）→ PER が桁違いになる
  2. 財務がドル・リンギット建ての会社（6269・7699・9257・4875・1773）を円に直さず PER・PBR を計算していた
  3. 株数が期末のままで、その後の自社株の消却・増資が入っていない（7203 は約8%多い）
  4. 自己資本・総資産・CF に Yahoo の誤りがある（6594 の自己資本など）
  5. 配当利回りが「その年に支払った配当」で、会社の年間配当とずれる → 短信の年間配当に変える

公式値: fundamentals/jq_summary（J-Quants）＋ jq_summary_tdnet（TDnet）。同じ期に開示が複数あるとき（訂正・会計基準の変更）は、
純利益が表の値と合うもののうち新しいものを使う（8725 は IFRS に組み替えた短信が後から出たため）。
株式分割の前後で短信の1株の値・株数の書き方が会社ごとに違うので、分割比で割った値・割らない値のうち、
「純利益÷株数」に近いほうを選ぶ。どちらとも合わないものは直さず「要確認」に出す。

出力:
  fundamentals/verify/official_fix.csv      直した値（1行＝1銘柄×1項目）
  fundamentals/verify/official_review.csv   自動では決められず直していないもの
"""
import json
import math
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

import jq_files

BASE = Path(__file__).resolve().parent
F = BASE / "fundamentals"
V = F / "verify"
FX_CACHE = F / "fx_jpy_period.json"
NEAR = math.log(1.35)
MONEY = ["売上高", "売上原価", "売上総利益", "営業利益", "税引前利益", "当期純利益", "総資産", "自己資本", "流動資産", "流動負債",
         "営業CF", "投資CF", "財務CF", "フリーCF", "有利子負債", "純有利子負債", "現金同等物", "投下資本", "EBITDA", "減価償却費",
         "支払利息", "特別損益前純利益", "長期借入金", "株式発行収入"]
PER_SHARE = ["BPS", "EPS", "一株配当"]
JPY = ("JPY", "nan", "")


def fl(v):
    try:
        return float(v) if v not in ("", None) else np.nan
    except (TypeError, ValueError):
        return np.nan


def ok(*v):
    return all(x is not None and not pd.isna(x) for x in v)


def code4(c):
    c = str(c)
    return c[:4] if len(c) == 5 and c[4] == "0" else c


def gap(a, b):
    """対数でみた離れ具合。符号が違う・0 のときは無限大"""
    return abs(math.log(a / b)) if ok(a, b) and a * b > 0 else math.inf


def rd(v, n=2):
    return None if not ok(v) or math.isinf(v) else round(float(v), n)


def div(a, b, k=1.0):
    return a / b * k if ok(a, b) and b else np.nan


def load_docs():
    """本決算の短信 {(コード, 期末): [開示の古い順]} と、株数の載った最新の短信 {コード: (期末, 開示日, 総数, 自己株)}"""
    fy, sh = {}, {}
    for fp in jq_files.files():
        try:
            rows = json.loads(fp.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        for x in rows if isinstance(rows, list) else []:
            t = str(x.get("DocType", ""))
            if "FinancialStatements" not in t or "REIT" in t:
                continue
            c, iss = code4(x.get("Code")), fl(x.get("ShOutFY"))
            if ok(iss) and iss > 0:
                tr = fl(x.get("TrShFY"))
                k = (str(x.get("CurPerEn")), str(x.get("DiscDate")))
                if c not in sh or k >= sh[c][:2]:
                    sh[c] = (*k, iss, 0.0 if pd.isna(tr) else tr)
            if x.get("CurPerType") == "FY":
                fy.setdefault((c, x.get("CurPerEn")), []).append(x)
    for v in fy.values():
        v.sort(key=lambda x: ("_Consolidated_" in str(x["DocType"]), str(x.get("DiscDate")), str(x.get("DiscTime") or "")))
    return fy, sh


def pick(docs, ni):
    """表の純利益と 2% 以内で合う短信のうち新しいもの。無ければ連結の最新"""
    if not docs:
        return None
    if ok(ni):
        m = [d for d in docs if ok(fl(d.get("NP"))) and abs(fl(d["NP"]) - ni) <= max(abs(ni) * 0.02, 1.5e6)]
        if m:
            return m[-1]
    return docs[-1]


def split_products(sp, code, since):
    """since の少し前（権利落ち日は効力発生日の1〜4日前）より後の分割比の積の候補（1 を含む）"""
    s = sp.get(code)
    if s is None:
        return [1.0]
    out, g = [1.0], 1.0
    for d, r in reversed(s):
        if d < pd.Timestamp(since) - pd.Timedelta(days=5):
            break
        g *= r
        out.append(g)
    return out


def split_in_year(sp, code, per):
    """その決算期の途中に分割があったか（年間配当が分割前後の混ざった合計になっていることがある）"""
    e = pd.Timestamp(per)
    return any(e - pd.Timedelta(days=370) < d <= e for d, _ in sp.get(code, []))


def fx_rate(ccy, day):
    """その日の「1<通貨>＝何円」。Yahoo の為替の終値を保存して使い回す"""
    try:
        c = json.loads(FX_CACHE.read_text())
    except (OSError, ValueError):
        c = {}
    k = f"{ccy}:{day}"
    if k not in c:
        try:
            import yfinance as yf
            d = pd.Timestamp(day)
            h = yf.download(f"{ccy}JPY=X", start=str((d - pd.Timedelta(days=10)).date()),
                            end=str((d + pd.Timedelta(days=1)).date()), progress=False, auto_adjust=False)["Close"].dropna()
            c[k] = float(np.asarray(h).ravel()[-1])
            FX_CACHE.write_text(json.dumps(c))
        except Exception as e:  # noqa  為替が取れない期は直さず、要確認に出す
            print(f"為替 {k} が取れません: {str(e)[:80]}")
            return None
    return c[k]


def main():
    rk = dict(dtype={"コード": str}, encoding="utf-8-sig", low_memory=False)
    by = pd.read_csv(F / "fundamentals_by_year.csv", **rk)
    la = pd.read_csv(F / "fundamentals_latest.csv", **rk)
    for d in (by, la):
        for c in MONEY + PER_SHARE + ["発行済株式数", "発行済株式総数", "PER", "PBR", "PSR", "配当利回り(%)", "時価総額",
                                      "時価総額(自己株式除く)", "自己資本比率(%)", "総資本増加率(%)"]:
            if c in d.columns:
                d[c] = pd.to_numeric(d[c], errors="coerce").astype(float)
    s = pd.read_csv(BASE / "data/splits.csv", dtype={"code": str}).sort_values("ex_date")
    sp = {c: [(pd.Timestamp(d), float(r)) for d, r in zip(g["ex_date"], g["ratio"])] for c, g in s.groupby("code")}
    ext = {}
    if (F / "shares_external.csv").exists():
        e = pd.read_csv(F / "shares_external.csv", dtype={"コード": str}, encoding="utf-8-sig").drop_duplicates("コード", keep="last")
        ext = {c: (float(q), str(d)) for c, q, d in zip(e["コード"], e["外部株数"], e["取得日"])}
    fy, shdoc = load_docs()
    log, review = [], []

    def note(c, name, per, item, a, b, src):
        log.append(dict(コード=c, 銘柄名=name, 決算期=per, 項目=item, 直す前=a, 直した後=b, 出どころ=src))

    def ask(c, name, per, item, a, b, why):
        review.append(dict(コード=c, 銘柄名=name, 決算期=per, 項目=item, 表の値=a, 公式値=b, 理由=why))

    # ---------------------------------------------------------------- 1. いまの株数（総数・自己株を除く）
    cur = {}
    for r in la.to_dict("records"):
        c, ours = r["コード"], r["発行済株式総数"]
        if c not in shdoc:
            continue
        per, disc, iss, tr = shdoc[c]
        cand = split_products(sp, c, per)
        q, got = ext.get(c, (np.nan, ""))
        if any(d >= pd.Timestamp(got) for d, _ in sp.get(c, [])) if got else True:
            q = np.nan               # 株探の値を取った後に分割があれば、その値は使わない
        ref = q if ok(q) else ours   # 分割の前後の見分けは、株探の「いまの株数」があればそれを優先する
        f = min(cand, key=lambda k: gap(iss * k, ref)) if ok(ref) else cand[-1]
        if len(cand) > 1 and ok(ref) and gap(iss * f, ref) > NEAR:
            ask(c, r["銘柄名"], per, "発行済株式総数", ref, iss * f, "分割の前後どちらの株数とも合わない")
            continue
        tot, src = iss * f, f"決算短信 {disc}"
        # 株探の値が短信より後に取ったものなら、そちらが新しい（短信の後の増資・消却。普通株だけを数える点も JPX と同じ）
        if ok(q) and got > disc:
            tot, src = q, f"株探 {got}"
        # 短信の後に総数が減っていれば自己株の消却（自己株を除く株数は変わらない）、増えていれば新株の発行とみる
        net0, tot0 = (iss - tr) * f, iss * f
        net = net0 + tot - tot0 if tot >= tot0 else (net0 if net0 <= tot else tot * net0 / tot0)
        if net <= tot * 0.3:
            ask(c, r["銘柄名"], per, "自己株式数", tr * f, tot, "自己株が総数の7割超")
            continue
        cur[c] = (tot, net)
        if not ok(ours) or abs(ours / tot - 1) > 0.005:
            note(c, r["銘柄名"], per, "発行済株式総数（いま）", ours, tot, src)

    # ---------------------------------------------------------------- 2. 年ごとの表
    touched = set()
    back = {}        # 除いた決算期 {コード: (除いた期, 使う期)}
    basis = {}       # {コード: [(決算期, 直した株数÷元の株数, 分割比の候補)]}
    new_rows = []
    # 前の期末から60日以内の「決算期」（9444 の 2026-05-08 など、決算期の途中の開示を本決算と読んだもの）は除く
    drop, seen = set(), {}
    for i, c, per in sorted(zip(by.index, by["コード"], by["決算期"]), key=lambda z: (z[1], str(z[2]))):
        if isinstance(per, str):
            if c in seen and (pd.Timestamp(per) - pd.Timestamp(seen[c])).days < 60:
                drop.add(i)
                note(c, "", per, "短すぎる決算期を除く", per, seen[c], "前の期末から60日以内")
                back[c] = (per, seen[c])
                continue
            seen[c] = per
    by = by.drop(index=drop)
    newest = by.groupby("コード")["決算期"].max().to_dict()
    std = {}
    for (c, per), v in sorted(fy.items(), key=lambda z: str(z[0][1])):
        std[c] = str(v[-1]["DocType"]).split("_")[-1]
    for r in by.to_dict("records"):
        new_rows.append(r)
        c, per, name = r["コード"], r["決算期"], r["銘柄名"]
        if not isinstance(per, str):
            continue
        docs, ccy = fy.get((c, per)), str(r["通貨"])
        foreign = ccy not in JPY
        if foreign:      # すべての金額と1株の値を円に直す
            d = docs[-1] if docs else None
            rate = div(fl(d.get("TA")), r["総資産"]) if d else np.nan      # 短信の円換算と同じレート
            if not ok(rate) or not rate:
                rate = fx_rate(ccy, per)
            if not ok(rate):
                ask(c, name, per, "通貨", ccy, "JPY", "為替が取れない")
                continue
            for k in MONEY + PER_SHARE:
                if ok(r.get(k)):
                    r[k] = r[k] * rate
            r["通貨"] = "JPY"
            touched.add(c)
            note(c, name, per, "通貨を円に換算", ccy, round(rate, 3), "決算短信の円換算" if d else "期末の為替")
        d = pick(docs, r["当期純利益"])
        if d is None:
            continue
        src = f"決算短信 {d.get('DiscDate')}"
        if foreign:
            for k, t in (("売上高", "Sales"), ("営業利益", "OP"), ("当期純利益", "NP")):
                if ok(fl(d.get(t))):
                    r[k] = fl(d[t])
        ni = r["当期純利益"]
        same_ni = ok(ni, fl(d.get("NP"))) and abs(fl(d["NP"]) - ni) <= max(abs(ni) * 0.02, 1.5e6)

        # 過去の期は、Yahoo が会計基準の変更などでさかのぼって直した値を持っていることがあるので、
        # 基準が変わった会社は総資産・自己資本・CF を直さず、それ以外も 15% 超のずれだけ直す（reconcile_edinet.py と同じ考え方）
        is_new = per == newest.get(c)
        same_std = is_new or str(d["DocType"]).split("_")[-1] == std.get(c)
        lo = 1 if is_new else 7.5

        def put(k, v, tol, floor):
            a = r[k]
            if not ok(v) or (ok(a) and abs(a - v) <= max(abs(v) * tol, floor)):
                return False
            r[k] = v
            note(c, name, per, k, a, v, src)
            touched.add(c)
            return True

        # 総資産・自己資本（短信の純資産は少数株主分を含むので 総資産×自己資本比率。比率の0.1%刻みの丸めは許す）
        ta, ar = fl(d.get("TA")), fl(d.get("EqAR"))
        p1 = put("総資産", ta, 0.02 * lo, 1e7) if same_std else False
        if ok(ta, ar) and ar and same_std:
            p1 |= put("自己資本", ta * ar, max(0.02 * lo, 0.0006 / abs(ar)), 2e7)
        if p1:
            r["自己資本比率(%)"] = rd(div(r["自己資本"], r["総資産"], 100))
        # CF は3つそろって同じ短信の値にする（年がずれている銘柄があるため）
        cf = {"営業CF": fl(d.get("CFO")), "投資CF": fl(d.get("CFI")), "財務CF": fl(d.get("CFF"))}
        if ok(*cf.values()) and same_std:
            big = max(abs(v) for v in cf.values())
            if any(not ok(r[k]) or abs(r[k] - v) > max(0.05 * abs(v) * (1 if is_new else 3), 0.02 * big * (1 if is_new else 3), 2e7) for k, v in cf.items()):
                for k, v in cf.items():
                    note(c, name, per, k, r[k], v, src)
                    r[k] = v
                r["フリーCF"] = cf["営業CF"] + cf["投資CF"]
                touched.add(c)
        # その期の株数（いまの株数の数え方にそろえる）
        iss, tr = fl(d.get("ShOutFY")), fl(d.get("TrShFY"))
        prods = split_products(sp, c, per)
        base = cur[c][0] if c in cur else r["発行済株式総数"]
        if ok(iss, base) and iss > 0:
            k = min(prods, key=lambda z: gap(iss * z, base))
            if len(prods) == 1 or gap(iss * k, base) < math.log(1.6):
                n2 = (iss - (0 if pd.isna(tr) else tr)) * k
                if n2 > 0:
                    basis.setdefault(c, []).append((per, div(iss * k, r["発行済株式総数"]), prods))
                    put("発行済株式総数", iss * k, 0.005, 0)
                    put("発行済株式数", n2, 0.01, 0)
        shs = r["発行済株式数"]
        e = div(ni, shs)
        # EPS
        t, old, new = fl(d.get("EPS")), r["EPS"], np.nan
        if ok(t, e) and same_ni:
            if t * e < 0:            # 短信側の符号の誤り（278A）
                new = e
            else:
                k = min(prods, key=lambda z: gap(t / z, e))
                new = t / k if (len(prods) == 1 or gap(t / k, e) < NEAR) else e
        elif ok(e) and ok(old) and (old * e < 0 or gap(old, e) > NEAR):
            new = e                  # 短信と純利益が合わない期は「純利益÷株数」
        if ok(new) and (not ok(old) or abs(old - new) > max(abs(new) * 0.01, 0.02)):
            r["EPS"] = rd(new, 4 if abs(new) < 10 else 2)
            note(c, name, per, "EPS", old, r["EPS"], src)
            touched.add(c)
        # BPS
        b, b0 = fl(d.get("BPS")), div(r["自己資本"], shs)
        if ok(b, b0) and b * b0 > 0:
            k = min(prods, key=lambda z: gap(b / z, b0))
            b0 = b / k if gap(b / k, b0) < 0.1 else b0
        put("BPS", rd(b0), 0.01, 0.02)
        # 一株配当＝会社の年間配当
        dv, tot, pay = fl(d.get("DivAnn")), fl(d.get("DivTotalAnn")), fl(d.get("PayoutRatioAnn"))
        ref, new = np.nan, np.nan
        if ok(tot) and tot > 0:
            ref = div(tot, shs)
        elif ok(pay, r["EPS"]) and pay > 0 and r["EPS"] > 0:
            ref = pay * r["EPS"]
        if ok(dv) and dv == 0:
            new = 0.0
        elif ok(dv):
            if len(prods) == 1 and not split_in_year(sp, c, per):
                new = dv
            elif ok(ref):
                k = min(prods, key=lambda z: gap(dv / z, ref))
                new = dv / k if gap(dv / k, ref) < math.log(1.2) else ref
            else:
                ask(c, name, per, "一株配当", r["一株配当"], dv, "分割の前後どちらの配当か決められない")
        elif ok(ref):
            new = ref
        put("一株配当", rd(new, 4), 0.005, 0.005)
    # 短信の無い古い期も、同じ分割の反映漏れなら同じ比で直す（7242 の2023・2024年3月期など）
    for r in new_rows:
        b = sorted(basis.get(r["コード"], []))
        if not b or not isinstance(r["決算期"], str) or r["決算期"] >= b[0][0]:
            continue
        k = next((z for z in b[0][2] if z != 1 and gap(b[0][1], z) < 0.1), None)
        if k:
            for c in ("発行済株式数", "発行済株式総数"):
                r[c] = r[c] * k if ok(r[c]) else r[c]
            for c in PER_SHARE:
                r[c] = rd(r[c] / k, 4) if ok(r[c]) else r[c]
            note(r["コード"], r["銘柄名"], r["決算期"], "分割の反映漏れ（全項目）", 1, k, "同じ銘柄の新しい期と同じ比")
    by = pd.DataFrame(new_rows, columns=by.columns)

    # ---------------------------------------------------------------- 3. 最新の表を作り直す
    g = {c: x.sort_values("決算期", ascending=False).to_dict("records") for c, x in by[by["決算期"].notna()].groupby("コード")}
    out = []
    for r in la.to_dict("records"):
        out.append(r)
        c, px = r["コード"], r["株価"]
        if c in back and str(r["決算期"]) == back[c][0]:
            r["決算期"] = back[c][1]
            touched.add(c)
        x = [y for y in g.get(c, []) if y["決算期"] <= str(r["決算期"])]
        if not x or x[0]["決算期"] != r["決算期"]:
            continue
        y = x[0]
        if c in touched:
            for k in MONEY + PER_SHARE + ["通貨", "自己資本比率(%)"]:
                if k in r and k in y and ok(y[k]):
                    r[k] = y[k]
            for n, sfx in ((1, "_前期"), (2, "_前々期")):
                for k in ("売上高", "営業利益", "当期純利益"):
                    if len(x) > n and ok(x[n][k]):
                        r[k + sfx] = x[n][k]
            r["営業利益率(%)"] = rd(div(r["営業利益"], r["売上高"], 100))
            for k, col in (("売上高", "売上高成長率(%)"), ("営業利益", "営業利益成長率(%)")):
                p = r[k + "_前期"]
                r[col] = rd(div(r[k] - p, p, 100)) if ok(r[k], p) else None
            if len(x) > 1 and ok(y["総資産"], x[1]["総資産"]):
                r["総資本増加率(%)"] = rd(div(y["総資産"] - x[1]["総資産"], x[1]["総資産"], 100))
        if c in cur:
            r["発行済株式総数"], r["発行済株式数"] = cur[c]
            # 期末から株数が1.5倍超に増えた（大量の増資・統合）なら、いまの株数で1株の値を計算し直す
            m = div(cur[c][1], y["発行済株式数"])
            if ok(m) and m > 1.5:
                r["EPS"] = rd(div(r["当期純利益"], cur[c][1]), 4)
                r["BPS"] = rd(div(r["自己資本"], cur[c][1]), 4)
        if not ok(px):
            continue
        if ok(r["発行済株式総数"]):
            r["時価総額"] = round(px * r["発行済株式総数"])
        if ok(r["発行済株式数"]):
            r["時価総額(自己株式除く)"] = round(px * r["発行済株式数"])
        for k, col in (("EPS", "PER"), ("BPS", "PBR")):
            if ok(r[k]):
                r[col] = rd(div(px, r[k]))
        if ok(r["売上高"]):
            r["PSR"] = rd(div(r["時価総額"], r["売上高"]))
        if ok(r["一株配当"]):
            r["配当利回り(%)"] = rd(div(r["一株配当"], px, 100))
    la = pd.DataFrame(out, columns=la.columns)

    # Yahoo に設備投資の額が無い期は、フリーCF に営業CF がそのまま入っている（約5%）→ 営業CF＋投資CF（2026-12-24）
    # 金融4業種は投資CF が有価証券の売買なので触らない
    def fcf_fix(d):
        o, i = pd.to_numeric(d["営業CF"], errors="coerce"), pd.to_numeric(d["投資CF"], errors="coerce")
        m = (pd.to_numeric(d["フリーCF"], errors="coerce") == o) & (o != 0) & (i < 0) & ~d["業種"].isin(
            ["銀行業", "保険業", "証券、商品先物取引業", "その他金融業"])
        d.loc[m, "フリーCF"] = (o + i)[m]
        return m
    for r in by[fcf_fix(by)].to_dict("records"):
        note(r["コード"], r["銘柄名"], r["決算期"], "フリーCF", r["営業CF"], r["フリーCF"], "営業CF＋投資CF（Yahoo に設備投資なし）")
    fcf_fix(la)

    by.to_csv(F / "fundamentals_by_year.csv", index=False, encoding="utf-8-sig")
    la.to_csv(F / "fundamentals_latest.csv", index=False, encoding="utf-8-sig")
    V.mkdir(exist_ok=True)
    pd.DataFrame(log, columns=["コード", "銘柄名", "決算期", "項目", "直す前", "直した後", "出どころ"]) \
        .to_csv(V / "official_fix.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(review, columns=["コード", "銘柄名", "決算期", "項目", "表の値", "公式値", "理由"]) \
        .to_csv(V / "official_review.csv", index=False, encoding="utf-8-sig")
    n = Counter(x["項目"] for x in log)
    print(f"公式値で直した: {len({x['コード'] for x in log})} 銘柄 / {len(log)} 項目（" + "・".join(f"{k} {v}" for k, v in n.most_common()) + "）")
    print(f"自動では決められないもの: {len(review)} 件 → fundamentals/verify/official_review.csv")


if __name__ == "__main__":
    main()
