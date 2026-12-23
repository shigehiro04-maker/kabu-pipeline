#!/usr/bin/env python3
"""スクリーニング（make_fundamental_dashboard.py）の条件・ランキング・銘柄詳細を「銘柄一覧」に組み込む部品。両版で同じファイル。
条件の一覧・既成の条件・ランキングの定義・銘柄詳細の画面は、元のプログラムのひな形から切り出して使う（写しを別に持たない）。"""
import contextlib, io, json, re, sys, tempfile
from pathlib import Path


def usd_text(s, yen):
    """文章の中の円の金額をドルに直す"""
    f = lambda v: f"{v:.1f}" if v < 10 else f"{v:,.0f}"

    def one(m):
        k = 1e4 if m[3] == "兆" else 1
        g = lambda x: float(x.replace(",", "")) * k / yen
        a, b = g(m[1]), g(m[2]) if m[2] else None
        return f(a) + ("〜" + f(b) if b is not None else "") + "億ドル"
    return re.sub(r"([\d,.]+)(?:〜([\d,.]+))?(億|兆)円?", one, s)


def payload(us, yen):
    """元のページを一時フォルダに作り、中のデータだけを取り出す（本番のファイルには書かない）"""
    import make_fundamental_dashboard as m
    with tempfile.TemporaryDirectory() as d:
        argv, sys.argv = sys.argv, ["x", "--out", str(Path(d) / "f.html")]
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                assert m.main() == 0, "スクリーニングのデータを作れませんでした"
        finally:
            sys.argv = argv
        t = (Path(d) / "f.html").read_text(encoding="utf-8")
    p, _ = json.JSONDecoder().raw_decode(t[t.index("const DATA = ") + 13:])
    ai = p.get("ai")
    for k in ("charts", "gyoseki", "one", "analyst", "ai", "sector", "market"):
        p.pop(k, None)
    if us:   # 円換算の列をドルに戻す
        F = p["fields"]
        r = lambda v: float(f"{v:.6g}")
        for j, k in enumerate(F):
            m_ = 1 / yen if k.endswith("(億円)") or k == "1株当たりフリーCF" else 1e4 / yen if k == "最低投資金額(万円)" else None
            if m_:
                for s in p["stocks"]:
                    if isinstance(s[j], (int, float)) and not isinstance(s[j], bool):
                        s[j] = r(s[j] * m_)
        p["評価基準"] = json.loads(usd_text(json.dumps(p["評価基準"], ensure_ascii=False), yen))
        for c in p["定義表"]["conds"]:
            c["unit"] = {"億円": "億ドル", "万円": "ドル", "円": "ドル", "百万円": "百万ドル"}.get(c["unit"], c["unit"])
            c["name"] = c["name"].replace("円換算", "ドル")
    p.pop("screens", None)
    return p, ai


def cut(t, a, b):
    i = t.index(a)
    return t[i:t.index(b, i)]


def engine(us, yen):
    import make_fundamental_dashboard as m
    t = m.TEMPLATE
    js = [
        cut(t, "const F = DATA.fields", "/* ---------- テーマ"),
        "S.forEach(r=>{if(r[ix['業種']]==null)r[ix['業種']]='未分類';if(r[ix['市場']]==null)r[ix['市場']]='その他';});let rows=[];\n",
        cut(t, "function prep(cv", "function showTip"), cut(t, "function sectorStats", "/* ---------- 表"),
        cut(t, "const rbadge=", "function fmtVal"), cut(t, "const RANKS=", "let rkId="),
        cut(t, "const METRICS=[", "let conds=[]"), cut(t, "const SECCOLS=", "let secSort"),
        cut(t, "/* ---------- レーダーチャート", "/* ---------- 再描画"),
    ]
    s = "\n".join(js)
    # 一覧側で使わない・置き換えるところ
    a = s.index("document.addEventListener('click',e=>{\n  const tr=")
    s = s[:a] + s[s.index("});", a) + 3:]
    s = s.replace("document.querySelector", "ROOT.querySelector").replace("document.getElementById", "ROOT.getElementById")
    s = s.replace("getComputedStyle(document.documentElement)", "getComputedStyle(HOST)")
    s = s.replace("HAS_CHART.has(code)", "true").replace('href="one/${code}', 'href="${URL_}one/${code}').replace('href="${code}.html"', 'href="${URL_}${code}.html"')
    if us:
        s = re.sub(r"'(億円|万円|円)',(\d)\]", lambda m_: {"億円": "'億ドル'", "万円": "'ドル'", "円": "'ドル'"}[m_[1]] + f",{m_[2]}]", s)
        for x, y in (("return '億円'", "return '億ドル'"), ("return '万円'", "return 'ドル'"), ("if(YEN.has(k))return '円'", "if(YEN.has(k))return 'ドル'"),
                     ("u==='億円'", "u==='億ドル'"), ("<small>円</small>", "<small>ドル</small>"), ("・円換算", ""),
                     ("return Math.round(v).toLocaleString('ja-JP')+'億'", "return nf(v,v<10?2:0)+'億'")):
            assert x in s, x
            s = s.replace(x, y)
        s += f"\nObject.values(PRESETS).forEach(p=>p.forEach(c=>{{if(/\\(億円\\)$/.test(c[0]))for(const j of[1,2])if(c[j]!=null)c[j]=+(c[j]/{yen}).toPrecision(2);}}));"
    css = cut(t, "<style>", "</style>")[7:]
    css = css.replace(':root:not([data-theme="light"])', ':host(:not([data-theme="light"]))').replace(':root[data-theme="dark"]', ':host([data-theme="dark"])')
    css = re.sub(r":root(?=[\s{,:])", ":host", css)
    css = re.sub(r"(^|\n)body\{", r"\1.page{", css)
    det = cut(t, '<div class="detail" id="detail"', "\n<script>")
    abt = cut(t, '<section class="panel" id="p-about"', "<footer")
    abt = '<div class="detail" id="about" hidden><div class="inner"><div class="dhead"><button class="close" id="aclose" aria-label="閉じる">×</button><h3>指標の説明</h3></div>' + abt.replace(" hidden>", ">", 1) + "</div></div>"
    html = f'<style>{css}\n#dtheme{{display:none}}.detail h3{{padding-right:46px}}</style><div class="page">{det}{abt}</div>'
    return ("function ENG(DATA,URL_){const HOST=document.getElementById('xhost'),ROOT=HOST.attachShadow({mode:'open'});ROOT.innerHTML="
            + json.dumps(html, ensure_ascii=False).replace("</", "<\\/") + ";\n" + s + """
$('#aclose').onclick=()=>{$('#about').hidden=true;document.body.style.overflow='';};
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!$('#about').hidden)$('#aclose').click();});
return {S,ix,RANKS,RCTX,MGROUPS,METRIC,PRESETS,CAT,CATORDER,TNAME,SECCOLS,PRICE_RE,fmt:fmtDetail,label:k=>(METRIC[k]||[])[1]||dlabel(k),short:dlabel,open:openDetail,
 about(){$('#about').hidden=false;$('#about').scrollTop=0;document.body.style.overflow='hidden';},sector(a){rows=a;return sectorStats();},root:ROOT};}""")
