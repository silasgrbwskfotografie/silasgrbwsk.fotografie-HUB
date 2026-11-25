"""Tests digitale Verträge: Vorlagen, Entwurf mit vorausgefüllten Feldern, Unterschrift, PDF mit Prüfsumme, Sperre nach Abschluss, Versand.
Aufruf im Projektordner:  python -m unittest discover -s tests -v
"""
import base64
import json
import threading
import unittest
from unittest import mock

import vertragsdoc as vd
from fake_mail import FakeIMAP, FakeSMTP, Server
from test_phase1 import Client, server

# kleines echtes JPEG (120 x 40 Pixel, eine Linie), wie es das Tablet als Unterschrift schickt
JPEG = base64.b64decode(open(__file__.replace("test_vertraege_digital.py", "unterschrift_test.b64"), encoding="ascii").read())
BILD = "data:image/jpeg;base64," + base64.b64encode(JPEG).decode()


class Parser(unittest.TestCase):
    def test_bausteine(self):
        b = vd.parse("# Titel\n## § 1 {{Kunde}}\nName: {{Name}} [ ] m [x] w\n- Punkt {{Name}}\n\n{{Unterschrift: Model}}\n{{Unterschrift?: Zeuge}}")
        self.assertEqual([x["t"] for x in b], ["titel", "h", "p", "li", "leer", "sig", "sig"])
        self.assertEqual(vd.felder(b), ["Kunde", "Name"])
        self.assertEqual(vd.boxen(b), {"1": False, "2": True})
        self.assertEqual(vd.unterschriften(b), [{"rolle": "Model", "pflicht": True}, {"rolle": "Zeuge", "pflicht": False}])
        self.assertTrue(vd.ist_fotograf("Künstler") and vd.ist_fotograf("Fotograf") and not vd.ist_fotograf("Model"))

    def test_jpeg_info(self):
        self.assertEqual(vd.jpeg_info(JPEG), (120, 40, 3))
        with self.assertRaises(ValueError):
            vd.jpeg_info(b"\x89PNG....")


