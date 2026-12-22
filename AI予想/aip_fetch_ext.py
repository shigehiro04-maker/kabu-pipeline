"""AI予想：米国の決算（SEC）・空売り残高（FINRA）の過去分を取る。無料・登録不要。
  python aip_fetch_ext.py finra     月2回の空売り残高（2021-06〜。取得済みは飛ばす）→ data/ai_yosou/ext/si.parquet
  python aip_fetch_ext.py sec       companyfacts.zip（約1.4GB）から必要な項目だけ → data/ai_yosou/ext/sec.parquet（zip は消す）"""
import sys, io, json, time, zipfile, datetime as dt
import numpy as np, pandas as pd, requests
from aip_data import *

E = out_dir("us") / "ext"; E.mkdir(exist_ok=True)


def sec_ua():
    """SEC へ名乗る連絡先：クラウドは Secrets の SEC_CONTACT、Mac は sentiment/sec_contact.txt"""
    import os
    c = os.environ.get("SEC_CONTACT") or (US / "sentiment" / "sec_contact.txt").read_text().splitlines()[0].strip()
    return {"User-Agent": "kabu-analysis " + c}


norm = lambda s: "".join(c for c in str(s).upper() if c.isalnum())


def finra():
    codes = {norm(c): c for c in pd.read_csv(US / "tickers" / "us_tickers.csv", dtype=str, keep_default_na=False)["code"]}
    f = E / "si.parquet"; old = pd.read_parquet(f) if f.exists() else pd.DataFrame(columns=["code", "date", "si", "adv"])
    have = set(old["date"].astype(str)); out = [old] if len(old) else []
    bd = pd.bdate_range("2021-06-01", dt.date.today())
    for (y, m), g in pd.Series(bd, bd).groupby([bd.year, bd.month]):
        for part in (g[g.index.day <= 15], g):
            # 基準日＝15日・月末（休みなら直前の営業日）。無ければ1日ずつさかのぼる
            for d in list(part.index[::-1][:4]):
                s = d.strftime("%Y-%m-%d")
                if s in have: break
                if d.date() > dt.date.today() - dt.timedelta(days=9): continue
                r = requests.get(f"https://cdn.finra.org/equity/otcmarket/biweekly/shrt{d:%Y%m%d}.csv", timeout=60); time.sleep(.5)
                if r.status_code != 200 or "|" not in r.text[:300]: continue
                q = pd.read_csv(io.StringIO(r.text), sep="|", dtype=str, keep_default_na=False)
                q["code"] = q["symbolCode"].map(lambda x: codes.get(norm(x))); q = q[q["code"].notna()]
                out.append(pd.DataFrame(dict(code=q["code"], date=s, si=pd.to_numeric(q["currentShortPositionQuantity"], errors="coerce"), adv=pd.to_numeric(q["averageDailyVolumeQuantity"], errors="coerce"))))
                have.add(s); break
    r = pd.concat(out).drop_duplicates(["code", "date"]); r.to_parquet(f); print("FINRA", r["date"].nunique(), "回分", r["date"].min(), r["date"].max(), len(r))


TAG = {"rev": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet", "RevenuesNetOfInterestExpense"],
       "ni": ["NetIncomeLoss", "ProfitLoss"], "op": ["OperatingIncomeLoss"], "eps": ["EarningsPerShareDiluted", "EarningsPerShareBasic"]}
