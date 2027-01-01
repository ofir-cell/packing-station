"""Claude connector: lets the owner ask Claude about lives, orders and packing.

A remote MCP server inside the app (the data is SQLite on this service's volume, which no
second service can mount). Claude adds it as a custom connector at ``/mcp/<org>``.

Off unless the deployment says otherwise:
  MCP_ORGS        comma list of workspaces that may be connected. Empty = every route here is 404.
  MCP_PUBLIC_URL  the site's address, https://www.getwhatnot.com by default. Requests on any
                  other host are 404, because tokens are tied to this address.
  MCP_BUSINESSES  which shops / live names belong to which business (see core.Businesses).
  MCP_SHOPIFY_*   optional: one Shopify store for one workspace, also read only (see shopify.py).

Access: a workspace ADMIN signs in to the app as usual (password + 2FA) and approves once.
Every call re-checks that person, the workspace and its subscription. One address per
workspace, so two companies are two separate connectors and can never mix.

Wiring: app.py calls ``init_mcp(app, ...)`` once. Nothing here changes an existing route,
template or table; it adds two tables of its own (hashed sign-in tokens) to platform.db.
"""
import fcntl
import json
import os
import re
import tempfile
import time
from html import escape
from urllib.parse import urlencode, urlparse

from flask import Blueprint, Response, jsonify, redirect, request, session

from . import core, inventory, shopify
from .oauth import SCOPE, OAuthError, Server

PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26")
CALLS_PER_HOUR = 600
AT_ONCE = 2                  # questions running together, of the app's 4 workers; the packing stations keep the rest
_ORG = re.compile(r"^[a-z0-9][a-z0-9_\-]{0,63}$")
# These two are called by Claude's servers with no cookie, so CSRF does not apply to them.
CSRF_EXEMPT_PREFIXES = ("/mcp/", "/oauth/mcp/token", "/oauth/mcp/register")

_PAGE = """<!doctype html><html lang=en><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1"><title>%(title)s</title><style>
body{font:15px/1.5 -apple-system,Segoe UI,Roboto,sans-serif;background:#f4f5f7;color:#1a2130;margin:0;
display:flex;min-height:100vh;align-items:center;justify-content:center}
main{background:#fff;border:1px solid #e4e7ec;border-radius:16px;padding:28px;max-width:480px;margin:16px}
h1{font-size:20px;margin:0 0 12px}ul{padding-left:20px}li{margin:4px 0}.muted{color:#586274;font-size:13px}
button,a.btn{font:600 15px inherit;border-radius:10px;padding:10px 18px;border:1px solid #d0d5dd;background:#fff;
color:#1a2130;cursor:pointer;text-decoration:none;display:inline-block}button.go{background:#4f46e5;color:#fff;border-color:#4f46e5}
table{width:100%%;border-collapse:collapse}td,th{text-align:left;padding:8px 6px;border-bottom:1px solid #e4e7ec;font-size:13px}
form{display:inline}</style></head><body><main>%(body)s</main></body></html>"""


def _slot():
    """One of AT_ONCE places, shared by all workers through file locks (a crashed worker frees its own)."""
    for n in range(AT_ONCE):
        f = open(os.path.join(tempfile.gettempdir(), "mcp-connector-%d.lock" % n), "a")
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return f
        except OSError:
            f.close()
    return None


