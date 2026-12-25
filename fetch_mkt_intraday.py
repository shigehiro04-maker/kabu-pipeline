#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""マーケット概況と主要指数ダッシュボードの指数タイルに描く「日中の動き」（5分足）を取る（Yahoo Finance・無料。2026-11-25 作成）

東証版・米国版で同じファイル（フォルダ名 米国株分析＝米国、それ以外＝東証）。
  出力: data/market/intraday.json  {"built":…, "s": {キー: {日付: {"v":[値…], "t0":"9:30", "t1":"16:00"}}}}
  各キーの直近3日分（タイルの日付に合うものを make_home.py が選ぶ）。点は多くても約100個に間引く。
  1日の区切り：米国の指数・金利＝米東部の日付、日本の指数＝日本の日付、原油・金の先物＝米東部 18:00〜翌17:00、
  VIX＝米東部 9:30〜16:15、ビットコイン・ドル円（米国版）＝世界標準時の日付、ドル円（東証版）＝その日の最後の値までの24時間。
  TOPIX は Yahoo に無いので ETF（1306.T）の5分足で形だけ取る（数字はタイルの終値に合わせて描く）。
  失敗したキーは前回の値を残す。
  時間外に先物換算で出している指数（ダウ・S&P500・NASDAQ100・日経平均）は、先物の5分足を換算して足す（add_futures。2026-12-22）。
  手動: ~/株分析/.venv/bin/python ~/株分析/fetch_mkt_intraday.py
