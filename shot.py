import os, sys, tempfile, threading, time, io
sys.path[:0] = [".", "tests"]; os.makedirs("shots", exist_ok=True)
import conftest, app as A, test_returns_tiktok as T, returns_tiktok as RT
from PIL import Image, ImageDraw
A.app.config["SESSION_COOKIE_SECURE"] = False
fake = T.TikTok(); org = A.DEFAULT_ORG
A._tt_request = fake.request; A._tt_valid_token = lambda o, s: {"access_token": "t", "shop_cipher": "c"}; A._tt_ensure_cipher = lambda o, s, t: t
A._tt_follow_shops = lambda o: [T.SHOP]; A._tt_is_paused = lambda o: False
A._tt_upload_image = lambda o, s, d, m: {"image_id": "i", "mime_type": m, "width": 9, "height": 9}
c = A.pdb(); c.execute("INSERT OR REPLACE INTO tiktok_shops(org_id,shop_id,shop_name,active,granted_scopes) VALUES(?,?,'Sample',1,'seller.return_refund.basic,seller.product.basic')", (org, T.SHOP)); c.commit(); c.close()
now = int(time.time()); D = 86400
rows = [("Velvet Lip Tint", "Rose 03", "214", "14.00", "Item arrived damaged", T.ON, 3, 20), ("Vanilla Body Mist 240ml", "", "88", "22.50", "Changed my mind", T.ON, 4, 41), ("Glow Serum 30ml", "", "17", "18.00", "Wrong item was sent", T.ON, 2, None),
        ("Liquid Blush", "Coral", "305", "9.00", "Item arrived damaged", T.ON, 5, None), ("Hair Repair Oil", "", "41", "27.00", "Does not match the description", T.ON, 19, None), ("Eau de Parfum 50ml", "", "560", "46.00", "Changed my mind", "AWAITING_BUYER_SHIP", 1, None),
        ("Setting Spray", "", "73", "12.50", "Item arrived damaged", "AWAITING_BUYER_SHIP", 0, None)]
trk = []; label = "Sample LIVE Dec 20"; fakeids = []
EX = [("19", "Lash Mascara"), ("231", "Night Cream 50ml"), ("305", "Liquid Blush Coral"), ("402", "Surprise item PART 2")]; EX = [e + (1,) for e in EX]
for n, (name, var, st, money, why, status, ago, hours) in enumerate(rows):
    order, lab, sid, out = T.packed(A, [(st, name, 1)] + (EX if n == 0 else [("19", "Lash Mascara", 1)]), label + " %d" % n); t = T.track(); trk.append(t)
    c = A.sdb(org); c.execute("DELETE FROM order_events WHERE shipment_id=?", (sid,))
    for k, act in ((st, "item_scanned"), ("19", "item_scanned"), ("231", "item_photo"), ("305", "item_skipped_nobarcode")): c.execute("INSERT INTO order_events(shipment_id,actor,action,detail,at) VALUES(?,?,?,?,'2026-12-20 14:02:10')", (sid, "Kim Picker", act, "#%s x" % k))
    for k, sku in ((st, "P%d" % n), ("19", "PM"), ("231", "PN")):
        c.execute("INSERT OR REPLACE INTO products(sku,name,on_hand,avg_cost,image_url) VALUES(?,?,5,3,?)", (sku, {"PM": "Lash Mascara Volume Black", "PN": "Night Repair Cream 50ml"}.get(sku, (name + " " + var).strip()), "https://img.example/%d.png" % (n if k == st else 3 if k == "19" else 4))); c.execute("INSERT OR REPLACE INTO show_product_map(import_label,sticker_sku,part,product_sku) VALUES(?,?,0,?)", (lab, k, sku))
    c.commit(); c.close()
    if n != 3: T.log_video(A, out, "sample%d.webm" % n, real=n != 4)
    it = dict(T.item(name, st), sku_name=var, product_image={"url": "https://img.example/%d.png" % n})
    fakeids.append(fake.put(order=order, track=t if status == T.ON else "", status=status, refund=money, items=[it], return_reason_text=why, update_time=now - ago * D, **({"seller_next_action_response": [{"action": RT.CHECK, "deadline": now + hours * 3600}]} if hours else {})))
T.switch(A, read=1); A._tt_ret_all()
with A.update_json(A.USERS_FILE) as u:
    for r in ("admin", "worker"): u["s" + r] = {"password": A._h("sample-1234"), "role": r, "name": "Dana Sample", "org": org}
from werkzeug.serving import make_server
threading.Thread(target=make_server("127.0.0.1", 5099, A.app, threaded=True).serve_forever, daemon=True).start(); B = "http://127.0.0.1:5099"
def art(n):
    cols = ["#f4a6b8", "#f3d7a5", "#bfe3d0", "#f2b59a", "#c7c3ee", "#a9cdf0", "#dcdcdc"]; im = Image.new("RGB", (200, 200), cols[n % 7]); d = ImageDraw.Draw(im); d.rounded_rectangle((70, 50, 130, 170), 14, fill="white"); d.rectangle((84, 28, 116, 52), fill="#444"); b = io.BytesIO(); im.save(b, "PNG"); return b.getvalue()
