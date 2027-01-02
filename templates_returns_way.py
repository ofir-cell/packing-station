# The TikTok part of the Returns screen: the "On the way" tab, the return's details on a case, and our answer to TikTok.
# Joined into RETURNS_HTML in templates.py, so check_js.py reads it too. Wired to:
#   GET  /api/returns/on-the-way?filter=&q=      POST /api/returns/tiktok-switch, /tiktok-refresh
#   POST /api/returns/<id>/link, /items/<id>/product, /answer-tiktok      GET /api/returns/<id>/buyer-photos, /reject-reasons
WAY_CSS = r'''
.wbar{display:flex;gap:10px;align-items:center;flex-wrap:wrap;font-size:13px;margin-bottom:10px;color:#4b5563}
.wbar .chip{padding:6px 11px;font-size:12.5px}
.sw{display:flex;gap:10px;align-items:center;justify-content:space-between;border:1px solid var(--border,#e4e7ec);border-radius:12px;padding:9px 13px;background:#fff;font-size:13px;margin-bottom:8px}
.sw b{display:block;font-size:13.5px}.sw.on{border-color:#a7f3d0;background:#f0fdf4}
.wtab td{vertical-align:top}.wtab .im{width:44px;height:44px;border-radius:9px;object-fit:cover;background:#f0edf6;display:block}
.wtab .nm{font-weight:700;max-width:270px}.wtab .sm{font-size:12px;color:#6b7280}
.dl{font-weight:800;white-space:nowrap}.dl.red{color:#b91c1c}.dl.amb{color:#b45309}
.tg{display:inline-block;font-size:11px;font-weight:800;border-radius:20px;padding:2px 9px;white-space:nowrap;background:#e0e7ff;color:#3730a3}
.tg.late{background:#fee2e2;color:#b91c1c}.tg.answer{background:#fef3c7;color:#92400e}.tg.refunded{background:#dcfce7;color:#166534}.tg.label{background:#f1f5f9;color:#475569}
.block.tt{border-color:#fde68a;background:#fffdf5}.block.tt h3{color:#92400e}
.ttact{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}
.ttact button{flex:1;min-width:170px;padding:12px;border-radius:12px;font-weight:800;font-size:14px;cursor:pointer;border:1.5px solid #a7f3d0;background:#ecfdf5;color:#166534}
.ttact button.no{border-color:#fecaca;background:#fef2f2;color:#b91c1c}.ttact button:disabled{opacity:.5;cursor:not-allowed}
.veil{position:fixed;inset:0;background:rgba(17,24,39,.5);display:flex;align-items:center;justify-content:center;z-index:5000;padding:16px}#toast,.toast{z-index:5001!important}
.dlg{background:#fff;border-radius:18px;padding:20px;max-width:440px;width:100%;max-height:90vh;overflow:auto;box-sizing:border-box}
.dlg h2{font-size:18px;margin:0 0 10px}.dlg .amt{font-size:28px;font-weight:900;margin:8px 0}
.dlg select,.dlg textarea{width:100%;box-sizing:border-box;border:1.5px solid var(--border,#e4e7ec);border-radius:10px;padding:10px;font:inherit;font-size:14px;margin:4px 0 10px}
.dlg .row2{display:flex;gap:8px;margin-top:12px}.dlg .row2 button{flex:1;padding:13px;border-radius:12px;font-weight:800;font-size:14px;cursor:pointer;border:1.5px solid var(--border,#e4e7ec);background:#fff}
.dlg .row2 .go{background:#166534;color:#fff;border-color:#166534}.dlg .row2 .go.bad{background:#b91c1c;border-color:#b91c1c}.dlg .row2 button:disabled{opacity:.5}
.prod{font-size:12px;color:#166534;font-weight:700}.prod.q{color:#b45309}
.prodscan{display:flex;gap:6px;margin-top:4px}.prodscan input{border:1.5px solid var(--border,#e4e7ec);border-radius:9px;padding:6px 8px;font-size:12.5px;width:170px}
.wtab tbody tr[data-i]{cursor:pointer}.wtab tbody tr[data-i]:hover td{background:#faf8ff}.wtab tbody tr[data-i]:focus{outline:2px solid #6366f1;outline-offset:-2px}
.trk{color:#4338ca;font-weight:700;text-decoration:none;white-space:nowrap}.trk:hover{text-decoration:underline}
.nt{font-size:12px;color:#92400e;background:#fffbeb;border-radius:8px;padding:3px 8px;margin-top:4px;max-width:270px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;box-sizing:border-box}
.dlg.wide{max-width:760px;padding:0}.dlg .hd .im{width:54px;height:54px;border-radius:10px;object-fit:cover;background:#f0edf6;flex:0 0 auto}.dlg .hd>div{min-width:0;overflow-wrap:anywhere}.dlg.wide .kv{gap:10px}.dlg.wide .kv span{overflow-wrap:anywhere}.dlg.wide .trk{white-space:normal}.dlg textarea{max-width:100%;box-sizing:border-box}.dlg .hd{position:sticky;top:0;background:#fff;border-bottom:1px solid var(--border,#e4e7ec);padding:16px 20px;display:flex;gap:12px;align-items:flex-start;z-index:1;border-radius:18px 18px 0 0}
.dlg .hd h2{margin:0;font-size:17px}.dlg .x{margin-left:auto;border:0;background:#f3f4f6;border-radius:10px;min-width:44px;height:44px;font-size:18px;cursor:pointer}.dlg .bd{padding:4px 20px 20px}
.dlg h3{font-size:12px;text-transform:uppercase;letter-spacing:.5px;color:#6b7280;margin:18px 0 8px}
.two{display:grid;grid-template-columns:1fr 1fr;gap:0 24px}.who{display:grid;grid-template-columns:1fr 1fr;gap:10px}.who div{background:#f9fafb;border-radius:12px;padding:10px 13px;font-size:13px;color:#6b7280}.who b{display:block;font-size:15px;color:#111827}
.bx{display:flex;gap:11px;padding:10px;border:1px solid var(--border,#e4e7ec);border-radius:12px;margin-bottom:7px;font-size:13.5px}.bx.back{border-color:#fca5a5;background:#fef2f2}.bx.off{opacity:.55}
.bx img,.bx .im{width:58px;height:58px;border-radius:9px;object-fit:cover;background:#f0edf6;flex:0 0 auto}.bx .g{flex:1;min-width:0}.bx .p{font-weight:700}.bx .miss{color:#b45309;font-weight:700}
.dlg video{width:100%;max-height:420px;border-radius:12px;background:#111}.gap{background:#fffbeb;border:1px solid #fde68a;color:#92400e;border-radius:12px;padding:10px 13px;font-size:13.5px;font-weight:600}
.nrow{border-left:3px solid #fcd34d;padding:2px 0 2px 10px;margin:8px 0;font-size:13.5px;white-space:pre-wrap;overflow-wrap:anywhere}.nrow span{display:block;font-size:12px;color:#6b7280}
@media(max-width:700px){.two{grid-template-columns:1fr}}
@media(max-width:700px){.wtab,.wtab tbody{display:block}.wtab thead{display:none}.wtab tr{display:block;border-bottom:1px solid #f0edf6;padding:8px 0}.wtab td{display:block;border:0;padding:3px 8px}}
'''

