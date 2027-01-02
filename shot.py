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
trk = []; label = "Sample LIVE Jan 1"
for n, (name, var, st, money, why, status, ago, hours) in enumerate(rows):
    order, _ = T.sold(A, [(st, name, 1)], label + " %d" % n); t = T.track(); trk.append(t)
    it = dict(T.item(name, st), sku_name=var, product_image={"url": "https://img.example/%d.png" % n})
    fake.put(order=order, track=t if status == T.ON else "", status=status, refund=money, items=[it], return_reason_text=why, update_time=now - ago * D, **({"seller_next_action_response": [{"action": RT.CHECK, "deadline": now + hours * 3600}]} if hours else {}))
T.product(A, "0850000000017"); c = A.sdb(org); c.execute("UPDATE products SET name=? WHERE sku='0850000000017'", ("Velvet Lip Tint Rose 03",)); c.execute("INSERT INTO show_product_map(import_label,sticker_sku,part,product_sku) VALUES(?,'214',0,'0850000000017')", (label + " 0",)); c.commit(); c.close()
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
    p = page("admin"); p.goto(B + "/admin/returns"); print("url", p.url); p.click("#tabWay"); p.wait_for_selector("#wRows .nm"); snap(p, "1-on-the-way")
    assert p.locator("#wRows tr").count() == 7
    p.click("#tabRec"); p.fill("#recTrk", trk[0]); p.press("#recTrk", "Enter"); p.wait_for_selector(".block.tt"); snap(p, "2-receive")
    cid = A.sdb(org).execute("SELECT MAX(id) FROM return_cases").fetchone()[0]
    c = A.sdb(org); c.execute("INSERT INTO return_photos(case_id,photo_key,label,uploaded_by) VALUES(?,'s.png','damage','Dana')", (cid,)); c.execute("UPDATE return_cases SET status='in_review' WHERE id=?", (cid,)); c.execute("UPDATE return_items SET qty_received=1,condition='Damaged' WHERE case_id=?", (cid,)); c.commit(); c.close()
    d = A.org_path(org, "returns"); os.makedirs(d, exist_ok=True); open(os.path.join(d, "s.png"), "wb").write(art(0))
    p.click("#tabWay"); p.wait_for_selector("[data-open]"); p.click("[data-open]"); p.wait_for_selector("#vDet .ttYes"); assert p.is_disabled("#vDet .ttYes") and p.is_disabled("#vDet .ttNo"); p.screenshot(path="shots/3-case-off.png", full_page=True)
    T.switch(A, send=1); p.click("#tabWay"); p.wait_for_selector("[data-open]"); p.click("[data-open]"); p.wait_for_selector("#vDet .ttYes:not([disabled])")
    p.click("#vDet .ttPh"); p.wait_for_selector("#vDet .ttPhBox img"); p.click("#vDet .ttNo"); p.wait_for_selector("#rjWhy option:nth-child(2)", state="attached"); p.select_option("#rjWhy", index=1); snap(p, "4-reject"); p.click("#ttBack")
    p.click("#vDet .ttYes"); snap(p, "5-approve"); assert not fake.answers(); p.click("#ttGo"); p.wait_for_selector(".veil", state="detached"); p.wait_for_timeout(900); assert len(fake.answers()) == 1; p.screenshot(path="shots/6-answered.png", full_page=True)
    p.click("#tabQ"); snap(p, "7-queue")
    T.switch(A, send=0); p = page("worker", 393, 852); p.goto(B + "/admin/returns"); p.click("#tabWay"); p.wait_for_selector("#wRows .nm"); snap(p, "8-phone-floor"); assert "$" not in p.inner_text("#vWay"); print("overflow", p.evaluate("document.documentElement.scrollWidth-innerWidth"))
    p.locator("[data-here]").first.click(); p.wait_for_selector(".block.tt"); snap(p, "9-phone-receive")
import base64, glob
for f in sorted(glob.glob("shots/*.png")):
    b = io.BytesIO(); Image.open(f).convert("RGB").save(b, "JPEG", quality=88); t = base64.b64encode(b.getvalue()).decode()
    for i in range(0, len(t), 4000): print("IMG", os.path.basename(f)[:-4], t[i:i+4000])
print("ERRS", errs); sys.exit(1 if errs else 0)