INST = {"eq": ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"], "ta": ["Assets"]}
D = lambda s: dt.date.fromisoformat(s).toordinal()


def one(j):
    """1社：提出書類（accn）ごとに、最新の期間の値と、同じ書類に載っている前年同期の値"""
    g = j.get("facts", {}).get("us-gaap", {}); dei = j.get("facts", {}).get("dei", {}); R = {}
    for k, tags in TAG.items():
        for pr, t in enumerate(tags):
            for u, L in g.get(t, {}).get("units", {}).items():
                if not u.startswith("USD"): continue
                for x in L:
                    if x.get("form", "")[:4] not in ("10-Q", "10-K") or "start" not in x or x["filed"] < "2015-06-01": continue
                    a, b = D(x["start"]), D(x["end"]); n = b - a
                    if not (80 <= n <= 100 or 350 <= n <= 380): continue
                    R.setdefault((x["filed"], x["accn"], x["form"][:4]), {}).setdefault(k, {}).setdefault((n > 200, b), (pr, x["val"]))
    out = []
    for (filed, accn, form), v in R.items():
        o = dict(filed=filed, form=form); ends = [b for k in v.values() for (yr, b) in k if yr == (form == "10-K")]
        if not ends: continue
        last = max(ends)
        if D(filed) - last > 200: continue
        o["end"] = dt.date.fromordinal(last).isoformat()
        for k, z in v.items():
            yr = form == "10-K"; o[k] = z.get((yr, last), (0, None))[1]
            p = [val for (y2, b), (_, val) in z.items() if y2 == yr and 355 <= last - b <= 378]; o[k + "_p"] = p[0] if p else None
        out.append((accn, o))
    if not out: return []
    acc = dict(out)
    for k, tags in INST.items():
        for t in tags:
            for L in g.get(t, {}).get("units", {}).values():
                for x in L:
                    o = acc.get(x["accn"])
                    if o is not None and x["end"] == o["end"] and k not in o: o[k] = x["val"]
    for L in dei.get("EntityCommonStockSharesOutstanding", {}).get("units", {}).values():
        for x in L:
            o = acc.get(x["accn"])
            if o is not None: o["sh"] = max(o.get("sh") or 0, x["val"] or 0)
    return list(acc.values())


def sec():
    ua = sec_ua()
    t = requests.get("https://www.sec.gov/files/company_tickers.json", headers=ua, timeout=60).json(); cik = {}
    for x in t.values(): cik.setdefault(norm(x["ticker"]), x["cik_str"])
    z = E / "companyfacts.zip"
    if not z.exists():
        with requests.get("https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip", headers=ua, stream=True, timeout=120) as r, open(str(z) + ".tmp", "wb") as f:
            r.raise_for_status()
            for c in r.iter_content(1 << 20): f.write(c)
        Path(str(z) + ".tmp").rename(z)
    codes = pd.read_csv(US / "tickers" / "us_tickers.csv", dtype=str, keep_default_na=False)["code"]; out = []; cache = {}
    with zipfile.ZipFile(z) as Z:
        names = set(Z.namelist())
        for i, c in enumerate(codes):
            k = cik.get(norm(c)); n = f"CIK{int(k):010d}.json" if k else None
            if n not in names: continue
            if k not in cache:
                try: cache[k] = one(json.loads(Z.read(n)))
                except Exception as e: cache[k] = []; print(c, str(e)[:80])
            out += [dict(code=c, **o) for o in cache[k]]
            if i % 1000 == 0: print(i, len(out), flush=True)
    r = pd.DataFrame(out).sort_values(["code", "filed"]); r.to_parquet(E / "sec.parquet"); z.unlink()
    print("SEC", r["code"].nunique(), "社", len(r), "書類", r["filed"].min(), r["filed"].max()); print(r[r.code == "AAPL"].tail(3).T)


def sec_update():
    """毎日の更新用：前回以降に 10-Q・10-K を出した会社だけ取り直す（EDGAR の日ごとの提出一覧から）"""
    ua = sec_ua()
    old = pd.read_parquet(E / "sec.parquet"); st = E / "sec_last.txt"; last = pd.Timestamp(st.read_text().strip() if st.exists() else old["filed"].max())
    t = requests.get("https://www.sec.gov/files/company_tickers.json", headers=ua, timeout=60).json(); c2 = {}
    codes = {norm(c): c for c in pd.read_csv(US / "tickers" / "us_tickers.csv", dtype=str, keep_default_na=False)["code"]}
    for x in t.values():
        if norm(x["ticker"]) in codes: c2.setdefault(int(x["cik_str"]), []).append(codes[norm(x["ticker"])])
    hit = set(); done = last
    for d in pd.bdate_range(last, dt.date.today()):
        r = requests.get(f"https://www.sec.gov/Archives/edgar/daily-index/{d.year}/QTR{(d.month-1)//3+1}/form.{d:%Y%m%d}.idx", headers=ua, timeout=60); time.sleep(.15)
        if r.status_code != 200: continue
        done = d
        for ln in r.text.splitlines():
            if ln[:4] in ("10-Q", "10-K"):
                p = ln.split("edgar/data/"); k = int(p[1].split("/")[0]) if len(p) > 1 else 0
                if k in c2: hit.add(k)
    new = []; ok = set()
    for k in hit:
        r = requests.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{k:010d}.json", headers=ua, timeout=60); time.sleep(.15)
        if r.status_code != 200: continue
        for c in c2[k]:
            q = [dict(code=c, **o) for o in one(r.json())]
            if q: new += q; ok.add(c)
    if new: pd.concat([old[~old["code"].isin(ok)], pd.DataFrame(new)]).sort_values(["code", "filed"]).to_parquet(E / "sec.parquet")
    st.write_text(str(done.date())); print("SEC 差分", len(hit), "社中", len(ok), "銘柄を更新、", done.date(), "まで")


def splits():
    """米国株の分割・併合の履歴（Yahoo、無料）→ data/ai_yosou/ext/splits.parquet"""
    import yfinance as yf
    t = pd.read_csv(US / "tickers" / "us_tickers.csv", dtype=str, keep_default_na=False); y2c = dict(zip(t["yahoo"], t["code"])); L = list(y2c); out = []; seen = set()
    for i in range(0, len(L), 100):
        for k in range(3):
            try: d = yf.download(L[i:i + 100], start="2016-09-01", interval="1mo", actions=True, group_by="ticker", threads=6, progress=False, auto_adjust=False); break
            except Exception as e: print(i, str(e)[:80]); time.sleep(20)
        for s in L[i:i + 100]:
            try: q = d[s]
            except KeyError: continue
            if q["Close"].notna().any(): seen.add(s)
            v = q["Stock Splits"]; v = v[v.fillna(0) > 0]; out += [(y2c[s], str(x.date()), float(r)) for x, r in v.items() if r != 1]
        if i % 1000 == 0: print(i, len(seen), len(out), flush=True)
        time.sleep(1)
    r = pd.DataFrame(out, columns=["code", "date", "ratio"])
    if (E / "splits.parquet").exists():   # 取れなかった銘柄の分を消さないように、前回分と合わせる（2026-12-22）
        r = pd.concat([pd.read_parquet(E / "splits.parquet"), r]).drop_duplicates(["code", "date"], keep="last")
    r.to_parquet(E / "splits.parquet"); print("分割・併合", len(r), "件", r["code"].nunique(), "銘柄、確認できた銘柄", len(seen), "/", len(L)); print(r[r["ratio"] < 1].groupby("code").size().value_counts().head())


if __name__ == "__main__":
    {"finra": finra, "sec": sec, "sec_update": sec_update, "splits": splits}[sys.argv[1]]()
