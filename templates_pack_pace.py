# Packing Pace (admin only): packers' boxes per hour by clock hour, before vs after a change, in %.
# Served at /admin/pack-pace. Data: GET /api/pack-pace?since=&until=&days=&worker=  (see pack_pace.py)
# Placeholders: __NAVBAR__ __NAVBAR_CSS__ __DEFSINCE__
from templates import _FONT

PACK_PACE_HTML = r'''<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
''' + _FONT + r'''
<title>Packing Pace</title>
__NAVBAR_CSS__
<style>
.pp{--ink:#1f2430;--t2:#5b616e;--t3:#737985;--line:#e8e6e1;--line2:#f0eeea;--card:#fff;--bar-b:#8b90a0;--bar-a:#5b4be0;--up:#047857;--down:#be123c}
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:'DM Sans',ui-sans-serif,system-ui,sans-serif;background:#f6f5f2;color:#1f2430;font-size:14px;line-height:1.5}
.pp{max-width:1180px;margin:0 auto;padding:22px 24px 70px}
.pp h1{font-size:23px;font-weight:800;letter-spacing:-.02em}
.pp .lead{color:var(--t2);margin:2px 0 18px}
.pp .card{background:var(--card);border:1px solid var(--line);border-radius:18px;padding:18px 20px;margin-bottom:16px}
.pp h2{font-size:15px;font-weight:800;margin-bottom:2px}.pp .note{color:var(--t2);font-size:12.5px}
.pp .filters{display:flex;gap:12px;align-items:flex-end;flex-wrap:wrap}
.pp .filters>div{min-width:0}
.pp label{display:block;font-size:12px;font-weight:700;color:var(--t2);margin-bottom:5px}
.pp select,.pp input{border:1px solid var(--line);border-radius:10px;padding:10px 12px;font:inherit;color:var(--ink);background:#fff;max-width:100%;height:44px}
.pp select:focus,.pp input:focus,.pp button:focus-visible{outline:3px solid #d9d4ff;border-color:var(--bar-a)}
.pp .btn{border:1px solid var(--line);background:#fff;border-radius:10px;padding:10px 14px;font:inherit;font-weight:700;color:var(--ink);cursor:pointer;height:44px}
.pp .verdict{display:flex;gap:18px;align-items:center;flex-wrap:wrap}
.pp .big{font-size:44px;font-weight:800;letter-spacing:-.03em;line-height:1.1;white-space:nowrap}
.pp .vt{flex:1 1 320px;min-width:0}.pp .vt b{font-size:17px;font-weight:800;display:block}
.pp .up{color:var(--up)}.pp .down{color:var(--down)}.pp .flat{color:var(--t2)}
.pp .stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin-bottom:16px}
.pp .stat{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px 16px}
.pp .stat .l{font-size:12.5px;color:var(--t2);font-weight:600}.pp .stat .v{font-size:21px;font-weight:800;letter-spacing:-.01em;margin-top:3px}
.pp .stat .s{font-size:12.5px;color:var(--t2)}
.pp .legend{display:flex;gap:16px;font-size:12.5px;color:var(--t2);margin:10px 0 6px;flex-wrap:wrap}
.pp .legend i{display:inline-block;width:11px;height:11px;border-radius:3px;margin-right:6px;vertical-align:-1px}
.pp .plot{overflow-x:auto;padding-bottom:4px}
.pp .cols{display:flex;gap:6px;height:220px;align-items:stretch;min-width:max-content}
.pp .col{flex:1 0 54px;max-width:92px;display:flex;flex-direction:column;border-radius:10px;padding:4px 2px 0;outline:none}
.pp .col:hover,.pp .col:focus{background:#f6f5f2}
.pp .col .c{height:20px;text-align:center;font-size:12px;font-weight:800;white-space:nowrap}
.pp .col .p{flex:1;display:flex;align-items:flex-end;justify-content:center;gap:2px;border-bottom:1px solid #cfccc4}
.pp .col .p i{display:block;width:16px;border-radius:4px 4px 0 0}
.pp .col .x{height:24px;text-align:center;font-size:12px;color:var(--t2);padding-top:4px;white-space:nowrap}
.pp .scroll{overflow-x:auto}
.pp table{width:100%;border-collapse:collapse;margin-top:10px;font-variant-numeric:tabular-nums}
.pp th,.pp td{padding:10px 12px;text-align:right;border-bottom:1px solid var(--line2);white-space:nowrap}
.pp th{font-size:12px;color:var(--t2);font-weight:700}.pp th:first-child,.pp td:first-child{text-align:left}
.pp tr:last-child td{border-bottom:none}
.pp td .pk{border:none;background:none;font:inherit;font-weight:700;color:var(--ink);cursor:pointer;text-decoration:underline;text-decoration-color:#c9c5bd;text-underline-offset:3px;padding:4px 0}
.pp .chg{font-weight:800}
.pp details{margin-top:8px}.pp summary{cursor:pointer;font-weight:700;color:var(--t2);font-size:13px;padding:6px 0}
.pp .empty{padding:26px 0;color:var(--t2);text-align:center}
.ppTip{position:fixed;z-index:500;background:#1f2430;color:#fff;border-radius:10px;padding:9px 12px;font-size:12.5px;line-height:1.55;pointer-events:none;display:none;max-width:260px}
@media(max-width:820px){.pp{padding:16px 14px 50px}.pp .stats{grid-template-columns:1fr 1fr}.pp .big{font-size:36px}.pp .filters>div{flex:1 1 150px}.pp .filters select,.pp .filters input{width:100%}}
@media(max-width:480px){.pp .filters>div:nth-child(-n+2){flex-basis:100%}}
</style></head><body>
__NAVBAR__
<div class="pp">
  <h1>Packing Pace</h1>
  <p class="lead">Boxes per hour of packing, before and after a change. Only admins can open this screen.</p>

  <div class="card"><div class="filters">
    <div><label for="fSince">The change started</label><input id="fSince" type="datetime-local"></div>
    <div><label for="fUntil">Until (empty = now)</label><input id="fUntil" type="datetime-local"></div>
    <div><label for="fDays">Compare with</label><select id="fDays"><option value="7">7 days before</option><option value="14">14 days before</option><option value="28">28 days before</option></select></div>
    <div><label for="fWorker">Packer</label><select id="fWorker"><option value="">All packers</option></select></div>
    <button class="btn" id="reset" type="button">Reset</button>
  </div></div>

  <div id="out" aria-live="polite"><div class="card empty">Loading…</div></div>
</div>
<div class="ppTip" id="tip" role="status"></div>
<script>
var DEF_SINCE='__DEFSINCE__',KEY='packPace1',SEQ=0,HOURS=[];
function $(id){return document.getElementById(id);}
function esc(s){return String(s==null?'':s).replace(/[&<>"']/g,function(c){return '&#'+c.charCodeAt(0)+';';});}
function hr(h){return (h%12||12)+(h<12?' AM':' PM');}
function num(v,d){return v==null?'–':Number(v).toLocaleString('en-US',{maximumFractionDigits:d==null?1:d});}
function dur(s){if(s==null)return '–';s=Math.round(s);return Math.floor(s/60)+':'+('0'+s%60).slice(-2);}
function pct(v){return v==null?'–':(v>0?'+':v<0?'−':'')+Math.abs(v).toFixed(Math.abs(v)<10?1:0)+'%';}
function cls(v){return v==null||Math.abs(v)<0.05?'flat':v>0?'up':'down';}
function chg(v){return '<span class="chg '+cls(v)+'">'+(v==null?'–':(v>0.05?'▲ ':v<-0.05?'▼ ':'')+pct(v))+'</span>';}
function when(s){var p=s.split(/[- :]/),M=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];return M[+p[1]-1]+' '+(+p[2])+', '+(+p[3]%12||12)+':'+p[4]+(+p[3]<12?' AM':' PM');}
function days(n){return n+(n===1?' day':' days');}

function restore(){var s={};try{s=JSON.parse(localStorage.getItem(KEY)||'{}')||{};}catch(e){}
  $('fSince').value=s.since||DEF_SINCE;$('fDays').value=s.days||'14';if(!$('fDays').value)$('fDays').value='14';}
function save(){try{localStorage.setItem(KEY,JSON.stringify({since:$('fSince').value,days:$('fDays').value}));}catch(e){}}
function fail(m){$('out').innerHTML='<div class="card empty">'+esc(m)+'</div>';}

function load(){
  if(!$('fSince').value){fail('Choose when the change started.');return;}
  save();var q=++SEQ,w=$('fWorker').value;
  var u='/api/pack-pace?since='+encodeURIComponent($('fSince').value)+'&days='+$('fDays').value+
    ($('fUntil').value?'&until='+encodeURIComponent($('fUntil').value):'')+(w?'&worker='+encodeURIComponent(w):'');
  fetch(u).then(function(r){return r.json().catch(function(){return {ok:false,error:'Could not load the numbers. Reload the page.'};});}).then(function(d){
    if(q!==SEQ)return;                       // an older answer must not overwrite a newer choice
    if(!d.ok){fail(d.error||'Could not load the numbers.');return;}
    var names=d.names.slice();if(w&&names.indexOf(w)<0)names.push(w);
    $('fWorker').innerHTML='<option value="">All packers</option>'+names.map(function(n){return '<option value="'+esc(n)+'">'+esc(n)+'</option>';}).join('');
    $('fWorker').value=w;render(d);
  }).catch(function(){if(q===SEQ)fail('No connection. Try again.');});
}

function verdict(d){
  var who=d.worker?esc(d.worker):'The team',t,s='',sw=d.swing!=null?'On an ordinary day before the change the pace moved about '+num(d.swing)+'% up or down.':'';
  if(d.verdict==='faster'){t=who+' packs clearly faster';s='The gain is bigger than the normal day-to-day swing. '+sw;}
  else if(d.verdict==='slower'){t=who+' packs clearly slower';s='The drop is bigger than the normal day-to-day swing. '+sw;}
  else if(d.verdict==='same'){t='No real change';s='The difference is inside the normal day-to-day swing. '+sw;}
  else if(d.verdict==='none'){t='Not enough to compare';s='There is no packing at the same hours in both periods.';}
  else if(d.swing==null){t='Too early to tell';s='There are not enough packing days to compare yet.';}
  else{t='Too early to tell';s='Only '+days(d.after_days)+' of packing since the change. Wait for at least '+d.min_after_days+'. '+sw;}
  if(d.items_change!=null&&Math.abs(d.items_change)>=10)
    s+=' The boxes changed too: '+pct(d.items_change)+' items per box, so part of the difference can come from '+(d.items_change<0?'lighter':'heavier')+' boxes.';
  return '<div class="card verdict"><div class="big '+cls(d.change)+'">'+pct(d.change)+'</div><div class="vt"><b>'+t+'</b><span class="note">'+s+'</span></div></div>';
}
function stat(l,v,s){return '<div class="stat"><div class="l">'+l+'</div><div class="v">'+v+'</div><div class="s">'+s+'</div></div>';}

function render(d){
  var b=d.before,a=d.after;HOURS=d.hours;
  if(!b.boxes&&!a.boxes){fail('No packing was recorded in these dates.');return;}
  var h=verdict(d)+'<div class="stats">'+
    stat('Boxes per packing hour',num(b.pace)+' → '+num(a.pace),'all hours together')+
    stat('Minutes per box',dur(b.sec_per_box)+' → '+dur(a.sec_per_box),'breaks over 10 min left out')+
    (d.worker?stat('Packing hours',num(b.hours)+' → '+num(a.hours),days(b.days)+' → '+days(a.days))
             :stat('Same packers',chg(d.same_packers),'each against their own pace'))+
    stat('Boxes',num(b.boxes,0)+' → '+num(a.boxes,0),days(b.days)+' → '+days(a.days)+(d.worker?'':', '+b.packers+' → '+a.packers+' packers'))+'</div>';
  h+='<div class="card"><h2>By hour of the day</h2><div class="note">Boxes per packing hour. The percent compares the same hour before and after.</div>'+
    '<div class="legend"><span><i style="background:var(--bar-b)"></i>Before: '+when(d.from)+' to '+when(d.since)+'</span><span><i style="background:var(--bar-a)"></i>After: '+when(d.since)+' to '+when(d.until)+'</span></div>'+
    chart(d.hours)+'<details><summary>Show the numbers</summary><div class="scroll"><table><thead><tr><th>Hour</th><th>Before</th><th>After</th><th>Change</th><th>Boxes before</th><th>Boxes after</th></tr></thead><tbody>'+
    d.hours.map(function(r){return '<tr><td>'+hr(r.hour)+'</td><td>'+num(r.before_pace)+'</td><td>'+num(r.after_pace)+'</td><td>'+chg(r.change)+'</td><td>'+num(r.before_boxes,0)+'</td><td>'+num(r.after_boxes,0)+'</td></tr>';}).join('')+
    '</tbody></table></div></details></div>';
  h+='<div class="card"><h2>By packer</h2><div class="note">Click a name to see that packer hour by hour. A percent shows once there is an hour of packing on both sides.</div><div class="scroll"><table><thead><tr><th>Packer</th><th>Before</th><th>After</th><th>Change</th><th>Minutes per box after</th><th>Boxes after</th><th>Packing hours after</th></tr></thead><tbody>'+
    d.packers.map(function(r){return '<tr><td><button type="button" class="pk" data-n="'+esc(r.name)+'">'+esc(r.name)+'</button></td><td>'+num(r.before_pace)+'</td><td>'+num(r.after_pace)+'</td><td>'+chg(r.change)+'</td><td>'+dur(r.after_pace?3600/r.after_pace:null)+'</td><td>'+num(r.after_boxes,0)+'</td><td>'+num(r.after_hours)+'</td></tr>';}).join('')+
    '</tbody></table></div></div>'+
    '<p class="note">A box is one tracking number per packer per day. Its time runs from the packer’s previous box, so work between two videos counts.</p>';
  $('out').innerHTML=h;
}
function chart(hs){
  var mx=0;hs.forEach(function(r){mx=Math.max(mx,r.before_pace||0,r.after_pace||0);});mx=mx||1;
  return '<div class="plot"><div class="cols">'+hs.map(function(r,i){
    function bar(v,c){return '<i style="height:'+(v?Math.max(1.5,100*v/mx):0)+'%;background:var('+c+')"></i>';}
    return '<div class="col" tabindex="0" data-i="'+i+'" aria-label="'+hr(r.hour)+': '+num(r.before_pace)+' before, '+num(r.after_pace)+' after, change '+pct(r.change)+'"><div class="c '+cls(r.change)+'">'+(r.change==null?'':pct(r.change))+'</div><div class="p">'+bar(r.before_pace,'--bar-b')+bar(r.after_pace,'--bar-a')+'</div><div class="x">'+hr(r.hour)+'</div></div>';
  }).join('')+'</div></div>';
}
function tip(el){var r=HOURS[+el.getAttribute('data-i')],t=$('tip');if(!r)return;
  t.innerHTML='<b>'+hr(r.hour)+' to '+hr((r.hour+1)%24)+'</b><br>Before: '+num(r.before_pace)+' an hour ('+num(r.before_boxes,0)+' boxes)<br>After: '+num(r.after_pace)+' an hour ('+num(r.after_boxes,0)+' boxes)<br>Change: '+pct(r.change);
  t.style.display='block';var q=el.getBoundingClientRect(),w=t.offsetWidth;
  t.style.left=Math.max(8,Math.min(innerWidth-w-8,q.left+q.width/2-w/2))+'px';t.style.top=Math.max(8,q.top-t.offsetHeight-6)+'px';}
function col(e){return e.target.closest?e.target.closest('.col'):null;}
$('out').addEventListener('mouseover',function(e){var c=col(e);if(c)tip(c);else $('tip').style.display='none';});
$('out').addEventListener('mouseleave',function(){$('tip').style.display='none';});
$('out').addEventListener('focusin',function(e){var c=col(e);if(c)tip(c);});
$('out').addEventListener('focusout',function(){$('tip').style.display='none';});
addEventListener('scroll',function(){$('tip').style.display='none';},true);
$('out').addEventListener('click',function(e){var b=e.target.closest('.pk');if(!b)return;$('fWorker').value=b.getAttribute('data-n');load();scrollTo(0,0);});
['fSince','fUntil','fDays','fWorker'].forEach(function(id){$(id).addEventListener('change',load);});
$('reset').addEventListener('click',function(){try{localStorage.removeItem(KEY);}catch(e){}$('fUntil').value='';$('fWorker').value='';restore();load();});
restore();load();
</script></body></html>'''
