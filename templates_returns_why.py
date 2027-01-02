"""The "Analytics" tab of the Returns screen: what the returns are about, and how often things come back. Joined into RETURNS_HTML in templates.py."""

WHY_CSS = r'''
.ykpi{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-bottom:12px}.ykpi .card{margin:0;padding:13px 15px}.ykpi b{display:block;font-size:24px;font-weight:900;line-height:1.25;overflow-wrap:anywhere}.ykpi .l{font-size:12.5px;font-weight:700;color:#4b5563}.ykpi .s{font-size:12px;color:#6b7280}
.ycard h2{font-size:16px;margin:0 0 2px}.ycard .s{font-size:12.5px;color:#6b7280;margin-bottom:10px}
.ybar{display:grid;grid-template-columns:minmax(120px,34%) 1fr 92px;gap:10px;align-items:center;width:100%;border:0;background:none;font:inherit;text-align:left;padding:6px 4px;border-radius:9px;cursor:pointer;color:inherit}.ybar:hover{background:#faf8ff}.ybar:focus-visible{outline:2px solid #6366f1}
.ybar .n{font-size:13.5px;font-weight:700;overflow-wrap:anywhere}.ytr{height:14px;position:relative}.ytr i{position:absolute;left:0;top:0;bottom:0;border-radius:0 4px 4px 0;background:#4f46e5;min-width:2px}.ybar.off .ytr i{background:#c7cad6}.ybar .v{font-size:13px;text-align:right;white-space:nowrap}
.ywk{display:flex;gap:2px;align-items:flex-end;height:130px;border-bottom:1px solid #d1d5db}.ywk div{flex:1;height:100%;display:flex;flex-direction:column;justify-content:flex-end;align-items:center;min-width:0;position:relative}.ywk i{width:100%;max-width:46px;background:#4f46e5;border-radius:4px 4px 0 0;display:block}.ywk .pt i{background:#a5a9f0}
.ywk span{font-size:11.5px;font-weight:700;color:#374151;margin-bottom:2px}.ywk div:hover i{filter:brightness(.88)}.ywk div:hover::after,.ywk div:focus-visible::after{content:attr(data-t);position:absolute;bottom:100%;left:50%;transform:translateX(-50%);background:#111827;color:#fff;font-size:12px;font-weight:600;padding:6px 9px;border-radius:8px;white-space:nowrap;z-index:5;pointer-events:none}.ywk div:first-child:hover::after{left:0;transform:none}.ywk div:last-child:hover::after{left:auto;right:0;transform:none}
.ywl{display:flex;gap:2px;font-size:11px;color:#6b7280;margin-top:4px}.ywl span{flex:1;text-align:center;min-width:0;white-space:nowrap}
.yt td{vertical-align:top;font-size:13.5px}.yt .r{white-space:nowrap;width:120px}.yt .r .ytr{height:6px;margin-top:5px}.yt .few{color:#6b7280;font-weight:600;font-size:12.5px}.yt .nm{font-weight:700;overflow-wrap:anywhere}
.ynote{background:#fffbeb;border:1px solid #fde68a;color:#92400e;border-radius:12px;padding:10px 13px;font-size:13.5px;font-weight:600;margin-bottom:12px}
@media(max-width:700px){.ykpi{grid-template-columns:1fr 1fr}.ybar{grid-template-columns:1fr 84px}.ybar .ytr{grid-column:1/-1;grid-row:2}.yt thead{display:none}.yt,.yt tbody{display:block}.yt tr{display:block;border-bottom:1px solid #f0edf6;padding:7px 0}.yt td{display:block;border:0;padding:2px 8px}.ywl span:nth-child(even){visibility:hidden}}
'''

WHY_VIEW = r'''
  <div id="vWhy" class="hidden">
    <div class="chips" id="yDays"></div>
    <div id="yBody"><div class="muted" style="padding:14px">Loading…</div></div>
  </div>
'''

