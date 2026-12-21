# -*- coding: utf-8 -*-
"""
auto_inputs.py — ドル円ページの「手で入れていた数字」を自動で用意する（2026-12-21）

すべて無料・登録なしの公開ページから取る。どれかが取れなくても前回の値で続ける。

  refresh(pol, http_get, warn)   … policy.json に次を書き込む（update_usdjpy.py から呼ぶ）
     meetings   FOMC（FRB公式の日程表）・日銀会合（日銀公式の開催日一覧）
     releases   米CPI・雇用統計の発表日（米労働統計局の発表予定表）
     consensus  CPI・雇用統計の市場予想（Forex Factory の週間カレンダー。発表の週に載る）
     prob       次の会合の利上げ織り込み確率
                  FOMC … FF金利先物（Yahoo、ZQ）から計算
                  日銀 … 無料の先物データが無いため、日本1年債の織り込み回数を1年間の会合数で割った目安
  scores(df, macro, pol)         … 方向性スコアの5材料と例外フィルターを、最新のデータから採点する
  fill_consensus(macro, pol)     … us_macro.csv の空いている市場予想・発表日を埋める（手で入れた値は変えない）
"""
from __future__ import annotations

import calendar
import json
import math
import re
from datetime import date, datetime, timedelta, timezone

import pandas as pd

JST = timezone(timedelta(hours=9))
FOMC_URL = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
BOJ_URL = "https://www.boj.or.jp/mopo/mpmsche_minu/index.htm"
BLS_URL = "https://www.bls.gov/schedule/news_release/{}.htm"
FF_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
ZQ_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{}?interval=1d&range=5d"
MON = {m: i for i, m in enumerate(calendar.month_abbr) if m}
MCODE = "FGHJKMNQUVXZ"            # 先物の限月記号（1月〜12月）
FF_COLS = {"CPI y/y": "cpi_yoy_f", "Core CPI y/y": "core_cpi_yoy_f", "CPI m/m": "cpi_mom_f",
           "Core CPI m/m": "core_cpi_mom_f", "Non-Farm Employment Change": "payrolls_chg_f",
           "Unemployment Rate": "unemp_f"}


def _text(raw: bytes) -> str:
    return raw.decode("utf-8", errors="replace")


def _plain(t: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t).replace("&nbsp;", " "))


# ---------------------------------------------------------------- 会合・発表の日程

def parse_fomc(t: str) -> list[dict]:
    out = []
    parts = re.split(r"(20\d\d) FOMC Meetings", t)
    for y, body in zip(parts[1::2], parts[2::2]):
        for mon, dd in re.findall(r'fomc-meeting__month[^>]*>\s*<strong>([^<]+)</strong>.*?'
                                  r'fomc-meeting__date[^>]*>([^<]+)<', body, re.S):
            m = re.match(r"\s*(\d+)-(\d+)(\*?)\s*$", dd)
            if not m:                                    # 臨時会合・書面決議など
                continue
            ms = [MON.get(x.strip()[:3]) for x in mon.split("/")]
            if None in ms:
                continue
            s, e = date(int(y), ms[0], int(m[1])), date(int(y), ms[-1], int(m[2]))
            out.append({"date": s.isoformat(), "end": e.isoformat(), "who": "FOMC",
                        "note": "経済見通し（SEP・ドットチャート）" if m[3] else ""})
    return out


def parse_boj(t: str) -> list[dict]:
    out = []
    parts = re.split(r"(20\d\d)年 金融政策決定会合", _plain(t))
    for y, body in zip(parts[1::2], parts[2::2]):
        for m in re.finditer(r"(\d+)月\s*(\d+)日（.）・(?:(\d+)月\s*)?(\d+)日（.）\s*(?:\[[^\]]*\])?\s*(\d+月|-)", body):
            s = date(int(y), int(m[1]), int(m[2]))
            e = date(int(y), int(m[3] or m[1]), int(m[4]))
            out.append({"date": s.isoformat(), "end": e.isoformat(), "who": "日銀",
                        "note": "" if m[5] == "-" else "展望レポート"})
    return out


def parse_bls(t: str, kind: str) -> list[dict]:
    out = []
    for rm, ry, m, d, y in re.findall(r"([A-Z][a-z]+) (20\d\d) ([A-Z][a-z]{2})[a-z]*\.? (\d{1,2}), (20\d\d) \d\d:\d\d [AP]M",
                                      _plain(t)):
        a, b = MON.get(rm[:3]), MON.get(m)
        if a and b:
            out.append({"date": date(int(y), b, int(d)).isoformat(), "kind": kind, "ref": f"{ry}-{a:02d}"})
    return out


# ---------------------------------------------------------------- 市場予想

def _num(s: str):
    m = re.match(r"\s*(-?[\d.,]+)\s*([%KM]?)", s or "")
    if not m or not m[1].strip(",."):
        return None
    v = float(m[1].replace(",", ""))
    return v * 1000 if m[2] == "M" else v             # 雇用者数は千人単位（K はそのまま）


