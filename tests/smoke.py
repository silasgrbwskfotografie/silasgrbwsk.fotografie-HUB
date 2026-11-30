"""Rauchtest: startet einen frischen Studio-Tool-Server (leere Datenbank, Testkonto, eigener Port) und prüft von außen,
ob er läuft und die wichtigsten Regeln hält. Nie gegen den echten Server.
Aufruf im Projektordner:  python tests/smoke.py      (Rückgabe 0 = alles in Ordnung)
"""
import base64
import hashlib
import hmac
import http.client
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
fehler = []


def pruefe(bedingung, text):
    print(("ok    " if bedingung else "FEHLER") + "  " + text)
    if not bedingung:
        fehler.append(text)


def freier_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def totp(secret_b32, t=None):
    """Eigene TOTP-Berechnung (RFC 6238), unabhängig vom Servercode."""
    key = base64.b32decode(secret_b32 + "=" * (-len(secret_b32) % 8), casefold=True)
    mac = hmac.new(key, int((t or time.time()) // 30).to_bytes(8, "big"), hashlib.sha1).digest()
    off = mac[-1] & 0x0F
    return f"{(int.from_bytes(mac[off:off + 4], 'big') & 0x7FFFFFFF) % 10 ** 6:06d}"


class Browser:
    def __init__(self, port):
        self.port, self.cookie = port, ""

    def req(self, method, path, body=None, csrf=True):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        h = {"X-Studio": "1"} if csrf else {}
        if self.cookie:
            h["Cookie"] = self.cookie
        data = json.dumps(body).encode() if body is not None else None
        if data is not None:
            h["Content-Type"] = "application/json"
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        raw = r.read()
        if r.getheader("Set-Cookie"):
            self.cookie = r.getheader("Set-Cookie").split(";")[0]
        try:
            inhalt = json.loads(raw) if raw else None
        except ValueError:
            inhalt = raw
        c.close()
        return r.status, inhalt, r


def main():
    daten = tempfile.mkdtemp(prefix="studio-smoke-")
    port, pw = freier_port(), "smoke-" + secrets.token_hex(8)
    env = {**os.environ, "STUDIO_DATA": daten, "STUDIO_PORT": str(port), "STUDIO_HOST": "127.0.0.1",
           "STUDIO_ADMIN_USER": "smoke", "STUDIO_ADMIN_PASSWORD": pw, "DOMAIN": "", "STUDIO_SECURE_COOKIES": "0", "STUDIO_TRUST_PROXY": "0"}
    log = open(Path(daten) / "server.log", "w+", encoding="utf-8", errors="replace")
    proc = subprocess.Popen([sys.executable, str(BASE / "server.py")], cwd=str(BASE), env=env, stdout=log, stderr=subprocess.STDOUT)
    try:
        b = Browser(port)
        for _ in range(100):   # bis zu 10 Sekunden auf den Start warten
            try:
                if b.req("GET", "/healthz")[0] == 200:
                    break
            except OSError:
                time.sleep(0.1)
        st, h, _ = b.req("GET", "/healthz")
        pruefe(st == 200 and h.get("ok"), f"Server startet mit leerer Datenbank (Version {h.get('version') if h else '?'})")

        # Seiten und Kopfzeilen
        st, _, r = b.req("GET", "/login")
        csp = r.getheader("Content-Security-Policy") or ""
        pruefe(st == 200, "Anmeldeseite erreichbar")
        pruefe("script-src 'self'" in csp and "unsafe" not in csp.split("script-src")[1].split(";")[0], "CSP: nur eigene Skripte, keine Inline-Skripte")
        pruefe("frame-ancestors 'none'" in csp and r.getheader("X-Content-Type-Options") == "nosniff", "CSP und nosniff gesetzt")
        for f in ("style.css", "login.js", "theme.js"):
            pruefe(b.req("GET", f"/static/{f}")[0] == 200, f"öffentliche Datei {f}")

        # Ohne Anmeldung nichts
        pruefe(b.req("GET", "/")[0] == 302, "Startseite ohne Anmeldung leitet zur Anmeldung")
        for pfad in ("/api/kunden", "/api/fehler", "/api/geraete", "/static/app.js"):
            pruefe(b.req("GET", pfad)[0] in (302, 401), f"{pfad} ohne Anmeldung gesperrt")
        pruefe(b.req("POST", "/auth/login", {"username": "smoke", "password": pw}, csrf=False)[0] == 403, "Anmeldung ohne CSRF-Kopfzeile abgelehnt")
        pruefe(b.req("POST", "/auth/login", {"username": "smoke", "password": "falsch"})[0] == 401, "falsches Passwort abgelehnt")

        # Anmeldung, Zwei-Faktor ist Pflicht
        st, r_, _ = b.req("POST", "/auth/login", {"username": "smoke", "password": pw})
        pruefe(st == 200, "Anmeldung mit Passwort")
        pruefe(b.req("GET", "/api/kunden")[0] == 403, "ohne eingerichtete Zwei-Faktor-Anmeldung nur die Seite Sicherheit")
        s = b.req("POST", "/api/me/2fa/setup", {"password": pw})[1]
        st, r_, _ = b.req("POST", "/api/me/2fa/enable", {"code": totp(s["secret"])})
        pruefe(st == 200 and len(r_.get("codes", [])) >= 8, "Zwei-Faktor einrichten, Wiederherstellungscodes erhalten")

        # Mit Anmeldung
        for f in ("app.js", "pages.js"):
            pruefe(b.req("GET", f"/static/{f}")[0] == 200, f"Programmdatei {f} nach Anmeldung erreichbar")
        st, k, _ = b.req("POST", "/api/kunden", {"name": "Smoke e.V.", "typ": "Verein"})
        pruefe(st == 201, "Kunde anlegen")
        st, v, _ = b.req("POST", "/api/vertraege", {"kunde_id": k["id"], "art": "Sponsoring", "beginn": "2026-01-01"})
        pruefe(st == 201, "Vertrag (Ablage) anlegen")
        html = "data:text/html;base64," + base64.b64encode(b"<html><script>alert(1)</script></html>").decode()
        pruefe(b.req("POST", f"/api/datei/vertraege/{v['id']}", {"name": "x.pdf", "data": html})[0] == 400, "verbotener Upload (HTML als PDF getarnt) abgelehnt")
        st, r_, _ = b.req("GET", "/api/export/fahrten.csv?von=2026-01-01&bis=2026-12-31")
        pruefe(st == 403 and r_.get("reauth"), "Export ohne Bestätigung abgelehnt")
        pruefe(b.req("GET", "/api/vertragsvorlagen")[0] == 200 and len(b.req("GET", "/api/vertragsvorlagen")[1]) >= 10, "Vertragsvorlagen beim ersten Start angelegt")
        pruefe(b.req("GET", "/api/dashboard")[0] == 200, "Startseite (Dashboard) lädt")

        # Am Ende: keine Serverfehler
        st, fe, _ = b.req("GET", "/api/fehler")
        pruefe(st == 200 and fe["fehler"] == [], "keine Serverfehler in der Fehler-Übersicht" + (f": {fe['fehler'][:2]}" if st == 200 and fe["fehler"] else ""))
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.seek(0)
        ausgabe = log.read()
        log.close()
        shutil.rmtree(daten, ignore_errors=True)
    pruefe("Traceback" not in ausgabe, "kein Traceback im Server-Log")
    if fehler:
        print("\n--- Server-Log ---\n" + ausgabe[-3000:])
    print(f"\n{'Rauchtest bestanden' if not fehler else str(len(fehler)) + ' Prüfung(en) fehlgeschlagen'}")
    return 1 if fehler else 0


if __name__ == "__main__":
    sys.exit(main())
