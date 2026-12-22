#!/usr/bin/env python3
"""株式分析ダッシュボードの銘柄一覧（data/charts/one/index.html）を作る部品（2026-12-22）。東証版・米国版で同じファイル。

make_one_screen.py から呼ばれる。株価・前日比・時価総額と主な投資指標の表。列名で並べ替え、市場・業種で絞り込み。
指標の値は手元のデータ（fundamentals_latest.csv・スコア一覧.csv）から取り、銘柄ページと同じものを使う。通信なし。
"""
import datetime
import json
import os
from pathlib import Path

BASE = Path(__file__).resolve().parent


def is_us(base=BASE):
    return (Path(base) / "us_fetch_stocks.py").exists()


# (キー, 見出し, 幅px, 種類, 最初に押したときの向き 1=小さい順 -1=大きい順, 説明)
def columns(us):
    c = [("px", "株価", 92, "px", -1, "直近の終値"),
         ("chg", "前日比", 78, "chg", -1, "前の営業日の終値からの騰落率"),
         ("mc", "時価総額", 104, "mc", -1, "株価×発行済株式数"),
         ("per", "PER", 70, "per", 1, "株価収益率（倍）。直近の本決算の利益が基準"),
         ("fper", "予想PER", 78, "per", 1, "会社が発表した今期の利益予想が基準（倍）"),
         ("pbr", "PBR", 68, "pbr", 1, "株価純資産倍率（倍）"),
         ("psr", "PSR", 68, "psr", 1, "株価売上高倍率（倍）"),
         ("dy", "配当利回り", 88, "pct2", -1, "直近の年間配当÷株価"),
         ("roe", "ROE", 74, "pct", -1, "自己資本利益率。純利益÷自己資本"),
         ("roa", "ROA", 74, "pct", -1, "総資産利益率。純利益÷総資産"),
         ("opm", "営業利益率", 90, "pct", -1, "営業利益÷売上高"),
         ("eqr", "自己資本比率", 102, "pct", -1, "自己資本÷総資産"),
         ("sg", "増収率", 80, "pct", -1, "直近の本決算の売上高の前期比")]
    return [x for x in c if not (us and x[0] == "fper")]


def num(s):
    try:
        v = float(str(s).strip().replace(",", ""))
    except (TypeError, ValueError):
        return None
    return v if v == v and abs(v) != float("inf") else None


def rnd(v, n):
    if v is None:
        return None
    r = round(v, n)
    return int(r) if r == int(r) else r


def last_price(base, code):
    """株価CSVの末尾だけを読み、(終値, 前日比%) を返す。銘柄ページの株価と同じ値。"""
    p = Path(base) / "data" / "prices" / f"{code}.csv"
    try:
        with open(p, "rb") as f:
            head = f.readline().decode("utf-8-sig").strip().split(",")
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 2000))
            lines = f.read().decode("utf-8", "ignore").strip().splitlines()[1:]
        i = head.index("close")
    except (OSError, ValueError):
        return None, None
    c = [num(x.split(",")[i]) for x in lines if x.count(",") >= i]
    c = [x for x in c if x is not None]
    if not c:
        return None, None
    return c[-1], ((c[-1] / c[-2] - 1) * 100 if len(c) > 1 and c[-2] else None)


