"""銘柄別ニュース見出しのセンチメント（東証版。2026-12-21）。米国版 fetch_news_sentiment.py と同じ作り。
Google ニュース（日本語）の RSS から直近7日の見出し・配信元・リンク・時刻だけを取り（本文は取らない）、
jp_model.py で −1〜+1 に点数化して data/sentiment/news/<コード>.json に30日分ためる。

  jp_fetch_news_sentiment.py --set daily   日経225・読売333 の採用銘柄＋ sentiment/daily_extra.txt（毎日）
  jp_fetch_news_sentiment.py --set all     全銘柄（週1回）
  jp_fetch_news_sentiment.py 7203 6758     指定した銘柄だけ
  --shard 0/4（分担）・--limit N（試験用）・環境変数 SENT_DEADLINE（この時刻で止める）
"""
import sys, os, re, json, time, html, argparse, unicodedata, datetime as dt
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote
import xml.etree.ElementTree as ET
import pandas as pd, requests

HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(HERE))
OUT = ROOT / "data" / "sentiment" / "news"; OUT.mkdir(parents=True, exist_ok=True)
UA = {"User-Agent": "kabu-sentiment/0.1 (personal research)"}
GAP = 1.6
KEEP = 30
N429 = [0]
# 記事ではない銘柄ページ（Yahoo!ファイナンスの「(株)【7203】：板気配」「保有銘柄一覧」など）
NOT_NEWS = re.compile(r"(株価・株式情報|株価チャート|の株価\s*[\|｜]|掲示板|株価予想|時系列|銘柄情報\s*[\|｜]|株主優待\s*[\|｜]|^【\d{4}】|"
                      r"【[0-9][0-9A-Z]{3}】\s*[:：]|保有銘柄一覧|今の株価の理由は)")
NOT_SRC = {"YouTube", "BigGo ファイナンス"}
SUFFIX = re.compile(r"(ホールディングス|ＨＤ|HD|グループ本社|フィナンシャルグループ|株式会社|\(株\)|（株）)$")


def nk(s):
    return unicodedata.normalize("NFKC", s or "").strip()


def names():
    t = pd.read_csv(ROOT / "tickers" / "tse_tickers.csv", dtype=str, encoding="utf-8-sig")
    return {r.code: nk(r.name) for r in t.itertuples()}


def universe(kind):
    if kind == "all":
        codes = set(pd.read_csv(ROOT / "tickers" / "tse_tickers.csv", dtype=str, encoding="utf-8-sig")["code"])
        have = {p.stem for p in (ROOT / "data" / "prices").glob("*.csv")}
        return sorted(codes & have) if have else sorted(codes)
    s = set()
    for x in json.load(open(ROOT / "data" / "index_members.json"))["lists"]:
        if x["k"] in ("n225", "y333"): s |= set(x["c"])
    ex = HERE / "daily_extra.txt"
    if ex.exists():
        s |= {w.strip().upper() for w in ex.read_text().split() if w.strip() and not w.startswith("#")}
    return sorted(s)


def keys_of(nm):
    k = [nm]
    short = SUFFIX.sub("", nm).strip()
    if short and short != nm and len(short) >= 2: k.append(short)
    return k


def relevant(title, code, nm):
    t = nk(title)
    if NOT_NEWS.search(t): return False
    return any(k in t for k in keys_of(nm)) or re.search(rf"[\(（<〈\[]{code}[\)）>〉\]]|\b{code}\b", t) is not None


def fetch(code, nm, tries=3):
    q = f'"{SUFFIX.sub("", nm).strip() or nm}" 株 when:7d'
    url = f"https://news.google.com/rss/search?q={quote(q)}&hl=ja&gl=JP&ceid=JP:ja"
    for k in range(tries):
        r = requests.get(url, headers=UA, timeout=25)
        if r.status_code == 429:
            N429[0] += 1
            w = 60 * (k + 1); print(f"  {code}: 429 → {w}秒待ち"); time.sleep(w); continue
        r.raise_for_status(); break
    else:
        raise RuntimeError("429 が続いた")
    items = []
    for it in ET.fromstring(r.content).iter("item"):
        title = html.unescape(it.findtext("title") or "")
        src = it.findtext("source") or ""
        if src and title.endswith(" - " + src): title = title[: -len(src) - 3]
        try: ts = parsedate_to_datetime(it.findtext("pubDate")).astimezone(dt.timezone.utc)
        except Exception: continue
        if src not in NOT_SRC and relevant(title, code, nm):
            items.append({"t": title, "src": src, "url": it.findtext("link"), "ts": ts.strftime("%Y-%m-%dT%H:%MZ")})
    seen, uniq = set(), []
    for x in sorted(items, key=lambda x: x["ts"], reverse=True):
        k = re.sub(r"\W+", "", nk(x["t"]))[:40]
        if k not in seen: seen.add(k); uniq.append(x)
    return uniq[:60]


def summarize(h):
    now = dt.datetime.now(dt.timezone.utc)
    def win(days):
        xs = [x["s"] for x in h if (now - dt.datetime.fromisoformat(x["ts"].replace("Z", "+00:00"))).days < days]
        if not xs: return {"n": 0, "avg": None, "pos": 0, "neg": 0}
        return {"n": len(xs), "avg": round(sum(xs) / len(xs), 3),
                "pos": sum(1 for s in xs if s >= 0.3), "neg": sum(1 for s in xs if s <= -0.3)}
    daily = {}
    for x in h:
        daily.setdefault(x["ts"][:10], []).append(x["s"])
    return {"d7": win(7), "d1": win(1), "d30": win(30),
            "daily": [[d, round(sum(v) / len(v), 3), len(v)] for d, v in sorted(daily.items())]}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("codes", nargs="*"); ap.add_argument("--set")
    ap.add_argument("--shard", default=""); ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    codes = [c.upper() for c in a.codes] or universe(a.set or "daily")
    if a.shard:
        i, n = map(int, a.shard.split("/")); codes = codes[i::n]
    if a.limit: codes = codes[:a.limit]
    import jp_model
    nm = names(); t0 = time.time(); ok = ng = 0
    dl = float(os.environ.get("SENT_DEADLINE") or 0)
    for i, c in enumerate(codes):
        if dl and time.time() > dl:
            print(f"時間切れのため {i}/{len(codes)} 銘柄で止めます（残りは次の回）"); break
        f = OUT / f"{c}.json"
        try:
            new = fetch(c, nm.get(c, c))
            old = json.load(open(f))["h"] if f.exists() else []
            have = {x["url"] for x in old}
            add = [x for x in new if x["url"] not in have]
            if add:
                for x, (s, l) in zip(add, jp_model.score([x["t"] for x in add])): x["s"], x["l"] = s, l
            cut = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=KEEP)).strftime("%Y-%m-%dT%H:%MZ")
            h = sorted([x for x in old + add if x["ts"] >= cut], key=lambda x: x["ts"], reverse=True)
            json.dump({"code": c, "q": nm.get(c, ""), "built": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
                       **summarize(h), "h": h}, open(f, "w"), ensure_ascii=False)
            ok += 1
        except Exception as e:
            ng += 1; print(f"  {c}: {e}")
        if (i + 1) % 50 == 0:
            print(f"{i+1}/{len(codes)} 成功{ok} 失敗{ng} {time.time()-t0:.0f}s")
        time.sleep(GAP)
    el = time.time() - t0
    print(f"ニュースのセンチメント: {ok}/{len(codes)} 銘柄（失敗 {ng}・429 {N429[0]}回）{el:.0f}s・1銘柄 {el/max(1,len(codes)):.1f}s")


if __name__ == "__main__":
    main()
