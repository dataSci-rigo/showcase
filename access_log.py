"""
Who reached the portal: every request and every login attempt, with the visitor's real address.

Through the Cloudflare tunnel every request arrives from 127.0.0.1, so the address is taken from
Cloudflare's CF-Connecting-IP header (and the country from CF-IPCountry, when Cloudflare sends it).
A direct local hit has no such header and is recorded as its own remote address (127.0.0.1).

Stored in data/access.db (kept ACCESS_KEEP_DAYS days), table `access`:
  ts, ip, country, user (the logged-in account, or the username a login tried), event, method, path,
  status, agent (browser user agent)
Events: "request" (any page or proxied app request), "login_ok", "login_fail", "login_locked".
Logging never breaks a request: errors are swallowed.

Read it on the owner-only page /_portal/access, or:
  sqlite3 -readonly data/access.db "SELECT datetime(ts,'unixepoch','localtime'),ip,country,user,event,path
                                     FROM access WHERE event!='request' ORDER BY ts DESC LIMIT 50"
"""
import os
import sqlite3
import threading
import time

import config

DB = os.path.join(config.DATA_DIR, "access.db")
KEEP_DAYS = getattr(config, "ACCESS_KEEP_DAYS", 90)
_lock = threading.Lock()
_last_prune = [0.0]


def _db(path=None):
    con = sqlite3.connect(path or DB, timeout=10)
    con.execute("""CREATE TABLE IF NOT EXISTS access(
        ts REAL, ip TEXT, country TEXT, user TEXT, event TEXT, method TEXT, path TEXT, status INT,
        agent TEXT)""")
    con.execute("CREATE INDEX IF NOT EXISTS access_ts ON access(ts)")
    return con


def client(req):
    """(ip, country) of the visitor behind the tunnel."""
    ip = req.headers.get("Cf-Connecting-Ip") or req.remote_addr or "?"
    return ip, req.headers.get("Cf-Ipcountry") or ""


def record(req, event, user, status, path=None):
    """One row per request or login attempt. Never raises."""
    try:
        ip, country = client(req)
        row = (time.time(), ip, country, user or "", event, req.method, (path or req.path)[:300],
               int(status or 0), (req.headers.get("User-Agent") or "")[:300])
        with _lock:
            os.makedirs(os.path.dirname(DB), exist_ok=True)
            con = _db()
            try:
                con.execute("INSERT INTO access VALUES (?,?,?,?,?,?,?,?,?)", row)
                if row[0] - _last_prune[0] > 3600:
                    con.execute("DELETE FROM access WHERE ts < ?", (row[0] - KEEP_DAYS * 86400,))
                    _last_prune[0] = row[0]
                con.commit()
            finally:
                con.close()
    except Exception:
        pass


def summary(days=7, limit=60):
    """For the owner page: recent login attempts, and visitors grouped by address."""
    since = time.time() - days * 86400
    with _lock:
        if not os.path.exists(DB):
            return [], []
        con = _db()
        try:
            logins = con.execute(
                "SELECT ts, ip, country, user, event, agent FROM access "
                "WHERE event != 'request' AND ts >= ? ORDER BY ts DESC LIMIT ?", (since, limit)).fetchall()
            visitors = con.execute(
                "SELECT ip, MAX(country), MIN(ts), MAX(ts), COUNT(*), "
                "GROUP_CONCAT(DISTINCT NULLIF(user, '')), "
                "SUM(event = 'login_fail'), SUM(event = 'request' AND user = '' AND status IN (302, 401, 403)), "
                "MAX(agent) "
                "FROM access WHERE ts >= ? GROUP BY ip ORDER BY MAX(ts) DESC LIMIT ?", (since, limit)).fetchall()
        finally:
            con.close()
    return logins, visitors


def browser(agent):
    """Short label for a user agent: 'Chrome on Linux', 'curl', 'bot'…"""
    a = agent or ""
    low = a.lower()
    if not a:
        return "(none)"
    for tool in ("curl", "wget", "python-requests", "python-urllib", "go-http-client", "zgrab", "masscan"):
        if tool in low:
            return tool
    if "bot" in low or "spider" in low or "crawl" in low:
        return "bot"
    name = next((n for k, n in (("edg/", "Edge"), ("opr/", "Opera"), ("firefox/", "Firefox"),
                                ("chrome/", "Chrome"), ("safari/", "Safari")) if k in low), "other")
    osys = next((n for k, n in (("android", "Android"), ("iphone", "iPhone"), ("ipad", "iPad"),
                                ("windows", "Windows"), ("mac os", "Mac"), ("linux", "Linux")) if k in low), "")
    return f"{name} on {osys}" if osys else name
