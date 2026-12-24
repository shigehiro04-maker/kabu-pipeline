#!/usr/bin/env python3
"""全ページに共通メニュー（nav.js）を入れる公開前の後処理（2026-12-24 作成）。東証版・米国版で同じファイル。
deploy_github.sh から毎回実行。何度実行しても同じ結果。
 ・nav.js を data/charts/ に置き、直下の各ページの最後に読み込みの1行を入れる（転送だけのページは除く）
 ・銘柄ごとのページ（約9,000枚）は書き換えず、共通の部品（assets/chart.js・idx/assets/chart.js・one/assets/one.js・gyoseki/assets/app.js）の最後に読み込みを足す
 ・nav_syms.js（検索用の銘柄一覧。時価総額の大きい順）を list.html の中の HD・D.mc から作る
"""
import hashlib, json, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SITE = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "data" / "charts"
RE_TAG = re.compile(r"<!--nav:v1-->.*?<!--/nav-->", re.S)
RE_JS = re.compile(r"\n?/\*nav:v1\*/.*?/\*/nav\*/", re.S)


def write(p, s):
    if not p.exists() or p.read_text(encoding="utf-8") != s:
        t = p.with_name(p.name + ".tmp"); t.write_text(s, encoding="utf-8"); t.replace(p)
        return 1
    return 0


def syms():
    h = (SITE / "list.html").read_text(encoding="utf-8")
    dec = json.JSONDecoder()
    i = h.index(",HD=[[") + 4
    head, n = dec.raw_decode(h, i)
    assert h[n:n + 3] == ",D=", "list.html の形が変わっています"
    mc = dec.raw_decode(h, n + 3)[0]["mc"]
    o = sorted(range(len(head)), key=lambda k: -(mc[k] or 0))
    rows = [[head[k][0], head[k][1], "・".join(x for x in head[k][2:4] if x)] for k in o]
    assert len(rows) > 1000
    return "window.KBSYMS=" + json.dumps(rows, ensure_ascii=False, separators=(",", ":")) + ";"


def main():
    js = (HERE / "nav.js").read_text(encoding="utf-8")
    try:
        write(SITE / "nav_syms.js", syms())
    except Exception as e:                       # 作れないときは前回の一覧のまま（検索は動く）
        print("検索用の銘柄一覧は前回のまま:", e)
    sy = SITE / "nav_syms.js"
    sv = hashlib.md5(sy.read_bytes()).hexdigest()[:8] if sy.exists() else "0"
    js = f'window.KBNAV_V="{sv}";\n' + js
    write(SITE / "nav.js", js)
    v = hashlib.md5(js.encode()).hexdigest()[:8]
    n = 0
    for p in sorted(SITE.glob("*.html")):
        if re.fullmatch(r"[0-9][0-9A-Z]{3}|[A-Z][A-Z0-9.\-]*", p.stem):
            continue                             # 個別チャートは共通の chart.js から読む
        h = RE_TAG.sub("", p.read_text(encoding="utf-8"))
        if len(h) < 1000 and "location.replace(" in h:
            continue                             # 転送だけのページ
        tag = f'<!--nav:v1--><script src="./nav.js?v={v}"></script><!--/nav-->'
        k = h.rfind("</body>")
        n += write(p, h[:k] + tag + h[k:] if k >= 0 else h + tag)
    for f, up in (("assets/chart.js", "../"), ("idx/assets/chart.js", "../../"), ("one/assets/one.js", "../../"), ("gyoseki/assets/app.js", "../../")):
        p = SITE / f
        if p.exists():
            s = RE_JS.sub("", p.read_text(encoding="utf-8"))
            n += write(p, s + f'\n/*nav:v1*/;(function(){{var c=document.currentScript,s=document.createElement("script");s.src=new URL("{up}nav.js?v={v}",c?c.src:location.href).href;document.head.appendChild(s);}})();/*/nav*/')
    print(f"共通メニュー: {n} ファイルを更新（nav.js {v}）")


if __name__ == "__main__":
    main()
