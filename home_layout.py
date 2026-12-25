"""トップページの体裁（2026-12-23。東証版・米国版で同じファイル）。make_home.py が作ったページを受け取り、
・銘柄一覧にまとめた6枚のカード（監視銘柄・ダッシュボード・チャート・形状検索・スクリーニング・売買シグナル）と「銘柄を見る」の付箋を外す
・検索の下に「銘柄一覧」「監視リスト」の入口を置く
・「市場全体」を相場の確認順に並べ、決算カレンダーを入れる
・カードにアイコンを付ける（home_icons.py）
どこかが想定と違えば元のページのまま返す（トップページは必ず出す）。"""
import json, re
from pathlib import Path

from home_icons import CSS as ICSS, ICONS, icon

SITE = Path(__file__).resolve().parent / "data" / "charts"
GONE = {"watch", "one/index", "charts", "patterns", "fundamentals", "signals"}
ORDER = ["indices", "heatmap", "sentiment", "jukyu", "adr", "sector", "ai_yosou", "valuation", "kessan"]
CSS = '''/* 銘柄一覧・監視リストの入口（home_layout.py） */
.ls{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-top:16px}
.ls a{display:flex;align-items:baseline;gap:4px 16px;min-width:0;padding:18px 24px;background:var(--card);border-radius:14px;color:inherit;text-decoration:none}
.ls a:hover{background:color-mix(in srgb,var(--fg) 7%,var(--card))}
.ls b{font-size:19px;font-weight:800;letter-spacing:.02em;white-space:nowrap}.ls span{min-width:0;font-size:12.5px;color:var(--mut);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ls i{margin-left:auto;font-style:normal;font-size:12.5px;font-weight:700;white-space:nowrap}
a:focus-visible,button:focus-visible{outline:2px solid var(--acc);outline-offset:-2px}
@media(max-width:760px){.ls{gap:8px;margin-top:12px}.ls a{flex-direction:column;padding:13px 14px}.ls b{font-size:16px}.ls span{max-width:100%}.ls i{display:none}}
'''
HEAD_CSS = '''/* 見出し：東証⇄米国株の切り替えと明暗スイッチを右端で1列に（2026-12-25） */
.wrap{padding-top:16px}.kb-spacer{display:none}
header{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;gap:2px 12px}header>div:first-child{display:contents}
header .sub{grid-column:1/-1;grid-row:2;margin:0}
header .sub span{white-space:nowrap}
.hdr{grid-column:2;grid-row:1;display:flex;align-items:center;gap:10px}
.mksw{display:inline-flex;box-sizing:border-box;height:30px;padding:2px;border:1px solid var(--kb-line,var(--line));border-radius:15px;background:var(--kb-trk,transparent);font-size:12.5px;font-weight:700;white-space:nowrap}
.mksw>*{display:flex;align-items:center;padding:0 12px;border-radius:12px;color:var(--mut);text-decoration:none}
.mksw>b{background:var(--fg);color:var(--bg)}.mksw>a:hover{color:var(--fg)}
:root .hdr button.kb-theme.kb-theme.kb-corner{position:relative;top:auto;right:auto;flex:none}
.search{margin-top:8px}.search input{height:46px}.ls{margin-top:14px}
@media(max-width:640px){.wrap{padding-top:10px}header .lg{display:none}.hdr{gap:8px}.mksw>*{padding:0 10px}.search{margin-top:4px}.search input::placeholder{font-size:min(15px,3.75vw)}.ls{margin-top:12px}}
header h1{line-height:0}header h1 svg{display:block;height:32px;width:auto;max-width:100%}:root[data-theme="dark"]{--lr:#ff5a66}
@media(prefers-color-scheme:dark){:root:not([data-theme="light"]){--lr:#ff5a66}}
@media(max-width:640px){header h1 svg{height:27px}}@media(max-width:359px){header h1 svg{height:auto;max-height:27px}}
@media(pointer:coarse){.mksw>a{position:relative}.mksw>a::after{content:"";position:absolute;inset:-9px 0}}
'''


def key(card):
    return re.search(r'href="\./([a-z_/]+)\.html', card)[1]


