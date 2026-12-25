/* 全ページ共通のメニュー・銘柄検索・「戻る」・前後の銘柄・目次（東証版・米国版で同じファイル。add_nav.py が公開前に各ページへ入れる）
   ・1279px以下：画面の下に固定、1280px以上：画面の左に固定
   ・銘柄の並び（前へ・次へ）は、直前に開いていた一覧の並び。sessionStorage kbOrd_jp／kbOrd_us
   ・最近見た銘柄：localStorage kbRecent_jp／kbRecent_us */
(function(){
if(window.KBNAV)return;window.KBNAV=1;
const D=document,R=D.documentElement;
try{if(window.top!==window.self&&!window.KBNAV_FRAME)return;}catch(e){return;}
const ME=D.currentScript&&D.currentScript.src||'',BASE=ME.replace(/[^/]*$/,''),US=/\/us-charts\/|米国株分析/.test(decodeURIComponent(BASE));
const S=US?'us':'jp',path=decodeURIComponent(location.pathname),rel=decodeURIComponent(location.href.split(/[?#]/)[0]).slice(decodeURIComponent(BASE).length)||'index.html';
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const get=(s,k)=>{try{return JSON.parse(s.getItem(k))}catch(e){return null}},put=(s,k,v)=>{try{v==null?s.removeItem(k):s.setItem(k,JSON.stringify(v))}catch(e){}};
/* ---- ページの一覧（トップページの「市場全体」「マクロ・為替」と同じ並び） ---- */
const P=[['indices','主要指数'],['heatmap','ヒートマップ'],['sentiment','センチメント'],['jukyu','需給'],['adr','ADR','us'],['sector','セクターローテーション','jp'],['ai_yosou','AI予想'],['valuation','理論株価'],['kessan','決算カレンダー'],['usdjpy','ドル円動向','jp'],['moneyflow','マネーフロー','jp']];
const has=(p,s)=>!p[2]||p[2]===s,PG=P.filter(p=>has(p,S)),page=rel.replace(/\.html$/,'');
/* ---- 銘柄のページか ---- */
const stockOf=r=>{let m=/^(one|gyoseki|jukyu)\/([^/]+)\.html$/.exec(r);if(m&&m[2]!=='index')return{k:m[1],c:m[2]};m=/^([^/]+)\.html$/.exec(r);return m&&/^([0-9][0-9A-Z]{3}|[A-Z][A-Z0-9.\-]*)$/.test(m[1])?{k:'',c:m[1]}:null;};
const me=stockOf(rel),url=(k,c)=>BASE+(k?k+'/':'')+encodeURIComponent(c)+'.html';
const relOf=h=>{try{const u=decodeURIComponent(new URL(h,location.href).href.split(/[?#]/)[0]),b=decodeURIComponent(BASE);return u.startsWith(b)?u.slice(b.length):null}catch(e){return null}};
const isChart=!!D.querySelector('#app>#top');
const I=(d,w)=>`<svg viewBox="0 0 24 24" aria-hidden="true"${w?` width="${w}" height="${w}"`:''}>${d}</svg>`;
const IC={home:'<path d="M4 11l8-7 8 7v9h-5.5v-6h-5v6H4z"/>',list:'<path d="M4 6h16M4 12h16M4 18h16"/><path d="M9 3.5v17"/>',find:'<circle cx="10.5" cy="10.5" r="6"/><path d="M15 15l5.5 5.5"/>',star:'<path d="M12 3.8l2.5 5.2 5.7.8-4.1 4 1 5.700-5.100-2.700-5.100 2.700 1-5.700-4.100-4 5.700-.8z"/>',menu:'<rect x="4" y="4" width="6.500" height="6.500" rx="1.500"/><rect x="13.500" y="4" width="6.500" height="6.500" rx="1.500"/><rect x="4" y="13.500" width="6.500" height="6.500" rx="1.500"/><rect x="13.500" y="13.500" width="6.500" height="6.500" rx="1.500"/>',back:'<path d="M14.500 5l-7 7 7 7"/>',up:'<path d="M6 14.500l6-6 6 6"/>',dn:'<path d="M6 9.500l6 6 6-6"/>',x:'<path d="M6 6l12 12M18 6L6 18"/>'};
const st=D.createElement('style');st.textContent=`
:root{--kn-bg:#fff;--kn-fg:#0b0b0b;--kn-mut:#66645e;--kn-line:#dcdbd4;--kn-hov:#f0efea;--kn-acc:#2a78d6;--kn-h:54px;--kn-s:0px;--kn-b:env(safe-area-inset-bottom,0px)}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--kn-bg:#161615;--kn-fg:#fff;--kn-mut:#a3a199;--kn-line:#32322f;--kn-hov:#262624;--kn-acc:#5a9fee}}
:root[data-theme="dark"]{--kn-bg:#161615;--kn-fg:#fff;--kn-mut:#a3a199;--kn-line:#32322f;--kn-hov:#262624;--kn-acc:#5a9fee}
.kn,.kn *{box-sizing:border-box}.kn{font:12px/1.35 system-ui,-apple-system,"Hiragino Sans","Noto Sans CJK JP",sans-serif;color:var(--kn-fg);letter-spacing:0;-webkit-tap-highlight-color:transparent}
.kn[hidden],.kn [hidden]{display:none!important}
.kn svg{width:22px;height:22px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round;flex:none}
.kn a,.kn button{all:unset;box-sizing:border-box;cursor:pointer;color:inherit}.kn :is(a,button,input):focus-visible{outline:2px solid var(--kn-acc);outline-offset:-2px}
#knb{position:fixed;z-index:55;left:0;right:0;bottom:0;height:calc(var(--kn-h) + var(--kn-b));padding:0 4px var(--kn-b);background:var(--kn-bg);border-top:1px solid var(--kn-line);display:grid;grid-template-columns:repeat(5,1fr)}
#knb>:is(a,button){display:flex;flex-direction:column;align-items:center;justify-content:center;gap:2px;font-size:11px;color:var(--kn-mut);border-radius:10px;min-width:0}
#knb>[aria-current]{color:var(--kn-acc);font-weight:700}#knb .kp{display:none}
#kns{position:fixed;z-index:54;left:0;right:0;bottom:calc(var(--kn-h) + var(--kn-b));height:38px;background:var(--kn-bg);border-top:1px solid var(--kn-line);display:grid;grid-template-columns:minmax(0,1fr) auto minmax(0,1fr);align-items:center}
#kns>:is(a,span){height:38px;display:flex;align-items:center;gap:4px;padding:0 10px;min-width:0}#kns a span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}#kns a:last-child{justify-content:flex-end}#kns>span{color:var(--kn-mut);font-size:11px;white-space:nowrap;border:solid var(--kn-line);border-width:0 1px}#kns svg{width:17px;height:17px}
#kns [aria-disabled]{opacity:.35;pointer-events:none}
html.kn-on.kn-seq{--kn-s:38px}
@media (max-width:1279px){html.kn-on:not(.kn-app) body{padding-bottom:calc(var(--kn-h) + var(--kn-s) + 18px + var(--kn-b))!important}
html.kn-app #app{height:calc(100vh - var(--kn-h) - var(--kn-s) - var(--kn-b));height:calc(100dvh - var(--kn-h) - var(--kn-s) - var(--kn-b))}
html.kn-app.m #side,html.kn-app.m #inp{bottom:calc(var(--kn-h) + var(--kn-s) + var(--kn-b));padding-bottom:8px}html.kn-app.m #bot{padding-bottom:0}
html.kn-on body.pn{padding-bottom:230px!important}}
@media (min-width:1280px){html.kn-on:not(.kn-app) body{padding-left:64px!important}html.kn-app #app{margin-left:64px}
#knb{right:auto;top:0;width:64px;height:auto;padding:10px 4px;border:0;border-right:1px solid var(--kn-line);display:flex;flex-direction:column;gap:4px}
#knb>:is(a,button){height:54px;width:100%}#knb>:is(a,button):hover{background:var(--kn-hov);color:var(--kn-fg)}#knb .kp{display:flex}#knb .kp[aria-disabled]{opacity:.3;pointer-events:none}#knb .kg{flex:1}#kns{display:none!important}
#knb .kq{color:var(--kn-mut);font-size:10.5px;text-align:center;line-height:1.3}}
@media (max-width:1279px){#knb .kg,#knb .kq{display:none}}
#knm{position:fixed;inset:0;z-index:300;background:rgba(0,0,0,.45);display:flex;align-items:flex-end;justify-content:center}
#knm>div{background:var(--kn-bg);width:100%;max-width:620px;border-radius:18px 18px 0 0;display:flex;flex-direction:column;max-height:88vh;max-height:88dvh;padding-bottom:var(--kn-b);box-shadow:0 -8px 40px rgba(0,0,0,.3)}
#knm.top{align-items:flex-start}#knm.top>div{border-radius:0 0 18px 18px;padding:env(safe-area-inset-top,0px) 0 0}
@media (min-width:761px){#knm,#knm.top{align-items:flex-start;padding:9vh 20px 20px}#knm>div,#knm.top>div{border-radius:16px;max-height:80vh;padding:0}}
.knh{display:flex;align-items:center;gap:8px;padding:12px 12px 10px 16px;border-bottom:1px solid var(--kn-line)}.knh b{font-size:16px;flex:1}.knh .c{width:42px;height:42px;display:flex;align-items:center;justify-content:center;border-radius:10px;color:var(--kn-mut)}.knh .c:hover{background:var(--kn-hov)}
.knh input{flex:1;min-width:0;font:16px system-ui,-apple-system,"Hiragino Sans",sans-serif;height:42px;border:0;background:none;color:var(--kn-fg);outline:none!important;padding:0}.knh input::-webkit-search-cancel-button{display:none}.knh input::placeholder{color:var(--kn-mut)}
.knl{overflow:auto;padding:6px 8px 12px;overscroll-behavior:contain}.knl h3{font-size:12px;font-weight:600;color:var(--kn-mut);margin:10px 8px 4px}
.knl .r{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;border-radius:10px}.knl .r.on,.knl .r:hover{background:var(--kn-hov)}
.knl .r>a:first-child{padding:9px 8px;min-width:0;font-size:14.5px;display:block}.knl .r>a:first-child b{display:inline-block;min-width:52px;margin-right:8px;font-variant-numeric:tabular-nums}.knl .r span{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.knl .r small{color:var(--kn-mut);font-size:11.5px}
.knl .r .t{font-size:12.5px;padding:8px 12px;margin-right:6px;border:1px solid var(--kn-line);border-radius:8px;background:var(--kn-bg)}
.knl .n{color:var(--kn-mut);padding:14px 8px;font-size:13.5px;margin:0}
.kng{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px;padding:2px 6px}.kng a{min-height:46px;display:flex;align-items:center;padding:6px 10px;font-size:13.5px;border:1px solid var(--kn-line);border-radius:10px}.kng a:hover{border-color:var(--kn-acc)}.kng [aria-current]{border-color:var(--kn-acc);color:var(--kn-acc);font-weight:700}
@media (min-width:761px){.kng{grid-template-columns:repeat(3,minmax(0,1fr))}}
.knw{display:grid;grid-template-columns:1fr 1fr;gap:4px;margin:8px 6px 4px;padding:4px;border-radius:12px;background:var(--kn-hov)}.kn .knw>*{display:block;text-align:center;padding:10px;border-radius:9px;font-size:14px}.kn .knw>[aria-current]{background:var(--kn-bg);font-weight:700;box-shadow:0 1px 3px rgba(0,0,0,.16)}
#knt{position:sticky;top:0;z-index:50;background:var(--kn-bg);border:1px solid var(--kn-line);border-radius:12px;margin:0 0 10px;display:flex;gap:2px;overflow-x:auto;scrollbar-width:none;padding:5px 6px}#knt::-webkit-scrollbar{display:none}
#knt button{flex:none;padding:8px 12px;border-radius:8px;font-size:13px;color:var(--kn-mut)}#knt button:hover{color:var(--kn-fg);background:var(--kn-hov)}#knt [aria-current]{background:var(--kn-fg);color:var(--kn-bg);font-weight:700}
html.kn-one #sigcard,html.kn-one .card{scroll-margin-top:58px}html.kn-one header .tbtn[data-kn]{display:none!important}
#knk{display:inline-flex!important;align-items:center;justify-content:center;width:34px;height:36px;margin-left:-10px!important;vertical-align:middle;align-self:center}
html.kn-on #nav.nav{display:none}html.kn-on #nav+*{margin-left:auto}
@media print{.kn{display:none!important}}`;
D.head.appendChild(st);R.classList.add('kn-on');if(isChart)R.classList.add('kn-app');if(me&&me.k==='one')R.classList.add('kn-one');

/* ---- 戻る：‹ は「1つ前に見ていた画面」へ。直接開いたときだけ、決まった行き先（トップなど）へ ---- */
let backing=0;
function goBack(fallback){let same=false;try{const u=new URL(D.referrer);same=u.origin===location.origin&&/\/(kabu-charts|us-charts)\//.test(u.pathname);}catch(e){}
 if((same||window.KBNAV_FRAME&&page!=='index')&&history.length>1){backing=8;history.back();}else location.href=fallback;}
/* ページ内の目次を押した分の履歴は飛ばす */
addEventListener('popstate',()=>{if(!backing)return;const id=decodeURIComponent(location.hash.slice(1));backing--;if(!id||D.getElementById(id))setTimeout(()=>history.back(),0);else backing=0;});
D.addEventListener('click',e=>{const a=e.target.closest&&e.target.closest('a[href]');if(!a||e.defaultPrevented||e.button||e.metaKey||e.ctrlKey||e.shiftKey||a.closest('.kn')&&a.id!=='knk')return;
 if(a.id==='knk'||a.id==='home'||a.id==='mfback'||/^‹/.test(a.textContent.trim())&&relOf(a.href)!=null){e.preventDefault();goBack(a.href);}},true);
if(me&&me.k==='one'){const h=D.getElementById('h-name');if(h){const a=D.createElement('a');a.id='knk';a.className='kn';a.href=BASE+'list.html';a.setAttribute('aria-label','前の画面へ戻る');a.title='前の画面へ戻る';a.innerHTML=I(IC.back);h.parentNode.insertBefore(a,h);a.style.cssText='all:unset;cursor:pointer';}
 D.querySelectorAll('header .tbtn[href]').forEach(a=>{const r=relOf(a.href);if(r==='index.html')a.dataset.kn=1;else if(r==='one/index.html'||r==='list.html'){a.id='kn-ch';a.href=url('',me.c);a.textContent='チャート';a.style.display='inline-flex';a.style.alignItems='center';const z=a.cloneNode();z.id='kn-zen';z.href=BASE+'list.html#zen='+encodeURIComponent(me.c);z.textContent='全指標';a.after(' ',z);}});}
D.querySelectorAll('#home,.home,#mfback,h1>a').forEach(a=>{if(a.id==='home'||/^‹/.test(a.textContent.trim())){a.title='前の画面へ戻る';a.setAttribute('aria-label','前の画面へ戻る');if(a.textContent.trim()==='‹ トップ')a.textContent='‹ 戻る';}});

/* ---- 前へ・次へ：どの一覧から来たかを覚える ---- */
const OK='kbOrd_'+S;let picked=null;
function saveOrd(list,c,label){const i=list.findIndex(x=>x[0]===c);if(i<0||list.length<2){put(sessionStorage,OK,null);return;}const a=Math.max(0,i-200);put(sessionStorage,OK,{src:rel,label,off:a,n:list.length,it:list.slice(a,i+201)});}
const ttl=()=>(D.querySelector('h1')||{textContent:''}).textContent.replace(/^[‹\s]+/,'').trim().slice(0,14);
if(!me){D.addEventListener('click',e=>{const a=e.target.closest&&e.target.closest('a[href]');if(!a||a.closest('.kn'))return;const r=relOf(a.href),s=r&&stockOf(r);if(!s)return;picked=s.c;if(window.KBORDER)return;
  const seen={},L=[];const box=a.closest('table,ol,ul,.list,.mv,section,.card')||a.parentElement;box.querySelectorAll('a[href]').forEach(x=>{const q=relOf(x.href),t=q&&stockOf(q);if(!t||seen[t.c])return;seen[t.c]=1;L.push([t.c,x.textContent.replace(/\s+/g,' ').replace(t.c,'').replace(/[+\-−▲▼]?[\d.,]+%.*$/,'').trim().slice(0,24)]);});saveOrd(L,s.c,ttl());},true);
 addEventListener('pagehide',()=>{if(window.KBORDER){const o=window.KBORDER();saveOrd(o.it,picked||o.c,o.label||'銘柄一覧');}});}
let ORD=null;
if(me){const o=get(sessionStorage,OK);let from=null;try{from=D.referrer?relOf(D.referrer):null}catch(e){}
 const i=o?o.it.findIndex(x=>x[0]===me.c):-1;if(o&&i>=0&&(window.KBNAV_FRAME||from==null&&performance.getEntriesByType('navigation')[0]?.type!=='navigate'||from!=null&&(from===o.src||from===''&&o.src==='index.html'||stockOf(from))))ORD={o,i};}
/* 前後へ移るときは履歴を増やさない（‹ で元の一覧へ戻れるように） */
const step=d=>{const x=ORD&&ORD.o.it[ORD.i+d];if(x)location.replace(url(me.k,x[0]));};

/* ---- 最近見た銘柄 ---- */
const RK='kbRecent_'+S;
if(me){const n=(D.getElementById('h-name')||{}).textContent||D.title.replace(/｜.*$/,'').replace(/（.*$/,'').replace(me.c,'').replace(/(チャート|\|).*$/,'').trim();put(localStorage,RK,[[me.c,n.trim()],...(get(localStorage,RK)||[]).filter(x=>x[0]!==me.c)].slice(0,12));}

/* ---- 下（左）の固定メニュー ---- */
const bar=D.createElement('nav');bar.id='knb';bar.className='kn';bar.setAttribute('aria-label','サイトのメニュー');
const cur=page==='index'?'home':page==='list'?'list':PG.some(p=>p[0]===page)||/^(idx|moneyflow_)/.test(page)?'menu':'';
const c=k=>cur===k?' aria-current="page"':'';
bar.innerHTML=`<a href="${BASE}index.html"${c('home')}>${I(IC.home)}ホーム</a><a href="${BASE}list.html#all=1" data-k="list"${c('list')}>${I(IC.list)}銘柄一覧</a><button type="button" data-k="find" title="銘柄を探す（/ キー）">${I(IC.find)}検索</button><a href="${BASE}list.html#list=1" data-k="star">${I(IC.star)}監視</a><button type="button" data-k="menu"${c('menu')}>${I(IC.menu)}ページ</button>`
 +(ORD?`<i class="kg"></i><button type="button" class="kp" data-s="-1" title="前の銘柄（[ キー）">${I(IC.up)}前</button><span class="kq">${(ORD.o.off+ORD.i+1).toLocaleString()}<br>/ ${ORD.o.n.toLocaleString()}</span><button type="button" class="kp" data-s="1" title="次の銘柄（] キー）">${I(IC.dn)}次</button>`:'');
D.body.appendChild(bar);
if(ORD){R.classList.add('kn-seq');const s=D.createElement('nav'),p=ORD.o.it[ORD.i-1],n=ORD.o.it[ORD.i+1];s.id='kns';s.className='kn';s.setAttribute('aria-label','前後の銘柄');
 s.innerHTML=`<a role="button" tabindex="0" data-s="-1"${p?'':' aria-disabled="true"'}>${I(IC.back)}<span>${p?esc(p[1]||p[0]):'先頭'}</span></a><span>${(ORD.o.off+ORD.i+1).toLocaleString()} / ${ORD.o.n.toLocaleString()}</span><a role="button" tabindex="0" data-s="1"${n?'':' aria-disabled="true"'}><span>${n?esc(n[1]||n[0]):'最後'}</span>${I('<path d="M9.500 5l7 7-7 7"/>')}</a>`;
 D.body.appendChild(s);s.onclick=e=>{const b=e.target.closest('[data-s]');if(b)step(+b.dataset.s);};
 bar.querySelectorAll('.kp').forEach(b=>{if(!ORD.o.it[ORD.i+ +b.dataset.s])b.setAttribute('aria-disabled','true');});}
bar.onclick=e=>{const b=e.target.closest('[data-k],[data-s]');if(!b)return;if(b.dataset.s)return step(+b.dataset.s);const k=b.dataset.k;
 if(k==='find')find();else if(k==='menu')menu();
 else if(page==='list'&&(k==='star'||k==='list')){e.preventDefault();if(window.KBLIST)window.KBLIST(k==='star'?'list':'all');else{location.hash=k==='star'?'list=1':'all=1';location.reload();}}};

/* ---- 開く画面（検索・ページ） ---- */
let box=null,last=null;
function shut(){if(!box)return;box.remove();box=null;R.style.overflow='';last&&last.focus&&last.focus({preventScroll:true});}
function open(html,top){shut();last=D.activeElement;box=D.createElement('div');box.id='knm';box.className='kn'+(top?' top':'');box.innerHTML=`<div role="dialog" aria-modal="true" aria-label="${top?'銘柄を探す':'ページ'}">${html}</div>`;D.body.appendChild(box);R.style.overflow='hidden';box.onclick=e=>{if(e.target===box||e.target.closest('.c'))shut();};}
const X=`<button type="button" class="c" aria-label="閉じる">${I(IC.x)}</button>`;
function menu(){const o=US?'jp':'us',ob=BASE+(US?'../kabu-charts/':'../us-charts/'),pp=P.find(p=>p[0]===page),to=pp&&has(pp,o)?page:page==='list'?'list':'index',A=(p,b)=>`<a href="${b||BASE}${p[0]}.html"${p[0]===page?' aria-current="page"':''}>${p[1]}</a>`,W=n=>n===S?`<span aria-current="true">${n==='jp'?'東証':'米国株'}</span>`:`<a href="${ob}${to}.html">${n==='jp'?'東証':'米国株'}</a>`;
 const mac=['usdjpy','moneyflow'];
 open(`<div class="knh"><b>ページ</b>${X}</div><div class="knl"><div class="knw">${W('jp')}${W('us')}</div><h3>市場全体</h3><div class="kng">${PG.filter(p=>!mac.includes(p[0])).map(p=>A(p)).join('')}</div>${US?'':`<h3>マクロ・為替</h3><div class="kng">${PG.filter(p=>mac.includes(p[0])).map(p=>A(p)).join('')}</div>`}</div>`);box.querySelector('.knl a').focus({preventScroll:true});}
const nz=s=>String(s).normalize('NFKC').toLowerCase().replace(/[ァ-ヶ]/g,c=>String.fromCharCode(c.charCodeAt(0)-96)).replace(/[\s・.,'’&＆]/g,'');
let SY=null,wait=null;
function load(){return wait||(wait=new Promise((ok,ng)=>{const s=D.createElement('script');s.src=BASE+'nav_syms.js'+(window.KBNAV_V?'?v='+KBNAV_V:'');s.onload=()=>{SY=(window.KBSYMS||[]).map(x=>[x[0],x[1],x[2],nz(x[0]),nz(x[1])]);ok();};s.onerror=()=>{wait=null;ng();};D.head.appendChild(s);}));}
function find(){const kind=me?me.k:'one',alt=kind==='one'?'':'one',an=alt==='one'?'分析':'チャート';
 open(`<div class="knh">${I(IC.find)}<input id="knq" type="search" autocomplete="off" autocapitalize="off" spellcheck="false" enterkeyhint="go" placeholder="${US?'ティッカー・銘柄名（例: AAPL）':'コード・銘柄名（例: 7203、トヨタ）'}" aria-label="銘柄を探す">${X}</div><div class="knl" aria-live="polite"></div>`,1);
 const q=box.querySelector('input'),L=box.querySelector('.knl');let sel=0;
 const row=(x,i)=>`<div class="r${i===sel?' on':''}"><a href="${url(kind,x[0])}"><span><b>${esc(x[0])}</b>${esc(x[1])}</span>${x[2]?`<small>${esc(x[2])}</small>`:''}</a><a class="t" href="${url(alt,x[0])}">${an}</a></div>`;
 function draw(){const v=nz(q.value);if(!v){const r=get(localStorage,RK)||[];sel=-1;L.innerHTML=r.length?'<h3>最近見た銘柄</h3>'+r.map(row).join(''):'<p class="n">コードか銘柄名を入れてください。ひらがなでも探せます。</p>';return;}
  if(!SY){L.innerHTML='<p class="n">読み込んでいます…</p>';load().then(draw,()=>L.innerHTML='<p class="n">銘柄の一覧を読み込めませんでした。通信を確認して、もう一度お試しください。</p>');return;}
  sel=0;const g=[[],[],[],[]];for(const x of SY){const k=x[3]===v?0:x[3].startsWith(v)?1:x[4].startsWith(v)?2:x[4].includes(v)?3:-1;if(k>=0)g[k].push(x);}
  const r=g.flat().slice(0,30),pg=PG.filter(p=>nz(p[1]).includes(v)&&v.length>1);
  L.innerHTML=(pg.length?`<h3>ページ</h3><div class="kng">${pg.map(p=>`<a href="${BASE}${p[0]}.html">${p[1]}</a>`).join('')}</div>`:'')+(r.length?(pg.length?'<h3>銘柄</h3>':'')+r.map(row).join(''):pg.length?'':'<p class="n">見つかりません。別の書き方（コード・社名の一部）でお試しください。</p>');L.scrollTop=0;}
 q.oninput=draw;q.onkeydown=e=>{if(e.isComposing)return;const R=[...L.querySelectorAll('.r')];if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();if(!R.length)return;sel=Math.max(0,Math.min(R.length-1,sel+(e.key==='ArrowDown'?1:-1)));R.forEach((r,i)=>r.classList.toggle('on',i===sel));R[sel].scrollIntoView({block:'nearest'});}else if(e.key==='Enter'){const a=R[Math.max(0,sel)]?.querySelector('a')||L.querySelector('a');if(a&&(sel>=0||q.value))a.click();}};
 draw();q.focus();load().catch(()=>{});}
window.KBFIND=find;
D.addEventListener('keydown',e=>{if(box){if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();shut();}else if(!box.contains(e.target))e.stopImmediatePropagation();return;}
 if(e.metaKey||e.ctrlKey||e.altKey||e.isComposing||e.target.closest&&e.target.closest('input,select,textarea,[contenteditable]'))return;
 if(e.key==='/'){e.preventDefault();find();}else if(e.key==='['||e.key===']')step(e.key==='['?-1:1);},true);
addEventListener('pageshow',e=>{if(e.persisted)shut();});

/* ---- 分析ダッシュボードの目次 ---- */
if(me&&me.k==='one'){const N={sigcard:'シグナル',chartcard:'チャート',jkcard:'需給',fundcard:'業績',bscard:'財務・株主',ancard:'アナリスト',aicard:'AI予想',sncard:'センチメント',cocard:'同業・関連'},first=D.getElementById('sigcard');
 if(first){const t=D.createElement('nav');t.id='knt';t.className='kn';t.setAttribute('aria-label','このページの目次');first.parentNode.insertBefore(t,first);let key='',ids=[];
  const y=i=>D.getElementById(i).getBoundingClientRect().top;
  const build=()=>{ids=Object.keys(N).filter(i=>{const e=D.getElementById(i);return e&&e.offsetHeight>0;});if(innerWidth<=1100)ids.sort((a,b)=>y(a)-y(b));const k=ids.join();if(k!==key){key=k;t.innerHTML=ids.map(i=>`<button type="button" data-i="${i}">${N[i]}</button>`).join('');}mark();};
  const mark=()=>{let on='';if(innerWidth<=1100){on=ids[0];ids.forEach(i=>{if(y(i)<90)on=i;});if(innerHeight+scrollY>=R.scrollHeight-4)on=ids[ids.length-1];}t.querySelectorAll('button').forEach(b=>{const o=b.dataset.i===on;if(o!==b.hasAttribute('aria-current')){o?b.setAttribute('aria-current','true'):b.removeAttribute('aria-current');if(o)t.scrollTo({left:b.offsetLeft-t.clientWidth/2+b.offsetWidth/2,behavior:'smooth'});}});};
  t.onclick=e=>{const b=e.target.closest('button');if(b)D.getElementById(b.dataset.i).scrollIntoView({behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'auto':'smooth',block:'start'});};
  let q=0;addEventListener('scroll',()=>{if(!q)q=requestAnimationFrame(()=>{q=0;mark();});},{passive:true});build();[300,1200,3000].forEach(ms=>setTimeout(build,ms));addEventListener('resize',build);}}
})();