WHY_JS = r'''
// ---- WHY THEY COME BACK ----
var YD=30,YR='',YALL={},YN=0;
function pct(v){return v==null?'—':(v>=10?Math.round(v):v)+'%';}
function bucks(v,cur){return (cur==='USD'||!cur?'$':cur+' ')+Math.round(v||0).toLocaleString('en-US');}
function loadWhy(){
  document.getElementById('yDays').innerHTML=[30,60,90].map(function(d){return '<button class="chip'+(d===YD?' on':'')+'" data-d="'+d+'">Last '+d+' days</button>'}).join('')+(YR?'<button class="chip on" id="yOff">Only: '+esc(YR)+' ✕</button>':'');
  document.querySelectorAll('#yDays [data-d]').forEach(function(b){b.onclick=function(){YD=+this.getAttribute('data-d');loadWhy();};});
  var o=document.getElementById('yOff'); if(o)o.onclick=function(){YR='';loadWhy();};
  var n=++YN; fetch('/api/returns/why?days='+YD+'&reason='+encodeURIComponent(YR)).then(function(r){return r.json()}).then(function(d){if(n!==YN)return; if(!d.ok){document.getElementById('yBody').textContent=d.error||'Failed';return;} drawWhy(d);})
    .catch(function(){if(n===YN)document.getElementById('yBody').textContent='No connection. Press the tab again.';});
}
function drawWhy(d){
  var b=document.getElementById('yBody'),h='';
  if(!d.ready){b.innerHTML='<div class="card">'+(d.read_on?'TikTok\'s returns of the last 90 days are being read for the first time. This takes a few minutes.':'Reading returns from TikTok is switched off. An admin can switch it on under On the way.')+'</div>';return;}
  var top=d.reasons[0],cur=d.currency,card=function(l,v,s){return '<div class="card"><div class="l">'+l+'</div><b>'+v+'</b><div class="s">'+s+'</div></div>'};
  h+='<div class="ykpi">'+card('Returns asked for',d.n.toLocaleString('en-US'),d.sent_back+' sent back, '+d.refund_only+' refund only')+
    card('Share of the boxes packed',pct(d.rate),d.came.toLocaleString('en-US')+' of '+d.packed.toLocaleString('en-US')+' boxes so far')+
    card('Refunded',bucks(d.refunded,cur),bucks(d.open,cur)+' more still open')+
    card(YR?'Chosen reason':'Main reason',esc(YR||(top?top.reason:'—')),YR?'everything below is about it':top?pct(top.share)+' of the returns':'')+'</div>';
  if(!d.reasons.length){b.innerHTML=h+'<div class="card">No returns in these days.</div>';return;}
  var mx=d.reasons[0].n;
  h+='<div class="card ycard"><h2>Why they come back</h2><div class="s">What the buyer chose at TikTok. Press a reason to see everything below for it alone.'+(d.left_out?' '+d.left_out+' cancelled or rejected requests are not counted.':'')+'</div>'+
    d.reasons.map(function(r,i){return '<button class="ybar'+(YR&&YR!==r.reason?' off':'')+'" data-r="'+i+'" aria-pressed="'+(YR===r.reason)+'" title="'+esc(r.reason+': '+r.n+' returns, '+bucks(r.money,cur))+'"><span class="n">'+esc(r.reason)+'</span><span class="ytr"><i style="width:'+(100*r.n/mx)+'%"></i></span><span class="v"><b>'+r.n+'</b> · '+pct(r.share)+'</span></button>'}).join('')+'</div>';
  var wm=Math.max.apply(null,d.weeks.map(function(w){return w.n}).concat([1])),lab=function(w){var p=w.split('-');return new Date(+p[0],+p[1]-1,+p[2]).toLocaleDateString(undefined,{month:'short',day:'numeric'})};
  h+='<div class="card ycard"><h2>Week by week</h2><div class="s">By the day the buyer asked. Lighter: only a part of that week is counted.</div><div class="ywk">'+
    d.weeks.map(function(w){return '<div class="'+(w.part?'pt':'')+'" tabindex="0" data-t="Week of '+esc(lab(w.week))+': '+w.n+(w.part?', part of the week':'')+'"><span>'+w.n+'</span><i style="height:'+(100*w.n/wm*0.84)+'%"></i></div>'}).join('')+'</div><div class="ywl">'+d.weeks.map(function(w){return '<span>'+esc(lab(w.week))+'</span>'}).join('')+'</div></div>';
  h+='<div class="ynote">The shares below are out of what was packed in these days. Boxes packed lately can still come back, so their share is still growing.</div>';
  h+=ytable('products','What comes back','Units with a return or refund request, out of the units packed.'+(d.unmatched?' '+d.unmatched+' returned items could not be matched to their order.':''),'units',d.products,d)+ytable('lives','By live','Boxes with a return or refund request, out of the boxes packed from that live.','boxes',d.lives,d);
  if(d.pickers)h+=ytable('pickers','By picker','Boxes with a return or refund request, out of the boxes this person picked. Only an admin sees this. The reason matters: a changed mind is not the picker\'s doing.','boxes',d.pickers,d)+ytable('packers','By packer','Boxes with a return or refund request, out of the boxes this person packed. Only an admin sees this.','boxes',d.packers,d);
  b.innerHTML=h;
  b.querySelectorAll('.ybar').forEach(function(x){x.onclick=function(){var r=d.reasons[+this.getAttribute('data-r')].reason;YR=YR===r?'':r;loadWhy();};});
  b.querySelectorAll('[data-all]').forEach(function(x){x.onclick=function(){YALL[this.getAttribute('data-all')]=1;drawWhy(d);};});
}
function ytable(key,t,s,unit,rows,d){
  var cut=YALL[key]?rows.length:10,mx=Math.max.apply(null,rows.filter(function(r){return !r.few}).map(function(r){return r.rate}).concat([.1]));
  return '<div class="card ycard"><h2>'+t+'</h2><div class="s">'+s+'</div>'+(rows.length?'<table class="yt"><thead><tr><th>'+(key==='products'?'Product':key==='lives'?'Live':'Name')+'</th><th>Share</th><th>Returns</th><th>Main reason</th></tr></thead><tbody>'+
    rows.slice(0,cut).map(function(r){return '<tr><td class="nm">'+esc(r.name)+'</td><td class="r">'+(r.few?'<span class="few">Too few to judge</span>':'<b>'+pct(r.rate)+'</b><div class="ytr"><i style="width:'+(100*r.rate/mx)+'%"></i></div>')+'</td><td style="white-space:nowrap">'+r.n+' of '+r.of.toLocaleString('en-US')+' '+unit+'</td><td class="muted">'+(d.reasons.length>1&&!YR?esc(r.why)+' ('+r.why_n+')':esc(r.why))+'</td></tr>'}).join('')+'</tbody></table>'+
    (rows.length>cut?'<button class="chip" data-all="'+key+'" style="margin-top:8px">Show all '+rows.length+'</button>':''):'<div class="muted" style="font-size:13.5px">Nothing came back.</div>')+'</div>';
}
'''
