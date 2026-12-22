"""AI予想を各画面に差し込む。
  python aip_site.py jp|us preview <出力フォルダ> [銘柄 …]   公開中のファイルは変えずに見本だけ作る
  python aip_site.py jp|us apply                              本番のファイルに差し込む（変更前は .pre_ai）"""
import sys, os, shutil, runpy
from pathlib import Path
from aip_data import CFG, JP

ONE_CSS = r'''/* AI予想（2026-12-21） */
#aicard{margin-top:10px}#aicard h2{display:flex;align-items:baseline;gap:4px 8px;flex-wrap:wrap}
.aigrid{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(0,1fr);gap:10px 26px;align-items:start}.aigrid>div{min-width:0}
.ait{width:100%;border-collapse:collapse;font-size:12.5px;white-space:nowrap}.ait th{font-size:10.5px;font-weight:600;color:var(--mut);text-align:right;padding:3px 6px;vertical-align:bottom}
.ait td{padding:6px;border-top:1px solid var(--line);text-align:right;font-weight:700}.ait th:first-child,.ait td:first-child{text-align:left;padding-left:2px}
.ait td small{font-weight:400;color:var(--mut);font-size:10.5px}.ait tr[data-h]{cursor:pointer}.ait tr.on td{background:color-mix(in srgb,var(--fg) 6%,var(--card))}
.aib{display:inline-block;position:relative;width:44px;height:7px;border-radius:2px;background:color-mix(in srgb,var(--fg) 10%,var(--card));margin-left:6px;vertical-align:middle}.aib i{position:absolute;top:0;bottom:0;border-radius:2px}
.aib::after{content:"";position:absolute;left:50%;top:-2px;bottom:-2px;width:1px;background:var(--mut)}
.aiw{font-size:11.5px;color:var(--fg2);line-height:1.7;margin-top:8px}.aiw b{color:var(--fg)}
.air{display:flex;flex-wrap:wrap;gap:5px;margin-top:6px}.air span{font-size:11px;border:1px solid var(--line);border-left-width:3px;border-radius:6px;padding:2px 8px;color:var(--fg2)}.air span b{color:var(--fg);margin-left:4px}.airh{font-size:11.5px;color:var(--fg2);margin-top:10px}.airh b{color:var(--fg)}
#ai-fan svg{display:block;width:100%;height:auto}.ailg{display:flex;flex-wrap:wrap;gap:2px 12px;font-size:10.5px;color:var(--mut)}.ailg i{display:inline-block;width:12px;height:3px;margin-right:4px;vertical-align:middle;border-radius:2px}
@media (max-width:1100px){.aigrid{grid-template-columns:minmax(0,1fr)}}
@media (max-width:640px){.ait{font-size:11.5px}.ait td,.ait th{padding:5px 3px}.ait th{white-space:normal}.ait td small{display:block}.aib{display:none}}
'''
ONE_HTML = '''<section class="card" id="aicard" hidden>
  <h2><span style="white-space:nowrap">AI予想</span> <span class="hint" id="ai-hint"></span><a class="jklink" href="../ai_yosou.html#rk">AI予想ランキング ›</a></h2>
  <div class="aigrid"><div id="ai-t"></div><div id="ai-fan"></div></div>
  <div id="ai-ref"></div>
</section>
'''
ONE_JS = r'''/* ---------- AI予想（AI予想/aip_page.py → data/ai_yosou/per/<コード>.json） ---------- */
(function(){const A=DATA.ai,card=$('aicard');if(!card||!A||!A.h)return;card.hidden=false;
 const U='var(--candleU)',Dn='var(--candleD)',BL='#3b82f6',OR='#e08a00',HZ=[[1,'翌営業日'],[5,'1週間先'],[20,'1か月先'],[60,'3か月先']];
 const pc=(v,d=1)=>v==null?'―':fmt(v*100,d)+'%',cl=p=>p==null?'var(--mut)':p>=.525?U:p<=.475?Dn:'var(--fg)';
 const pf=v=>A.cur==='ドル'?fmt(v,Math.abs(v)>=1000?0:2):fmt(v,Math.abs(v)>=1000?0:1);
 const bar=p=>{if(p==null)return '';const w=Math.min(50,Math.abs(p-.5)*250);return `<span class="aib"><i style="left:${p<.5?50-w:50}%;width:${w}%;background:${p<.5?Dn:U}"></i></span>`;};
 let H=20;try{H=+localStorage.getItem('one-ai-h')||20}catch(e){}
 $('ai-hint').textContent=A.asof.slice(5).replace('-','/')+' の終値で予想'+(A.liq?'':'・売買が少ないため参考');
 const rk=v=>v==null?'':` <small>${fmt(v,0)}位</small>`;
 function draw(){
  $('ai-t').innerHTML=`<table class="ait"><tr><th></th><th>機械学習<br>上昇確率・順位</th><th>時系列AI<br>上昇確率・順位</th><th>80%の範囲（${A.cur}）<br>機械学習</th></tr>`+HZ.map(([h,t])=>{const v=A.h[h];return `<tr data-h="${h}" class="${h===H?'on':''}"><td>${t}</td><td><span style="color:${cl(v[0])}">${pc(v[0])}</span>${bar(v[0])}${rk(v[1])}</td><td><span style="color:${cl(v[2])}">${pc(v[2])}</span>${bar(v[2])}${rk(v[3])}</td><td>${pf(A.px*Math.exp(v[4]))} 〜 ${pf(A.px*Math.exp(v[5]))}</td></tr>`}).join('')+'</table>';
  const v=A.h[H],b=A.bt[H],t=HZ.find(x=>x[0]===H)[1];
  $('ai-t').insertAdjacentHTML('beforeend',`<div class="aiw">順位は売買が十分な ${fmt(A.n,0)} 銘柄の中での上がりやすさ。<b>${t}の機械学習の根拠</b>：${v[8].map(j=>`<span style="color:${j>0?U:Dn}">${j>0?'＋':'−'}</span>${A.g[Math.abs(j)-1]}`).join('、')}<br><b>過去の成績（${t}）</b>：上位1割が銘柄の真ん中を上回った割合は 機械学習 ${pc(b[0])}・時系列AI ${pc(b[3])}（でたらめなら50%）。1銘柄ごとの当たり外れは大きいです。</div>`);
  [...$('ai-t').querySelectorAll('tr[data-h]')].forEach(r=>r.onclick=()=>{H=+r.dataset.h;try{localStorage.setItem('one-ai-h',H)}catch(e){}draw();});
  const c=DATA.px.c.slice(-60),n=c.length,sp=c[n-1],W=420,Hh=170,k=sp/A.px,X=i=>4+i*(W*.56)/(n-1),x0=X(n-1),xf=h=>x0+(W-46-x0)*Math.sqrt(h/60);
  const P=(a,m,z)=>HZ.map(([h])=>A.h[h][a]==null?null:[h,sp*Math.exp(A.h[h][a]),sp*Math.exp(A.h[h][m]),sp*Math.exp(A.h[h][z])]).filter(Boolean),M=P(4,9,5),T=P(6,10,7),all=[...c,...M.flatMap(a=>a.slice(1)),...T.flatMap(a=>a.slice(1))],lo=Math.min(...all),hi=Math.max(...all),Y=v=>8+(Hh-28)*(1-(v-lo)/(hi-lo||1));
  const band=(Q,o)=>Q.length?`<path d="M${x0} ${Y(sp)}${Q.map(a=>`L${xf(a[0])} ${Y(a[3])}`).join('')}${[...Q].reverse().map(a=>`L${xf(a[0])} ${Y(a[1])}`).join('')}Z" fill="${o}" fill-opacity=".15" stroke="${o}" stroke-opacity=".55" stroke-width=".8"/><polyline fill="none" stroke="${o}" stroke-width="1.7" points="${x0},${Y(sp)} ${Q.map(a=>xf(a[0])+','+Y(a[2])).join(' ')}"/>`:'';
  $('ai-fan').innerHTML=`<svg viewBox="0 0 ${W} ${Hh}">${[hi,sp,lo].map(v=>`<text x="${W-42}" y="${Y(v)+3}" font-size="10" fill="var(--mut)">${pf(v)}</text>`).join('')}${band(M,BL)}${band(T,OR)}<line x1="${xf(H)}" x2="${xf(H)}" y1="4" y2="${Hh-18}" stroke="var(--mut)" stroke-dasharray="3 3"/><polyline fill="none" stroke="var(--fg)" stroke-width="1.6" points="${c.map((v,i)=>X(i)+','+Y(v)).join(' ')}"/><text x="4" y="${Hh-5}" font-size="10" fill="var(--mut)">60日前</text><text x="${x0}" y="${Hh-5}" font-size="10" text-anchor="middle" fill="var(--mut)">いま</text>${[[5,'1週'],[20,'1か月'],[60,'3か月']].map(([h,s])=>`<text x="${xf(h)}" y="${Hh-5}" font-size="10" text-anchor="middle" fill="var(--mut)">${s}</text>`).join('')}</svg><div class="ailg"><span><i style="background:${BL}"></i>機械学習</span><span><i style="background:${OR}"></i>時系列AI</span><span>帯＝80%の幅、線＝真ん中の値</span></div>`;}
 const RF=A.ref||[];if(RF.length){const u=RF.filter(x=>x[3]>0).length,d=RF.filter(x=>x[3]<0).length,use=new Set(A.used||[]);
  $('ai-ref').innerHTML=`<div class="airh"><b>参考材料</b>　<span style="color:${U};font-weight:800">追い風 ${u}</span>・<span style="color:${Dn};font-weight:800">向かい風 ${d}</span>・中立 ${RF.length-u-d}　（上の確率とは別に、決算・需給・アナリスト・ニュースを数えたもの${RF.some(x=>use.has(x[1]))?'。●は確率の計算にも使用':'。確率の計算には未使用'}）</div><div class="air">${RF.map(x=>`<span style="border-left-color:${x[3]>0?U:x[3]<0?Dn:'var(--mut)'}">${use.has(x[1])?'●':''}${x[0]}<b style="${x[3]?'color:'+(x[3]>0?U:Dn):''}">${x[2]}</b></span>`).join('')}</div>`;}
 draw();
})();
'''
IDX_CSS = '''/* AI予想（2026-12-21） */
#aiSec table{min-width:0;width:100%}#aiSec table td{white-space:nowrap}@media (max-width:640px){#aiSec th,#aiSec td{padding-left:2px;padding-right:2px}#aiSec td small{font-size:9.5px;letter-spacing:-.02em}}#aiSec td small{display:block;font-weight:400;font-size:10.5px;color:var(--muted)}#aiSec .seg{margin:0 0 8px}
'''
IDX_HTML = '''  <section class="panel" id="aiSec" hidden>
    <h2>AI予想 <a href="./ai_yosou.html#ix" style="float:right;font-size:12px;font-weight:600;color:inherit">AI予想の詳細 ›</a></h2>
    <div class="seg" id="aiHz"></div>
    <div class="tablewrap"><table id="aiTb"></table></div>
    <div class="note" id="aiNote"></div>
  </section>

  <div class="controls" role="group" aria-label="期間">'''