from flask.sessions import SecureCookieSessionInterface
def cookie(role): return SecureCookieSessionInterface().get_signing_serializer(A.app).dumps({"user": "s" + role, "role": role, "roles": [role], "name": "Dana Sample", "org": org})
errs = []
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    br = pw.chromium.launch(executable_path="/usr/bin/google-chrome")
    def page(role, w=1280, h=860):
        cx = br.new_context(viewport={"width": w, "height": h}, device_scale_factor=2, timezone_id="America/New_York"); cx.add_cookies([{"name": A.app.config.get("SESSION_COOKIE_NAME", "session"), "value": cookie(role), "url": B}])
        cx.route("https://img.example/**", lambda r: r.fulfill(body=art(int("".join(filter(str.isdigit, r.request.url)) or 0)), content_type="image/png"))
        p = cx.new_page(); p.on("pageerror", lambda e: errs.append("page: " + str(e)[:300])); p.on("console", lambda m: errs.append("console: " + m.text[:300]) if m.type == "error" and "ERR_" not in m.text else None); p.on("dialog", lambda d: d.accept()); return p
    def snap(p, n): p.wait_for_timeout(900); p.screenshot(path="shots/%s.png" % n)
    p = page("admin", 1280, 900); p.goto(B + "/admin/returns"); print("url", p.url)
    vid = p.evaluate("""async()=>{const c=document.createElement('canvas');c.width=640;c.height=360;const x=c.getContext('2d');const r=new MediaRecorder(c.captureStream(20),{mimeType:'video/webm'});const b=[];r.ondataavailable=e=>b.push(e.data);r.start();
      for(let i=0;i<40;i++){x.fillStyle='#3b4252';x.fillRect(0,0,640,360);x.fillStyle='#c89b6d';x.fillRect(170,130,300,180);x.fillStyle='#a97f54';x.fillRect(170,130,300,26);x.fillStyle='#f4a6b8';x.fillRect(250+i,40+i*2,60,90);x.fillStyle='#fff';x.font='22px sans-serif';x.fillText('SAMPLE PACKING VIDEO',20,34);await new Promise(z=>setTimeout(z,50));}
      r.stop();await new Promise(z=>r.onstop=z);const a=new Uint8Array(await new Blob(b).arrayBuffer());let s='';a.forEach(v=>s+=String.fromCharCode(v));return btoa(s)}""")
    import base64 as b64
    for n in (0, 1, 2, 5, 6): open(os.path.join(A.video_dir(org), "sample%d.webm" % n), "wb").write(b64.b64decode(vid))
    p.click("#tabWay"); p.wait_for_selector("#wRows .nm"); assert p.locator("#wRows tr").count() == 7
    hrefs = p.eval_on_selector_all("#wRows a.trk", "x=>x.map(a=>a.href.split('=')[0])"); print("links", hrefs); assert len(hrefs) == 5 and all("tools.usps.com" in u for u in hrefs)
    def row(n): return p.locator("#wRows tr", has_text=rows[n][0]).first
    row(0).click(); p.wait_for_selector(".dlg.wide .bx"); p.fill(".newNote", "Buyer says the tint leaked. Check the cap when the box comes."); p.click(".addNote"); p.wait_for_selector(".nrow")
    p.evaluate("document.querySelector('.dlg').scrollTop=0"); snap(p, "2-window-top"); p.wait_for_timeout(900); print("video", p.evaluate("(()=>{const v=document.querySelector('.dlg video');return [v.readyState,v.videoWidth]})()"))
    assert p.locator(".bx.back").count() == 1
    p.evaluate("(()=>{const v=document.querySelector('.dlg');(v.scrollHeight>v.clientHeight?v:document.querySelector('.veil')).scrollTop=99999})()"); snap(p, "3-window-bottom")
    p.keyboard.press("Escape"); assert p.locator(".veil").count() == 0
    for n in (3, 4): row(n).click(); p.wait_for_selector(".dlg.wide .gap"); print("gap", n, p.locator(".dlg .gap").all_inner_texts()); p.click(".dlg .x")
    row(1).click(); p.wait_for_selector(".arch"); p.click(".arch"); p.wait_for_selector(".veil", state="detached"); p.wait_for_timeout(900); assert p.locator("#wRows tr").count() == 6
    snap(p, "1-list"); p.click('#wChips [data-g="archive"]'); p.wait_for_timeout(900); assert p.locator("#wRows tr").count() == 1; snap(p, "4-archive")
    row(1).click(); p.wait_for_selector(".arch"); assert "Bring back" in p.inner_text(".arch"); p.click(".arch"); p.wait_for_timeout(900); p.click('#wChips [data-g=""]'); p.wait_for_timeout(900); assert p.locator("#wRows tr").count() == 7
    row(2).focus(); p.keyboard.press("Enter"); p.wait_for_selector(".dlg.wide .bx"); p.click(".dlg .x")
    p = page("worker", 393, 852); p.goto(B + "/admin/returns"); p.click("#tabWay"); p.wait_for_selector("#wRows .nm"); p.locator("#wRows tr", has_text=rows[0][0]).first.click(); p.wait_for_selector(".dlg.wide .bx"); snap(p, "5-phone-floor"); tx = p.inner_text(".dlg"); assert "$" not in tx and "office only" in tx and p.locator(".arch").count() == 0
    print("overflow", p.evaluate("[document.documentElement.scrollWidth-innerWidth, document.querySelector('.dlg').scrollWidth-document.querySelector('.dlg').clientWidth]")); assert not fake.answers()
import base64, glob; sys.stdout.flush()
for f in sorted(glob.glob("shots/*.png")):
    b = io.BytesIO(); Image.open(f).convert("RGB").save(b, "JPEG", quality=88); t = base64.b64encode(b.getvalue()).decode()
    for i in range(0, len(t), 4000): os.write(1, ("\nIMG %s %d %s\n" % (os.path.basename(f)[:-4], i, t[i:i+4000])).encode())
print("ERRS", errs); sys.exit(1 if errs else 0)
