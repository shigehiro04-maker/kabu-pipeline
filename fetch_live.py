#!/usr/bin/env python3
"""主要指数の「いまの値」を取り直して公開する（15分おき。2026-11-24 作成。東証版・米国版で同じファイル）

フォルダ名で公開先を切り替える（~/米国株分析＝米国版 us-charts、それ以外＝東証版 kabu-charts）。
2026-12-21：東証版・米国版とも、主要指数ダッシュボードの全指数を取り、動いているものは全部15分ごとに出すように変更
（利用者の依頼：東証版を開くと米国の指標が、米国版を開くと東証の指標が止まっていた）。値ごとに属する取引日（"day"）を持つ。
- 日本の指数（日経平均・TOPIX・日経平均VI）：東証の取引時間（日本時間 平日 9:00〜15:40）は Yahoo の現在値。
  それ以外で米国の先物が動いている間は、日経平均だけ CME の日経平均先物（NIY=F・円建て）の「東証の大引けからの値動き」を
  日経平均の終値に掛けた換算値（"fut": true。属する日は次の東証の取引日）。TOPIX・日経平均VI は終値のまま。
- 米国の指数・金利・VIX：米国の取引時間（米東部 平日 9:25〜16:20）は Yahoo の現在値。時間外（先物が動いている間＝
  米東部 日曜18:00〜金曜17:00、毎日17:00〜18:00は休み）は、ダウ・S&P500・NASDAQ100 を先物（YM=F・ES=F・NQ=F）の
  前日比で終値から換算（"fut": true。属する日は trade_day）。NASDAQ総合・SOX・ラッセル2000・VIX・10年金利は終値のまま。
- ドル円・原油・金・ビットコイン：どちらかの市場が動いている間はいつでも現在値。
- どの市場も動いていないとき（土日など）は何もしない。--force で時間外も実行。--no-push で送らずにファイルだけ作る。
ページ側は add_live.py（各値の "day" がページのその指数の最終日より新しいときだけ書き換える）。
"""
import base64, csv, datetime, json, subprocess, sys
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent
SITE = BASE / "data" / "charts"
OUT = SITE / "live_indices.json"
JST = ZoneInfo("Asia/Tokyo")
US = BASE.name == "米国株分析"

REPO = "shigehiro04-maker/us-charts" if US else "shigehiro04-maker/kabu-charts"
NYT = ZoneInfo("America/New_York")
JPK = {"nikkei225": "^N225", "topix": "1306.T", "nikkei_vi": "^NKVI.OS"}
USK = {"dow": "^DJI", "sp500": "^GSPC", "nasdaq": "^IXIC", "ndx": "^NDX", "sox": "^SOX", "rut": "^RUT",
       "vix": "^VIX", "us10y": "^TNX"}
H24 = {"usdjpy": "JPY=X", "wti": "CL=F", "gold": "GC=F", "btc": "BTC-USD"}
if US:
    JPK.pop("topix")           # 米国版の主要指数ダッシュボードには TOPIX が無い
KEYS = {**JPK, **USK, **H24}
EXT_FUT = {"dow": "YM=F", "sp500": "ES=F", "ndx": "NQ=F"}   # 米国の時間外：指数 → 先物
NK_FUT = "NIY=F"                                             # 東証の時間外：日経平均 → CME 日経平均先物（円建て）
TZ = NYT if US else JST

DAILY_PREV = ("JPY=X", "BTC-USD")   # 日足の1本前の終値
FUT_PREV = ("CL=F", "GC=F")         # 先物：取引所の区切り（米東部 17:00）より前の最後の値（＝前日の清算に近い終値）


def fut_cut(now=None, ext=False):
    """先物の値動きの起点（取引所の区切り 米東部 17:00）。ext=True は米国の指数の換算用：
    引け後の 16:00〜17:00 は、その日の終値に前日からの値動きを二重に掛けないよう、当日 16:00 を起点にする（2026-12-22）"""
    now = now or datetime.datetime.now(NYT)
    if ext and now.weekday() < 5 and now.hour == 16:
        return now.replace(hour=16, minute=0, second=0, microsecond=0)
    b = now.replace(hour=17, minute=0, second=0, microsecond=0)
    if now < b:
        b -= datetime.timedelta(days=1)
    while b.weekday() >= 5:            # 土日の区切りは金曜の 17:00
        b -= datetime.timedelta(days=1)
    return b