IDX_JS = r'''/* AI予想（AI予想/aip_page.py が作る ai_yosou_idx.json） */
fetch("./ai_yosou_idx.json?" + Date.now(), {cache: "no-store"}).then(r => r.ok ? r.json() : null).then(A => {
  if (!A) return; const $a = id => document.getElementById(id), HZ = [[1,"翌営業日"],[5,"1週間先"],[20,"1か月先"],[60,"3か月先"]]; let H = 20;
  const f = (v, d) => Number(v).toLocaleString("ja-JP", {minimumFractionDigits: d, maximumFractionDigits: d}), px = v => f(v, v >= 1000 ? 0 : 2), pc = v => f(v * 100, 0) + "%";
  const cell = (x, k) => { const v = x[k][H]; return v ? `<td>${pc(v[0])}<small>${px(x.px * Math.exp(v[1]))} 〜 ${px(x.px * Math.exp(v[3]))}</small></td>` : "<td>―</td>"; };
  const draw = () => { const a = A.ih[H];
    $a("aiHz").innerHTML = HZ.map(([h, t]) => `<button type="button" data-h="${h}" aria-pressed="${h === H}">${t}</button>`).join("");
    $a("aiTb").innerHTML = "<tr><th>指数</th><th>機械学習</th><th>時系列AI</th></tr>" + A.idx.map(x => `<tr><td>${x.n}<small>${x.d.slice(5).replace("-", "/")} ${px(x.px)}</small></td>${cell(x, "ml")}${cell(x, "ts")}</tr>`).join("");
    $a("aiNote").textContent = `上段＝上がる確率、下段＝80%の確率で収まる範囲。指数の上げ下げは、過去の検証ではどちらも当てられていません（的中率 機械学習 ${pc(a.hit_ml)}・時系列AI ${pc(a.hit_ts)}、毎回「上がる」と答えた場合 ${pc(a.up)}）。値動きの幅の目安としてご覧ください。`; };
  $a("aiHz").onclick = e => { const b = e.target.closest("button"); if (b) { H = +b.dataset.h; draw(); } };
  $a("aiSec").hidden = false; draw();
}).catch(() => {});
const DAY = 86400000;'''
FD_CSS = '''#t-ai td{vertical-align:middle}#t-ai th.wy{text-align:left}#t-ai td.wy{text-align:left;font-size:11.5px;color:var(--text-secondary)}#t-ai td.key,#t-ai th.key{background:var(--tint);font-weight:600}
@media (max-width:640px){#t-ai .hsp{display:none}#t-ai td.stk,#t-ai th.stk{width:7.6em;min-width:7.6em;max-width:7.6em}#t-ai .stk .nm{max-width:7.4em;white-space:normal;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}#t-ai .stk .mi,#t-ai .stk .flag{display:none}#t-ai th{white-space:normal;font-size:11px}}
'''
FD_TAB = '''  <button class="tab" role="tab" data-p="ai" aria-selected="false" id="tab-ai">AI予想</button>
'''
FD_HTML = '''<section class="panel" id="p-ai" hidden>
  <div class="card">
    <h2>AI予想</h2>
    <div class="rkg" id="aihz"></div>
    <div class="rkopt"><span>上昇確率</span><span class="anmin" id="aimin"></span><span class="anmin" id="aiagr"></span><span id="aiinfo"></span></div>
    <div class="tablebox"><table id="t-ai"><thead></thead><tbody></tbody></table></div>
    <div class="empty" id="ai-empty" hidden>条件に合う銘柄がありません。</div>
    <button class="more" id="ai-more" hidden>さらに表示</button>
  </div>
</section>

'''
FD_JS = r'''/* ---------- AI予想（AI予想/aip_page.py の screen.json。行＝[コード, 売買が十分か, 期間ごとの [機械学習の確率,順位,時系列AIの確率,順位,幅の下,上,…,根拠]]） ---------- */
const AI=DATA.ai;
if(!AI){const b=$('#tab-ai');if(b)b.remove();const p=$('#p-ai');if(p)p.remove();}
let aiH=2,aiMin=0,aiAgr=false,aiRef=false,aiSk='rk',aiAsc=true,aiLim=200;const AIHZ=[[1,'翌営業日'],[5,'1週間先'],[20,'1か月先'],[60,'3か月先']];
if(AI){try{aiH=+(localStorage.getItem('fdb-aih')??2)}catch(_){}
 $('#aihz').innerHTML=AIHZ.map((h,i)=>`<button type="button" class="chip" data-i="${i}">${h[1]}</button>`).join('');
 $('#aihz').onclick=e=>{const b=e.target.closest('.chip');if(!b)return;aiH=+b.dataset.i;aiLim=200;try{localStorage.setItem('fdb-aih',aiH)}catch(_){};refresh();};
 $('#aimin').innerHTML=[[0,'すべて'],[.5,'50%以上'],[.525,'52.5%以上'],[.55,'55%以上']].map(m=>`<button type="button" class="chip" data-m="${m[0]}">${m[1]}</button>`).join('');
 $('#aimin').onclick=e=>{const b=e.target.closest('.chip');if(!b)return;aiMin=+b.dataset.m;aiLim=200;refresh();};
 $('#aiagr').innerHTML='<button type="button" class="chip" title="機械学習・時系列AIの両方で上位2割">両方で上位2割</button><button type="button" class="chip" title="決算・需給・アナリスト・ニュースの追い風が向かい風より3つ以上多い">参考材料も追い風</button>';$('#aiagr').onclick=e=>{const b=e.target.closest('.chip');if(!b)return;if(b===$('#aiagr').children[1])aiRef=!aiRef;else aiAgr=!aiAgr;aiLim=200;refresh();};
 $('#ai-more').onclick=()=>{aiLim+=200;refresh();};
 $('#t-ai').querySelector('thead').onclick=e=>{const th=e.target.closest('th[data-k]');if(!th)return;const k=th.dataset.k;if(aiSk===k)aiAsc=!aiAsc;else{aiSk=k;aiAsc=k==='rk'||k==='tk';}refresh();};}
function renderAI(){if(!AI)return;const h=AIHZ[aiH][0],b=AI.bt[h],nq=AI.rows.filter(x=>x[1]).length*.2;
 document.querySelectorAll('#aihz .chip').forEach(x=>x.setAttribute('aria-pressed',+x.dataset.i===aiH));document.querySelectorAll('#aimin .chip').forEach(x=>x.setAttribute('aria-pressed',+x.dataset.m===aiMin));$('#aiagr').children[0].setAttribute('aria-pressed',aiAgr);$('#aiagr').children[1].setAttribute('aria-pressed',aiRef);
 const pass=new Set(rows.map(r=>String(r[ix['コード']]))),V=x=>x[2][aiH];
 let L=AI.rows.filter(x=>x[1]&&(!aiRef||x[3][0]-x[3][1]>=3)&&pass.has(String(x[0]))&&V(x)[0]>=aiMin&&(!aiAgr||(V(x)[1]<=nq&&V(x)[3]<=nq)));
 const K={rk:x=>V(x)[1],p:x=>V(x)[0],tk:x=>V(x)[3],t:x=>V(x)[2],w:x=>V(x)[5]-V(x)[4],rf:x=>x[3][0]-x[3][1]}[aiSk];L.sort((a,c)=>{const p=K(a),q=K(c);return p==null?1:q==null?-1:(p-q)*(aiAsc?1:-1)});
 $('#aiinfo').textContent=`売買が十分な銘柄だけ・該当 ${ni(L.length)} 銘柄（${AI.asof} の終値で予想）。過去の検証で上位1割が銘柄の真ん中を上回った割合：機械学習 ${nf(b[0]*100,1)}%・時系列AI ${nf(b[1]*100,1)}%`;
 const C=[['銘柄','','stk'],['機械学習の順位','rk',''],['上昇確率','p',''],['時系列AIの順位','tk',''],['上昇確率','t',''],['80%の幅（機械学習）','w','hsp'],['参考材料（追い風・向かい風）','rf','hsp'],['根拠（機械学習）','','hsp wy']];
 const t=$('#t-ai'),pp=p=>p==null?'—':`<span class="${p>=.525?'up':p<=.475?'dn':''}">${nf(p*100,1)}%</span>`;
 t.querySelector('thead').innerHTML='<tr>'+C.map(([n,k,c])=>`<th class="${c}${k&&k===aiSk?' key sorted'+(aiAsc?' asc':''):''}"${k?` data-k="${k}"`:''}>${n}</th>`).join('')+'</tr>';
 t.querySelector('tbody').innerHTML=L.slice(0,aiLim).map(x=>{const r=SBY[String(x[0])],v=V(x),k=c=>c===aiSk?' class="key"':'';
  return `<tr data-c="${x[0]}"><td class="stk">${r?cellHTML(r,COL['銘柄名']):x[0]}</td><td${k('rk')}>${ni(v[1])}</td><td${k('p')}>${pp(v[0])}</td><td${k('tk')}>${v[3]==null?'—':ni(v[3])}</td><td${k('t')}>${pp(v[2])}</td><td class="hsp">${anSg((Math.exp(v[4])-1)*100)} 〜 ${anSg((Math.exp(v[5])-1)*100)}</td><td class="hsp"><span class="up">${x[3][0]}</span>・<span class="dn">${x[3][1]}</span></td><td class="hsp wy">${v[8].map(j=>`<span class="${j>0?'up':'dn'}">${j>0?'＋':'−'}</span>${AI.g[Math.abs(j)-1]}`).join('　')}</td></tr>`}).join('');
 $('#ai-empty').hidden=L.length>0;$('#ai-more').hidden=L.length<=aiLim;}
addEventListener('DOMContentLoaded',()=>{if(AI&&location.hash==='#ai')goTab('ai');});

function refresh(){'''


