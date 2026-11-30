"""Tests Etappe 2: angemeldete Geräte, Abmeldung nach Inaktivität, Sicherheitswarnungen, Exporte nur mit erneuter Bestätigung.
Aufruf im Projektordner:  python -m unittest discover -s tests -v
"""
import http.client
import json
import threading
import time
import unittest
from unittest import mock

from test_phase1 import Client, server

IPAD = "Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X) AppleWebKit/605 Version/17.0 Mobile/15E148 Safari/604.1"


def login_mit_ua(port, ua):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.request("POST", "/auth/login", body=json.dumps({"username": "silas", "password": "testpasswort-123"}),
              headers={"X-Studio": "1", "Content-Type": "application/json", "User-Agent": ua})
    r = c.getresponse()
    r.read()
    cl = Client(port)
    cl.cookie = (r.getheader("Set-Cookie") or "").split(";")[0]
    c.close()
    return r.status, cl


def warten(push, n):
    """Warnungen laufen im Hintergrund: bis zu 5 Sekunden auf n Push-Aufrufe warten
    (time.sleep ist in test_phase1 für die Login-Bremse abgeschaltet, darum Event.wait)."""
    for _ in range(100):
        if push.call_count >= n:
            return
        threading.Event().wait(0.05)


class Etappe2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = server.make_server("127.0.0.1", 0)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        with server.db() as conn:
            server.set_setting(conn, "twofa_pflicht", "0")

    @classmethod
    def tearDownClass(cls):
        with server.db() as conn:
            server.set_setting(conn, "twofa_pflicht", "1")
            conn.execute("UPDATE users SET fail_count=0, fail_first=NULL, locked_until=NULL")
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def setUp(self):
        server.WARNUNG_ZULETZT.clear()
        self.c = Client(self.port)
        assert self.c.login()[0] == 200

    def test_export_nur_mit_schein(self):
        url = "/api/export/fahrten.csv?von=2048-01-01&bis=2048-01-31"
        st, r, _ = self.c.req("GET", url)
        self.assertEqual((st, r["reauth"]), (403, True))
        self.assertEqual(self.c.req("POST", "/api/reauth", {"zweck": "export", "code": "falsch"})[0], 400)
        self.assertEqual(self.c.req("POST", "/api/reauth", {"zweck": "loeschen", "code": "testpasswort-123"})[0], 400)
        schein = self.c.schein()
        with mock.patch.object(server, "send_push_async") as push:
            self.assertEqual(self.c.req("GET", url + schein)[0], 200)
            warten(push, 1)
        self.assertTrue(push.called)
        self.assertEqual(self.c.req("GET", url + schein)[0], 403)   # nur einmal gültig
        with mock.patch.object(server, "REAUTH_MINUTEN", -1):   # abgelaufen
            alt = self.c.schein()
        self.assertEqual(self.c.req("GET", url + alt)[0], 403)
        with server.db() as conn:
            conn.execute("UPDATE users SET fail_count=0, fail_first=NULL, locked_until=NULL")

    def test_geraete_liste_und_abmelden(self):
        st, ipad = login_mit_ua(self.port, IPAD)
        self.assertEqual(st, 200)
        liste = self.c.req("GET", "/api/geraete")[1]
        eigen = next(g for g in liste if g["dieses"])
        fremd = next(g for g in liste if g["geraet"] == "iPad · Safari")
        self.assertFalse(fremd["dieses"])
        self.assertEqual(self.c.req("DELETE", f"/api/geraete/{eigen['id']}")[0], 400)   # sich selbst über Abmelden
        self.assertEqual(self.c.req("DELETE", f"/api/geraete/{fremd['id']}")[0], 200)
        self.assertEqual(ipad.req("GET", "/api/me")[0], 401)
        _, zweites = login_mit_ua(self.port, IPAD)
        self.assertEqual(self.c.req("POST", "/api/geraete/andere", {})[0], 200)
        self.assertEqual(zweites.req("GET", "/api/me")[0], 401)
        self.assertEqual(self.c.req("GET", "/api/me")[0], 200)
        self.assertEqual(Client(self.port).req("GET", "/api/geraete")[0], 401)

    def test_abmeldung_nach_inaktivitaet(self):
        with server.db() as conn:
            conn.execute("UPDATE sessions SET last_seen=?", (time.time() - (server.SESSION_IDLE_DAYS * 86400 + 60),))
        self.assertEqual(self.c.req("GET", "/api/me")[0], 401)

    def test_warnung_neues_geraet_und_drosselung(self):
        with server.db() as conn:
            conn.execute("DELETE FROM bekannte_geraete WHERE geraet='Android · Firefox'")
        with mock.patch.object(server, "send_push_async") as push:
            login_mit_ua(self.port, "Mozilla/5.0 (Linux; Android 14) Gecko Firefox/120")
            warten(push, 1)
            self.assertEqual(push.call_count, 1)
            self.assertIn("neuen Gerät: Android · Firefox", push.call_args[0][1])
            login_mit_ua(self.port, "Mozilla/5.0 (Linux; Android 14) Gecko Firefox/120")   # jetzt bekannt: keine Warnung
            threading.Event().wait(0.5)
            server.sicherheitswarnung("test", "eins").join()
            server.sicherheitswarnung("test", "zwei").join()   # gleiche Art innerhalb von 30 Minuten: nur einmal
            self.assertEqual(push.call_count, 2)
        with server.db() as conn:
            self.assertTrue(conn.execute("SELECT 1 FROM audit_log WHERE action='Sicherheitswarnung'").fetchone())


if __name__ == "__main__":
    unittest.main()