def parse_consensus(raw: bytes, releases: list[dict]) -> dict:
    ref_of = {(r["date"], r["kind"]): r["ref"] for r in releases}
    out: dict[str, dict] = {}
    for e in json.loads(raw):
        col = FF_COLS.get(e.get("title")) if e.get("country") == "USD" else None
        v = _num(e.get("forecast")) if col else None
        if v is None:
            continue
        d = e["date"][:10]
        kind = "jobs" if col in ("payrolls_chg_f", "unemp_f") else "cpi"
        y, m = int(d[:4]), int(d[5:7])
        ref = ref_of.get((d, kind)) or (f"{y - 1}-12" if m == 1 else f"{y}-{m - 1:02d}")
        out.setdefault(ref, {})[col] = v
    return out


def fill_consensus(macro: pd.DataFrame, pol: dict) -> pd.DataFrame:
    cons = pol.get("consensus", {})
    rel = {(r["ref"], r["kind"]): r["date"] for r in pol.get("releases", [])}
    macro = macro.copy()
    for c in list(FF_COLS.values()) + ["cpi_release", "jobs_release"]:
        if c not in macro.columns:
            macro[c] = pd.NA
        macro[c] = macro[c].astype(object)
    for i, r in macro.iterrows():
        ref = str(r["date"])[:7]
        new = dict(cons.get(ref, {}))
        new["cpi_release"], new["jobs_release"] = rel.get((ref, "cpi")), rel.get((ref, "jobs"))
        for c, v in new.items():
            if v is not None and pd.isna(r[c]):
                macro.at[i, c] = v
    return macro


# ---------------------------------------------------------------- 利上げの織り込み確率

def _zq(http_get, y: int, m: int) -> float:
    """FF金利先物が示す、その月の平均の政策金利（%）"""
    j = json.loads(http_get(ZQ_URL.format(f"ZQ{MCODE[m - 1]}{y % 100:02d}.CBT")))
    p = float(j["chart"]["result"][0]["meta"]["regularMarketPrice"])
    if not 85 < p < 101:
        raise ValueError(f"先物の値がおかしい: {p}")
    return 100 - p


def _next(pol, who, today):
    ms = sorted((m for m in pol.get("meetings", []) if m["who"] == who and m["end"] >= today), key=lambda m: m["end"])
    return ms


def fomc_prob(pol: dict, http_get, today: str) -> dict:
    ms = _next(pol, "FOMC", today)
    e = date.fromisoformat(ms[0]["end"])
    now = float(pol["us"]["policy_rate"])
    ny, nm = (e.year + 1, 1) if e.month == 12 else (e.year, e.month + 1)
    if any(m["end"][:7] == f"{ny}-{nm:02d}" for m in ms):
        # 翌月にも会合がある：会合の月の平均から、会合後の日数ぶんを割り戻す
        n = calendar.monthrange(e.year, e.month)[1]
        after = (_zq(http_get, e.year, e.month) * n - now * e.day) / max(n - e.day, 1)
    else:
        after = _zq(http_get, ny, nm)                  # 翌月に会合が無い：翌月の平均＝会合後の金利
    return {"p": round((after - now) / float(pol.get("step", .25)), 3), "end": ms[0]["end"], "src": "FF金利先物から計算"}


def boj_prob(pol: dict, today: str) -> dict:
    ms = _next(pol, "日銀", today)
    lim = (date.fromisoformat(today) + timedelta(days=365)).isoformat()
    k = max(len([m for m in ms if m["end"] <= lim]), 6)
    n = (float(pol["jp"]["y1"]) - float(pol["jp"]["policy_rate"])) / float(pol.get("step", .25))
    return {"p": round(n / k, 3), "end": ms[0]["end"], "src": f"1年債の織り込み{n:+.1f}回÷会合{k}回の目安"}


# ---------------------------------------------------------------- まとめて更新

def refresh(pol: dict, http_get, warn) -> list[str]:
    today = datetime.now(JST).date().isoformat()
    done = []

    def step(name, fn):
        try:
            done.append(f"{name}={fn()}")
        except Exception as e:
            warn(f"{name}を自動で更新できませんでした（前回の値のまま）: {type(e).__name__}: {str(e)[:120]}")

    def meetings(who, url, parse):
        got = [m for m in parse(_text(http_get(url))) if m["end"] >= today]
        if len(got) < 3:
            raise ValueError(f"読み取れた予定が{len(got)}件だけ")
        keep = [m for m in pol.get("meetings", []) if m["who"] != who]
        pol["meetings"] = sorted(keep + got, key=lambda m: m["date"])
        return f"{len(got)}件"

    def releases(kind, page):
        got = parse_bls(_text(http_get(BLS_URL.format(page))), kind)
        if len(got) < 2:
            raise ValueError(f"読み取れた発表日が{len(got)}件だけ")
        refs = {r["ref"] for r in got}
        keep = [r for r in pol.get("releases", []) if r["kind"] != kind or r["ref"] not in refs]
        pol["releases"] = sorted(keep + got, key=lambda r: (r["date"], r["kind"]))[-60:]
        return f"{len(got)}件"

    def consensus():
        got = parse_consensus(http_get(FF_URL), pol.get("releases", []))
        for ref, v in got.items():
            pol.setdefault("consensus", {}).setdefault(ref, {}).update(v)
        return f"{sum(map(len, got.values()))}項目"

    step("FOMC日程", lambda: meetings("FOMC", FOMC_URL, parse_fomc))
    step("日銀日程", lambda: meetings("日銀", BOJ_URL, parse_boj))
    step("CPI発表日", lambda: releases("cpi", "cpi"))
    step("雇用統計発表日", lambda: releases("jobs", "empsit"))
    step("市場予想", consensus)

    def prob(k, fn):
        # 会合が変わったあとに前回の確率が残らないよう、取れなければ消す（既定の目安に戻る）
        old = pol.setdefault("prob", {}).pop(k, None)
        try:
            pol["prob"][k] = fn()
        except Exception:
            nxt = _next(pol, "FOMC" if k == "fomc" else "日銀", today)
            if old and nxt and nxt[0]["end"] == old.get("end"):
                pol["prob"][k] = old
            raise
        return f"{pol['prob'][k]['p']:.0%}"
    step("FOMC利上げ確率", lambda: prob("fomc", lambda: fomc_prob(pol, http_get, today)))
    step("日銀利上げ確率", lambda: prob("boj", lambda: boj_prob(pol, today)))
    return done