def rep(s, a, b, n=1):
    assert s.count(a) >= 1, "差し込み先が見つかりません: " + a[:60]
    return s.replace(a, b, n)


def patch(name, s, per, scr):
    if name == "one_screen_template.html":
        s = rep(s, "/* センチメント（2026-12-21） */", ONE_CSS + "/* センチメント（2026-12-21） */")
        s = rep(s, '<section class="card" id="sncard" hidden>', ONE_HTML + '<section class="card" id="sncard" hidden>')
        return rep(s, "/* ---------- センチメント（sentiment/make_sentiment.py", ONE_JS + "/* ---------- センチメント（sentiment/make_sentiment.py")
    if name == "make_one_screen.py":
        s = rep(s, "    # センチメント（sentiment/make_sentiment.py", f'''    # AI予想（AI予想/aip_page.py → data/ai_yosou/per/<コード>.json。2026-12-21）
    ai = None
    try:
        p = {per} / f"{{code}}.json"
        if p.exists():
            ai = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        ai = None
    # センチメント（sentiment/make_sentiment.py''')
        return rep(s, " sn=sn,", " sn=sn, ai=ai,")
    if name == "make_dashboard.py":
        s = rep(s, "</style>\n</head>", IDX_CSS + "</style>\n</head>")
        s = rep(s, '  <div class="controls" role="group" aria-label="期間">', IDX_HTML)
        return rep(s, "const DAY = 86400000;", IDX_JS)
    if name == "make_fundamental_dashboard.py":
        s = rep(s, "#t-analyst td{vertical-align:middle}", FD_CSS + "#t-analyst td{vertical-align:middle}")
        s = rep(s, '  <button class="tab" role="tab" data-p="screen"', FD_TAB + '  <button class="tab" role="tab" data-p="screen"')
        s = rep(s, '<section class="panel" id="p-analyst" hidden>', FD_HTML + '<section class="panel" id="p-analyst" hidden>')
        s = rep(s, "function refresh(){", FD_JS)
        s = rep(s, "  else if(tab==='screen'){", "  else if(tab==='ai'){renderAI();}\n  else if(tab==='screen'){")
        return rep(s, '    payload["analyst"] = None\n', f'''    payload["analyst"] = None
    # AI予想（AI予想/aip_page.py の screen.json）。「AI予想」タブで使う（2026-12-21）
    try:
        payload["ai"] = json.loads({scr}.read_text(encoding="utf-8"))
        payload["ai"]["rows"] = [r for r in payload["ai"]["rows"] if str(r[0]) in codes]
    except Exception:
        payload["ai"] = None
''')
    raise ValueError(name)


