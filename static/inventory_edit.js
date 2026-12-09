/* Catalog spreadsheet: inline cells, bulk edit with preview, paste from a sheet.
   English and Spanish, left to right. Stock edits require a reason. */
(function(){
  var LANG = localStorage.getItem("lang") || "en";
  if (LANG !== "es") LANG = "en";
  document.documentElement.lang = LANG;
  document.documentElement.dir = "ltr";

  var T = {
    en: {
      lang_btn: "Español",
      saved: "Saved",
      save_failed: "Could not save",
      network: "Network error — change was not saved",
      add_photo: "Add photo",
      change_photo: "Change photo",
      open: "Open",
      print: "Print",
      empty: "No products yet. Receive stock or add a product.",
      empty_low: "Nothing low on stock.",
      empty_arch: "No archived products.",
      bulk_need: "Select at least one product.",
      bulk_title: "Bulk edit",
      bulk_of: "products selected",
      preview_first: "Preview the changes before applying.",
      preview_empty: "Nothing would change.",
      applied: "Applied",
      unknown: "Not in the catalog — left unchanged, not created",
      paste_need: "Paste rows from Excel or Google Sheets first.",
      paste_map: "Map the SKU or barcode column.",
      col: "Column",
      ignore: "Ignore",
      old: "Now",
      neu: "After",
      sku: "SKU",
      name: "Name",
      field: "Field",
      th_photo: "Photo",
      th_name: "Name",
      th_barcode: "Barcode",
      th_shelf: "Shelf",
      th_oh: "On hand",
      th_re: "Reorder min",
      th_cost: "Cost",
      th_target: "Target",
      th_retail: "Retail",
      th_cat: "Category",
      th_sup: "Supplier",
      th_var: "Variant",
      th_parent: "Parent",
      th_label: "Label",
      f_name: "Name",
      f_barcode: "Barcode",
      f_shelf_location: "Shelf location",
      f_on_hand: "On hand",
      f_reorder_point: "Reorder / min level",
      f_cost: "Cost",
      f_target_price: "Target price",
      f_retail_price: "Retail / MSRP",
      f_category: "Category",
      f_supplier: "Supplier",
      f_variant_name: "Variant",
      f_parent_sku: "Parent SKU",
      op_set: "Set to a value",
      op_pct: "Change by percent",
      op_amt: "Change by amount",
      reason_count: "Stock count",
      reason_damaged: "Damaged",
      reason_received: "Received",
      reason_shrinkage: "Shrinkage",
      reason_correction: "Correction",
      reason_other: "Other",
      reason_pick: "Choose a reason",
      stock_reason: "Reason for the stock change",
      reason_note: "Note",
      select_all: "Select all filtered",
      new_product: "New product",
      product: "Product",
      search: "Search",
      catalog: "Product catalog",
      tip: "Click a cell to edit. Enter or Tab saves and moves. Esc cancels.",
      optional: "Optional",
      shelf_ph: "Aisle, bin, or shelf",
      scan_ph: "Scan or type a barcode",
      name_ph: "Product name",
      save_product: "Save product",
      close: "Close",
      take_photo: "Take photo",
      upload_photo: "Upload photo",
      lookup: "Lookup",
      generate: "Generate",
      print_label: "Print label",
      export_hist: "Export history",
      bulk_edit: "Bulk edit",
      paste_btn: "Paste from sheet",
      preview: "Preview",
      apply: "Apply",
      cancel: "Cancel",
      save_stock: "Save stock",
      clear: "Clear",
      set_cat: "Set category",
      archive: "Archive",
      restore: "Restore",
      low: "Low stock",
      paste_title: "Paste from Excel or Google Sheets",
      paste_help: "Copy rows in the sheet, then paste here. Match each row by SKU or barcode. Unknown rows are listed and not created.",
      paste_box: "Paste rows",
      match: "Match rows by",
      no_change: "No change",
      would: "would change",
      missing: "Not found"
    },
    es: {
      lang_btn: "English",
      saved: "Guardado",
      save_failed: "No se pudo guardar",
      network: "Error de red — el cambio no se guardó",
      add_photo: "Agregar foto",
      change_photo: "Cambiar foto",
      open: "Abrir",
      print: "Imprimir",
      empty: "Aún no hay productos. Recibe stock o agrega un producto.",
      empty_low: "Nada está bajo en stock.",
      empty_arch: "No hay productos archivados.",
      bulk_need: "Selecciona al menos un producto.",
      bulk_title: "Edición masiva",
      bulk_of: "productos seleccionados",
      preview_first: "Previsualiza los cambios antes de aplicar.",
      preview_empty: "Nada cambiaría.",
      applied: "Aplicado",
      unknown: "No está en el catálogo — sin cambios, no se creó",
      paste_need: "Pega primero las filas de Excel o Google Sheets.",
      paste_map: "Indica la columna de SKU o código de barras.",
      col: "Columna",
      ignore: "Ignorar",
      old: "Ahora",
      neu: "Después",
      sku: "SKU",
      name: "Nombre",
      field: "Campo",
      th_photo: "Foto",
      th_name: "Nombre",
      th_barcode: "Código",
      th_shelf: "Estante",
      th_oh: "Existencia",
      th_re: "Mínimo",
      th_cost: "Costo",
      th_target: "Objetivo",
      th_retail: "Menudeo",
      th_cat: "Categoría",
      th_sup: "Proveedor",
      th_var: "Variante",
      th_parent: "Padre",
      th_label: "Etiqueta",
      f_name: "Nombre",
      f_barcode: "Código de barras",
      f_shelf_location: "Ubicación en estante",
      f_on_hand: "Existencia",
      f_reorder_point: "Punto de reorden / mínimo",
      f_cost: "Costo",
      f_target_price: "Precio objetivo",
      f_retail_price: "Menudeo / MSRP",
      f_category: "Categoría",
      f_supplier: "Proveedor",
      f_variant_name: "Variante",
      f_parent_sku: "SKU padre",
      op_set: "Fijar un valor",
      op_pct: "Cambiar por porcentaje",
      op_amt: "Cambiar por cantidad",
      reason_count: "Conteo de stock",
      reason_damaged: "Dañado",
      reason_received: "Recibido",
      reason_shrinkage: "Merma",
      reason_correction: "Corrección",
      reason_other: "Otro",
      reason_pick: "Elige un motivo",
      stock_reason: "Motivo del cambio de stock",
      reason_note: "Nota",
      select_all: "Seleccionar todo lo filtrado",
      new_product: "Nuevo producto",
      product: "Producto",
      search: "Buscar",
      catalog: "Catálogo de productos",
      tip: "Toca una celda para editar. Enter o Tab guarda y avanza. Esc cancela.",
      optional: "Opcional",
      shelf_ph: "Pasillo, caja o estante",
      scan_ph: "Escanea o escribe un código",
      name_ph: "Nombre del producto",
      save_product: "Guardar producto",
      close: "Cerrar",
      take_photo: "Tomar foto",
      upload_photo: "Subir foto",
      lookup: "Buscar",
      generate: "Generar",
      print_label: "Imprimir etiqueta",
      export_hist: "Exportar historial",
      bulk_edit: "Edición masiva",
      paste_btn: "Pegar desde hoja",
      preview: "Previsualizar",
      apply: "Aplicar",
      cancel: "Cancelar",
      save_stock: "Guardar stock",
      clear: "Limpiar",
      set_cat: "Fijar categoría",
      archive: "Archivar",
      restore: "Restaurar",
      low: "Stock bajo",
      paste_title: "Pegar desde Excel o Google Sheets",
      paste_help: "Copia filas en la hoja y pégalas aquí. Cada fila se busca por SKU o código de barras. Las filas desconocidas se listan y no se crean.",
      paste_box: "Pegar filas",
      match: "Buscar filas por",
      no_change: "Sin cambio",
      would: "cambiarían",
      missing: "No encontrado"
    }
  };

  function t(k){ return (T[LANG] && T[LANG][k]) || T.en[k] || k; }
  window.invT = t;

  var FIELDS = [
    {id:"name"},
    {id:"barcode"},
    {id:"shelf_location"},
    {id:"category"},
    {id:"supplier"},
    {id:"variant_name"},
    {id:"parent_sku"},
    {id:"target_price", num:true, money:true},
    {id:"retail_price", num:true, money:true},
    {id:"reorder_point", num:true},
    {id:"cost", num:true, money:true, admin:true},
    {id:"on_hand", num:true, admin:true, stock:true}
  ];
  var COLS = ["name","barcode","shelf_location","on_hand","reorder_point","cost","target_price","retail_price","category","supplier","variant_name","parent_sku"];

  function isAdmin(){ return typeof ROLE !== "undefined" && ROLE === "admin"; }
  function fieldSpec(id){
    for (var i=0;i<FIELDS.length;i++) if (FIELDS[i].id===id) return FIELDS[i];
    return null;
  }
  function esc(s){
    if (typeof window.esc === "function" && window.esc !== esc) return window.esc(s);
    return String(s==null?"":s).replace(/[&<>"']/g, function(c){
      return {"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[c];
    });
  }
  function money(v){
    if (typeof window.money === "function") return window.money(v);
    if (v==null || v==="") return "—";
    return "$"+Number(v).toFixed(2);
  }
  function toast(m, err){
    if (typeof window.toast === "function") return window.toast(m, err);
  }

  function applyI18n(){
    document.querySelectorAll("[data-i18n]").forEach(function(el){
      if (el.children.length) return;
      el.textContent = t(el.getAttribute("data-i18n"));
    });
    document.querySelectorAll("[data-i18n-ph]").forEach(function(el){
      el.placeholder = t(el.getAttribute("data-i18n-ph"));
    });
    var lb = document.getElementById("langBtn");
    if (lb) lb.textContent = t("lang_btn");
    var sa = document.getElementById("selAll");
    if (sa) sa.setAttribute("aria-label", t("select_all"));
    var sf = document.getElementById("selFiltered");
    if (sf) sf.textContent = t("select_all");
  }

  function display(field, raw){
    var spec = fieldSpec(field);
    if (raw==null || raw==="") return "—";
    if (spec && spec.money) return money(raw);
    return esc(String(raw));
  }
  function rawOf(p, field){
    if (field==="cost") return p.avg_cost==null ? "" : String(p.avg_cost);
    var v = p[field];
    return v==null ? "" : String(v);
  }

  function paint(td, value, field){
    var spec = fieldSpec(field);
    var text = (value==null || value==="") ? "—" : (spec && spec.money ? money(value) : String(value));
    td.textContent = text;
  }

  window.invRenderRows = function(rows){
    var body = document.getElementById("rows");
    if (!body) return;
    var cols = 16;
    if (!rows.length){
      var msg = (typeof archMode!=="undefined" && archMode) ? t("empty_arch")
        : (typeof lowMode!=="undefined" && lowMode) ? t("empty_low") : t("empty");
      body.innerHTML = '<tr><td colspan="'+cols+'" class="muted">'+esc(msg)+'</td></tr>';
      if (typeof selChanged==="function") selChanged();
      return;
    }
    body.innerHTML = rows.map(function(p){
      var oh = (p.on_hand||0);
      var low = oh<0 ? "color:var(--danger);font-weight:800"
        : (((p.reorder_point>0 && oh<=p.reorder_point) || oh<=0) ? "color:var(--warning);font-weight:700" : "");
      var cells = COLS.map(function(field){
        var spec = fieldSpec(field);
        var raw = rawOf(p, field);
        var shown = display(field, raw==="" ? null : raw);
        var adminCls = (field==="cost") ? " adminOnly" : "";
        if (spec && spec.admin && !isAdmin()){
          return '<td class="'+adminCls.trim()+'">'+shown+'</td>';
        }
        var style = (field==="on_hand" && low) ? ' style="'+low+'"' : "";
        return '<td class="cell'+adminCls+'" data-sku="'+esc(p.sku)+'" data-field="'+field+'" data-value="'+esc(raw)+'" tabindex="0"'+style+'>'+shown+'</td>';
      }).join("");
      var photo = p.image_url
        ? '<img class="thumb" alt="" src="'+esc(p.image_url)+'"><button type="button" class="btn btn-s cell-photo" data-sku="'+esc(p.sku)+'">'+esc(t("change_photo"))+'</button>'
        : '<button type="button" class="btn btn-s cell-photo" data-sku="'+esc(p.sku)+'">'+esc(t("add_photo"))+'</button>';
      return '<tr>'+
        '<td><input type="checkbox" class="rsel" data-sku="'+esc(p.sku)+'" aria-label="'+esc(p.sku)+'"></td>'+
        '<td class="sku"><button type="button" class="btn btn-s open-prod" data-sku="'+esc(p.sku)+'">'+esc(t("open"))+'</button> '+esc(p.sku)+'</td>'+
        '<td class="photo-cell">'+photo+'</td>'+
        cells+
        '<td><a class="btn btn-s" href="/api/product/'+encodeURIComponent(p.sku)+'/label.pdf" target="_blank">'+esc(t("print"))+'</a></td>'+
        '</tr>';
    }).join("");
    var sa = document.getElementById("selAll");
    if (sa) sa.checked = false;
    if (!isAdmin()){
      document.querySelectorAll(".adminOnly").forEach(function(el){ el.style.display = "none"; });
    }
    if (typeof selChanged==="function") selChanged();
  };

  var suppressBlur = false;
  function restoreCell(td, orig){
    var field = td.getAttribute("data-field");
    td.setAttribute("data-value", orig==null?"":String(orig));
    paint(td, orig==="" ? null : orig, field);
  }
  function neighbor(td, dir){
    var all = Array.prototype.slice.call(document.querySelectorAll("#rows td.cell"));
    var i = all.indexOf(td);
    if (i<0) return null;
    if (dir==="next") return all[i+1] || null;
    if (dir==="prev") return all[i-1] || null;
    var field = td.getAttribute("data-field");
    var col = all.filter(function(el){ return el.getAttribute("data-field")===field; });
    var j = col.indexOf(td);
    if (dir==="down") return col[j+1] || null;
    if (dir==="up") return col[j-1] || null;
    return null;
  }
  function beginEdit(td){
    if (!td || !td.classList.contains("cell") || td.querySelector("input")) return;
    closeReason();
    var orig = td.getAttribute("data-value") || "";
    var field = td.getAttribute("data-field");
    var input = document.createElement("input");
    input.className = "cell-in";
    input.value = orig;
    input.setAttribute("aria-label", t("f_"+field) || field);
    input.autocomplete = "off";
    input.spellcheck = false;
    if (fieldSpec(field) && fieldSpec(field).num) input.inputMode = "decimal";
    td.textContent = "";
    td.appendChild(input);
    input.focus();
    input.select();
    var finished = false;
    function finish(dir, value){
      if (finished) return;
      finished = true;
      suppressBlur = true;
      commitCell(td, value, dir, orig);
      setTimeout(function(){ suppressBlur = false; }, 0);
    }
    input.addEventListener("keydown", function(e){
      if (e.key==="Escape"){ e.preventDefault(); finished=true; suppressBlur=true; restoreCell(td, orig); setTimeout(function(){ suppressBlur=false; },0); }
      else if (e.key==="Enter"){ e.preventDefault(); finish(e.shiftKey?"up":"down", input.value); }
      else if (e.key==="Tab"){ e.preventDefault(); finish(e.shiftKey?"prev":"next", input.value); }
    });
    input.addEventListener("blur", function(){
      if (finished || suppressBlur) return;
      finished = true;
      commitCell(td, input.value, null, orig);
    });
  }
  function unchanged(field, value, orig){
    var spec = fieldSpec(field);
    if (spec && spec.num){
      if (String(value).trim()==="" && String(orig).trim()==="") return true;
      var a = Number(value), b = Number(orig);
      return !isNaN(a) && !isNaN(b) && a===b;
    }
    return String(value).trim()===String(orig).trim();
  }
  function commitCell(td, value, dir, orig){
    var field = td.getAttribute("data-field");
    if (unchanged(field, value, orig)){
      restoreCell(td, orig);
      var nxt0 = dir ? neighbor(td, dir) : null;
      if (nxt0) beginEdit(nxt0);
      return;
    }
    if (field==="on_hand"){
      openReason(td, function(reason, note){ postCell(td, value, dir, orig, reason, note); }, function(){ restoreCell(td, orig); });
      return;
    }
    postCell(td, value, dir, orig, null, null);
  }
  function postCell(td, value, dir, orig, reason, note){
    var sku = td.getAttribute("data-sku");
    var field = td.getAttribute("data-field");
    paint(td, value, field);
    td.classList.add("saving");
    td.classList.remove("err","ok");
    var body = {sku:sku, field:field, value:value};
    if (reason){ body.reason = reason; body.reason_note = note || ""; }
    fetch("/api/products/inline", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)})
      .then(function(r){ return r.json().then(function(d){ d._status=r.status; return d; }); })
      .then(function(d){
        td.classList.remove("saving");
        if (!d.ok){
          restoreCell(td, orig);
          td.classList.add("err");
          td.title = d.error || t("save_failed");
          toast(d.error || t("save_failed"), true);
          return;
        }
        var shown = d.new==null ? "" : String(d.new);
        td.setAttribute("data-value", shown);
        paint(td, shown==="" ? null : shown, field);
        td.classList.remove("err");
        td.classList.add("ok");
        td.removeAttribute("title");
        setTimeout(function(){ td.classList.remove("ok"); }, 800);
        toast(t("saved"));
        var nxt = dir ? neighbor(td, dir) : null;
        if (nxt) beginEdit(nxt);
      })
      .catch(function(){
        td.classList.remove("saving");
        restoreCell(td, orig);
        td.classList.add("err");
        toast(t("network"), true);
      });
  }

  var reasonYes = null, reasonNo = null;
  function closeReason(){
    var pop = document.getElementById("reasonPop");
    if (pop) pop.style.display = "none";
    reasonYes = null; reasonNo = null;
  }
  function openReason(td, yes, no){
    var pop = document.getElementById("reasonPop");
    if (!pop){ no(); return; }
    reasonYes = yes; reasonNo = no;
    var rect = td.getBoundingClientRect();
    pop.style.display = "block";
    var top = Math.min(rect.bottom + 8, window.innerHeight - pop.offsetHeight - 12);
    var left = Math.min(rect.left, window.innerWidth - pop.offsetWidth - 12);
    pop.style.top = Math.max(8, top) + "px";
    pop.style.left = Math.max(8, left) + "px";
    var code = document.getElementById("reasonCode");
    if (code) code.value = "";
    var note = document.getElementById("reasonNote");
    if (note) note.value = "";
    if (code) code.focus();
  }

  function startPhoto(sku){
    var input = document.getElementById("cellPhoto");
    if (!input) return;
    input.setAttribute("data-sku", sku);
    input.value = "";
    input.click();
  }

  var bulkSig = "";
  function selected(){
    if (typeof selectedSkus==="function") return selectedSkus();
    return Array.prototype.map.call(document.querySelectorAll(".rsel:checked"), function(x){ return x.getAttribute("data-sku"); });
  }
  function fillBulkFields(){
    var sel = document.getElementById("bulkField");
    if (!sel) return;
    var cur = sel.value;
    sel.innerHTML = FIELDS.filter(function(f){ return !f.admin || isAdmin(); }).map(function(f){
      return '<option value="'+f.id+'">'+esc(t("f_"+f.id))+'</option>';
    }).join("");
    if (cur) sel.value = cur;
    syncBulkOp();
  }
  function syncBulkOp(){
    var field = (document.getElementById("bulkField")||{}).value;
    var spec = fieldSpec(field);
    var op = document.getElementById("bulkOp");
    if (op){
      Array.prototype.forEach.call(op.options, function(o){
        if (o.value==="set") return;
        o.disabled = !(spec && spec.num);
      });
      if (spec && !spec.num && op.value!=="set") op.value = "set";
    }
    var box = document.getElementById("bulkReason");
    if (box) box.style.display = (spec && spec.stock) ? "block" : "none";
    bulkSig = "";
  }
  function bulkPayload(apply){
    var spec = fieldSpec(document.getElementById("bulkField").value);
    var body = {
      skus: selected(),
      field: document.getElementById("bulkField").value,
      op: document.getElementById("bulkOp").value,
      value: document.getElementById("bulkValue").value,
      apply: !!apply
    };
    if (spec && spec.stock){
      body.reason = document.getElementById("bulkReasonCode").value;
      body.reason_note = document.getElementById("bulkReasonNote").value;
    }
    return body;
  }
  function renderChangeTable(rows, unknown){
    var html = "";
    if (unknown && unknown.length){
      html += '<div class="unk"><b>'+esc(t("unknown"))+'</b><div>'+unknown.map(esc).join(", ")+'</div></div>';
    }
    if (!rows || !rows.length){
      html += '<div class="muted" style="margin-top:8px">'+esc(t("preview_empty"))+'</div>';
      return html;
    }
    html += '<div class="preview-wrap" style="margin-top:12px"><table class="preview-table"><thead><tr><th>'+esc(t("sku"))+'</th><th>'+esc(t("name"))+'</th><th>'+esc(t("field"))+'</th><th>'+esc(t("old"))+'</th><th>'+esc(t("neu"))+'</th></tr></thead><tbody>';
    html += rows.map(function(r){
      var spec = fieldSpec(r.field);
      var oldS = (spec && spec.money) ? money(r.old) : String(r.old==null?"":r.old);
      var newS = (spec && spec.money) ? money(r.new) : String(r.new==null?"":r.new);
      return '<tr><td class="sku">'+esc(r.sku)+'</td><td>'+esc(r.name||"")+'</td><td>'+esc(t("f_"+r.field)||r.field)+'</td><td>'+esc(oldS)+'</td><td><b>'+esc(newS)+'</b></td></tr>';
    }).join("");
    html += "</tbody></table></div>";
    return html;
  }
  function openBulk(){
    var skus = selected();
    if (!skus.length){ toast(t("bulk_need"), true); return; }
    fillBulkFields();
    document.getElementById("bulkWho").textContent = skus.length+" "+t("bulk_of");
    document.getElementById("bulkPreview").innerHTML = "";
    document.getElementById("bulkMsg").textContent = "";
    bulkSig = "";
    document.getElementById("bulkModal").classList.add("on");
    document.getElementById("bulkValue").focus();
  }
  function runBulk(apply){
    var body = bulkPayload(apply);
    var sig = JSON.stringify(body);
    if (apply && sig.replace('"apply":true','"apply":false') !== bulkSig && sig !== bulkSig){
      document.getElementById("bulkMsg").textContent = t("preview_first");
      return;
    }
    document.getElementById("bulkMsg").textContent = apply ? "…" : "…";
    fetch("/api/products/bulk-edit", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)})
      .then(function(r){ return r.json().then(function(d){ d._status=r.status; return d; }); })
      .then(function(d){
        if (!d.ok){
          document.getElementById("bulkMsg").textContent = d.error || t("save_failed");
          if (d.rows) document.getElementById("bulkPreview").innerHTML = renderChangeTable(d.rows, d.missing);
          return;
        }
        document.getElementById("bulkPreview").innerHTML = renderChangeTable(d.rows, d.missing);
        if (!apply){
          bulkSig = JSON.stringify(bulkPayload(false));
          document.getElementById("bulkMsg").textContent = (d.changed||0)+" "+t("would");
        } else {
          document.getElementById("bulkMsg").textContent = t("applied");
          toast(t("applied"));
          if (typeof load==="function") load();
          if (typeof loadStats==="function") loadStats();
        }
      })
      .catch(function(){ document.getElementById("bulkMsg").textContent = t("network"); });
  }

  var pasteRows = [];
  function parseSheet(text){
    var lines = String(text||"").replace(/\r\n/g,"\n").replace(/\r/g,"\n").split("\n");
    var rows = [];
    lines.forEach(function(line){
      if (!line.trim()) return;
      if (line.indexOf("\t")>=0) rows.push(line.split("\t"));
      else rows.push(line.split(","));
    });
    return rows;
  }
  var HEADER_MAP = {
    sku:"sku", name:"name", "product":"name", "product name":"name", title:"name",
    barcode:"barcode", upc:"barcode", ean:"barcode",
    shelf:"shelf_location", "shelf location":"shelf_location", location:"shelf_location", bin:"shelf_location",
    "on hand":"on_hand", on_hand:"on_hand", qty:"on_hand", quantity:"on_hand", stock:"on_hand",
    reorder:"reorder_point", "reorder point":"reorder_point", min:"reorder_point",
    cost:"cost", "unit cost":"cost", "avg cost":"cost",
    target:"target_price", "target price":"target_price",
    retail:"retail_price", msrp:"retail_price", "retail price":"retail_price",
    category:"category", supplier:"supplier", variant:"variant_name", "parent sku":"parent_sku", parent:"parent_sku"
  };
  function mapHeader(cell){
    var k = String(cell||"").trim().toLowerCase();
    return HEADER_MAP[k] || "";
  }
  function pasteOptions(selected){
    var opts = '<option value="">'+esc(t("ignore"))+'</option><option value="sku">'+esc(t("sku"))+'</option><option value="barcode">'+esc(t("f_barcode"))+'</option>';
    FIELDS.forEach(function(f){
      if (f.id==="barcode") return;
      if (f.admin && !isAdmin()) return;
      opts += '<option value="'+f.id+'">'+esc(t("f_"+f.id))+'</option>';
    });
    return opts.replace('value="'+selected+'"', 'value="'+selected+'" selected');
  }
  function rebuildPasteMap(){
    var text = document.getElementById("pasteBox").value;
    pasteRows = parseSheet(text);
    var host = document.getElementById("pasteMap");
    document.getElementById("pastePreview").innerHTML = "";
    if (!pasteRows.length){ host.innerHTML = ""; return; }
    var header = pasteRows[0].map(mapHeader);
    var useHeader = header.some(function(h){ return h==="sku" || h==="barcode" || h==="name"; });
    var width = pasteRows[0].length;
    var html = "";
    for (var i=0;i<width;i++){
      var guess = useHeader ? (header[i]||"") : (i===0 ? "sku" : "");
      var label = useHeader ? pasteRows[0][i] : (t("col")+" "+(i+1));
      html += '<label class="paste-map"><span>'+esc(label)+'</span><select data-col="'+i+'">'+pasteOptions(guess)+'</select></label>';
    }
    host.innerHTML = html;
    host.setAttribute("data-header", useHeader ? "1" : "0");
    syncPasteReason();
  }
  function syncPasteReason(){
    var host = document.getElementById("pasteMap");
    var needs = false;
    if (host) host.querySelectorAll("select").forEach(function(sel){ if (sel.value==="on_hand") needs = true; });
    var box = document.getElementById("pasteReason");
    if (box) box.style.display = needs ? "block" : "none";
  }
  function pasteBody(apply){
    var host = document.getElementById("pasteMap");
    var useHeader = host.getAttribute("data-header")==="1";
    var cols = [];
    host.querySelectorAll("select").forEach(function(sel){ cols.push(sel.value || ""); });
    var data = useHeader ? pasteRows.slice(1) : pasteRows.slice();
    return {
      key: document.getElementById("pasteKey").value,
      columns: cols,
      rows: data,
      apply: !!apply,
      reason: document.getElementById("pasteReasonCode").value,
      reason_note: document.getElementById("pasteReasonNote").value
    };
  }
  var pasteSig = "";
  function openPaste(){
    document.getElementById("pasteModal").classList.add("on");
    document.getElementById("pastePreview").innerHTML = "";
    document.getElementById("pasteMsg").textContent = "";
    pasteSig = "";
    document.getElementById("pasteBox").focus();
  }
  function runPaste(apply){
    if (!parseSheet(document.getElementById("pasteBox").value).length){
      document.getElementById("pasteMsg").textContent = t("paste_need");
      return;
    }
    var body = pasteBody(apply);
    if (body.columns.indexOf(body.key)<0){
      document.getElementById("pasteMsg").textContent = t("paste_map");
      return;
    }
    var sig = JSON.stringify(body);
    if (apply){
      var previewSig = JSON.stringify(pasteBody(false));
      if (previewSig !== pasteSig){
        document.getElementById("pasteMsg").textContent = t("preview_first");
        return;
      }
    }
    fetch("/api/products/paste", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)})
      .then(function(r){ return r.json(); })
      .then(function(d){
        if (!d.ok){ document.getElementById("pasteMsg").textContent = d.error || t("save_failed"); return; }
        document.getElementById("pastePreview").innerHTML = renderChangeTable(d.changes, d.unknown);
        if (!apply){
          pasteSig = JSON.stringify(pasteBody(false));
          document.getElementById("pasteMsg").textContent = (d.changed||0)+" "+t("would");
        } else {
          document.getElementById("pasteMsg").textContent = t("applied");
          toast(t("applied"));
          if (typeof load==="function") load();
        }
      })
      .catch(function(){ document.getElementById("pasteMsg").textContent = t("network"); });
  }

  function bind(){
    applyI18n();
    var rows = document.getElementById("rows");
    if (rows){
      rows.addEventListener("click", function(e){
        var photo = e.target.closest && e.target.closest(".cell-photo");
        if (photo){ startPhoto(photo.getAttribute("data-sku")); return; }
        var open = e.target.closest && e.target.closest(".open-prod");
        if (open){ if (typeof openP==="function") openP(open.getAttribute("data-sku")); return; }
        var td = e.target.closest && e.target.closest("td.cell");
        if (td && e.target.tagName!=="INPUT") beginEdit(td);
      });
      rows.addEventListener("change", function(e){
        if (e.target.classList && e.target.classList.contains("rsel") && typeof selChanged==="function") selChanged();
      });
      rows.addEventListener("keydown", function(e){
        var td = e.target.closest && e.target.closest("td.cell");
        if (!td || td.querySelector("input")) return;
        if (e.key==="Enter"){ e.preventDefault(); beginEdit(td); }
      });
    }
    var photo = document.getElementById("cellPhoto");
    if (photo) photo.addEventListener("change", function(){
      var file = this.files && this.files[0];
      var sku = this.getAttribute("data-sku");
      if (!file || !sku) return;
      var fd = new FormData();
      fd.append("file", file);
      fetch("/api/product/"+encodeURIComponent(sku)+"/image", {method:"POST", body:fd})
        .then(function(r){ return r.json(); })
        .then(function(d){
          if (!d.ok){ toast(d.error||t("save_failed"), true); return; }
          toast(t("saved"));
          if (typeof load==="function") load();
        })
        .catch(function(){ toast(t("network"), true); });
    });
    var lang = document.getElementById("langBtn");
    if (lang) lang.addEventListener("click", function(){
      localStorage.setItem("lang", LANG==="en" ? "es" : "en");
      location.reload();
    });
    var selF = document.getElementById("selFiltered");
    if (selF) selF.addEventListener("click", function(){
      if (typeof toggleAll==="function") toggleAll({checked:true});
    });
    var bEdit = document.getElementById("bEdit");
    if (bEdit) bEdit.addEventListener("click", openBulk);
    var bPaste = document.getElementById("bPaste");
    if (bPaste) bPaste.addEventListener("click", openPaste);
    var bPrev = document.getElementById("bulkPreviewBtn");
    if (bPrev) bPrev.addEventListener("click", function(){ runBulk(false); });
    var bApp = document.getElementById("bulkApplyBtn");
    if (bApp) bApp.addEventListener("click", function(){ runBulk(true); });
    var bClose = document.getElementById("bulkCloseBtn");
    if (bClose) bClose.addEventListener("click", function(){ document.getElementById("bulkModal").classList.remove("on"); });
    var bf = document.getElementById("bulkField");
    if (bf) bf.addEventListener("change", syncBulkOp);
    ["bulkOp","bulkValue","bulkReasonCode","bulkReasonNote"].forEach(function(id){
      var el = document.getElementById(id);
      if (el) el.addEventListener("input", function(){ bulkSig = ""; });
      if (el) el.addEventListener("change", function(){ bulkSig = ""; });
    });
    var pPrev = document.getElementById("pastePreviewBtn");
    if (pPrev) pPrev.addEventListener("click", function(){ runPaste(false); });
    var pApp = document.getElementById("pasteApplyBtn");
    if (pApp) pApp.addEventListener("click", function(){ runPaste(true); });
    var pClose = document.getElementById("pasteCloseBtn");
    if (pClose) pClose.addEventListener("click", function(){ document.getElementById("pasteModal").classList.remove("on"); });
    var box = document.getElementById("pasteBox");
    if (box) box.addEventListener("input", function(){ pasteSig = ""; rebuildPasteMap(); });
    var pk = document.getElementById("pasteKey");
    if (pk) pk.addEventListener("change", function(){ pasteSig = ""; });
    var map = document.getElementById("pasteMap");
    if (map) map.addEventListener("change", function(){ pasteSig = ""; syncPasteReason(); });
    var rOk = document.getElementById("reasonOk");
    if (rOk) rOk.addEventListener("click", function(){
      var reason = document.getElementById("reasonCode").value;
      var note = document.getElementById("reasonNote").value;
      var yes = reasonYes;
      closeReason();
      if (yes) yes(reason, note);
    });
    var rNo = document.getElementById("reasonCancel");
    if (rNo) rNo.addEventListener("click", function(){
      var no = reasonNo;
      closeReason();
      if (no) no();
    });
    var bc = document.getElementById("pBarcode");
    if (bc) bc.addEventListener("keydown", function(e){
      if (e.key==="Enter"){
        e.preventDefault();
        var name = document.getElementById("pName");
        if (name) name.focus();
      }
    });
  }
  if (document.readyState==="loading") document.addEventListener("DOMContentLoaded", bind);
  else bind();
})();
