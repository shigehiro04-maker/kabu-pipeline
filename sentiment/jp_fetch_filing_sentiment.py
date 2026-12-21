"""決算短信の文章のセンチメント（東証版。2026-12-21）。米国版 fetch_filing_sentiment.py に当たる。
fundamentals/kessan_tanshin.csv（fetch_tdnet.py が作る決算短信の一覧）にある決算短信の zip から
XBRLData/Attachment/qualitative.htm（経営成績等の概況などの文章）を取り出し、文ごとに jp_model.py で点数化する。
- zip は TDnet（31日以内）→ 無ければ東証上場会社情報サービス（www2.jpx.co.jp/disc/<5桁>/<zip名>）。fetch_tdnet.py と同じ取り方。
- 1社あたり新しい決算短信 N_DOC 件まで。取得済みの開示（zip 名）は取り直さない。間隔 0.8秒。
出力：data/sentiment/filings/<コード>.json（米国版と同じ形。er＝最新の決算短信の論調と前回比、md は無し）
使い方：jp_fetch_filing_sentiment.py 7203 ／ --set daily ／ --set all ／ --shard 0/4
"""
import sys, os, re, io, json, time, html, zipfile, argparse, unicodedata, datetime as dt
from pathlib import Path
import pandas as pd, requests

HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(HERE))
OUT = ROOT / "data" / "sentiment" / "filings"; OUT.mkdir(parents=True, exist_ok=True)
UA = {"User-Agent": "kabu-sentiment/0.1 (personal research)"}
GAP = 0.8
N_DOC = 4
CAP = 200
_last = [0.0]


def get(url):
    w = GAP - (time.time() - _last[0])
    if w > 0: time.sleep(w)
    _last[0] = time.time()
    return requests.get(url, headers=UA, timeout=40)


def zip_bytes(code, name):
    for u in (f"https://www.release.tdnet.info/inbs/{name}", f"https://www2.jpx.co.jp/disc/{code}0/{name}"):
        try:
            r = get(u)
            if r.ok and r.content[:2] == b"PK": return r.content, u
        except Exception:
            pass
    return None, None


def text_of(raw):
    t = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
    t = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d|td)>", "\n", t)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t)).replace("\xa0", " ")
    return unicodedata.normalize("NFKC", t)


def sentences(t):
    # 「経営成績等の概況」〜 から後ろを主に使う（目次・注記を減らす）
    m = re.search(r"経営成績(等)?の概況", t)
    if m: t = t[m.start():]
    out = []
    for para in t.split("\n"):
        for s in re.split(r"(?<=。)", para):
            s = re.sub(r"\s+", " ", s).strip()
            if not (20 <= len(s) <= 300) or not s.endswith("。"): continue   # 「。」で終わる文だけ（表の見出しを除く）
            digits = sum(ch.isdigit() for ch in s)
            if digits > 0.25 * len(s): continue
            if re.search(r"将来に関する記述|見通しに関する注意|添付資料|ページ|頁", s): continue
            out.append(s)
    if len(out) > CAP:
        step = len(out) / CAP; out = [out[int(i * step)] for i in range(CAP)]
    return out


def tone(sents):
    import jp_model
    if not sents: return None
    sc = jp_model.score(sents, max_len=128)
    vals = [s for s, _ in sc]
    rank = sorted(zip(vals, sents))
    return {"n": len(vals), "tone": round(sum(vals) / len(vals), 3),
            "pos": round(sum(v >= 0.5 for v in vals) / len(vals) * 100, 1),
            "neg": round(sum(v <= -0.5 for v in vals) / len(vals) * 100, 1),
            "top_pos": [s[:200] for v, s in rank[-2:][::-1] if v > 0.5],
            "top_neg": [s[:200] for v, s in rank[:2] if v < -0.5]}


def tanshin_list():
    k = pd.read_csv(ROOT / "fundamentals" / "kessan_tanshin.csv", dtype=str, encoding="utf-8-sig")
    k = k[(k["種別"] == "決算短信") & k["xbrl"].notna()]
    k = k[k["訂正"].fillna("") == ""] if "訂正" in k else k
    return k.sort_values("開示日", ascending=False)


def one(code, rows):
    f = OUT / f"{code}.json"
    old = json.load(open(f)) if f.exists() else {"docs": []}
    have = {d["acc"] for d in old["docs"]}
    docs = list(old["docs"])
    for r in rows.head(N_DOC).itertuples():
        if r.xbrl in have: continue
        b, src = zip_bytes(code, r.xbrl)
        if not b: continue
        try:
            z = zipfile.ZipFile(io.BytesIO(b))
            q = [n for n in z.namelist() if n.lower().endswith("qualitative.htm")]
            if not q: continue
            t = tone(sentences(text_of(z.read(q[0]).decode("utf-8", "replace"))))
        except Exception as e:
            print(f"  {code} {r.xbrl}: {e}"); continue
        if t:
            per = "通期" if str(r.四半期) in ("", "nan", "4", "None") else f"第{r.四半期}四半期"
            docs.append({"acc": r.xbrl, "form": "決算短信", "kind": f"決算短信（{per}）", "date": r.開示日,
                         "period": r.期間末, "url": None, "title": r.表題, **t})
    docs.sort(key=lambda d: d["date"], reverse=True); docs = docs[:N_DOC]
    er = {"last": docs[0]["tone"] if docs else None,
          "chg": round(docs[0]["tone"] - docs[1]["tone"], 3) if len(docs) >= 2 else None,
          "date": docs[0]["date"] if docs else None}
    json.dump({"code": code, "built": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "er": er,
               "md": {"last": None, "chg": None, "date": None}, "docs": docs}, open(f, "w"), ensure_ascii=False)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("codes", nargs="*"); ap.add_argument("--set")
    ap.add_argument("--shard", default="")
    a = ap.parse_args()
    from jp_fetch_news_sentiment import universe
    codes = [c.upper() for c in a.codes] or universe(a.set or "daily")
    if a.shard:
        si, sn = map(int, a.shard.split("/")); codes = codes[si::sn]
    L = tanshin_list(); g = {c: d for c, d in L.groupby("コード")}
    t0 = time.time(); ok = 0; dl = float(os.environ.get("SENT_DEADLINE") or 0)
    for i, c in enumerate(codes):
        if dl and time.time() > dl:
            print(f"時間切れのため {i}/{len(codes)} 銘柄で止めます（残りは次の回）"); break
        if c not in g: continue
        try: one(c, g[c]); ok += 1
        except Exception as e: print(f"  {c}: {e}")
        if (i + 1) % 100 == 0: print(f"{i+1}/{len(codes)} {time.time()-t0:.0f}s")
    print(f"決算短信の文章のセンチメント: {ok}/{len(codes)} 銘柄 {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