WAY_VIEW = r'''
  <div id="vWay" class="hidden">
    <div id="wSwitch"></div>
    <div class="wbar" id="wState"></div>
    <div id="wPick" class="hidden" style="background:#eef2ff;border:1px solid #c7d2fe;border-radius:12px;padding:10px 13px;font-size:13.5px;font-weight:700;margin-bottom:10px"></div>
    <div class="chips" id="wChips"></div>
    <div class="filters"><input id="wSearch" placeholder="Search item / order / tracking" aria-label="Search returns on the way" style="flex:1;min-width:200px"></div>
    <div class="card" style="padding:4px 8px;overflow-x:auto"><table class="wtab"><thead><tr><th></th><th>Item</th><th>Order</th><th>Why</th><th>Mailed by</th><th class="wMoney">Refund</th><th>Answer by</th><th></th></tr></thead><tbody id="wRows"></tbody></table></div>
    <div class="muted" id="wMore" style="font-size:12.5px"></div>
  </div>
'''

WAY_JS = r'''
// ---- ON THE WAY (TikTok) ----
var WF='',WPICK=null,WT=0,WD=null;
function post(u,b){return fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b||{})}).then(function(r){return r.json().catch(function(){return {ok:false,error:'That did not work ('+r.status+')'};});});}
function when(t){return t?new Date(t*1000).toLocaleDateString(undefined,{month:'short',day:'numeric'}):'';}
function cash(v,cur){return v==null?'':(cur==='USD'||!cur?'$':cur+' ')+Number(v).toFixed(2);}
function dueBy(t){if(!t)return '';var h=(t*1000-Date.now())/3600000,d=new Date(t*1000).toLocaleString(undefined,{weekday:'short',month:'short',day:'numeric',hour:'numeric',minute:'2-digit'});
  return '<span class="dl '+(h<24?'red':h<48?'amb':'')+'" title="'+esc(d)+'">'+(h<0?'time is up':h<48?Math.max(1,Math.round(h))+' h left':Math.round(h/24)+' days left')+'</span><div class="sm">'+esc(d)+'</div>';}
function pic(u){return /^https:\/\//.test(u||'')?'<img class="im" loading="lazy" referrerpolicy="no-referrer" alt="" src="'+esc(u)+'">':'<span class="im"></span>';}
var WG=[['','All'],['answer','Received, answer TikTok'],['check','Answer within 48 hours'],['transit','On the way'],['label','Not mailed yet'],['late','Late'],['refunded','Refunded, box not seen here'],['archive','Archive']];
var WTAG={answer:'Received',check:'Answer soon',transit:'On the way',label:'Not mailed yet',refunded:'Refunded, box not seen here',done:'Closed'};
// The carrier's own page for a parcel. No link when we don't know whose number it is.
function trackUrl(t,by){t=String(t||'').replace(/\s/g,'');by=String(by||'').toUpperCase();var e=encodeURIComponent(t);if(!t)return '';
  if(/^1Z/i.test(t)||/\bUPS\b/.test(by))return 'https://www.ups.com/track?loc=en_US&tracknum='+e;
  if(/FEDEX/.test(by))return 'https://www.fedex.com/fedextrack/?trknbr='+e;
  if(/USPS|POSTAL/.test(by)||(!by&&/^(9[1-5]\d{18,24}|420\d{5,9}9[1-5]\d{18,20})$/.test(t)))return 'https://tools.usps.com/go/TrackConfirmAction?tLabels='+e;
  return '';}
function trkLink(t,by,full){if(!t)return '';var u=trackUrl(t,by),n=/^https:\/\/tools\.usps/.test(u)?'USPS':(by||''),s=esc(n)+(n?' ':'')+(full?esc(t):'…'+esc(t.slice(-6)));
  return u?'<a class="trk" href="'+esc(u)+'" target="_blank" rel="noopener noreferrer" title="See where the parcel is">'+s+' ↗</a>':s;}
function loadWay(){
  clearTimeout(WT);
  fetch('/api/returns/on-the-way?filter='+encodeURIComponent(WF)+'&q='+encodeURIComponent(document.getElementById('wSearch').value.trim())).then(function(r){return r.json()}).then(drawWay).catch(function(){document.getElementById('wRows').innerHTML='<tr><td colspan="8" class="muted" style="padding:14px">No connection. Try again.</td></tr>';});
}
function drawWay(d){
  WD=d; if(!d.ok){toast(d.error||'Failed');return;}
  document.getElementById('wSwitch').innerHTML=d.admin?
    swRow('read',d.read_on,'Returns from TikTok','Shows approved returns on their way back. Sends TikTok nothing.')+
    swRow('send',d.send_on,'Approve and Reject buttons','Lets an admin or a manager answer TikTok about a box that was received. An approval refunds the buyer.'):'';
  document.querySelectorAll('#wSwitch button').forEach(function(b){b.onclick=function(){var k=this.getAttribute('data-k'),on=this.getAttribute('data-on')==='1',q={};
    if(k==='send'&&on&&!confirm('Switch on the Approve and Reject buttons? From then on an approval here makes TikTok refund the buyer, and it can\'t be taken back.'))return;
    q[k]=on;post('/api/returns/tiktok-switch',q).then(function(x){if(!x.ok)toast(x.error||'Failed');loadWay();});};});
  document.getElementById('wState').innerHTML=!d.read_on?'<span>Reading returns from TikTok is switched off'+(d.admin?'.':'. An admin can switch it on here.')+'</span>':
    d.paused?'<span>TikTok is paused here, so this list is not updated.</span>':
    (d.error?'<span style="color:#b91c1c;font-weight:700">The last look at TikTok did not work: '+esc(d.error)+'</span>':'<span>'+(d.busy?'Looking at TikTok now…':d.at?'Up to date, '+new Date(d.at*1000).toLocaleTimeString(undefined,{hour:'numeric',minute:'2-digit'}):'Not read yet')+'</span>')+
    (d.money&&!d.busy?'<button class="chip" id="wNow">↻ Look now</button>':'');
  var n=document.getElementById('wNow'); if(n)n.onclick=function(){post('/api/returns/tiktok-refresh').then(function(x){if(!x.ok)toast(x.error);loadWay();});};
  document.getElementById('wChips').innerHTML=WG.map(function(g){return '<button class="chip'+(WF===g[0]?' on':'')+'" data-g="'+g[0]+'">'+g[1]+' '+(d.counts[g[0]||'all']||0)+'</button>';}).join('');
  document.querySelectorAll('#wChips .chip').forEach(function(b){b.onclick=function(){WF=this.getAttribute('data-g');loadWay();};});
  var p=document.getElementById('wPick'); p.classList.toggle('hidden',!WPICK); if(WPICK){p.innerHTML='Which of these is in the box of case #'+WPICK+'? <button class="chip" id="wStop" style="margin-left:8px">Cancel</button>';document.getElementById('wStop').onclick=function(){WPICK=null;loadWay();};}
  document.querySelectorAll('.wMoney').forEach(function(x){x.style.display=d.money?'':'none'});
  document.getElementById('wRows').innerHTML=d.rows.length?d.rows.map(function(r,i){
    var a=r.items[0]||{},more=r.items.length>1?' <span class="sm">+'+(r.items.length-1)+' more</span>':'';
    var act=WPICK?(r.case_id?'':'<button class="chip" data-pick="'+i+'">This one</button>'):r.case_id?'<button class="chip" data-open="'+(+r.case_id)+'">Open case</button>':WF==='archive'?'':'<button class="chip" data-here="'+i+'">Box is here</button>';
    return '<tr data-i="'+i+'" tabindex="0" aria-label="Open this return"><td>'+pic(a.image)+'</td><td><div class="nm">'+esc(a.name||'—')+more+'</div><div class="sm">'+esc([a.variant,a.sku?'#'+a.sku:''].filter(Boolean).join(' · '))+'</div><span class="tg '+r.group+'">'+WTAG[r.group]+'</span>'+(r.late?' <span class="tg late">Late</span>':'')+(r.group==='done'?'<div class="sm">'+esc(r.says)+'</div>':'')+(r.notes?'<div class="nt" title="'+esc(r.note)+'">📝 '+(r.notes>1?r.notes+' · ':'')+esc(r.note)+'</div>':'')+'</td>'+
      '<td class="sm" style="white-space:nowrap">…'+esc(r.order_id.slice(-6))+'</td><td class="sm">'+esc(r.reason||'—')+'</td><td class="sm">'+(r.mailed_at?when(r.mailed_at):'—')+(r.tracking?'<br>'+trkLink(r.tracking,r.carrier):'')+'</td>'+
      (d.money?'<td><b>'+cash(r.refund,r.currency)+'</b></td>':'')+'<td>'+(dueBy(r.deadline)||'<span class="muted">—</span>')+'</td><td>'+act+'</td></tr>';
  }).join(''):'<tr><td colspan="8" class="muted" style="padding:14px">'+(d.read_on?'Nothing here':'Nothing to show while this is off')+'</td></tr>';
  document.getElementById('wMore').textContent=d.more?d.more+' more. Search to find one.':'';
  document.querySelectorAll('#wRows [data-open]').forEach(function(b){b.onclick=function(){openCase(+this.getAttribute('data-open'));};});
  document.querySelectorAll('#wRows [data-here]').forEach(function(b){b.onclick=function(){var r=d.rows[+this.getAttribute('data-here')];
    if(!confirm('Receive this box without scanning it? Only if it is in your hands.'))return; document.getElementById('tabRec').click(); receive(r.tracking||r.return_id);};});
  document.querySelectorAll('#wRows [data-pick]').forEach(function(b){b.onclick=function(){var id=WPICK;post('/api/returns/'+id+'/link',{return_id:d.rows[+this.getAttribute('data-pick')].return_id}).then(function(x){
    if(!x.ok){toast(x.error||'Failed');return;} WPICK=null;document.getElementById('tabRec').click();CUR=id;loadRecCase(id);});};});
  document.querySelectorAll('#wRows tr[data-i]').forEach(function(x){var go=function(e){if(e.target.closest('button,a'))return;openRet(d.rows[+x.getAttribute('data-i')].return_id);};x.onclick=go;x.onkeydown=function(e){if(e.key==='Enter'&&e.target===x){e.preventDefault();go(e);}};});
  WT=setTimeout(function(){if(!document.getElementById('vWay').classList.contains('hidden'))loadWay();},d.busy?4000:60000);
}
function swRow(k,on,t,s){return '<div class="sw'+(on?' on':'')+'"><span><b>'+t+': '+(on?'on':'off')+'</b><span class="muted">'+s+'</span></span><button class="chip" data-k="'+k+'" data-on="'+(on?0:1)+'">'+(on?'Switch off':'Switch on')+'</button></div>';}
document.getElementById('wSearch').addEventListener('input',function(){clearTimeout(WT);WT=setTimeout(loadWay,300);});

// ---- ONE RETURN: the box we sent, its recording, who picked and packed it, and notes ----
function utc(s){if(!s)return '';s=String(s);var d=new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(s)?s:s.replace(' ','T')+'Z');return isNaN(d)?esc(s):d.toLocaleString(undefined,{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'});}
function at(t){return t?new Date(t*1000).toLocaleString(undefined,{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'}):'';}
function openRet(id){
  var v=document.createElement('div'),was=document.activeElement;v.className='veil';v.innerHTML='<div class="dlg wide" role="dialog" aria-modal="true" aria-label="Return"><div class="hd"><h2>Opening…</h2><button class="x" aria-label="Close">✕</button></div></div>';
  var shut=function(){document.removeEventListener('keydown',key);v.remove();if(was&&was.focus)was.focus();},key=function(e){if(e.key==='Escape')shut();};
  v.onclick=function(e){if(e.target===v)shut();};document.addEventListener('keydown',key);document.body.appendChild(v);v.querySelector('.x').onclick=shut;v.querySelector('.x').focus();
  var load=function(){fetch('/api/returns/tiktok/'+encodeURIComponent(id)).then(function(r){return r.json()}).then(function(d){
    if(!d.ok){v.querySelector('h2').textContent=d.error||'Failed';return;} drawRet(d);}).catch(function(){v.querySelector('h2').textContent='No connection. Close and try again.';});};
  function drawRet(d){
    var r=d.ret,b=d.box,a=r.items[0]||{},kv=function(k,x){return x?'<div class="kv"><span>'+k+'</span><span style="text-align:right;max-width:66%">'+x+'</span></div>':''};
    var h='<div class="hd">'+pic(a.image)+'<div><h2>'+esc(a.name||'Return')+'</h2><div class="muted" style="font-size:13px">'+esc([a.variant,a.sku?'#'+a.sku:'','order '+r.order_id].filter(Boolean).join(' · '))+'</div></div><button class="x" aria-label="Close">✕</button></div><div class="bd">';
    h+='<h3>The return</h3><div class="two"><div>'+kv('Status','<b>'+esc(r.says)+'</b>')+kv('Why','<b>'+esc(r.reason||'—')+'</b>')+(r.refund!=null?kv('Refund','<b>'+cash(r.refund,r.currency)+'</b>'):'')+'</div><div>'+
      kv('Coming back',r.tracking?trkLink(r.tracking,r.carrier,true):'No tracking yet')+(b?kv('Was sent',b.tracking?trkLink(b.tracking,'',true):'No tracking'):'')+(r.deadline?kv('Answer TikTok by',dueBy(r.deadline)):'')+
      (d.answer&&d.answer.state==='sent'?kv('Our answer',(d.answer.decision==='approve'?'Approved':'Rejected')+' by '+esc(d.answer.who)+', '+at(d.answer.at)):'')+(d.archived?kv('Archive',d.shelf_who&&d.shelf_at?'Moved by '+esc(d.shelf_who)+', '+at(d.shelf_at):'In the archive'):'')+'</div></div>';
    if(!b)h+='<h3>The box we sent</h3><div class="gap">This order was never loaded here, so its products, recording and people are not known.</div>';
    else{
      h+='<h3>Who handled it</h3><div class="who"><div>Picked by<b>'+esc(b.picked_by||b.pick_started_by||'Nobody is written down')+'</b>'+(b.picked_by?utc(b.picked_at):b.pick_started_by?'started, never finished':'')+'</div><div>Packed by<b>'+esc(b.packed_by||(d.videos[0]||{}).worker||'Nobody is written down')+'</b>'+(b.packed_at?utc(b.packed_at):'not marked as packed')+'</div></div>';
      var n=b.items.filter(function(i){return !i.cancelled}).length;
      h+='<h3>In the box · '+n+(n===1?' item':' items')+(b.live?' · '+esc(b.live):'')+(b.orders>1?' · '+b.orders+' orders in one parcel':'')+'</h3>'+
        (b.not_in_box?'<div class="gap" style="margin-bottom:8px">'+b.not_in_box+' returned item(s) could not be matched to a line in this box.</div>':'')+b.items.map(boxItem).join('');
      h+='<h3>Packing video</h3>'+videos(d);
    }
    h+='<h3>Notes</h3><div>'+(d.notes.length?d.notes.map(function(x){return '<div class="nrow"><span>'+esc(x.who||'—')+' · '+at(x.at)+'</span>'+esc(x.note)+'</div>'}).join(''):'<div class="muted" style="font-size:13.5px">No notes yet.</div>')+'</div>'+
      '<textarea class="newNote" rows="2" maxlength="2000" placeholder="Write a note" aria-label="Write a note" style="margin-top:10px"></textarea><button class="chip addNote">Save note</button>'+
      '<div class="row2">'+(r.case_id?'<button class="toCase">Open case #'+(+r.case_id)+'</button>':'')+(d.may_archive?'<button class="arch">'+(d.archived?'Bring back to the list':'Move to the archive')+'</button>':'')+'</div></div>';
    var typed=(v.querySelector('.newNote')||{}).value||''; v.querySelector('.dlg').innerHTML=h; var q=function(s){return v.querySelector(s)}; q('.newNote').value=typed; q('.x').onclick=shut; q('.x').focus();
    q('.addNote').onclick=function(){var x=this;x.disabled=true;post('/api/returns/tiktok/'+encodeURIComponent(id)+'/note',{note:q('.newNote').value}).then(function(z){x.disabled=false;if(!z.ok){toast(z.error||'Failed');return;}q('.newNote').value='';load();loadWay();}).catch(function(){x.disabled=false;toast('No connection. The note is not saved.');});};
    if(q('.toCase'))q('.toCase').onclick=function(){shut();openCase(r.case_id);};
    if(q('.arch'))q('.arch').onclick=function(){post('/api/returns/tiktok/'+encodeURIComponent(id)+'/archive',{on:!d.archived}).then(function(z){if(!z.ok){toast(z.error||'Failed');return;}toast(d.archived?'Back on the list':'Moved to the archive');shut();loadWay();}).catch(function(){toast('No connection');});};
    v.querySelectorAll('video').forEach(function(x){x.onerror=function(){x.outerHTML='<div class="gap">The recording could not be played. It may have been deleted.</div>';};});
  }
  load();
}
function boxItem(i){
  var w=i.how||{},by=w.who?' by '+esc(w.who)+(w.at?', '+utc(w.at):''):'';
  var how=i.cancelled?'Cancelled before it was sent':w.how==='scan'?'Barcode scanned'+by:w.how==='photo'?'Photographed, no barcode'+by:w.how==='skip'?'<span class="miss">Skipped without a barcode'+(i.photo?'':' or a photo')+'</span>'+by:w.how==='tick'?'<span class="miss">Ticked by hand, not scanned</span>'+by:i.picked?'<span class="miss">Marked as picked, no scan is written down</span>'+(i.picked_at?', '+utc(i.picked_at):''):'<span class="miss">Not marked as picked</span>';
  return '<div class="bx'+(i.back?' back':'')+(i.cancelled?' off':'')+'">'+(i.photo?'<img loading="lazy" referrerpolicy="no-referrer" alt="" src="'+esc(i.photo)+'">':'<span class="im"></span>')+'<div class="g"><div class="p">'+
    (i.products.length?i.products.map(function(p){return esc(p.name||p.sku)+(p.qty>1?' ×'+p.qty:'')}).join(' + '):'<span class="miss">Product not named yet</span>')+(i.qty>1?' · '+i.qty+' units':'')+'</div><div class="sm" style="font-size:12.5px;color:#6b7280">'+(i.sticker?'#'+esc(i.sticker)+' · ':'')+esc(i.name)+'</div><div style="font-size:12.5px;margin-top:2px">'+how+'</div></div>'+
    '<div>'+(i.back?'<span class="tg late">Returned'+(i.qty>1?' '+i.back+' of '+i.qty:'')+'</span>':i.other_order?'<span class="tg label">Other order</span>':'')+'</div></div>';
}
function videos(d){
  if(!d.videos.length)return '<div class="gap">No packing video was recorded for this box.</div>';
  return d.videos.map(function(x){var t=[x.worker?'Packed by '+x.worker:'',x.date+' '+x.time,x.seconds?x.seconds+'s':'',x.station].filter(Boolean).map(esc).join(' · ');
    return (x.url?'<video controls preload="metadata" src="'+esc(x.url)+'"></video>':'<div class="gap">'+(d.may_video?'The video was recorded, but the file is no longer there. Packing videos are deleted after about a month.':'The packing video is shown to the office only.')+'</div>')+'<div class="muted" style="font-size:12.5px;margin:4px 0 12px">'+t+'</div>';}).join('');
}

// What TikTok says about this return, on Receive and on the case page
function ttBlock(c,onCase){
  var t=c.tiktok; if(!t)return '';
  var a=t.answer,ans='';
  if(a)ans='<div class="kv"><span>Our answer</span><b>'+(a.state==='sent'?(a.decision==='approve'?'Approved':'Rejected')+' by '+esc(a.who)+', '+new Date(a.at*1000).toLocaleString():a.state==='failed'?'Not sent, TikTok refused: '+esc(a.answer):'Sent by '+esc(a.who)+', but TikTok did not confirm')+'</b></div>';
  var btn='';
  if(onCase&&t.open&&t.may_answer&&!(a&&a.state==='sent')){
    var why=!t.send_on?'These buttons are switched off. Nothing is sent to TikTok.':t.paused?'TikTok is paused here.':(c.status==='matched'||c.status==='unmatched')?'Save the box on the Receive screen first.':'';
    var noRej=why||(t.quick?'Already refunded quickly, so it can\'t be rejected.':!t.photos_ok?'TikTok has not allowed this app to send photos yet, so a rejection is done in Seller Center.':!(c.photos||[]).length?'A rejection needs at least one photo.':'');
    btn='<div class="ttact"><button class="ttYes"'+(why?' disabled':'')+'>Approve, refund '+cash(t.refund,t.currency)+'</button><button class="ttNo no"'+(noRej?' disabled':'')+'>Reject</button></div>'+((why||noRej)?'<div class="muted" style="font-size:12.5px;margin-top:6px">'+esc(why||noRej)+'</div>':'');
  }else if(onCase&&t.open&&!t.may_answer)btn='<div class="muted" style="font-size:12.5px;margin-top:6px">An admin or a manager answers TikTok.</div>';
  return '<div class="block tt" style="margin-top:10px"><h3>TikTok return</h3>'+
    '<div class="kv"><span>Status</span><b>'+esc(t.says)+'</b></div><div class="kv"><span>Why it came back</span><b style="max-width:62%;text-align:right">'+esc(t.reason||'—')+'</b></div>'+
    (t.deadline?'<div class="kv"><span>Answer TikTok by</span><span style="text-align:right">'+dueBy(t.deadline)+'</span></div>':'')+(t.refund!=null?'<div class="kv"><span>Refund</span><b>'+cash(t.refund,t.currency)+'</b></div>':'')+ans+
    '<button class="chip ttBox" style="margin-top:8px">The box we sent, its video and notes</button> '+(t.read_on?'<button class="chip ttPh" style="margin-top:8px">See the buyer\'s photos</button><div class="ttPhBox"></div>':'')+btn+'</div>';
}
// box: the same block can stand on Receive and on the case page at once
function wireTT(c,box){
  var at=function(k){return document.querySelector('#'+box+' .'+k)};
  var o=at('ttBox'); if(o)o.onclick=function(){openRet(c.tiktok.return_id);};
  var p=at('ttPh'); if(p)p.onclick=function(){var b=at('ttPhBox');p.disabled=true;b.textContent='Asking TikTok…';
    fetch('/api/returns/'+c.id+'/buyer-photos').then(function(r){return r.json()}).then(function(d){p.disabled=false;
      if(!d.ok){b.textContent=d.error||'Failed';return;} var ok=function(u){return /^https:\/\//.test(u||'');};
      b.innerHTML=d.notes.map(function(n){return '<div style="font-size:13px;margin-top:6px">“'+esc(n)+'”</div>'}).join('')+'<div class="gal">'+d.photos.filter(ok).map(function(u){return '<a href="'+esc(u)+'" target="_blank" rel="noopener noreferrer"><img referrerpolicy="no-referrer" alt="Photo from the buyer" src="'+esc(u)+'"></a>'}).join('')+
        d.videos.filter(function(v){return ok(v.url)}).map(function(v){return '<a class="chip" href="'+esc(v.url)+'" target="_blank" rel="noopener noreferrer">▶ Video</a>'}).join('')+'</div>'+(d.notes.length||d.photos.length||d.videos.length?'':'<div class="muted" style="font-size:13px">The buyer sent no photos.</div>');
    }).catch(function(){p.disabled=false;b.textContent='No connection';});};
  var y=at('ttYes'); if(y)y.onclick=function(){askTT(c,'approve');};
  var n=at('ttNo'); if(n)n.onclick=function(){askTT(c,'reject');};
}
function askTT(c,what){
  var t=c.tiktok,yes=what==='approve',it=(t.items||[]).map(function(i){return esc(i.name)}).join('<br>'),v=document.createElement('div');v.className='veil';
  v.innerHTML='<div class="dlg" role="dialog" aria-modal="true" aria-label="'+(yes?'Approve':'Reject')+' this return"><h2>'+(yes?'Approve this return?':'Reject this return?')+'</h2><div class="muted" style="font-size:13px">Case #'+(+c.id)+' · order '+esc(t.order_id)+'</div><div style="font-size:14px;font-weight:700;margin-top:6px">'+it+'</div>'+
    (yes?'<div class="amt">'+cash(t.refund,t.currency)+'</div><div style="font-size:14px">TikTok will refund the buyer this amount. It can\'t be taken back.</div>':
      '<label style="display:block;margin-top:12px">Reason</label><select id="rjWhy"><option value="">Asking TikTok for the reasons…</option></select><label>What was wrong</label><textarea id="rjTxt" rows="3" maxlength="500" placeholder="TikTok sees this text"></textarea><div class="muted" style="font-size:13px">'+Math.min(6,(c.photos||[]).length)+' photo(s) of this case go with it. The buyer can ask TikTok to decide.</div>')+
    '<div id="ttErr" style="color:#b91c1c;font-weight:700;font-size:13.5px;margin-top:10px"></div><div class="row2"><button id="ttBack">Go back</button><button id="ttGo" class="go'+(yes?'':' bad')+'"'+(yes?'':' disabled')+'>'+(yes?'Approve and refund '+cash(t.refund,t.currency):'Reject at TikTok')+'</button></div></div>';
  document.body.appendChild(v); var g=function(i){return v.querySelector('#'+i)},busy=false,close=function(){if(!busy)v.remove();};
  g('ttBack').onclick=close; g('ttBack').focus();
  if(!yes){fetch('/api/returns/'+c.id+'/reject-reasons').then(function(r){return r.json()}).then(function(d){
      if(!d.ok){g('rjWhy').innerHTML='<option value="">—</option>';g('ttErr').textContent=d.error||'Failed';return;}
      g('rjWhy').innerHTML='<option value="">Choose…</option>'+d.reasons.map(function(x){return '<option value="'+esc(x.name)+'">'+esc(x.text)+'</option>'}).join('');
    }).catch(function(){g('ttErr').textContent='No connection';}); g('rjWhy').onchange=function(){g('ttGo').disabled=!this.value;};}
  g('ttGo').onclick=function(){busy=true;g('ttGo').disabled=g('ttBack').disabled=true;g('ttErr').textContent='';g('ttGo').textContent='Sending to TikTok…';
    post('/api/returns/'+c.id+'/answer-tiktok',{decision:what,refund:t.refund,reason:yes?'':g('rjWhy').value,comment:yes?'':g('rjTxt').value}).then(function(d){busy=false;
      if(d.ok){v.remove();toast('✓ TikTok: '+(d.says||'done'));openCase(c.id);return;}
      g('ttErr').textContent=d.error||'That did not work';g('ttBack').disabled=false;g('ttBack').textContent='Close';g('ttBack').onclick=function(){close();openCase(c.id);};g('ttGo').style.display='none';
    }).catch(function(){busy=false;g('ttErr').textContent='The connection broke, so we don\'t know if it arrived. Close this and look at the case.';g('ttBack').disabled=false;g('ttBack').onclick=function(){close();openCase(c.id);};g('ttGo').style.display='none';});};
}
// The real product of a returned item, and a place to scan it when its sticker was never matched
function prodLine(c,it){
  if(it.restocked_qty)return '<div class="prod">'+(+it.restocked_qty)+' back in stock</div>';
  if((it.products||[]).length)return '<div class="prod">'+it.products.map(function(p){return esc(p.name||p.sku)+(p.qty>1?' ×'+p.qty:'')}).join(', ')+'</div>';
  if(it.product_why==='back')return '<div class="prod">Already back in stock since the order was cancelled</div>';
  return '<div class="prod q">Product not known</div><div class="prodscan"><input data-pi="'+(+it.id)+'" placeholder="Scan the product barcode" aria-label="Scan the product barcode"></div>';
}
function wireProd(c,box,again){document.querySelectorAll('#'+box+' .prodscan input').forEach(function(i){i.addEventListener('keydown',function(e){if(e.key!=='Enter')return;e.preventDefault();var v=this.value.trim();if(!v)return;
  post('/api/returns/'+c.id+'/items/'+this.getAttribute('data-pi')+'/product',{code:v}).then(function(x){toast(x.ok?'✓ '+(x.name||x.sku):(x.error||'Failed'));if(x.ok)again();});});});}
'''
