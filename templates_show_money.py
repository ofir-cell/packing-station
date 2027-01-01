# The admin section on top of one show's shipment list (/admin/shipments?show=...): what the live sold, commissions,
# shipping, cancellations, picking and packing, the working hours, and where the money is. app.py puts it on the page
# only for a user who holds the admin role. Data: GET /api/show-money?show=  (see show_money.py)

SHOW_MONEY_PANEL = r'''<section class="lm" id="lm" aria-live="polite">
<style>
.lm{--ink:#1f2430;--t2:#5b616e;--line:#e4e7ec;--bank:#5b4be0;--way:#00a888;--res:#f47230;color:var(--ink);margin-bottom:28px;font-size:14px;line-height:1.45}
.lm *{box-sizing:border-box}
.lm .hd{display:flex;align-items:center;gap:6px 14px;flex-wrap:wrap;margin-bottom:12px}
.lm h2{font-size:22px;font-weight:800;letter-spacing:-.02em;margin:0;overflow-wrap:anywhere}.lm .hd span{color:var(--t2)}
.lm .hd a{margin-left:auto;border:1px solid var(--line);border-radius:10px;padding:11px 16px;font-weight:700;color:var(--ink);text-decoration:none}.lm .hd a:focus-visible{outline:3px solid #d9d4ff}
.lm .tag{font-size:12px;font-weight:700;border:1px solid var(--line);border-radius:999px;padding:3px 10px;color:var(--t2)}
.lm .g{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin-bottom:12px}
.lm .b{background:#fff;border:1px solid var(--line);border-radius:14px;padding:14px 16px;min-width:0}
.lm .b .l{font-size:13px;font-weight:700;color:var(--t2)}
.lm .b .v{font-size:25px;font-weight:800;letter-spacing:-.02em;line-height:1.2;margin-top:3px;font-variant-numeric:tabular-nums}
.lm .b .v.none{font-size:15px;letter-spacing:0;color:var(--t2);padding:6px 0 3px}
.lm .b .s{font-size:13px;color:var(--t2)}
.lm .r{display:flex;justify-content:space-between;gap:12px;font-size:13.5px;padding:4px 0;font-variant-numeric:tabular-nums}
.lm .r span:first-child{color:var(--t2);min-width:0}.lm .r b{white-space:nowrap}
.lm .b .r:first-of-type{margin-top:6px}
.lm .two .r b{font-size:19px;font-weight:800;letter-spacing:-.01em}.lm .two .r{align-items:baseline;flex-wrap:wrap;gap:0 10px}
.lm .bar{height:8px;border-radius:5px;background:#eceef2;overflow:hidden;margin:3px 0 4px}.lm .bar i{display:block;height:100%;background:#047857;border-radius:5px}
.lm .parts{margin-bottom:12px}.lm .tw{overflow-x:auto}.lm .parts table{width:100%;border-collapse:collapse;margin-top:6px;font-variant-numeric:tabular-nums}
.lm .parts th,.lm .parts td{text-align:right;padding:8px 0 8px 18px;border-top:1px solid var(--line);white-space:nowrap;font-size:13.5px}.lm .parts thead th{border:0;color:var(--t2);font-weight:600;font-size:13px;padding-bottom:4px}
.lm .parts th:first-child{text-align:left;padding-left:0}
.lm .where{background:#fff;border:1px solid var(--line);border-radius:14px;padding:16px 18px;margin-bottom:12px;display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:8px 36px}
.lm .cost .v{font-size:25px;font-weight:800;letter-spacing:-.02em;line-height:1.2;font-variant-numeric:tabular-nums}.lm .cost .v.none{font-size:15px;letter-spacing:0;color:var(--t2);padding:6px 0 3px}.lm .cost .s{font-size:13px;color:var(--t2)}.lm .cost .bar{margin-top:10px}
.lm .where h3{font-size:15px;font-weight:800;margin:0 0 4px}
.lm .strip{display:flex;gap:2px;height:16px;margin:8px 0 8px}.lm .strip i{display:block;border-radius:4px;min-width:3px}
.lm .k{display:inline-block;width:11px;height:11px;border-radius:3px;margin-right:8px;vertical-align:-1px}
.lm .bank{background:var(--bank)}.lm .way{background:var(--way)}.lm .res{background:var(--res)}
.lm .estm{background:repeating-linear-gradient(135deg,#b9bec9 0 3px,#e9ebef 3px 6px)}
.lm .r.sum{border-top:1px solid var(--line);margin-top:4px;padding-top:8px;font-size:15px}.lm .r.sum span:first-child{color:var(--ink);font-weight:800}
.lm .msg{background:#fff8eb;border:1px solid #f3dcae;border-radius:12px;padding:11px 14px;margin-bottom:12px;color:#6b4708}
.lm .note{font-size:13px;color:var(--t2);margin-top:6px}
.lm details{border:1px solid var(--line);border-radius:14px;background:#fff;padding:4px 18px;margin-bottom:10px}.lm .more{max-width:520px;padding-bottom:10px}.lm summary{cursor:pointer;font-weight:700;color:var(--t2);padding:10px 0;min-height:44px}
.lm details p{color:var(--t2);margin:0 0 10px;max-width:86ch}
@media(max-width:1000px){.lm .g{grid-template-columns:repeat(2,minmax(0,1fr))}.lm .where{grid-template-columns:minmax(0,1fr)}}
@media(max-width:480px){.lm .g{gap:8px}.lm .b{padding:12px}.lm .b .v{font-size:21px}.lm .b .r{flex-wrap:wrap;gap:0 8px}.lm .two .r b{font-size:17px}.lm .where{padding:14px}}
</style>
<div id="lmOut"><div class="b">Loading this live…</div></div>
</section>
<script>
(function(){
var show=new URLSearchParams(location.search).get('show')||'',out=document.getElementById('lmOut');
function esc(s){return String(s==null?'':s).replace(/[&<>"']/g,function(c){return '&#'+c.charCodeAt(0)+';';});}
function usd(c,cut){var v=Math.abs(c)/100;return (c<0?'\u2212':'')+'$'+v.toLocaleString('en-US',cut&&v>=1000?{maximumFractionDigits:0}:{minimumFractionDigits:2,maximumFractionDigits:2});}
function num(n){return Number(n||0).toLocaleString('en-US');}
function dur(s){var m=Math.round(s/60);return m<60?m+' min':Math.floor(m/60)+' h '+('0'+m%60).slice(-2)+' min';}
function each(s){return Math.floor(s/60)+':'+('0'+s%60).slice(-2);}
function day(x){return new Date(typeof x==='number'?x*1000:x).toLocaleDateString('en-US',{month:'short',day:'numeric'});}
function clock(x){return new Date(x).toLocaleTimeString('en-US',{hour:'numeric',minute:'2-digit'});}
function row(l,v,k){return '<div class="r"><span>'+(k?'<i class="k '+k+'"></i>':'')+l+'</span><b>'+v+'</b></div>';}
function box(l,v,s){return '<div class="b"><div class="l">'+l+'</div>'+(v==null?'<div class="v none">Not available yet</div>':'<div class="v">'+v+'</div>')+(s||'')+'</div>';}
function sub(t){return '<div class="s">'+t+'</div>';}
function share(c,of){return of>0?' · '+Math.round(100*c/of)+'% of sales':'';}
function boxes(n){return num(n)+(n===1?' box':' boxes');}
function plural(n,w){return num(n)+' '+w+(n===1?'':'s');}
function draw(d){
  var m=d.money&&!d.money.loading?d.money:null,tt=m&&m.source==='tiktok',L=m?m.lines:{},S=d.sold,B=d.boxes,lv=d.live,h='';
  var fees=tt?-(L.commission+L.creators+L.promos+L.ads+L.other):null,O=tt?m.orders:null,all=tt?O.settled+O.estimated+O.missing:0,K=tt?m.label.known:'';
  h+='<div class="hd"><h2>'+esc(d.show)+'</h2><span class="tag">'+esc(d.platform==='tiktok'?'TikTok':d.platform==='whatnot'?'Whatnot':d.platform||'')+'</span>'+
     (lv&&lv.start?'<span>'+day(lv.start)+', '+clock(lv.start)+' to '+clock(lv.end)+'</span>':'')+'<a href="#stats">Shipments of this live</a></div>';
  if(d.notice)h+='<div class="msg">'+esc(d.notice)+'</div>';
  h+='<div class="g top">'+box('Sold',usd(S.cents,1),sub(plural(S.orders,'order')));
  var f='';
  if(tt)[['commission','TikTok commission'],['creators','Creators'],['promos','TikTok promotions'],['ads','Ads'],['other','Other fees']].forEach(function(x){if(L[x[0]])f+=row(x[1]+(L.sales>0?' ('+(-100*L[x[0]]/L.sales).toFixed(1)+'%)':''),usd(-L[x[0]]));});
  if(m&&!tt)h+=box('Commission, shipping and giveaways',usd(-L.other,1),sub('Whatnot gives one figure for all three'+share(-L.other,L.sales)));
  else h+=box('Commissions and fees',tt?usd(fees,1):null,tt?sub((O.missing?'Covers '+num(all-O.missing)+' of '+num(all)+' orders':!O.estimated?'Final for all '+plural(all,'order'):O.settled?'Final for '+num(O.settled)+' of '+num(all)+' orders, the rest is TikTok\u2019s estimate':'TikTok\u2019s estimate for all '+plural(all,'order'))+share(fees,L.sales))+f:'');
  var cust=tt?L.cust_ship:S.cust_ship,we=-L.shipping;
  h+='<div class="b"><div class="l">Shipping</div><div class="v'+(!tt||K==='none'?' none">Label cost not known yet':'">'+usd(m.label.cents,1))+'</div>'+
     (tt&&K!=='all'?sub(K==='none'?'TikTok charges it after delivery':'Labels so far. Still missing for '+plural(m.label.waiting,'order')):'')+
     row('Customers paid',usd(cust))+(K==='all'?we<0?row('Left over for us',usd(-we)):row('We paid',usd(we)):row('We paid','Not known yet'))+'</div>';
  function worth(c,none,n){return none===n?'amount not in the file':usd(c)+(none?', '+num(none)+' without an amount':'');}
  h+=box('Cancellations',num(S.cancelled_orders),sub((S.cancelled_orders?worth(S.cancelled_cents,S.cancelled_no_amount,S.cancelled_orders)+' · ':'')+(S.orders+S.cancelled_orders?(100*S.cancelled_orders/(S.orders+S.cancelled_orders)).toFixed(1).replace('.0','')+'% of paid orders':'No paid orders'))+
     (S.unpaid_orders?row('Never paid',num(S.unpaid_orders))+sub(worth(S.unpaid_cents,S.unpaid_no_amount,S.unpaid_orders)+' · not sales, not counted above'):''))+'</div>';
  function prog(l,p,n){return row(l,p==null?'\u2013':p+'%')+'<div class="bar"><i style="width:'+(p||0)+'%"></i></div>'+sub(num(n)+' of '+boxes(B.boxes));}
  var pk=d.pick,pa=d.pack,wn=d.platform==='whatnot';
  function timed(l,x,who){return row(l,x?dur(x.sec):'Not recorded')+(x?sub((x.sec_per_box?each(x.sec_per_box)+' a box · ':'')+who):'');}
  h+='<div class="g">';
  h+='<div class="b two"><div class="l">Picking and packing now</div>'+prog('Picked',B.pct_picked,B.picked)+prog('Packed',B.pct_packed,B.packed)+'</div>';
  h+=box('Live length',lv?dur(lv.sec):null,lv?sub(lv.source==='sales'?'First to last sale, without breaks over 45 minutes':lv.source==='tiktok'?'From TikTok':'From Whatnot'):'');
  h+='<div class="b two"><div class="l">Net working time</div>'+timed('Packing',pa,pa?plural(pa.packers,'packer'):'')+timed('Picking',pk,pk?plural(pk.pickers,'picker'):'')+'</div>';
  if(tt||!wn)h+=box('In TikTok\u2019s reserve',tt&&m.reserve>=0?usd(m.reserve,1):null,tt&&m.reserve>=0?sub(m.reserve>0?(m.reserve_to?'Released '+(day(m.reserve_from)===day(m.reserve_to)?day(m.reserve_to):day(m.reserve_from)+' to '+day(m.reserve_to)):'No release date given')+share(m.reserve,L.sales):m.orders.estimated?'TikTok sets it when orders settle':'Nothing held now'):'');
  h+='</div>';
  var C=d.cost,X=C.missing,pc=C.units?Math.floor(100*C.known/C.units):0;
  if(C.units){
    h+='<div class="where cost"><div><h3>Product cost</h3><div class="v'+(C.known?'">'+usd(C.cents,1):' none">Not known yet')+'</div>'+
       sub(C.known?(C.known<C.units?'So far':'All units')+(C.sold_cents>0?' · '+Math.round(100*C.cents/C.sold_cents)+'% of what '+(C.known<C.units?'these units':'they')+' sold for':''):'It fills in as the live is picked')+
       '<div class="bar"><i style="width:'+pc+'%"></i></div>'+sub(num(C.known)+' of '+plural(C.units,'unit')+' have a cost · '+pc+'%')+'</div><div><h3>Units without a cost</h3>'+
       ([['unpicked','Not picked yet'],['unscanned','Picked without scanning the product'],['photo','Photo taken, product not named yet'],['no_cost','Product has no cost in Inventory'],['wrong','Cost in Inventory is above the retail price']]
         .map(function(x){return X[x[0]]?row(x[1],num(X[x[0]])):'';}).join('')||'<div class="note">None. Every unit has a cost.</div>')+'</div></div>';
  }
  if(d.parts.length)h+='<div class="b parts"><div class="l">Parts of this live</div><div class="tw"><table><thead><tr><th>Part</th><th>Sold</th><th>Orders</th><th>Cancelled</th><th>Never paid</th><th>On air</th><th>Length</th></tr></thead><tbody>'+
    d.parts.map(function(p){return '<tr><th scope="row">'+esc(p.name)+'</th><td>'+[usd(p.cents),num(p.orders),num(p.cancelled_orders),num(p.unpaid_orders),p.start?clock(p.start)+' to '+clock(p.end):'\u2013',p.sec?dur(p.sec):'\u2013'].join('</td><td>')+'</td></tr>';}).join('')+'</tbody></table></div></div>';
  if(m){
    h+='<div class="where"><div><h3>What is left</h3>';
    if(tt){
      h+=row('Sales',usd(L.sales))+(L.refunds?row('Refunds',usd(L.refunds)):'')+row('Commissions and fees',usd(-fees))+(L.cust_ship?row('Customers paid for shipping',usd(L.cust_ship)):'')+row('Shipping labels'+(K==='some'?' so far':''),K==='none'?'Not known yet':usd(-m.label.cents))+(L.adjust?row('Other charges and credits',usd(L.adjust)):'');
    }else h+=row('Sales',usd(L.sales))+row('Commission, shipping and giveaways',usd(L.other));
    h+='<div class="r sum"><span>'+(tt&&K!=='all'?'Left before '+(K==='some'?'the other ':'')+'shipping labels':'Left after '+(tt?'TikTok':'Whatnot'))+'</span><b>'+usd(m.left)+'</b></div>';
    var p=d.profit;
    if(p&&C.known){
      h+=row('Product cost'+(p.missing_units?', for '+num(C.known)+' of '+num(C.units)+' units':''),usd(-C.cents));
      h+='<div class="r sum"><span>'+(p.at_most?'Profit, at most':p.final?'Profit':'Profit so far')+'</span><b>'+usd(p.cents)+'</b></div>';
      h+='<div class="note">'+(p.missing_units?plural(p.missing_units,'unit')+' sold here '+(p.missing_units===1?'has':'have')+' no cost in Inventory yet, so the real profit is lower. ':'')+(tt&&K!=='all'?'Shipping labels come off it too. ':'')+'Before wages and packaging.</div>';
    }else if(tt&&m.partial)h+='<div class="note">Profit shows once TikTok has figures for nearly all of this live\u2019s orders.</div>';
    else h+='<div class="note">Profit needs product costs: none of the units sold here has a cost in Inventory yet.</div>';
    h+='</div><div><h3>Where that money is</h3>';
    if(tt){
      var seg=[['paid','Sent to your bank','bank'],['onway','On its way to your bank','way'],['reserve','Held in TikTok\u2019s reserve','res'],['estimate','Not settled yet, TikTok\u2019s estimate','estm']];
      if(seg.every(function(s){return m[s[0]]>=0;})&&m.left>0)
        h+='<div class="strip" aria-hidden="true">'+seg.map(function(s){return m[s[0]]>0?'<i class="'+s[2]+'" style="flex:'+m[s[0]]+' 1 0"></i>':'';}).join('')+'</div>';
      h+=seg.map(function(s){return row(s[1],usd(m[s[0]]),s[2]);}).join('');
      var o=m.orders;
      h+='<div class="note">'+plural(o.settled,'order')+' settled, '+num(o.estimated)+' estimated'+(o.missing?', '+num(o.missing)+' not in TikTok\u2019s figures yet':'')+'.</div>';
    }else h+='<div class="note">Whatnot gives an estimate of earnings for each show. It does not say how much of it was already paid out.</div>';
    h+='</div></div>';
  }
  var x='',work=(pk?pk.sec:0)+(pa?pa.sec:0);
  if(lv&&lv.sec>=900){
    if(pk&&pa)x+=row('Picking and packing per hour of live',dur(work/(lv.sec/3600)));
    x+=row('Sales per hour of live',usd(S.cents/(lv.sec/3600)));
    if(m&&(!tt||K==='all'&&!m.partial))x+=row('Left after '+(tt?'TikTok':'Whatnot')+' per hour of live',usd(m.left/(lv.sec/3600)));
  }
  if(d.last_box_after!=null)x+=row('From the end of the live to the last box',dur(d.last_box_after));
  x+=row('Returns logged',num(d.returns));
  h+='<details><summary>More about this live</summary><div class="more">'+x+'</div></details>';
  h+='<details><summary>How this is counted</summary><p>Sold leaves out cancelled orders. An order the buyer never paid for is not a sale and not a cancellation, so it has its own line. TikTok\u2019s fees, shipping and payouts are added up from every order of this live. They are estimates until TikTok settles the order, some days after delivery, and final after that.</p>'+
     '<p>Bank payouts mix several lives. \u201cSent to your bank\u201d is this live\u2019s share of the payouts TikTok marked as paid.</p>'+
     '<p>Net picking and packing time adds up everyone\u2019s working time on this live\u2019s boxes, without breaks longer than 10 minutes. It is the same rule as the Packing Pace screen.</p>'+
     '<p>Product cost uses the product each sticker was scanned to and its cost from your supplier invoices, averaged when it was bought at different prices. Cancelled units are left out, and a bundle counts all its products. It updates by itself as picking goes on and invoices come in.</p>'+
     '<p>Ads and shop charges that TikTok doesn\u2019t tie to an order belong to no live, so they are not here.</p></details>';
  out.innerHTML=h;
}
fetch('/api/show-money?show='+encodeURIComponent(show)).then(function(r){return r.json();}).then(function(d){
  if(!d.ok)throw 0;draw(d);
}).catch(function(){out.innerHTML='<div class="msg">This live\u2019s numbers could not be loaded. Reload the page to try again. The shipment list below still works.</div>';});
})();
</script>
'''