def init_mcp(app, *, pdb, secret_key, get_user, user_roles, user_binding, needs_2fa, org_access, org_name,
             session_roles, is_super, paths, rate_ok, audit, autosync, csrf_cookie, retention_days):
    """Register the connector. Dependencies are passed in (as in mobile/), never imported."""
    bp = Blueprint("mcp_connector", __name__)
    server = Server(pdb, secret_key)

    # settings are read per request: a variable change needs no code path of its own
    def base():
        return (os.environ.get("MCP_PUBLIC_URL") or "https://www.getwhatnot.com").strip().rstrip("/")

    def orgs():
        return {o.strip() for o in os.environ.get("MCP_ORGS", "").split(",") if _ORG.match(o.strip())}

    def resource(org):
        return "%s/mcp/%s" % (base(), org)

    def org_of_resource(url):
        pre = base() + "/mcp/"
        org = url[len(pre):].rstrip("/") if url.startswith(pre) else ""
        return org if org in orgs() else None

    def page(title, body, status=200):
        r = Response(_PAGE % {"title": escape(title), "body": body}, status, mimetype="text/html")
        r.headers["Cache-Control"] = "no-store"
        return r

    def plain_json(data, status=200):
        r = jsonify(data)
        r.status_code = status
        r.headers["Cache-Control"] = "no-store"
        return r

    @bp.before_request
    def _gate():
        if not orgs() or request.host.lower() != urlparse(base()).netloc.lower():
            return Response("Not found", 404, mimetype="text/plain")

    def person_ok(username, org, binding):
        """Is the person behind a grant still an admin of this workspace, unchanged?"""
        u = get_user(username)
        return bool(u and u.get("org") == org and "admin" in user_roles(u) and not needs_2fa(u)
                    and user_binding(u) == binding and org in orgs() and org_access(org)[0])

    # ── discovery ────────────────────────────────────────────────────────────────
    @bp.get("/.well-known/oauth-protected-resource/mcp/<org>")
    def protected_resource(org):
        # the same answer for any well-formed name: it must not reveal which companies exist
        if not _ORG.match(org):
            return plain_json({"error": "not_found"}, 404)
        return plain_json({"resource": resource(org), "authorization_servers": [base()],
                           "scopes_supported": [SCOPE], "bearer_methods_supported": ["header"],
                           "resource_name": "Live operations (read only)"})

    @bp.get("/.well-known/oauth-authorization-server")
    def auth_server():
        b = base()
        return plain_json({"issuer": b, "authorization_endpoint": b + "/oauth/mcp/authorize",
                           "token_endpoint": b + "/oauth/mcp/token", "registration_endpoint": b + "/oauth/mcp/register",
                           "response_types_supported": ["code"], "response_modes_supported": ["query"],
                           "grant_types_supported": ["authorization_code", "refresh_token"],
                           "token_endpoint_auth_methods_supported": ["none"],
                           "code_challenge_methods_supported": ["S256"], "scopes_supported": [SCOPE],
                           "authorization_response_iss_parameter_supported": True})

    @bp.errorhandler(OAuthError)
    def _oauth_error(e):
        return plain_json({"error": e.code, "error_description": e.description}, e.status)

    @bp.post("/oauth/mcp/register")
    def register():
        return plain_json(server.register(request.get_json(silent=True)), 201)

    @bp.post("/oauth/mcp/token")
    def token():
        return plain_json(server.token(
            request.form, lambda g: person_ok(g["username"], g["org_id"], g["binding"]),
            lambda url, org: org_of_resource(url) == org))

    # ── the approval screen ──────────────────────────────────────────────────────
    _FIELDS = ("client_id", "redirect_uri", "response_type", "code_challenge", "code_challenge_method",
               "resource", "state", "scope")

    def _back_to_claude(p, **q):
        q.update({"state": p.get("state") or "", "iss": base()})
        r = redirect(p["redirect_uri"] + "?" + urlencode({k: v for k, v in q.items() if v}), 302)
        r.headers["Cache-Control"] = "no-store"
        return r

    @bp.route("/oauth/mcp/authorize", methods=["GET", "POST"])
    def authorize():
        p = {k: (request.values.get(k) or "")[:2000] for k in _FIELDS}
        try:
            client = server.check_request(p, lambda url: org_of_resource(url) is not None)
        except OAuthError as e:
            if getattr(e, "redirect", False):
                return _back_to_claude(p, error=e.code, error_description=e.description)
            return page("Can't connect", "<h1>Can't connect</h1><p>%s</p>" % escape(e.description), 400)
        org = org_of_resource(p["resource"])
        if not session.get("user"):
            return page("Sign in first", "<h1>Sign in first</h1><p>Sign in to the app as an admin in a new tab, then come "
                        "back here and continue.</p><p><a class=btn href=/login target=_blank rel=noopener>Open sign-in</a> "
                        "<a class=btn href=\"/oauth/mcp/authorize?%s\">I'm signed in, continue</a></p>" % escape(urlencode(p)))
        user = get_user(session["user"])
        if (is_super() or session.get("impersonator") or session.get("must_setup_2fa") or not user
                or "admin" not in session_roles() or session.get("org") != org
                or not person_ok(session["user"], org, user_binding(user))):
            return page("Not allowed", "<h1>This account can't connect it</h1><p>Only an admin of this workspace, with "
                        "two-step sign-in on, can approve. You are signed in as <b>%s</b>.</p>"
                        "<p><a class=btn href=/logout>Sign out</a></p>" % escape(str(session["user"])), 403)
        if request.method == "GET":
            tok = request.cookies.get(csrf_cookie) or os.urandom(24).hex()
            hidden = "".join('<input type=hidden name="%s" value="%s">' % (k, escape(v)) for k, v in p.items())
            r = page("Connect to Claude",
                     "<h1>Let %s read %s?</h1><p>It will be able to look up, but never change:</p><ul>"
                     "<li>Lives, sales, orders and cancellations</li><li>Picking and packing progress, and who packed</li>"
                     "<li>Links to packing videos, which still need a sign-in here</li>"
                     "<li>Products, stock, purchase costs, supplier invoices and every pick scan</li>%s</ul>"
                     "<p>It never sees buyers' names, usernames or addresses.</p>"
                     "<p class=muted>The approval goes to <b>%s</b>. Signed in as %s. You can disconnect any time at "
                     "/admin/claude-connector.</p><form method=post action=/oauth/mcp/authorize>%s"
                     "<input type=hidden name=_csrf value=\"%s\"><button class=go name=decision value=allow>Allow</button> "
                     "<button name=decision value=deny>Cancel</button></form>"
                     % (escape(client), escape(org_name(org)),
                        "<li>Orders, products and stock of its Shopify store</li>" if shopify.configured(org) else "",
                        escape(urlparse(p["redirect_uri"]).netloc),
                        escape(str(session["user"])), hidden, escape(tok)))
            if not request.cookies.get(csrf_cookie):
                r.set_cookie(csrf_cookie, tok, max_age=7 * 86400, secure=True, httponly=False, samesite="Lax")
            return r
        if request.form.get("decision") != "allow":
            return _back_to_claude(p, error="access_denied")
        code = server.issue_code(org, session["user"], user_binding(user), p["client_id"], p["redirect_uri"],
                                 p["code_challenge"])
        audit(session["user"], "claude.connect", org, client)
        return _back_to_claude(p, code=code)

    # ── see and cut connections ──────────────────────────────────────────────────
    @bp.route("/admin/claude-connector", methods=["GET", "POST"])
    def connections():
        org = session.get("org")
        if not session.get("user") or is_super() or "admin" not in session_roles() or org not in orgs():
            return redirect("/")
        if request.method == "POST":
            gid = request.form.get("id", "")
            if gid.isdigit() and server.revoke(org, int(gid)):
                audit(session["user"], "claude.disconnect", org, gid)
            return redirect("/admin/claude-connector")
        when = lambda t: time.strftime("%b %d, %Y %H:%M", time.localtime(t)) if t else "never"
        rows = "".join("<tr><td>%s<br><span class=muted>%s</span></td><td>%s</td><td>%s</td><td><form method=post>"
                       "<input type=hidden name=_csrf value=\"%s\"><input type=hidden name=id value=%d>"
                       "<button>Disconnect</button></form></td></tr>"
                       % (escape(g["client_name"]), escape(g["username"]), when(g["created_at"]), when(g["last_used_at"]),
                          escape(request.cookies.get(csrf_cookie, "")), g["id"]) for g in server.grants(org))
        return page("Claude connector", "<h1>Claude connector</h1><p>Address for Claude: <code>%s</code></p>%s"
                    % (escape(resource(org)), "<table><tr><th>Connected</th><th>Since</th><th>Last used</th><th></th></tr>%s</table>"
                       % rows if rows else "<p>Nothing is connected.</p>"))

    # ── the MCP endpoint ─────────────────────────────────────────────────────────
    def rpc(id_, result=None, error=None, status=200):
        body = {"jsonrpc": "2.0", "id": id_}
        body.update({"error": error} if error else {"result": result})
        return plain_json(body, status)

    def reader(org):
        p = paths(org)
        return core.Reader(org, p["shipments"], p["platform"], p["packing_log"],
                           businesses=core.load_business_rules(os.environ.get("MCP_BUSINESSES"), org),
                           base_url=base(), autosync=autosync(), company=org_name(org), retention_days=retention_days)

    @bp.route("/mcp/<org>", methods=["GET", "POST", "DELETE"])
    def mcp(org):
        origin = request.headers.get("Origin")
        if origin and origin not in (base(), "https://claude.ai"):
            return Response("Forbidden", 403, mimetype="text/plain")
        auth = request.headers.get("Authorization", "")
        raw = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
        grant = server.identify(raw, org) if raw and _ORG.match(org) else None
        if not grant or not person_ok(grant["username"], org, grant["binding"]):
            r = plain_json({"error": "invalid_token"}, 401)
            if _ORG.match(org):
                r.headers["WWW-Authenticate"] = 'Bearer %sresource_metadata="%s/.well-known/oauth-protected-resource/mcp/%s", scope="%s"' \
                    % ('error="invalid_token", ' if raw else "", base(), org, SCOPE)
            return r
        if request.method != "POST":
            return Response("", 405, {"Allow": "POST"})
        version = request.headers.get("MCP-Protocol-Version")
        if version and version not in PROTOCOLS:
            return Response("", 400)              # an empty 400 tells a newer client to use `initialize`
        msg = request.get_json(silent=True)
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
            return rpc(None, error={"code": -32600, "message": "Invalid request"}, status=400)
        method, id_, params = msg["method"], msg.get("id"), msg.get("params") or {}
        if "id" not in msg:
            return Response("", 202)
        if not isinstance(params, dict):
            return rpc(id_, error={"code": -32602, "message": "params must be an object"})
        store = shopify.configured(org)
        if method == "initialize":
            asked = params.get("protocolVersion")
            return rpc(id_, {"protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
                             "capabilities": {"tools": {}},
                             "instructions": core.INSTRUCTIONS + inventory.INSTRUCTIONS
                             + (shopify.INSTRUCTIONS if store else ""),
                             "serverInfo": {"name": "live-ops-hub", "title": org_name(org), "version": "1.0.0"}})
        if method == "ping":
            return rpc(id_, {})
        if method == "tools/list":
            return rpc(id_, {"tools": core.TOOLS + inventory.TOOLS + (shopify.TOOLS if store else [])})
        if method != "tools/call":
            return rpc(id_, error={"code": -32601, "message": "Method not found"})

        def answer(text, bad=False):
            return rpc(id_, {"content": [{"type": "text", "text": text}], "isError": bad})
        # the limiter keeps ONE window for all its keys, so this must stay at its usual hour
        if not rate_ok("mcp:%s" % grant["id"], limit=CALLS_PER_HOUR, window=3600):
            return answer("Too many questions this hour. Try again later.", True)
        name = params.get("name")
        slot = _slot()
        if not slot:
            return answer("Two questions are already running. Ask again when they are answered, one at a time.", True)
        try:
            if store and isinstance(name, str) and name in shopify.NAMES:
                out = shopify.call_tool(shopify.Store(store), name, params.get("arguments"))
            else:
                tools = inventory if isinstance(name, str) and name in inventory.NAMES else core
                with reader(org) as rd:
                    out = tools.call_tool(rd, name, params.get("arguments"))
        except KeyError:
            return rpc(id_, error={"code": -32602, "message": "Unknown tool"})
        except core.ToolError as e:
            return answer(str(e), True)
        except Exception as e:                    # details go to the log, never to the caller
            print("mcp tool %s failed for %s: %r" % (name, org, e), flush=True)
            return answer("The app could not answer that right now.", True)
        finally:
            slot.close()                          # also gives the place back
        audit(grant["username"], "claude.read", org, str(name))
        return answer(json.dumps(out, ensure_ascii=False, separators=(",", ":")))

    app.register_blueprint(bp)
    return bp
