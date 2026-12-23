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
ORDER = ["indices", "heatmap", "sentiment", "jukyu", "adr", "sector", "leadlag", "ai_yosou", "valuation", "kessan"]
CSS = '''/* 銘柄一覧・監視リストの入口（home_layout.py） */
.ls{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-top:16px}
.ls a{display:flex;align-items:baseline;gap:4px 16px;min-width:0;padding:18px 24px;background:var(--card);border-radius:14px;color:inherit;text-decoration:none}
.ls a:hover{background:color-mix(in srgb,var(--fg) 7%,var(--card))}
.ls b{font-size:19px;font-weight:800;letter-spacing:.02em;white-space:nowrap}.ls span{min-width:0;font-size:12.5px;color:var(--mut);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ls i{margin-left:auto;font-style:normal;font-size:12.5px;font-weight:700;white-space:nowrap}
a:focus-visible,button:focus-visible{outline:2px solid var(--acc);outline-offset:-2px}
@media(max-width:760px){.ls{gap:8px;margin-top:12px}.ls a{flex-direction:column;padding:13px 14px}.ls b{font-size:16px}.ls span{max-width:100%}.ls i{display:none}}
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


def apply(page):
    try:
        summary = json.loads((SITE / "list_summary.json").read_text(encoding="utf-8"))
        assert (SITE / "list.html").exists()
        return _apply(page, summary)
    except Exception as ex:
        print(f"※ トップページを新しい体裁にできませんでした（前の体裁で出します）: {type(ex).__name__} {ex}")
        return page