# ---------------------------------------------------------------- 方向性スコア

def _s(x: float) -> float:
    """−2〜+2、0.5刻み（スライダーと同じ目盛り）"""
    return max(-2.0, min(2.0, math.floor(x * 2 + 0.5) / 2)) + 0.0


def _surprise(r, cols):
    out = []
    for a, nd in cols:
        f = r.get(a + "_f")
        if pd.notna(r.get(a)) and pd.notna(f):
            out.append(round(float(r[a]), nd) - float(f))
    return out


def scores(df: pd.DataFrame, macro: pd.DataFrame | None, pol: dict | None) -> tuple[dict, dict, float, str]:
    """戻り値: 採点, 根拠の短い説明, 例外フィルターの係数, その理由。データが無い材料は0（中立）"""
    v, why = {}, {}

    s2 = df["us2y"] - df["jp2y"]
    d = float(s2.iloc[-1] - s2.iloc[-21]) if len(s2) > 21 else 0.0
    v["日米金利差の方向"], why["日米金利差の方向"] = _s(d / 0.10), f"2年金利差が20営業日で{d:+.2f}pt"

    for name, k, sign in (("FRBのタカ派度", "us", 1), ("日銀のタカ派度", "jp", -1)):
        v[name], why[name] = 0.0, "データなし"
        if pol and pol.get(k):
            n = (float(pol[k]["y1"]) - float(pol[k]["policy_rate"])) / float(pol.get("step", .25))
            v[name], why[name] = _s(sign * n), f"今後1年の利上げ織り込み{n:+.1f}回"

    v["米CPI"], why["米CPI"] = 0.0, "データなし"
    v["米雇用統計"], why["米雇用統計"] = 0.0, "データなし"
    if macro is not None and len(macro):
        c = macro.dropna(subset=["cpi_yoy"])
        if len(c):
            r = c.iloc[-1]
            mon = f"{pd.Timestamp(r['date']).month}月分"
            sp = _surprise(r, [("cpi_yoy", 1), ("core_cpi_yoy", 1), ("cpi_mom", 1), ("core_cpi_mom", 1)])
            if sp:
                a = sum(sp) / len(sp)
                v["米CPI"], why["米CPI"] = _s(a / 0.10), f"{mon}・予想との差 平均{a:+.2f}pt"
            elif len(c) > 1:
                a = float(r["core_cpi_yoy"] - c.iloc[-2]["core_cpi_yoy"])
                v["米CPI"], why["米CPI"] = _s(a / 0.20), f"{mon}・コア前年比が前回から{a:+.1f}pt"
        j = macro.dropna(subset=["payrolls_chg"])
        if len(j):
            r = j.iloc[-1]
            mon = f"{pd.Timestamp(r['date']).month}月分"
            if pd.notna(r.get("payrolls_chg_f")):
                a = float(r["payrolls_chg"]) - float(r["payrolls_chg_f"])
                u = _surprise(r, [("unemp", 1)])
                lab = f"{mon}・雇用者数 予想比{a:+,.0f}千人"
                u = u[0] if u else 0.0
            else:
                a = float(r["payrolls_chg"] - j["payrolls_chg"].iloc[-13:-1].mean())
                lab = f"{mon}・雇用者数 1年平均比{a:+,.0f}千人"
                u = float(r["unemp"] - j["unemp"].iloc[-2]) if len(j) > 1 else 0.0
            v["米雇用統計"] = _s(a / 50 - u / 0.10 * 0.5)
            why["米雇用統計"] = lab + (f"・失業率{u:+.1f}pt" if abs(u) > 0.04 else "")

    vix = df["vix"].dropna() if "vix" in df else []
    x = float(vix.iloc[-1]) if len(vix) else 0.0
    return v, why, (0.5 if x >= 25 else 1.0), (f"VIX {x:.1f}（25以上で自動的に半分に割引）" if x else "")
