"""Website visual standards. Fails if indigo, Google Fonts, or unlabeled buttons return.

Renders the main pages with the Flask test client and also scans the website
template sources (templates.py, app.py). mobile/ and ios/ are out of scope.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ("templates.py", "app.py")
# letter (any language) or a digit counts as a visible label
_LABEL = re.compile(r"[A-Za-z0-9\u00C0-\u024F\u0590-\u05FF]")
_BUTTON = re.compile(r"<button\b([^>]*)>(.*?)</button>", re.I | re.S)
_BTN_ANCHOR = re.compile(
    r"<a\b([^>]*\bclass=\"[^\"]*\bbtn\b[^\"]*\"[^>]*)>(.*?)</a>", re.I | re.S
)


def _unlabeled(html):
    bad = []
    for rx in (_BUTTON, _BTN_ANCHOR):
        for m in rx.finditer(html or ""):
            attrs, inner = m.group(1), m.group(2)
            if "aria-label=" in attrs.lower():
                continue
            visible = re.sub(r"<[^>]+>", " ", inner)
            visible = re.sub(r"\s+", " ", visible).strip()
            if _LABEL.search(visible):
                continue
            bad.append(visible[:40] or "(empty)")
    return bad


def test_sources_have_no_indigo_or_google_fonts():
    for name in SOURCES:
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "#4f46e5" not in text.lower(), name
        assert "fonts.googleapis" not in text, name
        assert "fonts.gstatic" not in text, name
        low = text.lower()
        assert "font-size:11px" not in low and "font-size:10px" not in low
        assert "font-size:9px" not in low and "font-size:8px" not in low


def test_sources_define_shared_tokens_and_self_hosted_inter():
    text = (ROOT / "templates.py").read_text(encoding="utf-8")
    assert "peach-design-tokens" in text
    assert "--bg:#f8f5f2" in text
    assert "--primary:#bf4a69" in text
    assert "--decor:#d9748f" in text
    assert "font-display:swap" in text
    for weight in ("400", "500", "600", "700"):
        rel = "static/fonts/inter-latin-%s.woff2" % weight
        assert rel in text
        blob = (ROOT / rel).read_bytes()
        assert blob[:4] == b"wOF2", rel


def test_source_buttons_have_a_label():
    for name in SOURCES:
        bad = _unlabeled((ROOT / name).read_text(encoding="utf-8"))
        assert not bad, "%s unlabeled: %s" % (name, bad[:8])


def _session(client, appmod, user, role):
    with client.session_transaction() as s:
        s.update(user=user, role=role, roles=[role], org=appmod.DEFAULT_ORG, name=user)


def _assert_page(client, path):
    r = client.get(path)
    assert r.status_code == 200, path
    html = r.get_data(as_text=True)
    assert "--bg:#f8f5f2" in html, path
    assert "--primary:#bf4a69" in html, path
    assert "--decor:#d9748f" in html, path
    assert "#4f46e5" not in html.lower(), path
    assert "fonts.googleapis" not in html and "fonts.gstatic" not in html, path
    assert "inter-latin-400.woff2" in html, path
    bad = _unlabeled(html)
    assert not bad, "%s unlabeled: %s" % (path, bad[:8])
    return html


def test_rendered_pages_meet_the_design_standards(client, appmod):
    # Signed-out screens first. A session would bounce /login back to home.
    for path in ("/login", "/badge-login"):
        _assert_page(client, path)
    _session(client, appmod, "admin", "admin")
    pages = [
        "/home",
        "/dashboard",
        "/admin/inventory",
        "/pick",
        "/admin/returns",
        "/admin/cs",
        "/admin/api-keys",
        "/admin/control",
        "/users",
    ]
    for path in pages:
        html = _assert_page(client, path)
        if path == "/pick":
            assert "pick-screen" in html
    # Pack is the worker floor screen.
    _session(client, appmod, "worker1", "worker")
    pack = client.get("/")
    assert pack.status_code == 200
    html = pack.get_data(as_text=True)
    assert 'class="floor"' in html
    assert "--primary:#bf4a69" in html
    assert "#4f46e5" not in html.lower()
    # Pick opts into the floor dark-mode hook. Pack does not.
    pick = client.get("/pick")
    # worker may be allowed; if the role gate redirects, the admin render above already checked /pick
    if pick.status_code == 200:
        assert "pick-screen" in pick.get_data(as_text=True)


def test_self_hosted_font_is_served_and_csp_drops_google_fonts(client):
    font = client.get("/static/fonts/inter-latin-400.woff2")
    assert font.status_code == 200
    assert font.data[:4] == b"wOF2"
    csp = client.get("/login").headers.get("Content-Security-Policy", "")
    assert "fonts.googleapis" not in csp
    assert "fonts.gstatic" not in csp
    assert "font-src 'self'" in csp