def row(code, name, market, sector, lt, sc, base=BASE):
    """一覧の1行。[コード, 銘柄名, 市場, 業種, 株価, 前日比, …columns() の順]"""
    us = is_us(base)
    px, chg = last_price(base, code)
    mc = (num(lt.get("時価総額")) or 0) / 1e8 or None if us else num(sc.get("時価総額(億円)"))
    v = dict(px=rnd(px, 4 if us and px is not None and px < 1 else 2 if us else 1), chg=rnd(chg, 2),
             mc=rnd(mc, 3 if mc and mc < 10 else 1),
             per=rnd(num(lt.get("PER")), 1), fper=rnd(num(sc.get("予想PER")), 1), pbr=rnd(num(lt.get("PBR")), 2),
             psr=rnd(num(lt.get("PSR")), 2), dy=rnd(num(sc.get("配当利回り(%)")), 2), roe=rnd(num(sc.get("ROE(%)")), 1),
             roa=rnd(num(sc.get("ROA(%)")), 1), opm=rnd(num(sc.get("営業利益率(%)")), 1),
             eqr=rnd(num(sc.get("自己資本比率(%)")), 1), sg=rnd(num(sc.get("売上高成長率(%)")), 1))
    # 実績の配当が取れていない銘柄は、会社の今期予想の利回りで補い、画面で「予」と付ける（行の最後に 1）
    fy = rnd(num(sc.get("予想配当利回り(%)")), 2) if v["dy"] is None and not us else None
    if fy is not None:
        v["dy"] = fy
    return [code, name, market, sector or "―"] + [v[c[0]] for c in columns(us)] + ([1] if fy is not None else [])