def fut_prev(yf, sym, b=None):
    b = b or fut_cut()
    h = yf.Ticker(sym).history(period="5d", interval="1h")["Close"].dropna()
    h = h[h.index < b]
    return float(h.iloc[-1]) if len(h) else float("nan")


def _within(now, o, c):
    if now.weekday() >= 5:
        return False
    t = now.hour * 60 + now.minute
    return o[0] * 60 + o[1] <= t <= c[0] * 60 + c[1]


def jp_session(jst):
    return _within(jst, (9, 0), (15, 40))


def us_session(ny):
    return _within(ny, (9, 25), (16, 20))


def in_extended(now):
    """米国の時間外で先物が動いている間（now は米東部時間）。日曜18:00〜金曜17:00、毎日17:00〜18:00は休み"""
    wd, h = now.weekday(), now.hour
    if wd == 5:                     # 土曜
        return False
    if wd == 6:                     # 日曜は 18:00 から
        return h >= 18
    if h == 17:                     # 毎日の休み
        return False
    if wd == 4 and h >= 17:         # 金曜は 17:00 まで
        return False
    return True


def trade_day(now):
    """時間外の値が属する取引日（米東部 16:00 以降と日曜は次の平日）"""
    d = now.date()
    if now.weekday() >= 5 or now.hour >= 16:
        d += datetime.timedelta(days=1)
        while d.weekday() >= 5:
            d += datetime.timedelta(days=1)
    return d.strftime("%Y-%m-%d")


def next_jp_day(jst):
    """東証の時間外の値が属する取引日（15:40 以降と土日は次の平日。祝日は考えない）"""
    d = jst.date()
    if jst.weekday() >= 5 or jst.hour * 60 + jst.minute > 15 * 60 + 40:
        d += datetime.timedelta(days=1)
        while d.weekday() >= 5:
            d += datetime.timedelta(days=1)
    return d.strftime("%Y-%m-%d")


def fut_tile(base, close, fsym, fprev, cut):
    # fprev・cut（起点の先物の値と時刻）は fetch_mkt_intraday.py が日中グラフを同じ換算で描くのに使う（2026-12-22）
    diff = close - base
    return {"close": round(close, 4), "prev": round(base, 4), "chg": round(diff / base * 100, 4),
            "dir": 1 if diff > 0 else -1 if diff < 0 else 0, "nd": 2, "suf": "", "csuf": "%",
            "fut": True, "fsym": fsym, "fprev": round(fprev, 4), "cut": cut.isoformat()}


def tile(k, last, prev):
    rate, diff = k == "us10y", last - prev
    chg = diff if rate or k in ("vix", "nikkei_vi", "usdjpy") else diff / prev * 100
    return {"close": round(last, 4), "prev": round(prev, 4), "chg": round(chg, 4),
            "dir": 1 if diff > 0 else -1 if diff < 0 else 0,
            "nd": 0 if k == "btc" else 2, "suf": "%" if rate else "",
            "csuf": "pt" if rate else "" if k in ("vix", "nikkei_vi") else "円" if k == "usdjpy" else "%"}


def last_bar(yf, sym):
    """いちばん新しい5分足の時刻（取れなければ None）"""
    try:
        h = yf.Ticker(sym).history(period="5d", interval="5m")["Close"].dropna()
        return h.index[-1].to_pydatetime() if len(h) else None
    except Exception:
        return None


def bar_days(yf, sym):
    """5分足から 日付→その日の最後の値。Yahoo の日足は前日の行が抜けることがあるため（2026-12-25 に 12/24 が抜けていた）"""
    out = {}
    try:
        for t, v in yf.Ticker(sym).history(period="5d", interval="5m")["Close"].dropna().items():
            out[t.date().isoformat()] = float(v)
    except Exception:
        pass
    return out


def prev_mid(yf, sym):
    """24時間動くものの前日の終わりの値。前日の最後の30分の5分足が欠けているときは、当日の最初の足を使う（取得先によって欠けるため。2026-12-25）"""
    try:
        h = yf.Ticker(sym).history(period="5d", interval="5m")["Close"].dropna()
        d0 = h.index[-1].normalize()
        a, b = h[h.index < d0], h[h.index >= d0]
        if (d0 - a.index[-1]).total_seconds() <= 1800:
            return float(a.iloc[-1])
        if (d0 - a.index[-1]).total_seconds() < 86400 and (b.index[0] - d0).total_seconds() <= 1800:
            return float(b.iloc[0])
    except Exception:
        pass
    return None


