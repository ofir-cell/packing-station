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
import random, uuid; random.seed(4)
T.switch(A, read=1); P = [("Velvet Lip Tint Rose 03", 9), ("Vanilla Body Mist 240ml", 3), ("Glow Serum 30ml", 5), ("Liquid Blush Coral", 4), ("Hair Repair Oil", 12), ("Eau de Parfum 50ml", 6), ("Setting Spray", 2), ("Lash Mascara Black", 3), ("Night Cream 50ml", 4), ("Clay Mask", 2), ("Lip Oil", 3), ("Body Scrub", 2)]
W = [("Changed my mind", 30), ("Item does not match the description", 22), ("Item arrived damaged", 18), ("Wrong item was sent", 14), ("Missing item", 9), ("Package was not received", 7)]
pick = [("Kim Sample", 1.0), ("Lee Sample", .7), ("Ana Sample", 1.9), ("New Sample", 1.0)]; pack = [("Pat Sample", 1.0), ("Max Sample", .8), ("Zoe Sample", 1.4)]
c = A.sdb(org); A._kit_ensure(c); rets = []; ships = []; its = []; N = int(os.environ.get("BOXES", "60000"))
for n, (name, _) in enumerate(P): c.execute("INSERT OR REPLACE INTO products(sku,name,on_hand,avg_cost) VALUES(?,?,5,3)", ("P%d" % n, name))
for k in range(90):
    for n in range(len(P)): c.execute("INSERT OR REPLACE INTO show_product_map(import_label,sticker_sku,part,product_sku) VALUES(?,?,0,?)", ("Sample LIVE %d" % (k // 6), str(10 + n), "P%d" % n))
for i in range(N):
    u = uuid.uuid4().hex[:12]; ago = random.random() * 88 + .2; order = "57" + str(uuid.uuid4().int)[:16]; kp, kf = pick[3] if i < 12 else random.choice(pick[:3]); pp, pf = random.choice(pack); at = now - ago * 86400
    lab = "Sample LIVE %d" % (int(ago) // 6); ships.append((u, lab, "94" + u, kp, pp, time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(at)))); ps = random.sample(range(len(P) + 1), 3)
    for p in ps: its.append((u, order, str(10 + p), P[p][0] if p < len(P) else "Surprise item"))
    p = ps[0]
    if random.random() < .0035 * (P[p][1] if p < len(P) else 8) * kf * pf / 1.0 and ago > 4 or i < 3:
        made = min(now - 3600, at + random.randint(3, 20) * 86400); rets.append({"return_id": "R" + u, "order_id": order, "return_type": random.choice(["RETURN_AND_REFUND"] * 4 + ["REFUND"]), "return_status": random.choice([RT.REFUNDED[1]] * 6 + [T.ON, "RETURN_OR_REFUND_REQUEST_CANCEL"]), "return_reason_text": random.choices([w for w, _ in W], [x for _, x in W])[0], "create_time": int(made), "update_time": int(made), "refund_amount": {"currency": "USD", "refund_total": "%.2f" % (8 + random.random() * 30)}, "return_line_items": [{"product_name": P[p][0] if p < len(P) else "Surprise item", "seller_sku": str(10 + p)}]})
c.executemany("INSERT INTO shipments(shipment_id,status,platform,import_label,tracking_code,picked_by,packed_by,packed_at) VALUES(?,'shipped','tiktok',?,?,?,?,?)", ships); c.executemany("INSERT INTO shipment_items(shipment_id,order_id,sku,product_name,quantity) VALUES(?,?,?,?,1)", its); import returns_why as RW
for r in rets: RW.keep(c, T.SHOP, RT.parse(r))
c.commit(); c.close(); A._tt_ret_ctl(org, marks='{"%s":{"at":1,"seen":1}}' % T.SHOP); print("returns", len(rets))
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
    p = page("admin", 1280, 900); p.goto(B + "/admin/returns"); t = time.time(); p.click("#tabWhy"); p.wait_for_selector(".ykpi"); print("took 30 days", round(time.time() - t, 2))
    snap(p, "1-why"); p.screenshot(path="shots/1-why-all.png", full_page=True); t = time.time(); p.click('[data-d="90"]'); p.wait_for_function("document.querySelector('#yDays [data-d=\"90\"].on')&&document.querySelectorAll('.ywk div').length>9"); print("took 90 days", round(time.time() - t, 2)); p.hover(".ywk div:nth-child(5)"); snap(p, "2-why-90")
    p.locator(".ybar", has_text="Wrong item").click(); p.wait_for_selector("#yOff"); p.wait_for_timeout(2500); p.screenshot(path="shots/3-why-wrong.png", full_page=True); assert p.locator(".ybar.off").count() == 5; p.click("#yOff"); p.wait_for_selector("#yOff", state="detached")
    p = page("admin", 393, 852); p.goto(B + "/admin/returns"); p.click("#tabWhy"); p.wait_for_selector(".ykpi"); p.wait_for_timeout(500); p.screenshot(path="shots/4-phone.png", full_page=True); print("overflow", p.evaluate("document.documentElement.scrollWidth-innerWidth"))
import base64, glob; sys.stdout.flush()
for f in sorted(glob.glob("shots/*.png")):
    b = io.BytesIO(); Image.open(f).convert("RGB").save(b, "JPEG", quality=88); t = base64.b64encode(b.getvalue()).decode()
    for i in range(0, len(t), 4000): os.write(1, ("\nIMG %s %d %s\n" % (os.path.basename(f)[:-4], i, t[i:i+4000])).encode())
print("ERRS", errs); sys.exit(1 if errs else 0)
