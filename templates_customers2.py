# Customers screen, redesigned in the inventory "Focused Catalog" style (cycle-138). Served at
# /customers2 (opt-in) so the live /customers is untouched until Ofir flips over. Wired to:
#   GET /api/customers/list?q=&filter=&page=&per=  -> {items, counts, total, pages}
#   GET /api/customers/<username>                  -> full profile (shipments, items, recordings)
#   GET/POST /api/customers/<username>/notes        -> buyer notes + flag/tags
#   POST /api/customers/<username>/flag             -> set flag (admin/manager)
# Placeholders: __NAVBAR__ __NAVBAR_CSS__ __NAME__ __ISADMIN__
from templates import _FONT

CUSTOMERS2_HTML = r'''<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
''' + _FONT + r'''
<title>Customers</title>
__NAVBAR_CSS__
<style>
:root{--ink:#1f2430;--t2:#5b616e;--t3:#8a909c;--line:#e8e6e1;--line2:#f0eeea;--bg:#f6f5f2;--card:#fff;--pri:#2b2f3a;
--emer:#047857;--emer-bg:#ecfdf5;--amber:#b45309;--amber-bg:#fef7ec;--rose:#be123c;--rose-bg:#fdf2f4;--accent:#6d5efc;--accent-bg:#f0eefe;}
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:'DM Sans',ui-sans-serif,system-ui,sans-serif;background:var(--bg);color:var(--ink);font-size:14px;line-height:1.55}
.num{font-variant-numeric:tabular-nums}
.wrap{max-width:1140px;margin:0 auto;padding:22px 24px 70px}
.top{display:flex;align-items:center;gap:12px;margin-bottom:18px}
.top h1{font-size:23px;font-weight:800;letter-spacing:-.02em}.top h1 small{color:var(--t3);font-weight:600;font-size:13px;margin-left:8px}
.top .sp{flex:1}
.btn{border:1px solid var(--line);background:var(--card);border-radius:10px;padding:9px 14px;font-size:13.5px;font-weight:600;color:var(--ink);cursor:pointer;display:inline-flex;align-items:center;gap:7px;text-decoration:none}
.btn:hover{background:#fcfcfb}.btn.pri{background:var(--pri);color:#fff;border-color:var(--pri)}.btn.sm{padding:7px 11px;font-size:13px}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:20px}
.stat{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px 16px}
.stat .l{font-size:12px;color:var(--t2);font-weight:600}.stat .v{font-size:23px;font-weight:800;letter-spacing:-.02em;margin-top:3px}
.stat .v.vip{color:var(--accent)}.stat .v.flag{color:var(--amber)}
.searchbar{margin-bottom:12px}
.search{position:relative}.search input{width:100%;border:1px solid var(--line);border-radius:12px;padding:12px 14px 12px 40px;font-size:14px;background:var(--card);outline:none}
.search input:focus{border-color:var(--accent);box-shadow:0 0 0 4px var(--accent-bg)}.search .mg{position:absolute;left:14px;top:12px;color:var(--t3)}
.fbar{display:flex;gap:8px;align-items:center;margin-bottom:12px;flex-wrap:wrap}
.fchip{border:1px solid var(--line);background:var(--card);border-radius:999px;padding:7px 13px;font-size:12.5px;font-weight:600;color:var(--t2);cursor:pointer;white-space:nowrap}
.fchip.on{background:var(--ink);color:#fff;border-color:var(--ink)}.fchip .n{opacity:.55;margin-left:5px}
.list{background:var(--card);border:1px solid var(--line);border-radius:18px}
.lhead{display:flex;align-items:stretch;gap:16px;padding:12px 18px;border-bottom:1px solid var(--line);font-size:10.5px;font-weight:800;color:var(--t3);text-transform:uppercase;letter-spacing:.5px;position:sticky;top:0;z-index:5;background:var(--card);border-radius:18px 18px 0 0}
.lhead .grow{display:flex;align-items:center}
.lhead .dc{flex-direction:row;gap:4px}
.sortable{cursor:pointer;user-select:none}
.sortable:hover{color:var(--ink)}
.sortable.on{color:var(--ink)}
.sar{font-style:normal;font-size:9px}
.item{display:flex;align-items:stretch;gap:16px;padding:13px 18px;border-bottom:1px solid var(--line2);cursor:pointer}
.item:last-child{border-bottom:none}.item:hover{background:#fbfbfa}
.av{width:44px;height:44px;border-radius:50%;background:linear-gradient(135deg,#eceae4,#f4f2ee);display:flex;align-items:center;justify-content:center;font-size:15px;font-weight:800;color:var(--t2);flex:0 0 44px;align-self:center}
.grow{flex:0 1 380px;min-width:0;display:flex;flex-direction:column;justify-content:center}
.name{font-weight:700;font-size:14.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.sub{color:var(--t3);font-size:12.5px;margin-top:1px;font-family:ui-monospace,Menlo,monospace;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rowdata{display:flex;align-items:stretch;gap:16px;flex:0 0 auto}
.dc{flex:0 0 auto;text-align:center;display:flex;flex-direction:column;align-items:center;justify-content:center;border:none;border-left:1px solid var(--line2);padding-left:16px}
.dc.ship{width:96px}.dc.items{width:72px}.dc.rev{width:104px}.dc.last{width:112px}.dc.flagc{width:104px}
.dc .ml{display:none}
.dc .big{font-weight:700;font-variant-numeric:tabular-nums}.dc .mut{color:var(--t3);font-size:12.5px;font-variant-numeric:tabular-nums}
.tag{display:inline-flex;align-items:center;gap:6px;border-radius:999px;padding:5px 11px;font-size:12px;font-weight:700}
.tag.vip{background:var(--accent-bg);color:var(--accent)}.tag.watch{background:var(--amber-bg);color:var(--amber)}
.tag.blocked{background:var(--rose-bg);color:var(--rose)}.tag.na{background:#f1f0ec;color:var(--t2)}
.dot{width:7px;height:7px;border-radius:50%}
.hint{display:flex;align-items:center;gap:8px;margin-top:10px;color:var(--t3);font-size:12px}
.empty{padding:40px;text-align:center;color:var(--t3)}
.pager{display:flex;align-items:center;gap:12px;margin-top:14px;flex-wrap:wrap;color:var(--t2);font-size:13px;font-variant-numeric:tabular-nums}
.pager select{border:1px solid var(--line);border-radius:9px;padding:7px 9px;font:inherit;background:#fff;outline:none;cursor:pointer}
.pager .pbtn{border:1px solid var(--line);background:#fff;border-radius:9px;padding:7px 12px;font-weight:600;cursor:pointer;color:var(--ink)}
.pager .pbtn:hover:not(:disabled){background:#fcfcfb}.pager .pbtn:disabled{opacity:.4;cursor:default}
.pager .sp{flex:1}
/* profile panel */
.panelframe{position:fixed;inset:0;z-index:300;background:var(--bg);display:none;flex-direction:column}
.panelframe.on{display:flex}
.panelbar{display:flex;align-items:center;gap:12px;padding:12px 18px;border-bottom:1px solid var(--line);background:#fff;flex:0 0 auto}
.panelbar .pbtitle{font-weight:800;font-size:15px;letter-spacing:-.01em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.panelbar .pbtitle span{color:var(--t3);font-weight:600;font-family:ui-monospace,Menlo,monospace;font-size:12px}
.panelbar .sp{flex:1}.panelbar .closebtn{background:var(--ink);color:#fff;border-color:var(--ink)}
.panelscroll{flex:1;overflow:auto}
.panelbody{max-width:980px;margin:0 auto;padding:22px}
.prof{display:grid;grid-template-columns:300px 1fr;gap:22px;align-items:start}
.pcol-l{position:sticky;top:0;display:flex;flex-direction:column;gap:14px}
.idcard{background:#fff;border:1px solid var(--line);border-radius:16px;padding:18px;text-align:center}
.idcard .avb{width:88px;height:88px;border-radius:50%;margin:0 auto 12px;background:linear-gradient(135deg,#eceae4,#f4f2ee);display:flex;align-items:center;justify-content:center;font-size:32px;font-weight:800;color:var(--t2)}
.idcard .nm{font-size:18px;font-weight:800}.idcard .un{color:var(--t3);font-family:ui-monospace,Menlo,monospace;font-size:12.5px;margin-top:2px}
.idcard .tags{display:flex;gap:7px;flex-wrap:wrap;margin-top:12px;justify-content:center}
.flagsel{margin-top:14px;text-align:left}.flagsel label{font-size:11.5px;font-weight:700;color:var(--t2);display:block;margin-bottom:5px}
.flagsel select{width:100%;border:1px solid var(--line);border-radius:10px;padding:9px 11px;font:inherit;background:#fdfdfc;outline:none}
.pcol-r{display:flex;flex-direction:column;gap:16px}
.panel{background:#fff;border:1px solid var(--line);border-radius:18px;padding:20px 22px}
.panel h3{font-size:12.5px;font-weight:800;color:var(--t2);letter-spacing:.3px;margin-bottom:16px;display:flex;align-items:center;gap:8px}
.panel h3 .sp{flex:1}
.sgrid{display:grid;grid-template-columns:repeat(4,1fr);gap:14px}
.sbox{background:#fafaf8;border:1px solid var(--line);border-radius:14px;padding:14px 16px;text-align:center}
.sbox .l{font-size:11px;color:var(--t2);font-weight:700;text-transform:uppercase;letter-spacing:.4px}.sbox .v{font-size:22px;font-weight:800;margin-top:4px;font-variant-numeric:tabular-nums}
.ship{border:1px solid var(--line);border-radius:14px;padding:14px 16px;margin-bottom:12px}
.ship:last-child{margin-bottom:0}
.ship .sh{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:8px}
.ship .sh .d{font-weight:800}.ship .sh .m{color:var(--t3);font-size:12.5px;font-family:ui-monospace,Menlo,monospace}
.ship .sh .sp{flex:1}
.li{display:flex;align-items:center;gap:10px;padding:5px 0;font-size:13.5px;border-top:1px solid var(--line2)}
.li .q{font-weight:800;color:var(--t2);width:34px;font-variant-numeric:tabular-nums}.li .nm{flex:1}.li .rv{color:var(--emer);font-weight:700;font-variant-numeric:tabular-nums}
.li.cx{opacity:.5;text-decoration:line-through}
.rec{display:flex;align-items:center;gap:8px;font-size:13px;color:var(--t2);padding:5px 0}
.noteadd{display:flex;gap:8px;margin-bottom:12px}
.noteadd input{flex:1;border:1px solid var(--line);border-radius:10px;padding:10px 12px;font:inherit;outline:none;background:#fdfdfc}
.noteadd input:focus{border-color:var(--accent);box-shadow:0 0 0 4px var(--accent-bg)}
.noterow{border-top:1px solid var(--line2);padding:9px 0;font-size:13.5px}
.noterow .meta{color:var(--t3);font-size:11.5px;margin-top:2px}
.toast{position:fixed;bottom:22px;right:22px;background:var(--emer);color:#fff;padding:12px 18px;border-radius:11px;font-weight:700;z-index:400;display:none}.toast.err{background:var(--rose)}.toast.show{display:block}
@media(max-width:760px){
  .wrap{padding:16px 14px 50px}.top h1{flex:1 1 100%}
  .stats{grid-template-columns:1fr 1fr;gap:10px}.stat .v{font-size:20px}
  .fbar{flex-wrap:nowrap;overflow-x:auto;padding-bottom:4px}.fchip{flex:0 0 auto}
  .lhead{display:none}
  .item{flex-wrap:wrap;align-items:flex-start;gap:8px 12px;padding:14px}
  .grow{flex:1 1 calc(100% - 60px);order:2}.av{order:1}
  .rowdata{order:3;flex:1 1 100%;display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:4px}
  .dc{width:auto!important;text-align:left;align-items:flex-start;border-left:none;padding-left:0}
  .dc .ml{display:block;font-size:10px;font-weight:800;color:var(--t3);text-transform:uppercase;letter-spacing:.4px;margin-bottom:3px}
  .prof{grid-template-columns:1fr}.pcol-l{position:static}.sgrid{grid-template-columns:1fr 1fr}
}
</style></head><body>
__NAVBAR__
<div class="wrap">
  <div class="top"><h1>🧑 Customers <small id="subcount">__NAME__</small></h1><div class="sp"></div>
    <a class="btn" href="/customers" title="Open the classic customers screen">Classic view</a>
  </div>
  <div class="stats" id="stats"></div>
  <div class="searchbar"><div class="search"><span class="mg">⌕</span><input id="q" placeholder="Search by name, @username, order # or tracking…"></div></div>
  <div class="fbar" id="fbar"></div>
  <div class="list"><div class="lhead" id="lhead">
    <div style="flex:0 0 44px"></div><div class="grow sortable" data-sort="name">Customer<i class="sar"></i></div>
    <div class="rowdata">
      <div class="dc ship sortable" data-sort="shipments">Shipments<i class="sar"></i></div>
      <div class="dc items sortable" data-sort="items">Items<i class="sar"></i></div>
      <div class="dc rev sortable" data-sort="revenue">Revenue<i class="sar"></i></div>
      <div class="dc last sortable" data-sort="last_show">Last show<i class="sar"></i></div>
      <div class="dc flagc sortable" data-sort="flag">Flag<i class="sar"></i></div>
    </div>
  </div><div id="rows"><div class="empty">Loading…</div></div></div>
  <div class="hint"><span>Click a customer to open the full profile · search accepts a name, @username, order # or tracking number.</span></div>
  <div class="pager" id="pager"></div>
</div>

<div class="panelframe" id="panel">
  <div class="panelbar">
    <button class="btn sm" id="pBack">‹ Customers</button>
    <div class="pbtitle" id="pTitle">—</div><div class="sp"></div>
    <button class="btn sm closebtn" id="pClose">Close</button>
  </div>
  <div class="panelscroll"><div class="panelbody" id="pBody"></div></div>
</div>
<div class="toast" id="toast"></div>
<script>
var ISADMIN=__ISADMIN__;
var FILTER='all',Q='',PAGE=1,PER=50,DATA=[],COUNTS={},qTmo,SORT='',DIR='desc';
var CHIPS=[['all','All'],['repeat','Repeat'],['vip','VIP'],['watch','Watch'],['blocked','Blocked']];
function $(id){return document.getElementById(id);}
function esc(s){var d=document.createElement('div');d.textContent=(s==null?'':String(s));return d.innerHTML;}
function money(n){n=parseFloat(n)||0;return n.toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2});}
function initials(nm,un){nm=(nm||un||'?').trim();var p=nm.split(/\s+/);return ((p[0]||'?')[0]+(p.length>1?p[p.length-1][0]:'')).toUpperCase();}
function toast(m,err){var t=$('toast');t.textContent=m;t.className='toast show'+(err?' err':'');clearTimeout(t._t);t._t=setTimeout(function(){t.className='toast';},2600);}
function fmtDate(s){if(!s)return '—';return String(s).slice(0,10);}

function load(){
  fetch('/api/customers/list?filter='+encodeURIComponent(FILTER)+'&q='+encodeURIComponent(Q)+'&page='+PAGE+'&per='+PER+'&sort='+encodeURIComponent(SORT)+'&dir='+DIR)
    .then(function(r){return r.json();}).then(function(d){
      if(!d||!d.ok){$('rows').innerHTML='<div class="empty">'+esc((d&&d.error)||'Failed to load')+'</div>';return;}
      DATA=d.items||[];COUNTS=d.counts||{};renderStats();renderChips();renderRows();renderPager(d);applySortUI();
    }).catch(function(){$('rows').innerHTML='<div class="empty">Network error</div>';});
}
function renderStats(){
  $('subcount').textContent=(COUNTS.all||0)+' buyers';
  $('stats').innerHTML=
    '<div class="stat"><div class="l">Customers</div><div class="v">'+(COUNTS.all||0)+'</div></div>'+
    '<div class="stat"><div class="l">Repeat buyers</div><div class="v">'+(COUNTS.repeat||0)+'</div></div>'+
    '<div class="stat"><div class="l">VIP</div><div class="v vip">'+(COUNTS.vip||0)+'</div></div>'+
    '<div class="stat"><div class="l">Flagged (watch/blocked)</div><div class="v flag">'+((COUNTS.watch||0)+(COUNTS.blocked||0))+'</div></div>';
}
function renderChips(){
  $('fbar').innerHTML=CHIPS.map(function(ch){var k=ch[0];var n=COUNTS[k];
    return '<div class="fchip'+(FILTER===k?' on':'')+'" data-f="'+k+'">'+ch[1]+(n!=null?'<span class="n">'+n+'</span>':'')+'</div>';}).join('');
}
function flagTag(f){if(f==='vip')return '<span class="tag vip">★ VIP</span>';
  if(f==='watch')return '<span class="tag watch">● Watch</span>';
  if(f==='blocked')return '<span class="tag blocked">⛔ Blocked</span>';return '<span class="tag na">—</span>';}
function rowHtml(p){
  return '<div class="item" data-u="'+esc(p.username)+'">'+
    '<div class="av">'+esc(initials(p.buyer_name,p.username))+'</div>'+
    '<div class="grow"><div class="name">'+esc(p.buyer_name||p.username)+'</div><div class="sub">@'+esc(p.username)+'</div></div>'+
    '<div class="rowdata">'+
      '<div class="dc ship"><span class="ml">Shipments</span><span class="big">'+(p.shipments||0)+'</span></div>'+
      '<div class="dc items"><span class="ml">Items</span><span class="mut">'+(p.total_items||0)+'</span></div>'+
      '<div class="dc rev"><span class="ml">Revenue</span><span class="big">$'+money(p.revenue)+'</span></div>'+
      '<div class="dc last"><span class="ml">Last show</span><span class="mut">'+fmtDate(p.last_show)+'</span></div>'+
      '<div class="dc flagc"><span class="ml">Flag</span>'+flagTag(p.flag)+'</div>'+
    '</div></div>';
}
function renderRows(){
  if(!DATA.length){$('rows').innerHTML='<div class="empty">No customers'+(Q?' for "'+esc(Q)+'"':'')+'.</div>';return;}
  $('rows').innerHTML=DATA.map(rowHtml).join('');
}
function renderPager(d){
  var p=$('pager');if((d.pages||1)<=1&&PER===50){p.innerHTML='<span>'+(d.total||0)+' customers</span><span class="sp"></span>'+perSel();bindPer();return;}
  p.innerHTML='<button class="pbtn" id="prev"'+(PAGE<=1?' disabled':'')+'>‹ Prev</button>'+
    '<span>Page '+d.page+' of '+d.pages+' · '+d.total+' customers</span>'+
    '<button class="pbtn" id="next"'+(PAGE>=d.pages?' disabled':'')+'>Next ›</button>'+
    '<span class="sp"></span>'+perSel();
  if($('prev'))$('prev').onclick=function(){if(PAGE>1){PAGE--;load();}};
  if($('next'))$('next').onclick=function(){PAGE++;load();};
  bindPer();
}
function perSel(){return '<label>Per page <select id="perSel">'+[25,50,100].map(function(n){return '<option value="'+n+'"'+(n===PER?' selected':'')+'>'+n+'</option>';}).join('')+'</select></label>';}
function bindPer(){if($('perSel'))$('perSel').onchange=function(){PER=parseInt(this.value,10)||50;PAGE=1;load();};}

$('q').addEventListener('input',function(){clearTimeout(qTmo);qTmo=setTimeout(function(){Q=$('q').value.trim();PAGE=1;load();},300);});
$('fbar').addEventListener('click',function(e){var ch=e.target.closest('.fchip');if(!ch)return;FILTER=ch.getAttribute('data-f');PAGE=1;load();});
function applySortUI(){
  var hs=document.querySelectorAll('#lhead .sortable');
  for(var i=0;i<hs.length;i++){var h=hs[i],k=h.getAttribute('data-sort'),ar=h.querySelector('.sar');
    if(k===SORT){h.classList.add('on');ar.textContent=(DIR==='asc'?' ▲':' ▼');}else{h.classList.remove('on');ar.textContent='';}}
}
$('lhead').addEventListener('click',function(e){
  var h=e.target.closest('.sortable');if(!h)return;var k=h.getAttribute('data-sort');
  if(SORT===k){DIR=(DIR==='asc'?'desc':'asc');}else{SORT=k;DIR=(k==='name'?'asc':'desc');}
  PAGE=1;load();
});
$('rows').addEventListener('click',function(e){var it=e.target.closest('.item');if(it)openProfile(it.getAttribute('data-u'));});
$('pBack').addEventListener('click',closeProfile);$('pClose').addEventListener('click',closeProfile);

// ---- profile panel ----
var CUR=null;
function openProfile(u){
  CUR=u;$('panel').classList.add('on');$('pTitle').innerHTML='Loading…';$('pBody').innerHTML='<div class="empty">Loading…</div>';
  Promise.all([
    fetch('/api/customers/'+encodeURIComponent(u)).then(function(r){return r.json();}),
    fetch('/api/customers/'+encodeURIComponent(u)+'/notes').then(function(r){return r.json();}).catch(function(){return {};})
  ]).then(function(res){renderProfile(res[0],res[1]||{});});
}
function closeProfile(){$('panel').classList.remove('on');CUR=null;}
function renderProfile(d,n){
  if(!d||!d.ok){$('pBody').innerHTML='<div class="empty">'+esc((d&&d.error)||'Not found')+'</div>';return;}
  $('pTitle').innerHTML=esc(d.buyer_name||d.username)+' <span>@'+esc(d.username)+'</span>';
  var flag=(n&&n.flag)||'';var tags=(n&&n.tags)||[];
  var rev=0;(d.shipments||[]).forEach(function(s){(s.items||[]).forEach(function(i){if(!i.cancelled)rev+=(i.revenue||0);});});
  var left='<div class="idcard">'+
      '<div class="avb">'+esc(initials(d.buyer_name,d.username))+'</div>'+
      '<div class="nm">'+esc(d.buyer_name||d.username)+'</div><div class="un">@'+esc(d.username)+'</div>'+
      '<div class="tags">'+flagTag(flag)+tags.map(function(t){return '<span class="tag na">'+esc(t)+'</span>';}).join('')+'</div>'+
      (ISADMIN?('<div class="flagsel"><label>Flag this customer</label><select id="flagSel">'+
        [['','— none —'],['vip','★ VIP'],['watch','● Watch'],['blocked','⛔ Blocked']].map(function(o){return '<option value="'+o[0]+'"'+(o[0]===flag?' selected':'')+'>'+o[1]+'</option>';}).join('')+
        '</select></div>'):'')+
    '</div>';
  var sb='<div class="panel"><h3>📊 Summary</h3><div class="sgrid">'+
      '<div class="sbox"><div class="l">Shipments</div><div class="v">'+(d.shipments_total||0)+'</div></div>'+
      '<div class="sbox"><div class="l">Items</div><div class="v">'+(d.items_total||0)+'</div></div>'+
      '<div class="sbox"><div class="l">Revenue</div><div class="v">$'+money(rev)+'</div></div>'+
      '<div class="sbox"><div class="l">Shows</div><div class="v">'+(d.shows_count||0)+'</div></div>'+
    '</div><div class="hint">First show '+fmtDate(d.first_show)+' · Last show '+fmtDate(d.last_show)+(d.addresses&&d.addresses.length?(' · '+esc(d.addresses[0])):'')+'</div></div>';
  var recByTrk={};(d.recordings||[]).forEach(function(r){recByTrk[r.tracking]=r;});
  var ships='<div class="panel"><h3>📦 Shipments <span class="sp"></span><span style="font-weight:600;color:var(--t3)">'+(d.shipments||[]).length+'</span></h3>'+
    ((d.shipments||[]).map(function(s){
      var items=(s.items||[]).map(function(i){return '<div class="li'+(i.cancelled?' cx':'')+'"><span class="q">×'+(i.quantity||1)+'</span><span class="nm">'+esc(i.product_name||i.sku||'item')+'</span>'+(i.revenue?'<span class="rv">$'+money(i.revenue)+'</span>':'')+'</div>';}).join('');
      var trk=s.tracking_code||s.shipment_id;var rec=recByTrk[s.shipment_id]||recByTrk[s.tracking_code];
      return '<div class="ship"><div class="sh"><span class="d">'+fmtDate(s.show_date)+'</span><span class="m">'+esc(trk||'')+'</span><span class="sp"></span>'+
        (rec?'<span class="tag vip">🎥 recorded</span>':'')+'</div>'+items+'</div>';
    }).join('')||'<div class="empty">No shipments.</div>')+'</div>';
  var notesHtml=(n&&n.notes||[]).map(function(x){return '<div class="noterow">'+esc(x.note)+'<div class="meta">'+esc(x.author||'')+' · '+fmtDate(x.created_at)+'</div></div>';}).join('')||'<div class="hint">No notes yet.</div>';
  var notes='<div class="panel"><h3>📝 Notes</h3><div class="noteadd"><input id="noteIn" placeholder="Add an internal note…"><button class="btn pri" id="noteAdd">Add</button></div><div id="noteList">'+notesHtml+'</div></div>';
  $('pBody').innerHTML='<div class="prof"><div class="pcol-l">'+left+'</div><div class="pcol-r">'+sb+ships+notes+'</div></div>';
  if(ISADMIN&&$('flagSel'))$('flagSel').onchange=function(){setFlag(d.username,this.value,tags);};
  if($('noteAdd'))$('noteAdd').onclick=function(){addNote(d.username);};
  if($('noteIn'))$('noteIn').addEventListener('keydown',function(e){if(e.key==='Enter'){e.preventDefault();addNote(d.username);}});
}
function setFlag(u,flag,tags){
  fetch('/api/customers/'+encodeURIComponent(u)+'/flag',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({flag:flag,tags:tags||[]})})
    .then(function(r){return r.json();}).then(function(d){if(d&&d.ok){toast('Flag updated');load();}else toast((d&&d.error)||'Could not set flag',true);});
}
function addNote(u){
  var inp=$('noteIn');var v=(inp.value||'').trim();if(!v)return;
  fetch('/api/customers/'+encodeURIComponent(u)+'/notes',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({note:v})})
    .then(function(r){return r.json();}).then(function(d){
      if(!d||!d.ok){toast((d&&d.error)||'Could not add note',true);return;}
      inp.value='';$('noteList').innerHTML=(d.notes||[]).map(function(x){return '<div class="noterow">'+esc(x.note)+'<div class="meta">'+esc(x.author||'')+' · '+fmtDate(x.created_at)+'</div></div>';}).join('');
      toast('Note added');
    });
}
load();
</script>
</body></html>'''