def _apply(t, summary):
    n, (y, m, d) = summary["n"], summary["day"].split("-")
    sec = re.search(r'<section class="tp" id="tab-stock".*?</section>\n', t, re.S)
    keep = [c for c in re.findall(r'<a class="card".*?</a>', sec[0], re.S) if key(c) not in GONE]
    t = t.replace(sec[0], "")
    sec = re.search(r'(<section class="tp" id="tab-all".*?<div class="grid">\n)(.*?)(</div>\n</section>)', t, re.S)
    part = [x for x in re.split(r'(?=<a class="card")', sec[2]) if x.strip()] + keep   # カードの後ろに付くスクリプトも一緒に動く
    pos = lambda c: ORDER.index(key(c)) if key(c) in ORDER else len(ORDER)
    t = t.replace(sec[0], sec[1].replace("需給の地合い", "需給の地合い・決算の予定") + "".join(c.rstrip("\n") + "\n" for c in sorted(part, key=pos)) + sec[3])
    entry = f'''<nav class="ls" aria-label="銘柄を見る">
<a href="./list.html">{icon("list")}<b>銘柄一覧</b><span>{n:,}銘柄<span class="lm">・{int(m)}/{int(d)}終値</span></span><i>ひらく →</i></a>
<a href="./list.html#list=1">{icon("watch")}<b>監視リスト</b><span id="lsw">この端末に保存</span><i>ひらく →</i></a>
</nav>
'''
    tabs = '<nav class="tabs" id="tabs"'
    assert t.count(tabs) == 1
    t = t.replace(tabs, entry + tabs)
    t = re.sub(r'(<a class="card"[^>]*href="\./([a-z_/]+)\.html[^>]*>)', lambda x: x[1] + (icon(x[2]) if x[2] in ICONS else ""), t)
    t = t.replace("</style>", CSS + ICSS + "</style>", 1)
    i, j = t.index("// 監視銘柄カード"), t.index("// 目次の付箋")
    t = t[:i] + "(function(){const K=window.KW;if(!K)return;const L=K.own();$('lsw').textContent=L.length?K.count()+'銘柄・'+L.map(l=>l.t).join('、'):'まだありません';})();\n" + t[j:]
    return t

