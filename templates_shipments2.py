# Shipments screen, redesigned in the inventory "Focused Catalog" style (cycle-142). Served at
# /admin/shipments2 (opt-in) so the live /admin/shipments is untouched until Ofir flips over.
# Shares the table standard: centered data columns, full-height dividers, sticky header, and
# click-a-header-to-sort (server-side). Wired to:
#   GET /api/shipments/list?q=&filter=&sort=&dir=&page=&per=  -> {items, counts, pages}
#   GET /api/shipment/<shipment_id>                           -> full detail (shipment + items)
# Placeholders: __NAVBAR__ __NAVBAR_CSS__ __NAME__
from templates import _FONT

SHIPMENTS2_HTML = r'''<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
''' + _FONT + r'''
<title>Shipments</title>
__NAVBAR_CSS__
<style>
:root{--ink:#1f2430;--t2:#5b616e;--t3:#8a909c;--line:#e8e6e1;--line2:#f0eeea;--bg:#f6f5f2;--card:#fff;--pri:#2b2f3a;
--emer:#047857;--emer-bg:#ecfdf5;--amber:#b45309;--amber-bg:#fef7ec;--rose:#be123c;--rose-bg:#fdf2f4;--accent:#6d5efc;--accent-bg:#f0eefe;}
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:'DM Sans',ui-sans-serif,system-ui,sans-serif;background:var(--bg);color:var(--ink);font-size:14px;line-height:1.55}
.wrap{max-width:1180px;margin:0 auto;padding:22px 24px 70px}
.top{display:flex;align-items:center;gap:12px;margin-bottom:18px}
.top h1{font-size:23px;font-weight:800;letter-spacing:-.02em}.top h1 small{color:var(--t3);font-weight:600;font-size:13px;margin-left:8px}
.top .sp{flex:1}
.btn{border:1px solid var(--line);background:var(--card);border-radius:10px;padding:9px 14px;font-size:13.5px;font-weight:600;color:var(--ink);cursor:pointer;display:inline-flex;align-items:center;gap:7px;text-decoration:none}
.btn:hover{background:#fcfcfb}.btn.sm{padding:7px 11px;font-size:13px}.btn.closebtn{background:var(--ink);color:#fff;border-color:var(--ink)}
.stats{display:grid;grid-template-columns:repeat(5,1fr);gap:12px;margin-bottom:20px}
.stat{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px 16px}
.stat .l{font-size:12px;color:var(--t2);font-weight:600}.stat .v{font-size:23px;font-weight:800;letter-spacing:-.02em;margin-top:3px}
.stat .v.em{color:var(--emer)}.stat .v.am{color:var(--amber)}.stat .v.ro{color:var(--rose)}
.searchbar{margin-bottom:12px}
.search{position:relative}.search input{width:100%;border:1px solid var(--line);border-radius:12px;padding:12px 14px 12px 40px;font-size:14px;background:var(--card);outline:none}
.search input:focus{border-color:var(--accent);box-shadow:0 0 0 4px var(--accent-bg)}.search .mg{position:absolute;left:14px;top:12px;color:var(--t3)}
.showsel{border:1px solid var(--line);border-radius:12px;padding:0 14px;font:inherit;font-size:14px;background:var(--card);color:var(--ink);outline:none;cursor:pointer;min-width:200px;max-width:340px}
.showsel:focus{border-color:var(--accent);box-shadow:0 0 0 4px var(--accent-bg)}
.fbar{display:flex;gap:8px;align-items:center;margin-bottom:12px;flex-wrap:wrap}
.fchip{border:1px solid var(--line);background:var(--card);border-radius:999px;padding:7px 13px;font-size:12.5px;font-weight:600;color:var(--t2);cursor:pointer;white-space:nowrap}
.fchip.on{background:var(--ink);color:#fff;border-color:var(--ink)}.fchip .n{opacity:.55;margin-left:5px}
.list{background:var(--card);border:1px solid var(--line);border-radius:18px}
.lhead{display:flex;align-items:stretch;gap:16px;padding:12px 18px;border-bottom:1px solid var(--line);font-size:10.5px;font-weight:800;color:var(--t3);text-transform:uppercase;letter-spacing:.5px;position:sticky;top:0;z-index:5;background:var(--card);border-radius:18px 18px 0 0}
.lhead .grow{display:flex;align-items:center}.lhead .dc{flex-direction:row;gap:4px;justify-content:center}
.sortable{cursor:pointer;user-select:none}.sortable:hover{color:var(--ink)}.sortable.on{color:var(--ink)}
.sar{font-style:normal;font-size:9px}
.item{display:flex;align-items:stretch;gap:16px;padding:13px 18px;border-bottom:1px solid var(--line2);cursor:pointer}
.item:last-child{border-bottom:none}.item:hover{background:#fbfbfa}
.pz{width:40px;height:40px;border-radius:11px;background:linear-gradient(135deg,#eceae4,#f4f2ee);display:flex;align-items:center;justify-content:center;font-size:18px;flex:0 0 40px;align-self:center}
.grow{flex:0 1 360px;min-width:0;display:flex;flex-direction:column;justify-content:center}
.name{font-weight:700;font-size:14.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-family:ui-monospace,Menlo,monospace}
.sub{color:var(--t3);font-size:12.5px;margin-top:1px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rowdata{display:flex;align-items:stretch;gap:16px;flex:0 0 auto}
.dc{flex:0 0 auto;text-align:center;display:flex;flex-direction:column;align-items:center;justify-content:center;border-left:1px solid var(--line2);padding-left:16px}
.dc.items{width:70px}.dc.show{width:106px}.dc.plat{width:92px}.dc.status{width:130px}.dc.deliv{width:118px}
.dc .ml{display:none}.dc .big{font-weight:700;font-variant-numeric:tabular-nums}.dc .mut{color:var(--t3);font-size:12.5px}
.tag{display:inline-flex;align-items:center;gap:6px;border-radius:999px;padding:5px 11px;font-size:12px;font-weight:700;white-space:nowrap}
.tag.pending{background:var(--amber-bg);color:var(--amber)}.tag.picked{background:var(--accent-bg);color:var(--accent)}
.tag.packed{background:var(--emer-bg);color:var(--emer)}.tag.shipped{background:#eaf1ff;color:#2563eb}
.tag.delivered{background:var(--emer-bg);color:var(--emer)}.tag.issue{background:var(--rose-bg);color:var(--rose)}
.tag.cancelled,.tag.na{background:#f1f0ec;color:var(--t2)}
.plat-b{font-size:11.5px;font-weight:800;color:var(--t2)}
.hint{display:flex;align-items:center;gap:8px;margin-top:10px;color:var(--t3);font-size:12px}
.empty{padding:40px;text-align:center;color:var(--t3)}
.pager{display:flex;align-items:center;gap:12px;margin-top:14px;flex-wrap:wrap;color:var(--t2);font-size:13px;font-variant-numeric:tabular-nums}
.pager select{border:1px solid var(--line);border-radius:9px;padding:7px 9px;font:inherit;background:#fff;outline:none;cursor:pointer}
.pager .pbtn{border:1px solid var(--line);background:#fff;border-radius:9px;padding:7px 12px;font-weight:600;cursor:pointer;color:var(--ink)}
.pager .pbtn:hover:not(:disabled){background:#fcfcfb}.pager .pbtn:disabled{opacity:.4;cursor:default}.pager .sp{flex:1}
/* detail panel */
.panelframe{position:fixed;inset:0;z-index:300;background:var(--bg);display:none;flex-direction:column}
.panelframe.on{display:flex}
.panelbar{display:flex;align-items:center;gap:12px;padding:12px 18px;border-bottom:1px solid var(--line);background:#fff;flex:0 0 auto}
.panelbar .pbtitle{font-weight:800;font-size:15px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.panelbar .pbtitle span{color:var(--t3);font-weight:600;font-family:ui-monospace,Menlo,monospace;font-size:12px}
.panelbar .sp{flex:1}
.panelscroll{flex:1;overflow:auto}.panelbody{max-width:860px;margin:0 auto;padding:22px}
.panel{background:#fff;border:1px solid var(--line);border-radius:18px;padding:20px 22px;margin-bottom:16px}
.panel h3{font-size:12.5px;font-weight:800;color:var(--t2);letter-spacing:.3px;margin-bottom:16px}
.sgrid{display:grid;grid-template-columns:repeat(4,1fr);gap:14px}
.sbox{background:#fafaf8;border:1px solid var(--line);border-radius:14px;padding:14px 16px;text-align:center}
.sbox .l{font-size:11px;color:var(--t2);font-weight:700;text-transform:uppercase;letter-spacing:.4px}.sbox .v{font-size:20px;font-weight:800;margin-top:4px}
.li{display:flex;align-items:center;gap:10px;padding:8px 0;border-top:1px solid var(--line2);font-size:14px}
.li:first-child{border-top:none}.li .q{font-weight:800;color:var(--t2);width:34px}.li .nm{flex:1}.li .sk{color:var(--t3);font-size:12px;font-family:ui-monospace,Menlo,monospace}
.li.cx{opacity:.5;text-decoration:line-through}
.kv{display:flex;gap:10px;flex-wrap:wrap}.kv .k{background:#fafaf8;border:1px solid var(--line);border-radius:10px;padding:8px 12px;font-size:12.5px}
.kv .k b{color:var(--t2);font-weight:700}
.toast{position:fixed;bottom:22px;right:22px;background:var(--emer);color:#fff;padding:12px 18px;border-radius:11px;font-weight:700;z-index:400;display:none}.toast.err{background:var(--rose)}.toast.show{display:block}
@media(max-width:820px){
  .wrap{padding:16px 14px 50px}.top h1{flex:1 1 100%}
  .stats{grid-template-columns:1fr 1fr;gap:10px}.stat .v{font-size:20px}
  .fbar{flex-wrap:nowrap;overflow-x:auto;padding-bottom:4px}.fchip{flex:0 0 auto}
  .lhead{display:none}
  .item{flex-wrap:wrap;align-items:flex-start;gap:8px 12px;padding:14px}
  .grow{flex:1 1 calc(100% - 56px);order:2}.pz{order:1}
  .rowdata{order:3;flex:1 1 100%;display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:4px}
  .dc{width:auto!important;text-align:left;align-items:flex-start;border-left:none;padding-left:0}
  .dc .ml{display:block;font-size:10px;font-weight:800;color:var(--t3);text-transform:uppercase;letter-spacing:.4px;margin-bottom:3px}
  .sgrid{grid-template-columns:1fr 1fr}
}
</style></head><body>
__NAVBAR__
<div class="wrap">
  <div class="top"><h1>📦 Shipments <small id="subcount"></small></h1><div class="sp"></div>
    <a class="btn" href="/admin/shipments" title="Open the classic shipments screen">Classic view</a>
  </div>
  <div class="stats" id="stats"></div>
  <div class="searchbar" style="display:flex;gap:10px;flex-wrap:wrap">
    <div class="search" style="flex:1;min-width:240px"><span class="mg">⌕</span><input id="q" placeholder="Search by order #, tracking, buyer name or @username…"></div>
    <select id="showSel" class="showsel"><option value="">All shows</option></select>
  </div>
  <div class="fbar" id="fbar"></div>
  <div class="list"><div class="lhead" id="lhead">
    <div style="flex:0 0 40px"></div><div class="grow sortable" data-sort="buyer">Order / Buyer<i class="sar"></i></div>
    <div class="rowdata">
      <div class="dc items sortable" data-sort="items">Items<i class="sar"></i></div>
      <div class="dc show sortable" data-sort="show">Show<i class="sar"></i></div>
      <div class="dc plat">Platform</div>
      <div class="dc status sortable" data-sort="status">Status<i class="sar"></i></div>
      <div class="dc deliv">Delivery</div>
    </div>
  </div><div id="rows"><div class="empty">Loading…</div></div></div>
  <div class="hint"><span>Click a shipment to open it · click a column header to sort · search accepts order #, tracking, buyer name or @username.</span></div>
  <div class="pager" id="pager"></div>
</div>

<div class="panelframe" id="panel">
  <div class="panelbar">
    <button class="btn sm" id="pBack">‹ Shipments</button>
    <div class="pbtitle" id="pTitle">—</div><div class="sp"></div>
    <button class="btn sm closebtn" id="pClose">Close</button>
  </div>
  <div class="panelscroll"><div class="panelbody" id="pBody"></div></div>
</div>
<div class="toast" id="toast"></div>
<script>
var FILTER='all',Q='',PAGE=1,PER=50,DATA=[],COUNTS={},qTmo,SORT='',DIR='desc',SHOW='';
var CHIPS=[['all','All'],['pending','Pending'],['picked','Picked'],['packed','Packed'],['shipped','Shipped'],['delivered','Delivered'],['issue','Issues'],['cancelled','Cancelled']];
function $(id){return document.getElementById(id);}
function esc(s){var d=document.createElement('div');d.textContent=(s==null?'':String(s));return d.innerHTML;}
function toast(m,err){var t=$('toast');t.textContent=m;t.className='toast show'+(err?' err':'');clearTimeout(t._t);t._t=setTimeout(function(){t.className='toast';},2600);}
function fmtDate(s){return s?String(s).slice(0,10):'—';}
function platBadge(p){p=(p||'').toLowerCase();if(p.indexOf('tiktok')>=0)return '<span class="plat-b">TikTok</span>';if(p.indexOf('whatnot')>=0)return '<span class="plat-b">Whatnot</span>';return '<span class="plat-b">'+(esc(p)||'—')+'</span>';}
function statusTag(s){s=(s||'').toLowerCase();var lbl={pending:'Pending',picked:'Picked',packed:'Packed',done:'Packed',shipped:'Shipped',labeled:'Labeled',issue:'Issue',cancelled:'Cancelled'}[s]||s||'—';
  var cls={pending:'pending',picked:'picked',packed:'packed',done:'packed',shipped:'shipped',labeled:'shipped',issue:'issue',cancelled:'cancelled'}[s]||'na';
  return '<span class="tag '+cls+'">'+esc(lbl)+'</span>';}
function delivTag(s){s=(s||'').toLowerCase();if(!s)return '<span class="tag na">—</span>';if(s==='delivered')return '<span class="tag delivered">✓ Delivered</span>';return '<span class="tag shipped">'+esc(s.replace(/_/g,' '))+'</span>';}

function load(){
  fetch('/api/shipments/list?filter='+encodeURIComponent(FILTER)+'&q='+encodeURIComponent(Q)+'&page='+PAGE+'&per='+PER+'&sort='+encodeURIComponent(SORT)+'&dir='+DIR+'&show='+encodeURIComponent(SHOW))
    .then(function(r){return r.json();}).then(function(d){
      if(!d||!d.ok){$('rows').innerHTML='<div class="empty">'+esc((d&&d.error)||'Failed to load')+'</div>';return;}
      DATA=d.items||[];COUNTS=d.counts||{};renderStats();renderChips();renderRows();renderPager(d);applySortUI();
    }).catch(function(){$('rows').innerHTML='<div class="empty">Network error</div>';});
}
function renderStats(){
  $('subcount').textContent=(COUNTS.all||0)+' total';
  $('stats').innerHTML=
    '<div class="stat"><div class="l">Pending</div><div class="v am">'+(COUNTS.pending||0)+'</div></div>'+
    '<div class="stat"><div class="l">Packed</div><div class="v em">'+(COUNTS.packed||0)+'</div></div>'+
    '<div class="stat"><div class="l">Shipped</div><div class="v">'+(COUNTS.shipped||0)+'</div></div>'+
    '<div class="stat"><div class="l">Delivered</div><div class="v em">'+(COUNTS.delivered||0)+'</div></div>'+
    '<div class="stat"><div class="l">Issues</div><div class="v ro">'+(COUNTS.issue||0)+'</div></div>';
}
function renderChips(){
  $('fbar').innerHTML=CHIPS.map(function(ch){var k=ch[0];var n=COUNTS[k];
    return '<div class="fchip'+(FILTER===k?' on':'')+'" data-f="'+k+'">'+ch[1]+(n!=null?'<span class="n">'+n+'</span>':'')+'</div>';}).join('');
}
function rowHtml(p){
  var who=p.buyer_name||p.buyer_username||'';
  var ref=p.tracking_code||p.shipment_id;
  return '<div class="item" data-id="'+esc(p.shipment_id)+'">'+
    '<div class="pz">📦</div>'+
    '<div class="grow"><div class="name">'+esc(ref)+'</div><div class="sub">'+esc(who)+(p.buyer_username?(' · @'+esc(p.buyer_username)):'')+'</div></div>'+
    '<div class="rowdata">'+
      '<div class="dc items"><span class="ml">Items</span><span class="big">'+(p.total_items||0)+'</span></div>'+
      '<div class="dc show"><span class="ml">Show</span><span class="mut">'+fmtDate(p.show_date)+'</span></div>'+
      '<div class="dc plat"><span class="ml">Platform</span>'+platBadge(p.platform)+'</div>'+
      '<div class="dc status"><span class="ml">Status</span>'+statusTag(p.status)+'</div>'+
      '<div class="dc deliv"><span class="ml">Delivery</span>'+delivTag(p.delivery_status)+'</div>'+
    '</div></div>';
}
function renderRows(){
  if(!DATA.length){$('rows').innerHTML='<div class="empty">No shipments'+(Q?' for "'+esc(Q)+'"':'')+'.</div>';return;}
  $('rows').innerHTML=DATA.map(rowHtml).join('');
}
function renderPager(d){
  var p=$('pager');
  p.innerHTML='<button class="pbtn" id="prev"'+(PAGE<=1?' disabled':'')+'>‹ Prev</button>'+
    '<span>Page '+d.page+' of '+d.pages+' · '+(d.matched!=null?d.matched:DATA.length)+' shipments</span>'+
    '<button class="pbtn" id="next"'+(PAGE>=d.pages?' disabled':'')+'>Next ›</button>'+
    '<span class="sp"></span><label>Per page <select id="perSel">'+[25,50,100].map(function(n){return '<option value="'+n+'"'+(n===PER?' selected':'')+'>'+n+'</option>';}).join('')+'</select></label>';
  if($('prev'))$('prev').onclick=function(){if(PAGE>1){PAGE--;load();window.scrollTo(0,0);}};
  if($('next'))$('next').onclick=function(){if(PAGE<d.pages){PAGE++;load();window.scrollTo(0,0);}};
  if($('perSel'))$('perSel').onchange=function(){PER=parseInt(this.value,10)||50;PAGE=1;load();};
}
function applySortUI(){
  var hs=document.querySelectorAll('#lhead .sortable');
  for(var i=0;i<hs.length;i++){var h=hs[i],k=h.getAttribute('data-sort'),ar=h.querySelector('.sar');
    if(k===SORT){h.classList.add('on');ar.textContent=(DIR==='asc'?' ▲':' ▼');}else{h.classList.remove('on');ar.textContent='';}}
}
$('q').addEventListener('input',function(){clearTimeout(qTmo);qTmo=setTimeout(function(){Q=$('q').value.trim();PAGE=1;load();},300);});
$('fbar').addEventListener('click',function(e){var ch=e.target.closest('.fchip');if(!ch)return;FILTER=ch.getAttribute('data-f');PAGE=1;load();});
$('lhead').addEventListener('click',function(e){var h=e.target.closest('.sortable');if(!h)return;var k=h.getAttribute('data-sort');
  if(SORT===k){DIR=(DIR==='asc'?'desc':'asc');}else{SORT=k;DIR=(k==='buyer'?'asc':'desc');}PAGE=1;load();});
$('showSel').addEventListener('change',function(){SHOW=this.value;PAGE=1;load();});
function loadShows(){
  fetch('/api/shipments/shows').then(function(r){return r.json();}).then(function(d){
    if(!d||!d.ok||!d.shows)return;var sel=$('showSel');
    sel.innerHTML='<option value="">All shows</option>'+d.shows.map(function(s){
      var lbl=s.label+(s.n?(' ('+s.n+')'):'');return '<option value="'+esc(s.label)+'">'+esc(lbl)+'</option>';}).join('');
    if(SHOW)sel.value=SHOW;
  }).catch(function(){});
}
$('rows').addEventListener('click',function(e){var it=e.target.closest('.item');if(it)openDetail(it.getAttribute('data-id'));});
$('pBack').addEventListener('click',closeDetail);$('pClose').addEventListener('click',closeDetail);

function openDetail(id){
  $('panel').classList.add('on');$('pTitle').textContent='Loading…';$('pBody').innerHTML='<div class="empty">Loading…</div>';
  fetch('/api/shipment/'+encodeURIComponent(id)).then(function(r){return r.json();}).then(renderDetail)
    .catch(function(){$('pBody').innerHTML='<div class="empty">Network error</div>';});
}
function closeDetail(){$('panel').classList.remove('on');}
function renderDetail(d){
  if(!d||!d.ok){$('pBody').innerHTML='<div class="empty">'+esc((d&&d.error)||'Not found')+'</div>';return;}
  var s=d.shipment||{};var items=d.items||[];
  $('pTitle').innerHTML=esc(s.tracking_code||s.shipment_id)+' <span>'+esc(s.buyer_name||s.buyer_username||'')+'</span>';
  var totQty=0,rev=0;items.forEach(function(i){if(!i.cancelled){totQty+=(i.quantity||0);rev+=(i.revenue||0);}});
  var sum='<div class="panel"><h3>📊 Summary</h3><div class="sgrid">'+
    '<div class="sbox"><div class="l">Status</div><div class="v" style="font-size:15px">'+statusTag(s.status)+'</div></div>'+
    '<div class="sbox"><div class="l">Items</div><div class="v">'+(s.total_items||totQty||0)+'</div></div>'+
    '<div class="sbox"><div class="l">Platform</div><div class="v" style="font-size:15px">'+platBadge(s.platform)+'</div></div>'+
    '<div class="sbox"><div class="l">Show</div><div class="v" style="font-size:15px">'+fmtDate(s.show_date)+'</div></div>'+
    '</div><div class="kv" style="margin-top:14px">'+
      (s.tracking_code?'<span class="k"><b>Tracking</b> '+esc(s.tracking_code)+'</span>':'')+
      (s.delivery_status?'<span class="k"><b>Delivery</b> '+esc(s.delivery_status)+'</span>':'')+
      (s.packed_by?'<span class="k"><b>Packed by</b> '+esc(s.packed_by)+'</span>':'')+
      (s.picked_by?'<span class="k"><b>Picked by</b> '+esc(s.picked_by)+'</span>':'')+
    '</div></div>';
  var li=items.map(function(i){return '<div class="li'+(i.cancelled?' cx':'')+'"><span class="q">×'+(i.quantity||1)+'</span><span class="nm">'+esc(i.product_name||'item')+(i.sku?(' <span class="sk">'+esc(i.sku)+'</span>'):'')+'</span></div>';}).join('')||'<div class="empty">No items.</div>';
  var il='<div class="panel"><h3>📦 Items ('+items.length+')</h3>'+li+'</div>';
  $('pBody').innerHTML=sum+il;
}
loadShows();load();
</script>
</body></html>'''
