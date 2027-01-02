# Stock check (admin only): stock worked out from invoices and scans, next to today's stock.
# Served at /admin/stock-check. Data: GET /api/inventory/rebuild?once=<ids>  (see stock_rebuild.py)
# Read only: nothing on this screen changes stock. Placeholders: __NAVBAR__ __NAVBAR_CSS__
from templates import _FONT

STOCK_CHECK_HTML = r'''<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
''' + _FONT + r'''
<title>Stock check</title>
__NAVBAR_CSS__
<style>
.sc{--ink:#1f2430;--t2:#5b616e;--t3:#737985;--line:#e8e6e1;--line2:#f0eeea;--card:#fff;--accent:#5b4be0;--up:#047857;--down:#be123c;--amber:#b45309}
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:'DM Sans',ui-sans-serif,system-ui,sans-serif;background:#f6f5f2;color:#1f2430;font-size:14px;line-height:1.5}
.sc{max-width:1240px;margin:0 auto;padding:22px 24px 70px}.sc .num{font-variant-numeric:tabular-nums}
.sc .top{display:flex;gap:12px;align-items:center;flex-wrap:wrap}.sc h1{font-size:23px;font-weight:800;letter-spacing:-.02em}.sc .sp{flex:1}
.sc .lead{color:var(--t2);margin:2px 0 16px}
.sc .btn{border:1px solid var(--line);background:var(--card);border-radius:10px;padding:10px 14px;font:inherit;font-size:13.5px;font-weight:600;color:var(--ink);cursor:pointer;text-decoration:none}
.sc .btn:disabled{opacity:.5;cursor:default}.sc button:focus-visible,.sc a:focus-visible,.sc input:focus-visible{outline:3px solid #d9d4ff;outline-offset:1px}
.sc .card{background:var(--card);border:1px solid var(--line);border-radius:18px;margin-bottom:12px}
.sc .tri{display:grid;grid-template-columns:1.2fr 1fr 1fr}.sc .tri>div{padding:18px 22px;min-width:0}.sc .tri>div+div{border-left:1px solid var(--line2)}
.sc .l{font-size:12.5px;color:var(--t2);font-weight:600}.sc .big{font-size:36px;font-weight:800;letter-spacing:-.03em;line-height:1.15}.sc .mid{font-size:26px;font-weight:800;letter-spacing:-.02em;line-height:1.45}
.sc .s{font-size:13px;color:var(--t2)}.sc .s b{color:var(--ink)}.sc .down{color:var(--down)}.sc .up{color:var(--up)}
.sc .eq{display:flex;align-items:stretch}.sc .eq>div{flex:1 1 0;padding:14px 18px;min-width:0}.sc .eq>i{align-self:center;font-style:normal;font-size:20px;font-weight:700;color:var(--t3)}
.sc .eq .v{font-size:22px;font-weight:800;letter-spacing:-.02em}
.sc .hist{padding:16px 22px}.sc .hist h2{font-size:15px;font-weight:800}.sc .hist ul{margin:8px 0 0 18px;color:var(--t2)}.sc .hist li{margin-top:3px}.sc .hist li b{color:var(--ink)}
.sc .track{height:8px;border-radius:8px;background:#f3dcb0;margin:9px 0;overflow:hidden}.sc .track i{display:block;height:100%;background:var(--up)}
.sc .twice label{display:flex;gap:10px;align-items:center;padding:8px 0;border-top:1px solid var(--line2);cursor:pointer;flex-wrap:wrap}.sc .twice input{width:18px;height:18px}
.sc #q{width:100%;border:1px solid var(--line);border-radius:12px;padding:12px 14px;font:inherit;background:var(--card);margin:8px 0 12px;color:var(--ink)}
.sc .chips{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px}
.sc .chip{border:1px solid var(--line);background:var(--card);border-radius:999px;padding:8px 13px;font:inherit;font-size:12.5px;font-weight:600;color:var(--t2);cursor:pointer;white-space:nowrap}
.sc .chip.on{background:var(--ink);color:#fff;border-color:var(--ink)}.sc .chip span{opacity:.65;margin-left:5px}
.sc table{width:100%;border-collapse:collapse}.sc th{font-size:11px;text-transform:uppercase;letter-spacing:.4px;color:var(--t3);text-align:right;padding:12px 10px;font-weight:800}
.sc td{padding:12px 10px;border-top:1px solid var(--line2);text-align:right;vertical-align:top;font-variant-numeric:tabular-nums}
.sc th:first-child,.sc td:first-child{text-align:left;padding-left:20px;width:28%}.sc th:last-child,.sc td:last-child{text-align:left;padding-right:20px;width:25%}.sc td:last-child{font-size:12.5px;color:var(--t2)}
.sc td .nm{font-weight:700}.sc td .cd{font-size:12px;color:var(--t3);font-family:ui-monospace,Menlo,monospace;overflow-wrap:anywhere}.sc td .tw{font-size:12px;color:var(--amber)}
.sc td.calc{font-weight:800;font-size:16px}.sc td .est{color:var(--amber)}.sc td .k{display:none}
.sc .more{display:block;margin:14px auto}.sc .empty{padding:34px;text-align:center;color:var(--t2)}
@media(max-width:820px){.sc{padding:16px 14px 60px}.sc .tri{grid-template-columns:1fr}.sc .tri>div+div{border-left:0;border-top:1px solid var(--line2)}
 .sc .eq{display:grid;grid-template-columns:1fr 1fr}.sc .eq>i{display:none}
 .sc .chips{flex-wrap:nowrap;overflow-x:auto;padding-bottom:4px}.sc thead{display:none}.sc table,.sc tbody{display:block}
 .sc tr{display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px 12px;padding:14px 16px;border-top:1px solid var(--line2)}.sc tr:first-child{border-top:0}
 .sc td,.sc td:first-child,.sc td:last-child{display:block;border:0;padding:0;text-align:left;width:auto}.sc td:first-child,.sc td:last-child{grid-column:1/-1}.sc td .k{display:block;font-size:11px;color:var(--t3);font-weight:600}}
</style></head><body>__NAVBAR__
<div class="sc">
  <div class="top"><h1>Stock check</h1><span class="sp"></span><a class="btn" href="/admin/inventory2">Back to Inventory</a><button class="btn" id="csv" disabled>Download CSV</button></div>
  <p class="lead">Stock worked out from every invoice and every scan, next to what the system shows today. This is a preview: nothing here changes your stock.</p>
  <div id="sum"><div class="card empty" role="status">Going through all invoices and scans. This can take up to a minute.</div></div>
  <div id="list" style="display:none">
    <input id="q" aria-label="Search" placeholder="Search by name, SKU or barcode">
    <div class="chips" id="chips"></div>
    <div class="card"><table><thead><tr><th>Product</th><th>Came in</th><th>Left, known</th><th>Left, estimated</th><th>Calculated</th><th>Today</th><th>Difference</th><th>Why</th></tr></thead><tbody id="rows"></tbody></table></div>
    <button class="btn more" id="more" style="display:none">Show more</button>
  </div>
</div>
<script>
var $=function(i){return document.getElementById(i);},D=null,F='all',N=100,ONCE=[];
function esc(s){return String(s==null?'':s).replace(/[&<>"']/g,function(c){return '&#'+c.charCodeAt(0)+';';});}
function int(n){return Number(n||0).toLocaleString('en-US');}
function sg(n){return (n>0?'+':n<0?'\u2212':'')+int(Math.abs(n));}
function cls(n){return n<0?'down':n>0?'up':'';}
function day(t){if(!t)return'';var d=new Date(String(t).replace(' ','T')+(String(t).length>10&&String(t).indexOf('T')<0?'Z':String(t).length===10?'T12:00':''));return isNaN(d)?esc(t):d.toLocaleDateString('en-US',{month:'short',day:'numeric',year:'numeric'});}
var WHY={never:'left and never came off stock',bundle:'first product of a bundle',no_pack:'shipped with no packing video',waiting:'picked, not packed yet',
  history:'found only in the scan history',title:'named by its listing, estimated',twin:'sold under another entry of it',quiet:'probably sold before scanning began',deleted:'from a deleted show, estimated',
  twice:'came off more than once',other:'came off with no order behind it'};
var UNK={before:'left before pickers scanned products',no_barcode:'were photographed or skipped as no barcode, and not named since',ticked:'were ticked as picked, with no scan',
  no_pick:'were packed or shipped with no pick recorded',gone_product:'belong to a product that was deleted'};
var FILT=[['all','All',function(){return true;}],['high','Shows too much',function(r){return r.gap<0;}],['low','Shows too little',function(r){return r.gap>0;}],
  ['quiet','Check on the shelf',function(r){return r.quiet>0;}],
  ['twin','Listed twice',function(r){return r.twin||r.more;}],['short','Missing invoice',function(r){return r.calc<0;}],['same','Agrees',function(r){return !r.gap;}]];
function why(r){
  var h=r.why.map(function(w){return '<div><b class="num">'+sg(w[1])+'</b> '+WHY[w[0]]+'</div>';}).join('');
  if(r.calc<0)h+='<div>Sold more than came in: an invoice is probably missing</div>';if(r.quiet)h+='<div>Hardly scanned in 3 weeks. Count it to be sure</div>';
  return h||'Agrees';
}
function summary(){
  var t=D.total,gap=t.calc-t.today,h='<div class="card tri"><div><div class="l">Calculated stock</div><div class="big num">'+int(t.calc)+'</div><div class="s">units, <b>$'+int(t.calc_value)+'</b> at cost</div></div>'+
    '<div><div class="l">The system shows today</div><div class="mid num">'+int(t.today)+'</div><div class="s">units, <b>$'+int(t.today_value)+'</b> at cost</div></div>'+
    '<div><div class="l">Difference</div><div class="mid num '+cls(gap)+'">'+sg(gap)+'</div><div class="s">on <b>'+int(t.changed)+'</b> of '+int(t.products)+' products</div></div></div>';
  h+='<div class="card eq"><div><div class="l">Came in</div><div class="v num">'+int(t.in+t.start)+'</div><div class="s">'+(t.since?'since '+day(t.since):'')+(t.start>0?', <b>'+int(t.start)+'</b> counted or with no record':'')+'</div></div><i>\u2212</i>'+
    '<div><div class="l">Left, product known</div><div class="v num">'+int(t.out)+'</div><div class="s">scanned or matched</div></div><i>\u2212</i>'+
    '<div><div class="l">Left, estimated</div><div class="v num">'+int(t.est)+'</div><div class="s">product is likely, not certain</div></div>'+
    (t.short?'<i>+</i><div><div class="l">Left without coming in</div><div class="v num">'+int(t.short)+'</div><div class="s">on '+int(t.short_products)+' products, an invoice is missing</div></div>':'')+
    '<i>=</i><div><div class="l">Calculated</div><div class="v num">'+int(t.calc)+'</div><div class="s">units</div></div></div>';
  h+='<div class="card hist"><h2>'+(t.unknown?t.named_pct+'% of the units that left have a product name':'Every unit that left has a product name')+'</h2><div class="track"><i style="width:'+t.named_pct+'%"></i></div>';
  if(t.unknown){
    h+='<div class="s"><b class="num">'+int(t.unknown)+'</b> more units left and nobody recorded which product they were, so some may still be in the calculated number. It can be as low as <b class="num">'+int(t.low)+'</b> units.</div><ul>'+
      D.unknown.map(function(u){return '<li><b class="num">'+int(u[1])+'</b> '+UNK[u[0]]+(u[0]==='before'&&t.scans_from?' (from '+day(t.scans_from)+')':'')+'</li>';}).join('')+'</ul>';
  }
  var x=[];if(t.quiet)x.push('<b>'+int(t.quiet)+'</b> units of <b>'+int(t.quiet_products)+'</b> products came in before pickers scanned products and were hardly scanned since. They are taken off here as probably sold. Count them on the shelf to be sure');
  if(t.old)x.push('<b>'+int(t.old)+'</b> units left before the first invoice was entered, so they are not part of this stock');
  if(t.deleted_boxes)x.push('<b>'+int(t.deleted_boxes)+'</b> boxes of deleted shows were recovered from the scan history');
  if(t.doubles)x.push('<b>'+int(t.doubles)+'</b> units sat in two shows and were counted once');
  if(t.no_name)x.push('<b>'+int(t.no_name)+'</b> products have only a barcode and no name, so they could not be compared with invoice names');
  if(x.length)h+='<ul><li>'+x.join('</li><li>')+'</li></ul>';
  h+='</div>';
  if(D.twice.length)h+='<div class="card hist twice"><h2>These invoices look like they were imported twice</h2><div class="s">Tick one to count it once. It only changes this preview.</div>'+
    D.twice.map(function(v){return '<label><input type="checkbox" value="'+v.id+'"'+(v.once?' checked':'')+'><span><b>'+day(v.at)+'</b>, '+int(v.lines)+' lines, <b class="num">'+int(v.units)+'</b> units. Same as '+day(v.first_at)+'</span></label>';}).join('')+'</div>';
  $('sum').innerHTML=h;
}
function shown(){
  var q=$('q').value.trim().toLowerCase(),f=FILT.filter(function(x){return x[0]===F;})[0][2];
  return D.rows.filter(function(r){return f(r)&&(!q||(r.name+' '+r.variant+' '+r.sku+' '+r.code).toLowerCase().indexOf(q)>=0);});
}
function list(){
  $('chips').innerHTML=FILT.map(function(f){return '<button class="chip'+(f[0]===F?' on':'')+'" aria-pressed="'+(f[0]===F)+'" data-f="'+f[0]+'">'+f[1]+'<span class="num">'+int(D.rows.filter(f[2]).length)+'</span></button>';}).join('');
  var rs=shown(),c=function(k,v,x){return '<td class="'+(x||'')+'"><span class="k">'+k+'</span>'+v+'</td>';};
  $('rows').innerHTML=rs.slice(0,N).map(function(r){return '<tr><td><div class="nm">'+esc(r.name)+(r.variant?' \u00b7 '+esc(r.variant):'')+'</div><div class="cd">'+esc(r.code||r.sku)+'</div>'+
    (r.twin?'<div class="tw">Probably the same as \u201c'+esc(r.twin)+'\u201d</div>':r.more?'<div class="tw">'+(r.more+1)+' entries with this barcode</div>':'')+'</td>'+
    c('Came in',int(r.in+r.start)+(r.counted?'<div class="cd">from a count</div>':''))+c('Left, known',int(r.out))+c('Left, estimated',r.est?'<span class="est">'+int(r.est)+'</span>':'0')+
    c('Calculated',int(r.calc),'calc')+c('Today',int(r.today))+c('Difference','<b class="'+cls(r.gap)+'">'+(r.gap?sg(r.gap):'0')+'</b>')+'<td>'+why(r)+'</td></tr>';}).join('')||'<tr><td colspan="8" class="empty">No products here.</td></tr>';
  $('more').style.display=rs.length>N?'':'none';
}
function load(){
  $('csv').disabled=true;
  fetch('/api/inventory/rebuild?once='+ONCE.join(',')).then(function(r){return r.json();}).then(function(d){
    if(!d.ok)throw new Error(d.error||'');
    D=d;summary();list();$('list').style.display='';$('csv').disabled=false;document.body.setAttribute('data-ready','1');
  }).catch(function(e){$('sum').innerHTML='<div class="card empty" role="alert">The stock could not be worked out. '+esc(e.message)+' <button class="btn" onclick="load()">Try again</button></div>';});
}
$('chips').addEventListener('click',function(e){var b=e.target.closest('[data-f]');if(b){F=b.getAttribute('data-f');N=100;list();}});
$('q').addEventListener('input',function(){N=100;list();});
$('more').addEventListener('click',function(){N+=200;list();});
$('sum').addEventListener('change',function(e){if(e.target.type!=='checkbox')return;ONCE=[].map.call($('sum').querySelectorAll('input:checked'),function(i){return i.value;});
  [].forEach.call($('sum').querySelectorAll('input'),function(i){i.disabled=true;});load();});
$('csv').addEventListener('click',function(){
  // A cell that starts with = + - @ would run as a formula in Excel. Real numbers stay numbers.
  var cell=function(v){if(typeof v==='number')return v;v=String(v==null?'':v);if(/^[=+\-@\t\r]/.test(v))v="'"+v;return '"'+v.replace(/"/g,'""')+'"';};
  var out=[['SKU','Name','Variant','Barcode','Came in','Left, known','Left, estimated','Calculated','Today','Difference','Probably sold before scanning','Unit cost','Why']].concat(shown().map(function(r){
    return [r.sku,r.name,r.variant,r.code,r.in+r.start,r.out,r.est,r.calc,r.today,r.gap,r.quiet,r.cost,r.why.map(function(w){return w[1]+' '+WHY[w[0]];}).join('; ')];}));
  var a=document.createElement('a');a.href=URL.createObjectURL(new Blob(['\ufeff'+out.map(function(r){return r.map(cell).join(',');}).join('\r\n')],{type:'text/csv'}));a.download='stock-check.csv';a.click();
});
load();
</script></body></html>'''
