"""Sign-in for the connector: a small OAuth 2.1 authorization server (code + PKCE, rotating
refresh tokens), only as wide as Claude's custom connectors need.

What keeps it narrow:
  * codes are only ever sent to Claude's own callback address (ALLOWED_REDIRECTS);
  * a token belongs to one company's connector address and is useless at any other;
  * the database keeps SHA-256 hashes, never a usable code or token;
  * a grant dies with its owner: removed, demoted, password or 2FA changed, or revoked.

Client registration is stateless (the client_id is signed, not stored), so the public
registration endpoint cannot be used to fill the database. Stdlib only; no Flask here.
"""
import base64
import hashlib
import hmac
import json
import re
import secrets
import time

ALLOWED_REDIRECTS = ("https://claude.ai/api/mcp/auth_callback",)
SCOPE = "read"
CODE_TTL = 300
ACCESS_TTL = 3600
REFRESH_TTL = 60 * 86400
REFRESH_GRACE = 120          # a refresh whose answer was lost may be retried briefly
_VERIFIER = re.compile(r"^[A-Za-z0-9\-._~]{43,128}$")
_CHALLENGE = re.compile(r"^[A-Za-z0-9\-_]{43}$")


class OAuthError(Exception):
    def __init__(self, code, description="", status=400):
        super().__init__(code)
        self.code, self.description, self.status = code, description, status


def _hash(value):
    return hashlib.sha256(("mcp:" + (value or "")).encode()).hexdigest()


