"""Tests Fehler-Übersicht: unerwartete Fehler geben eine allgemeine Meldung, landen ohne Eingaben in der Liste, nur angemeldet sichtbar.
Aufruf im Projektordner:  python -m unittest discover -s tests -v
"""
import threading
import unittest
from unittest import mock

from test_phase1 import Client, server


class Fehler(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = server.make_server("127.0.0.1", 0)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        with server.db() as conn:
            server.set_setting(conn, "twofa_pflicht", "0")
        cls.c = Client(cls.port)
        assert cls.c.login()[0] == 200

    @classmethod
    def tearDownClass(cls):
        with server.db() as conn:
            server.set_setting(conn, "twofa_pflicht", "1")
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def test_unerwarteter_fehler(self):
        self.c.req("DELETE", "/api/fehler")
        with mock.patch.object(server, "dashboard", side_effect=ZeroDivisionError("geheim=123")):
            st, r, _ = self.c.req("GET", "/api/dashboard?suche=privat")
        self.assertEqual(st, 500)
        self.assertNotIn("geheim", r["error"])   # keine Details an den Browser
        self.assertNotIn("ZeroDivision", r["error"])
        f = self.c.req("GET", "/api/fehler")[1]["fehler"][0]
        self.assertEqual((f["methode"], f["pfad"], f["konto"]), ("GET", "/api/dashboard", "silas"))   # ohne Parameter
        self.assertIn("ZeroDivisionError", f["fehler"])
        self.assertRegex(f["stelle"], r"^server\.py:\d+ ")
        self.assertEqual(self.c.req("GET", "/api/dashboard")[0], 200)   # Server läuft weiter
        self.assertEqual(Client(self.port).req("GET", "/api/fehler")[0], 401)
        self.assertEqual(self.c.req("DELETE", "/api/fehler")[0], 200)
        self.assertEqual(self.c.req("GET", "/api/fehler")[1]["fehler"], [])

    def test_hoechstens_100(self):
        for i in range(105):
            try:
                raise ValueError(i)
            except ValueError as e:
                server.record_error(e, quelle="Test")
        self.assertEqual(len(server.SERVER_ERRORS), 100)
        self.assertEqual(server.SERVER_ERRORS[0]["fehler"], "ValueError: 104")   # neuester oben


if __name__ == "__main__":
    unittest.main()
