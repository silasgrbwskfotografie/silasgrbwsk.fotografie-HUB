"""Tests der Übernahmen aus dem Emden Tigers Hub: stärkerer Passwort-Hash, Startseite aus Widgets, Notizen, Verteiler,
Postfach mit eigenen Ordnern, Verschieben, Alle gelesen, Entwürfen, Speicheranzeige und Einzelversand.
Aufruf im Projektordner:  python -m unittest discover -s tests -v
"""
import hashlib
import secrets
import threading
import time
import unittest
from unittest import mock

from fake_mail import FakeIMAP, FakeSMTP, Server, mail
from test_phase1 import Client, server


class Uebernahme(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.patches = [mock.patch("imaplib.IMAP4_SSL", FakeIMAP), mock.patch("smtplib.SMTP_SSL", FakeSMTP), mock.patch("smtplib.SMTP", FakeSMTP)]
        for p in cls.patches:
            p.start()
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
        for p in cls.patches:
            p.stop()

    def konto(self):
        Server.neu()
        server.PF_STATUS["daten"] = None
        st, k, _ = self.c.req("POST", "/api/mailkonten", {"name": "Studio", "adresse": "info@studio.example", "smtp_host": "smtp.studio.example", "smtp_port": 465})
        self.assertEqual(st, 201, k)
        self.c.req("PUT", f"/api/mailkonten/{k['id']}/passwort", {"passwort": "richtig"})
        self.addCleanup(lambda: self.c.req("DELETE", f"/api/mailkonten/{k['id']}"))
        return k["id"]

    def pf(self, kid, sub, **kw):
        st, body, _ = self.c.req("POST", f"/api/postfach/{sub}", {"konto": kid, **kw})
        return st, body

    # ---- Passwort ----
    def test_alter_hash_wird_beim_login_erneuert(self):
        salt = secrets.token_bytes(16)
        alt = f"scrypt${salt.hex()}${hashlib.scrypt(b'testpasswort-123', salt=salt, n=2 ** 14, r=8, p=1, dklen=32).hex()}"
        with server.db() as conn:
            conn.execute("UPDATE users SET pw_hash=? WHERE username='silas'", (alt,))
        self.assertEqual(Client(self.port).login()[0], 200)
        with server.db() as conn:
            neu = conn.execute("SELECT pw_hash FROM users WHERE username='silas'").fetchone()[0]
        self.assertTrue(neu.startswith(f"scrypt{2 ** 15}$"))
        self.assertEqual(Client(self.port).login()[0], 200)
        self.assertEqual(Client(self.port).login(pw="falsch-falsch")[0], 401)

    # ---- Startseite ----
    def test_startseite_auswahl(self):
        self.assertIsNone(self.c.req("GET", "/api/dashboard")[1]["layout"])
        lay = [{"k": "umsatz", "an": True, "breit": True}, {"k": "termine", "an": False}]
        self.assertEqual(self.c.req("PUT", "/api/dashlayout", {"layout": lay})[0], 200)
        self.assertEqual(self.c.req("GET", "/api/dashboard")[1]["layout"], [{"k": "umsatz", "an": True, "breit": True}, {"k": "termine", "an": False, "breit": False}])
        for falsch in ([{"k": "<script>"}], [{"k": "a"}, {"k": "a"}], "x"):
            self.assertEqual(self.c.req("PUT", "/api/dashlayout", {"layout": falsch})[0], 400)
        self.assertEqual(self.c.req("PUT", "/api/dashlayout", {"layout": None})[0], 200)   # zurück zum Standard
        self.assertIsNone(self.c.req("GET", "/api/dashboard")[1]["layout"])

    # ---- Notizen, Verteiler ----
    def test_notizen_und_verteiler(self):
        st, n, _ = self.c.req("POST", "/api/notizen", {"titel": "Location Hafen", "text": "Morgens gutes Licht\n" * 50})
        self.assertEqual(st, 201, n)
        self.assertEqual(self.c.req("POST", "/api/notizen", {"text": "ohne Titel"})[0], 400)
        self.assertEqual(self.c.req("POST", "/api/notizen", {"titel": "x", "text": "x" * 20001})[0], 400)
        st, v, _ = self.c.req("POST", "/api/mail_verteiler", {"name": "Models", "adressen": "a@b.example\nc@d.example, a@b.example"})
        self.assertEqual(st, 201, v)
        self.assertEqual(v["adressen"], "a@b.example\nc@d.example")
        self.assertEqual(self.c.req("POST", "/api/mail_verteiler", {"name": "Kaputt", "adressen": "keine-adresse"})[0], 400)

    # ---- Postfach ----
    def test_ordner_anlegen_umbenennen_loeschen(self):
        kid = self.konto()
        st, r = self.pf(kid, "folder", name="Aufträge 2026")
        self.assertEqual(st, 200, r)
        self.assertEqual(r["name"], "INBOX.Auftr&AOQ-ge 2026")   # wie bei Strato unter INBOX., Umlaut in IMAP-UTF-7
        st, r2 = self.pf(kid, "folder", name="Hochzeiten", parent=r["name"])
        self.assertEqual((st, r2["name"]), (200, "INBOX.Auftr&AOQ-ge 2026.Hochzeiten"))
        f = {x["name"]: x for x in self.c.req("GET", f"/api/postfach/folders?konto={kid}")[1]["folders"]}
        self.assertEqual((f[r2["name"]]["label"], f[r2["name"]]["depth"]), ("Hochzeiten", 1))
        self.assertEqual(self.pf(kid, "folder", name="a.b")[0], 400)
        self.assertEqual(self.pf(kid, "folder", name="Kunden")[0], 400)   # gibt es schon
        self.assertEqual(self.pf(kid, "folder", action="delete", folder=r["name"])[0], 400)   # hat Unterordner
        self.assertEqual(self.pf(kid, "folder", action="delete", folder="INBOX.Sent")[0], 400)   # kein eigener Ordner
        st, r3 = self.pf(kid, "folder", action="rename", folder=r["name"], name="Aufträge")
        self.assertEqual((st, r3["name"]), (200, "INBOX.Auftr&AOQ-ge"))
        self.assertIn("INBOX.Auftr&AOQ-ge.Hochzeiten", Server.ordner)
        Server.ablegen("INBOX.Auftr&AOQ-ge.Hochzeiten", mail())
        self.assertEqual(self.pf(kid, "folder", action="delete", folder="INBOX.Auftr&AOQ-ge.Hochzeiten")[0], 400)   # nicht leer
        Server.ordner["INBOX.Auftr&AOQ-ge.Hochzeiten"]["msgs"].clear()
        self.assertEqual(self.pf(kid, "folder", action="delete", folder="INBOX.Auftr&AOQ-ge.Hochzeiten")[0], 200)

    def test_verschieben_erledigt_ziel_alle_gelesen(self):
        kid = self.konto()
        u1, u2 = Server.ablegen("INBOX", mail()), Server.ablegen("INBOX", mail(betreff="Zweite"))
        st, r = self.pf(kid, "move", folder="INBOX", uid=u1, target="INBOX.Kunden")
        self.assertEqual(st, 200, r)
        self.assertEqual((r["folder"], len(Server.ordner["INBOX.Kunden"]["msgs"])), ("INBOX.Kunden", 1))
        self.assertEqual(self.pf(kid, "move", folder="INBOX", uid=u2, target="INBOX.Gibtsnicht")[0], 400)
        self.assertEqual(self.pf(kid, "move", folder="INBOX", uid=u2, target="INBOX.Drafts")[0], 400)
        st, r = self.pf(kid, "handled", folder="INBOX", uid=u2, dest="INBOX.Kunden")   # Erledigt in einen eigenen Ordner
        self.assertTrue(r["moved"], r)
        self.assertEqual(len(Server.ordner["INBOX.Kunden"]["msgs"]), 2)
        for _ in range(3):
            Server.ablegen("INBOX", mail())
        st, r = self.pf(kid, "allread", folder="INBOX")
        self.assertEqual((st, r["count"]), (200, 3))
        self.assertTrue(all("\\Seen" in m["flags"] for m in Server.ordner["INBOX"]["msgs"].values()))

    def test_entwurf_speichern_ersetzen_senden(self):
        kid = self.konto()
        st, r = self.pf(kid, "draft", to="a@b.example", subject="Angebot\r\nBcc: x@y", body="Hallo")
        self.assertEqual(st, 200, r)
        drafts = Server.ordner["INBOX.Drafts"]["msgs"]
        (uid, d), = drafts.items()
        self.assertIn("\\Draft", d["flags"])
        self.assertNotIn(b"\nBcc:", d["raw"])   # keine Kopfzeilen über den Betreff einschleusen
        m = self.c.req("GET", f"/api/postfach/message?konto={kid}&folder=INBOX.Drafts&uid={uid}")[1]
        self.assertTrue(m["draft"])
        self.pf(kid, "draft", to="a@b.example", subject="Angebot 2", body="Hallo", replace={"folder": "INBOX.Drafts", "uid": uid})
        self.assertEqual(len(drafts), 1)
        (uid2, _), = drafts.items()
        st, r = self.pf(kid, "send", to="a@b.example", subject="Angebot 2", body="Hallo", draft={"folder": "INBOX.Drafts", "uid": uid2})
        self.assertEqual(st, 200, r)
        self.assertEqual(len(drafts), 0)
        # nur Entwürfe werden entfernt, nie eine Mail aus einem anderen Ordner
        u = Server.ablegen("INBOX", mail())
        self.pf(kid, "draft", to="a@b.example", subject="x", body="y", replace={"folder": "INBOX", "uid": u})
        self.assertIn(u, Server.ordner["INBOX"]["msgs"])

    def test_signatur_im_design(self):
        self.c.req("PUT", "/api/einstellungen", {"fotograf_name": "Silas <Test>", "fotograf_telefon": "0170 123", "fotograf_weblink": "silasgrbwskfotografie.de"})
        kid = self.konto()
        st, r = self.pf(kid, "send", to="a@b.example", subject="Hallo", body="Text")
        self.assertEqual(st, 200, r)
        m = Server.gesendet[-1]
        html = m.get_body(("html",)).get_content()
        txt = m.get_body(("plain",)).get_content()
        self.assertIn("/signatur/logo.png", html)
        self.assertIn("Silas &lt;Test&gt;", html)   # Angaben werden maskiert
        self.assertIn('href="tel:+49170123"', html)
        self.assertIn("silasgrbwskfotografie.de", html)
        self.assertIn("Viele Grüße", txt)
        self.assertIn("Web: https://silasgrbwskfotografie.de", txt)
        # Bilder öffentlich (ohne Anmeldung), Vorschau nur angemeldet
        st, _, r = Client(self.port).req("GET", "/signatur/icon-mail.png")
        self.assertEqual((st, r.getheader("Content-Type")), (200, "image/png"))
        self.assertNotEqual(Client(self.port).req("GET", "/signatur/../server.py")[0], 200)   # nur PNG aus dem Signatur-Ordner
        st, body, r = self.c.req("GET", "/api/signatur")
        self.assertIn("unsafe-inline", r.getheader("Content-Security-Policy"))
        self.assertNotIn("unsafe-inline", self.c.req("GET", "/api/dashboard")[2].getheader("Content-Security-Policy"))   # nur die Vorschau
        self.assertEqual(Client(self.port).req("GET", "/api/signatur")[0], 401)
        # ohne Design: der eigene Text
        self.c.req("PUT", f"/api/mailkonten/{kid}", {"design_signatur": 0, "signatur": "Gruß Silas"})
        self.pf(kid, "send", to="a@b.example", subject="Hallo 2", body="Text")
        self.assertIn("Gruß Silas", Server.gesendet[-1].get_body(("plain",)).get_content())
        self.assertNotIn("logo.png", Server.gesendet[-1].get_body(("html",)).get_content())
        self.c.req("PUT", "/api/einstellungen", {"fotograf_name": "Silas Grabowski"})

    def test_speicher_und_einzelversand(self):
        kid = self.konto()
        q = self.c.req("GET", f"/api/postfach/folders?konto={kid}")[1]["quota"]
        self.assertEqual((q["limit"], q["warn"]), (5 * 1024 ** 3, False))
        Server.quota_kb = 100   # fast voll
        self.assertTrue(self.c.req("GET", f"/api/postfach/folders?konto={kid}")[1]["quota"]["warn"])
        with mock.patch("time.sleep"):
            st, r = self.pf(kid, "send", to="a@b.example, c@d.example", cc="e@f.example", subject="Infos", body="Hallo", separate=True)
        self.assertEqual(st, 200, r)
        self.assertEqual(sorted(m["To"] for m in Server.gesendet), ["a@b.example", "c@d.example", "e@f.example"])
        self.assertTrue(all(m["Cc"] is None for m in Server.gesendet))
        self.assertEqual(len(Server.ordner["INBOX.Sent"]["msgs"]), 3)
        # ab 6 Empfängern im Hintergrund
        Server.gesendet.clear()
        with mock.patch("time.sleep"):
            st, r = self.pf(kid, "send", to=", ".join(f"p{i}@b.example" for i in range(8)), subject="Viele", body="Hallo", separate=True)
            self.assertIn("einzeln verschickt", r["note"])
            for _ in range(100):
                if len(Server.gesendet) == 8:
                    break
                threading.Event().wait(0.02)   # time.sleep ist hier ausgeschaltet
        self.assertEqual(len(Server.gesendet), 8)
        self.assertEqual(self.pf(kid, "send", to=", ".join(f"p{i}@b.example" for i in range(21)), subject="x", body="y")[0], 400)   # ohne einzeln max. 20


if __name__ == "__main__":
    unittest.main()