def render(rows, base=BASE):
    us = is_us(base)
    cols = columns(us)
    js = lambda x: json.dumps(x, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    note = ("PER・PBR・ROE などは直近の本決算の数字と最新の株価から計算しています。"
            "「赤字」は純損益がマイナスで PER を出せない銘柄、「債務超過」は自己資本がマイナスの銘柄、"
            "「―」は開示やデータが無い項目です（銀行などの金融は営業利益率がありません）。")
    note += ("配当利回りは特別配当や株価の急落で極端に高く出ることがあります。" if us else
             "予想PER は会社の今期の利益予想が基準で、予想を出していない会社は「―」です。配当利回りの「予」は、実績の配当が取れていないため会社の今期の配当予想で計算したものです。")
    return (PAGE.replace("__N__", f"{len(rows):,}").replace("__GEN__", f"{datetime.datetime.now():%Y-%m-%d %H:%M}")
            .replace("__PH__", "ティッカー・銘柄名で検索（例: AAPL、Apple）" if us else "コード・銘柄名で検索（例: 7203、トヨタ）")
            .replace("__NOTE__", note).replace("__W__", str(sum(c[2] for c in cols)))
            .replace("__US__", "true" if us else "false")
            .replace("__MK__", js(["NYSE", "NASDAQ", "NYSE American"] if us else ["プライム", "スタンダード", "グロース"]))
            .replace("__COLS__", js([list(c) for c in cols])).replace("__ROWS__", js(rows)))


PAGE = r"""<!DOCTYPE html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>株式分析ダッシュボード | 銘柄一覧</title><link rel="stylesheet" href="assets/one.css">
<style>.wrap{max-width:1680px}
#q,.flt select{font:inherit;border:1px solid var(--line);border-radius:10px;background:var(--card);color:var(--fg)}
#q{width:100%;font-size:15px;padding:10px 12px;margin:8px 0 8px}
.flt{display:grid;grid-template-columns:1fr 1.4fr 1.2fr auto;gap:8px;align-items:center;margin:0 0 8px;max-width:900px}
.flt select{font-size:13.5px;padding:7px 8px;min-width:0;width:100%}
.flt button{font:inherit;font-size:12.5px;border:1px solid var(--line);background:var(--card);color:var(--fg2);border-radius:10px;padding:7px 10px;cursor:pointer;white-space:nowrap}
.cnt{font-size:12px;color:var(--mut);margin:0 2px 6px}
.card.list{padding:0;overflow:visible}
.ixh{position:sticky;top:0;z-index:5;overflow:hidden;background:var(--card);border-bottom:1px solid var(--axis);border-radius:12px 12px 0 0}
.ixb{overflow-x:auto;-webkit-overflow-scrolling:touch}
.list table{border-collapse:separate;border-spacing:0;table-layout:fixed;width:100%;min-width:calc(var(--nm) + var(--k)*__W__px);font-size:13px;white-space:nowrap;font-variant-numeric:tabular-nums}
.list{--nm:250px;--k:1}.list col.c0{width:auto}
.list th,.list td{padding:8px 10px 8px 4px;text-align:right}
.list td{border-bottom:1px solid var(--line)}
.list th{padding:0}
.list th button{all:unset;box-sizing:border-box;display:block;width:100%;padding:10px 10px 9px 2px;font-size:11.5px;font-weight:600;color:var(--mut);cursor:pointer;text-align:right}
.list th button:hover{color:var(--fg)}.list th button:focus-visible{outline:2px solid var(--acc);outline-offset:-2px}
.list th.on button{color:var(--fg);font-weight:800}
.list th:first-child,.list td:first-child{position:sticky;left:0;z-index:1;text-align:left;background:var(--card);padding-left:12px}
.list th:first-child{padding-left:0}.list th:first-child button{text-align:left;padding-left:12px}
.list td:first-child{overflow:hidden}
.list td a{display:block;color:var(--fg);text-decoration:none;overflow:hidden;text-overflow:ellipsis}
.list td a b{margin-right:8px}
.list td small{display:block;color:var(--mut);font-size:11px;overflow:hidden;text-overflow:ellipsis;margin-top:1px}
.list tbody tr{cursor:pointer}.list tbody tr:hover td{background:var(--neubg)}
.list .u{color:var(--good)}.list .d{color:var(--bad)}.list .na{color:var(--mut)}.list .t{color:var(--mut);font-size:11.5px}
.list .sc td:first-child,.list .sc th:first-child{box-shadow:1px 0 0 var(--axis)}
.none{padding:14px 12px;color:var(--mut);margin:0}
.nt{font-size:11.5px;line-height:1.7;color:var(--mut);margin:10px 2px}
#more{display:block;width:100%;margin:8px 0;font:inherit;font-size:13px;padding:8px;border:1px solid var(--line);border-radius:10px;background:var(--card);color:var(--fg2);cursor:pointer}
@media (max-width:760px){.list{--nm:126px;--k:.85}.list col.c0{width:126px}.list table{font-size:12.5px}.list th button{font-size:11px;padding-right:8px;padding-left:0}.list td{padding-right:8px;padding-left:2px}
.list td a b{display:block;margin:0;font-size:12px}.list td:first-child,.list th:first-child button{padding-left:10px}}
@media (max-width:600px){.flt{grid-template-columns:1fr 1fr}.flt .srt{grid-column:1/2}}</style></head>
<body><div class="wrap"><header><h1><a href="../index.html" title="トップへ" style="text-decoration:none;color:inherit;margin-right:8px">‹</a>株式分析ダッシュボード</h1><span class="meta">__N__銘柄 ・ 生成 __GEN__</span></header>
<input id="q" type="search" placeholder="__PH__" autocomplete="off" autofocus>
<div class="flt"><select id="fm" aria-label="市場"></select><select id="fs" aria-label="業種"></select>
<select id="so" class="srt" aria-label="並び順"></select>
<button id="clr" type="button">条件をクリア</button></div>
<div class="cnt" id="cnt"></div>
<div class="card list" id="list"><div class="ixh" id="hd"></div><div class="ixb" id="bd"></div></div>
<button id="more" type="button" hidden></button><p class="nt">__NOTE__</p></div>
<script>const US=__US__,C=__COLS__,MK=__MK__;const R=__ROWS__;const $=id=>document.getElementById(id);
const L=$('bd'),H=$('hd'),Q=$('q'),FM=$('fm'),FS=$('fs'),SO=$('so');const STEP=200;let lim=STEP;
const KEY='oneIndexFilter',IX={code:0};C.forEach((c,i)=>IX[c[0]]=i+4);
// 並べ替え：S=[列, 向き]。倍率（PER・PBR・PSR）は 0 以下を「値なし」と同じく最後に置く
const DEF=['mc',-1],POS={per:1,fper:1,pbr:1,psr:1};let S=DEF.slice();
const PRE=[['mc',-1,'時価総額が大きい順'],['mc',1,'時価総額が小さい順'],['code',1,'コード順'],['code',-1,'コードの逆順'],['chg',-1,'値上がり率が高い順'],['chg',1,'値下がり率が大きい順'],
['per',1,'PERが低い順'],['fper',1,'予想PERが低い順'],['pbr',1,'PBRが低い順'],['psr',1,'PSRが低い順'],['dy',-1,'配当利回りが高い順'],['roe',-1,'ROEが高い順'],['roa',-1,'ROAが高い順'],
['opm',-1,'営業利益率が高い順'],['eqr',-1,'自己資本比率が高い順'],['sg',-1,'増収率が高い順']].filter(p=>p[0] in IX);
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function opts(sel,label,i){const c={};R.forEach(x=>{const v=x[i];c[v]=(c[v]||0)+1;});
 let ks=Object.keys(c);ks=i===2?MK.filter(k=>c[k]).concat(ks.filter(k=>!MK.includes(k)).sort()):ks.sort((a,b)=>a==='―'?1:b==='―'?-1:a.localeCompare(b,'ja'));
 sel.innerHTML=`<option value="">${label}（すべて）</option>`+ks.map(k=>`<option value="${esc(k)}">${esc(k)}（${c[k].toLocaleString()}）</option>`).join('');}
opts(FM,'市場',2);opts(FS,'業種',3);
function drawSo(){const v=S.join(':'),hit=PRE.some(p=>p[0]+':'+p[1]===v);
 SO.innerHTML=PRE.map(p=>`<option value="${p[0]}:${p[1]}">${p[2]}</option>`).join('')+(hit?'':`<option value="${v}">${C[IX[S[0]]-4][1]}が${S[1]<0?'高い':'低い'}順</option>`);SO.value=v;}
const nf=(v,d)=>v.toLocaleString('ja-JP',{minimumFractionDigits:d,maximumFractionDigits:d}).replace('-','−');
const NA='<span class="na">―</span>',T=s=>`<span class="t">${s}</span>`;
function mc(v){const u=US?'ドル':'円';if(v>=10000)return nf(v/10000,v>=100000?1:2)+'兆'+u;if(US&&v<1)return nf(v*100,v<.1?1:0)+'百万'+u;return nf(v,v<10?1:0)+'億'+u;}
function cell(k,v,f){if(v==null)return NA;
 switch(k){
 case'px':return US?nf(v,v<1?4:2):nf(v,v%1?1:0);
 case'chg':return `<span class="${v>0?'u':v<0?'d':''}">${v>0?'+':''}${nf(v,2)}%</span>`;
 case'mc':return mc(v);
 case'per':return v<=0?T('赤字'):nf(v,v>=1000?0:1);
 case'pbr':return v<=0?T('債務超過'):nf(v,v>=100?0:2);
 case'psr':return v<0?NA:nf(v,v>=100?0:2);
 case'pct2':return (f?'<span class="t" title="会社の今期の配当予想で計算">予 </span>':'')+nf(v,2)+'%';
 default:return v>=1000?'1,000%超':v<=-1000?'−1,000%超':nf(v,1)+'%';}}
const CG='<colgroup><col class="c0">'+C.map(c=>`<col style="width:calc(var(--k)*${c[2]}px)">`).join('')+'</colgroup>';
function head(){const th=(k,l,t)=>{const on=S[0]===k;return `<th scope="col"${on?` class="on" aria-sort="${S[1]>0?'ascending':'descending'}"`:''}><button type="button" data-k="${k}"${t?` title="${esc(t)}"`:''}>${l}${on?(S[1]>0?' ▲':' ▼'):''}</button></th>`;};
 const x=L.scrollLeft;H.innerHTML=`<table>${CG}<thead><tr>${th('code','銘柄','')}${C.map(c=>th(c[0],c[1],c[5])).join('')}</tr></thead></table>`;H.scrollLeft=x;}
function save(){try{localStorage.setItem(KEY,JSON.stringify({m:FM.value,s:FS.value,o:S.join(':')}));}catch(e){}}
function load(){try{const v=JSON.parse(localStorage.getItem(KEY)||'null');if(!v)return;FM.value=v.m||'';FS.value=v.s||'';if(FM.selectedIndex<0)FM.value='';if(FS.selectedIndex<0)FS.value='';
 const o=({mcap:'mc:-1',mcapa:'mc:1',code:'code:1'}[v.o]||v.o||'').split(':');if(o[0] in IX&&(o[1]==='1'||o[1]==='-1'))S=[o[0],+o[1]];}catch(e){}}
function show(){const q=Q.value.trim().toLowerCase(),m=FM.value,s=FS.value,[k,d]=S,i=IX[k];
 const r=R.filter(x=>(!m||x[2]===m)&&(!s||x[3]===s)&&(!q||x[0].toLowerCase().startsWith(q)||x[1].toLowerCase().includes(q)));
 const val=x=>x[i]==null||POS[k]&&x[i]<=0?null:x[i];
 if(k==='code')r.sort((a,b)=>d*(a[0]<b[0]?-1:a[0]>b[0]?1:0));
 else r.sort((a,b)=>{const p=val(a),t=val(b);return p==null?(t==null?0:1):t==null?-1:d*(p-t);});
 const n=r.length,v=r.slice(0,lim);
 $('cnt').textContent=n?`${n.toLocaleString()}銘柄`+(n>v.length?`（${v.length.toLocaleString()}件を表示）`:''):'';
 head();drawSo();
 L.innerHTML=n?`<table aria-label="銘柄一覧">${CG}<tbody>${v.map(x=>`<tr data-c="${esc(x[0])}"><td><a href="${esc(x[0])}.html" title="${esc(x[1])}"><b>${esc(x[0])}</b>${esc(x[1])}</a><small>${esc(x[2])}・${esc(x[3])}</small></td>${C.map((c,j)=>`<td>${cell(c[3],x[j+4],x[C.length+4])}</td>`).join('')}</tr>`).join('')}</tbody></table>`:'<p class="none">見つかりません</p>';
 const mb=$('more');mb.hidden=n<=v.length;mb.textContent=`さらに表示（残り ${(n-v.length).toLocaleString()}件）`;}
function reset(){lim=STEP;show();}
Q.oninput=reset;[FM,FS].forEach(e=>e.onchange=()=>{save();reset();});
SO.onchange=()=>{const o=SO.value.split(':');S=[o[0],+o[1]];save();reset();};
// 列名：1回目＝見やすい向き、2回目＝逆向き、3回目＝時価総額の順に戻る
H.onclick=e=>{const b=e.target.closest('button');if(!b)return;const k=b.dataset.k,f=k==='code'?1:C[IX[k]-4][4];
 S=S[0]!==k?[k,f]:S[1]===f?[k,-f]:k==='mc'?[k,f]:DEF.slice();save();reset();const n=H.querySelector(`[data-k="${k}"]`);if(n)n.focus({preventScroll:true});};
L.onscroll=()=>{H.scrollLeft=L.scrollLeft;$('list').classList.toggle('sc',L.scrollLeft>0);H.classList.toggle('sc',L.scrollLeft>0);L.classList.toggle('sc',L.scrollLeft>0);};
H.onscroll=()=>{if(H.scrollLeft!==L.scrollLeft)L.scrollLeft=H.scrollLeft;};
L.onclick=e=>{if(e.target.closest('a')||String(getSelection()))return;const t=e.target.closest('tr');if(t){const u=t.dataset.c+'.html';e.metaKey||e.ctrlKey?window.open(u):location.href=u;}};
$('more').onclick=()=>{lim+=STEP;show();};
$('clr').onclick=()=>{Q.value='';FM.value='';FS.value='';S=DEF.slice();save();reset();};
Q.onkeydown=e=>{if(e.key==='Enter'){const a=L.querySelector('a');if(a)location.href=a.href;}};load();show();</script></body></html>"""
