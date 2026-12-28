/* 色の設定（上げ・下げの色を利用者が選ぶ。東証版・米国版で同じファイル）
   ・make_one_screen.py・make_chart_html.py・make_heatmap.py が各 assets/color.js に写し、<head> の CSS の直後で読み込む。ほかのページは add_nav.py（COLOR の一覧）、全指標は make_company_dashboards.py が入れる（最初の表示から選んだ色にするため）
   ・保存先は端末のブラウザ（localStorage kabu-colors）。既定（日本式）のときは何も上書きしない
   ・選んだ2色から、文字・塗り・薄い背景の色を明暗それぞれで作り、各ページの CSS の変数を上書きする */
(function(){
if(window.KBCOLOR)return;
const KEY='kabu-colors',D=document,R=D.documentElement;
const PG=(D.currentScript&&D.currentScript.dataset.p)||'';   // data-p：gy＝全指標（--ok などの名前が違う）、rl＝色を変えたら読み直すページ（グラフを最初に1回だけ描くマネーフロー・セクター）
const PRE=[
 {k:'jp',n:'日本式',s:'上げ＝赤・下げ＝緑（今の配色）',u:'#c8323a',d:'#0f7f63'},
 {k:'us',n:'米国式',s:'上げ＝緑・下げ＝赤',u:'#0f7f63',d:'#c8323a'},
 {k:'rb',n:'赤と青',s:'赤と緑が見分けにくい方にも',u:'#cc3a30',d:'#2468c2'},
 {k:'bo',n:'青とオレンジ',s:'赤と緑が見分けにくい方にも',u:'#2468c2',d:'#c65d07'}];
const SW=[['#c8323a','赤'],['#c65d07','オレンジ'],['#a67c00','黄土'],['#0f7f63','緑'],['#0b8597','青緑'],['#2468c2','青'],['#6b4fc4','紫'],['#c03a86','ピンク']];
/* ---- 色の計算 ---- */
const okc=v=>/^#[0-9a-f]{6}$/i.test(v||''),rgb=h=>[1,3,5].map(i=>parseInt(h.slice(i,i+2),16)),hex=a=>'#'+a.map(v=>Math.max(0,Math.min(255,Math.round(v))).toString(16).padStart(2,'0')).join('');
const mix=(a,b,t)=>{const x=rgb(a),y=rgb(b);return hex(x.map((v,i)=>v*t+y[i]*(1-t)));};   // a を t の割合
const lum=h=>{const c=rgb(h).map(v=>{v/=255;return v<=.03928?v/12.92:Math.pow((v+.055)/1.055,2.4);});return .2126*c[0]+.7152*c[1]+.0722*c[2];};
const con=(a,b)=>{const x=lum(a),y=lum(b);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05);};
const fit=(c,bg,min,to)=>{let r=c;for(let i=1;i<=40&&con(r,bg)<min;i++)r=mix(c,to,1-i/40);return r;};   // 背景との明るさの差が min 倍になるまで寄せる
function shades(c,dark){
  if(!dark){const f=fit(c,'#ffffff',3.8,'#000000');return{f,cd:f,t:fit(c,'#ffffff',5.6,'#000000'),b:mix(c,'#ffffff',.12),p:mix(c,'#ffffff',.45)};}
  const K='#101216',t=fit(c,K,7,'#ffffff');return{f:fit(fit(c,K,4,'#ffffff'),'#ffffff',3,'#000000'),cd:fit(c,K,5.4,'#ffffff'),t,b:mix(t,K,.2),p:mix(c,K,.55)};}
const vars=(u,d,dark)=>{const U=shades(u,dark),N=shades(d,dark);return Object.entries({
  '--z4':U.f,'--z3':U.p,'--z4t':U.t,'--candleU':U.cd,'--good':U.t,'--goodbg':U.b,'--up':U.t,'--upb':U.f,'--shu':U.t,
  '--z0':N.f,'--z1':N.p,'--z0t':N.t,'--candleD':N.cd,'--bad':N.t,'--badbg':N.b,'--dn':N.t,'--dnb':N.f,'--shd':N.t,'--sgb':shades(u,0).f,'--sgs':shades(d,0).f,'--sgbt':U.t,'--sgst':N.t,
  '--bull':U.t,'--bullbg':U.b,'--bear':N.t,'--bearbg':N.b,'--buy':U.t,'--buybg':U.b,'--sell':N.t,'--sellbg':N.b,'--pos':U.t,'--neg':N.t,'--add':U.t,'--del':N.t,'--up-bg':U.b,'--dn-bg':N.b,   // 需給・理論株価・セクター・マネーフロー・ドル円
  ...(PG==='gy'?{'--ok':U.t,'--okbg':U.b,'--wn':N.p,'--wn-ink':N.t}:{})}).map(([k,v])=>k+':'+v).join(';');};
/* ---- 保存と反映 ---- */
const DEF={p:'jp',u:PRE[0].u,d:PRE[0].d};
const read=()=>{try{const o=JSON.parse(localStorage.getItem(KEY));if(o&&okc(o.u)&&okc(o.d))return{p:o.p,u:o.u,d:o.d};}catch(e){}return{...DEF};};
let S=read();
const st=D.createElement('style');st.id='kb-color';
function paint(){const T=':root:root:root';
  window.KBSG=S.p==='jp'?null:{b:shades(S.u,0).f,s:shades(S.d,0).f};   // チャートの「買」「売」の札も選んだ色に（既定のときは各ページの赤・緑）
  st.textContent=S.p==='jp'?'':`${T}{${vars(S.u,S.d,0)}}@media (prefers-color-scheme:dark){${T}:not([data-theme="light"]){${vars(S.u,S.d,1)}}}${T}[data-theme="dark"]{${vars(S.u,S.d,1)}}`;}
paint();D.head.appendChild(st);
/* 説明文の「赤」「緑」を選んだ色の名前に。<span data-kbc="u|d|b|s">赤</span>（u＝上げ、d＝下げ、b＝買い方、s＝売り方）。既定のときは元の文字 */
const cname=h=>SW.reduce((a,b)=>dist(h,b[0])<dist(h,a[0])?b:a)[1];
const word=(k,def)=>S.p==='jp'?def:cname(k==='u'||k==='b'?S.u:S.d);
function words(){D.querySelectorAll('[data-kbc]').forEach(e=>{if(e.dataset.kbo==null)e.dataset.kbo=e.textContent;e.textContent=word(e.dataset.kbc,e.dataset.kbo);});}
function redraw(){   // canvas のグラフは描き直しが要る（分析ダッシュボード＝resize、個別チャート＝明暗の通知を利用）
  words();
  if(PG==='rl'){clearTimeout(redraw.t);redraw.t=setTimeout(()=>{try{sessionStorage.setItem('kb-color-open',P&&!P.hidden?'1':'')}catch(e){}location.reload();},500);return;}
  dispatchEvent(new Event('resize'));
  if(PG==='mo')R.setAttribute('data-theme',R.getAttribute('data-theme')||(matchMedia('(prefers-color-scheme:dark)').matches?'dark':'light'));   // 明暗の変化を見て描き直すページ（需給）
  if(D.getElementById('mainTitle')&&typeof window.renderCards==='function')window.renderCards();   // 主要指数のカード
  if(D.querySelector('#app>#top'))dispatchEvent(new MessageEvent('message',{data:{chartTheme:R.getAttribute('data-theme')||'light'}}));}
function set(o,quiet){S={p:o.p,u:o.u,d:o.d};paint();redraw();ui();
  if(!quiet){try{S.p==='jp'?localStorage.removeItem(KEY):localStorage.setItem(KEY,JSON.stringify(S));}catch(e){}if(API.onchange)API.onchange({...S});}}
addEventListener('storage',e=>{if(e.key===KEY||e.key===null){S=read();set(S,1);}});   // 別のタブで変えたとき
/* ---- 設定の画面 ---- */
const css=`
.kcb{-webkit-appearance:none;appearance:none;display:inline-grid;place-items:center;width:32px;height:32px;padding:0;margin:0;border:0;border-radius:8px;background:none;color:inherit;cursor:pointer;flex:none}
.kb-spacer{width:122px}
.kcb svg{width:22px;height:22px;display:block}.kcb .a{fill:var(--candleU,var(--up,#c8323a))}.kcb .b{fill:var(--candleD,var(--dn,#0f7f63))}
.kcb:focus-visible,.kcp button:focus-visible,.kcp input:focus-visible{outline:2px solid #2a78d6;outline-offset:2px}
.kcp{--k:#fff;--i:#0c0d10;--m:#5b6068;--l:#dfe2e7;--h:#f1f3f6;--a:#2a62d6;position:fixed;z-index:2147483000;right:12px;top:52px;width:344px;max-width:calc(100vw - 24px);max-height:calc(100dvh - 64px);overflow:auto;background:var(--k);color:var(--i);border:1px solid var(--l);border-radius:14px;box-shadow:0 12px 40px rgba(0,0,0,.22);padding:12px 14px 14px;font:13px/1.45 system-ui,-apple-system,"Hiragino Sans","Noto Sans JP",sans-serif;text-align:left}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]) .kcp{--k:#171a20;--i:#f2f4f8;--m:#a0a7b3;--l:#2f343e;--h:#222730;--a:#7ba6ff}}
:root[data-theme="dark"] .kcp{--k:#171a20;--i:#f2f4f8;--m:#a0a7b3;--l:#2f343e;--h:#222730;--a:#7ba6ff}
.kcp[hidden]{display:none}.kcp *{box-sizing:border-box}
.kcp .kch{display:flex;align-items:center;justify-content:space-between;margin-bottom:6px}.kcp .kch b{font-size:15px}
.kcp button{font:inherit;color:inherit;-webkit-appearance:none;appearance:none;margin:0;height:auto;white-space:normal;cursor:pointer}
.kcp .x{border:0;background:none;width:36px;height:36px;margin:-6px -8px -6px 0;font-size:20px;line-height:1;padding:0}
.kcp .ps{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.kcp .pr{display:grid;grid-template-columns:34px minmax(0,1fr);gap:8px;align-items:center;text-align:left;border:1.5px solid var(--l);border-radius:10px;background:none;padding:8px}
.kcp .pr[aria-pressed="true"]{border-color:var(--a);background:var(--h)}
.kcp .pr b{display:block;font-size:13.5px}.kcp .pr span{display:block;font-size:11px;line-height:1.35;color:var(--m)}
.kcp h4{margin:14px 0 5px;font-size:13px;font-weight:700;display:flex;align-items:center;justify-content:space-between}
.kcp h4 label{font-weight:400;font-size:12px;color:var(--m);display:flex;align-items:center;gap:6px;cursor:pointer}
.kcp input[type=color]{width:44px;height:30px;padding:2px;border:1px solid var(--l);border-radius:7px;background:var(--k);cursor:pointer}
.kcp .sw{display:grid;grid-template-columns:repeat(8,1fr);gap:4px}
.kcp .sw button{aspect-ratio:1;border:0;padding:0;border-radius:50%;background:var(--c);box-shadow:inset 0 0 0 2px var(--k);border:2px solid transparent}
.kcp .sw button[aria-pressed="true"]{border-color:var(--i)}
.kcp .wn{margin:10px 0 0;padding:7px 10px;border-radius:8px;background:var(--h);font-size:12px}.kcp .wn[hidden]{display:none}
.kcp .ft{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-top:12px;font-size:11.5px;color:var(--m)}
.kcp .rs{border:1px solid var(--l);background:none;border-radius:8px;padding:7px 12px;color:var(--i);flex:none}
@media (max-width:620px){.kcp{left:0;right:0;top:auto;bottom:0;width:auto;max-width:none;max-height:58dvh;border-radius:16px 16px 0 0;border-width:1px 0 0;padding-bottom:calc(14px + env(safe-area-inset-bottom,0px));box-shadow:0 -8px 32px rgba(0,0,0,.28)}}`;
const cndl=(u,d)=>`<svg viewBox="0 0 34 34" aria-hidden="true"><path d="M10 5v24" stroke="${u}" stroke-width="2"/><rect x="5" y="10" width="10" height="14" rx="1.5" fill="${u}"/><path d="M24 4v25" stroke="${d}" stroke-width="2"/><rect x="19" y="8" width="10" height="15" rx="1.5" fill="${d}"/></svg>`;
let P=null,B=null;
function dist(a,b){const x=rgb(a),y=rgb(b),m=(x[0]+y[0])/2;return Math.sqrt((2+m/256)*(x[0]-y[0])**2+4*(x[1]-y[1])**2+(2+(255-m)/256)*(x[2]-y[2])**2);}
function ui(){if(!P)return;
  P.querySelectorAll('.pr').forEach(b=>b.setAttribute('aria-pressed',b.dataset.k===S.p));
  for(const w of['u','d']){P.querySelector('#kc-'+w).value=S[w];P.querySelectorAll(`[data-w="${w}"]`).forEach(b=>b.setAttribute('aria-pressed',b.dataset.c===S[w].toLowerCase()));}
  P.querySelector('.wn').hidden=dist(S.u,S.d)>150;}
function open(v){P.hidden=!v;B.setAttribute('aria-expanded',v);if(v)ui();}
function build(){
  const s=D.createElement('style');s.textContent=css;D.head.appendChild(s);
  B=D.createElement('button');B.type='button';B.className='kcb';B.title='色の設定';B.setAttribute('aria-label','色の設定');B.setAttribute('aria-expanded','false');
  B.innerHTML='<svg viewBox="0 0 22 22" aria-hidden="true"><path class="a" d="M11 2a9 9 0 0 0 0 18z"/><path class="b" d="M11 2a9 9 0 0 1 0 18z"/></svg>';
  P=D.createElement('div');P.className='kcp';P.hidden=true;P.setAttribute('role','dialog');P.setAttribute('aria-label','色の設定');
  const row=(w,t)=>`<h4><span>${t}</span><label>自由に選ぶ<input type="color" id="kc-${w}"></label></h4><div class="sw">${SW.map(([c,n])=>`<button type="button" data-w="${w}" data-c="${c}" style="--c:${c}" title="${n}" aria-label="${t}を${n}にする"></button>`).join('')}</div>`;
  P.innerHTML=`<div class="kch"><b>色の設定</b><button type="button" class="x" aria-label="閉じる">×</button></div>
<div class="ps">${PRE.map(p=>`<button type="button" class="pr" data-k="${p.k}">${cndl(p.u,p.d)}<div><b>${p.n}</b><span>${p.s}</span></div></button>`).join('')}</div>
${row('u','上げ・良いの色')}${row('d','下げ・悪いの色')}
<p class="wn" hidden>上げと下げの色が近く、見分けにくい組み合わせです。</p>
<div class="ft"><span>この端末のブラウザだけに保存します。</span><button type="button" class="rs">元に戻す</button></div>`;
  D.body.appendChild(P);
  const th=D.getElementById('theme')||D.getElementById('kbTheme')||D.getElementById('thmb'),mf=D.querySelector('.top>.in');   // 明暗ボタンの名前はページで違う。マネーフローには無いので見出しの帯の右端に
  if(th)th.before(B);else if(mf){mf.appendChild(B);B.style.marginLeft='auto';}else{B.style.cssText='position:fixed;right:10px;top:10px;z-index:60';D.body.appendChild(B);}
  if(th&&th.classList.contains('kb-corner')){   // 分析ダッシュボード：明暗ボタンの左。スマホは見出しと重ならないよう下の行の右端
    const hd=D.querySelector('header'),put=()=>{const c=getComputedStyle(th);if(c.position!=='absolute'&&c.position!=='fixed')return;   // ホームは見出しの並びの中に置く
      const r=parseFloat(c.right)||0,wb=innerWidth<=620&&hd&&[...hd.querySelectorAll('button,a')].find(e=>/監視/.test(e.textContent)&&e.offsetWidth),sp=!!wb;   // スマホは「監視銘柄に追加」と同じ行の右端（ヒートマップなど無いページは明暗ボタンの左）
      B.style.position=c.position;B.style.zIndex=c.zIndex;B.style.height='28px';
      B.style.top=(wb?wb.getBoundingClientRect().top+scrollY+(wb.offsetHeight-28)/2:(parseFloat(c.top)||0)+(th.offsetHeight-28)/2)+'px';B.style.right=r+(sp?0:th.offsetWidth+6)+'px';
      if(!hd)return;hd.style.boxSizing='border-box';let need=0;
      if(!sp){hd.style.paddingRight='';need=Math.max(0,hd.getBoundingClientRect().right-B.getBoundingClientRect().left+8);if(parseFloat(getComputedStyle(hd).paddingRight)>=need)need=0;}
      hd.style.paddingRight=need?need+'px':'';};
    put();addEventListener('resize',put);addEventListener('load',()=>{put();setTimeout(put,400);setTimeout(put,1500);});   // 共通メニュー（nav.js）が後から入る分
    if(window.ResizeObserver&&hd){let w=0;new ResizeObserver(()=>{const x=hd.offsetWidth;if(x!==w){w=x;put();}}).observe(hd);}}
  B.onclick=()=>open(P.hidden);P.querySelector('.x').onclick=()=>{open(false);B.focus();};
  P.addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;
    if(b.dataset.k){const p=PRE.find(p=>p.k===b.dataset.k);set({p:p.k,u:p.u,d:p.d});}
    else if(b.dataset.c)set({...S,p:'my',[b.dataset.w]:b.dataset.c});
    else if(b.classList.contains('rs'))set(DEF);});
  for(const w of['u','d'])P.querySelector('#kc-'+w).addEventListener('input',e=>set({...S,p:'my',[w]:e.target.value}));
  D.addEventListener('keydown',e=>{if(e.key==='Escape'&&!P.hidden){open(false);B.focus();}});
  D.addEventListener('pointerdown',e=>{if(!P.hidden&&innerWidth>620&&!P.contains(e.target)&&!B.contains(e.target))open(false);});
}
const API=window.KBCOLOR={get:()=>({...S}),set,word,onchange:null};
const boot=()=>{build();words();try{if(sessionStorage.getItem('kb-color-open')){sessionStorage.removeItem('kb-color-open');open(true);}}catch(e){}};
D.readyState==='loading'?D.addEventListener('DOMContentLoaded',boot):boot();
})();