def with_pd(yf, k, day, t):
    """pd＝その値の前の取引日。ページは、手元の日足の最後が pd ならその正式な終値を前日比の基準にする（2026-12-25）"""
    p = [d for d in bar_days(yf, KEYS[k]) if d < day]
    return dict(t, day=day, **({"pd": max(p)} if p else {}))


def halted(yf, sym, minutes=60):
    """休場・短縮取引で止まっているか（5分足が60分より古い。2026-12-25）。確かめられないときは動いているとみなす"""
    t = last_bar(yf, sym)
    return t is not None and (datetime.datetime.now(NYT) - t).total_seconds() > minutes * 60


def fetch_eod(keys, limit):
    """動いていない指数の確定した終値（"eod": true。limit＝終値が確定している最後の日。2026-12-25）
    これまでは何も出さず、ページを作った時点の値のまま取り残されていた"""
    import yfinance as yf
    out = {}
    for k in keys:
        try:
            if k == "topix":
                # TOPIX は日付つきの日足が Yahoo に無い。大引け後、当日の取引があった日だけ現在値ページの値を使う
                now = datetime.datetime.now(JST)
                if limit != now.date() or not jp_trading_today(limit.isoformat()):
                    continue
                sys.path.insert(0, str(BASE / "株価指数"))
                import topix_yjp
                q = topix_yjp.quote()
                out[k] = dict(tile(k, q["price"], round(q["price"] - q["chg"], 2)), day=limit.isoformat(), eod=True)
                continue
            c = yf.Ticker(KEYS[k]).history(period="10d", interval="1d")["Close"].dropna()
            c = c[[d.date() <= limit for d in c.index]]
            if len(c) >= 2 and c.iloc[-1] > 0 and c.iloc[-2] > 0:
                day, B = c.index[-1].date().isoformat(), bar_days(yf, KEYS[k])
                if any(day < d <= limit.isoformat() for d in B):
                    print(f"  {k} は最新の日足がまだ無いので出しません")
                    continue
                p = max([d for d in B if d < day], default=None)
                prev = float(c.iloc[-2])
                if p and c.index[-2].date().isoformat() < p:      # 前日の行が抜けているときは5分足の最後の値
                    prev = B[p]
                out[k] = dict(tile(k, float(c.iloc[-1]), prev), day=day, eod=True, **({"pd": p} if p else {}))
        except Exception as ex:
            print(f"  {k} の終値は取れませんでした: {ex}")
    return out


def us_trading_today(ny):
    """米国の休場日の判定：S&P500 の5分足に今日の分があるか（寄り付き直後の数分は先物換算のまま）"""
    import yfinance as yf
    t = last_bar(yf, "^GSPC")
    return t is None or t.astimezone(NYT).date() == ny.date()


def fetch_us_ext():
    """米国の時間外：ダウ・S&P500・NASDAQ100 は先物の前日比で終値から換算"""
    import yfinance as yf
    tiles, cut = {}, fut_cut(ext=True)
    for k, fsym in EXT_FUT.items():
        try:
            if halted(yf, fsym):
                print(f"  {k}（{fsym}）先物は休みのようです（終値を出す）")
                continue
            base = float(yf.Ticker(KEYS[k]).fast_info["last_price"])      # 指数の直近の終値（時間外は動かない）
            flast = float(yf.Ticker(fsym).fast_info["last_price"])
            fprev = fut_prev(yf, fsym, cut)
        except Exception as ex:
            print(f"  {k}（{fsym}）取れませんでした: {ex}")
            continue
        if base > 0 and flast > 0 and fprev > 0:
            tiles[k] = fut_tile(base, base * flast / fprev, fsym, fprev, cut)
    return tiles