NAME = "KABU DECK"   # サイト名（ブラウザのタブ名）
LOGO = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 154.1 30" role="img" aria-label="KABU DECK"><path d="M4.58 18.73 3.03 14.88 11.5 6.25H17.2ZM1.08 23.75V6.25H6.03V23.75ZM12.15 23.75 5.75 15.35 9 12.55 17.82 23.75Z M17.55 23.75 24.53 6.25H28.53L35.45 23.75H30.53L27.53 15.62Q27.28 14.95 27.08 14.38Q26.88 13.8 26.7 13.25Q26.53 12.7 26.36 12.12Q26.2 11.55 26.08 10.88L26.88 10.85Q26.73 11.57 26.56 12.15Q26.4 12.72 26.23 13.25Q26.05 13.77 25.84 14.35Q25.62 14.92 25.38 15.62L22.38 23.75ZM20.95 20.85 22.43 17.35H30.53L31.9 20.85Z M37.53 23.75V6.25H45.45Q47.3 6.25 48.59 6.78Q49.88 7.3 50.55 8.25Q51.23 9.2 51.23 10.5Q51.23 12.05 50.5 13.07Q49.78 14.1 48.4 14.45L48.33 13.97Q49.48 14.25 50.34 14.86Q51.2 15.47 51.68 16.36Q52.15 17.25 52.15 18.4Q52.15 19.75 51.66 20.75Q51.18 21.75 50.29 22.43Q49.4 23.1 48.24 23.43Q47.08 23.75 45.7 23.75ZM42.15 19.77H45.55Q46.12 19.77 46.51 19.59Q46.9 19.4 47.11 19.02Q47.33 18.65 47.33 18.12Q47.33 17.62 47.1 17.3Q46.88 16.98 46.45 16.79Q46.03 16.6 45.43 16.6H42.15ZM42.15 13.17H44.65Q45.25 13.17 45.65 13Q46.05 12.82 46.25 12.49Q46.45 12.15 46.45 11.7Q46.45 11.02 46 10.62Q45.55 10.22 44.58 10.22H42.15Z M63.18 23.9Q60.95 23.9 59.21 23.01Q57.48 22.12 56.49 20.57Q55.5 19.02 55.5 17.02V6.25H60.5V16.8Q60.5 17.62 60.85 18.26Q61.2 18.9 61.81 19.26Q62.43 19.62 63.18 19.62Q64 19.62 64.63 19.26Q65.25 18.9 65.63 18.26Q66 17.62 66 16.8V6.25H70.85V17.02Q70.85 19.02 69.86 20.57Q68.88 22.12 67.15 23.01Q65.43 23.9 63.18 23.9Z M81.78 23.75V6.25H89.33Q91.3 6.25 92.93 6.9Q94.55 7.55 95.75 8.71Q96.95 9.88 97.6 11.47Q98.25 13.07 98.25 15Q98.25 16.9 97.6 18.51Q96.95 20.12 95.75 21.29Q94.55 22.45 92.93 23.1Q91.3 23.75 89.33 23.75ZM86.73 20.6 85.95 19.48H89.2Q90.13 19.48 90.86 19.15Q91.6 18.82 92.13 18.24Q92.65 17.65 92.95 16.82Q93.25 16 93.25 15Q93.25 14 92.95 13.18Q92.65 12.35 92.11 11.76Q91.58 11.17 90.85 10.85Q90.13 10.52 89.2 10.52H85.88L86.73 9.45Z M126.9 24Q124.85 24 123.13 23.32Q121.4 22.65 120.14 21.44Q118.88 20.23 118.19 18.56Q117.5 16.9 117.5 14.9Q117.5 12.92 118.21 11.26Q118.93 9.6 120.2 8.38Q121.48 7.15 123.23 6.47Q124.98 5.8 127.05 5.8Q128.3 5.8 129.49 6.11Q130.68 6.43 131.73 7.03Q132.78 7.62 133.6 8.52L130.63 11.97Q130.2 11.5 129.68 11.12Q129.15 10.75 128.49 10.54Q127.83 10.32 127.03 10.32Q126.1 10.32 125.29 10.64Q124.48 10.95 123.88 11.55Q123.28 12.15 122.94 13Q122.6 13.85 122.6 14.95Q122.6 16 122.94 16.84Q123.28 17.68 123.91 18.26Q124.55 18.85 125.44 19.18Q126.33 19.5 127.43 19.5Q128.2 19.5 128.89 19.27Q129.58 19.05 130.15 18.68Q130.73 18.3 131.18 17.85L133.53 21.57Q132.9 22.27 131.84 22.82Q130.78 23.38 129.49 23.69Q128.2 24 126.9 24Z M139.88 18.73 138.33 14.88 146.8 6.25H152.5ZM136.38 23.75V6.25H141.33V23.75ZM147.45 23.75 141.05 15.35 144.3 12.55 153.12 23.75Z" fill="currentColor"/><rect x="101.08" y="6.25" width="12.5" height="4.38" rx="1" fill="currentColor"/><rect x="101.08" y="12.81" width="14.6" height="4.38" rx="1" fill="var(--lr,#e5384f)"/><rect x="101.08" y="19.38" width="12.5" height="4.38" rx="1" fill="currentColor"/></svg>'   # タイトルロゴ（文字は輪郭。原本 Claude outputs/head_publish/logos/deck.svg）

def head(t):
    """見出しの右側：別の市場へのボタンを「東証｜米国株」の切り替えにし、明暗スイッチを同じ列へ移す"""
    x = re.search(r'<div style="display:flex[^"]*"><a class="btn" href="([^"]*/(us|kabu)-charts/)"[^>]*>[^<]*</a>(.*?</div></header>)', t, re.S)
    a = f'<a href="{x[1]}" title="{"米国株分析" if x[2] == "us" else "東証株分析"}へ">{"米国株" if x[2] == "us" else "東証"}</a>'
    b = f'<b aria-current="page">{"東証" if x[2] == "us" else "米国株"}</b>'
    sw = f'<div class="hdr"><nav class="mksw" aria-label="市場の切り替え">{b + a if x[2] == "us" else a + b}</nav>'
    ph = "コード・銘柄名・業種で探す（例: トヨタ）" if x[2] == "us" else "ティッカー・銘柄名・セクターで探す（例: Apple）"   # スマホ用（途中で切れない長さ）
    q = "<script>(function(){var q=document.getElementById('q'),m=matchMedia('(max-width:640px)'),l=q.placeholder,f=function(){q.placeholder=m.matches?'" + ph + "':l};f();m.addEventListener('change',f)})()</script>"
    inp = re.search(r'<input type="search" id="q"[^>]*>', t)[0]
    t = t.replace(inp, inp + q, 1)
    js = "<script>(function(){var b=document.getElementById('theme'),h=document.querySelector('.hdr');if(b&&h&&!h.contains(b))h.appendChild(b)})()</script>"
    sub = re.search(r'<div class="sub">(.*?)</div>', t, re.S)   # 日付の途中で折り返さない。スマホは「株価データ最終日」を「株価」に縮める
    new = " ／ ".join(f"<span>{p}</span>" for p in sub[1].split(" ／ ")).replace("株価データ最終日", '株価<span class="lg">データ最終日</span>')
    t = t.replace(sub[0], f'<div class="sub">{new}</div>', 1)
    t = re.sub(r"<h1>[^<]*</h1>", lambda _: f"<h1>{LOGO}</h1>", t, count=1)
    t = re.sub(r"<title>[^<]*</title>", f'<title>{NAME}｜{"東証" if x[2] == "us" else "米国株"}</title>', t, count=1)
    return t.replace(x[0], sw + x[3] + js, 1).replace("</style>", HEAD_CSS + "</style>", 1)


def apply(page):
    try:
        summary = json.loads((SITE / "list_summary.json").read_text(encoding="utf-8"))
        assert (SITE / "list.html").exists()
        return head(_apply(page, summary))
    except Exception as ex:
        print(f"※ トップページを新しい体裁にできませんでした（前の体裁で出します）: {type(ex).__name__} {ex}")
        return page
