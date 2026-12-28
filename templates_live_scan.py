# Live Scan screen (assistants' "Scan Show"). Served at /admin/live-scan.
# Pre-pick binding only: the assistant stickers each product and scans (or photographs) it,
# building the sticker-number -> product map that the TikTok/Whatnot order CSV later joins to.
# NO stock movement happens here (stock is deducted at pack).
#
# Wired to the cycle-132 engine:
#   POST /api/live-scan/start        {show, platform}            -> state payload
#   GET  /api/live-scan/state?show=                              -> state payload
#   POST /api/live-scan/scan         {show, code}                -> {number, product, ...state}
#   POST /api/live-scan/multi        {show, code|product_sku, to|count} -> {from,to,count, ...state}
#   POST /api/live-scan/photo        (multipart: show, file)     -> {number, photo_view_url, ...state}
#   POST /api/live-scan/finish-part  {show}                      -> {finished_part, ...state}
#   POST /api/live-scan/undo         {show}                      -> {removed, ...state}
# state payload = {ok,show,platform,part,next_num,cap,total_scanned,in_part,can_undo,recent[]}
# The screen inherits the tenant theme tokens from __NAVBAR_CSS__ (--brand/--surface/--text/...).
# Placeholders: __NAVBAR__ __NAVBAR_CSS__ __NAME__
from templates import _FONT