FILES = {"one_screen_template.html": None, "make_one_screen.py": None, "make_fundamental_dashboard.py": None}


def main():
    m, mode = sys.argv[1:3]; B = CFG[m]["base"]; dash = JP / "株価指数" / "make_dashboard.py"
    if mode == "apply":
        T = [B / f for f in FILES] + ([dash] if m == "jp" else [])
        new = {f: patch(f.name, f.read_text(encoding="utf-8"), 'BASE / "data" / "ai_yosou" / "per"', '(BASE / "data" / "ai_yosou" / "screen.json")') for f in T if "ai_yosou" not in f.read_text(encoding="utf-8")}
        for f, s in new.items():
            shutil.copy2(f, str(f) + ".pre_ai"); f.write_text(s, encoding="utf-8"); print("差し込み", f)
        return
    out = Path(sys.argv[3]).resolve(); codes = sys.argv[4:]; out.mkdir(parents=True, exist_ok=True); W = out / "_work"; W.mkdir(exist_ok=True)
    per, scr = f"Path({str(out / 'per')!r})", f"Path({str(out / 'screen.json')!r})"
    (W / "t.html").write_text(patch("one_screen_template.html", (B / "one_screen_template.html").read_text(encoding="utf-8"), per, scr), encoding="utf-8")

    def run(src, name, argv, env=None):
        s = patch(name, src.read_text(encoding="utf-8"), per, scr).replace('BASE / "one_screen_template.html"', f"Path({str(W / 't.html')!r})")
        if "\nfrom pathlib import Path" not in s: s = s.replace("import json", "import json\nfrom pathlib import Path", 1)
        os.environ.update(env or {}); sys.argv = [str(src)] + argv; sys.path.insert(0, str(src.parent)); os.chdir(B)
        try:
            exec(compile(s, str(src), "exec"), {"__name__": "__main__", "__file__": str(src)})
        except SystemExit as e:
            print(name, "終了", e.code)
    run(B / "make_one_screen.py", "make_one_screen.py", codes, {"ONE_OUT": str(out / "one")})
    run(B / "make_fundamental_dashboard.py", "make_fundamental_dashboard.py", ["--src", str(B / "fundamentals/analysis_nofin/dashboard_data.json"), "--out", str(out / "fundamentals.html")])
    run(dash, "make_dashboard.py", ["--outdir", str(CFG[m]["idx"]), "--html", str(out / "indices.html"), "--home", "./index.html"], {"KB_IDX_MARKET": m})


if __name__ == "__main__":
    main()
