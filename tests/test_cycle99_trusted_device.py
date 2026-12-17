"""Cycle-99: "remember this device for 14 days" for admin 2FA. After a valid code with remember=true
the device gets a signed trusted-device cookie, so the next login skips the TOTP step — but only on
that device, and only until 2FA is reset (which rebinds the token and revokes every trusted device)."""
import time

HTTPS = "https://localhost"   # secure cookie only flows over https


def _pw(A, user="admin", pw="secret123"):
    with A.update_json(A.USERS_FILE) as uu:
        uu.setdefault(user, {"name": user, "org": A.DEFAULT_ORG})
        uu[user].update({"password": A._h(pw), "role": "admin", "name": user, "org": A.DEFAULT_ORG})
        for k in ("twofa_enabled", "twofa_secret", "recovery_codes", "trusted_ver"):
            uu[user].pop(k, None)


def _h(client):
    client.set_cookie("csrf_token", "tok")
    return {"X-CSRF-Token": "tok", "Content-Type": "application/json"}


def _enable_2fa(A, client, H):
    client.post("/api/login", json={"username": "admin", "password": "secret123"}, headers=H, base_url=HTTPS)
    secret = client.post("/api/2fa/setup", headers=H, base_url=HTTPS).get_json()["secret"]
    client.post("/api/2fa/enable", json={"code": A._totp_at(secret, time.time())}, headers=H, base_url=HTTPS)
    return secret


def test_remember_device_skips_2fa_next_login(appmod, client):
    A = appmod; _pw(A); H = _h(client)
    secret = _enable_2fa(A, client, H)
    client.get("/logout", base_url=HTTPS)

    H = _h(client)
    r1 = client.post("/api/login", json={"username": "admin", "password": "secret123"}, headers=H, base_url=HTTPS).get_json()
    assert r1.get("twofa") is True
    r2 = client.post("/api/login/2fa", json={"code": A._totp_at(secret, time.time()), "remember": True},
                     headers=H, base_url=HTTPS)
    assert r2.get_json()["ok"] is True
    assert "gwn_td" in r2.headers.get("Set-Cookie", "")          # trusted cookie issued

    client.get("/logout", base_url=HTTPS)
    # next login on THIS device: password alone logs in, no code asked
    r3 = client.post("/api/login", json={"username": "admin", "password": "secret123"}, headers=H, base_url=HTTPS).get_json()
    assert r3["ok"] is True and r3.get("trusted") is True and r3.get("twofa") is not True


def test_without_remember_still_asks_for_code(appmod, client):
    A = appmod; _pw(A); H = _h(client)
    secret = _enable_2fa(A, client, H)
    client.get("/logout", base_url=HTTPS)
    H = _h(client)
    client.post("/api/login", json={"username": "admin", "password": "secret123"}, headers=H, base_url=HTTPS)
    client.post("/api/login/2fa", json={"code": A._totp_at(secret, time.time())}, headers=H, base_url=HTTPS)  # no remember
    client.get("/logout", base_url=HTTPS)
    r = client.post("/api/login", json={"username": "admin", "password": "secret123"}, headers=H, base_url=HTTPS).get_json()
    assert r.get("twofa") is True and r.get("trusted") is not True


def test_resetting_2fa_revokes_trusted_devices(appmod, client):
    A = appmod; _pw(A); H = _h(client)
    secret = _enable_2fa(A, client, H)
    client.get("/logout", base_url=HTTPS)
    H = _h(client)
    client.post("/api/login", json={"username": "admin", "password": "secret123"}, headers=H, base_url=HTTPS)
    client.post("/api/login/2fa", json={"code": A._totp_at(secret, time.time()), "remember": True}, headers=H, base_url=HTTPS)
    # rebind: a new TOTP secret (simulating a 2FA reset) must invalidate the old trusted cookie
    with A.update_json(A.USERS_FILE) as uu:
        uu["admin"]["twofa_secret"] = A._totp_new_secret()
    client.get("/logout", base_url=HTTPS)
    r = client.post("/api/login", json={"username": "admin", "password": "secret123"}, headers=H, base_url=HTTPS).get_json()
    assert r.get("twofa") is True and r.get("trusted") is not True
