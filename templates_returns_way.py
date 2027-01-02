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
.veil{position:fixed;inset:0;background:rgba(17,24,39,.5);display:flex;align-items:center;justify-content:center;z-index:60;padding:16px}
.dlg{background:#fff;border-radius:18px;padding:20px;max-width:440px;width:100%;max-height:90vh;overflow:auto;box-sizing:border-box}
.dlg h2{font-size:18px;margin:0 0 10px}.dlg .amt{font-size:28px;font-weight:900;margin:8px 0}
.dlg select,.dlg textarea{width:100%;box-sizing:border-box;border:1.5px solid var(--border,#e4e7ec);border-radius:10px;padding:10px;font:inherit;font-size:14px;margin:4px 0 10px}
.dlg .row2{display:flex;gap:8px;margin-top:12px}.dlg .row2 button{flex:1;padding:13px;border-radius:12px;font-weight:800;font-size:14px;cursor:pointer;border:1.5px solid var(--border,#e4e7ec);background:#fff}
.dlg .row2 .go{background:#166534;color:#fff;border-color:#166534}.dlg .row2 .go.bad{background:#b91c1c;border-color:#b91c1c}.dlg .row2 button:disabled{opacity:.5}
.prod{font-size:12px;color:#166534;font-weight:700}.prod.q{color:#b45309}
.prodscan{display:flex;gap:6px;margin-top:4px}.prodscan input{border:1.5px solid var(--border,#e4e7ec);border-radius:9px;padding:6px 8px;font-size:12.5px;width:170px}
@media(max-width:700px){.wtab,.wtab tbody{display:block}.wtab thead{display:none}.wtab tr{display:block;border-bottom:1px solid #f0edf6;padding:8px 0}.wtab td{display:block;border:0;padding:3px 8px}}
'''

WAY_VIEW = r'''
  <div id="vWay" class="hidden">
    <div id="wSwitch"></div>
    <div class="wbar" id="wState"></div>
    <div id="wPick" class="hidden" style="background:#eef2ff;border:1px solid #c7d2fe;border-radius:12px;padding:10px 13px;font-size:13.5px;font-weight:700;margin-bottom:10px"></div>
    <div class="chips" id="wChips"></div>
    <div class="filters"><input id="wSearch" placeholder="Search item / order / tracking" aria-label="Search returns on the way" style="flex:1;min-width:200px"></div>
    <div class="card" style="padding:4px 8px;overflow-x:auto"><table class="wtab"><thead><tr><th></th><th>Item</th><th>Order</th><th>Why</th><th>Mailed back</th><th class="wMoney">Refund</th><th>Answer by</th><th></th></tr></thead><tbody id="wRows"></tbody></table></div>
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
var WG=[['','All'],['answer','Received, answer TikTok'],['check','TikTok waits for our check'],['transit','On the way'],['label','Not mailed yet'],['late','Late'],['refunded','Already refunded']];
var WTAG={answer:'Received',check:'Waits for our check',transit:'On the way',label:'Not mailed yet',refunded:'Already refunded'};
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
    var act=WPICK?(r.case_id?'':'<button class="chip" data-pick="'+i+'">This one</button>'):r.case_id?'<button class="chip" data-open="'+(+r.case_id)+'">Open case</button>':'<button class="chip" data-here="'+i+'">Box is here</button>';
    return '<tr><td>'+pic(a.image)+'</td><td><div class="nm">'+esc(a.name||'—')+more+'</div><div class="sm">'+esc([a.variant,a.sku?'#'+a.sku:''].filter(Boolean).join(' · '))+'</div><span class="tg '+r.group+'">'+WTAG[r.group]+'</span>'+(r.late?' <span class="tg late">Late</span>':'')+'</td>'+
      '<td class="sm">…'+esc(r.order_id.slice(-6))+'</td><td class="sm">'+esc(r.reason||'—')+'</td><td class="sm">'+(r.mailed_at?when(r.mailed_at):'—')+(r.tracking?'<br>'+esc(r.carrier)+' …'+esc(r.tracking.slice(-6)):'')+'</td>'+
      (d.money?'<td><b>'+cash(r.refund,r.currency)+'</b></td>':'')+'<td>'+(dueBy(r.deadline)||'<span class="muted">—</span>')+'</td><td>'+act+'</td></tr>';
  }).join(''):'<tr><td colspan="8" class="muted" style="padding:14px">'+(d.read_on?'Nothing here':'Nothing to show while this is off')+'</td></tr>';
  document.getElementById('wMore').textContent=d.more?d.more+' more. Search to find one.':'';
  document.querySelectorAll('#wRows [data-open]').forEach(function(b){b.onclick=function(){openCase(+this.getAttribute('data-open'));};});
  document.querySelectorAll('#wRows [data-here]').forEach(function(b){b.onclick=function(){var r=d.rows[+this.getAttribute('data-here')];
    if(!confirm('Receive this box without scanning it? Only if it is in your hands.'))return; document.getElementById('tabRec').click(); receive(r.tracking||r.return_id);};});
  document.querySelectorAll('#wRows [data-pick]').forEach(function(b){b.onclick=function(){var id=WPICK;post('/api/returns/'+id+'/link',{return_id:d.rows[+this.getAttribute('data-pick')].return_id}).then(function(x){
    if(!x.ok){toast(x.error||'Failed');return;} WPICK=null;document.getElementById('tabRec').click();CUR=id;loadRecCase(id);});};});
  WT=setTimeout(function(){if(!document.getElementById('vWay').classList.contains('hidden'))loadWay();},d.busy?4000:60000);
}
function swRow(k,on,t,s){return '<div class="sw'+(on?' on':'')+'"><span><b>'+t+': '+(on?'on':'off')+'</b><span class="muted">'+s+'</span></span><button class="chip" data-k="'+k+'" data-on="'+(on?0:1)+'">'+(on?'Switch off':'Switch on')+'</button></div>';}
document.getElementById('wSearch').addEventListener('input',function(){clearTimeout(WT);WT=setTimeout(loadWay,300);});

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
    (t.read_on?'<button class="chip ttPh" style="margin-top:8px">See the buyer\'s photos</button><div class="ttPhBox"></div>':'')+btn+'</div>';
}
// box: the same block can stand on Receive and on the case page at once
function wireTT(c,box){
  var at=function(k){return document.querySelector('#'+box+' .'+k)};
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
