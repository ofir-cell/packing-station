# Purchasing (POs) screen, redesigned in the inventory "Focused Catalog" style (cycle-145). Served
# at /admin/purchasing2 (opt-in) so the live /admin/purchasing is untouched until Ofir flips over.
# Shares the table standard: centered columns, full-height dividers, sticky header, click-to-sort.
# Wired to:
#   GET /api/po/list?q=&filter=&sort=&dir=&page=&per=  -> {items, counts, is_admin, pages}
#   GET /api/po/<id>/detail                            -> full PO (items)
# Placeholders: __NAVBAR__ __NAVBAR_CSS__ __NAME__ __ISADMIN__
from templates import _FONT

PURCHASING2_HTML = r'''<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
''' + _FONT + r'''
<title>Purchasing</title>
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
.stat .v.em{color:var(--emer)}.stat .v.am{color:var(--amber)}.stat .v.ac{color:var(--accent)}
.searchbar{margin-bottom:12px}
.search{position:relative}.search input{width:100%;border:1px solid var(--line);border-radius:12px;padding:12px 14px 12px 40px;font-size:14px;background:var(--card);outline:none}
.search input:focus{border-color:var(--accent);box-shadow:0 0 0 4px var(--accent-bg)}.search .mg{position:absolute;left:14px;top:12px;color:var(--t3)}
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
.grow{flex:0 1 320px;min-width:0;display:flex;flex-direction:column;justify-content:center}
.name{font-weight:700;font-size:14.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.sub{color:var(--t3);font-size:12.5px;margin-top:1px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rowdata{display:flex;align-items:stretch;gap:16px;flex:0 0 auto}
.dc{flex:0 0 auto;text-align:center;display:flex;flex-direction:column;align-items:center;justify-content:center;border-left:1px solid var(--line2);padding-left:16px}
.dc.units{width:84px}.dc.value{width:96px}.dc.recv{width:118px}.dc.status{width:118px}.dc.created{width:106px}
.dc .ml{display:none}.dc .big{font-weight:700;font-variant-numeric:tabular-nums}.dc .mut{color:var(--t3);font-size:12.5px}
.prog{width:84px}.prog .bar{height:7px;border-radius:5px;background:var(--line2);overflow:hidden;margin-top:4px}.prog .bar i{display:block;height:100%;background:var(--emer);border-radius:5px}
.prog .pt{font-size:11.5px;color:var(--t2);font-variant-numeric:tabular-nums}
.tag{display:inline-flex;align-items:center;gap:6px;border-radius:999px;padding:5px 11px;font-size:12px;font-weight:700;white-space:nowrap}
.tag.open{background:var(--amber-bg);color:var(--amber)}.tag.ordered{background:var(--accent-bg);color:var(--accent)}
.tag.in_transit{background:#eaf1ff;color:#2563eb}.tag.receiving{background:var(--amber-bg);color:var(--amber)}
.tag.received{background:var(--emer-bg);color:var(--emer)}.tag.na{background:#f1f0ec;color:var(--t2)}
.hint{display:flex;align-items:center;gap:8px;margin-top:10px;color:var(--t3);font-size:12px}
.empty{padding:40px;text-align:center;color:var(--t3)}
.pager{display:flex;align-items:center;gap:12px;margin-top:14px;flex-wrap:wrap;color:var(--t2);font-size:13px;font-variant-numeric:tabular-nums}
.pager select{border:1px solid var(--line);border-radius:9px;padding:7px 9px;font:inherit;background:#fff;outline:none;cursor:pointer}
.pager .pbtn{border:1px solid var(--line);background:#fff;border-radius:9px;padding:7px 12px;font-weight:600;cursor:pointer;color:var(--ink)}
.pager .pbtn:hover:not(:disabled){background:#fcfcfb}.pager .pbtn:disabled{opacity:.4;cursor:default}.pager .sp{flex:1}
.panelframe{position:fixed;inset:0;z-index:300;background:var(--bg);display:none;flex-direction:column}
.panelframe.on{display:flex}
.panelbar{display:flex;align-items:center;gap:12px;padding:12px 18px;border-bottom:1px solid var(--line);background:#fff;flex:0 0 auto}
.panelbar .pbtitle{font-weight:800;font-size:15px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.panelbar .pbtitle span{color:var(--t3);font-weight:600;font-size:12px}
.panelbar .sp{flex:1}
.panelscroll{flex:1;overflow:auto}.panelbody{max-width:860px;margin:0 auto;padding:22px}
.panel{background:#fff;border:1px solid var(--line);border-radius:18px;padding:20px 22px;margin-bottom:16px}
.panel h3{font-size:12.5px;font-weight:800;color:var(--t2);letter-spacing:.3px;margin-bottom:16px}
.sgrid{display:grid;grid-template-columns:repeat(4,1fr);gap:14px}
.sbox{background:#fafaf8;border:1px solid var(--line);border-radius:14px;padding:14px 16px;text-align:center}
.sbox .l{font-size:11px;color:var(--t2);font-weight:700;text-transform:uppercase;letter-spacing:.4px}.sbox .v{font-size:19px;font-weight:800;margin-top:4px}
.li{display:flex;align-items:center;gap:10px;padding:8px 0;border-top:1px solid var(--line2);font-size:14px}
.li:first-child{border-top:none}.li .q{font-weight:800;color:var(--t2);width:66px;font-size:12.5px;font-variant-numeric:tabular-nums}.li .nm{flex:1}.li .sk{color:var(--t3);font-size:12px;font-family:ui-monospace,Menlo,monospace}.li .ct{color:var(--t2);font-variant-numeric:tabular-nums}
.kv{display:flex;gap:10px;flex-wrap:wrap}.kv .k{background:#fafaf8;border:1px solid var(--line);border-radius:10px;padding:8px 12px;font-size:12.5px}.kv .k b{color:var(--t2);font-weight:700}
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
  .prog{width:100%}.sgrid{grid-template-columns:1fr 1fr}
}
</style></head><body>
__NAVBAR__
<div class="wrap">
  <div class="top"><h1>🧾 Purchasing <small id="subcount"></small></h1><div class="sp"></div>
    <a class="btn" href="/admin/purchasing" title="Open the classic purchasing screen">Classic view</a>
  </div>
  <div class="stats" id="stats"></div>
  <div class="searchbar"><div class="search"><span class="mg">⌕</span><input id="q" placeholder="Search by PO #, supplier, tracking or product…"></div></div>
  <div class="fbar" id="fbar"></div>
  <div class="list"><div class="lhead" id="lhead">
    <div style="flex:0 0 40px"></div><div class="grow sortable" data-sort="supplier">PO / Supplier<i class="sar"></i></div>
    <div class="rowdata">
      <div class="dc units">Units</div>
      <div class="dc value">Value</div>
      <div class="dc recv">Received</div>
      <div class="dc status sortable" data-sort="status">Status<i class="sar"></i></div>
      <div class="dc created sortable" data-sort="created">Created<i class="sar"></i></div>
    </div>
  </div><div id="rows"><div class="empty">Loading…</div></div></div>
  <div class="hint"><span>Click a PO to open it · click a column header to sort · search accepts PO #, supplier, tracking or product.</span></div>
  <div class="pager" id="pager"></div>
</div>

<div class="panelframe" id="panel">
  <div class="panelbar">
    <button class="btn sm" id="pBack">‹ Purchasing</button>
    <div class="pbtitle" id="pTitle">—</div><div class="sp"></div>
    <button class="btn sm closebtn" id="pClose">Close</button>
  </div>
  <div class="panelscroll"><div class="panelbody" id="pBody"></div></div>
</div>
<div class="toast" id="toast"></div>
<script>
var ISADMIN=__ISADMIN__;
var FILTER='all',Q='',PAGE=1,PER=50,DATA=[],COUNTS={},qTmo,SORT='',DIR='desc';
var CHIPS=[['all','All'],['open','Open'],['ordered','Ordered'],['in_transit','In transit'],['receiving','Receiving'],['received','Received']];
function $(id){return document.getElementById(id);}
function esc(s){var d=document.createElement('div');d.textContent=(s==null?'':String(s));return d.innerHTML;}
function toast(m,err){var t=$('toast');t.textContent=m;t.className='toast show'+(err?' err':'');clearTimeout(t._t);t._t=setTimeout(function(){t.className='toast';},2600);}
function fmtDate(s){return s?String(s).slice(0,10):'—';}
function money(n){n=parseFloat(n)||0;return n.toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2});}
function statusTag(s){s=(s||'').toLowerCase();var lbl={open:'Open',ordered:'Ordered',in_transit:'In transit',receiving:'Receiving',received:'Received'}[s]||s||'—';
  var known=['open','ordered','in_transit','receiving','received'];return '<span class="tag '+(known.indexOf(s)>=0?s:'na')+'">'+esc(lbl)+'</span>';}
function supLabel(p){return p.supplier_hidden?('Internal PO'):(p.supplier||'—');}

function load(){
  fetch('/api/po/list?filter='+encodeURIComponent(FILTER)+'&q='+encodeURIComponent(Q)+'&page='+PAGE+'&per='+PER+'&sort='+encodeURIComponent(SORT)+'&dir='+DIR)
    .then(function(r){return r.json();}).then(function(d){
      if(!d||!d.ok){$('rows').innerHTML='<div class="empty">'+esc((d&&d.error)||'Failed to load')+'</div>';return;}
      DATA=d.items||[];COUNTS=d.counts||{};ISADMIN=!!d.is_admin;renderStats();renderChips();renderRows();renderPager(d);applySortUI();
    }).catch(function(){$('rows').innerHTML='<div class="empty">Network error</div>';});
}
function renderStats(){
  $('subcount').textContent=(COUNTS.all||0)+' total';
  $('stats').innerHTML=
    '<div class="stat"><div class="l">Open</div><div class="v am">'+(COUNTS.open||0)+'</div></div>'+
    '<div class="stat"><div class="l">Ordered</div><div class="v ac">'+(COUNTS.ordered||0)+'</div></div>'+
    '<div class="stat"><div class="l">In transit</div><div class="v">'+(COUNTS.in_transit||0)+'</div></div>'+
    '<div class="stat"><div class="l">Receiving</div><div class="v am">'+(COUNTS.receiving||0)+'</div></div>'+
    '<div class="stat"><div class="l">Received</div><div class="v em">'+(COUNTS.received||0)+'</div></div>';
}
function renderChips(){
  $('fbar').innerHTML=CHIPS.map(function(ch){var k=ch[0];var n=COUNTS[k];
    return '<div class="fchip'+(FILTER===k?' on':'')+'" data-f="'+k+'">'+ch[1]+(n!=null?'<span class="n">'+n+'</span>':'')+'</div>';}).join('');
}
function rowHtml(p){
  var units=p.units||0, recv=p.recv_units||0, pct=units?Math.min(100,Math.round(recv/units*100)):0;
  return '<div class="item" data-id="'+esc(p.id)+'">'+
    '<div class="pz">🧾</div>'+
    '<div class="grow"><div class="name">PO #'+esc(p.id)+'</div><div class="sub">'+esc(supLabel(p))+(p.lines?(' · '+p.lines+' line'+(p.lines===1?'':'s')):'')+'</div></div>'+
    '<div class="rowdata">'+
      '<div class="dc units"><span class="ml">Units</span><span class="big">'+units+'</span></div>'+
      '<div class="dc value"><span class="ml">Value</span><span class="big">'+(ISADMIN&&p.value!=null?('$'+money(p.value)):'—')+'</span></div>'+
      '<div class="dc recv"><div class="prog"><div class="pt">'+recv+'/'+units+'</div><div class="bar"><i style="width:'+pct+'%"></i></div></div></div>'+
      '<div class="dc status"><span class="ml">Status</span>'+statusTag(p.status)+'</div>'+
      '<div class="dc created"><span class="ml">Created</span><span class="mut">'+fmtDate(p.created_at)+'</span></div>'+
    '</div></div>';
}
function renderRows(){
  if(!DATA.length){$('rows').innerHTML='<div class="empty">No purchase orders'+(Q?' for "'+esc(Q)+'"':'')+'.</div>';return;}
  $('rows').innerHTML=DATA.map(rowHtml).join('');
}
function renderPager(d){
  var p=$('pager');
  p.innerHTML='<button class="pbtn" id="prev"'+(PAGE<=1?' disabled':'')+'>‹ Prev</button>'+
    '<span>Page '+d.page+' of '+d.pages+' · '+(d.matched!=null?d.matched:DATA.length)+' POs</span>'+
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
  if(SORT===k){DIR=(DIR==='asc'?'desc':'asc');}else{SORT=k;DIR=(k==='supplier'?'asc':'desc');}PAGE=1;load();});
$('rows').addEventListener('click',function(e){var it=e.target.closest('.item');if(it)openDetail(it.getAttribute('data-id'));});
$('pBack').addEventListener('click',closeDetail);$('pClose').addEventListener('click',closeDetail);

function openDetail(id){
  $('panel').classList.add('on');$('pTitle').textContent='Loading…';$('pBody').innerHTML='<div class="empty">Loading…</div>';
  fetch('/api/po/'+encodeURIComponent(id)+'/detail').then(function(r){return r.json();}).then(renderDetail)
    .catch(function(){$('pBody').innerHTML='<div class="empty">Network error</div>';});
}
function closeDetail(){$('panel').classList.remove('on');}
function renderDetail(d){
  if(!d||!d.ok||!d.po){$('pBody').innerHTML='<div class="empty">'+esc((d&&d.error)||'Not found')+'</div>';return;}
  var po=d.po;var items=po.items||[];
  var units=0,recv=0,value=0;items.forEach(function(i){units+=(i.qty_ordered||0);recv+=(i.qty_received||0);value+=((i.qty_ordered||0)*(i.unit_cost||0));});
  $('pTitle').innerHTML='PO #'+esc(po.id)+' <span>'+esc(supLabel(po))+'</span>';
  var sum='<div class="panel"><h3>📊 Order</h3><div class="sgrid">'+
    '<div class="sbox"><div class="l">Status</div><div class="v" style="font-size:15px">'+statusTag(po.status)+'</div></div>'+
    '<div class="sbox"><div class="l">Units</div><div class="v">'+units+'</div></div>'+
    '<div class="sbox"><div class="l">Received</div><div class="v">'+recv+'/'+units+'</div></div>'+
    '<div class="sbox"><div class="l">Value</div><div class="v">'+(ISADMIN?('$'+money(value)):'—')+'</div></div>'+
    '</div><div class="kv" style="margin-top:14px">'+
      (po.tracking?'<span class="k"><b>Tracking</b> '+esc(po.tracking)+(po.carrier?(' ('+esc(po.carrier)+')'):'')+'</span>':'')+
      (po.expected_at?'<span class="k"><b>Expected</b> '+fmtDate(po.expected_at)+'</span>':'')+
      '<span class="k"><b>Created</b> '+fmtDate(po.created_at)+(po.created_by?(' · '+esc(po.created_by)):'')+'</span>'+
      (po.received_at?'<span class="k"><b>Received</b> '+fmtDate(po.received_at)+'</span>':'')+
      (po.invoice_name?'<span class="k"><b>Invoice</b> '+esc(po.invoice_name)+'</span>':'')+
    '</div>'+(po.notes?('<div class="hint" style="margin-top:10px">'+esc(po.notes)+'</div>'):'')+'</div>';
  var li=items.map(function(i){
    return '<div class="li"><span class="q">'+(i.qty_received||0)+'/'+(i.qty_ordered||0)+'</span>'+
      '<span class="nm">'+esc(i.product_name||'item')+(i.sku?(' <span class="sk">'+esc(i.sku)+'</span>'):'')+'</span>'+
      (ISADMIN&&i.unit_cost!=null?('<span class="ct">$'+money(i.unit_cost)+'</span>'):'')+'</div>';
  }).join('')||'<div class="empty">No lines.</div>';
  $('pBody').innerHTML=sum+'<div class="panel"><h3>📦 Lines ('+items.length+')</h3>'+li+'</div>';
}
load();
</script>
</body></html>'''