LIVE_SCAN_HTML = r'''<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
''' + _FONT + r'''
<title>Live Scan</title>
__NAVBAR_CSS__
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:'DM Sans',ui-sans-serif,system-ui,-apple-system,sans-serif;background:var(--surface);color:var(--text)}
.wrap{max-width:1180px;margin:0 auto;padding:22px 24px 60px}
.page-title{font-size:22px;font-weight:800;display:flex;align-items:center;gap:10px}
.page-title .live{display:inline-flex;align-items:center;gap:7px;font-size:13px;font-weight:800;color:#fff;background:var(--brand);border-radius:999px;padding:4px 12px;letter-spacing:.5px}
.page-title .live .d{width:8px;height:8px;border-radius:50%;background:#bff0cf}
.sub{color:var(--text-muted);font-size:14px;margin:4px 0 16px}
.card{background:var(--bg);border:1px solid var(--border);border-radius:16px;padding:18px 20px}
.lbl{font-size:11px;font-weight:800;color:var(--text-dim);text-transform:uppercase;letter-spacing:.5px;margin-bottom:6px;display:block}
.namebar{display:flex;gap:16px;align-items:flex-end;margin-bottom:10px;flex-wrap:wrap}
.namebar .f{flex:1;min-width:240px}
.namebar input{width:100%;border:2px solid var(--brand);border-radius:14px;padding:14px 16px;font-size:19px;font-weight:700;color:var(--text);outline:none;background:var(--bg);box-shadow:0 0 0 4px var(--brand-glow);font-family:inherit}
.namebar .seg{display:inline-flex;background:var(--surface);border:1px solid var(--border);border-radius:13px;padding:4px}
.namebar .seg button{border:none;background:none;padding:10px 16px;border-radius:10px;font-weight:800;font-size:14px;color:var(--text-muted);cursor:pointer;font-family:inherit}
.namebar .seg button.on{background:var(--bg);color:var(--brand-ink);box-shadow:0 2px 6px rgba(0,0,0,.05)}
.namehint{font-size:12px;color:var(--text-dim);margin:2px 2px 18px;display:flex;align-items:center;gap:7px}
.namehint b{color:var(--brand-ink)}
.strip{display:flex;gap:12px;margin-bottom:18px;flex-wrap:wrap}
.pill{display:flex;align-items:center;gap:10px;background:var(--bg);border:1px solid var(--border);border-radius:13px;padding:10px 16px}
.pill .l{font-size:11px;font-weight:800;color:var(--text-dim);text-transform:uppercase;letter-spacing:.4px}
.pill .v{font-size:18px;font-weight:800;color:var(--text)}
.pill .v.brand{color:var(--brand-ink)}
.cap-bar{flex:1;min-width:220px;background:var(--bg);border:1px solid var(--border);border-radius:13px;padding:10px 16px}
.cap-bar .t{display:flex;justify-content:space-between;font-size:11px;font-weight:800;color:var(--text-dim);text-transform:uppercase;letter-spacing:.4px}
.cap-bar .track{height:8px;background:var(--surface-strong);border-radius:6px;margin-top:8px;overflow:hidden}
.cap-bar .track i{display:block;height:100%;width:0;background:var(--brand);border-radius:6px;transition:width .25s}
.cap-bar .n{font-size:12px;color:var(--text-muted);margin-top:5px}
.grid{display:grid;grid-template-columns:1fr 300px;gap:18px;align-items:start}
.scanfield{display:flex;align-items:center;gap:14px;background:var(--bg);border:2.5px solid var(--brand);border-radius:16px;padding:6px 18px;height:76px;box-shadow:0 0 0 5px var(--brand-glow)}
.scanfield .ic{font-size:24px;color:var(--brand-ink);letter-spacing:-2px}
.scanfield input{flex:1;border:none;outline:none;background:none;font-size:23px;font-weight:700;color:var(--text);font-family:inherit;min-width:0}
.scanfield input::placeholder{color:var(--text-dim);font-weight:600}
.scanfield .ready{display:inline-flex;align-items:center;gap:8px;font-size:12.5px;font-weight:800;color:var(--green,#2f9e63);white-space:nowrap}
.scanfield .ready .d{width:9px;height:9px;border-radius:50%;background:var(--green,#2f9e63);box-shadow:0 0 0 4px rgba(47,158,99,.16)}
.scanrow2{display:flex;gap:14px;margin-top:14px}
.photo{flex:1;background:var(--bg);border:1px solid var(--border);border-radius:18px;padding:18px 14px;text-align:center;cursor:pointer}
.photo .cam{font-size:30px}.photo .t{font-size:17px;font-weight:800;color:var(--brand-ink);margin-top:6px}.photo .s{font-size:12px;color:var(--text-dim);margin-top:2px}
.nextcard{flex:0 0 230px;background:var(--bg);border:1px solid var(--border);border-radius:18px;padding:16px;text-align:center}
.nextcard .l{font-size:11px;letter-spacing:2px;color:var(--text-dim);font-weight:800}
.nextcard .n{font-size:52px;font-weight:800;color:var(--brand-ink);line-height:1.05;margin-top:4px}
.badge-ok{display:inline-flex;align-items:center;gap:6px;background:#e7f6ee;color:var(--green,#2f9e63);font-weight:800;border-radius:999px;padding:5px 12px;font-size:13px;white-space:nowrap}
.prodcard{display:none;align-items:center;gap:14px;background:var(--bg);border:1px solid var(--border);border-radius:14px;padding:12px 16px;margin-top:14px}
.prodcard.show{display:flex}
.prodcard.matched{border-color:var(--green,#2f9e63);box-shadow:0 0 0 4px rgba(47,158,99,.09)}
.prodcard.err{border-color:var(--rose,#be546b);box-shadow:0 0 0 4px rgba(190,84,107,.09)}
.prodcard .th{width:56px;height:56px;border-radius:12px;background:var(--surface-strong);flex:0 0 56px;display:flex;align-items:center;justify-content:center;font-size:24px;overflow:hidden}
.prodcard .th img{width:100%;height:100%;object-fit:cover}
.prodcard .nm{font-size:18px;font-weight:800;color:var(--text)}
.prodcard .bc{font-size:12.5px;color:var(--text-muted);font-family:'SF Mono',Menlo,monospace;margin-top:2px}
.prodcard .sp{flex:1}
.checkrow{display:flex;align-items:center;gap:8px;margin-top:10px;font-size:12.5px;color:var(--text-dim)}
.checkrow b{color:var(--brand-ink)}
.recent{background:var(--bg);border:1px solid var(--border);border-radius:14px;padding:14px 16px;margin-top:14px}
.recent .rh{display:flex;align-items:center;gap:8px;margin-bottom:8px;font-weight:800}
.recent .rh .sp{flex:1}.recent .rh .tot{font-size:12.5px;color:var(--text-muted);font-weight:700}
.recent .empty{color:var(--text-dim);font-size:13px;padding:6px 0}
.scan{display:flex;align-items:center;gap:13px;padding:9px 0;border-top:1px solid var(--border)}
.scan .num{background:var(--surface-strong);color:var(--brand-ink);font-weight:800;border-radius:10px;padding:6px 12px;font-size:14px;min-width:56px;text-align:center}
.scan .th{width:32px;height:32px;border-radius:8px;background:var(--surface-strong);display:flex;align-items:center;justify-content:center;font-size:16px;flex:0 0 32px;overflow:hidden}
.scan .th img{width:100%;height:100%;object-fit:cover}
.scan .nm{flex:1;font-weight:600;font-size:14.5px}.scan .q{color:var(--text-dim);font-weight:700;font-size:13px}
.scan .ck{width:24px;height:24px;border-radius:50%;background:var(--green,#2f9e63);color:#fff;display:flex;align-items:center;justify-content:center;font-size:13px;font-weight:800}
.rcol{display:flex;flex-direction:column;gap:14px}
.multi .mh{font-weight:800;margin-bottom:12px;display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.multi .mh span{font-weight:600;color:var(--text-dim);font-size:12.5px}
.opt{display:flex;align-items:flex-start;gap:10px;padding:7px 0;cursor:pointer}
.opt .rad{width:20px;height:20px;border-radius:50%;border:2px solid var(--brand);flex:0 0 20px;margin-top:1px;position:relative}
.opt.on .rad:after{content:'';position:absolute;inset:3px;border-radius:50%;background:var(--brand)}
.opt .ot{font-weight:800;font-size:14.5px}.opt .os{font-size:12.5px;color:var(--text-dim)}
.rnote{font-size:12px;color:var(--text-dim);margin:4px 0 10px}
.range{display:flex;align-items:flex-end;gap:10px;margin:8px 0}
.range .rf{flex:1}
.range .rf label{font-size:10.5px;font-weight:800;color:var(--text-dim);text-transform:uppercase;letter-spacing:.4px;display:block;margin-bottom:5px}
.range .locked{background:var(--surface);border:1px solid var(--border);border-radius:11px;padding:10px 12px;font-size:19px;font-weight:800;color:var(--brand-ink)}
.range .locked small{font-size:10.5px;color:var(--text-dim);font-weight:700;margin-left:5px}
.range input{width:100%;border:2px solid var(--brand);border-radius:11px;padding:9px 12px;font-size:19px;font-weight:800;color:var(--text);outline:none;box-shadow:0 0 0 3px var(--brand-glow);font-family:inherit}
.range .arrow{color:var(--text-dim);font-size:18px;padding-bottom:9px}
.addbtn{width:100%;background:var(--brand);color:#fff;border:none;border-radius:13px;padding:13px;cursor:pointer;font-family:inherit}
.addbtn:disabled{opacity:.5;cursor:default}
.addbtn .t{font-size:16px;font-weight:800}.addbtn .s{font-size:12px;opacity:.9;margin-top:2px}
.undo{background:var(--bg);border:1px solid var(--border);border-radius:13px;padding:14px;text-align:center;color:var(--text);font-weight:800;cursor:pointer;font-family:inherit}
.undo:disabled{opacity:.45;cursor:default}
.finish{background:var(--brand-strong);border:none;border-radius:13px;padding:16px;color:#fff;text-align:center;font-size:16px;font-weight:800;cursor:pointer;font-family:inherit}
.finish .s{font-weight:600;font-size:12px;opacity:.88;margin-top:2px}
.toast{position:fixed;left:50%;bottom:26px;transform:translateX(-50%);background:var(--text);color:#fff;border-radius:12px;padding:12px 18px;font-size:14px;font-weight:700;box-shadow:0 10px 30px rgba(0,0,0,.2);z-index:400;max-width:90vw;display:none}
.toast.err{background:var(--rose,#be546b)}.toast.ok{background:var(--brand-strong)}
.toast.show{display:block}
.gated{opacity:.45;pointer-events:none}
@media(max-width:860px){.grid{grid-template-columns:1fr}.rcol{order:2}}
</style></head><body>
__NAVBAR__
<div class="wrap">
  <div class="page-title"><span class="live"><span class="d"></span>LIVE</span> 📡 Live Scan</div>
  <div class="sub">Sticker each product and scan (or photograph) it — this builds the sticker&rarr;product map that the TikTok / Whatnot order CSV joins to for picking &amp; packing. No stock is moved here.</div>

  <div class="namebar">
    <div class="f">
      <label class="lbl">Live name — type it exactly as it appears in TikTok / Whatnot</label>
      <input id="liveName" placeholder="e.g. PERFUMES &amp; BEAUTY 12/27" autocomplete="off" spellcheck="false">
    </div>
    <div class="f" style="flex:0 0 auto">
      <label class="lbl">Platform</label>
      <div class="seg" id="platSeg"><button data-p="tiktok" class="on">TikTok</button><button data-p="whatnot">Whatnot</button></div>
    </div>
  </div>
  <div class="namehint">🔗 This name is the link to the order CSV — the numbers you scan here join to that live&rsquo;s orders by <b>(number + part)</b>. Must match the live name used on the platform.</div>

  <div class="strip">
    <div class="pill"><div><div class="l">Part</div><div class="v brand" id="sPart">1</div></div></div>
    <div class="pill"><div><div class="l">Next number</div><div class="v" id="sNext">1</div></div></div>
    <div class="pill"><div><div class="l">Total scanned</div><div class="v" id="sTotal">0</div></div></div>
    <div class="cap-bar" id="capBar" style="display:none"><div class="t"><span>TikTok part capacity</span><span id="capTxt">0 / 1000</span></div><div class="track"><i id="capFill"></i></div><div class="n">At 1000, the next part opens and numbering resets to #1 (TikTok rule). Whatnot has no cap.</div></div>
  </div>

  <div class="grid" id="board">
    <div>
      <div class="scanfield">
        <span class="ic">▌▌▐</span>
        <input id="scan" placeholder="Scan the product barcode…   (the scanner types here)" autocomplete="off" spellcheck="false" inputmode="numeric">
        <span class="ready"><span class="d"></span>Scanner ready</span>
      </div>
      <div class="scanrow2">
        <label class="photo" for="photoInput"><div class="cam">📷</div><div class="t">Take photo</div><div class="s">No barcode on the item</div></label>
        <input type="file" id="photoInput" accept="image/*" capture="environment" style="display:none">
        <div class="nextcard"><div class="l">NEXT NUMBER</div><div class="n" id="nextBig">1</div></div>
      </div>
      <div class="prodcard" id="prodCard">
        <div class="th" id="pcTh">🧴</div>
        <div><div class="nm" id="pcNm">—</div><div class="bc" id="pcBc"></div></div>
        <div class="sp"></div>
        <span class="badge-ok" id="pcBadge">✓</span>
      </div>
      <div class="checkrow">👁 Confirm the name matches the item in your hand before the next scan · unknown barcode &rarr; becomes a new product · wrong read? use <b>Undo last</b></div>
      <div class="recent">
        <div class="rh"><span>🕑 Recent scans</span><span class="sp"></span><span class="tot" id="recTot">Total in part: 0</span></div>
        <div id="recList"><div class="empty">No scans yet in this live.</div></div>
      </div>
    </div>
    <div class="rcol">
      <div class="card multi">
        <div class="mh">▤ Multi-scan <span>(same product on a run of numbers)</span></div>
        <div class="opt" id="optCount" data-mode="count"><span class="rad"></span><span><span class="ot">From current number</span><br><span class="os"><span id="optCountFrom">1</span> and up — pick how many</span></span></div>
        <div class="opt on" id="optRange" data-mode="range"><span class="rad"></span><span><span class="ot">Custom range</span><br><span class="os">up to the last number you stickered</span></span></div>
        <div class="rnote">From is the current number (auto). Type the last number you put on this <b>same</b> product.</div>
        <div class="range" id="rangeRow">
          <div class="rf"><label>From</label><div class="locked">#<span id="mFrom">1</span><small>current</small></div></div>
          <div class="arrow">→</div>
          <div class="rf"><label id="mToLbl">To — last number</label><input id="mTo" type="number" min="1" placeholder="e.g. 300" inputmode="numeric"></div>
        </div>
        <button class="addbtn" id="addBtn" disabled><div class="t" id="addT">Add range</div><div class="s" id="addS">scan a product first</div></button>
        <div class="rnote" style="margin-top:8px">Scan the product once in the box on the left, then set the last number here and press Add.</div>
      </div>
      <button class="undo" id="undoBtn" disabled>↶ Undo last</button>
      <button class="finish" id="finishBtn">✓ Finish Part <span id="finPart">1</span><div class="s">locks this part&rsquo;s sticker&rarr;product manifest</div></button>
    </div>
  </div>
</div>
<div class="toast" id="toast"></div>
<script>
var CAP=1000;
var S=null;                 // latest state payload
var lastProduct=null;       // {sku,name} of the most recent single scan — used for Multi-scan
var multiMode='range';      // 'range' | 'count'
var starting=false;

function $(id){return document.getElementById(id);}
function showName(){return ($('liveName').value||'').trim();}
function toast(msg,kind){var t=$('toast');t.textContent=msg;t.className='toast show '+(kind||'');clearTimeout(t._t);t._t=setTimeout(function(){t.className='toast';},3200);}
function esc(s){return (s==null?'':String(s)).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];});}

function post(path,body){
  return fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body||{})}).then(function(r){return r.json();});
}

function gate(on){ $('board').classList.toggle('gated',!on); }

function platform(){ var b=document.querySelector('#platSeg button.on'); return b?b.getAttribute('data-p'):'tiktok'; }

function render(p){
  if(!p||!p.ok){ return; }
  S=p;
  $('sPart').textContent=p.part;
  $('sNext').textContent=p.next_num;
  $('sTotal').textContent=p.total_scanned;
  $('nextBig').textContent=p.next_num;
  $('finPart').textContent=p.part;
  $('recTot').textContent='Total in part: '+p.in_part;
  $('mFrom').textContent=p.next_num;
  $('optCountFrom').textContent=p.next_num;
  // cap bar — TikTok only
  if(p.cap){ CAP=p.cap; $('capBar').style.display='';
    var pct=Math.min(100,Math.round(p.in_part/p.cap*100));
    $('capTxt').textContent=p.in_part+' / '+p.cap;
    $('capFill').style.width=pct+'%';
  } else { $('capBar').style.display='none'; }
  $('undoBtn').disabled=!p.can_undo;
  renderRecent(p.recent||[],p.in_part);
  updateAddBtn();
  // keep the platform toggle in sync with the server's stored platform
  setPlatUI(p.platform);
}

function renderRecent(list,inPart){
  var el=$('recList');
  if(!list.length){ el.innerHTML='<div class="empty">No scans yet in this live.</div>'; return; }
  el.innerHTML=list.map(function(r){
    var th=r.image_url?('<img src="'+esc(r.image_url)+'" alt="">'):(r.photo?'📷':(r.name?'🧴':'❔'));
    var nm=r.name?esc(r.name):(r.photo?'<i>Photo — product set later</i>':'<i>Unknown barcode — set a name</i>');
    return '<div class="scan"><span class="num">#'+esc(r.number)+'</span><span class="th">'+th+'</span>'+
           '<span class="nm">'+nm+'</span><span class="q">P'+esc(r.part)+'</span><span class="ck">✓</span></div>';
  }).join('');
}

function setPlatUI(p){
  var btns=document.querySelectorAll('#platSeg button');
  btns.forEach(function(b){ b.classList.toggle('on', b.getAttribute('data-p')===p); });
}

function startShow(){
  var sh=showName();
  if(!sh){ return Promise.resolve(null); }
  starting=true;
  return post('/api/live-scan/start',{show:sh,platform:platform()}).then(function(p){
    starting=false;
    if(p&&p.ok){ render(p); gate(true); try{localStorage.setItem('ls_live',sh);localStorage.setItem('ls_plat',platform());}catch(e){} }
    else if(p&&p.error){ toast(p.error,'err'); }
    return p;
  }).catch(function(){starting=false;});
}

function ensureShow(){
  if(!showName()){ toast('Type the live name first','err'); $('liveName').focus(); return false; }
  return true;
}

function doScan(code){
  if(!ensureShow()) return;
  code=(code||'').trim(); if(!code) return;
  post('/api/live-scan/scan',{show:showName(),code:code}).then(function(d){
    if(d.is_tracking){ showProd(null,d.message,'err'); toast(d.message,'err'); return; }
    if(d.part_full){ toast(d.message,'err'); if(d.ok===false&&d.part){} return; }
    if(!d.ok){ showProd(null,d.error||d.message||'Scan failed','err'); return; }
    lastProduct={sku:d.product.sku,name:d.product.name};
    showProd(d.product,'✓ Read OK · assigned #'+d.number+(d.created?' · NEW product':''),'ok');
    render(d);
  }).catch(function(){ toast('Network error','err'); });
}

function showProd(prod,badge,kind){
  var card=$('prodCard');
  card.className='prodcard show '+(kind==='err'?'err':'matched');
  if(prod){
    $('pcTh').innerHTML=prod.image_url?('<img src="'+esc(prod.image_url)+'" alt="">'):'🧴';
    $('pcNm').textContent=prod.name||prod.sku||'Product';
    $('pcBc').textContent=prod.barcode?('BARCODE '+prod.barcode):(prod.sku||'');
  } else {
    $('pcTh').textContent='⚠';
    $('pcNm').textContent='Not assigned';
    $('pcBc').textContent='';
  }
  $('pcBadge').textContent=badge||'';
  $('pcBadge').style.background=(kind==='err')?'#fde8ec':'#e7f6ee';
  $('pcBadge').style.color=(kind==='err')?'var(--rose,#be546b)':'var(--green,#2f9e63)';
}

function doPhoto(file){
  if(!ensureShow()) return;
  var fd=new FormData(); fd.append('show',showName()); fd.append('file',file);
  fetch('/api/live-scan/photo',{method:'POST',body:fd}).then(function(r){return r.json();}).then(function(d){
    if(!d.ok){ toast(d.message||d.error||'Photo failed','err'); return; }
    lastProduct=null;
    showProd(null,'📷 Photo saved · #'+d.number+' (set the product in After-Live Cleanup)','ok');
    render(d);
  }).catch(function(){ toast('Upload error','err'); });
}

function updateAddBtn(){
  var b=$('addBtn');
  if(!lastProduct){ b.disabled=true; $('addT').textContent='Add range'; $('addS').textContent='scan a product first'; return; }
  var from=S?S.next_num:1, n=parseInt($('mTo').value||'0',10), to;
  if(multiMode==='count'){ to=n?(from+n-1):0; }
  else { to=n; }
  if(!to||to<from){ b.disabled=true; $('addT').textContent='Add #'+from+' – …'; $('addS').textContent=(multiMode==='count'?'enter how many':'enter the last number'); return; }
  if(S&&S.cap&&to>S.cap){ b.disabled=true; $('addT').textContent='Range passes '+S.cap; $('addS').textContent='finish the part first'; return; }
  b.disabled=false;
  $('addT').textContent='Add #'+from+' – #'+to;
  $('addS').textContent=(to-from+1)+' numbers · '+esc(lastProduct.name||'same product');
}

function doMulti(){
  if(!ensureShow()) return;
  if(!lastProduct){ toast('Scan the product once first','err'); return; }
  var n=parseInt($('mTo').value||'0',10);
  if(!n){ toast(multiMode==='count'?'Enter how many':'Enter the last number','err'); return; }
  var body={show:showName(),product_sku:lastProduct.sku};
  if(multiMode==='count'){ body.count=n; } else { body.to=n; }
  post('/api/live-scan/multi',body).then(function(d){
    if(!d.ok){ toast(d.error||d.message||'Could not add range','err'); return; }
    toast('Added #'+d['from']+'–#'+d.to+' ('+d.count+' numbers)','ok');
    $('mTo').value='';
    showProd({sku:d.product.sku,name:d.product.name},'✓ #'+d['from']+'–#'+d.to+' · '+d.count+' numbers','ok');
    render(d);
  }).catch(function(){ toast('Network error','err'); });
}

function doUndo(){
  if(!ensureShow()) return;
  if(!S||!S.can_undo){ return; }
  post('/api/live-scan/undo',{show:showName()}).then(function(d){
    if(!d.ok){ toast(d.error||'Nothing to undo','err'); return; }
    toast('Removed '+d.removed+' number'+(d.removed===1?'':'s'),'ok');
    lastProduct=null; $('prodCard').className='prodcard';
    render(d);
  });
}

function doFinish(){
  if(!ensureShow()) return;
  var part=S?S.part:1;
  var msg=(S&&S.platform==='tiktok')
    ? 'Finish Part '+part+'? This locks the part and opens Part '+(part+1)+' with numbering reset to #1.'
    : 'Finish Part '+part+'? This locks the current manifest.';
  if(!confirm(msg)) return;
  post('/api/live-scan/finish-part',{show:showName()}).then(function(d){
    if(!d.ok){ toast(d.error||'Could not finish part','err'); return; }
    toast('Part '+d.finished_part+' locked ('+d.finished_count+' numbers)','ok');
    lastProduct=null; $('prodCard').className='prodcard'; $('mTo').value='';
    render(d);
  });
}

// ── wiring ──
$('liveName').addEventListener('change',function(){ startShow().then(function(){ $('scan').focus(); }); });
document.querySelectorAll('#platSeg button').forEach(function(b){
  b.addEventListener('click',function(){ setPlatUI(b.getAttribute('data-p')); if(showName()) startShow(); });
});
// Scanner = keyboard wedge: it types the code then sends Enter.
$('scan').addEventListener('keydown',function(e){
  if(e.key==='Enter'){ e.preventDefault(); var v=this.value; this.value=''; doScan(v); }
});
$('photoInput').addEventListener('change',function(){ if(this.files&&this.files[0]){ doPhoto(this.files[0]); this.value=''; } });
$('mTo').addEventListener('input',updateAddBtn);
$('mTo').addEventListener('keydown',function(e){ if(e.key==='Enter'){ e.preventDefault(); if(!$('addBtn').disabled) doMulti(); } });
$('optCount').addEventListener('click',function(){ setMode('count'); });
$('optRange').addEventListener('click',function(){ setMode('range'); });
$('addBtn').addEventListener('click',doMulti);
$('undoBtn').addEventListener('click',doUndo);
$('finishBtn').addEventListener('click',doFinish);

function setMode(m){
  multiMode=m;
  $('optCount').classList.toggle('on',m==='count');
  $('optRange').classList.toggle('on',m==='range');
  $('mToLbl').textContent=(m==='count')?'How many (count)':'To — last number';
  $('mTo').placeholder=(m==='count')?'e.g. 20':'e.g. 300';
  updateAddBtn();
}

// ── init: restore last live, keep the scan box focused ──
(function init(){
  try{ var ln=localStorage.getItem('ls_live'); var lp=localStorage.getItem('ls_plat');
       if(lp) setPlatUI(lp); if(ln){ $('liveName').value=ln; } }catch(e){}
  if(showName()){ startShow().then(function(){ $('scan').focus(); }); }
  else { gate(false); $('liveName').focus(); }
  // keep focus on the scan field so the wedge always lands there
  document.addEventListener('click',function(ev){
    var t=ev.target;
    if(t.closest('input')||t.closest('button')||t.closest('.photo')||t.closest('a')||t.closest('.seg')) return;
    if(showName()) $('scan').focus();
  });
})();
</script>
</body></html>'''
