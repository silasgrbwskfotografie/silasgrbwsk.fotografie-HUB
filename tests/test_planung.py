"""Tests Shooting-Planung: Plan je Auftrag, Personen, nötige Verträge je Shooting-Art, Vorbereiten, Aufräumen beim Löschen.
Aufruf im Projektordner:  python -m unittest discover -s tests -v
"""
import json
import threading
import unittest

from test_phase1 import Client, server


class Planung(unittest.TestCase):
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

    def auftrag(self):
        k = self.neu("kunden", name="Firma Beispiel", typ="Verein")
        return self.neu("auftraege", kunde_id=k["id"], paket_id=self.paket, datum="2027-05-01", ort="Emden", begegnung="Sommerfest"), k

    def test_plan_wird_angelegt_und_gespeichert(self):
        a, _ = self.auftrag()
        st, r, _ = self.c.req("GET", f"/api/planung/{a['id']}")
        self.assertEqual(st, 200, r)
        self.assertEqual(r["plan"]["treffpunkt"], "Emden")
        self.assertTrue(r["plan"]["packliste"])   # aus der Vorlage gefüllt
        st, r, _ = self.c.req("PUT", f"/api/planung/{a['id']}", {"art": "Event", "ablauf": [{"zeit": "18:00", "text": "Empfang"}, {"zeit": "25:00", "text": "x"}, {"text": ""}],
                                                                 "motive": [{"text": "Gruppenbild", "erledigt": 1}]})
        self.assertEqual(st, 200, r)
        self.assertEqual(r["plan"]["ablauf"], [{"zeit": "18:00", "text": "Empfang"}, {"zeit": "", "text": "x"}])
        self.assertEqual(r["plan"]["motive"], [{"text": "Gruppenbild", "erledigt": True}])
        self.assertEqual(self.c.req("PUT", f"/api/planung/{a['id']}", {"art": "Hochzeit"})[0], 400)
        self.assertEqual(self.c.req("GET", "/api/planung/999999")[0], 404)

    def test_vertraege_je_art_und_person(self):
        a, k = self.auftrag()
        self.c.req("PUT", f"/api/planung/{a['id']}", {"art": "Event"})
        m = self.neu("shooting_personen", auftrag_id=a["id"], name="Mia Model", rolle="Model", email="mia@beispiel.example")
        self.neu("shooting_personen", auftrag_id=a["id"], name="Gast Eins", rolle="Gast")
        self.assertEqual(self.c.req("POST", "/api/shooting_personen", {"auftrag_id": a["id"], "name": "x", "rolle": "Chef"})[0], 400)
        r = self.c.req("GET", f"/api/planung/{a['id']}")[1]
        self.assertEqual([(x["art"], x["person_name"]) for x in r["vertraege"]],
                         [("Eventshooting", ""), ("Datenschutzinformation", ""), ("Model-Release", "Mia Model")])
        auswahl = [{"vorlage_id": x["vorlage_id"], "person_id": x["person_id"]} for x in r["vertraege"] if x["art"] != "Datenschutzinformation"]
        st, r, _ = self.c.req("POST", f"/api/planung/{a['id']}/vertraege", {"auswahl": auswahl})
        self.assertEqual(st, 200, r)
        fertig = {x["art"]: x for x in r["vertraege"]}
        self.assertTrue(fertig["Eventshooting"]["doc_id"] and fertig["Model-Release"]["doc_id"])
        self.assertIsNone(fertig["Datenschutzinformation"]["doc_id"])
        d = self.c.req("GET", f"/api/vertragsdokumente/{fertig['Model-Release']['doc_id']}")[1]
        self.assertTrue(d["titel"].endswith(": Mia Model"))
        self.assertEqual(json.loads(d["werte"])["felder"].get("Name, Vorname"), "Mia Model")
        ev = self.c.req("GET", f"/api/vertragsdokumente/{fertig['Eventshooting']['doc_id']}")[1]
        self.assertEqual(json.loads(ev["werte"])["felder"].get("Name der Veranstaltung"), "Sommerfest")
        # schon vorbereitet: kein zweites Mal
        self.assertEqual(self.c.req("POST", f"/api/planung/{a['id']}/vertraege", {"auswahl": auswahl})[0], 400)
        # Person löschen nimmt ihren Entwurf mit
        self.assertEqual(self.c.req("DELETE", f"/api/shooting_personen/{m['id']}")[0], 200)
        self.assertEqual(self.c.req("GET", f"/api/vertragsdokumente/{fertig['Model-Release']['doc_id']}")[0], 404)
        # Auftrag löschen räumt Plan, Personen und Entwürfe auf
        self.assertEqual(self.c.req("DELETE", f"/api/auftraege/{a['id']}")[0], 200)
        with server.db() as conn:
            self.assertIsNone(conn.execute("SELECT 1 FROM shootingplaene WHERE auftrag_id=?", (a["id"],)).fetchone())
            self.assertIsNone(conn.execute("SELECT 1 FROM shooting_personen WHERE auftrag_id=?", (a["id"],)).fetchone())
            self.assertIsNone(conn.execute("SELECT 1 FROM vertragsdokumente WHERE auftrag_id=?", (a["id"],)).fetchone())

    def test_packlisten(self):
        r = self.c.req("GET", "/api/packlisten")[1]
        self.assertIn("Event", r["listen"])
        r = self.c.req("PUT", "/api/packlisten", {"Event": ["Kamera", " ", "Blitz"]})[1]
        self.assertEqual(r["listen"]["Event"], ["Kamera", "Blitz"])
        a, _ = self.auftrag()
        self.assertTrue(self.c.req("GET", f"/api/planung/{a['id']}")[1]["plan"]["packliste"])

    def test_vorlagen_seed_neue_datei(self):
        with server.db() as conn:
            dateien = json.loads(server.get_setting(conn, "seed_vertragsvorlagen_dateien"))
            self.assertIn("10_Eventshooting.txt", dateien)
            self.assertTrue(conn.execute("SELECT 1 FROM vertragsvorlagen WHERE art='Eventshooting'").fetchone())


if __name__ == "__main__":
    unittest.main()
