# New inventory screen (Option B — "Focused Catalog"). Served at /admin/inventory2 so the live
# /admin/inventory is never touched until Ofir flips over. Wired to the real APIs:
#   GET  /api/products/catalog?q=&filter=   -> {items, counts, is_admin}
#   POST /api/products                       -> save one product (also inline price edits)
#   POST /api/products/bulk                  -> set cost/target/reorder/category, archive, delete
#   GET  /api/product/<sku>                  -> detail
#   GET  /api/product/<sku>/moves            -> stock history
#   POST /api/product/<sku>/image            -> photo
#   POST /api/product/<sku>/gen-barcode      -> internal barcode
#   GET  /api/product/<sku>/label.pdf        -> printable label
# Placeholders: __NAVBAR__ __NAVBAR_CSS__ __NAME__ __ISADMIN__
from templates import _FONT

INVENTORY2_HTML = r'''<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
''' + _FONT + r'''
<title>Inventory</title>
__NAVBAR_CSS__
<style>
:root{--ink:#1f2430;--t2:#5b616e;--t3:#8a909c;--line:#e8e6e1;--line2:#f0eeea;--bg:#f6f5f2;--card:#fff;--pri:#2b2f3a;
--emer:#047857;--emer-bg:#ecfdf5;--amber:#b45309;--amber-bg:#fef7ec;--rose:#be123c;--rose-bg:#fdf2f4;--accent:#6d5efc;--accent-bg:#f0eefe;}
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:'DM Sans',ui-sans-serif,system-ui,sans-serif;background:var(--bg);color:var(--ink);font-size:14px;line-height:1.55}
.num{font-variant-numeric:tabular-nums}
.wrap{max-width:1200px;margin:0 auto;padding:22px 24px 70px}
.top{display:flex;align-items:center;gap:12px;margin-bottom:18px}
.top h1{font-size:23px;font-weight:800;letter-spacing:-.02em}.top h1 small{color:var(--t3);font-weight:600;font-size:13px;margin-left:8px}
.top .sp{flex:1}
.btn{border:1px solid var(--line);background:var(--card);border-radius:10px;padding:9px 14px;font-size:13.5px;font-weight:600;color:var(--ink);cursor:pointer;display:inline-flex;align-items:center;gap:7px;text-decoration:none}
.btn:hover{background:#fcfcfb}.btn.pri{background:var(--pri);color:#fff;border-color:var(--pri)}.btn.sm{padding:7px 11px;font-size:13px}
.btn:disabled{opacity:.5;cursor:default}
.stats{display:grid;grid-template-columns:repeat(5,1fr);gap:12px;margin-bottom:20px}
.stat{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px 16px}
.stat .l{font-size:12px;color:var(--t2);font-weight:600}.stat .v{font-size:23px;font-weight:800;letter-spacing:-.02em;margin-top:3px}
.stat .v.bad{color:var(--rose)}.stat .v.warn{color:var(--amber)}
/* stock value: units and money for exactly the products the filters show (admin sees the money) */
.vcard{display:grid;grid-template-columns:1.25fr 1.15fr 1fr;background:var(--card);border:1px solid var(--line);border-radius:18px;margin-bottom:12px}
.vcard>div{padding:18px 22px;min-width:0}.vcard>div+div{border-left:1px solid var(--line2)}
.vcard.plain{grid-template-columns:1fr}
.vl{font-size:12.5px;color:var(--t2);font-weight:600}
.vbig{font-size:36px;font-weight:800;letter-spacing:-.03em;line-height:1.15;margin-top:2px}
.vs{font-size:13px;color:var(--t2);margin-top:4px}.vs b{color:var(--ink);font-weight:700}
.vtrack{height:8px;border-radius:8px;background:#f3dcb0;margin:11px 0 9px;overflow:hidden}.vtrack i{display:block;height:100%;background:var(--emer);border-radius:8px 0 0 8px}
.vrow{display:flex;justify-content:space-between;gap:12px;align-items:baseline}.vrow+.vrow{margin-top:11px;padding-top:11px;border-top:1px solid var(--line2)}
.vrow b{font-size:17px;font-weight:800;letter-spacing:-.01em}.vrow .vs{margin-top:0;font-size:11.5px}
.vscope{display:none;align-items:center;gap:10px;background:var(--accent-bg);border-radius:12px;padding:9px 14px;margin-bottom:12px;font-size:13px;font-weight:600}
.vscope.on{display:flex}.vscope .sp{flex:1}
.vclear{border:none;background:none;color:var(--accent);font:inherit;font-weight:700;cursor:pointer;padding:3px 4px}
.fcard{display:flex;align-items:stretch;background:var(--card);border:1px solid var(--line);border-radius:18px;margin-bottom:12px}
.fcard>div{flex:1 1 0;padding:15px 22px;min-width:0}.fcard>.op{flex:0 0 auto;padding:0;align-self:center;font-size:20px;font-weight:700;color:var(--t3)}.fcard .sg{display:none}
.fcard .fv{font-size:25px;font-weight:800;letter-spacing:-.02em;line-height:1.2;margin-top:2px}.fcard .vs{font-size:12.5px;margin-top:3px}
.linkbtn{border:none;background:none;color:var(--accent);font:inherit;font-weight:700;cursor:pointer;padding:0;text-align:left}
.checks{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-bottom:12px}
.past{font-size:13px;color:var(--t2);margin-bottom:20px}.past ul{margin:8px 0 0 18px}.past li{margin-top:3px}.past b{color:var(--ink)}
.inv{background:var(--card);border:1px solid var(--line);border-radius:14px;margin-bottom:10px;overflow:hidden}.inv.wait{border-color:#f0d49a;background:var(--amber-bg)}
.inv summary,.inv .ih{display:flex;gap:14px;align-items:baseline;padding:13px 16px;cursor:pointer;flex-wrap:wrap}.inv .ih{cursor:default}
.inv summary b,.inv .ih b{font-size:14.5px}.inv .sp{flex:1}.inv table{width:100%;border-collapse:collapse;font-size:13px}
.inv td,.inv th{padding:7px 16px;border-top:1px solid var(--line2);text-align:left}.inv th{font-size:10.5px;color:var(--t3);text-transform:uppercase;letter-spacing:.4px}.inv .r{text-align:right;font-variant-numeric:tabular-nums}
.ck{display:flex;flex-direction:column;justify-content:flex-start;text-align:left;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:12px 14px;cursor:pointer;font:inherit;color:inherit;text-decoration:none;min-width:0}
.ck:hover{background:#fcfcfb}.ck.on{border-color:var(--ink);box-shadow:inset 0 0 0 1px var(--ink)}
.ck .ct{font-size:13px;font-weight:700;display:flex;align-items:center;gap:7px}.ck .cd{font-size:12px;color:var(--t2);margin-top:3px;line-height:1.45}
.ck .ct i{width:8px;height:8px;border-radius:50%;background:var(--emer);flex:0 0 8px}.ck.bad .ct i{background:var(--rose)}.ck.warn .ct i{background:#e0a030}
.fsel{border:1px solid var(--line);border-radius:999px;padding:7px 11px;font:inherit;font-size:12.5px;font-weight:600;color:var(--t2);background:var(--card);cursor:pointer;outline:none;max-width:210px}
.fsel.on{border-color:var(--ink);color:var(--ink)}#fbar{display:flex;gap:8px;flex-wrap:wrap}.fbar .sp{flex:1}
.searchbar{margin-bottom:12px}
.search{position:relative}.search input{width:100%;border:1px solid var(--line);border-radius:12px;padding:12px 14px 12px 40px;font-size:14px;background:var(--card);outline:none}
.search input:focus{border-color:var(--accent);box-shadow:0 0 0 4px var(--accent-bg)}.search .mg{position:absolute;left:14px;top:12px;color:var(--t3)}
.fbar{display:flex;gap:8px;align-items:center;margin-bottom:12px;flex-wrap:wrap}
.fchip{border:1px solid var(--line);background:var(--card);border-radius:999px;padding:7px 13px;font-size:12.5px;font-weight:600;color:var(--t2);cursor:pointer;white-space:nowrap}
.fchip.on{background:var(--ink);color:#fff;border-color:var(--ink)}.fchip .n{opacity:.55;margin-left:5px}
.bulkbar{display:none;align-items:center;gap:9px;background:var(--ink);color:#fff;border-radius:14px;padding:10px 14px;margin-bottom:12px;flex-wrap:wrap}
.bulkbar.on{display:flex}.bulkbar b{font-weight:800}.bulkbar .sp{flex:1}
.bulkbar .bb{border:1px solid rgba(255,255,255,.22);background:rgba(255,255,255,.08);color:#fff;border-radius:9px;padding:7px 11px;font-size:12.5px;font-weight:600;cursor:pointer}
.bulkbar .bb:hover{background:rgba(255,255,255,.17)}.bulkbar .bb.danger{border-color:rgba(248,113,113,.55);color:#fecaca}
.setgrp{display:flex;align-items:center;gap:6px;background:rgba(255,255,255,.1);border-radius:10px;padding:4px 4px 4px 9px}
.setgrp .c2{color:rgba(255,255,255,.6);font-size:12.5px}
.setgrp input{width:72px;border:none;background:rgba(255,255,255,.14);border-radius:7px;padding:6px 8px;color:#fff;font-size:12.5px;outline:none}
.setgrp input::placeholder{color:rgba(255,255,255,.5)}
.list{background:var(--card);border:1px solid var(--line);border-radius:18px}
.lhead{display:flex;align-items:stretch;gap:16px;padding:12px 18px;border-bottom:1px solid var(--line);font-size:10.5px;font-weight:800;color:var(--t3);text-transform:uppercase;letter-spacing:.5px;position:sticky;top:0;z-index:5;background:var(--card);border-radius:18px 18px 0 0}
.lhead .grow{display:flex;align-items:center}
.lhead .dc{flex-direction:row;gap:4px;justify-content:flex-end}
.sortable{cursor:pointer;user-select:none}.sortable:hover{color:var(--ink)}.sortable.on{color:var(--ink)}
.sar{font-style:normal;font-size:9px}
.chk{width:17px;height:17px;flex:0 0 17px;cursor:pointer;accent-color:var(--accent)}.chkcell{flex:0 0 17px}
.item{display:flex;align-items:stretch;gap:16px;padding:13px 18px;border-bottom:1px solid var(--line2)}
.item .thumb,.item .rowchk{align-self:center}.item .grow{display:flex;flex-direction:column;justify-content:center}
.item:last-child{border-bottom:none}.item:hover{background:#fbfbfa}
.thumb{width:44px;height:44px;border-radius:11px;background:var(--line2);display:flex;align-items:center;justify-content:center;font-size:19px;flex:0 0 44px;object-fit:cover;overflow:hidden}
.thumb img{width:100%;height:100%;object-fit:cover}
.grow{flex:0 1 380px;min-width:0;cursor:pointer}
.name{font-weight:700;font-size:14.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.sub{color:var(--t3);font-size:12.5px;margin-top:1px;font-family:ui-monospace,Menlo,monospace;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rowdata{display:flex;align-items:stretch;gap:16px;flex:0 0 auto}
.dc{flex:0 0 auto;display:flex;flex-direction:column;justify-content:center;border-left:1px solid var(--line2);padding-left:16px}
.dc.cost,.dc.target{width:98px;text-align:right}.dc.margin{width:66px;text-align:center;align-items:center}.dc.status{width:146px;text-align:center;align-items:center}
.dc.value{width:104px;text-align:right;align-items:flex-end;font-weight:700;font-variant-numeric:tabular-nums}.lhead .dc{align-items:center}.lhead .dc.status{justify-content:center}
.dc.flow{width:92px;text-align:right;align-items:flex-end;font-variant-numeric:tabular-nums;font-size:12.5px;line-height:1.5;color:var(--t2)}.dc.flow b{color:var(--ink);font-weight:700}.lhead .dc.flow{font-size:inherit;color:inherit;line-height:inherit;text-transform:uppercase}
.dc.value .nov{color:var(--t3);font-weight:600}.dc.value .noc{color:var(--amber);font-size:12px}
.dc .ml{display:none}
.inp{position:relative}
.inp input{width:100%;border:1px solid transparent;border-radius:9px;padding:7px 9px 7px 20px;font-size:13.5px;text-align:right;background:transparent;outline:none;color:var(--ink);font-variant-numeric:tabular-nums}
.inp input:hover{border-color:var(--line);background:#fcfcfb}.inp input:focus{border-color:var(--accent);background:#fff;box-shadow:0 0 0 3px var(--accent-bg)}
.inp .cur{position:absolute;left:8px;top:7px;color:var(--t3);font-size:12.5px;pointer-events:none}
.inp.need input{border-color:#f0d49a;background:var(--amber-bg)}.inp.need .cur{color:var(--amber)}
.margincol{font-weight:700;font-variant-numeric:tabular-nums}
.m-ok{color:var(--emer)}.m-mid{color:var(--amber)}.m-lo{color:var(--rose)}.m-na{color:var(--t3)}
.tag{display:inline-flex;align-items:center;gap:6px;border-radius:999px;padding:5px 11px;font-size:12px;font-weight:700}
.tag.ok{background:var(--emer-bg);color:var(--emer)}.tag.low{background:var(--amber-bg);color:var(--amber)}
.tag.out,.tag.neg{background:var(--rose-bg);color:var(--rose)}.tag.na{background:#f1f0ec;color:var(--t2)}
.dot{width:7px;height:7px;border-radius:50%}
.hint{display:flex;align-items:center;gap:8px;margin-top:10px;color:var(--t3);font-size:12px}
.saved{font-size:11px;color:var(--emer);font-weight:700;opacity:0;transition:opacity .2s}.saved.show{opacity:1}
.empty{padding:40px;text-align:center;color:var(--t3)}
.pager{display:flex;align-items:center;gap:12px;margin-top:14px;flex-wrap:wrap;color:var(--t2);font-size:13px;font-variant-numeric:tabular-nums}
.pager select{border:1px solid var(--line);border-radius:9px;padding:7px 9px;font:inherit;background:#fff;outline:none;cursor:pointer}
.pager .pbtn{border:1px solid var(--line);background:#fff;border-radius:9px;padding:7px 12px;font-weight:600;cursor:pointer;color:var(--ink)}
.pager .pbtn:hover:not(:disabled){background:#fcfcfb}.pager .pbtn:disabled{opacity:.4;cursor:default}
.pager .sp{flex:1}
/* product panel */
.panelframe{position:fixed;inset:0;z-index:300;background:var(--bg);display:none;flex-direction:column}
.panelframe.on{display:flex}
.panelbar{display:flex;align-items:center;gap:12px;padding:12px 18px;border-bottom:1px solid var(--line);background:#fff;flex:0 0 auto}
.panelbar .pbtitle{font-weight:800;font-size:15px;letter-spacing:-.01em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.panelbar .pbtitle span{color:var(--t3);font-weight:600;font-family:ui-monospace,Menlo,monospace;font-size:12px}
.panelbar .sp{flex:1}.panelbar .closebtn{background:var(--ink);color:#fff;border-color:var(--ink)}
.panelscroll{flex:1;overflow:auto}
.panelbody{max-width:980px;margin:0 auto;padding:22px}
.prod{display:grid;grid-template-columns:300px 1fr;gap:22px;align-items:start}
.pcol-l{position:sticky;top:0;display:flex;flex-direction:column;gap:14px}
.photo{background:#fff;border:1px solid var(--line);border-radius:18px;padding:16px;text-align:center}
.photo .ph{width:100%;aspect-ratio:1;border-radius:14px;background:linear-gradient(135deg,#f4f2ee,#eceae4);display:flex;align-items:center;justify-content:center;font-size:66px;overflow:hidden}
.photo .ph img{width:100%;height:100%;object-fit:cover}
.photo .pb{display:flex;gap:8px;margin-top:12px}.photo .pb .btn{flex:1;justify-content:center}
.idcard{background:#fff;border:1px solid var(--line);border-radius:16px;padding:16px}
.idcard .tags{display:flex;gap:7px;flex-wrap:wrap;margin-top:10px}
.pcol-r{display:flex;flex-direction:column;gap:16px}
.panel{background:#fff;border:1px solid var(--line);border-radius:18px;padding:20px 22px}
.panel h3{font-size:12.5px;font-weight:800;color:var(--t2);letter-spacing:.3px;margin-bottom:16px;display:flex;align-items:center;gap:8px}
.fg{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.fld label{display:block;font-size:11.5px;font-weight:700;color:var(--t2);margin-bottom:5px}
.fld input{width:100%;border:1px solid var(--line);border-radius:10px;padding:10px 12px;font-size:14px;outline:none;background:#fdfdfc;font-variant-numeric:tabular-nums}
.fld input:focus{border-color:var(--accent);box-shadow:0 0 0 4px var(--accent-bg);background:#fff}.fld.full{grid-column:1/3}
.bcrow{display:flex;gap:8px}.bcrow input{flex:1}
.pricevis{display:grid;grid-template-columns:1fr 1fr 1fr;gap:14px;margin-bottom:16px}
.pricevis .cell label{font-size:11.5px;font-weight:700;color:var(--t2)}
.pricevis .cell input{width:100%;border:1px solid var(--line);border-radius:10px;padding:10px 12px;font-size:16px;font-weight:700;margin-top:5px;outline:none;font-variant-numeric:tabular-nums}
.pricevis .cell input:focus{border-color:var(--accent);box-shadow:0 0 0 4px var(--accent-bg)}
.marginband{background:#0f1729;border-radius:16px;padding:18px 20px;color:#fff;display:flex;align-items:center;gap:20px}
.marginband .n{font-size:28px;font-weight:800;letter-spacing:-.02em;line-height:1}
.marginband .cap{font-size:11px;text-transform:uppercase;letter-spacing:.6px;opacity:.65;font-weight:700;margin-bottom:4px}
.marginband .track{flex:1;height:10px;background:rgba(255,255,255,.14);border-radius:8px;overflow:hidden}
.marginband .track i{display:block;height:100%;background:linear-gradient(90deg,#34d399,#10b981);border-radius:8px}
.sgrid{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-bottom:6px}
.sbox{background:#fafaf8;border:1px solid var(--line);border-radius:14px;padding:14px 16px;text-align:center}
.sbox .l{font-size:11px;color:var(--t2);font-weight:700;text-transform:uppercase;letter-spacing:.4px}.sbox .v{font-size:22px;font-weight:800;margin-top:4px}
.note{background:var(--amber-bg);border:1px solid #f6e3c4;border-radius:12px;padding:13px 15px;font-size:13.5px;color:#7c4a12;line-height:1.55;white-space:pre-wrap}
.tl .r{display:flex;gap:14px;align-items:center;padding:10px 0;border-bottom:1px solid var(--line2)}.tl .r:last-child{border:none}
.tl .dt{font-size:12.5px;color:var(--t2);width:140px;flex:0 0 140px;font-variant-numeric:tabular-nums}
.tl .q{font-weight:800;width:44px;flex:0 0 44px;font-variant-numeric:tabular-nums;color:var(--rose)}.tl .q.pos{color:var(--emer)}
.tl .ev{font-size:13px;color:var(--ink)}
.psave{position:sticky;bottom:0;background:#fff;border-top:1px solid var(--line);padding:12px 18px;display:flex;align-items:center;gap:10px;flex:0 0 auto}
.psave .sp{flex:1}
.toast{position:fixed;bottom:22px;right:22px;background:var(--emer);color:#fff;padding:12px 18px;border-radius:11px;font-weight:700;z-index:400;display:none}.toast.err{background:var(--rose)}.toast.show{display:block}
/* import-invoice modal */
.imodal{position:fixed;inset:0;z-index:320;background:rgba(31,36,48,.42);display:none;align-items:flex-start;justify-content:center;padding:26px;overflow:auto}
.imodal.on{display:flex}
.ibox{background:var(--bg);border:1px solid var(--line);border-radius:18px;max-width:980px;width:100%;box-shadow:0 30px 70px rgba(0,0,0,.22)}
.ihd{display:flex;align-items:center;gap:10px;padding:15px 20px;border-bottom:1px solid var(--line)}
.ihd h3{font-size:16px;font-weight:800}.ihd .sp{flex:1}
.ibody{padding:16px 20px}
.idrop{display:flex;gap:12px;align-items:center;flex-wrap:wrap}
.itable{width:100%;border-collapse:collapse;margin-top:14px;font-size:13px}
.itable th{text-align:left;font-size:10px;font-weight:800;color:var(--t3);text-transform:uppercase;letter-spacing:.4px;padding:8px;border-bottom:1px solid var(--line)}
.itable td{padding:7px 8px;border-bottom:1px solid var(--line2);vertical-align:middle}
.itable input{border:1px solid var(--line);border-radius:8px;padding:6px 8px;font-size:13px;font-family:inherit;width:100%;font-variant-numeric:tabular-nums}
.isame{max-width:190px;padding:7px 8px;border:1px solid #f59e0b;border-radius:8px;font:inherit;font-size:12.5px;background:#fff;color:inherit}
.imatch{font-size:11px;font-weight:800;border-radius:999px;padding:3px 9px;white-space:nowrap}
.imatch.y{background:var(--emer-bg);color:var(--emer)}.imatch.n{background:#f1f0ec;color:var(--t2)}
.icode{font-family:ui-monospace,Menlo,monospace;font-weight:800;color:var(--accent)}
.icodein{font-family:ui-monospace,Menlo,monospace;font-weight:800;color:var(--accent);border:1px solid var(--line);border-radius:8px;padding:6px 9px;width:150px;outline:none;background:var(--card)}
.icodein:focus{border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-bg)}
.icodein::placeholder{color:var(--amber);font-family:'DM Sans',sans-serif;font-weight:600}
.isub{font-family:ui-monospace,Menlo,monospace;font-size:11px;color:var(--t3);margin-top:2px}
.subrow{display:flex;align-items:center;gap:8px;margin-top:2px;flex-wrap:wrap}
.bcwrap{display:inline-flex;align-items:center;gap:4px;border:1px solid var(--line);border-radius:8px;padding:2px 7px;background:var(--card)}
.bcwrap.need{border-color:var(--amber);background:var(--amber-bg)}
.bcwrap .bcico{color:var(--t3);font-size:12px}
.bcedit{border:none;background:none;outline:none;font-family:ui-monospace,Menlo,monospace;font-size:12px;color:var(--ink);width:120px;padding:1px 0}
.bcedit::placeholder{color:var(--amber);font-family:'DM Sans',sans-serif;font-weight:600}
.ift{display:flex;gap:10px;align-items:center;padding:14px 20px;border-top:1px solid var(--line)}.ift .sp{flex:1}
.ift select{border:1px solid var(--line);border-radius:8px;padding:7px 9px;font:inherit;background:var(--bg)}
@media(max-width:760px){
  .wrap{padding:16px 14px 50px}.top{flex-wrap:wrap;gap:8px}.top h1{flex:1 1 100%}
  .stats{grid-template-columns:1fr 1fr;gap:10px}.stat .v{font-size:20px}
  .vcard{grid-template-columns:1fr}.vcard>div{padding:14px 16px}.vcard>div+div{border-left:none;border-top:1px solid var(--line2)}.vbig{font-size:31px}
  .fcard{flex-wrap:wrap}.fcard>div{flex:1 1 40%;padding:13px 16px}.fcard>.op{display:none}.fcard .sg{display:inline}.dc.flow{order:6}.rowdata .dc.flow{text-align:left;align-items:flex-start}
  .checks{grid-template-columns:1fr 1fr}.fbar .sp{display:none}.fsel{flex:1 1 40%;max-width:none}
  #fbar{flex:1 1 100%;flex-wrap:nowrap;overflow-x:auto;padding-bottom:4px}.fchip{flex:0 0 auto}
  .bulkbar .sp{display:none}.setgrp{flex:1 1 100%}
  .lhead{display:none}
  .item{flex-wrap:wrap;align-items:flex-start;gap:8px 12px;padding:14px}
  .grow{flex:1 1 calc(100% - 72px);order:2}.item .rowchk{order:1;margin-top:6px}.item .thumb{order:1}
  .rowdata{order:3;flex:1 1 100%;display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:4px}
  .dc{width:auto!important;text-align:left;border-left:none;padding-left:0;align-items:flex-start}
  .dc .ml{display:block;font-size:10px;font-weight:800;color:var(--t3);text-transform:uppercase;letter-spacing:.4px;margin-bottom:4px}
  .dc.cost{order:1}.dc.target{order:2}.dc.value{order:3;font-size:18px}.dc.status{order:4}.dc.margin{order:5}
  .rowdata .dc.value,.rowdata .dc.status,.rowdata .dc.margin{text-align:left;align-items:flex-start}
  .dc.cost,.dc.target{background:#fafaf8;border:1px solid var(--line);border-radius:12px;padding:8px 10px}
  .dc.margin,.dc.status{display:flex;flex-direction:column;justify-content:center}.dc.margin .margincol{font-size:18px}
  .inp input{text-align:left;padding:8px 10px 8px 20px;border:1px solid var(--line);background:#fff;width:100%}.inp .cur{top:9px}
  .prod{grid-template-columns:1fr;gap:14px}.pcol-l{position:static}.pricevis{grid-template-columns:1fr}.fg{grid-template-columns:1fr}.fld.full{grid-column:auto}.sgrid{grid-template-columns:1fr}.marginband{flex-wrap:wrap;gap:12px}
}
</style></head><body>
__NAVBAR__
<div class="wrap">
  <div class="top">
    <h1>📦 Inventory <small>__NAME__ · new</small></h1>
    <div class="sp"></div>
    <button class="btn" id="importBtn">📑 Import invoice</button>
    <button class="btn" id="invBtn" style="display:none">Invoices</button>
    <a class="btn" href="/api/products/export.csv" title="Download the whole catalog as CSV">⬇ Export</a>
    <button class="btn" id="cleanBtn" style="display:none" title="Archive products whose barcode is actually a shipping tracking number">🧹 Clean junk</button>
    <button class="btn pri" id="newBtn">+ New product</button>
  </div>
  <div id="value"></div>
  <div id="flow"></div>
  <div class="checks" id="checks"></div>
  <div class="past" id="past" style="display:none"><button type="button" class="linkbtn" id="pastBtn">Check past orders for units that never came off stock</button><div id="pastOut"></div></div>
  <div class="searchbar"><div class="search"><span class="mg">⌕</span><input id="q" placeholder="Search by name, SKU or barcode…"></div></div>
  <div class="fbar"><span id="fbar"></span><span class="sp"></span>
    <select class="fsel" id="fCat" aria-label="Category"><option value="">All categories</option></select>
    <select class="fsel" id="fBand" aria-label="Unit cost" style="display:none"><option value="">Any unit cost</option><option value="0-5">Under $5</option><option value="5-15">$5 to $15</option><option value="15-40">$15 to $40</option><option value="40-">$40 and up</option></select>
  </div>
  <div class="vscope" id="scope"></div>
  <div class="bulkbar" id="bulkbar">
    <b id="bulkCount">0 selected</b>
    <div class="setgrp"><span class="c2">$</span><input id="bulkVal" placeholder="value"><button class="bb" data-set="cost">Set cost</button><button class="bb" data-set="target">Set target</button><button class="bb" data-set="reorder">Set reorder</button></div>
    <button class="bb" data-act="category">🏷️ Set category</button>
    <div class="sp"></div>
    <button class="bb" data-act="archive">🗄️ Archive</button>
    <button class="bb danger" data-act="delete">🗑️ Delete</button>
    <button class="bb" data-act="clear">Clear</button>
  </div>
  <div class="list"><div class="lhead" id="lhead">
    <div class="chkcell"><input type="checkbox" class="chk" id="selAll"></div>
    <div style="flex:0 0 44px"></div><div class="grow sortable" data-sort="name">Product<i class="sar"></i></div>
    <div class="rowdata">
      <div class="dc cost sortable" data-sort="cost">Cost<i class="sar"></i></div>
      <div class="dc target sortable" data-sort="target">Target<i class="sar"></i></div>
      <div class="dc margin sortable" data-sort="margin">Margin<i class="sar"></i></div>
      <div class="dc flow">In / out</div>
      <div class="dc status sortable" data-sort="status">In stock<i class="sar"></i></div>
      <div class="dc value sortable" id="hValue" data-sort="value" style="display:none">Value<i class="sar"></i></div>
    </div>
  </div><div id="rows"><div class="empty">Loading…</div></div></div>
  <div class="hint"><span>✎ Edit Cost/Target/Barcode inline (saves on the spot — scan into the ⌗ barcode box, Enter saves) · ☑ tick rows to bulk-set or archive · click a product to open it.</span><span class="saved" id="savedTick">✓ saved</span></div>
  <div class="pager" id="pager"></div>
</div>

<div class="panelframe" id="panel">
  <div class="panelbar">
    <button class="btn sm" id="pBack">‹ Inventory</button>
    <div class="pbtitle" id="pbTitle">Product</div>
    <div class="sp"></div>
    <button class="btn sm closebtn" id="pClose">✕ Close</button>
  </div>
  <div class="panelscroll"><div class="panelbody"><div class="prod">
    <div class="pcol-l">
      <div class="photo"><div class="ph" id="pPh">🧴</div>
        <input type="file" id="pCamera" accept="image/*" capture="environment" style="display:none">
        <input type="file" id="pFile" accept="image/*" style="display:none">
        <div class="pb"><button class="btn sm" id="pCamBtn">📸 Photo</button><button class="btn sm" id="pUpBtn">🖼️ Upload</button></div>
      </div>
      <div class="idcard">
        <div class="fld"><label>Name *</label><input id="pName" placeholder="Product name"></div>
        <div class="fld" style="margin-top:10px"><label>SKU</label><input id="pSku" readonly style="background:#f3f2ef;color:var(--t2)"></div>
        <div class="tags" id="pTags"></div>
        <a class="btn sm" id="pLabel" href="#" target="_blank" style="margin-top:12px;display:inline-flex">🏷️ Print label</a>
      </div>
    </div>
    <div class="pcol-r">
      <div class="panel"><h3>💲 Pricing &amp; margin</h3>
        <div class="pricevis">
          <div class="cell adminCost"><label>Cost ($)</label><input id="pCost" type="number" step="0.01" placeholder="0.00"></div>
          <div class="cell"><label>Target sell ($)</label><input id="pTarget" type="number" step="0.01" placeholder="0.00"></div>
          <div class="cell"><label>Retail / MSRP ($)</label><input id="pRetail" type="number" step="0.01" placeholder="0.00"></div>
        </div>
        <div class="marginband"><div><div class="cap">Margin at target</div><div class="n" id="pMarginN">—</div></div><div class="track"><i id="pMarginBar" style="width:0%"></i></div></div>
      </div>
      <div class="panel"><h3>📦 Stock &amp; reorder</h3>
        <div class="sgrid">
          <div class="sbox adminOH"><div class="l">On hand</div><input id="pQty" type="number" style="width:100%;border:1px solid var(--line);border-radius:10px;padding:8px;text-align:center;font-size:20px;font-weight:800;margin-top:4px;font-variant-numeric:tabular-nums"></div>
          <div class="sbox"><div class="l">Reorder at</div><input id="pReorder" type="number" style="width:100%;border:1px solid var(--line);border-radius:10px;padding:8px;text-align:center;font-size:20px;font-weight:800;margin-top:4px;font-variant-numeric:tabular-nums"></div>
          <div class="sbox"><div class="l">Status</div><div class="v" id="pStockTag" style="font-size:14px;margin-top:10px"></div></div>
        </div>
      </div>
      <div class="panel"><h3>🏷️ Product details</h3>
        <div class="fg">
          <div class="fld"><label>Category</label><input id="pCat" placeholder="Optional"></div>
          <div class="fld"><label>Variant (shade / size)</label><input id="pVariant" placeholder="e.g. Red, Large"></div>
          <div class="fld"><label>Supplier</label><input id="pSupplier" placeholder="Optional"></div>
          <div class="fld"><label>Parent SKU</label><input id="pParent" placeholder="Groups shades"></div>
          <div class="fld full"><label>Barcode</label><div class="bcrow"><input id="pBarcode" placeholder="Manufacturer barcode — or generate"><button class="btn sm" id="pGenBc">Generate</button></div></div>
        </div>
      </div>
      <div class="panel" id="pNotesPanel" style="display:none"><h3>📝 Scanit notes</h3><div class="note" id="pNotes"></div></div>
      <div class="panel"><h3>🕑 Stock history</h3><div class="tl" id="pHistory"><div style="color:var(--t3);font-size:13px">No movements yet.</div></div></div>
    </div>
  </div></div></div>
  <div class="psave"><span id="pMsg" style="color:var(--t3);font-size:12.5px"></span><div class="sp"></div><button class="btn" id="pCloseB">Close</button><button class="btn pri" id="pSave">Save product</button></div>
</div>
<div class="imodal" id="imodal"><div class="ibox">
  <div class="ihd"><h3>📑 Import supplier invoice</h3><div class="sp"></div><button class="btn sm" id="iClose">✕ Close</button></div>
  <div class="ibody">
    <div class="idrop">
      <input type="file" id="iFile" accept=".pdf,.jpg,.jpeg,.png,.webp">
      <button class="btn pri" id="iRead">Read invoice →</button>
      <span id="iMsg" style="color:var(--t3);font-size:13px"></span>
    </div>
    <div style="font-size:12px;color:var(--t3);margin-top:8px">We read the line items and match each to a product already in your catalog <b>by its UPC/barcode</b> — if the invoice has no UPC we fall back to the supplier code. The matched barcode is saved on the product; new products get an auto SKU.</div>
    <div id="iReviewWrap" style="display:none">
      <table class="itable"><thead><tr>
        <th>Supplier code → barcode</th><th>Product</th><th>In system</th>
        <th style="width:64px">Qty</th><th style="width:78px">Cost $</th><th style="width:78px">Target $</th><th style="width:78px">MSRP $</th>
      </tr></thead><tbody id="iRows"></tbody></table>
    </div>
  </div>
  <div class="ift">
    <label style="font-size:12px;color:var(--t2)">On-hand: <select id="iMode"><option value="add">Add to stock (receive)</option><option value="replace">Replace on-hand (set)</option></select></label>
    <div class="sp"></div>
    <span id="iResult" style="color:var(--t3);font-size:12.5px"></span>
    <button class="btn" id="iCancel">Cancel</button>
    <button class="btn pri" id="iImport" style="display:none">Import all →</button>
  </div>
</div></div>
<div class="imodal" id="vmodal"><div class="ibox">
  <div class="ihd"><h3>Supplier invoices</h3><div class="sp"></div><button class="btn sm" id="vClose">✕ Close</button></div>
  <div class="ibody" id="vBody"></div>
</div></div>
<div class="toast" id="toast"></div>

<script>
var ISADMIN=__ISADMIN__===1, DATA=[], COUNTS={}, FILTER='all', Q='', curSku=null, qTmo, saveTmo, PAGE=1, PER=25, SORT='', DIR='desc', CAT='', BAND='', SUM=null, COUNTED=null, WAITING=null, loadSeq=0;
var $=function(id){return document.getElementById(id);};
function esc(s){var d=document.createElement('div');d.textContent=(s==null?'':String(s));return d.innerHTML;}
function money(v){var n=parseFloat(v);return isNaN(n)?'':n.toFixed(2);}
function toast(t,err){var e=$('toast');e.textContent=t;e.className='toast show'+(err?' err':'');setTimeout(function(){e.className='toast';},1800);}
function flashSaved(){var t=$('savedTick');t.classList.add('show');clearTimeout(saveTmo);saveTmo=setTimeout(function(){t.classList.remove('show');},1200);}
function marginPct(cost,target){cost=parseFloat(cost);target=parseFloat(target);if(!(cost>0)||!(target>0))return null;return Math.round((target-cost)/target*100);}
function mClass(m){return m==null?'m-na':(m>=40?'m-ok':(m>=25?'m-mid':'m-lo'));}
function stockState(oh,ro){oh=parseFloat(oh)||0;ro=parseFloat(ro)||0;if(oh<0)return{k:'neg',t:oh+' below zero'};if(oh===0)return{k:'out',t:'Out of stock'};if(ro>0&&oh<=ro)return{k:'low',t:'Low · '+oh+' left'};return{k:'ok',t:oh+' in stock'};}
var FILTERS=[['all','All'],['instock','In stock'],['low','Low'],['out','Out of stock'],['needscost','Needs cost'],['needstarget','Needs target']];   // chips; CHECKS below are filters too

var CHECKS={nocost:'No cost',negative:'Below zero',dupes:'Listed twice',noscan:'No barcode to scan'};
function usd(v,c){return '$'+Number(v||0).toLocaleString('en-US',{minimumFractionDigits:c?2:0,maximumFractionDigits:c?2:0});}
function int(v){return Number(v||0).toLocaleString('en-US');}
function feed(extra){return fetch('/api/products/catalog?filter='+encodeURIComponent(FILTER)+'&q='+encodeURIComponent(Q)+'&cat='+encodeURIComponent(CAT)+'&band='+encodeURIComponent(BAND)+
  '&page='+PAGE+'&per='+PER+'&sort='+encodeURIComponent(SORT)+'&dir='+DIR+(extra||'')).then(function(r){return r.json();});}
function load(meta){
  var seq=++loadSeq;      // a slow answer to an older filter must not overwrite a newer one
  feed(meta===true?'&meta=1':'').then(function(d){
      if(seq!==loadSeq)return;
      if(!d.ok){toast('Could not load catalog',true);return;}
      DATA=d.items||[];ISADMIN=!!d.is_admin;if(d.categories)fillCategories(d.categories);if(d.counted)COUNTED=d.counted;if(d.waiting)WAITING=d.waiting;
      $('hValue').style.display=$('fBand').style.display=$('invBtn').style.display=$('past').style.display=ISADMIN?'':'none';
      renderTotals(d);renderRows();renderPager(d);refreshBulk();applySortUI();loadFlow(seq);
    }).catch(function(){toast('Network error',true);});
}
// After an inline cost/target edit: fresh totals, without redrawing the row being edited.
function refreshTotals(){var seq=loadSeq;feed().then(function(d){if(seq===loadSeq&&d&&d.ok)renderTotals(d);}).catch(function(){});}
// The whole stock history is added up for this one, so it comes after the list and never holds it up.
function loadFlow(seq){feed('&flow=1').then(function(d){if(seq===loadSeq&&d&&d.ok)renderFlow(d.flow);}).catch(function(){});}
function renderFlow(f){
  var box=function(l,v,s){return '<div><div class="vl">'+l+'</div><div class="fv num">'+v+'</div><div class="vs">'+s+'</div></div>';}, op=function(c){return '<div class="op">'+c+'</div>';};
  var sign=f.other>0?'+':(f.other<0?'\u2212':'');
  $('flow').innerHTML='<div class="fcard">'+
    box('Came in',int(f.came_in),'<b class="num">'+int(f.on_invoices)+'</b> on supplier invoices'+(f.came_in_cost!=null?(' \u00b7 '+usd(f.came_in_cost)):''))+op('\u2212')+
    box('Went out',int(f.went_out-f.never_in),f.never_in?('and <b class="num">'+int(f.never_in)+'</b> more that never came in on record'):'picked for orders')+op(f.other<0?'\u2212':'+')+
    box('Counts and corrections','<span class="sg">'+sign+'</span>'+int(Math.abs(f.other)),'typed in or counted by hand')+op('=')+
    box('In stock now',int(f.units),f.since?('history since '+new Date(f.since.slice(0,10)+'T12:00').toLocaleDateString('en-US',{month:'short',day:'numeric',year:'numeric'})):'no history yet')+'</div>';
}
function renderTotals(d){COUNTS=d.counts||{};SUM=d.summary||{};renderChips();renderValue();renderChecks();renderScope();}
function applySortUI(){
  var hs=document.querySelectorAll('#lhead .sortable');
  for(var i=0;i<hs.length;i++){var h=hs[i],k=h.getAttribute('data-sort'),ar=h.querySelector('.sar');
    if(k===SORT){h.classList.add('on');ar.textContent=(DIR==='asc'?' \u25B2':' \u25BC');}else{h.classList.remove('on');ar.textContent='';}}
}
function renderPager(d){
  var per=d.per||PER, page=d.page||1, pages=d.pages||1, matched=(d.matched!=null?d.matched:DATA.length);
  PER=per;PAGE=page;
  var from=matched?((page-1)*per+1):0, to=Math.min(matched,page*per);
  $('pager').innerHTML='Rows per page: <select id="perSel">'+[25,50,100].map(function(n){return '<option value="'+n+'"'+(n===per?' selected':'')+'>'+n+'</option>';}).join('')+'</select>'+
    '<span class="sp"></span><span>'+from+'\u2013'+to+' of '+Number(matched).toLocaleString()+'</span>'+
    '<button class="pbtn" id="pgPrev"'+(page<=1?' disabled':'')+'>\u2039 Prev</button>'+
    '<span>Page '+page+' / '+pages+'</span>'+
    '<button class="pbtn" id="pgNext"'+(page>=pages?' disabled':'')+'>Next \u203a</button>';
  $('perSel').addEventListener('change',function(){PER=parseInt(this.value,10)||25;PAGE=1;load();});
  $('pgPrev').addEventListener('click',function(){if(PAGE>1){PAGE--;load();window.scrollTo(0,0);}});
  $('pgNext').addEventListener('click',function(){if(PAGE<pages){PAGE++;load();window.scrollTo(0,0);}});
}
function share(k){var n=(SUM[k]||{}).units||0;return SUM.units?Math.floor(100*n/SUM.units):0;}   // floor: never shows 100% while units are missing
function renderValue(){
  var s=SUM, sub='<b class="num">'+int(s.units)+'</b> units \u00b7 <b class="num">'+int(s.in_stock)+'</b> products in stock';
  if(!s.cost){$('value').innerHTML='<div class="vcard plain"><div><div class="vl">Units in stock</div><div class="vbig num">'+int(s.units)+'</div><div class="vs">'+sub+'</div></div></div>';return;}
  var pct=share('cost'), miss=s.nocost_units||0;
  var side=function(l,k){return '<div class="vrow"><div><div class="vl">'+l+'</div><div class="vs">'+(s.units?(share(k)+'% of units have one'):'')+'</div></div><b class="num">'+(s[k].units?usd(s[k].value):'\u2014')+'</b></div>';};
  $('value').innerHTML='<div class="vcard"><div><div class="vl">Stock value at cost</div><div class="vbig num" id="vCost">'+(s.cost.units||!s.units?usd(s.cost.value):'\u2014')+'</div><div class="vs">'+sub+'</div></div>'+
    '<div><div class="vl">'+(s.units?('Cost is known for '+pct+'% of the units'):'Nothing in stock here')+'</div><div class="vtrack"><i style="width:'+(s.units?pct:100)+'%"></i></div><div class="vs">'+
      (miss?('<b class="num">'+int(miss)+'</b> units have no cost, so they are <b>not in the total</b>'):(s.units?'Every unit here has a cost':''))+'</div></div>'+
    '<div>'+side('At target price','target')+side('At MSRP','msrp')+'</div></div>';
}
function check(k,bad,title,text){return '<button type="button" class="ck'+(bad?' '+bad:'')+(FILTER===k?' on':'')+'" data-f="'+k+'" aria-pressed="'+(FILTER===k)+'"><div class="ct"><i></i>'+title+'</div><div class="cd">'+text+'</div></button>';}
function renderChecks(){
  var c=COUNTS,h=check('nocost',c.nocost?'warn':'',CHECKS.nocost,c.nocost?('<b class="num">'+int(c.nocost)+'</b> products in stock are missing from the value'):'Every product in stock has one')+
    check('negative',c.negative?'bad':'',CHECKS.negative,c.negative?('<b class="num">'+int(c.negative)+'</b> products had more go out than come in'):'No product is below zero')+
    check('dupes',c.dupes?'warn':'',CHECKS.dupes,c.dupes?('<b class="num">'+int(c.dupes)+'</b> products share a barcode or a name'):'No repeated barcode or name');
  h+=check('noscan',c.noscan?'warn':'',CHECKS.noscan,c.noscan?('<b class="num">'+int(c.noscan)+'</b> products came on an invoice without one, so picking can\u2019t find them'):'Everything from invoices can be scanned');
  if(WAITING)h+='<button type="button" class="ck'+(WAITING.units?' warn':'')+'" id="ckWait"'+(ISADMIN?'':' disabled')+'><div class="ct"><i></i>Not in stock yet</div><div class="cd">'+(WAITING.units?('<b class="num">'+int(WAITING.units)+'</b> units on '+int(WAITING.invoices)+(WAITING.invoices===1?' invoice waits':' invoices wait')+' for approval'):'No invoice is waiting for approval')+'</div></button>';
  if(COUNTED)h+='<a class="ck'+(COUNTED.products<COUNTED.of?' bad':'')+'" href="/admin/stocktake"><div class="ct"><i></i>Counted by hand</div><div class="cd"><b class="num">'+int(COUNTED.products)+'</b> of '+int(COUNTED.of)+' products in the last '+COUNTED.days+' days</div></a>';
  $('checks').innerHTML=h;
}
function fillCategories(list){
  var none=null,o='<option value="">All categories</option>';
  list.forEach(function(x){if(!x.name){none=x;return;}o+='<option value="'+esc(x.name).replace(/"/g,'&quot;')+'">'+esc(x.name)+' ('+int(x.units)+')</option>';});
  if(none)o+='<option value="__none__">No category ('+int(none.units)+')</option>';
  $('fCat').innerHTML=o;$('fCat').value=CAT;
}
function renderScope(){
  var p=[];if(FILTER!=='all'){var f=FILTERS.filter(function(x){return x[0]===FILTER;})[0];p.push(f?f[1]:CHECKS[FILTER]);}
  if(CAT)p.push(CAT==='__none__'?'No category':CAT);if(BAND)p.push($('fBand').selectedOptions[0].textContent);if(Q)p.push('\u201c'+Q+'\u201d');
  $('fCat').classList.toggle('on',!!CAT);$('fBand').classList.toggle('on',!!BAND);
  $('scope').classList.toggle('on',p.length>0);
  $('scope').innerHTML=p.length?('<span>The totals above are only for: '+esc(p.join(' \u00b7 '))+'</span><span class="sp"></span><button type="button" class="vclear" id="fClear">Show everything</button>'):'';
}
function setFilter(k){FILTER=k;PAGE=1;load();}
function renderChips(){
  $('fbar').innerHTML=FILTERS.map(function(f){var n=COUNTS[f[0]]; n=(n==null?'':' <span class="n num">'+Number(n).toLocaleString()+'</span>');
    return '<div class="fchip'+(FILTER===f[0]?' on':'')+'" data-f="'+f[0]+'">'+f[1]+n+'</div>';}).join('');
}
function valueHtml(p){var oh=parseFloat(p.on_hand)||0,co=parseFloat(p.avg_cost)||0;return oh<=0?'<span class="nov">\u2014</span>':(co>0?usd(oh*co,true):'<span class="noc">No cost</span>');}
function rowHtml(p){
  var m=marginPct(p.avg_cost,p.target_price), st=stockState(p.on_hand,p.reorder_point);
  var img=p.image_url?'<img src="'+esc(p.image_url)+'">':'📦';
  var costCell=ISADMIN?('<div class="dc cost"><span class="ml">Cost</span><div class="inp'+(parseFloat(p.avg_cost)>0?'':' need')+'"><span class="cur">$</span><input data-k="cost" value="'+(p.avg_cost!=null&&p.avg_cost!==''?money(p.avg_cost):'')+'" inputmode="decimal"></div></div>'):'<div class="dc cost"></div>';
  return '<div class="item" data-sku="'+esc(p.sku)+'">'+
    '<input type="checkbox" class="chk rowchk">'+
    '<div class="thumb">'+img+'</div>'+
    '<div class="grow" data-open="1"><div class="name">'+esc(p.name||'(no name)')+'</div>'+
      '<div class="subrow"><span class="sub">'+esc(p.sku)+(p.variant_name?(' · '+esc(p.variant_name)):'')+'</span>'+
      (ISADMIN
        ?('<span class="bcwrap'+(p.barcode?'':' need')+'"><span class="bcico">⌗</span><input class="bcedit" data-k="barcode" value="'+esc(p.barcode||'')+'" placeholder="add barcode" inputmode="numeric" autocomplete="off" spellcheck="false"></span>')
        :(p.barcode?('<span class="sub"> · '+esc(p.barcode)+'</span>'):''))+
      '</div></div>'+
    '<div class="rowdata">'+costCell+
      '<div class="dc target"><span class="ml">Target</span><div class="inp'+(parseFloat(p.target_price)>0?'':' need')+'"><span class="cur">$</span><input data-k="target" value="'+(p.target_price?money(p.target_price):'')+'" inputmode="decimal"></div></div>'+
      '<div class="dc margin"><span class="ml">Margin</span><div class="margincol '+mClass(m)+'">'+(m==null?'—':m+'%')+'</div></div>'+
      '<div class="dc flow"><span class="ml">In / out</span><span><b class="num">'+int(p.came_in)+'</b> in</span><span><b class="num">'+int(p.went_out)+'</b> out</span></div>'+
      '<div class="dc status"><span class="ml">In stock</span><span class="tag '+st.k+'"><span class="dot" style="background:var(--'+(st.k==='ok'?'emer':st.k==='low'?'amber':(st.k==='out'||st.k==='neg')?'rose':'t3')+')"></span>'+esc(st.t)+'</span></div>'+
      (ISADMIN?'<div class="dc value"><span class="ml">Value</span><span class="vcell num">'+valueHtml(p)+'</span></div>':'')+
    '</div></div>';
}
function renderRows(){
  if(!DATA.length){$('rows').innerHTML='<div class="empty">No products'+(Q?' for "'+esc(Q)+'"':'')+'.</div>';return;}
  $('rows').innerHTML=DATA.map(rowHtml).join('');
}
function rowRecalc(el){
  var ins=el.querySelectorAll('.inp input'),mc=el.querySelector('.margincol');
  var cost=ISADMIN?ins[0].value:(skuData(el).avg_cost), target=ISADMIN?ins[1].value:ins[0].value;
  var m=marginPct(cost,target);mc.textContent=(m==null?'—':m+'%');mc.className='margincol '+mClass(m);
}
function skuData(el){var s=el.getAttribute('data-sku');for(var i=0;i<DATA.length;i++)if(DATA[i].sku===s)return DATA[i];return{};}
// The barcode sits on another entry for the same product: offer to make the two one.
function offerCombine(sku,name,barcode,d){
  var o=d.same_as;
  if(!o||!d.can_combine){toast(d.error||'Save failed',true);return;}
  if(!confirm(d.error+'\n\nCombine the two? \u201c'+name+'\u201d stays, and the '+int(o.on_hand)+' in stock on \u201c'+(o.name||o.sku)+'\u201d, its history and its orders move to it. This can\u2019t be split again.')){load();return;}
  fetch('/api/products/combine',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({keep:sku,other:o.sku,barcode:barcode})})
    .then(function(r){return r.json();}).then(function(x){toast(x.ok?('Combined \u00b7 '+x.on_hand+' in stock'):(x.error||'Could not combine'),!x.ok);closePanel();load(true);}).catch(function(){toast('Network error',true);});
}
function saveField(sku,body){body.sku=sku;return fetch('/api/products',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(function(r){return r.json();});}

// ---- events ----
$('q').addEventListener('input',function(){clearTimeout(qTmo);qTmo=setTimeout(function(){Q=$('q').value.trim();PAGE=1;load();},300);});
$('fbar').addEventListener('click',function(e){var ch=e.target.closest('.fchip');if(!ch)return;FILTER=ch.getAttribute('data-f');PAGE=1;load();});
$('checks').addEventListener('click',function(e){var b=e.target.closest('button[data-f]');if(e.target.closest('#ckWait')){openInvoices();return;}if(b)setFilter(FILTER===b.getAttribute('data-f')?'all':b.getAttribute('data-f'));});
$('fCat').addEventListener('change',function(){CAT=this.value;PAGE=1;load();});
$('fBand').addEventListener('change',function(){BAND=this.value;PAGE=1;load();});
$('scope').addEventListener('click',function(e){if(e.target.id!=='fClear')return;CAT=BAND=Q=$('q').value=$('fCat').value=$('fBand').value='';setFilter('all');});
$('lhead').addEventListener('click',function(e){
  var h=e.target.closest('.sortable');if(!h)return;var k=h.getAttribute('data-sort');
  if(SORT===k){DIR=(DIR==='asc'?'desc':'asc');}else{SORT=k;DIR=(k==='name'?'asc':'desc');}
  PAGE=1;load();
});
function saveBarcode(inp,item,sku,immediate){
  var p=skuData(item);var val=inp.value.trim();
  clearTimeout(inp._t);
  var run=function(){ saveField(sku,{barcode:val}).then(function(d){
    if(d&&d.ok){ flashSaved(); p.barcode=val; inp.closest('.bcwrap').classList.toggle('need',!val); }
    else offerCombine(sku,p.name||sku,val,d||{});
  }); };
  if(immediate) run(); else inp._t=setTimeout(run,600);
}
$('rows').addEventListener('input',function(e){
  var bc=e.target.closest('.bcedit');
  if(bc){ var it=bc.closest('.item'); saveBarcode(bc,it,it.getAttribute('data-sku'),false); return; }
  var inp=e.target.closest('.inp input');if(!inp)return;var item=inp.closest('.item');var sku=item.getAttribute('data-sku');
  inp.parentNode.classList.toggle('need',!(parseFloat(inp.value)>0));rowRecalc(item);
  var k=inp.getAttribute('data-k');var body={};body[k==='cost'?'cost':'target_price']=inp.value.trim()||0;
  clearTimeout(inp._t);inp._t=setTimeout(function(){saveField(sku,body).then(function(d){if(d&&d.ok){flashSaved();var p=skuData(item);if(k==='cost'){p.avg_cost=parseFloat(inp.value)||0;var vc=item.querySelector('.vcell');if(vc)vc.innerHTML=valueHtml(p);}else p.target_price=parseFloat(inp.value)||0;refreshTotals();}else toast((d&&d.error)||'Save failed',true);});},500);
});
// a scanner wedge types the barcode then sends Enter → save at once and move on
$('rows').addEventListener('keydown',function(e){
  var bc=e.target.closest('.bcedit');if(!bc||e.key!=='Enter')return;e.preventDefault();
  var it=bc.closest('.item');saveBarcode(bc,it,it.getAttribute('data-sku'),true);bc.blur();
});
$('rows').addEventListener('click',function(e){
  if(e.target.closest('input'))return;   // don't open the panel when editing a field inline
  var g=e.target.closest('[data-open]');if(g){openPanel(g.closest('.item').getAttribute('data-sku'));return;}
  var th=e.target.closest('.thumb');if(th){openPanel(th.closest('.item').getAttribute('data-sku'));}});
$('rows').addEventListener('change',function(e){if(e.target.classList.contains('rowchk'))refreshBulk();});

// ---- bulk ----
function selItems(){return [].slice.call(document.querySelectorAll('.rowchk')).filter(function(c){return c.checked;}).map(function(c){return c.closest('.item');});}
function refreshBulk(){var s=selItems();var b=$('bulkbar');if(s.length){b.classList.add('on');$('bulkCount').textContent=s.length+' selected';}else b.classList.remove('on');}
$('selAll').addEventListener('change',function(){var on=$('selAll').checked;[].slice.call(document.querySelectorAll('.rowchk')).forEach(function(c){c.checked=on;});refreshBulk();});
$('bulkbar').addEventListener('click',function(e){
  var setk=e.target.getAttribute('data-set'), act=e.target.getAttribute('data-act');
  var skus=selItems().map(function(it){return it.getAttribute('data-sku');});if(!skus.length)return;
  if(setk){var v=$('bulkVal').value.trim();if(v===''){toast('Enter a value first',true);return;}
    bulk({action:setk,value:v,skus:skus},(setk==='cost'?'Cost':setk==='target'?'Target':'Reorder')+' set on '+skus.length);return;}
  if(act==='category'){var cat=prompt('Set category on '+skus.length+' products:');if(cat===null)return;bulk({action:'category',value:cat,skus:skus},'Category set');return;}
  if(act==='archive'){if(!confirm('Archive '+skus.length+' product(s)? They are hidden but recoverable.'))return;bulk({action:'archive',skus:skus},'Archived');return;}
  if(act==='delete'){if(!confirm('Delete '+skus.length+' product(s)?\nThis archives them (recoverable) — stock history is kept.'))return;bulk({action:'delete',skus:skus},'Deleted (archived)');return;}
  if(act==='clear'){$('selAll').checked=false;[].slice.call(document.querySelectorAll('.rowchk')).forEach(function(c){c.checked=false;});refreshBulk();}
});
function bulk(body,okmsg){fetch('/api/products/bulk',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(function(r){return r.json();}).then(function(d){if(d&&d.ok){toast(okmsg+' ('+d.changed+')');load();}else toast((d&&d.error)||'Action failed',true);});}

// ---- product panel ----
function openPanel(sku){curSku=sku;$('panel').classList.add('on');$('pMsg').textContent='Loading…';
  fetch('/api/product/'+encodeURIComponent(sku)).then(function(r){return r.json();}).then(function(d){if(!d.ok){toast('Not found',true);return;}fillPanel(d.product);});
  fetch('/api/product/'+encodeURIComponent(sku)+'/moves').then(function(r){return r.json();}).then(function(d){renderHistory((d&&d.moves)||[]);});
}
function newProduct(){curSku=null;$('panel').classList.add('on');fillPanel({sku:'(auto on save)',name:''});renderHistory([]);$('pbTitle').textContent='New product';$('pSku').value='';}
function fillPanel(p){
  $('pbTitle').innerHTML=esc(p.name||'New product')+' <span>'+esc(p.sku||'')+'</span>';
  $('pName').value=p.name||'';$('pSku').value=p.sku||'';$('pCat').value=p.category||'';
  $('pVariant').value=p.variant_name||'';$('pSupplier').value=p.supplier||'';$('pParent').value=p.parent_sku||'';
  $('pBarcode').value=p.barcode||'';$('pTarget').value=p.target_price?money(p.target_price):'';$('pRetail').value=p.retail_price?money(p.retail_price):'';
  $('pCost').value=(p.avg_cost!=null&&p.avg_cost!=='')?money(p.avg_cost):'';
  $('pReorder').value=(p.reorder_point!=null?p.reorder_point:'');$('pQty').value=(p.on_hand!=null?p.on_hand:'');
  $('pPh').innerHTML=p.image_url?'<img src="'+esc(p.image_url)+'">':'🧴';
  var notes=p.product_notes||'';$('pNotesPanel').style.display=notes?'block':'none';$('pNotes').textContent=notes;
  $('pLabel').href=p.sku?('/api/product/'+encodeURIComponent(p.sku)+'/label.pdf'):'#';
  $('pLabel').style.visibility=p.sku?'visible':'hidden';
  document.querySelectorAll('.adminCost,.adminOH').forEach(function(el){el.style.display=ISADMIN?'':'none';});
  panelMargin();panelStock();$('pMsg').textContent='';
}
function panelMargin(){var m=marginPct($('pCost').value,$('pTarget').value);$('pMarginN').textContent=(m==null?'—':('$'+(($('pTarget').value-$('pCost').value)||0).toFixed(0)+' · '+m+'%'));$('pMarginBar').style.width=(m==null?0:Math.max(0,Math.min(100,m)))+'%';}
function panelStock(){var st=stockState($('pQty').value,$('pReorder').value);$('pStockTag').innerHTML='<span class="tag '+st.k+'">'+esc(st.t)+'</span>';}
['pCost','pTarget'].forEach(function(id){$(id).addEventListener('input',panelMargin);});
['pQty','pReorder'].forEach(function(id){$(id).addEventListener('input',panelStock);});
function renderHistory(moves){if(!moves.length){$('pHistory').innerHTML='<div style="color:var(--t3);font-size:13px">No movements yet.</div>';return;}
  $('pHistory').innerHTML=moves.map(function(m){var q=m.qty||0;return '<div class="r"><span class="dt">'+esc((m.moved_at||'').replace('T',' ').slice(0,16))+'</span><span class="q'+(q>0?' pos':'')+'">'+(q>0?'+':'')+q+'</span><span class="ev">'+esc(m.note||'')+(m.moved_by?(' · '+esc(m.moved_by)):'')+'</span></div>';}).join('');}
function closePanel(){$('panel').classList.remove('on');curSku=null;}
$('pBack').addEventListener('click',closePanel);$('pClose').addEventListener('click',closePanel);$('pCloseB').addEventListener('click',closePanel);
$('newBtn').addEventListener('click',newProduct);
$('pGenBc').addEventListener('click',function(){if(!curSku){toast('Save the product first',true);return;}fetch('/api/product/'+encodeURIComponent(curSku)+'/gen-barcode',{method:'POST'}).then(function(r){return r.json();}).then(function(d){if(d&&d.barcode){$('pBarcode').value=d.barcode;toast('Barcode generated');}else toast('Could not generate',true);});});
$('pCamBtn').addEventListener('click',function(){$('pCamera').click();});
$('pUpBtn').addEventListener('click',function(){$('pFile').click();});
function uploadPhoto(inp){if(!curSku){toast('Save the product first',true);return;}var f=inp.files[0];if(!f)return;var fd=new FormData();fd.append('file',f);
  fetch('/api/product/'+encodeURIComponent(curSku)+'/image',{method:'POST',body:fd}).then(function(r){return r.json();}).then(function(d){if(d&&d.ok&&d.image_url){$('pPh').innerHTML='<img src="'+esc(d.image_url)+'">';toast('Photo saved');load();}else toast('Upload failed',true);});}
$('pCamera').addEventListener('change',function(){uploadPhoto(this);});$('pFile').addEventListener('change',function(){uploadPhoto(this);});
$('pSave').addEventListener('click',function(){
  var name=$('pName').value.trim();if(!name){toast('Give it a name first',true);$('pName').focus();return;}
  var body={sku:curSku||'',name:name,barcode:$('pBarcode').value.trim(),category:$('pCat').value.trim(),
    target_price:$('pTarget').value.trim()||0,retail_price:$('pRetail').value.trim()||0,
    supplier:$('pSupplier').value.trim(),variant_name:$('pVariant').value.trim(),parent_sku:$('pParent').value.trim(),
    reorder_point:$('pReorder').value.trim()||0};
  if(ISADMIN){if($('pCost').value.trim()!=='')body.cost=$('pCost').value.trim();if($('pQty').value.trim()!=='')body.on_hand=$('pQty').value.trim();}
  $('pSave').disabled=true;$('pMsg').textContent='Saving…';
  saveField(body.sku,body).then(function(d){$('pSave').disabled=false;if(!d.ok){$('pMsg').textContent=d.error||'Save failed';offerCombine(body.sku,name,body.barcode,d);return;}
    curSku=d.sku;$('pSku').value=d.sku;$('pMsg').textContent='Saved';toast('Saved');load();});
});
document.addEventListener('keydown',function(e){if(e.key==='Escape'&&$('panel').classList.contains('on'))closePanel();});
// Clean tracking-number junk (admin only): preview the count, confirm, then archive.
if(ISADMIN)$('cleanBtn').style.display='';
$('cleanBtn').addEventListener('click',function(){
  var b=$('cleanBtn');b.disabled=true;
  fetch('/api/products/purge-tracking-junk?dry=1',{method:'POST'}).then(function(r){return r.json();}).then(function(d){
    if(!d||!d.ok){b.disabled=false;toast('Could not scan',true);return;}
    if(!d.count){b.disabled=false;toast('No tracking-number junk found 🎉');return;}
    if(!confirm('Found '+d.count+' product(s) whose barcode is actually a shipping tracking number.\n\nArchive them? They move to Archived and are recoverable; stock history is kept.')){b.disabled=false;return;}
    fetch('/api/products/purge-tracking-junk',{method:'POST'}).then(function(r){return r.json();}).then(function(x){
      b.disabled=false;
      if(x&&x.ok){toast('Archived '+x.archived+' junk product(s)');load();}else toast((x&&x.error)||'Failed',true);
    }).catch(function(){b.disabled=false;toast('Network error',true);});
  }).catch(function(){b.disabled=false;toast('Network error',true);});
});

// ---- past orders and invoices ----
$('pastBtn').addEventListener('click',function(){
  $('pastOut').textContent='Checking\u2026';
  fetch('/api/inventory/past-orders').then(function(r){return r.json();}).then(function(d){
    if(!d.ok){$('pastOut').textContent=d.error||'Could not check';return;}
    var li=function(x,t){return x.units?('<li><b class="num">'+int(x.units)+'</b> units '+t+'</li>'):'';};
    var h=li(d.matched,'of '+int(d.matched.products)+' products were packed and never came off')+
      li(d.bundle_first,'were the first product in a bundle, and only the others came off ('+int(d.bundle_first.products)+' products)')+
      li(d.no_product,'left without anyone saying which product they were. Name them in After-Live Cleanup');
    $('pastOut').innerHTML=h?('<ul>'+h+'</ul><div style="margin-top:6px">Nothing was changed. A stock take sets the right number.</div>'):'Every packed unit came off stock.';
  }).catch(function(){$('pastOut').textContent='Network error';});
});
function when(t){if(!t)return'';var d=new Date(t.replace(' ','T')+(/Z|[+]/.test(t)?'':(t.indexOf('T')<0?'Z':'')));return isNaN(d)?esc(t):d.toLocaleString('en-US',{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'});}
function openInvoices(){
  $('vmodal').classList.add('on');$('vBody').innerHTML='<div class="empty">Loading\u2026</div>';
  fetch('/api/inventory/invoices').then(function(r){return r.json();}).then(function(d){
    if(!d.ok){$('vBody').innerHTML='<div class="empty">'+esc(d.error||'Could not load')+'</div>';return;}
    var n=function(k,w){return '<b class="num">'+int(k)+'</b> '+w;};
    var h=d.waiting.map(function(w){return '<div class="inv wait"><div class="ih"><b>'+when(w.at)+'</b><span>'+esc(w.supplier||('PO #'+w.id))+'</span><span class="sp"></span><span>'+n(w.units,'units not in stock yet')+'</span><a class="linkbtn" href="/admin/purchasing">Open to approve</a></div></div>';}).join('');
    h+=d.invoices.map(function(v){return '<details class="inv"><summary><b>'+when(v.at)+'</b><span>'+esc(v.who||'')+'</span><span class="sp"></span><span>'+n(v.lines.length,v.lines.length===1?'line':'lines')+'</span><span>'+n(v.units,'units')+'</span><b class="num">'+usd(v.cost)+'</b></summary>'+
      '<table><tr><th>Product</th><th class="r">Came in</th><th class="r">In stock now</th></tr>'+v.lines.map(function(l){return '<tr><td>'+esc(l.name)+(l.variant?(' \u00b7 '+esc(l.variant)):'')+(l.archived?' <span class="tag na">Archived</span>':'')+'</td><td class="r">'+int(l.qty)+'</td><td class="r">'+int(l.left)+'</td></tr>';}).join('')+'</table></details>';}).join('');
    $('vBody').innerHTML='<div class="vs" style="margin-bottom:12px">Goods that are not listed here never went into stock: the invoice was not imported, or it waits for approval.</div>'+(h||'<div class="empty">No invoice went into stock yet.</div>');
  }).catch(function(){$('vBody').innerHTML='<div class="empty">Network error</div>';});
}
$('invBtn').addEventListener('click',openInvoices);$('vClose').addEventListener('click',function(){$('vmodal').classList.remove('on');});

// ---- import supplier invoice (inline) ----
var PO=[];
function closeImport(){$('imodal').classList.remove('on');}
$('importBtn').addEventListener('click',function(){$('imodal').classList.add('on');});
$('iClose').addEventListener('click',closeImport);$('iCancel').addEventListener('click',closeImport);
$('iRead').addEventListener('click',function(){
  var f=$('iFile').files[0];if(!f){toast('Choose a file',true);return;}
  var fd=new FormData();fd.append('file',f);
  $('iMsg').textContent='Reading…';$('iRead').disabled=true;
  fetch('/api/products/import-pdf',{method:'POST',body:fd}).then(function(r){return r.json();}).then(function(d){
    $('iRead').disabled=false;
    if(!d||!d.ok){$('iMsg').innerHTML='<span style="color:var(--rose)">'+esc((d&&d.error)||'Failed')+'</span>';return;}
    if(!d.items||!d.items.length){$('iMsg').innerHTML='<span style="color:var(--amber)">No line items found in that file.</span>';return;}
    PO=d.items;$('iMsg').textContent='Found '+d.items.length+' line items — review, then import.';
    renderPO();$('iReviewWrap').style.display='';$('iImport').style.display='';
  }).catch(function(){$('iRead').disabled=false;$('iMsg').innerHTML='<span style="color:var(--rose)">Upload failed</span>';});
});
function renderPO(){
  $('iRows').innerHTML=PO.map(function(it,i){
    var inSys=!!(it.matched||it.store_sku);
    var disp=it.store_name||it.name||'';
    var code='<input class="icodein" data-i="'+i+'" data-k="barcode" value="'+esc(it.barcode||'')+'" placeholder="add barcode" inputmode="numeric" autocomplete="off" spellcheck="false">'+
             (it.supplier_sku?('<div class="isub">SKU '+esc(it.supplier_sku)+'</div>'):'');
    return '<tr>'+
      '<td>'+code+'</td>'+
      '<td><input data-i="'+i+'" data-k="name" value="'+esc(disp)+'"></td>'+
      '<td>'+((it.similar&&it.similar.length)?'<select class="isame" data-i="'+i+'" title="Is this a product you already have?"><option value="">New product</option>'+
        it.similar.map(function(m){return '<option value="'+esc(m.sku)+'"'+(it.store_sku===m.sku?' selected':'')+'>Same as: '+esc(m.name)+' ('+int(m.on_hand)+' in stock)</option>';}).join('')+'</select>':
        (inSys?'<span class="imatch y">\u2713 in system</span>':'<span class="imatch n">new</span>'))+'</td>'+
      '<td><input data-i="'+i+'" data-k="qty" type="number" value="'+(it.qty||0)+'"></td>'+
      '<td><input data-i="'+i+'" data-k="unit_cost" type="number" step="0.01" value="'+(it.unit_cost||'')+'"></td>'+
      '<td><input data-i="'+i+'" data-k="target_price" type="number" step="0.01" value="'+(it.target_price||'')+'" placeholder="\u2014"></td>'+
      '<td><input data-i="'+i+'" data-k="retail_price" type="number" step="0.01" value="'+(it.retail_price||'')+'" placeholder="\u2014"></td>'+
    '</tr>';
  }).join('');
  $('iRows').querySelectorAll('input').forEach(function(inp){inp.addEventListener('input',function(){
    PO[+inp.getAttribute('data-i')][inp.getAttribute('data-k')]=inp.value;});});
  $('iRows').querySelectorAll('.isame').forEach(function(s){s.addEventListener('change',function(){PO[+s.getAttribute('data-i')].store_sku=s.value;});});
}
$('iImport').addEventListener('click',function(){
  if(!PO.length)return;
  var items=PO.map(function(it){return {name:it.name,supplier_sku:it.supplier_sku,store_sku:it.store_sku||'',
    barcode:it.barcode||it.supplier_sku||'',qty:it.qty||0,unit_cost:it.unit_cost||0,
    target_price:it.target_price||0,retail_price:it.retail_price||0};});
  $('iImport').disabled=true;$('iResult').textContent='Importing…';
  fetch('/api/products/import-pdf/confirm',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({mode:$('iMode').value,items:items})}).then(function(r){return r.json();}).then(function(d){
    $('iImport').disabled=false;
    if(!d||!d.ok){$('iResult').textContent=(d&&d.error)||'Failed';toast('Import failed',true);return;}
    var notes=[];
    if(d.no_qty&&d.no_qty.length)notes.push(d.no_qty.length+' line(s) had no quantity, so nothing was added for them:\n'+d.no_qty.slice(0,8).join('\n'));
    if(d.no_barcode&&d.no_barcode.length)notes.push(d.no_barcode.length+' product(s) have no barcode, so picking can\u2019t find them. Scan one into each (the \u201cNo barcode to scan\u201d box lists them):\n'+d.no_barcode.slice(0,8).join('\n'));
    toast(int(d.units)+' units added to stock \u00b7 '+d.created+' new products, '+d.updated+' known');
    if(notes.length)setTimeout(function(){alert(notes.join('\n\n'));},50);
    closeImport();PO=[];$('iReviewWrap').style.display='none';$('iImport').style.display='none';
    $('iFile').value='';$('iMsg').textContent='';$('iResult').textContent='';load(true);
  }).catch(function(){$('iImport').disabled=false;toast('Network error',true);});
});
load(true);if(ISADMIN&&location.hash==='#invoices')openInvoices();
</script>
</body></html>'''