"""
import datetime, json, sys, time
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent
OUT = BASE / "data" / "market" / "intraday.json"
US = BASE.name == "米国株分析"
NY, JST, UTC = ZoneInfo("America/New_York"), ZoneInfo("Asia/Tokyo"), datetime.timezone.utc

if US:
    KEYS = {"dow": ("^DJI", "ny"), "sp500": ("^GSPC", "ny"), "nasdaq": ("^IXIC", "ny"), "ndx": ("^NDX", "ny"),
            "sox": ("^SOX", "ny"), "rut": ("^RUT", "ny"), "vix": ("^VIX", "nyreg"), "us10y": ("^TNX", "ny"),
            "usdjpy": ("JPY=X", "last24u"), "wti": ("CL=F", "fut"), "gold": ("GC=F", "fut"), "btc": ("BTC-USD", "last24u"),
            # 主要指数ダッシュボードのカード用（2026-12-17）
            "nikkei225": ("^N225", "jst"), "nikkei_vi": ("^NKVI.OS", "jst")}
else:
    KEYS = {"nikkei225": ("^N225", "jst"), "topix": ("1306.T", "jst"), "nikkei_vi": ("^NKVI.OS", "jst"),
            "usdjpy": ("JPY=X", "last24"), "dow": ("^DJI", "ny"), "sp500": ("^GSPC", "ny"), "nasdaq": ("^IXIC", "ny"),
            "sox": ("^SOX", "ny"), "us10y": ("^TNX", "ny"), "wti": ("CL=F", "fut"), "gold": ("GC=F", "fut"),
            "btc": ("BTC-USD", "last24u"),
            # 主要指数ダッシュボードのカード用（2026-12-17）
            "ndx": ("^NDX", "ny"), "rut": ("^RUT", "ny"), "vix": ("^VIX", "nyreg")}
MAXPT = 100


def sessions(ser, mode):
    """5分足（index は時刻つき）を 日付→[(時刻, 値)] に分ける"""
    out = {}
    for ts, v in ser.items():
        if v != v:
            continue
        if mode in ("ny", "nyreg"):
            t = ts.astimezone(NY); d = t.date()
            if mode == "nyreg" and not (9 * 60 + 30 <= t.hour * 60 + t.minute <= 16 * 60 + 15):
                continue      # VIX は時間外（米東部 3:15〜）も計算されるので、株式の取引時間（9:30〜16:15）だけにする
        elif mode in ("jst", "last24"):   # last24u は世界標準時の日付
            t = ts.astimezone(JST); d = t.date()
        elif mode == "fut":           # 米東部 18:00 から次の日の取引
            t = ts.astimezone(NY); d = (t + datetime.timedelta(hours=6)).date()
        else:
            t = ts.astimezone(UTC); d = t.date()
        out.setdefault(d.isoformat(), []).append((t, float(v)))
    if mode == "fut" and out:         # 取引中の原油・金は直近24時間（18:00 に始まった直後に点だけにならないように。2026-12-25）
        d = max(out); e = out[d][-1][0]
        if datetime.datetime.now(NY) - e < datetime.timedelta(minutes=75):
            allp = sorted((p for ps in out.values() for p in ps), key=lambda p: p[0])
            out[d] = [p for p in allp if e - datetime.timedelta(hours=24) < p[0]]
    if mode in ("last24", "last24u"):   # その日の最後の値までの24時間（前の日の分も使う）
        allp = sorted((p for ps in out.values() for p in ps), key=lambda p: p[0])
        out = {d: [p for p in allp if ps[-1][0] - datetime.timedelta(hours=24) < p[0] <= ps[-1][0]] for d, ps in out.items()}
    return out


OPEN = {"ny": (570, 960), "nyreg": (570, 975), "jst": (540, 930)}   # 取引時間（分）


def pack(ps, mode, k, newest):
    """1日分をページ用の形に。p＝取引時間の進み具合（取引中だけ。終わった日は付けない＝横いっぱい）、te＝右端の時刻（2026-12-25）"""
    q = thin(ps)
    if mode == "last24u":             # 区切りは世界標準時、表示は日本時間
        ps = [(t.astimezone(JST), v) for t, v in ps]
    hm = lambda t: f"{t.hour}:{t.minute:02d}"
    end = ps[-1][0] + datetime.timedelta(minutes=5)
    x = {"v": [round(v, 6) for _, v in q], "t0": hm(ps[0][0]), "t1": hm(ps[-1][0]), "te": hm(end)}
    if newest and mode in OPEN:
        o, c = (500, 900) if k == "us10y" else OPEN[mode]
        now = datetime.datetime.now(ps[-1][0].tzinfo)
        m, nm = end.hour * 60 + end.minute, now.hour * 60 + now.minute
        if now.date() == ps[-1][0].date() and nm < c and nm - m < 75:   # 75分：東証の昼休みより長く
            x["p"] = round(min(max((m - o) / (c - o), 0.01), 1), 3)
            x["t0"], x["te"] = f"{o // 60}:{o % 60:02d}", f"{c // 60}:{c % 60:02d}"
    return x


def thin(ps):
    if len(ps) <= MAXPT:
        return ps
    step = len(ps) / MAXPT
    idx = sorted({int(i * step) for i in range(MAXPT)} | {len(ps) - 1})
    return [ps[i] for i in idx]


def add_futures(yf, res):
    """時間外に先物換算で出している指数（直前に fetch_live.py が作った live_indices.json の "fut"）の日中グラフ（2026-12-22）
    先物の5分足を、いまの値と同じ換算（指数の終値 × 先物 ÷ 起点の先物）にして、その値が属する取引日の分として足す。
    指数そのものの5分足がある日は触らない。古い live_indices.json（30分より前）は使わない。"""
    try:
        L = json.load(open(BASE / "data" / "charts" / "live_indices.json", encoding="utf-8"))
        at = datetime.datetime.strptime(L["at"], "%Y-%m-%d %H:%M").replace(tzinfo=JST)
    except Exception:
        return
    if abs((datetime.datetime.now(JST) - at).total_seconds()) > 1800:
        return
    for k, t in L.get("tiles", {}).items():
        if not (t.get("fut") and t.get("fprev") and t.get("cut") and t.get("day")):
            continue
        day, cur = t["day"], res.get(k) or {}
        try:
            cut = datetime.datetime.fromisoformat(t["cut"])
            tz = JST if k == "nikkei225" else NY
            ser = yf.Ticker(t["fsym"]).history(period="5d", interval="5m", auto_adjust=False)["Close"].dropna()
            ps = [(ts.astimezone(tz), t["prev"] * float(v) / t["fprev"]) for ts, v in ser.items() if ts >= cut]
        except Exception as ex:
            print(f"{k}（{t['fsym']}）: 先物の日中グラフは取れませんでした {ex}"); continue
        # 次の取引開始までのうち、どこまで進んだか（5分足の本数で。米国 18:00〜9:30、日経平均 15:30〜9:00）
        total = 198 if k == "nikkei225" else 186 + (12 if cut.hour == 16 else 0)
        prog = round(min(max(len(ps) / total, 0.01), 1), 3)
        ps = thin(ps)
        if not ps or any(d >= day for d in cur):
            continue
        cur = dict(cur)
        cur[day] = {"v": [round(v, 6) for _, v in ps], "t0": f"{ps[0][0].hour}:{ps[0][0].minute:02d}",
                    "t1": f"{ps[-1][0].hour}:{ps[-1][0].minute:02d}", "fut": 1, "p": prog,
                    "te": "9:00" if k == "nikkei225" else "9:30"}
        res[k] = cur
        print(f"{k}（{t['fsym']} 換算）: {day} {len(ps)}点")


def main():
    import yfinance as yf
    try:
        old = json.load(open(OUT, encoding="utf-8")).get("s", {})
    except Exception:
        old = {}
    res, bad = dict(old), 0
    for k, (sym, mode) in KEYS.items():
        ser = None
        for i in range(3):
            try:
                df = yf.Ticker(sym).history(period="5d", interval="5m", auto_adjust=False)
                if df is not None and len(df):
                    ser = df["Close"]; break
            except Exception as ex:
                print(f"{k}: 再試行 {ex}")
            time.sleep(2 + 2 * i)
        if ser is None:
            print(f"{k}（{sym}）: 失敗（前回分を残す）"); bad += 1; continue
        S = sessions(ser, mode)
        keep = {}
        for d in sorted(S)[-3:]:
            if len(S[d]) < 3 and d != max(S):   # いちばん新しい日は寄り付き直後の1点から
                continue
            keep[d] = pack(S[d], mode, k, d == max(S))
        res[k] = keep
        print(f"{k}（{sym}）: " + "、".join(f"{d} {len(x['v'])}点" for d, x in keep.items()))
    # 失敗したキーに残した前回分の先物換算は捨ててから、今回の分を足す
    res = {k: {d: x for d, x in v.items() if not x.get("fut")} for k, v in res.items()}
    add_futures(yf, res)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    json.dump({"built": datetime.datetime.now(JST).strftime("%Y-%m-%d %H:%M"), "s": res},
              open(OUT, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    # 主要指数ダッシュボード（indices.html）が開いたときに読む公開用の写し（2026-12-17）
    try:
        pub = BASE / "data" / "charts" / "idx_intraday.json"
        pub.parent.mkdir(parents=True, exist_ok=True)
        pub.write_text(OUT.read_text(encoding="utf-8"), encoding="utf-8")
    except Exception as ex:
        print("idx_intraday.json の書き出しに失敗:", ex)
    return 1 if bad == len(KEYS) else 0


if __name__ == "__main__":
    sys.exit(main())