def fetch_nk_ext():
    """東証の時間外：日経平均を CME 日経平均先物（NIY=F）の「日経平均の大引け（15:30）時点からの値動き」で換算"""
    import yfinance as yf
    try:
        d = yf.Ticker("^N225").history(period="10d", interval="1d")["Close"].dropna()
        base, bday = float(d.iloc[-1]), d.index[-1].date()
        f = yf.Ticker(NK_FUT).history(period="5d", interval="5m")["Close"].dropna()
        cut = datetime.datetime.combine(bday, datetime.time(15, 30), JST)
        fb = f[f.index <= cut]
        if len(f) and (datetime.datetime.now(JST) - f.index[-1].to_pydatetime()).total_seconds() > 3600:
            print(f"  nikkei225（{NK_FUT}）先物は休みのようです（終値を出す）")
            return {}
        if not len(fb) or not len(f) or f.index[-1] <= cut:
            print(f"  nikkei225（{NK_FUT}）大引け後の先物の値がありません")
            return {}
        fprev, flast = float(fb.iloc[-1]), float(f.iloc[-1])
    except Exception as ex:
        print(f"  nikkei225（{NK_FUT}）取れませんでした: {ex}")
        return {}
    if not (base > 0 and fprev > 0 and flast > 0):
        return {}
    return {"nikkei225": fut_tile(base, base * flast / fprev, NK_FUT, fprev, cut)}