def _b64(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def ensure_tables(c):
    c.execute("""CREATE TABLE IF NOT EXISTS mcp_grants(
        id INTEGER PRIMARY KEY AUTOINCREMENT, org_id TEXT NOT NULL, username TEXT NOT NULL,
        binding TEXT NOT NULL, client_id TEXT NOT NULL, client_name TEXT DEFAULT '',
        created_at INTEGER NOT NULL, last_used_at INTEGER DEFAULT 0, revoked_at INTEGER DEFAULT 0)""")
    c.execute("""CREATE TABLE IF NOT EXISTS mcp_secrets(
        hash TEXT PRIMARY KEY, kind TEXT NOT NULL, grant_id INTEGER NOT NULL,
        challenge TEXT DEFAULT '', redirect_uri TEXT DEFAULT '',
        expires_at INTEGER NOT NULL, used_at INTEGER DEFAULT 0)""")
    c.execute("CREATE INDEX IF NOT EXISTS idx_mcp_secrets_grant ON mcp_secrets(grant_id)")
    c.commit()


class Server:
    """``db`` returns an open platform.db connection; ``key`` signs client ids."""

    def __init__(self, db, key, now=time.time):
        self._db, self._key, self._now = db, key if isinstance(key, bytes) else str(key).encode(), now
        self._made = False

    def _ready(self, c):
        if not self._made:
            ensure_tables(c)
            self._made = True

    # clients ---------------------------------------------------------------------
    def _sign(self, body):
        return _b64(hmac.new(self._key, b"mcp-client:" + body.encode(), hashlib.sha256).digest())

    def register(self, meta):
        uris = meta.get("redirect_uris") if isinstance(meta, dict) else None
        if not isinstance(uris, list) or not uris or any(u not in ALLOWED_REDIRECTS for u in uris):
            raise OAuthError("invalid_redirect_uri", "Only Claude's connector callback is accepted.")
        name = re.sub(r"[^\w .\-()]", "", str(meta.get("client_name") or "Claude"))[:40].strip() or "Claude"
        body = _b64(json.dumps({"n": name, "r": secrets.token_urlsafe(8)}, separators=(",", ":")).encode())
        return {"client_id": "mcpc_%s.%s" % (body, self._sign(body)), "client_name": name,
                "client_id_issued_at": int(self._now()), "redirect_uris": uris,
                "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
                "token_endpoint_auth_method": "none", "scope": SCOPE}

    def client_name(self, client_id):
        """The registered name, or None when this server did not issue the id."""
        m = re.match(r"^mcpc_([A-Za-z0-9\-_]{1,200})\.([A-Za-z0-9\-_]{43})$", str(client_id or ""))
        if not m or not hmac.compare_digest(self._sign(m.group(1)), m.group(2)):
            return None
        raw = m.group(1)
        return json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))["n"]

    # authorize -------------------------------------------------------------------
    def check_request(self, p, resource_ok):
        """Validate an authorization request. Problems with the client or its address must be
        SHOWN, never redirected; the rest may be reported back to Claude (``redirect`` True)."""
        name = self.client_name(p.get("client_id"))
        if not name:
            raise OAuthError("invalid_client", "Unknown client. Remove the connector in Claude and add it again.")
        if p.get("redirect_uri") not in ALLOWED_REDIRECTS:
            raise OAuthError("invalid_request", "That return address is not allowed.")
        def back(code, why):
            e = OAuthError(code, why); e.redirect = True
            return e
        if p.get("response_type") != "code":
            raise back("unsupported_response_type", "response_type must be code")
        if p.get("code_challenge_method") != "S256" or not _CHALLENGE.match(p.get("code_challenge") or ""):
            raise back("invalid_request", "PKCE with S256 is required")
        if not resource_ok(p.get("resource") or ""):
            raise back("invalid_target", "Unknown resource")
        return name

    def issue_code(self, org, username, binding, client_id, redirect_uri, challenge):
        c = self._db()
        try:
            self._ready(c)
            now = int(self._now())
            c.execute("DELETE FROM mcp_secrets WHERE expires_at<?", (now - 86400,))
            gid = c.execute("""INSERT INTO mcp_grants(org_id,username,binding,client_id,client_name,created_at)
                               VALUES(?,?,?,?,?,?)""",
                            (org, username, binding, client_id, self.client_name(client_id), now)).lastrowid
            code = secrets.token_urlsafe(32)
            c.execute("INSERT INTO mcp_secrets(hash,kind,grant_id,challenge,redirect_uri,expires_at) VALUES(?,?,?,?,?,?)",
                      (_hash(code), "code", gid, challenge, redirect_uri, now + CODE_TTL))
            c.commit()
            return code
        finally:
            c.close()

    # token -----------------------------------------------------------------------
    def _pair(self, c, gid):
        now = int(self._now())
        c.execute("DELETE FROM mcp_secrets WHERE expires_at<?", (now - 86400,))
        access, refresh = "mcpa_" + secrets.token_urlsafe(32), "mcpr_" + secrets.token_urlsafe(32)
        c.execute("INSERT INTO mcp_secrets(hash,kind,grant_id,expires_at) VALUES(?,?,?,?)",
                  (_hash(access), "access", gid, now + ACCESS_TTL))
        c.execute("INSERT INTO mcp_secrets(hash,kind,grant_id,expires_at) VALUES(?,?,?,?)",
                  (_hash(refresh), "refresh", gid, now + REFRESH_TTL))
        return {"access_token": access, "token_type": "Bearer", "expires_in": ACCESS_TTL,
                "refresh_token": refresh, "scope": SCOPE}

    @staticmethod
    def _revoke(c, gid, now):
        c.execute("UPDATE mcp_grants SET revoked_at=? WHERE id=? AND revoked_at=0", (now, gid))
        c.execute("DELETE FROM mcp_secrets WHERE grant_id=? AND kind<>'refresh'", (gid,))

    def token(self, form, still_allowed, resource_ok):
        """``still_allowed(grant)`` re-checks the person behind the grant."""
        kind = {"authorization_code": "code", "refresh_token": "refresh"}.get(form.get("grant_type"))
        if not kind:
            raise OAuthError("unsupported_grant_type")
        c = self._db()
        try:
            self._ready(c)
            c.execute("BEGIN IMMEDIATE")            # one winner when the same code arrives twice
            now = int(self._now())
            row = c.execute("""SELECT s.*, g.org_id, g.username, g.binding, g.client_id, g.revoked_at
                               FROM mcp_secrets s JOIN mcp_grants g ON g.id=s.grant_id
                               WHERE s.hash=? AND s.kind=?""",
                            (_hash(form.get("code") if kind == "code" else form.get("refresh_token")), kind)).fetchone()
            bad = OAuthError("invalid_grant", "Sign in again.")
            if not row or row["revoked_at"] or row["client_id"] != form.get("client_id"):
                raise bad
            if row["used_at"] and (kind == "code" or now - row["used_at"] > REFRESH_GRACE):
                self._revoke(c, row["grant_id"], now); c.commit()      # replayed: somebody else has it
                raise bad
            if row["expires_at"] < now:
                raise bad
            if kind == "code":
                v = form.get("code_verifier") or ""
                if (form.get("redirect_uri") != row["redirect_uri"] or not _VERIFIER.match(v) or
                        not hmac.compare_digest(_b64(hashlib.sha256(v.encode()).digest()), row["challenge"])):
                    raise bad
            if form.get("resource") and not resource_ok(form["resource"], row["org_id"]):
                raise OAuthError("invalid_target", "Unknown resource")
            if not still_allowed(row):
                self._revoke(c, row["grant_id"], now); c.commit()
                raise bad
            if not row["used_at"]:
                c.execute("UPDATE mcp_secrets SET used_at=? WHERE hash=?", (now, row["hash"]))
            out = self._pair(c, row["grant_id"])
            c.commit()
            return out
        finally:
            try:
                c.rollback()
            finally:
                c.close()

    def identify(self, access_token, org):
        """The live grant behind a token presented at ``org``'s address, or None."""
        if not str(access_token or "").startswith("mcpa_"):
            return None
        c = self._db()
        try:
            self._ready(c)
            now = int(self._now())
            g = c.execute("""SELECT g.* FROM mcp_secrets s JOIN mcp_grants g ON g.id=s.grant_id
                             WHERE s.hash=? AND s.kind='access' AND s.expires_at>=? AND g.revoked_at=0
                               AND g.org_id=?""", (_hash(access_token), now, org)).fetchone()
            if not g:
                return None
            if now - (g["last_used_at"] or 0) > 60:
                c.execute("UPDATE mcp_grants SET last_used_at=? WHERE id=?", (now, g["id"])); c.commit()
            return dict(g)
        finally:
            c.close()

    # management --------------------------------------------------------------------
    def grants(self, org):
        c = self._db()
        try:
            self._ready(c)
            return [dict(r) for r in c.execute(
                """SELECT id, username, client_name, created_at, last_used_at FROM mcp_grants g
                   WHERE org_id=? AND revoked_at=0
                     AND EXISTS(SELECT 1 FROM mcp_secrets s WHERE s.grant_id=g.id AND s.kind='refresh')
                   ORDER BY id DESC LIMIT 100""", (org,))]
        finally:
            c.close()

    def revoke(self, org, grant_id):
        c = self._db()
        try:
            self._ready(c)
            row = c.execute("SELECT id FROM mcp_grants WHERE id=? AND org_id=? AND revoked_at=0", (grant_id, org)).fetchone()
            if row:
                self._revoke(c, row["id"], int(self._now())); c.commit()
            return bool(row)
        finally:
            c.close()
