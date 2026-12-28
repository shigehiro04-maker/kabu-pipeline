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
RE_COL = re.compile(r"<!--color:v1-->.*?<!--/color-->", re.S)
# 色の設定（color_pref.js）をここで入れるページ → (data-p, 追加の指定)。分析ダッシュボード・個別チャート・ヒートマップ・全指標は各作成プログラムが入れる（2026-12-28）
COLOR = {k: ("", "") for k in ("index", "valuation", "list", "usdjpy", "sentiment", "ai_yosou", "kessan", "adr")}
COLOR["indices"] = ("", "<style>:root:root:root:root{--good:#0ca30c}</style>")   # 「安定」の丸は緑のまま
COLOR["jukyu"] = ("mo", "")                                                       # グラフは明暗の変化で描き直す
COLOR["sector"] = ("rl", "")
COLOR.update({"moneyflow" + x: ("rl", "") for x in ("", "_tilt", "_regime", "_fc", "_liq", "_rates", "_rel", "_dest", "_guide")})
RE_JS = re.compile(r"\n?/\*nav:v1\*/.*?/\*/nav\*/", re.S)

# タブ名：市場のページは「ページ名｜東証（米国株）」、指数は「指数名｜チャート」にそろえる（2026-12-25）。ホームは home_layout.py、銘柄ごとのページは各ひな形
MARKET = "米国株" if (HERE / "us_fetch_stocks.py").exists() else "東証"
NAMES = {"usdjpy": "ドル円動向", "analyst": "アナリスト予想"}


def tab_name(stem, old):
    if stem == "index":
        return old
    x = NAMES.get(stem) or re.sub(r"へ$", "", re.sub(r"（[^（）]*）$", "", re.split(r"\s*[|｜]\s*", old)[0].strip()))
    return f"{x}｜{MARKET}"


def fix_title(h, f):
    return re.sub(r"<title>([^<]*)</title>", lambda m: f"<title>{f(m[1])}</title>", h, count=1)


def fix_back(h):
    """見出しの上に別の行で出ていた「‹ トップ」を、ほかのページと同じく見出しの左の「‹」にする（2026-12-25）。上の小さな英字の行は見出しの下へ"""
    def f(m):
        i = ' id="home-link"' if 'id="home-link"' in m[1] else ""      # make_home.py が付け直さないための目印
        a = f'<a{i} href="{m[2]}" title="トップへ" style="text-decoration:none;color:inherit;margin-right:8px">‹</a>'
        return f"<h1{m[4]}>{a}{m[5]}</h1>{m[3] or ''}"
    return re.sub(r'<a\b([^>]*\bhref="([^"]+)"[^>]*)>‹ トップ</a>\s*(<p class="kick">[^<]*</p>)?\s*<h1([^>]*)>(.*?)</h1>', f, h, count=1, flags=re.S)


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
    cf = HERE / "color_pref.js"
    cj = cf.read_text(encoding="utf-8") if cf.exists() else ""
    if cj:
        (SITE / "assets").mkdir(exist_ok=True)
        write(SITE / "assets" / "color.js", cj)
    ctag = f'<!--color:v1--><script src="./assets/color.js?v={hashlib.md5(cj.encode()).hexdigest()[:8]}"></script>'
    n = 0
    for p in sorted(SITE.glob("*.html")):
        if re.fullmatch(r"[0-9][0-9A-Z]{3}|[A-Z][A-Z0-9.\-]*", p.stem):
            continue                             # 個別チャートは共通の chart.js から読む
        h = fix_title(RE_COL.sub("", RE_TAG.sub("", p.read_text(encoding="utf-8"))), lambda t: tab_name(p.stem, t))
        if len(h) < 1000 and "location.replace(" in h:
            n += write(p, h)
            continue                             # 転送だけのページ
        tag = f'<!--nav:v1--><script src="./nav.js?v={v}"></script><!--/nav-->'
        h = fix_back(h)
        h = h.replace("<h1>ドル円 ダッシュボード</h1>", "<h1>ドル円動向</h1>").replace("‹</a>ドル円 ダッシュボード</h1>", "‹</a>ドル円動向</h1>")   # 公開中の usdjpy.html（毎日の作り直しまでの分）
        if cj and p.stem in COLOR:
            dp, ex = COLOR[p.stem]
            h = h.replace("</head>", (ctag.replace("<script ", f'<script data-p="{dp}" ') if dp else ctag) + ex + "<!--/color--></head>", 1)
        k = h.rfind("</body>")
        n += write(p, h[:k] + tag + h[k:] if k >= 0 else h + tag)
    for p in SITE.glob("idx/*.html"):
        n += write(p, fix_title(p.read_text(encoding="utf-8"), lambda t: re.sub(r"\s+チャート$", "｜チャート", t)))
    for d, t in (("one", "銘柄一覧"), ("gyoseki", "業績一覧")):
        p = SITE / d / "index.html"
        if p.exists():
            n += write(p, fix_title(p.read_text(encoding="utf-8"), lambda _: f"{t}｜{MARKET}"))
    for f, up in (("assets/chart.js", "../"), ("idx/assets/chart.js", "../../"), ("one/assets/one.js", "../../"), ("gyoseki/assets/app.js", "../../")):
        p = SITE / f
        if p.exists():
            s = RE_JS.sub("", p.read_text(encoding="utf-8"))
            n += write(p, s + f'\n/*nav:v1*/;(function(){{var c=document.currentScript,s=document.createElement("script");s.src=new URL("{up}nav.js?v={v}",c?c.src:location.href).href;document.head.appendChild(s);}})();/*/nav*/')
    print(f"共通メニュー: {n} ファイルを更新（nav.js {v}）")


if __name__ == "__main__":
    main()
