"""Tests Tablet-Modus: die Sitzung ist serverseitig auf einen Vertrag gesperrt, Entsperren nur mit Code (2FA) bzw. Passwort.
Aufruf im Projektordner:  python -m unittest discover -s tests -v
"""
import threading
import unittest
from unittest import mock

from test_phase1 import Client, server
from test_vertraege_digital import BILD


class Tablet(unittest.TestCase):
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
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def setUp(self):
        self.c = Client(self.port)
        assert self.c.login()[0] == 200
        k = self.c.req("POST", "/api/kunden", {"name": "Tablet e.V.", "typ": "Verein"})[1]
        v = {x["art"]: x for x in self.c.req("GET", "/api/vertragsvorlagen")[1]}
        self.d = self.c.req("POST", "/api/vertragsdokumente", {"vorlage_id": v["Einwilligungs- und Nutzungsvereinbarung"]["id"], "kunde_id": k["id"]})[1]
        self.d2 = self.c.req("POST", "/api/vertragsdokumente", {"vorlage_id": v["Model-Release"]["id"], "kunde_id": k["id"]})[1]

    def sperren(self):
        st, r, _ = self.c.req("POST", f"/api/vertragsdokumente/{self.d['id']}/tablet", {})
        self.assertEqual(st, 200, r)

    def test_gesperrt_nur_dieser_vertrag(self):
        self.sperren()
        self.assertEqual(self.c.req("GET", "/api/me")[1]["user"]["nur_vertrag"], self.d["id"])
        for pfad in ("/api/kunden", "/api/vertraege", f"/api/vertragsdokumente/{self.d2['id']}", "/api/vertragsdokumente", "/api/postfach/konten",
                     "/api/einstellungen", "/api/dashboard", f"/api/vertragsdokumente/{self.d['id']}/pdf"):
            st, r, _ = self.c.req("GET", pfad)
            self.assertEqual(st, 403, pfad)
            self.assertEqual(r["tablet"], self.d["id"])
        self.assertEqual(self.c.req("PUT", f"/api/vertragsdokumente/{self.d['id']}", {"text": "geändert"})[0], 403)   # Text nicht änderbar
        self.assertEqual(self.c.req("POST", f"/api/vertragsdokumente/{self.d2['id']}/tablet", {})[0], 403)   # nicht auf einen anderen umschalten
        self.assertEqual(self.c.req("GET", f"/api/vertragsdokumente/{self.d['id']}")[0], 200)
        self.assertEqual(self.c.req("GET", "/")[0], 200)
        self.assertEqual(self.c.req("GET", "/static/app.js")[0], 200)
        # Unterschreiben bleibt möglich
        with mock.patch.object(server, "fotograf_unterschrift", return_value=server.jpeg_aus_dataurl(BILD)):
            st, r, _ = self.c.req("POST", f"/api/vertragsdokumente/{self.d['id']}/abschluss", {"unterschriften": {"Verein": {"name": "Max", "bild": BILD}}})
        self.assertEqual(st, 200, r)
        self.assertEqual(self.c.req("GET", "/api/kunden")[0], 403)   # nach dem Unterschreiben weiter gesperrt

    def test_entsperren(self):
        self.sperren()
        st, r, _ = self.c.req("POST", "/api/tablet/entsperren", {"code": "falsch"})
        self.assertEqual(st, 400)
        self.assertEqual(self.c.req("GET", "/api/kunden")[0], 403)
        # mit Zwei-Faktor zählt nur der Code aus der App, nicht das Passwort
        with mock.patch.object(server, "twofa_enabled", return_value=True), mock.patch.object(server, "twofa_check", side_effect=lambda c, u, code: "totp" if code == "123456" else ""):
            self.assertEqual(self.c.req("POST", "/api/tablet/entsperren", {"code": "testpasswort-123"})[0], 400)
            self.assertEqual(self.c.req("POST", "/api/tablet/entsperren", {"code": "123456"})[0], 200)
        self.assertEqual(self.c.req("GET", "/api/kunden")[0], 200)
        self.assertIsNone(self.c.req("GET", "/api/me")[1]["user"]["nur_vertrag"])
        with server.db() as conn:
            conn.execute("UPDATE users SET fail_count=0, fail_first=NULL, locked_until=NULL WHERE username='silas'")

    def test_ohne_zwei_faktor_mit_passwort(self):
        self.sperren()
        self.assertEqual(self.c.req("POST", "/api/tablet/entsperren", {"code": "testpasswort-123"})[0], 200)
        self.assertEqual(self.c.req("GET", "/api/kunden")[0], 200)

    def test_andere_geraete_nicht_betroffen(self):
        andere = Client(self.port)
        assert andere.login()[0] == 200
        self.sperren()
        self.assertEqual(andere.req("GET", "/api/kunden")[0], 200)   # Sperre gilt nur für die Sitzung des Tablets
        self.c.req("POST", "/api/tablet/entsperren", {"code": "testpasswort-123"})

    def test_unterschriebener_vertrag_nicht_sperrbar(self):
        with server.db() as conn:
            conn.execute("UPDATE vertragsdokumente SET status='Unterschrieben' WHERE id=?", (self.d2["id"],))
        self.assertEqual(self.c.req("POST", f"/api/vertragsdokumente/{self.d2['id']}/tablet", {})[0], 400)


if __name__ == "__main__":
    unittest.main()
