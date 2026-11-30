"""Tests: Kundendaten füllen die Verträge, Auftrag ohne Paket (eigene Angabe), Pakete aus der Preisliste 2026.
Aufruf im Projektordner:  python -m unittest discover -s tests -v
"""
import json
import threading
import unittest

from test_phase1 import Client, server
from test_vertraege_digital import BILD


class KundenPakete(unittest.TestCase):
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

    def neu(self, table, **v):
        st, r, _ = self.c.req("POST", f"/api/{table}", v)
        self.assertEqual(st, 201, r)
        return r

    def test_preisliste_2026(self):
        p = {x["name"]: x for x in self.c.req("GET", "/api/pakete")[1]}
        self.assertEqual({k: (p[k]["grundpreis_cent"], p[k]["sportart"]) for k in ("Fußball Pro", "Handball Pro", "American Football Media Day")},
                         {"Fußball Pro": (5000, "Fußball"), "Handball Pro": (4500, "Handball"), "American Football Media Day": (12000, "American Football")})
        self.assertEqual(sum(1 for x in p.values() if x["sportart"]), 9)
        self.assertEqual((p["Basic"]["aktiv"], p["Spielershooting"]["aktiv"], p["Saisonspiel HSG Emden"]["aktiv"]), (0, 0, 1))   # nur ausgeblendet
        self.assertIn("DFB.net", p["Fußball Spielershooting"]["finom_text"])
        n = self.c.req("GET", "/api/aufgaben_vorlagen")[1]
        self.assertTrue(any(v["paket_id"] == p["Fußball Pro"]["id"] for v in n))
        # Sportart kommt aus dem Paket, wenn sie leer ist
        k = self.neu("kunden", name="FC Test", typ="Verein")
        a = self.neu("auftraege", kunde_id=k["id"], paket_id=p["Handball Pro"]["id"], datum="2027-02-01")
        self.assertEqual((a["sportart"], a["betrag_cent"]), ("Handball", 4500))

    def test_auftrag_ohne_paket(self):
        k = self.neu("kunden", name="Firma Event", typ="Firma")
        self.assertEqual(self.c.req("POST", "/api/auftraege", {"kunde_id": k["id"], "datum": "2027-03-01"})[0], 400)   # weder Paket noch Leistung
        a = self.neu("auftraege", kunde_id=k["id"], datum="2027-03-01", leistung="Firmenfeier, 3 Stunden Begleitung", betrag_cent=25000, km=40)
        self.assertEqual((a["paket_id"], a["betrag_manuell"], a["betrag_cent"], a["grundpreis_cent"]), (None, 1, 25000, 0))
        self.assertEqual(self.c.req("POST", "/api/auftraege/vorschau", {"paket_id": None, "km": 40})[1]["anfahrt_cent"], 900)
        aufg = [x for x in self.c.req("GET", "/api/aufgaben")[1] if x["auftrag_id"] == a["id"]]
        self.assertEqual(len(aufg), len(server.SEED_AUFGABEN))   # Standardliste ohne Paket
        z = next(x for x in self.c.req("GET", "/api/zahlungen")[1] if x["auftrag_id"] == a["id"])
        self.c.req("PUT", f"/api/zahlungen/{z['id']}", {"status": "Bezahlt", "zahldatum": "2027-03-05"})
        r = next(x for x in self.c.req("GET", "/api/abrechnen")[1] if x["auftrag_id"] == a["id"])
        self.assertIn("Firmenfeier, 3 Stunden Begleitung", r["text"])

    def test_kundendaten_fuellen_vertrag(self):
        k = self.neu("kunden", name="Anna Muster", typ="Einzelperson", strasse="Hafenstraße 1", plz="26721", ort="Emden", land="Deutschland",
                     email="anna@beispiel.example", telefon="0491 1", geburtsdatum="2000-05-04", website="instagram.com/anna")
        self.assertEqual(self.c.req("POST", "/api/kunden", {"name": "x", "email": "kaputt"})[0], 400)
        self.assertEqual(self.c.req("POST", "/api/kunden", {"name": "x", "geburtsdatum": "04.05.2000"})[0], 400)
        v = {x["art"]: x for x in self.c.req("GET", "/api/vertragsvorlagen")[1]}
        d = self.neu("vertragsdokumente", vorlage_id=v["Shootingvertrag"]["id"], kunde_id=k["id"])
        w = json.loads(d["werte"])["felder"]
        self.assertEqual((w["Name, Vorname"], w["Straße + Hausnummer"], w["PLZ"], w["Wohnort"], w["Land"], w["Geburtsdatum"], w["Kunde E-Mail"]),
                         ("Anna Muster", "Hafenstraße 1", "26721", "Emden", "Deutschland", "04.05.2000", "anna@beispiel.example"))


    def test_kunde_je_art(self):
        p = self.neu("kunden", typ="Einzelperson", vorname="Mia", nachname="Model", strasse="Am Delft", hausnummer="3", plz="26721", ort="Emden",
                     telefon="+49 170 1234567", email="mia@beispiel.example")
        self.assertEqual(p["name"], "Mia Model")
        self.assertRegex(p["kundennummer"], r"^K-\d{4}$")
        f = self.neu("kunden", name="Firma X", typ="Firma", ust_id="DE123456789", kundennummer="K-9000")
        self.assertEqual(self.neu("kunden", name="Firma Y", typ="Firma")["kundennummer"], "K-9001")   # nächste freie
        for falsch in ({"ust_id": "123"}, {"plz": "123"}, {"telefon": "abc"}, {"kundennummer": "K-9000"}):
            self.assertEqual(self.c.req("POST", "/api/kunden", {"name": "Z", "typ": "Firma", **falsch})[0], 400, falsch)
        self.assertEqual(self.c.req("PUT", f"/api/kunden/{f['id']}", {"plz": "1234 AB", "land": "Niederlande"})[0], 200)   # PLZ nur in DE fünfstellig
        v = {x["art"]: x for x in self.c.req("GET", "/api/vertragsvorlagen")[1]}
        d = self.neu("vertragsdokumente", vorlage_id=v["Model-Release"]["id"], kunde_id=p["id"])
        w = json.loads(d["werte"])["felder"]
        self.assertEqual((w["Name, Vorname"], w["Straße + Hausnummer"], w["Kunde Telefon"]), ("Model, Mia", "Am Delft 3", "+49 170 1234567"))


    def test_spaeter_ergaenzte_kundendaten(self):
        k = self.neu("kunden", name="Neuer Verein", typ="Verein")
        v = {x["art"]: x for x in self.c.req("GET", "/api/vertragsvorlagen")[1]}
        d = self.neu("vertragsdokumente", vorlage_id=v["Eventshooting"]["id"], kunde_id=k["id"])
        self.assertNotIn("Straße + Hausnummer", json.loads(d["werte"])["felder"])
        self.c.req("PUT", f"/api/kunden/{k['id']}", {"strasse": "Ringstraße", "hausnummer": "5", "plz": "26721", "ort": "Emden"})
        auto = self.c.req("GET", f"/api/vertragsdokumente/{d['id']}/auto")[1]
        self.assertEqual((auto["Straße + Hausnummer"], auto["PLZ Ort"], auto["Kunde"]), ("Ringstraße 5", "26721 Emden", "Neuer Verein"))
        self.assertEqual(Client(self.port).req("GET", f"/api/vertragsdokumente/{d['id']}/auto")[0], 401)


    def test_neue_fassung_uebernimmt_text_und_eingaben(self):
        k = self.neu("kunden", name="Fassung e.V.", typ="Verein")
        v = {x["art"]: x for x in self.c.req("GET", "/api/vertragsvorlagen")[1]}
        d = self.neu("vertragsdokumente", vorlage_id=v["Eventshooting"]["id"], kunde_id=k["id"], titel="Event (neue Fassung)",
                     text="# Angepasst\nHonorar: {{Honorar}} €\n{{Unterschrift: Auftraggeber}}", werte={"felder": {"Honorar": "250"}, "haken": {"1": True}})
        self.assertEqual((d["text"].splitlines()[0], json.loads(d["werte"])["felder"]["Honorar"], d["status"]), ("# Angepasst", "250", "Entwurf"))


    def test_eigene_konditionen(self):
        b = self.neu("vertrag_bausteine", name="Portfolio", text="Der Fotograf darf die Bilder als Portfolio nutzen.")
        self.assertEqual(self.c.req("POST", "/api/vertrag_bausteine", {"name": "leer"})[0], 400)
        k = self.neu("kunden", name="Kond e.V.", typ="Verein")
        v = {x["art"]: x for x in self.c.req("GET", "/api/vertragsvorlagen")[1]}
        d = self.neu("vertragsdokumente", vorlage_id=v["Einwilligungs- und Nutzungsvereinbarung"]["id"], kunde_id=k["id"])
        self.c.req("PUT", f"/api/vertragsdokumente/{d['id']}", {"konditionen": b["text"] + "\n- solange {{nichts}} [ ] widerrufen ist"})
        self.c.req("PUT", "/api/unterschrift", {"bild": BILD})
        st, r, _ = self.c.req("POST", f"/api/vertragsdokumente/{d['id']}/abschluss", {"unterschriften": {"Verein": {"name": "Max Vorstand", "bild": BILD}}})
        self.assertEqual(st, 200, r)
        self.assertIn("## Besondere Vereinbarungen\nDer Fotograf darf die Bilder als Portfolio nutzen.\n- solange ((nichts)) ( ) widerrufen ist", r["text"])
        self.assertEqual(r["konditionen"], "")
        self.assertLess(r["text"].index("Besondere Vereinbarungen"), r["text"].index("{{Unterschrift"))
        self.assertTrue(self.c.req("GET", f"/api/vertragsdokumente/{d['id']}/pruefen")[1]["ok"])   # Prüfsumme deckt die Konditionen ab

    def test_vorlage_rechnung_per_mail(self):
        v = next(x for x in self.c.req("GET", "/api/vorlagen")[1] if x["name"] == server.VORLAGE_RECHNUNG)
        for platzhalter in ("{rechnung}", "{galerie}", "{anlass}"):
            self.assertIn(platzhalter, v["text"])
        self.assertNotIn("Viele Grüße", v["text"])   # kommt aus der Signatur
        with server.db() as conn:   # nur einmal angelegt, auch nach einem Neustart
            server.seed(conn)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM vorlagen WHERE name=?", (server.VORLAGE_RECHNUNG,)).fetchone()[0], 1)

    def test_entwurf_als_pdf(self):
        k = self.neu("kunden", name="PDF e.V.", typ="Verein", strasse="Hafenweg", hausnummer="7")
        v = {x["art"]: x for x in self.c.req("GET", "/api/vertragsvorlagen")[1]}
        d = self.neu("vertragsdokumente", vorlage_id=v["Eventshooting"]["id"], kunde_id=k["id"])
        st, pdf, r = self.c.req("GET", f"/api/vertragsdokumente/{d['id']}/pdf")
        self.assertEqual((st, r.getheader("Content-Type")), (200, "application/pdf"))
        self.assertTrue(pdf.startswith("%PDF"))
        self.assertIn("attachment", r.getheader("Content-Disposition"))
        self.assertIn("inline", self.c.req("GET", f"/api/vertragsdokumente/{d['id']}/pdf?ansehen=1")[2].getheader("Content-Disposition"))
        self.assertEqual(Client(self.port).req("GET", f"/api/vertragsdokumente/{d['id']}/pdf")[0], 401)
        with server.db() as conn:   # unterschriebene Verträge haben ihr eigenes PDF
            conn.execute("UPDATE vertragsdokumente SET status='Unterschrieben' WHERE id=?", (d["id"],))
        self.assertEqual(self.c.req("GET", f"/api/vertragsdokumente/{d['id']}/pdf")[0], 400)
        with server.db() as conn:
            conn.execute("UPDATE vertragsdokumente SET status='Entwurf' WHERE id=?", (d["id"],))


if __name__ == "__main__":
    unittest.main()