class Digital(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = server.make_server("127.0.0.1", 0)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        with server.db() as conn:
            server.set_setting(conn, "twofa_pflicht", "0")
            cls.paket = conn.execute("SELECT id FROM pakete WHERE name='Basic'").fetchone()[0]
        cls.c = Client(cls.port)
        assert cls.c.login()[0] == 200
        cls.vorlagen = {v["art"]: v for v in cls.c.req("GET", "/api/vertragsvorlagen")[1]}
        cls.c.req("PUT", "/api/einstellungen", {"fotograf_name": "Silas Grabowski", "fotograf_plz_ort": "26723 Emden"})

    @classmethod
    def tearDownClass(cls):
        with server.db() as conn:
            server.set_setting(conn, "twofa_pflicht", "1")
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def neu(self, table, **v):
        st, r, _ = self.c.req("POST", f"/api/{table}", v)
        self.assertEqual(st, 201, r)
        return r

    def entwurf(self, art="Shootingvertrag"):
        k = self.neu("kunden", name="Anna Muster", typ="Einzelperson")
        self.neu("kontakte", kunde_id=k["id"], name="Anna Muster", email="anna@beispiel.example", telefon="0491 123")
        a = self.neu("auftraege", kunde_id=k["id"], paket_id=self.paket, datum="2027-04-03", ort="Emden Hafen")
        return self.neu("vertragsdokumente", vorlage_id=self.vorlagen[art]["id"], kunde_id=k["id"], auftrag_id=a["id"]), k

    def test_vorlagen_aus_den_dateien(self):
        self.assertEqual(sorted(self.vorlagen), sorted(["Model-Release", "TFP-Vertrag", "Property-Release", "Datenschutzinformation",
                                                        "Einwilligungs- und Nutzungsvereinbarung", "Shootingvertrag", "Sponsoring",
                                                        "Firmenshooting", "Einwilligung Mitarbeitende", "Eventshooting"]))
        self.assertIn("{{Unterschrift: Kundin / Model}}", self.vorlagen["Shootingvertrag"]["text"])
        self.assertEqual(self.vorlagen["Shootingvertrag"]["name"], "SHOOTINGVERTRAG & EINWILLIGUNG ZUR BILDNUTZUNG")

    def test_vorlage_aendern_erhoeht_version(self):
        v = self.neu("vertragsvorlagen", name="Test", art="Sponsoring", text="# Test\n{{Unterschrift: Verein}}")
        self.assertEqual(v["version"], 1)
        self.assertEqual(self.c.req("PUT", f"/api/vertragsvorlagen/{v['id']}", {"text": "# Test 2\n{{Unterschrift: Verein}}"})[1]["version"], 2)
        self.assertEqual(self.c.req("PUT", f"/api/vertragsvorlagen/{v['id']}", {"name": "Neuer Name"})[1]["version"], 2)
        self.assertEqual(self.c.req("POST", "/api/vertragsvorlagen", {"name": "x", "art": "Kaufvertrag", "text": "x"})[0], 400)

    def test_entwurf_ist_vorausgefuellt(self):
        d, k = self.entwurf()
        w = json.loads(d["werte"])["felder"]
        self.assertEqual((w["Kunde E-Mail"], w["Kunde Telefon"], w["Datum"], w["Ort"], w["Betrag"], w["Fotograf Name"]),
                         ("anna@beispiel.example", "0491 123", "03.04.2027", "Emden Hafen", "30,00", "Silas Grabowski"))
        self.assertNotIn("Kunde", w)   # das Feld kommt im Shootingvertrag nicht vor
        self.assertEqual((d["status"], d["vorlage_version"]), ("Entwurf", 1))
        self.assertIn("§1 Vertragsgegenstand", d["text"])
        # Felder und Text lassen sich im Entwurf ändern, Status und Prüfsumme nicht
        r = self.c.req("PUT", f"/api/vertragsdokumente/{d['id']}", {"werte": {"felder": {"Dauer": "2 Stunden"}, "haken": {"5": True, "x": True}},
                                                                     "status": "Unterschrieben", "pruefsumme": "x"})[1]
        self.assertEqual((r["status"], r["pruefsumme"], json.loads(r["werte"])), ("Entwurf", None, {"felder": {"Dauer": "2 Stunden"}, "haken": {"5": True}}))
        self.assertEqual(self.c.req("POST", "/api/vertragsdokumente", {"kunde_id": k["id"]})[0], 400)   # ohne Vorlage

    def test_unterschreiben_und_danach_unveraenderlich(self):
        d, k = self.entwurf()
        url = f"/api/vertragsdokumente/{d['id']}/abschluss"
        werte = {"felder": {**json.loads(d["werte"])["felder"], "Name, Vorname": "Muster, Anna"}, "haken": {"7": True}}
        with server.db() as conn:
            server.set_setting(conn, "fotograf_unterschrift", "")
        st, r, _ = self.c.req("POST", url, {"werte": werte, "unterschriften": {"Kundin / Model": {"name": "Anna Muster", "bild": BILD}}})
        self.assertEqual(st, 400)
        self.assertIn("eigene Unterschrift", r["error"])
        self.assertEqual(self.c.req("PUT", "/api/unterschrift", {"bild": "data:image/png;base64,AAAA"})[0], 400)
        self.assertEqual(self.c.req("PUT", "/api/unterschrift", {"bild": BILD})[0], 200)
        self.assertEqual(self.c.req("GET", "/api/unterschrift")[2].getheader("Content-Type"), "image/jpeg")
        self.assertIn("Es fehlt die Unterschrift: Kundin / Model", self.c.req("POST", url, {"werte": werte, "unterschriften": {}})[1]["error"])
        self.assertIn("Namen", self.c.req("POST", url, {"werte": werte, "unterschriften": {"Kundin / Model": {"bild": BILD}}})[1]["error"])
        st, r, _ = self.c.req("POST", url, {"werte": werte, "ort": "Emden",
                                            "unterschriften": {"Kundin / Model": {"name": "Anna Muster", "bild": BILD},
                                                               "Zeuge": {"name": "", "bild": ""}}})
        self.assertEqual(st, 200, r)
        self.assertEqual(r["status"], "Unterschrieben")
        self.assertRegex(r["pruefsumme"], r"^[0-9a-f]{64}$")
        sigs = json.loads(r["unterschriften"])
        self.assertEqual([(x["rolle"], x["name"], x["ort"]) for x in sigs], [("Fotograf", "Silas Grabowski", "Emden"), ("Kundin / Model", "Anna Muster", "Emden")])
        # PDF liegt unter Verträge beim Kunden
        v = self.c.req("GET", f"/api/vertraege/{r['vertrag_id']}")[1]
        self.assertEqual((v["kunde_id"], v["art"]), (k["id"], "Shootingvertrag"))
        self.assertIn(r["pruefsumme"], v["notizen"])
        st, pdf, resp = self.c.req("GET", f"/api/datei/vertraege/{r['vertrag_id']}")
        self.assertEqual(resp.getheader("Content-Type"), "application/pdf")
        with open(server.UPLOADS / v["datei"], "rb") as f:
            roh = f.read()
        self.assertTrue(roh.startswith(b"%PDF-1.4") and roh.rstrip().endswith(b"%%EOF"))
        self.assertIn(b"/DCTDecode", roh)
        # Prüfsumme nachrechnen, danach nichts mehr änderbar
        self.assertTrue(self.c.req("GET", f"/api/vertragsdokumente/{d['id']}/pruefen")[1]["ok"])
        self.assertEqual(self.c.req("PUT", f"/api/vertragsdokumente/{d['id']}", {"text": "anders"})[0], 400)
        self.assertEqual(self.c.req("DELETE", f"/api/vertragsdokumente/{d['id']}")[0], 400)
        self.assertEqual(self.c.req("POST", url, {"werte": werte, "unterschriften": {}})[0], 400)
        self.assertEqual(self.c.req("DELETE", f"/api/vertraege/{r['vertrag_id']}")[0], 400)
        self.assertEqual(self.c.req("POST", f"/api/datei/vertraege/{r['vertrag_id']}", {"name": "x.pdf", "data": "data:application/pdf;base64," +
                                                                                       base64.b64encode(b"%PDF-1.4 x").decode()})[0], 400)
        # Manipulation in der Datenbank fällt auf
        with server.db() as conn:
            conn.execute("UPDATE vertragsdokumente SET werte=? WHERE id=?", (json.dumps({"felder": {"Betrag": "1"}, "haken": {}}), d["id"]))
        self.assertFalse(self.c.req("GET", f"/api/vertragsdokumente/{d['id']}/pruefen")[1]["ok"])

    def test_entwurf_loeschen(self):
        d, _ = self.entwurf("Model-Release")
        self.assertEqual(self.c.req("DELETE", f"/api/vertragsdokumente/{d['id']}")[0], 200)

    def test_versand_mit_pdf(self):
        d, _ = self.entwurf("Einwilligungs- und Nutzungsvereinbarung")
        self.c.req("PUT", "/api/unterschrift", {"bild": BILD})
        self.assertEqual(self.c.req("POST", f"/api/vertragsdokumente/{d['id']}/senden", {"an": "a@b.example", "konto": 1})[0], 400)   # noch nicht unterschrieben
        st, r, _ = self.c.req("POST", f"/api/vertragsdokumente/{d['id']}/abschluss",
                              {"unterschriften": {"Verein": {"name": "Max Vorstand", "bild": BILD}}})
        self.assertEqual(st, 200, r)
        Server.neu()
        with mock.patch("imaplib.IMAP4_SSL", FakeIMAP), mock.patch("smtplib.SMTP_SSL", FakeSMTP), mock.patch("smtplib.SMTP", FakeSMTP):
            konto = self.neu("mailkonten", adresse="info@studio.example", smtp_host="smtp.studio.example", smtp_port=465)
            self.c.req("PUT", f"/api/mailkonten/{konto['id']}/passwort", {"passwort": "richtig"})
            self.assertEqual(self.c.req("POST", f"/api/vertragsdokumente/{d['id']}/senden", {"an": "kein-adresse", "konto": konto["id"]})[0], 400)
            st, r, _ = self.c.req("POST", f"/api/vertragsdokumente/{d['id']}/senden", {"an": "verein@beispiel.example", "konto": konto["id"],
                                                                                      "betreff": "Ihr Vertrag", "text": "Anbei der Vertrag."})
            self.assertEqual(st, 200, r)
        m = Server.gesendet[-1]
        anh = [a for a in m.iter_attachments()]
        self.assertEqual((m["To"], m["Subject"], anh[0].get_content_type()), ("verein@beispiel.example", "Ihr Vertrag", "application/pdf"))
        self.assertTrue(anh[0].get_content().startswith(b"%PDF"))
        self.assertEqual(len(Server.ordner["INBOX.Sent"]["msgs"]), 1)
        self.c.req("DELETE", f"/api/mailkonten/{konto['id']}")

    def test_einstellungen_fotograf(self):
        self.assertEqual(self.c.req("PUT", "/api/einstellungen", {"fotograf_telefon": "+49 170 0000000"})[1]["fotograf_telefon"], "+49 170 0000000")
        self.assertEqual(self.c.req("PUT", "/api/einstellungen", {"fotograf_name": "a\nb"})[0], 400)
        self.assertEqual(Client(self.port).req("GET", "/api/unterschrift")[0], 401)


if __name__ == "__main__":
    unittest.main()