def topix_prev(today):
    """主要指数ダッシュボードのデータから、今日より前の TOPIX の終値"""
    p = BASE / "株価指数" / "data" / "topix.csv"
    last = None
    try:
        with open(p, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                d = (r.get("Date") or r.get("date") or "")[:10]
                if d and d < today and r.get("Close"):
                    last = float(r["Close"])
    except Exception:
        pass
    return last


def fetch(today, only=None):
    import yfinance as yf
    tiles = {}
    for k, sym in KEYS.items():
        if only is not None and k not in only:
            continue
        try:
            fi = yf.Ticker(sym).fast_info
            last = float(fi["last_price"])
            prev = float(fi["regular_market_previous_close"] or "nan")   # 公式の前日終値（日足の終値と一致）
            if sym in FUT_PREV:
                prev = fut_prev(yf, sym)
            elif sym in DAILY_PREV:
                # 先物・為替・暗号資産は Yahoo の前日終値が1日古いことがあるので、日足の1本前（いまの足の前）の終値
                # 2026-12-25：日足は前日の行が抜けることがあるので、5分足の前の日の最後の値（為替は土日を飛ばす）
                B = bar_days(yf, sym)
                D = sorted(d for d in B if sym == "BTC-USD" or datetime.date.fromisoformat(d).weekday() < 5)
                prev = prev_mid(yf, sym) or (B[D[-2]] if len(D) >= 2 else float("nan"))
            elif not prev > 0:
                prev = float(fi["previous_close"])
        except Exception as ex:
            print(f"  {k}（{sym}）取れませんでした: {ex}")
            continue
        if not (last > 0 and prev > 0):
            continue
        if k == "topix":
            # 2026-11-25：TOPIX そのものの現在値（Yahoo!ファイナンス 998405.T、株価指数/topix_yjp.py）。取れないときは ETF 換算
            try:
                sys.path.insert(0, str(BASE / "株価指数"))
                import topix_yjp
                q = topix_yjp.quote()
                last, prev = q["price"], round(q["price"] - q["chg"], 2)
            except Exception as ex:
                print(f"  topix（Yahoo!ファイナンス）取れませんでした: {ex}（ETF 換算を使う）")
                base = topix_prev(today)
                if not base:      # クラウドには TOPIX の日足が無いので、ETF の前日比だけ渡し、ページの正式な終値に掛ける（2026-12-25）
                    tiles[k] = dict(tile(k, last / prev, 1.0), rel=True, close=round(last / prev, 7))
                    continue
                last, prev = base * last / prev, base
        tiles[k] = tile(k, last, prev)
    return tiles


def jp_trading_today(today):
    """祝日の判定：日経平均の日足に今日の行があるか（寄り付き後）"""
    try:
        import yfinance as yf
        h = yf.Ticker("^N225").history(period="5d", interval="1d")
        return len(h) and str(h.index[-1])[:10] == today
    except Exception:
        return True


def push(text):
    path = OUT.name
    r = subprocess.run(["gh", "api", f"repos/{REPO}/contents/{path}", "--jq", ".sha"],
                       capture_output=True, text=True)
    sha = r.stdout.strip() if r.returncode == 0 else ""
    args = ["gh", "api", "-X", "PUT", f"repos/{REPO}/contents/{path}",
            "-f", f"message=live {datetime.datetime.now(JST):%Y-%m-%d %H:%M}",
            "-f", "content=" + base64.b64encode(text.encode()).decode()]
    if sha:
        args += ["-f", f"sha={sha}"]
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode != 0:
        print("  送信に失敗:", (r.stderr or r.stdout).strip()[-300:])
        return False
    return True


def main():
    force, nopush = "--force" in sys.argv, "--no-push" in sys.argv
    jst, ny = datetime.datetime.now(JST), datetime.datetime.now(NYT)
    jp_on = jp_session(jst)
    if jp_on and not force and not jp_trading_today(jst.strftime("%Y-%m-%d")):
        print(f"{jst:%m/%d %H:%M} 東証は休場のようです（日本の指数は先物換算か終値のまま）")
        jp_on = False
    us_on = us_session(ny)
    if us_on and not force and not us_trading_today(ny):
        print(f"{jst:%m/%d %H:%M} 米国は休場か寄り付き前のようです（先物換算か終値）")
        us_on = False
    us_ext = not us_on and in_extended(ny)
    if not force and not (jp_on or us_on or us_ext):
        return
    tiles, notes = {}, []
    # 日本の指数
    jday = jst.strftime("%Y-%m-%d")
    if jp_on or force:
        import yfinance as yf
        for k, v in fetch(jday, only=tuple(JPK)).items():
            tiles[k] = with_pd(yf, k, jday, v)
        notes.append("東証")
    elif us_on or us_ext:
        for k, v in fetch_nk_ext().items():
            tiles[k] = dict(v, day=next_jp_day(jst))
        notes.append("日経先物")
    # 米国の指数・金利・VIX
    if us_on or (force and not us_ext):
        uday = ny.strftime("%Y-%m-%d")
        import yfinance as yf
        for k, v in fetch(uday, only=tuple(USK)).items():
            tiles[k] = with_pd(yf, k, uday, v)
        notes.append("米国")
    elif us_ext:
        uday = trade_day(ny)
        for k, v in fetch_us_ext().items():
            tiles[k] = dict(v, day=uday)
        notes.append("米国先物")
    # ドル円・原油・金・ビットコイン（属する日は、東証版は日本の日付、米国版は米国の取引日）
    hday = (ny.strftime("%Y-%m-%d") if us_on else trade_day(ny)) if US else jday
    # sd＝日中グラフの区切りでの日付（原油・金＝米東部18:00から翌日、ビットコインと米国版のドル円＝世界標準時）
    import yfinance as yf
    udate = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    fdate = (ny + datetime.timedelta(hours=6)).strftime("%Y-%m-%d")
    stop = [k for k in ("wti", "gold") if halted(yf, H24[k])]
    for k, v in fetch(hday, only=tuple(k for k in H24 if k not in stop)).items():
        tiles[k] = dict(v, day=hday, sd=fdate if k in ("wti", "gold") else udate if k == "btc" or US else jday)
    # 動いていない指数は、確定した終値を出す（2026-12-25）
    one = datetime.timedelta(days=1)
    ulim = ny.date() if ny.hour * 60 + ny.minute > 16 * 60 + 20 else ny.date() - one
    jlim = jst.date() if jst.hour * 60 + jst.minute > 15 * 60 + 40 else jst.date() - one
    flim = ny.date() if ny.hour >= 17 or stop and ny.hour >= 14 else ny.date() - one
    for ks, lim in ((JPK, jlim), (USK, ulim), (stop, flim)):
        for k, v in fetch_eod([k for k in ks if k not in tiles], lim).items():
            tiles[k] = v
    if len(tiles) < 4:
        print(f"{jst:%m/%d %H:%M} 取れた指数が少ないので送りません（{len(tiles)}件）")
        return
    own = (jp_on or force) if not US else us_on
    data = {"at": jst.strftime("%Y-%m-%d %H:%M"), "day": max([v["day"] for v in tiles.values() if not v.get("eod")] or [jday]),
            "ny": ny.strftime("%Y-%m-%d %H:%M"), "market": "us" if US else "jp", "open": bool(own),
            "session": "regular" if own else "extended", "jp": "regular" if jp_on else "fut",
            "us": "regular" if us_on else "extended" if us_ext else "closed", "tiles": tiles}
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    SITE.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    ok = True if nopush else push(text)
    print(f"{jst:%m/%d %H:%M}（米東部 {ny:%H:%M}・{'/'.join(notes)}）{len(tiles)}指数 " + ("作成のみ" if nopush else "公開" if ok else "公開失敗")
          + "  " + " ".join(f"{k}={v['close']}{'*' if v.get('fut') else '終' if v.get('eod') else ''}@{v['day'][5:]}" for k, v in tiles.items()))


if __name__ == "__main__":
    main()
