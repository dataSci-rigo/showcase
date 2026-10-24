"""Access log (access_log.py) through the real portal routes, fully sandboxed: accounts are injected in
memory and both databases point into a temporary folder, so users.json, data/access.db and data/usage.db
are never touched. No backend needs to run.

Run:  conda run -n p312 python test_access_log.py
"""
import argparse
import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from werkzeug.security import generate_password_hash

import access_log
import config
import portal_app


def main() -> int:
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()
    fails = []

    def check(name, ok, info=""):
        print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))
        if not ok:
            fails.append(name)

    owner = sorted(config.OWNER_USERS)[0]
    with tempfile.TemporaryDirectory() as d:
        access_log.DB = os.path.join(d, "access.db")
        config.USAGE_DB = os.path.join(d, "usage.db")
        portal_app.load_users = lambda: {owner: generate_password_hash("owner-pw"),
                                         "testguest": generate_password_hash("guest-pw")}
        portal_app._fails.clear()
        app = portal_app.app
        app.config["TESTING"] = True
        bob = {"Cf-Connecting-Ip": "203.0.113.7", "Cf-Ipcountry": "NL",
               "User-Agent": "Mozilla/5.0 zgrab/0.x"}
        me = {"Cf-Connecting-Ip": "198.51.100.20", "Cf-Ipcountry": "US",
              "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/150.0 Safari/537.36"}

        c = app.test_client()
        c.get("/.env", headers=bob)
        c.post("/_portal/login", data={"username": "admin", "password": "admin"}, headers=bob)
        g = app.test_client()
        g.post("/_portal/login", data={"username": "testguest", "password": "guest-pw"}, headers=bob)
        r = g.get("/_portal/access", headers=bob)
        check("guest cannot see the access page", r.status_code == 403, str(r.status_code))
        check("guest home has no access link", b"recent access" not in g.get("/_portal/", headers=bob).data)

        o = app.test_client()
        o.post("/_portal/login", data={"username": owner, "password": "owner-pw"}, headers=me)
        check("owner home has the access link", b"/_portal/access" in o.get("/_portal/", headers=me).data)
        o.get("/_portal/api/usage", headers=me)
        r = o.get("/_portal/access", headers=me)
        page = r.data.decode()
        check("owner sees the access page", r.status_code == 200, str(r.status_code))

        con = sqlite3.connect(access_log.DB)
        rows = con.execute("SELECT ip, country, user, event, path, status FROM access ORDER BY ts").fetchall()
        con.close()
        check("scanner probe logged with real IP", ("203.0.113.7", "NL", "", "request", "/.env", 302) in rows, rows)
        check("failed login logged with the username tried",
              ("203.0.113.7", "NL", "admin", "login_fail", "/_portal/login", 200) in rows, rows)
        check("guest login logged", any(r[2] == "testguest" and r[3] == "login_ok" for r in rows))
        check("owner login logged with owner's IP",
              any(r[0] == "198.51.100.20" and r[2] == owner and r[3] == "login_ok" for r in rows))
        check("login POST not double-logged as a request",
              not any(r[3] == "request" and r[4] == "/_portal/login" and r[5] == 200 and r[2] == "admin" for r in rows))
        check("budget poll not logged", not any(r[4] == "/_portal/api/usage" for r in rows))
        check("page marks the viewer's address", "198.51.100.20" in page and 'class="tag you"' in page)
        check("page shows the failed attempt", "admin" in page and "wrong password" in page and "203.0.113.7" in page)
        check("page labels a scanner's browser", "zgrab" in page)
        check("page labels a normal browser", "Chrome on Linux" in page)

        for i in range(config.MAX_FAILS + 1):
            c.post("/_portal/login", data={"username": "root", "password": str(i)}, headers=bob)
        con = sqlite3.connect(access_log.DB)
        locked = con.execute("SELECT COUNT(*) FROM access WHERE event='login_locked'").fetchone()[0]
        con.close()
        check("lockout logged", locked >= 1, str(locked))

        access_log.DB = os.path.join(d, "nope", "deeper", "x.db")
        os.chmod(d, 0o500)
        try:
            r = app.test_client().get("/_portal/login", headers=bob)
            check("a broken log never breaks a request", r.status_code == 200, str(r.status_code))
        finally:
            os.chmod(d, 0o700)
    print("ALL PASS" if not fails else f"{len(fails)} FAILED")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
