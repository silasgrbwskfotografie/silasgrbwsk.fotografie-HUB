"""
Studio-Tool silasgrbwsk.fotografie
Interne Arbeitsoberfläche: Aufträge, Zahlungen, Bildauslieferung, Verträge, später Postfach, Kalender und Aufgaben.
Aufbau wie beim Emden Tigers Hub: ein Python-Prozess, nur Standardbibliothek, SQLite unter /data.

Lokal:            python server.py          (http://127.0.0.1:3000)
Benutzer anlegen: python server.py adduser <name>
Passwort setzen:  python server.py passwd <name>
2FA zurücksetzen: python server.py 2fa-reset <name>   (Notfall: Handy weg und keine Wiederherstellungscodes mehr)

Konfiguration über Umgebungsvariablen (auf dem Server aus der .env):
  STUDIO_HOST            Adresse, an die der Server bindet (Standard 127.0.0.1, im Container 0.0.0.0)
  STUDIO_PORT            Port (Standard 3000)
  STUDIO_DATA            Datenordner (Standard: Ordner "data" neben dieser Datei)
  STUDIO_SECURE_COOKIES  1 = Login-Cookie nur über HTTPS (hinter Caddy immer 1)
  STUDIO_TRUST_PROXY     1 = Client-IP aus X-Forwarded-For übernehmen (nur hinter Caddy)
  DOMAIN                 öffentliche Adresse ohne https://, Links werden nur daraus gebaut
  STUDIO_ADMIN_USER      Benutzername des ersten Admins
  STUDIO_ADMIN_PASSWORD  Passwort des ersten Admins (nur genutzt, solange es keinen Benutzer gibt)
  STUDIO_RESET_PASSWORD  1 = Passwort von STUDIO_ADMIN_USER beim Start auf STUDIO_ADMIN_PASSWORD zurücksetzen
"""

import base64
import calendar
import contextlib
import csv
import io
import math
import ipaddress
import zipfile
import getpass
import hashlib
import hmac
import html as htmlmod
import json
import mimetypes
import os
import re
import secrets
import socket
import sqlite3
import sys
import threading
import time
import traceback
from collections import deque
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse
from zoneinfo import ZoneInfo

import postfach as pfm
import vertragsdoc as vd
import webpush
from postfach import PostfachError, imap_quote, pf_head, pf_name
from webpush import b64u, b64u_dec, ec_pub_point, push_endpoint_ok

VERSION = "0.29"
APP_NAME = "Studio-Tool"
ENV = os.environ.get
HOST = ENV("STUDIO_HOST", "127.0.0.1")
PORT = int(ENV("STUDIO_PORT", "3000"))
SECURE_COOKIES = ENV("STUDIO_SECURE_COOKIES") == "1"
TRUST_PROXY = ENV("STUDIO_TRUST_PROXY") == "1"
DOMAIN = (ENV("DOMAIN") or "").strip().strip("/")
SITE_URL = f"https://{DOMAIN}" if DOMAIN else f"http://127.0.0.1:{PORT}"
TZ = ZoneInfo("Europe/Berlin")
MAX_JSON = 2 * 1024 * 1024
SESSION_DAYS = 30
COOKIE = "studio_session"
CSRF_HEADER = "X-Studio"          # jede schreibende Anfrage braucht "X-Studio: 1" (fremde Seiten können ihn nicht setzen)

BASE = Path(__file__).resolve().parent
STATIC = BASE / "static"
VORLAGEN_DIR = BASE / "vorlagen"
DATA = Path(ENV("STUDIO_DATA") or (BASE / "data")).resolve()
UPLOADS = DATA / "uploads"
BACKUPS = DATA / "backups"
DB_PATH = DATA / "studio.db"

# ---------------------------------------------------------------------------
# Datenbank-Schema
# Jede Tabelle: Spaltenname -> SQL-Typ. "id" wird automatisch angelegt.
# Neue Spalten hier ergänzen, sie werden beim Start zur bestehenden Datenbank hinzugefügt.
# Geldbeträge immer als ganze Cent (Spalten *_cent), Datum als JJJJ-MM-TT, Zeitpunkte als ISO mit Zeitzone.
# ---------------------------------------------------------------------------
STATUS_AUFTRAG = ("Angefragt", "Bestätigt", "Fotografiert", "Geliefert", "Abgeschlossen", "Abgesagt")
STATUS_ZAHLUNG = ("Offen", "Bezahlt", "Erlassen")
ZAHLARTEN = ("Bar", "Überweisung", "PayPal")
KUNDEN_TYPEN = ("Verein", "Sparte", "Firma", "Einzelperson")
LINK_TYPEN = ("Picdrop", "pCloud", "Sonstiges")
VERTRAG_ARTEN = ("Saisonvertrag", "Einwilligungs- und Nutzungsvereinbarung", "Sponsoring", "Model-Release", "TFP-Vertrag",
                 "Property-Release", "Datenschutzinformation", "Shootingvertrag", "Firmenshooting", "Einwilligung Mitarbeitende",
                 "Eventshooting")

TABLES = {
    # ---- Kern: der Auftrag ist der Mittelpunkt ----
    "kunden": {
        "name": "TEXT NOT NULL",
        "typ": "TEXT DEFAULT 'Verein'",                  # KUNDEN_TYPEN
        "parent_id": "INTEGER REFERENCES kunden(id)",    # Sparte gehört zu Verein
        # Anschrift und Kontakt des Kunden selbst (wie in Finom), füllt die Felder der digitalen Verträge
        "vorname": "TEXT",                               # nur natürliche Person, name = "Vorname Nachname"
        "nachname": "TEXT",
        "kundennummer": "TEXT",                          # wird beim Anlegen vergeben, wenn leer (K-0001 ...)
        "ust_id": "TEXT",                                # Unternehmen und Vereine
        "steuernummer": "TEXT",                          # Steuernummer, bei Personen Steuerkennzeichen
        "vereinsregister": "TEXT",                       # Vereine: Registernummer und Amtsgericht
        "ansprechpartner": "TEXT",
        "strasse": "TEXT",
        "hausnummer": "TEXT",
        "plz": "TEXT",
        "ort": "TEXT",
        "land": "TEXT",
        "email": "TEXT",
        "telefon": "TEXT",
        "website": "TEXT",
        "geburtsdatum": "TEXT",                          # nur bei Einzelpersonen (Model-Release, Shootingvertrag)
        "vertreten_durch": "TEXT",                       # Vorstand oder Geschäftsführung bei Vereinen und Firmen
        "notizen": "TEXT",
        "archiviert": "INTEGER DEFAULT 0",
        "erstellt_am": "TEXT",
        "geaendert_am": "TEXT",
    },
    "kontakte": {                                        # Ansprechperson oder Zahler
        "kunde_id": "INTEGER REFERENCES kunden(id)",
        "name": "TEXT",
        "rolle": "TEXT",
        "telefon": "TEXT",
        "email": "TEXT",
        "instagram": "TEXT",
        "notizen": "TEXT",
        "anonymisiert": "INTEGER DEFAULT 0",             # Löschwunsch: Daten leeren, Umsätze bleiben
        "erstellt_am": "TEXT",
        "geaendert_am": "TEXT",
    },
    "pakete": {                                          # Preisvorlage
        "name": "TEXT NOT NULL",
        "sportart": "TEXT",                              # füllt die Sportart im Auftrag, wenn sie leer ist
        "grundpreis_cent": "INTEGER NOT NULL DEFAULT 0",
        "inkl_spieler": "INTEGER DEFAULT 0",             # 0 = keine Spielerstaffel
        "zusatzspieler_cent": "INTEGER DEFAULT 0",
        "finom_text": "TEXT",                            # Leistungstext für die Rechnung in Finom
        "aktiv": "INTEGER DEFAULT 1",
        "sort": "INTEGER DEFAULT 0",
    },
    "auftraege": {                                       # ein Spiel oder Shooting
        "kunde_id": "INTEGER REFERENCES kunden(id)",
        "paket_id": "INTEGER REFERENCES pakete(id)",
        "serie": "TEXT",                                 # gemeinsame Kennung bei Serien-Anlage
        "datum": "TEXT",
        "uhrzeit": "TEXT",
        "ort": "TEXT",
        "sportart": "TEXT",
        "begegnung": "TEXT",
        "status": "TEXT DEFAULT 'Angefragt'",            # STATUS_AUFTRAG
        "km": "INTEGER DEFAULT 0",                       # einfache Strecke ab Emden
        "spieler": "INTEGER DEFAULT 0",
        # beim Anlegen festgeschrieben, spätere Paketpreise ändern alte Aufträge nicht
        "grundpreis_cent": "INTEGER DEFAULT 0",
        "inkl_spieler": "INTEGER DEFAULT 0",
        "zusatz_je_spieler_cent": "INTEGER DEFAULT 0",
        "anfahrt_frei_km": "INTEGER DEFAULT 0",
        "anfahrt_cent_je_km": "INTEGER DEFAULT 0",
        "zusatzspieler_cent": "INTEGER DEFAULT 0",       # Summe für alle Zusatzspieler
        "anfahrt_cent": "INTEGER DEFAULT 0",             # Summe Anfahrt
        "betrag_cent": "INTEGER DEFAULT 0",
        "betrag_manuell": "INTEGER DEFAULT 0",           # 1 = Betrag von Hand überschrieben
        "lieferfrist": "TEXT",
        "leistung": "TEXT",                              # eigene Angabe, wenn kein Paket gewählt ist (auch Text für Finom)
        "notizen": "TEXT",
        "archiviert": "INTEGER DEFAULT 0",
        "erstellt_am": "TEXT",
        "geaendert_am": "TEXT",
    },
    "zahlungen": {                                       # je Auftrag genau eine "Zahlung", dazu höchstens eine "Anzahlung"
        "auftrag_id": "INTEGER REFERENCES auftraege(id)",
        "art": "TEXT DEFAULT 'Zahlung'",                 # Zahlung / Anzahlung
        "zahler_id": "INTEGER REFERENCES kontakte(id)",
        "betrag_cent": "INTEGER DEFAULT 0",
        "status": "TEXT DEFAULT 'Offen'",                # STATUS_ZAHLUNG
        "zahlart": "TEXT",                               # ZAHLARTEN
        "zahldatum": "TEXT",
        "finom_abgerechnet": "INTEGER DEFAULT 0",
        "finom_rechnungsnr": "TEXT",
        "notizen": "TEXT",
        "erstellt_am": "TEXT",
        "geaendert_am": "TEXT",
    },
    "lieferlinks": {                                     # Galerie-Link zum Auftrag (Bilder selbst liegen bei Picdrop/pCloud)
        "auftrag_id": "INTEGER REFERENCES auftraege(id)",
        "typ": "TEXT DEFAULT 'Picdrop'",                 # LINK_TYPEN
        "url": "TEXT",
        "empfaenger": "TEXT",
        "erstellt_am": "TEXT",
        "laeuft_ab_am": "TEXT",
        "hinweis": "TEXT",
    },
    "vertraege": {
        "kunde_id": "INTEGER REFERENCES kunden(id)",
        "art": "TEXT",                                   # VERTRAG_ARTEN
        "beginn": "TEXT",
        "mindestlaufzeit_monate": "INTEGER",
        "kuendigungsfrist_wert": "INTEGER",
        "kuendigungsfrist_einheit": "TEXT DEFAULT 'Monate'",   # Tage / Wochen / Monate
        "verlaengerung_monate": "INTEGER",               # leer oder 0: endet; sonst verlängert sich um so viele Monate
        "ende": "TEXT",
        "datei": "TEXT",                                 # zufälliger Dateiname unter uploads/
        "datei_name": "TEXT",                            # ursprünglicher Name für den Download
        "notizen": "TEXT",
        "archiviert": "INTEGER DEFAULT 0",
        "erstellt_am": "TEXT",
        "geaendert_am": "TEXT",
    },
    "dokumente": {                                       # freie Ablage je Kunde (z. B. Akkreditierungen)
        "kunde_id": "INTEGER REFERENCES kunden(id)",
        "titel": "TEXT",
        "datei": "TEXT",
        "datei_name": "TEXT",
        "groesse": "INTEGER",
        "notizen": "TEXT",
        "hochgeladen_am": "TEXT",
    },
    "mail_verteiler": {                                  # gespeicherte Empfängerlisten (wie mail_lists im Hub 5.13), eine Adresse je Zeile
        "name": "TEXT NOT NULL",
        "adressen": "TEXT",
        "sort": "INTEGER DEFAULT 0",
    },
    "notizen": {                                         # freie Notizen als Kacheln (wie im Hub)
        "titel": "TEXT NOT NULL",
        "text": "TEXT",
        "angeheftet": "INTEGER DEFAULT 0",
        "erstellt_am": "TEXT",
        "geaendert_am": "TEXT",
    },
    "vorlagen": {                                        # Nachrichtenvorlagen mit Platzhaltern {name} {spiel} {datum} {link} {ablauf}
        "name": "TEXT NOT NULL",
        "text": "TEXT",
        "sort": "INTEGER DEFAULT 0",
    },
    # ---- Erweiterung: Postfach, Kalender, Aufgaben, Push ----
    "mailkonten": {                                      # wie user_mail im Hub, Passwort liegt in secrets ("mailkonto:<id>")
        "name": "TEXT",
        "adresse": "TEXT",
        "smtp_host": "TEXT",
        "smtp_port": "INTEGER DEFAULT 465",
        "imap_host": "TEXT",
        "imap_port": "INTEGER DEFAULT 993",
        "benutzer": "TEXT",                              # leer: die Adresse
        "absender_name": "TEXT",                         # Name im Absender, zum Beispiel silasgrbwsk.fotografie
        "smtp_security": "TEXT DEFAULT ''",              # leer: aus dem Port (465 SSL, 587 STARTTLS)
        "signatur": "TEXT",
        "design_signatur": "INTEGER DEFAULT 1",          # 1 = Signatur im Design (static/signatur), sonst der Text aus "signatur"
        "aktiv": "INTEGER DEFAULT 1",
        "sort": "INTEGER DEFAULT 0",
    },
    # ---- Digitale Verträge: Vorlagen und je Kunde vorbereitete, auf dem Tablet unterschriebene Verträge ----
    "vertragsvorlagen": {
        "name": "TEXT NOT NULL",
        "art": "TEXT",                                   # VERTRAG_ARTEN
        "text": "TEXT",                                  # Schreibweise siehe vorlagen/LIESMICH.md
        "version": "INTEGER DEFAULT 1",
        "aktiv": "INTEGER DEFAULT 1",
        "sort": "INTEGER DEFAULT 0",
        "erstellt_am": "TEXT",
        "geaendert_am": "TEXT",
    },
    "vertrag_bausteine": {                               # wiederverwendbare Texte für eigene Konditionen (z. B. Portfolio-Nutzung)
        "name": "TEXT NOT NULL",
        "text": "TEXT",
        "sort": "INTEGER DEFAULT 0",
    },
    "vertragsdokumente": {
        "vorlage_id": "INTEGER REFERENCES vertragsvorlagen(id)",
        "konditionen": "TEXT",                           # eigene Konditionen; beim Unterschreiben in den Text übernommen (Prüfsumme)
        "vorlage_version": "INTEGER",
        "titel": "TEXT",
        "kunde_id": "INTEGER REFERENCES kunden(id)",
        "kontakt_id": "INTEGER REFERENCES kontakte(id)",
        "auftrag_id": "INTEGER REFERENCES auftraege(id)",
        "text": "TEXT",                                  # Kopie der Vorlage, je Vertrag anpassbar, bis er unterschrieben ist
        "werte": "TEXT",                                 # JSON {"felder": {...}, "haken": {...}}
        "status": "TEXT DEFAULT 'Entwurf'",              # Entwurf, Unterschrieben
        "unterschriften": "TEXT",                        # JSON [{rolle, name, ort, zeit, datei, sha256}]
        "pruefsumme": "TEXT",                            # SHA-256 über Text, Eingaben und Unterschriftsbilder
        "abgeschlossen_am": "TEXT",
        "abschluss_ip": "TEXT",
        "abschluss_geraet": "TEXT",
        "vertrag_id": "INTEGER REFERENCES vertraege(id)",   # der Eintrag unter Verträge mit dem PDF
        "person_id": "INTEGER REFERENCES shooting_personen(id)",   # Vertrag für eine Person aus der Shooting-Planung
        "erstellt_am": "TEXT",
        "geaendert_am": "TEXT",
    },
    # ---- Shooting-Planung je Auftrag ----
    "shootingplaene": {
        "auftrag_id": "INTEGER REFERENCES auftraege(id)",   # genau ein Plan je Auftrag (ux_shootingplan)
        "art": "TEXT",                                   # SHOOTING_ARTEN
        "treffpunkt": "TEXT",
        "ablauf": "TEXT",                                # JSON [{zeit, text}]
        "motive": "TEXT",                                # JSON [{text, erledigt}]
        "packliste": "TEXT",                             # JSON [{text, erledigt}]
        "notizen": "TEXT",
        "geaendert_am": "TEXT",
    },
    "shooting_personen": {
        "auftrag_id": "INTEGER REFERENCES auftraege(id)",
        "name": "TEXT NOT NULL",
        "rolle": "TEXT",                                 # PERSONEN_ROLLEN
        "funktion": "TEXT",                              # zum Beispiel Abteilung bei Mitarbeitenden
        "email": "TEXT",
        "telefon": "TEXT",
        "minderjaehrig": "INTEGER DEFAULT 0",
        "notizen": "TEXT",
        "erstellt_am": "TEXT",
        "geaendert_am": "TEXT",
    },
    "mail_eingang": {                                    # Stand des Hintergrund-Abrufs, wie pf_inbox im Hub
        "konto_id": "INTEGER REFERENCES mailkonten(id)",
        "uidvalidity": "INTEGER",
        "uid": "INTEGER",
        "message_id": "TEXT",
        "betreff": "TEXT",
        "absender": "TEXT",
        "status": "TEXT DEFAULT 'neu'",                  # neu / erledigt
        "aktion": "TEXT",                                # beantwortet, gelöscht, erledigt, ...
        "erkannt_am": "TEXT",
        "erledigt_am": "TEXT",
    },
    "mail_verweise": {                                   # nur der Verweis, nie die Mail selbst
        "konto_id": "INTEGER REFERENCES mailkonten(id)",
        "ordner": "TEXT",
        "message_id": "TEXT",
        "betreff": "TEXT",
        "absender": "TEXT",
        "kunde_id": "INTEGER REFERENCES kunden(id)",
        "auftrag_id": "INTEGER REFERENCES auftraege(id)",
        "erstellt_am": "TEXT",
    },
    "termine": {
        "titel": "TEXT",
        "beginn": "TEXT",
        "ende": "TEXT",
        "ganztaegig": "INTEGER DEFAULT 0",
        "ort": "TEXT",
        "art": "TEXT",                                   # Besprechung, Vorbereitung, privat geblockt ...
        "wiederholung": "TEXT",                          # leer, täglich, wöchentlich, monatlich, jährlich
        "wiederholung_bis": "TEXT",
        "erinnerung_min": "INTEGER",                     # Push so viele Minuten vor Beginn, leer: keine
        "kunde_id": "INTEGER REFERENCES kunden(id)",
        "auftrag_id": "INTEGER REFERENCES auftraege(id)",
        "notizen": "TEXT",
        "erstellt_am": "TEXT",
        "geaendert_am": "TEXT",
    },
    "aufgaben": {
        "titel": "TEXT",
        "faellig": "TEXT",
        "prioritaet": "TEXT DEFAULT 'Mittel'",           # Hoch / Mittel / Niedrig
        "status": "TEXT DEFAULT 'Offen'",                # Offen / In Arbeit / Erledigt
        "wiederholung": "TEXT",
        "kunde_id": "INTEGER REFERENCES kunden(id)",
        "auftrag_id": "INTEGER REFERENCES auftraege(id)",
        "mail_verweis_id": "INTEGER REFERENCES mail_verweise(id)",
        "notizen": "TEXT",
        "sort": "INTEGER DEFAULT 0",
        "erledigt_am": "TEXT",
        "erstellt_am": "TEXT",
        "geaendert_am": "TEXT",
    },
    "aufgaben_vorlagen": {                               # Aufgaben, die beim Anlegen eines Auftrags entstehen
        "paket_id": "INTEGER REFERENCES pakete(id)",
        "titel": "TEXT NOT NULL",
        "tage_offset": "INTEGER DEFAULT 0",              # fällig: Datum des Auftrags plus so viele Tage (auch negativ)
        "prioritaet": "TEXT DEFAULT 'Mittel'",
        "sort": "INTEGER DEFAULT 0",
    },
    # ---- Phase 10: Ausgaben und Steuer-Vorbereitung (keine amtliche Buchhaltung) ----
    "ausgaben": {
        "datum": "TEXT",
        "betrag_cent": "INTEGER",                        # Bruttobetrag; leer: Beleg unvollständig
        "steuersatz": "INTEGER",                         # Prozent, zum Beispiel 19, 7 oder 0
        "steuer_cent": "INTEGER",
        "kategorie_id": "INTEGER REFERENCES ausgaben_kategorien(id)",
        "lieferant": "TEXT",
        "zahlart": "TEXT",
        "anlagegut": "INTEGER DEFAULT 0",                # 1 = Kamera, Objektiv ...: Abschreibung legt die Steuerberatung fest
        "auftrag_id": "INTEGER REFERENCES auftraege(id)",
        "datei": "TEXT",
        "datei_name": "TEXT",
        "notiz": "TEXT",
        "erstellt_am": "TEXT",
        "geaendert_am": "TEXT",
    },
    "ausgaben_kategorien": {
        "name": "TEXT NOT NULL",
        "sort": "INTEGER DEFAULT 0",
        "aktiv": "INTEGER DEFAULT 1",
    },
    # ---- Phase 11: Fahrtenbuch ----
    "fahrzeuge": {
        "name": "TEXT NOT NULL",
        "kennzeichen": "TEXT",
        "km_start": "INTEGER",                           # Kilometerstand bei Beginn des Fahrtenbuchs
        "aktiv": "INTEGER DEFAULT 1",
    },
    "fahrten": {
        "fahrzeug_id": "INTEGER REFERENCES fahrzeuge(id)",
        "datum": "TEXT",
        "beginn": "TEXT",                                # HH:MM
        "ende": "TEXT",
        "km_start": "INTEGER",                           # Tachostand, maßgeblich
        "km_ende": "INTEGER",
        "start_ort": "TEXT",
        "ziel_ort": "TEXT",
        "zweck": "TEXT",
        "partner": "TEXT",                               # Geschäftspartner
        "art": "TEXT DEFAULT 'betrieblich'",             # FAHRT_ARTEN
        "umweg_grund": "TEXT",
        "kunde_id": "INTEGER REFERENCES kunden(id)",
        "auftrag_id": "INTEGER REFERENCES auftraege(id)",
        "quelle": "TEXT DEFAULT 'Hand'",                 # Hand, GPS, Driversnote
        "strecke_m": "INTEGER",                          # GPS-Strecke oder Strecke aus dem Import, nur zur Kontrolle
        "luecken": "INTEGER DEFAULT 0",                  # Lücken in der GPS-Aufzeichnung
        "import_datei": "TEXT",                          # Originaldatei des Imports unter uploads/
        "notiz": "TEXT",
        "erfasst_am": "TEXT",                            # Zeitpunkt der Erfassung, nie änderbar
        "geaendert_am": "TEXT",
    },
    "push_abos": {                                       # angemeldetes Gerät
        "endpoint": "TEXT",                              # eindeutig über ux_push_endpoint
        "p256dh": "TEXT",
        "auth": "TEXT",
        "geraet": "TEXT",
        "angelegt_am": "TEXT",
        "zuletzt_ok": "TEXT",
    },
}

INDEXES = (
    "CREATE INDEX IF NOT EXISTS ix_auftraege_datum ON auftraege(datum)",
    "CREATE INDEX IF NOT EXISTS ix_auftraege_kunde ON auftraege(kunde_id)",
    "CREATE INDEX IF NOT EXISTS ix_zahlungen_auftrag ON zahlungen(auftrag_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_zahlungen_art ON zahlungen(auftrag_id, art)",
    "CREATE INDEX IF NOT EXISTS ix_lieferlinks_auftrag ON lieferlinks(auftrag_id)",
    "CREATE INDEX IF NOT EXISTS ix_kontakte_kunde ON kontakte(kunde_id)",
    "CREATE INDEX IF NOT EXISTS ix_vertraege_kunde ON vertraege(kunde_id)",
    "CREATE INDEX IF NOT EXISTS ix_mail_eingang_konto ON mail_eingang(konto_id, uid)",
    "CREATE INDEX IF NOT EXISTS ix_mail_verweise_mid ON mail_verweise(message_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_shootingplan ON shootingplaene(auftrag_id)",
    "CREATE INDEX IF NOT EXISTS ix_shooting_personen ON shooting_personen(auftrag_id)",
    "CREATE INDEX IF NOT EXISTS ix_termine_beginn ON termine(beginn)",
    "CREATE INDEX IF NOT EXISTS ix_ausgaben_datum ON ausgaben(datum)",
    "CREATE INDEX IF NOT EXISTS ix_fahrten_fz ON fahrten(fahrzeug_id, datum, beginn)",
    "CREATE INDEX IF NOT EXISTS ix_aufgaben_faellig ON aufgaben(faellig)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_push_endpoint ON push_abos(endpoint)",
)

# Startwerte der Einstellungen (Seed). Geldwerte in Cent. Leer heißt: noch nicht festgelegt.
DEFAULT_SETTINGS = {
    "anfahrt_frei_km": "10",          # die ersten 10 km ab Emden frei
    "anfahrt_cent_je_km": "30",       # danach 0,30 € je km
    "lieferfrist_tage": "5",          # Galerie spätestens 5 Tage nach dem Spiel
    "picdrop_tage": "30",             # Picdrop-Link läuft nach 30 Tagen ab
    "umsatzgrenze_cent": "",          # OFFEN: Kleinunternehmergrenze, Wert von Silas (mit Steuerberatung abgleichen)
    "twofa_pflicht": "1",             # Zwei-Faktor-Anmeldung ist Pflicht (Entscheidung von Silas)
    # Angaben des Fotografen für die digitalen Verträge (Silas trägt sie in den Einstellungen ein)
    "fotograf_name": "", "fotograf_firma": "", "fotograf_strasse": "", "fotograf_plz_ort": "",
    "fotograf_email": "", "fotograf_telefon": "", "fotograf_weblink": "",
    "fotograf_instagram": "silasgrbwsk.fotografie", "signatur_gruss": "Viele Grüße", "signatur_rolle": "Fotograf",
}
TEXT_SETTINGS = ("fotograf_name", "fotograf_firma", "fotograf_strasse", "fotograf_plz_ort", "fotograf_email", "fotograf_telefon", "fotograf_weblink",
                 "fotograf_instagram", "signatur_gruss", "signatur_rolle")

# Startpakete (Seed), Preise in Cent. Finom-Leistungstext bleibt leer, bis Silas ihn einträgt.
VORLAGE_RECHNUNG = "Rechnung per Mail"   # Nachrichtenvorlage für den Dialog "Rechnung senden"
SEED_PAKETE = (   # Stand der Planung; Basic, Pro und Spielershooting blendet die Preisliste 2026 danach aus
    {"name": "Basic", "grundpreis_cent": 3000, "inkl_spieler": 0, "zusatzspieler_cent": 0, "sort": 1},
    {"name": "Pro", "grundpreis_cent": 4500, "inkl_spieler": 0, "zusatzspieler_cent": 0, "sort": 2},
    {"name": "Spielershooting", "grundpreis_cent": 6000, "inkl_spieler": 25, "zusatzspieler_cent": 90, "sort": 3},
    {"name": "Saisonspiel HSG Emden", "grundpreis_cent": 3500, "inkl_spieler": 0, "zusatzspieler_cent": 0, "sort": 99},
)
# Pakete aus der Preisliste (silasgrbwskfotografie.de, Seite Preise, Stand November 2026). Werden einmal übernommen,
# danach gelten die Angaben in den Einstellungen. Die alten Pakete Basic, Pro und Spielershooting werden dabei nur ausgeblendet.
_NUTZUNG = "Nutzungsrecht: Social Media, Vereinswebsite & Spieler"
_GALERIE = "Lieferung als Online-Galerie innerhalb von 5 Tagen"
PREISLISTE_2026 = (
    ("Fußball", "Basic", 3000, ["Halbzeit oder festgelegter Zeitraum (ca. 45 Min. vor Ort)", "Auswahl an Bildern, bearbeitet", _GALERIE, _NUTZUNG]),
    ("Fußball", "Pro", 5000, ["Komplettes Spiel (ca. 90 bis 120 Min. vor Ort)", "Auswahl an Bildern, bearbeitet", _GALERIE, _NUTZUNG]),
    ("Fußball", "Spielershooting", 7000, ["Shooting an 1 Location", "Pro Spieler ein Bild in 2 Varianten (Greenscreen und weißer Hintergrund)",
                                          "Teambild", "Nutzungsrecht: Social Media, Vereinswebsite, Spieler & DFB.net Spielerplus"]),
    ("Handball", "Basic", 3000, ["Eine Halbzeit (ca. 45 Min. in der Halle)", "Auswahl an Bildern, bearbeitet", _GALERIE, _NUTZUNG]),
    ("Handball", "Pro", 4500, ["Komplettes Spiel inkl. Warm-up (ca. 90 Min. in der Halle)", "Sprungwürfe, Paraden & Jubel, fürs Hallenlicht optimiert",
                               _GALERIE, _NUTZUNG]),
    ("Handball", "Spielershooting", 7000, ["Shooting in eurer Halle", "Pro Spieler ein Porträt in 2 Varianten", "Teambild", _NUTZUNG]),
    ("American Football", "Quarter", 4000, ["Zwei Quarter oder ca. 60 Min. vor Ort", "Auswahl an Bildern, bearbeitet", _GALERIE, _NUTZUNG]),
    ("American Football", "Gameday", 9000, ["Komplettes Spiel vom Warm-up bis zur Ehrenrunde (ca. 3 Std.)", "Big Plays, Sideline-Momente & Jubel",
                                            _GALERIE, _NUTZUNG]),
    ("American Football", "Media Day", 12000, ["Porträts in Uniform für den ganzen Roster", "Pro Spieler ein Bild in 2 Varianten",
                                               "Teambild & Unit-Fotos (Offense, Defense, Special Teams)", _NUTZUNG]),
)

# Standard-Aufgaben je Paket (Liste aus der Planung), mit Tagen relativ zum Auftrag
SEED_AUFGABEN = (("Akkus laden", -1), ("Bilder sichern", 0), ("Auswahl bearbeiten", 1), ("Galerie hochladen", 3),
                 ("Link verschicken", 3), ("Zahlung prüfen", 7))
# Kategorien als Vorlage (Liste aus der Planung), in den Einstellungen änderbar. Welche gelten, klärt Silas mit der Steuerberatung.
SEED_KATEGORIEN = ("Ausrüstung", "Software und Abos", "Fahrtkosten", "Telefon und Internet", "Fortbildung", "Bürobedarf", "Sonstiges")
FAHRT_ARTEN = ("betrieblich", "privat", "Wohnung und Arbeitsstätte", "storniert")
FAHRT_QUELLEN = ("Hand", "GPS", "Driversnote")
WIEDERHOLUNGEN = ("", "täglich", "wöchentlich", "monatlich", "jährlich")
PRIORITAETEN = ("Hoch", "Mittel", "Niedrig")
STATUS_AUFGABE = ("Offen", "In Arbeit", "Erledigt")

DB_LOCK = threading.RLock()


def now_iso():
    return datetime.now(TZ).isoformat(timespec="seconds")


@contextlib.contextmanager
def db():
    """Verbindung öffnen, am Ende committen (bzw. bei Fehler zurückrollen) und schließen."""
    with DB_LOCK:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 15000")
        try:
            with conn:
                yield conn
        finally:
            conn.close()


def init_db():
    DATA.mkdir(parents=True, exist_ok=True)
    UPLOADS.mkdir(exist_ok=True)
    BACKUPS.mkdir(exist_ok=True)
    with db() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        # Interne Tabellen: bewusst NICHT in TABLES, damit sie nie über eine allgemeine API erreichbar sind
        conn.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE COLLATE NOCASE, "
                     "pw_hash TEXT, display_name TEXT, active INTEGER DEFAULT 1, fail_count INTEGER DEFAULT 0, fail_first REAL, "
                     "locked_until REAL, created_at TEXT, last_login TEXT)")
        conn.execute("CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, user_id INTEGER REFERENCES users(id), "
                     "expires REAL, created_at TEXT, ip TEXT, user_agent TEXT)")
        sp = {r["name"] for r in conn.execute("PRAGMA table_info(sessions)")}
        if "nur_vertrag" not in sp:
            conn.execute("ALTER TABLE sessions ADD COLUMN nur_vertrag INTEGER")   # Tablet-Modus: Sitzung nur für diesen Vertrag
        if "last_seen" not in sp:
            conn.execute("ALTER TABLE sessions ADD COLUMN last_seen REAL")        # letzte Nutzung, höchstens jede Minute geschrieben
        # bekannte Geräte je Konto: eine Anmeldung von einem unbekannten Gerät löst eine Sicherheitswarnung aus
        conn.execute("CREATE TABLE IF NOT EXISTS bekannte_geraete (user_id INTEGER REFERENCES users(id), geraet TEXT, erstmals TEXT, "
                     "PRIMARY KEY (user_id, geraet))")
        if not conn.execute("SELECT 1 FROM bekannte_geraete LIMIT 1").fetchone():   # erster Start: aus den offenen Sitzungen füllen
            for s_ in conn.execute("SELECT user_id, user_agent, created_at FROM sessions").fetchall():
                conn.execute("INSERT OR IGNORE INTO bekannte_geraete (user_id, geraet, erstmals) VALUES (?, ?, ?)",
                             (s_["user_id"], device_label(s_["user_agent"]), s_["created_at"]))
        conn.execute("CREATE TABLE IF NOT EXISTS user_2fa (user_id INTEGER PRIMARY KEY REFERENCES users(id), secret TEXT, "
                     "enabled INTEGER DEFAULT 0, pending_secret TEXT, pending_expires REAL, last_step INTEGER DEFAULT 0, "
                     "recovery TEXT, enabled_at TEXT)")
        conn.execute("CREATE TABLE IF NOT EXISTS secrets (key TEXT PRIMARY KEY, value TEXT)")
        conn.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
        # Fahrtenbuch: GPS-Punkte und Änderungsverlauf je Fahrt (nur über eigene Schnittstellen erreichbar)
        conn.execute("CREATE TABLE IF NOT EXISTS fahrt_punkte (id INTEGER PRIMARY KEY AUTOINCREMENT, fahrt_id INTEGER REFERENCES fahrten(id), "
                     "zeit TEXT, lat REAL, lon REAL, genauigkeit REAL)")
        conn.execute("CREATE TABLE IF NOT EXISTS fahrt_aenderungen (id INTEGER PRIMARY KEY AUTOINCREMENT, fahrt_id INTEGER, zeitpunkt TEXT, "
                     "feld TEXT, alt TEXT, neu TEXT, grund TEXT)")
        conn.execute("CREATE TABLE IF NOT EXISTS monats_sperren (monat TEXT PRIMARY KEY, gesperrt_am TEXT)")   # JJJJ-MM
        conn.execute("CREATE TABLE IF NOT EXISTS erinnerungen (schluessel TEXT PRIMARY KEY, zeit TEXT)")   # schon gesendete Push-Erinnerungen
        conn.execute("CREATE TABLE IF NOT EXISTS audit_log (id INTEGER PRIMARY KEY AUTOINCREMENT, time TEXT, user_id INTEGER, "
                     "user_name TEXT, action TEXT, table_name TEXT, record_id INTEGER, label TEXT, details TEXT)")
        for table, cols in TABLES.items():
            conn.execute(f"CREATE TABLE IF NOT EXISTS {table} (id INTEGER PRIMARY KEY AUTOINCREMENT)")
            have = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
            for col, typ in cols.items():
                if col not in have:
                    # NOT NULL ohne Default lässt sich nicht nachträglich anfügen
                    add = typ.replace("NOT NULL", "") if "DEFAULT" not in typ else typ
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {add}")
        for sql in INDEXES:
            conn.execute(sql)
        seed(conn)
        # Aufträge ohne Zahlung (angelegt vor Phase 3) bekommen ihre offene Zahlung
        for r in conn.execute("SELECT id FROM auftraege WHERE id NOT IN "
                              "(SELECT auftrag_id FROM zahlungen WHERE art='Zahlung' AND auftrag_id IS NOT NULL)").fetchall():
            zahlung_sync(conn, r["id"])


def seed(conn):
    """Startdaten: Einstellungen und Pakete. Läuft bei jedem Start, ändert aber nie vorhandene Werte."""
    for k, v in DEFAULT_SETTINGS.items():
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v))
    if not conn.execute("SELECT 1 FROM settings WHERE key='seed_pakete'").fetchone():
        if not conn.execute("SELECT COUNT(*) FROM pakete").fetchone()[0]:
            for p in SEED_PAKETE:
                conn.execute("INSERT INTO pakete (name, grundpreis_cent, inkl_spieler, zusatzspieler_cent, finom_text, aktiv, sort) "
                             "VALUES (?, ?, ?, ?, '', 1, ?)",
                             (p["name"], p["grundpreis_cent"], p["inkl_spieler"], p["zusatzspieler_cent"], p["sort"]))
        conn.execute("INSERT INTO settings (key, value) VALUES ('seed_pakete', ?)", (now_iso(),))
    if not conn.execute("SELECT 1 FROM settings WHERE key='seed_preisliste_2026'").fetchone():
        for i, (sport, name, cent, leistungen) in enumerate(PREISLISTE_2026, 1):
            voll = f"{sport} {name}"
            if conn.execute("SELECT 1 FROM pakete WHERE name=?", (voll,)).fetchone():
                continue
            pid = conn.execute("INSERT INTO pakete (name, sportart, grundpreis_cent, inkl_spieler, zusatzspieler_cent, finom_text, aktiv, sort) "
                               "VALUES (?, ?, ?, 0, 0, ?, 1, ?)",
                               (voll, sport, cent, f"Sportfotografie {voll}: " + ", ".join(leistungen), 10 + i)).lastrowid   # hinter den vorhandenen
            if conn.execute("SELECT 1 FROM settings WHERE key='seed_aufgaben'").fetchone():   # sonst legt der Aufgaben-Start sie gleich an
                for j, (titel, tage) in enumerate(SEED_AUFGABEN, 1):
                    conn.execute("INSERT INTO aufgaben_vorlagen (paket_id, titel, tage_offset, prioritaet, sort) VALUES (?, ?, ?, 'Mittel', ?)",
                                 (pid, titel, tage, j))
        conn.execute("UPDATE pakete SET aktiv=0 WHERE name IN ('Basic', 'Pro', 'Spielershooting')")   # ersetzt, nur ausgeblendet
        conn.execute("INSERT INTO settings (key, value) VALUES ('seed_preisliste_2026', ?)", (now_iso(),))
    # Vertragsvorlagen aus vorlagen/*.txt: jede Datei wird genau einmal übernommen, danach gilt die Fassung im Tool
    dateien = sorted(VORLAGEN_DIR.glob("*.txt"))
    r = conn.execute("SELECT value FROM settings WHERE key='seed_vertragsvorlagen_dateien'").fetchone()
    if r:
        erledigt = set(json.loads(r["value"] or "[]"))
    elif conn.execute("SELECT 1 FROM settings WHERE key='seed_vertragsvorlagen'").fetchone():
        erledigt = {f.name for f in dateien if f.name[:2] <= "09"}   # Bestand von vor dieser Liste: die ersten neun sind schon da
    else:
        erledigt = set()
    for f in dateien:
        if f.name in erledigt:
            continue
        kopf, _, text = f.read_text(encoding="utf-8").partition("\n\n")
        art = kopf.split(":", 1)[1].strip() if kopf.startswith("Art:") else ""
        name = vd.titel(vd.parse(text), f.stem)
        if not conn.execute("SELECT 1 FROM vertragsvorlagen WHERE name=?", (name,)).fetchone():
            sort = (conn.execute("SELECT MAX(sort) FROM vertragsvorlagen").fetchone()[0] or 0) + 1
            conn.execute("INSERT INTO vertragsvorlagen (name, art, text, version, aktiv, sort, erstellt_am, geaendert_am) VALUES (?, ?, ?, 1, 1, ?, ?, ?)",
                         (name, art if art in VERTRAG_ARTEN else "", text.strip() + "\n", sort, now_iso(), now_iso()))
        erledigt.add(f.name)
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('seed_vertragsvorlagen_dateien', ?)", (json.dumps(sorted(erledigt)),))
    conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('seed_vertragsvorlagen', ?)", (now_iso(),))
    if not conn.execute("SELECT 1 FROM settings WHERE key='seed_kategorien'").fetchone():
        if not conn.execute("SELECT COUNT(*) FROM ausgaben_kategorien").fetchone()[0]:
            for i, name in enumerate(SEED_KATEGORIEN, 1):
                conn.execute("INSERT INTO ausgaben_kategorien (name, sort, aktiv) VALUES (?, ?, 1)", (name, i))
        conn.execute("INSERT INTO settings (key, value) VALUES ('seed_kategorien', ?)", (now_iso(),))
    if not conn.execute("SELECT 1 FROM settings WHERE key='seed_aufgaben'").fetchone():
        # Liste aus der Planung, je Paket. Die Tage relativ zum Auftrag sind ein Vorschlag, in den Einstellungen änderbar.
        if not conn.execute("SELECT COUNT(*) FROM aufgaben_vorlagen").fetchone()[0]:
            for (pid,) in conn.execute("SELECT id FROM pakete ORDER BY sort, id").fetchall():
                for i, (titel, tage) in enumerate(SEED_AUFGABEN, 1):
                    conn.execute("INSERT INTO aufgaben_vorlagen (paket_id, titel, tage_offset, prioritaet, sort) VALUES (?, ?, ?, 'Mittel', ?)",
                                 (pid, titel, tage, i))
        conn.execute("INSERT INTO settings (key, value) VALUES ('seed_aufgaben', ?)", (now_iso(),))
    if not conn.execute("SELECT 1 FROM settings WHERE key='seed_vorlagen'").fetchone():
        if not conn.execute("SELECT COUNT(*) FROM vorlagen").fetchone()[0]:
            conn.execute("INSERT INTO vorlagen (name, text, sort) VALUES (?, ?, 1)", ("Galerie ist online (Beispiel, bitte anpassen)",
                         "Hallo {name},\n\ndie Bilder vom Spiel {spiel} am {datum} sind online:\n{link}\n\n"
                         "Der Link ist bis {ablauf} gültig.\n\nViele Grüße"))
        conn.execute("INSERT INTO settings (key, value) VALUES ('seed_vorlagen', ?)", (now_iso(),))
    if not conn.execute("SELECT 1 FROM settings WHERE key='seed_vorlage_rechnung'").fetchone():
        # Standardtext für "Rechnung senden"; Zeilen mit leerem Platzhalter (z. B. ohne Galerie-Link) lässt der Dialog weg
        if not conn.execute("SELECT 1 FROM vorlagen WHERE name=?", (VORLAGE_RECHNUNG,)).fetchone():
            conn.execute("INSERT INTO vorlagen (name, text, sort) VALUES (?, ?, 0)", (VORLAGE_RECHNUNG,
                         "Moin zusammen,\n\n"
                         "die Bilder vom Spiel {anlass} am {datum} sind fertig.\nIhr findet alle Fotos hier:\n{galerie}\n"
                         "Schaut euch in Ruhe um und ladet euch eure Lieblingsbilder herunter. Gebt den Link gern an die Mannschaft weiter, "
                         "damit sich jeder Spieler seine Bilder holen kann.\n\n"
                         "Die Rechnung findet ihr hier:\n{rechnung}\n\n"
                         "Wenn ihr Bilder auf Instagram oder ähnlichen Seiten postet, freue ich mich sehr über eine Markierung @silasgrbwsk.fotografie.\n\n"
                         "Viel Spaß mit den Bildern!"))
        conn.execute("INSERT INTO settings (key, value) VALUES ('seed_vorlage_rechnung', ?)", (now_iso(),))


def row_dict(r):
    return {k: r[k] for k in r.keys()}


def get_setting(conn, key):
    r = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r["value"] if r else DEFAULT_SETTINGS.get(key, "")


def set_setting(conn, key, value):
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, str(value)))


def secret_get(conn, key):
    r = conn.execute("SELECT value FROM secrets WHERE key=?", (key,)).fetchone()
    return r["value"] if r and r["value"] is not None else ""


def secret_set(conn, key, value):
    conn.execute("INSERT OR REPLACE INTO secrets (key, value) VALUES (?, ?)", (key, value))


def audit(conn, user, action, table="", rid=None, label="", details=None):
    """user: angemeldeter Benutzer (dict) oder ein Name wie „System“ für Aktionen ohne Login."""
    if isinstance(user, dict):
        uid, name = user.get("id"), user.get("display_name") or user.get("username") or "?"
    else:
        uid, name = None, user or "System"
    conn.execute("INSERT INTO audit_log (time, user_id, user_name, action, table_name, record_id, label, details) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 (now_iso(), uid, name, action, table, rid, (label or "")[:120],
                  json.dumps(details, ensure_ascii=False)[:6000] if details else ""))


# ---------------------------------------------------------------------------
# Anzeige-Hilfen (Euro, Datum TT.MM.JJJJ)
# ---------------------------------------------------------------------------
def eur_text(cent):
    """2 -> '0,02 €', 672000 -> '6.720,00 €'"""
    cent = int(cent or 0)
    sign = "-" if cent < 0 else ""
    euro, rest = divmod(abs(cent), 100)
    return f"{sign}{euro:,}".replace(",", ".") + f",{rest:02d} €"


def datum_text(iso):
    """'2026-11-01' -> '01.11.2026', ungültig -> ''"""
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", iso or "")
    return f"{m.group(3)}.{m.group(2)}.{m.group(1)}" if m else ""


# ---------------------------------------------------------------------------
# Benutzer, Passwörter, Sitzungen (wie im Hub)
# ---------------------------------------------------------------------------
SCRYPT_N = 2 ** 15   # 32 MB pro Berechnung (wie Hub 5.23); ältere Hashes (2^14, ohne Angabe) werden beim nächsten Login erneuert


def hash_pw(pw):
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode("utf-8"), salt=salt, n=SCRYPT_N, r=8, p=1, dklen=32, maxmem=64 * 1024 * 1024)
    return f"scrypt{SCRYPT_N}${salt.hex()}${h.hex()}"


def pw_needs_rehash(stored):
    return not (stored or "").startswith(f"scrypt{SCRYPT_N}$")


def check_pw(pw, stored):
    try:
        algo, salt, h = (stored or "").split("$")
        n = {"scrypt": 2 ** 14, f"scrypt{SCRYPT_N}": SCRYPT_N}.get(algo)   # nur bekannte Stärken, nie eine Angabe aus dem Hash übernehmen
        if not n:
            return False
        calc = hashlib.scrypt(pw.encode("utf-8"), salt=bytes.fromhex(salt), n=n, r=8, p=1, dklen=32, maxmem=64 * 1024 * 1024)
        return hmac.compare_digest(calc.hex(), h)
    except Exception:  # noqa
        return False


def pw_problem(pw):
    if len(pw or "") < 10:
        return "Das Passwort muss mindestens 10 Zeichen lang sein."
    return ""


def token_hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def check_username(username):
    username = (username or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9._@-]{2,40}", username):
        raise ValueError("Benutzername: 2 bis 40 Zeichen, nur Buchstaben, Zahlen und . _ - @")
    return username


def user_count():
    with db() as conn:
        return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def create_user(username, password, display_name=""):
    username = check_username(username)
    prob = pw_problem(password)
    if prob:
        raise ValueError(prob)
    with db() as conn:
        if conn.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
            raise ValueError("Diesen Benutzernamen gibt es schon.")
        uid = conn.execute("INSERT INTO users (username, pw_hash, display_name, active, created_at) VALUES (?, ?, ?, 1, ?)",
                           (username, hash_pw(password), display_name or username, now_iso())).lastrowid
        audit(conn, "System", "Konto angelegt", "users", uid, username)
    return uid


def set_password(username, password):
    prob = pw_problem(password)
    if prob:
        raise ValueError(prob)
    with db() as conn:
        row = conn.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()
        if not row:
            raise ValueError("Diesen Benutzer gibt es nicht.")
        conn.execute("UPDATE users SET pw_hash=?, active=1, fail_count=0, locked_until=NULL WHERE id=?", (hash_pw(password), row["id"]))
        conn.execute("DELETE FROM sessions WHERE user_id=?", (row["id"],))
        audit(conn, "System", "Passwort gesetzt", "users", row["id"], username)


def bootstrap_admin():
    user = (ENV("STUDIO_ADMIN_USER") or "").strip()
    pw = ENV("STUDIO_ADMIN_PASSWORD") or ""
    if not user or not pw:
        return
    try:
        with db() as conn:
            exists = conn.execute("SELECT 1 FROM users WHERE username=?", (user,)).fetchone()
            count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if exists and ENV("STUDIO_RESET_PASSWORD") == "1":
            set_password(user, pw)
            print(f"Passwort für {user} wurde zurückgesetzt. STUDIO_RESET_PASSWORD wieder auf 0 stellen.")
        elif not count:
            create_user(user, pw)
            print(f"Admin-Benutzer {user} wurde angelegt.")
    except ValueError as e:
        print("Admin-Benutzer konnte nicht angelegt werden:", e)


# Sperren: 5 Fehlversuche je Konto -> 15 Minuten gesperrt. Zusätzlich je IP höchstens 20 Fehlversuche in 15 Minuten.
# Unbekannte Benutzernamen werden genauso gezählt, damit die Antwort nichts über vorhandene Konten verrät.
ACCOUNT_FAIL_MAX = 5
ACCOUNT_LOCK_MINUTES = 15
IP_FAIL_MAX = 20
FAILED_LOCK = threading.Lock()
FAILED_IPS = {}           # IP -> [Zeitpunkte]
GHOST_FAILS = {}          # unbekannter Benutzername (klein) -> [Anzahl, erster Fehlversuch, gesperrt bis]
DUMMY_PW_HASH = None


def dummy_check_pw(pw):
    """Gleiche Rechenzeit für unbekannte Benutzernamen."""
    global DUMMY_PW_HASH
    if DUMMY_PW_HASH is None:
        DUMMY_PW_HASH = hash_pw(secrets.token_hex(8))
    check_pw(pw, DUMMY_PW_HASH)


def ip_blocked(ip):
    with FAILED_LOCK:
        now = time.time()
        hits = [t for t in FAILED_IPS.get(ip, []) if now - t < ACCOUNT_LOCK_MINUTES * 60]
        FAILED_IPS[ip] = hits
        return len(hits) >= IP_FAIL_MAX


def ip_failed(ip):
    with FAILED_LOCK:
        FAILED_IPS.setdefault(ip, []).append(time.time())
        viele = len(FAILED_IPS[ip]) == IP_FAIL_MAX
    if viele:
        sicherheitswarnung(f"Fehlversuche {ip}", f"Viele fehlgeschlagene Anmeldungen von IP {ip}. Diese IP ist für {ACCOUNT_LOCK_MINUTES} Minuten gesperrt.")


def account_locked(u, username):
    now = time.time()
    if u is None:
        with FAILED_LOCK:
            g = GHOST_FAILS.get((username or "").lower())
            return bool(g and g[2] > now)
    return bool(u["locked_until"] and u["locked_until"] > now)


def account_failed(conn, u, username):
    """Fehlversuch zählen, beim Erreichen der Grenze sperren. Gibt True zurück, wenn jetzt gesperrt."""
    now = time.time()
    window = ACCOUNT_LOCK_MINUTES * 60
    if u is None:
        with FAILED_LOCK:
            if len(GHOST_FAILS) > 5000:
                GHOST_FAILS.clear()
            key = (username or "").lower()
            g = GHOST_FAILS.get(key)
            if not g or now - g[1] > window:
                g = [0, now, 0]
            g[0] += 1
            if g[0] >= ACCOUNT_FAIL_MAX:
                g[2] = now + window
            GHOST_FAILS[key] = g
            return g[2] > now
    first = u["fail_first"] or 0
    count = (u["fail_count"] or 0) if now - first <= window else 0
    if not count:
        first = now
    count += 1
    locked = now + window if count >= ACCOUNT_FAIL_MAX else None
    conn.execute("UPDATE users SET fail_count=?, fail_first=?, locked_until=? WHERE id=?",
                 (0 if locked else count, first, locked, u["id"]))
    if locked:
        audit(conn, "Anmeldung", "Konto gesperrt", "users", u["id"], u["username"], {"Minuten": ACCOUNT_LOCK_MINUTES})
        sicherheitswarnung(f"gesperrt {u['username']}", f"Das Konto {u['username']} ist nach {ACCOUNT_FAIL_MAX} Fehlversuchen "
                           f"für {ACCOUNT_LOCK_MINUTES} Minuten gesperrt.")
    return bool(locked)


def account_ok(conn, uid):
    conn.execute("UPDATE users SET fail_count=0, fail_first=NULL, locked_until=NULL WHERE id=?", (uid,))


# ---------------------------------------------------------------------------
# Zwei-Faktor-Anmeldung (TOTP nach RFC 6238, wie im Hub): Code aus einer Authenticator-App,
# dazu 10 Wiederherstellungscodes, die nur als Hash gespeichert werden.
# ---------------------------------------------------------------------------
TOTP_ISSUER = "Studio-Tool"
RECOVERY_COUNT = 10
RECOVERY_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"
TWOFA_TICKET_MINUTES = 5
TWOFA_TICKETS = {}        # Hash des Zwischen-Tickets -> {"uid", "expires", "tries"} (Passwort stimmt, Code fehlt noch)


def totp_code(secret_b32, step, digits=6):
    key = base64.b32decode(secret_b32 + "=" * (-len(secret_b32) % 8), casefold=True)
    mac = hmac.new(key, step.to_bytes(8, "big"), hashlib.sha1).digest()
    off = mac[-1] & 0x0F
    return f"{(int.from_bytes(mac[off:off + 4], 'big') & 0x7FFFFFFF) % (10 ** digits):0{digits}d}"


def totp_match(secret_b32, code, last_step=0, now=None):
    """Passenden Zeitschritt zurückgeben (30 Sekunden Abweichung erlaubt), sonst 0. Schon benutzte Codes zählen nicht."""
    code = re.sub(r"\s", "", str(code or ""))
    if not re.fullmatch(r"\d{6}", code) or not secret_b32:
        return 0
    t = int((now if now is not None else time.time()) // 30)
    for step in (t - 1, t, t + 1):
        if step > (last_step or 0) and hmac.compare_digest(totp_code(secret_b32, step), code):
            return step
    return 0


def totp_uri(secret_b32, username):
    from urllib.parse import quote
    label = quote(f"{TOTP_ISSUER}:{username}")
    return f"otpauth://totp/{label}?secret={secret_b32}&issuer={quote(TOTP_ISSUER)}&algorithm=SHA1&digits=6&period=30"


def recovery_norm(code):
    return re.sub(r"[^a-z0-9]", "", str(code or "").lower())


def recovery_new():
    """Neue Codes (Klartext für die einmalige Anzeige) und ihre Hashes (zum Speichern)."""
    codes = []
    for _ in range(RECOVERY_COUNT):
        c = "".join(secrets.choice(RECOVERY_ALPHABET) for _ in range(10))
        codes.append(f"{c[:5]}-{c[5:]}")
    return codes, [token_hash(recovery_norm(c)) for c in codes]


def twofa_row(conn, uid):
    return conn.execute("SELECT * FROM user_2fa WHERE user_id=?", (uid,)).fetchone()


def twofa_enabled(conn, uid):
    r = twofa_row(conn, uid)
    return bool(r and r["enabled"] and r["secret"])


def twofa_required(conn):
    return get_setting(conn, "twofa_pflicht") == "1"


def twofa_check(conn, uid, code):
    """Code aus der App oder Wiederherstellungscode prüfen. Rückgabe: "totp", "recovery" oder ""."""
    r = twofa_row(conn, uid)
    if not r or not r["enabled"]:
        return ""
    step = totp_match(r["secret"], code, r["last_step"] or 0)
    if step:
        conn.execute("UPDATE user_2fa SET last_step=? WHERE user_id=?", (step, uid))
        return "totp"
    norm = recovery_norm(code)
    if len(norm) == 10:
        hashes = json.loads(r["recovery"] or "[]")
        h = token_hash(norm)
        for x in hashes:
            if hmac.compare_digest(x, h):
                hashes.remove(x)
                conn.execute("UPDATE user_2fa SET recovery=? WHERE user_id=?", (json.dumps(hashes), uid))
                return "recovery"
    return ""


def twofa_ticket_new(uid):
    tok = secrets.token_urlsafe(32)
    with FAILED_LOCK:
        now = time.time()
        for k in [k for k, v in TWOFA_TICKETS.items() if v["expires"] < now]:
            TWOFA_TICKETS.pop(k, None)
        TWOFA_TICKETS[token_hash(tok)] = {"uid": uid, "expires": now + TWOFA_TICKET_MINUTES * 60, "tries": 0}
    return tok


def twofa_reset(username):
    with db() as conn:
        row = conn.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()
        if not row:
            raise ValueError("Diesen Benutzer gibt es nicht.")
        conn.execute("DELETE FROM user_2fa WHERE user_id=?", (row["id"],))
        conn.execute("DELETE FROM sessions WHERE user_id=?", (row["id"],))
        audit(conn, "System", "Zwei-Faktor-Anmeldung zurückgesetzt", "users", row["id"], username)


# ---------------------------------------------------------------------------
# Phase 2: Kunden, Kontakte, Pakete, Aufträge (allgemeine Tabellen-Schnittstelle wie api_table im Hub)
# ---------------------------------------------------------------------------
API_TABLES = ("kunden", "kontakte", "pakete", "auftraege", "zahlungen", "lieferlinks", "vorlagen", "vertraege", "dokumente",
              "termine", "aufgaben", "aufgaben_vorlagen", "mailkonten", "mail_verweise", "ausgaben", "ausgaben_kategorien", "fahrzeuge", "fahrten",
              "vertragsvorlagen", "vertragsdokumente", "shooting_personen", "mail_verteiler", "notizen", "vertrag_bausteine")
ORDER = {"kunden": "name COLLATE NOCASE, id", "kontakte": "name COLLATE NOCASE, id", "pakete": "sort, id",
         "auftraege": "datum, uhrzeit, id", "zahlungen": "auftrag_id, art = 'Zahlung', id",
         "lieferlinks": "auftrag_id, erstellt_am, id", "vorlagen": "sort, id", "vertraege": "beginn, id",
         "dokumente": "hochgeladen_am DESC, id", "termine": "beginn, id",
         "aufgaben": "status = 'Erledigt', faellig = '', faellig IS NULL, faellig, prioritaet = 'Niedrig', prioritaet = 'Mittel', sort, id",
         "aufgaben_vorlagen": "paket_id, sort, id", "mailkonten": "sort, id", "mail_verweise": "erstellt_am DESC, id",
         "ausgaben": "datum IS NULL DESC, datum DESC, id DESC", "ausgaben_kategorien": "sort, id",
         "fahrzeuge": "aktiv DESC, name, id", "fahrten": "datum DESC, beginn DESC, id DESC",
         "vertragsvorlagen": "aktiv DESC, sort, name, id", "vertragsdokumente": "status = 'Unterschrieben', geaendert_am DESC, id DESC",
         "shooting_personen": "auftrag_id, rolle, name COLLATE NOCASE, id", "mail_verteiler": "sort, name COLLATE NOCASE, id",
         "notizen": "angeheftet DESC, geaendert_am DESC, id DESC", "vertrag_bausteine": "sort, name COLLATE NOCASE, id"}
# Diese Felder setzt nur der Server (Preise, Fristen, Zeitstempel)
SERVER_FIELDS = {
    "kunden": ("erstellt_am", "geaendert_am"),
    "kontakte": ("erstellt_am", "geaendert_am", "anonymisiert"),
    "zahlungen": ("erstellt_am", "geaendert_am"),
    "lieferlinks": ("erstellt_am",),
    "vertraege": ("erstellt_am", "geaendert_am", "datei", "datei_name"),
    "dokumente": ("hochgeladen_am", "datei", "datei_name", "groesse"),
    "aufgaben": ("erstellt_am", "geaendert_am", "erledigt_am"),
    "termine": ("erstellt_am", "geaendert_am"),
    "mail_verweise": ("erstellt_am",),
    "ausgaben": ("erstellt_am", "geaendert_am", "datei", "datei_name"),
    "fahrten": ("erfasst_am", "geaendert_am", "strecke_m", "luecken", "import_datei"),
    "vertragsvorlagen": ("erstellt_am", "geaendert_am", "version"),
    "shooting_personen": ("erstellt_am", "geaendert_am"),
    "notizen": ("erstellt_am", "geaendert_am"),
    "vertragsdokumente": ("erstellt_am", "geaendert_am", "status", "unterschriften", "pruefsumme", "abgeschlossen_am", "abschluss_ip",
                          "abschluss_geraet", "vertrag_id", "vorlage_version"),
    "auftraege": ("erstellt_am", "geaendert_am", "serie", "grundpreis_cent", "inkl_spieler", "zusatz_je_spieler_cent",
                  "anfahrt_frei_km", "anfahrt_cent_je_km", "zusatzspieler_cent", "anfahrt_cent", "lieferfrist"),
}
AUDIT_SKIP = ("erstellt_am", "geaendert_am")
EDITABLE_SETTINGS = ("anfahrt_frei_km", "anfahrt_cent_je_km", "lieferfrist_tage", "picdrop_tage", "umsatzgrenze_cent") + TEXT_SETTINGS


class BadRequest(Exception):
    pass


def preis(grund, inkl, je_spieler, spieler, km, frei_km, cent_je_km):
    """Preis in Cent: (Zusatzspieler, Anfahrt, Summe). inkl = 0 heißt: Paket ohne Spielerstaffel.
    km ist die einfache Strecke ab Emden, berechnet wird nur, was über frei_km liegt."""
    zusatz = max(0, spieler - inkl) * je_spieler if inkl else 0
    anfahrt = max(0, km - frei_km) * cent_je_km
    return zusatz, anfahrt, grund + zusatz + anfahrt


NEGATIV_OK = {"tage_offset"}
LANGE_TEXTE = {"notizen": 10000, "text": 200000, "werte": 200000, "konditionen": 20000}   # Vertragstexte und ihre Eingaben dürfen lang sein


def clean_values(table, data):
    """Nur bekannte Spalten, Zahlen als ganze Zahl ab 0, Texte gekürzt."""
    cols = TABLES[table]
    out = {}
    for k, v in data.items():
        if k not in cols:
            continue
        if "INTEGER" in cols[k]:
            if v in ("", None):
                v = None
            else:
                try:
                    v = int(v) if not isinstance(v, float) or v.is_integer() else None
                except (TypeError, ValueError):
                    v = None
                if v is None or not (-3650 if k in NEGATIV_OK else 0) <= v < 10 ** 9:
                    raise BadRequest(f"{k}: bitte eine ganze Zahl ab 0 eingeben.")
        else:
            if isinstance(v, (dict, list)):   # zum Beispiel die Eingaben eines Vertrags
                v = json.dumps(v, ensure_ascii=False)
            v = None if v is None else str(v).strip()[:LANGE_TEXTE.get(k, 500)]
        out[k] = v
    return out


def check_row(conn, table, row):
    """Pflichtfelder und erlaubte Werte. Ungültige Verweise fängt die Datenbank ab (foreign_keys)."""
    if table in ("kunden", "kontakte", "pakete") and not row.get("name"):
        raise BadRequest("Bitte einen Namen eingeben.")
    if table == "kunden":
        if row.get("typ") not in KUNDEN_TYPEN:
            raise BadRequest("Unbekannter Kundentyp.")
        if row.get("email") and not re.fullmatch(r"[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+", row["email"]):
            raise BadRequest("Bitte eine gültige E-Mail-Adresse eingeben.")
        if row.get("geburtsdatum"):
            try:
                date.fromisoformat(row["geburtsdatum"])
            except ValueError:
                raise BadRequest("Bitte ein gültiges Geburtsdatum eingeben.")
        if row.get("ust_id") and not re.fullmatch(r"[A-Z]{2}[0-9A-Z+*.]{2,12}", row["ust_id"].replace(" ", "").upper()):
            raise BadRequest("Die USt-ID sieht nicht richtig aus (zum Beispiel DE123456789).")
        if row.get("plz") and (row.get("land") or "Deutschland") == "Deutschland" and not re.fullmatch(r"[0-9]{5}", row["plz"]):
            raise BadRequest("Eine deutsche Postleitzahl hat fünf Ziffern.")
        if row.get("telefon") and not re.fullmatch(r"\+?[0-9 ()/\-]{4,30}", row["telefon"]):
            raise BadRequest("Bitte eine gültige Telefonnummer eingeben.")
        if row.get("kundennummer") and conn.execute("SELECT 1 FROM kunden WHERE kundennummer=? AND id != ?",
                                                    (row["kundennummer"], row.get("id") or 0)).fetchone():
            raise BadRequest("Diese Kundennummer ist schon vergeben.")
        if row.get("website") and not re.fullmatch(r"(https?://)?[^\s<>\"']+\.[^\s<>\"']+", row["website"]):
            raise BadRequest("Bitte eine gültige Webadresse eingeben.")
        if row.get("parent_id"):
            parent = conn.execute("SELECT parent_id FROM kunden WHERE id=?", (row["parent_id"],)).fetchone()
            # nur eine Ebene (Sparte gehört zu Verein), damit kein Kreis entstehen kann
            if not parent or parent["parent_id"] or row["parent_id"] == row.get("id"):
                raise BadRequest("Der übergeordnete Kunde passt nicht (er darf selbst keinem Kunden untergeordnet sein).")
            if row.get("id") and conn.execute("SELECT 1 FROM kunden WHERE parent_id=?", (row["id"],)).fetchone():
                raise BadRequest("Diesem Kunden sind schon andere untergeordnet, er kann selbst nicht untergeordnet werden.")
    if table == "kontakte" and not row.get("kunde_id"):
        raise BadRequest("Der Kontakt braucht einen Kunden.")
    if table == "auftraege":
        if not row.get("kunde_id"):
            raise BadRequest("Bitte einen Kunden wählen.")
        if not row.get("paket_id") and not (row.get("leistung") or "").strip():
            raise BadRequest("Bitte ein Paket wählen oder die Leistung selbst beschreiben.")
        try:
            date.fromisoformat(row.get("datum") or "")
        except ValueError:
            raise BadRequest("Bitte ein gültiges Datum eingeben.")
        if row.get("uhrzeit") and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", row["uhrzeit"]):
            raise BadRequest("Uhrzeit bitte als HH:MM.")
        if row.get("status") not in STATUS_AUFTRAG:
            raise BadRequest("Unbekannter Status.")
    if table == "zahlungen":
        if row.get("status") not in STATUS_ZAHLUNG:
            raise BadRequest("Unbekannter Zahlstatus.")
        if row.get("zahlart") and row["zahlart"] not in ZAHLARTEN:
            raise BadRequest("Unbekannte Zahlart.")
        if row.get("zahldatum"):
            try:
                date.fromisoformat(row["zahldatum"])
            except ValueError:
                raise BadRequest("Bitte ein gültiges Zahldatum eingeben.")
        if row.get("art") == "Anzahlung":
            a = conn.execute("SELECT betrag_cent FROM auftraege WHERE id=?", (row.get("auftrag_id"),)).fetchone()
            if not row.get("betrag_cent"):
                raise BadRequest("Bitte den Betrag der Anzahlung eingeben.")
            if a and row["betrag_cent"] > (a["betrag_cent"] or 0):
                raise BadRequest("Die Anzahlung ist höher als der Betrag des Auftrags.")
    if table == "lieferlinks":
        if not row.get("auftrag_id"):
            raise BadRequest("Der Link braucht einen Auftrag.")
        # nur https: verhindert javascript:-Links und unverschlüsselte Galerien
        if not re.fullmatch(r"https://[^\s<>\"']{3,490}", row.get("url") or ""):
            raise BadRequest("Bitte den vollständigen Link eingeben, er muss mit https:// beginnen.")
        if row.get("typ") not in LINK_TYPEN:
            raise BadRequest("Unbekannter Link-Typ.")
        if row.get("laeuft_ab_am"):
            try:
                date.fromisoformat(row["laeuft_ab_am"])
            except ValueError:
                raise BadRequest("Bitte ein gültiges Ablaufdatum eingeben.")
    if table == "mail_verteiler":
        if not row.get("name"):
            raise BadRequest("Bitte einen Namen angeben.")
        adr = [x.strip() for x in re.split(r"[\n,;]+", row.get("adressen") or "") if x.strip()]
        falsch = [x for x in adr if not re.fullmatch(r"[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+", x)]
        if falsch:
            raise BadRequest("Keine gültige Adresse: " + ", ".join(falsch[:3]))
        if len(adr) > PF_BULK_MAX:
            raise BadRequest(f"Höchstens {PF_BULK_MAX} Adressen je Verteiler.")
        row["adressen"] = "\n".join(dict.fromkeys(adr))
    if table == "vertrag_bausteine" and (not row.get("name") or not (row.get("text") or "").strip()):
        raise BadRequest("Bitte Name und Text angeben.")
    if table == "notizen":
        if not row.get("titel"):
            raise BadRequest("Bitte einen Titel angeben.")
        if len(row.get("text") or "") > 20000:
            raise BadRequest("Die Notiz ist zu lang (höchstens 20.000 Zeichen).")
    if table == "vorlagen" and (not row.get("name") or not row.get("text")):
        raise BadRequest("Bitte Name und Text der Vorlage eingeben.")
    if table == "vertraege":
        if not row.get("kunde_id"):
            raise BadRequest("Der Vertrag braucht einen Kunden.")
        if row.get("art") not in VERTRAG_ARTEN:
            raise BadRequest("Bitte die Art des Vertrags wählen.")
        for k, name in (("beginn", "Beginn"), ("ende", "Ende")):
            if row.get(k) or k == "beginn":
                try:
                    date.fromisoformat(row.get(k) or "")
                except ValueError:
                    raise BadRequest(f"Bitte ein gültiges Datum für {name} eingeben.")
        if row.get("ende") and row["ende"] < row["beginn"]:
            raise BadRequest("Das Ende liegt vor dem Beginn.")
        if (row.get("kuendigungsfrist_einheit") or "Monate") not in FRIST_EINHEITEN:
            raise BadRequest("Unbekannte Einheit der Kündigungsfrist.")
    if table == "dokumente" and (not row.get("kunde_id") or not row.get("titel")):
        raise BadRequest("Bitte Kunde und Titel eingeben.")
    if table == "mailkonten":
        if not re.fullmatch(r"[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+", row.get("adresse") or ""):
            raise BadRequest("Bitte eine gültige E-Mail-Adresse eingeben.")
        if not re.fullmatch(r"[A-Za-z0-9.-]{3,200}", row.get("smtp_host") or ""):
            raise BadRequest("Bitte den SMTP-Server eingeben, zum Beispiel smtp.gmail.com.")
        if row.get("imap_host") and not re.fullmatch(r"[A-Za-z0-9.-]{3,200}", row["imap_host"]):
            raise BadRequest("Der IMAP-Server darf nur Buchstaben, Zahlen, Punkt und Bindestrich enthalten.")
        for k in ("smtp_port", "imap_port"):
            if row.get(k) is not None and not 1 <= int(row[k]) <= 65535:
                raise BadRequest("Ungültiger Port.")
        if (row.get("smtp_security") or "") not in ("", "ssl", "starttls"):
            raise BadRequest("Unbekannte Verschlüsselung.")
    if table == "ausgaben":
        if row.get("datum"):
            try:
                date.fromisoformat(row["datum"])
            except ValueError:
                raise BadRequest("Bitte ein gültiges Datum eingeben.")
        if row.get("steuersatz") is not None and row["steuersatz"] > 100:
            raise BadRequest("Steuersatz bitte in Prozent (0 bis 100).")
        if row.get("zahlart") and row["zahlart"] not in ZAHLARTEN + ("Karte", "Lastschrift"):
            raise BadRequest("Unbekannte Zahlart.")
    if table == "vertragsvorlagen":
        if not row.get("name") or not (row.get("text") or "").strip():
            raise BadRequest("Bitte Name und Text der Vorlage eingeben.")
        if row.get("art") and row["art"] not in VERTRAG_ARTEN:
            raise BadRequest("Unbekannte Art des Vertrags.")
    if table == "shooting_personen":
        if not row.get("auftrag_id") or not row.get("name"):
            raise BadRequest("Bitte Auftrag und Namen angeben.")
        if (row.get("rolle") or "") not in PERSONEN_ROLLEN:
            raise BadRequest("Unbekannte Rolle.")
        if row.get("email") and not re.fullmatch(r"[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+", row["email"]):
            raise BadRequest("Bitte eine gültige E-Mail-Adresse eingeben.")
    if table == "vertragsdokumente":
        if not row.get("kunde_id"):
            raise BadRequest("Bitte einen Kunden wählen.")
        if not (row.get("text") or "").strip():
            raise BadRequest("Der Vertrag hat keinen Text.")
    if table == "fahrzeuge" and not row.get("name"):
        raise BadRequest("Bitte einen Namen für das Fahrzeug eingeben.")
    if table == "fahrten":
        if not row.get("fahrzeug_id"):
            raise BadRequest("Bitte ein Fahrzeug wählen.")
        try:
            date.fromisoformat(row.get("datum") or "")
        except ValueError:
            raise BadRequest("Bitte ein gültiges Datum eingeben.")
        for k in ("beginn", "ende"):
            if row.get(k) and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", row[k]):
                raise BadRequest("Uhrzeit bitte als HH:MM.")
        if row.get("km_start") is not None and row.get("km_ende") is not None and row["km_ende"] < row["km_start"]:
            raise BadRequest("Der Kilometerstand am Ende ist kleiner als am Beginn.")
        if (row.get("art") or "betrieblich") not in FAHRT_ARTEN:
            raise BadRequest("Unbekannte Art der Fahrt.")
        if (row.get("quelle") or "Hand") not in FAHRT_QUELLEN:
            raise BadRequest("Unbekannte Quelle.")
    if table == "ausgaben_kategorien" and not row.get("name"):
        raise BadRequest("Bitte einen Namen eingeben.")
    if table == "mail_verweise" and (not row.get("konto_id") or not row.get("message_id")):
        raise BadRequest("Der Verweis braucht Konto und Message-ID.")
    if table in ("aufgaben", "aufgaben_vorlagen") and not row.get("titel"):
        raise BadRequest("Bitte einen Titel eingeben.")
    if table in ("aufgaben", "aufgaben_vorlagen") and (row.get("prioritaet") or "Mittel") not in PRIORITAETEN:
        raise BadRequest("Unbekannte Priorität.")
    if table == "aufgaben":
        if (row.get("status") or "Offen") not in STATUS_AUFGABE:
            raise BadRequest("Unbekannter Status.")
        if row.get("faellig"):
            try:
                date.fromisoformat(row["faellig"])
            except ValueError:
                raise BadRequest("Bitte ein gültiges Fälligkeitsdatum eingeben.")
    if table in ("aufgaben", "termine") and (row.get("wiederholung") or "") not in WIEDERHOLUNGEN:
        raise BadRequest("Unbekannte Wiederholung.")
    if table == "termine":
        if not row.get("titel"):
            raise BadRequest("Bitte einen Titel eingeben.")
        b, e = termin_zeit(row)
        if not b:
            raise BadRequest("Bitte Beginn angeben (Datum, bei Uhrzeit als Datum und Zeit).")
        if row.get("ende") and not e:
            raise BadRequest("Ende ungültig.")
        if e and e < b:
            raise BadRequest("Das Ende liegt vor dem Beginn.")
        if row.get("wiederholung_bis"):
            try:
                date.fromisoformat(row["wiederholung_bis"])
            except ValueError:
                raise BadRequest("Wiederholung bis: bitte ein gültiges Datum.")


def termin_zeit(t):
    """Beginn und Ende als datetime (lokal). Ganztägig: JJJJ-MM-TT, sonst JJJJ-MM-TTTHH:MM. Ungültig: (None, None)."""
    def lesen(v, ende=False):
        v = (v or "").strip()
        try:
            if t.get("ganztaegig"):
                d = date.fromisoformat(v[:10])
                return datetime(d.year, d.month, d.day) + (timedelta(days=1) if ende else timedelta())
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", v):
                return None
            return datetime.fromisoformat(v)
        except ValueError:
            return None
    b = lesen(t.get("beginn"))
    e = lesen(t.get("ende"), True) if t.get("ende") else None
    if b and not e:
        e = b + (timedelta(days=1) if t.get("ganztaegig") else timedelta(hours=1))
    return b, e


def naechstes(d, wiederholung):
    if wiederholung == "täglich":
        return d + timedelta(days=1)
    if wiederholung == "wöchentlich":
        return d + timedelta(days=7)
    if wiederholung == "monatlich":
        return plus_monate(d, 1)
    if wiederholung == "jährlich":
        return plus_monate(d, 12)
    return None


def termin_vorkommen(t, von, bis):
    """Alle Vorkommen eines Termins, die den Zeitraum [von, bis] (date) berühren: Liste von (beginn, ende) als datetime.
    Monatlich am 31. landet in kürzeren Monaten am Monatsende (gerechnet vom ersten Termin aus, nicht fortgeschrieben)."""
    b, e = termin_zeit(t)
    if not b:
        return []
    dauer = e - b
    w = t.get("wiederholung") or ""
    grenze = date.fromisoformat(t["wiederholung_bis"]) if t.get("wiederholung_bis") else None
    out = []
    for n in range(5000):   # Schutz vor Endlosschleifen
        if n == 0:
            x = b
        elif w in ("monatlich", "jährlich"):
            x = datetime.combine(plus_monate(b.date(), n * (1 if w == "monatlich" else 12)), b.time())
        elif w:
            x = b + n * (timedelta(days=1) if w == "täglich" else timedelta(days=7))
        else:
            break
        if x.date() > bis or (grenze and x.date() > grenze):
            break
        if (x + dauer).date() >= von or x.date() >= von:
            if (x + dauer) > datetime.combine(von, datetime.min.time()) or x.date() >= von:
                out.append((x, x + dauer))
    return out


def ueberschneidungen(conn, beginn, ende, ausser=None):
    """Termine und Aufträge mit Uhrzeit, die sich mit [beginn, ende) überschneiden. ausser: ("termin"|"auftrag", id)."""
    tag = beginn.date()
    treffer = []
    for a in conn.execute("SELECT id, datum, uhrzeit, begegnung FROM auftraege WHERE datum >= ? AND datum <= ? AND IFNULL(uhrzeit, '') != '' "
                          "AND status != 'Abgesagt' AND IFNULL(archiviert, 0)=0", ((tag - timedelta(days=1)).isoformat(), ende.date().isoformat())):
        if ausser == ("auftrag", a["id"]):
            continue
        ab = datetime.fromisoformat(f"{a['datum']}T{a['uhrzeit']}")
        if ab < ende and beginn < ab + timedelta(minutes=ICS_DAUER_MIN):
            treffer.append({"art": "auftrag", "id": a["id"], "titel": a["begegnung"] or "Auftrag", "beginn": ab.isoformat(timespec="minutes")})
    for t in conn.execute("SELECT * FROM termine").fetchall():
        if ausser == ("termin", t["id"]) or t["ganztaegig"]:
            continue
        for tb, te in termin_vorkommen(row_dict(t), tag - timedelta(days=1), ende.date()):
            if tb < ende and beginn < te:
                treffer.append({"art": "termin", "id": t["id"], "titel": t["titel"], "beginn": tb.isoformat(timespec="minutes")})
    return treffer


def aufgaben_aus_vorlagen(conn, a):
    """Beim Anlegen eines Auftrags: die Aufgaben-Vorlagen seines Pakets als Aufgaben anlegen."""
    d = date.fromisoformat(a["datum"])
    vorlagen = conn.execute("SELECT * FROM aufgaben_vorlagen WHERE paket_id=? ORDER BY sort, id", (a["paket_id"],)).fetchall() if a.get("paket_id") else \
        [{"titel": t, "tage_offset": n, "prioritaet": "Mittel", "sort": i} for i, (t, n) in enumerate(SEED_AUFGABEN, 1)]   # eigene Angabe: Standardliste
    for v in vorlagen:
        conn.execute("INSERT INTO aufgaben (titel, faellig, prioritaet, status, kunde_id, auftrag_id, sort, erstellt_am, geaendert_am) "
                     "VALUES (?, ?, ?, 'Offen', ?, ?, ?, ?, ?)",
                     (v["titel"], (d + timedelta(days=v["tage_offset"] or 0)).isoformat(), v["prioritaet"] or "Mittel",
                      a["kunde_id"], a["id"], v["sort"] or 0, now_iso(), now_iso()))


FRIST_EINHEITEN = ("Tage", "Wochen", "Monate")


def plus_monate(d, n):
    """Monate addieren, am Monatsende abgeschnitten: 31.07. minus 3 Monate = 30.04."""
    y, m = divmod(d.month - 1 + n, 12)
    y += d.year
    return date(y, m + 1, min(d.day, calendar.monthrange(y, m + 1)[1]))


def vertragsfristen(v, tag):
    """Aktuelles Laufzeitende und "spätestens kündigen bis" am Tag tag (JJJJ-MM-TT).
    Ende: eingetragenes Ende, sonst Beginn plus Mindestlaufzeit minus 1 Tag. Verlängert sich der Vertrag und ist die
    Kündigungsfrist der laufenden Periode schon vorbei, zählt die nächste Periode. Ohne Gewähr, maßgeblich ist der Vertrag."""
    try:
        beginn = date.fromisoformat(v.get("beginn") or "")
    except ValueError:
        return {"laufzeit_ende": None, "kuendigen_bis": None, "vertrag_status": "unvollständig"}
    t = date.fromisoformat(tag)
    if v.get("ende"):
        ende = date.fromisoformat(v["ende"])
    elif v.get("mindestlaufzeit_monate"):
        ende = plus_monate(beginn, v["mindestlaufzeit_monate"]) - timedelta(days=1)
    else:
        return {"laufzeit_ende": None, "kuendigen_bis": None, "vertrag_status": "unbefristet"}
    verl = v.get("verlaengerung_monate") or 0
    n, einheit = v.get("kuendigungsfrist_wert") or 0, v.get("kuendigungsfrist_einheit") or "Monate"

    def frist(e):
        if not n:
            return None
        if einheit == "Monate":
            return plus_monate(e, -n)
        return e - timedelta(days=n * (7 if einheit == "Wochen" else 1))

    for _ in range(600):   # höchstens 600 Verlängerungen, schützt vor Endlosschleifen bei kaputten Daten
        kb = frist(ende)
        if not verl or (kb or ende) >= t:
            break
        ende = plus_monate(ende + timedelta(days=1), verl) - timedelta(days=1)
    status = "beendet" if not verl and ende < t else ("verlängert sich" if verl else "endet")
    return {"laufzeit_ende": ende.isoformat(), "kuendigen_bis": kb.isoformat() if kb else None, "vertrag_status": status}


def mit_fristen(rows):
    tag = heute()
    for d in rows:
        d.update(vertragsfristen(d, tag))
    return rows


# Uploads: nur erlaubte Dateitypen, am Inhalt geprüft, unter zufälligem Namen in data/uploads, nie öffentlich
DATEI_TABELLEN = {"vertraege": ("pdf",), "dokumente": ("pdf",), "ausgaben": ("pdf", "jpg", "png")}
DATEI_ARTEN = {"pdf": (b"%PDF-", ".pdf", "application/pdf"), "jpg": (b"\xff\xd8\xff", ".jpg", "image/jpeg"),
               "png": (b"\x89PNG\r\n\x1a\n", ".png", "image/png")}
DATEI_MAX = 15 * 1024 * 1024


def datei_speichern(raw_b64, name, erlaubt):
    """Data-URL prüfen und speichern. Rückgabe: (Dateiname auf der Platte, Anzeigename, Größe)."""
    m = re.match(r"^data:[\w/+.-]*;base64,(.*)$", raw_b64 or "", re.S)
    if not m:
        raise BadRequest("Ungültige Datei.")
    try:
        data = base64.b64decode(m.group(1), validate=True)
    except ValueError:
        raise BadRequest("Ungültige Datei.")
    if len(data) > DATEI_MAX:
        raise BadRequest(f"Die Datei ist größer als {DATEI_MAX // 1024 // 1024} MB.")
    art = next((k for k in erlaubt if data.startswith(DATEI_ARTEN[k][0])), None)
    if not art:
        raise BadRequest("Erlaubt sind nur " + ", ".join(k.upper() for k in erlaubt) + " Dateien.")
    fname = secrets.token_hex(16) + DATEI_ARTEN[art][1]
    (UPLOADS / fname).write_bytes(data)
    anzeige = re.sub(r"[\x00-\x1f/\\]", "", Path(str(name or "")).name).strip()[:120] or "datei" + DATEI_ARTEN[art][1]
    return fname, anzeige, len(data)


def datei_loeschen(fname):
    if fname and re.fullmatch(r"[0-9a-f]{32}\.[a-z]{3}", fname):
        (UPLOADS / fname).unlink(missing_ok=True)


def kunde_vorbereiten(conn, vals, old):
    """Natürliche Person: Name aus Vor- und Nachname. Neue Kunden ohne Kundennummer bekommen die nächste freie (K-0001 ...)."""
    row = {**(row_dict(old) if old else {}), **vals}
    if row.get("typ") == "Einzelperson" and (row.get("vorname") or row.get("nachname")):
        vals["name"] = " ".join(x for x in (row.get("vorname"), row.get("nachname")) if x)
    if not row.get("kundennummer"):   # auch bestehende Kunden ohne Nummer beim nächsten Speichern
        hoechste = max([int(r[0][2:]) for r in conn.execute("SELECT kundennummer FROM kunden WHERE kundennummer GLOB 'K-[0-9]*'")
                        if r[0][2:].isdigit()] or [0])
        vals["kundennummer"] = f"K-{hoechste + 1:04d}"


def lieferlink_vorbereiten(conn, vals, old):
    """Der Auftrag eines Links steht fest. Picdrop-Links bekommen ohne Datum den Ablauf nach der Picdrop-Laufzeit."""
    if old:
        vals.pop("auftrag_id", None)
        return
    vals["typ"] = vals.get("typ") or "Picdrop"
    if vals["typ"] == "Picdrop" and not vals.get("laeuft_ab_am"):
        tage = int(get_setting(conn, "picdrop_tage") or 0)
        vals["laeuft_ab_am"] = (date.fromisoformat(heute()) + timedelta(days=tage)).isoformat()


def lieferampel(a, hat_link, tag):
    """Lieferfrist-Ampel eines Auftrags am Tag tag (JJJJ-MM-TT):
    gruen = geliefert (Link da oder Status Geliefert/Abgeschlossen), rot = Frist vorbei, gelb = Spiel war, Frist läuft,
    keine = abgesagt, Spiel noch nicht gewesen oder keine Frist."""
    if a["status"] == "Abgesagt":
        return "keine"
    if hat_link or a["status"] in ("Geliefert", "Abgeschlossen"):
        return "gruen"
    if not a.get("lieferfrist") or not a.get("datum") or tag < a["datum"]:
        return "keine"
    return "rot" if tag > a["lieferfrist"] else "gelb"


def mit_ampel(conn, rows):
    mit_link = {r[0] for r in conn.execute("SELECT DISTINCT auftrag_id FROM lieferlinks")}
    tag = heute()
    for d in rows:
        d["ampel"] = lieferampel(d, d["id"] in mit_link, tag)
    return rows


def lieferung_uebersicht(conn, tag):
    """Für die Seite Bildauslieferung: fällige und überfällige Aufträge, bald ablaufende und abgelaufene Links."""
    kunden = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM kunden")}
    auftraege = mit_ampel(conn, [row_dict(r) for r in conn.execute(
        "SELECT * FROM auftraege WHERE IFNULL(archiviert, 0)=0 ORDER BY lieferfrist, id")])
    for a in auftraege:
        a["kunde"] = kunden.get(a["kunde_id"], "")
    t = date.fromisoformat(tag)
    bald, vorbei = (t + timedelta(days=7)).isoformat(), (t - timedelta(days=30)).isoformat()
    links = [row_dict(r) for r in conn.execute(
        "SELECT l.*, a.begegnung, a.datum, a.kunde_id FROM lieferlinks l JOIN auftraege a ON a.id = l.auftrag_id "
        "WHERE l.laeuft_ab_am != '' AND l.laeuft_ab_am >= ? AND l.laeuft_ab_am <= ? ORDER BY l.laeuft_ab_am", (vorbei, bald))]
    for l in links:
        l["kunde"] = kunden.get(l["kunde_id"], "")
    return {"heute": tag,
            "ueberfaellig": [a for a in auftraege if a["ampel"] == "rot"],
            "faellig": [a for a in auftraege if a["ampel"] == "gelb"],
            "laeuft_ab": [l for l in links if l["laeuft_ab_am"] >= tag],
            "abgelaufen": [l for l in links if l["laeuft_ab_am"] < tag]}


def heute():
    return datetime.now(TZ).date().isoformat()


def zahlung_vorbereiten(conn, vals, old):
    """Regeln für Zahlungen: Art und Auftrag stehen fest, der Betrag der Zahlung kommt aus dem Auftrag (abzüglich Anzahlung).
    Neu angelegt werden kann nur die Anzahlung, die Zahlung selbst entsteht mit dem Auftrag."""
    if old:
        vals.pop("auftrag_id", None)
        vals.pop("art", None)
        if old["art"] == "Zahlung":
            vals.pop("betrag_cent", None)
    else:
        if vals.get("art") != "Anzahlung":
            raise BadRequest("Neu anlegen lässt sich nur eine Anzahlung. Die Zahlung entsteht mit dem Auftrag.")
        if conn.execute("SELECT 1 FROM zahlungen WHERE auftrag_id=? AND art='Anzahlung'", (vals.get("auftrag_id"),)).fetchone():
            raise BadRequest("Dieser Auftrag hat schon eine Anzahlung.")
        vals.setdefault("status", "Offen")
        vals["status"] = vals["status"] or "Offen"
    status = vals.get("status", old["status"] if old else "Offen")
    if status == "Bezahlt" and not vals.get("zahldatum", old["zahldatum"] if old else None):
        vals["zahldatum"] = heute()   # Umsatz zählt nach Zahldatum, deshalb nie bezahlt ohne Datum


def zahlung_sync(conn, auftrag_id):
    """Die Zahlung eines Auftrags anlegen oder ihren Betrag nachziehen (Auftragsbetrag minus Anzahlung).
    Nur solange sie offen ist: Bezahlte oder erlassene Beträge bleiben, wie sie sind."""
    a = conn.execute("SELECT betrag_cent FROM auftraege WHERE id=?", (auftrag_id,)).fetchone()
    if not a:
        return
    anz = conn.execute("SELECT betrag_cent FROM zahlungen WHERE auftrag_id=? AND art='Anzahlung'", (auftrag_id,)).fetchone()
    soll = max(0, (a["betrag_cent"] or 0) - ((anz["betrag_cent"] or 0) if anz else 0))
    z = conn.execute("SELECT id, status, betrag_cent FROM zahlungen WHERE auftrag_id=? AND art='Zahlung'", (auftrag_id,)).fetchone()
    if not z:
        conn.execute("INSERT INTO zahlungen (auftrag_id, art, betrag_cent, status, finom_abgerechnet, erstellt_am, geaendert_am) "
                     "VALUES (?, 'Zahlung', ?, 'Offen', 0, ?, ?)", (auftrag_id, soll, now_iso(), now_iso()))
    elif z["status"] == "Offen" and z["betrag_cent"] != soll:
        conn.execute("UPDATE zahlungen SET betrag_cent=?, geaendert_am=? WHERE id=?", (soll, now_iso(), z["id"]))


def umsatz(conn, jahr):
    """Umsatz eines Jahres in Cent nach Zahldatum: je Monat und je Kunde. Zählt nur bezahlte Zahlungen."""
    monate = [0] * 12
    kunden = {}
    for r in conn.execute("SELECT z.betrag_cent, z.zahldatum, k.name FROM zahlungen z JOIN auftraege a ON a.id = z.auftrag_id "
                          "LEFT JOIN kunden k ON k.id = a.kunde_id WHERE z.status='Bezahlt' AND substr(z.zahldatum, 1, 4)=?",
                          (str(jahr),)):
        monate[int(r["zahldatum"][5:7]) - 1] += r["betrag_cent"] or 0
        kunden[r["name"] or "ohne Kunde"] = kunden.get(r["name"] or "ohne Kunde", 0) + (r["betrag_cent"] or 0)
    offen = conn.execute("SELECT COALESCE(SUM(z.betrag_cent), 0) FROM zahlungen z JOIN auftraege a ON a.id = z.auftrag_id "
                         "WHERE z.status='Offen' AND a.status != 'Abgesagt'").fetchone()[0]
    jahre = sorted({r[0] for r in conn.execute("SELECT DISTINCT substr(zahldatum, 1, 4) FROM zahlungen "
                                                "WHERE status='Bezahlt' AND zahldatum != ''")} | {str(jahr), heute()[:4]}, reverse=True)
    grenze = get_setting(conn, "umsatzgrenze_cent")
    return {"jahr": int(jahr), "monate": monate, "summe": sum(monate), "offen": offen, "jahre": [int(j) for j in jahre],
            "kunden": sorted(([k, v] for k, v in kunden.items()), key=lambda x: -x[1]),
            "grenze": int(grenze) if grenze else None}


def leistungstext(a, paket, z, anzahlung_cent):
    """Kopierfertiger Text für die Rechnung in Finom. Mit von Hand festgelegtem Betrag ohne Aufschlüsselung,
    weil die Einzelposten dann nicht zur Summe passen."""
    titel = (paket["finom_text"] if paket else "") or (paket["name"] if paket else "") or (a["leistung"] or "").strip() or "Fotografie"
    kopf = ", ".join(x for x in (a["begegnung"], datum_text(a["datum"])) if x)
    zeile = f"{titel}: {kopf}" if kopf else titel
    if z["art"] == "Anzahlung":
        return f"Anzahlung für {zeile}\nBetrag: {eur_text(z['betrag_cent'])}"
    zeilen = [zeile]
    if not a["betrag_manuell"]:
        if a["zusatzspieler_cent"]:
            n = max(0, (a["spieler"] or 0) - (a["inkl_spieler"] or 0))
            zeilen.append(f"Zusatzspieler: {n} × {eur_text(a['zusatz_je_spieler_cent'])} = {eur_text(a['zusatzspieler_cent'])}")
        if a["anfahrt_cent"]:
            km = max(0, (a["km"] or 0) - (a["anfahrt_frei_km"] or 0))
            zeilen.append(f"Anfahrt: {km} km × {eur_text(a['anfahrt_cent_je_km'])} = {eur_text(a['anfahrt_cent'])}")
    if anzahlung_cent:
        zeilen.append(f"abzüglich Anzahlung: {eur_text(anzahlung_cent)}")
    zeilen.append(f"Betrag: {eur_text(z['betrag_cent'])}")
    return "\n".join(zeilen)


def abrechnen(conn):
    """Bezahlte Zahlungen ohne Finom-Häkchen, mit Leistungstext."""
    out = []
    for z in conn.execute("SELECT * FROM zahlungen WHERE status='Bezahlt' AND IFNULL(finom_abgerechnet, 0)=0 "
                          "ORDER BY zahldatum, id").fetchall():
        a = conn.execute("SELECT * FROM auftraege WHERE id=?", (z["auftrag_id"],)).fetchone()
        paket = conn.execute("SELECT * FROM pakete WHERE id=?", (a["paket_id"],)).fetchone()
        kunde = conn.execute("SELECT name FROM kunden WHERE id=?", (a["kunde_id"],)).fetchone()
        zahler = conn.execute("SELECT name FROM kontakte WHERE id=?", (z["zahler_id"],)).fetchone() if z["zahler_id"] else None
        anz = conn.execute("SELECT betrag_cent FROM zahlungen WHERE auftrag_id=? AND art='Anzahlung'", (a["id"],)).fetchone()
        out.append({**row_dict(z), "kunde": kunde["name"] if kunde else "", "zahler": zahler["name"] if zahler else "",
                    "auftrag_datum": a["datum"], "begegnung": a["begegnung"] or "",
                    "text": leistungstext(a, paket, z, (anz["betrag_cent"] or 0) if anz and z["art"] == "Zahlung" else 0)})
    return out


def csv_zelle(v):
    """Schutz für Excel: Zellen, die mit = + - @ beginnen, würden sonst als Formel ausgeführt."""
    v = "" if v is None else str(v)
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def umsatz_csv(conn, jahr):
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(["Zahldatum", "Kunde", "Auftrag", "Datum Auftrag", "Art", "Zahler", "Zahlart", "Betrag", "Finom-Rechnung"])
    for r in conn.execute("SELECT z.*, a.begegnung, a.datum, k.name AS kunde, c.name AS zahler FROM zahlungen z "
                          "JOIN auftraege a ON a.id = z.auftrag_id LEFT JOIN kunden k ON k.id = a.kunde_id "
                          "LEFT JOIN kontakte c ON c.id = z.zahler_id WHERE z.status='Bezahlt' AND substr(z.zahldatum, 1, 4)=? "
                          "ORDER BY z.zahldatum, z.id", (str(jahr),)):
        w.writerow([csv_zelle(x) for x in (datum_text(r["zahldatum"]), r["kunde"], r["begegnung"], datum_text(r["datum"]), r["art"],
                                           r["zahler"], r["zahlart"], eur_text(r["betrag_cent"]).replace(" €", "").replace(".", ""),
                                           r["finom_rechnungsnr"])])
    return "\ufeff" + buf.getvalue()   # BOM, damit Excel die Umlaute erkennt


def auftrag_preise(conn, row, old):
    """Preisfelder eines Auftrags. Die Preise werden beim Anlegen festgeschrieben: spätere Änderungen an Kilometern
    oder Spielern rechnen mit den alten Preisen, nur ein Paketwechsel holt die aktuellen Preise des neuen Pakets."""
    out = {}
    if not row.get("paket_id"):   # eigene Angabe: kein Paketpreis, der Betrag kommt von Hand
        out.update(grundpreis_cent=0, inkl_spieler=0, zusatz_je_spieler_cent=0)
    elif not old or old["paket_id"] != row["paket_id"]:
        p = conn.execute("SELECT * FROM pakete WHERE id=?", (row["paket_id"],)).fetchone()
        if not p:
            raise BadRequest("Dieses Paket gibt es nicht.")
        out.update(grundpreis_cent=p["grundpreis_cent"] or 0, inkl_spieler=p["inkl_spieler"] or 0,
                   zusatz_je_spieler_cent=p["zusatzspieler_cent"] or 0)
    if not old:
        out.update(anfahrt_frei_km=int(get_setting(conn, "anfahrt_frei_km") or 0),
                   anfahrt_cent_je_km=int(get_setting(conn, "anfahrt_cent_je_km") or 0))
    f = {**row, **out}
    zusatz, anfahrt, summe = preis(f["grundpreis_cent"] or 0, f["inkl_spieler"] or 0, f["zusatz_je_spieler_cent"] or 0,
                                   f.get("spieler") or 0, f.get("km") or 0, f["anfahrt_frei_km"] or 0, f["anfahrt_cent_je_km"] or 0)
    manuell = row.get("betrag_manuell") or not row.get("paket_id")
    out.update(zusatzspieler_cent=zusatz, anfahrt_cent=anfahrt, berechnet_cent=summe, betrag_manuell=1 if manuell else 0,
               betrag_cent=(row.get("betrag_cent") or 0) if manuell else summe)
    return out


def vals_id(data):
    v = data.get("id")
    return v if isinstance(v, int) and not isinstance(v, bool) else 0


# ---------------------------------------------------------------------------
# Sicherung (wie db_snapshot und daily_backup im Hub): jede Nacht eine konsistente Kopie der Datenbank nach data/backups
# shortcut: nur die Datenbank und nur auf derselben Platte. Uploads (ab Phase 5) und die Ablage außerhalb des Servers
# (rclone, Phase 6) kommen dazu, bevor echte Verträge hochgeladen werden.
# ---------------------------------------------------------------------------
BACKUP_KEEP_TAGE = 14
BACKUP_KEEP_MONATE = 6


def db_snapshot(target: Path):
    """Konsistente Kopie der Datenbank (auch während des Betriebs)."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    with db() as src:
        dst = sqlite3.connect(tmp)
        try:
            src.backup(dst)
        finally:
            dst.close()
    os.replace(tmp, target)
    return target


def backup_behalten(namen):
    """Welche Sicherungen bleiben: die letzten 14 Tagesstände, dazu der erste Stand jedes der letzten 6 Monate."""
    namen = sorted(namen)
    monate = {}
    for n in namen:
        monate.setdefault(n[7:14], n)   # studio-JJJJ-MM-TT.db -> JJJJ-MM
    return set(namen[-BACKUP_KEEP_TAGE:]) | set(sorted(monate.values())[-BACKUP_KEEP_MONATE:])


def daily_backup(neu=False):
    """Sicherung von heute anlegen, falls es sie noch nicht gibt (neu=True: überschreiben), danach alte aufräumen."""
    name = BACKUPS / f"studio-{datetime.now(TZ):%Y-%m-%d}.db"
    if neu or not name.exists():
        db_snapshot(name)
    files = list(BACKUPS.glob("studio-????-??-??.db"))
    keep = backup_behalten(f.name for f in files)
    for f in files:
        if f.name not in keep:
            f.unlink(missing_ok=True)
    return name


# ---------------------------------------------------------------------------
# Fehler-Übersicht (wie SERVER_ERRORS im Hub): die letzten 100 Serverfehler seit dem Start, nur im Speicher.
# Nie Formularinhalte oder Parameter, nur Zeit, Methode, Pfad, Fehlerart, Code-Stelle und Konto. Details stehen im Server-Log.
# ---------------------------------------------------------------------------
SERVER_ERRORS = deque(maxlen=100)
SERVER_ERRORS_LOCK = threading.Lock()


SESSION_IDLE_DAYS = 7      # ohne Nutzung so lange angemeldet, danach neu anmelden (höchstens SESSION_DAYS)
REAUTH_MINUTEN = 2         # so lange gilt ein Download-Schein nach der Bestätigung
REAUTH_TICKETS = {}        # Hash des Scheins -> {"uid", "zweck", "bis"}; einmal gültig
WARNUNG_PAUSE = 30 * 60    # gleiche Sicherheitswarnung höchstens alle 30 Minuten
WARNUNG_ZULETZT = {}


def device_label(ua):
    """Gerät grob aus dem User-Agent, zum Beispiel "iPad · Safari" (nur zur Anzeige und zum Wiedererkennen)."""
    ua = ua or ""
    os_ = next((n for k, n in (("iPad", "iPad"), ("iPhone", "iPhone"), ("Android", "Android"), ("Windows", "Windows"),
                                ("Macintosh", "Mac"), ("Linux", "Linux")) if k in ua), "unbekanntes Gerät")
    br = next((n for k, n in (("Edg/", "Edge"), ("Firefox/", "Firefox"), ("CriOS", "Chrome"), ("Chrome/", "Chrome"), ("Safari/", "Safari")) if k in ua), "")
    if os_ == "Mac" and "Mobile/" in ua:   # iPad meldet sich oft als Mac
        os_ = "iPad"
    return f"{os_} · {br}" if br else os_


def sicherheitswarnung(art, text, user=None):
    """Push an alle Geräte und Eintrag im Protokoll; dieselbe Art höchstens alle 30 Minuten.
    Läuft im Hintergrund: Aufrufer halten oft noch eine offene Schreib-Transaktion (eine zweite Verbindung würde warten)."""
    t = threading.Thread(target=_sicherheitswarnung, args=(art, text, user), daemon=True)
    t.start()
    return t


def _sicherheitswarnung(art, text, user=None):
    jetzt = time.time()
    with FAILED_LOCK:
        if jetzt - WARNUNG_ZULETZT.get(art, 0) < WARNUNG_PAUSE:
            return False
        WARNUNG_ZULETZT[art] = jetzt
    with db() as conn:
        audit(conn, user or "Sicherheit", "Sicherheitswarnung", "users", (user or {}).get("id"), art, {"Hinweis": text})
    send_push_async("Sicherheitswarnung", text, "/#/sicherheit", "sicherheit")
    return True


def bestaetigung_pruefen(conn, uid, code, ip):
    """Code aus der Authenticator-App (sonst Passwort) für Tablet-Entsperren und Downloads. Fehlversuche zählen wie beim Login.
    Rückgabe: (Fehlermeldung, Status) oder ("", 200)."""
    gesperrt = f"Zu viele Fehlversuche. Bitte in {ACCOUNT_LOCK_MINUTES} Minuten erneut versuchen."
    if ip_blocked(ip):
        return gesperrt, 429
    u = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not u or account_locked(u, ""):
        return gesperrt, 429
    ok = twofa_check(conn, u["id"], code[:40]) if twofa_enabled(conn, u["id"]) else check_pw(code, u["pw_hash"])
    if not ok:
        ip_failed(ip)
        locked = account_failed(conn, u, u["username"])
        return (gesperrt, 429) if locked else ("Der Code stimmt nicht.", 400)   # nicht 401: das hieße „abgemeldet“
    account_ok(conn, u["id"])
    return "", 200


def reauth_ticket_new(uid, zweck):
    tok = secrets.token_urlsafe(24)
    with FAILED_LOCK:
        jetzt = time.time()
        for k in [k for k, v in REAUTH_TICKETS.items() if v["bis"] < jetzt]:
            del REAUTH_TICKETS[k]
        REAUTH_TICKETS[token_hash(tok)] = {"uid": uid, "zweck": zweck, "bis": jetzt + REAUTH_MINUTEN * 60}
    return tok


def reauth_ticket_use(tok, uid, zweck):
    """Schein prüfen und verbrauchen: nur für dieses Konto, diesen Zweck, einmal, 2 Minuten."""
    with FAILED_LOCK:
        t = REAUTH_TICKETS.pop(token_hash(tok or ""), None)
    return bool(t and t["uid"] == uid and t["zweck"] == zweck and t["bis"] >= time.time())


def tablet_erlaubt(method, p, vid):
    """Tablet-Modus: erlaubt sind nur die Seite selbst, ihre Dateien, Lesen und Unterschreiben dieses Vertrags,
    die hinterlegte Unterschrift des Fotografen und das Entsperren."""
    if method == "GET" and (not p or p[0] == "static"):
        return True
    a = p[1:] if p and p[0] == "api" else None
    if a is None:
        return False
    return (method == "GET" and a in (["me"], ["unterschrift"], ["vertragsdokumente", str(vid)])) or \
        (method == "POST" and a in (["vertragsdokumente", str(vid), "abschluss"], ["tablet", "entsperren"]))


def record_error(e, methode="", pfad="", konto="", quelle="Anfrage"):
    tb = traceback.extract_tb(e.__traceback__)
    eigen = [f for f in tb if Path(f.filename).parent == BASE] or tb   # letzte Stelle im eigenen Code
    stelle = f"{Path(eigen[-1].filename).name}:{eigen[-1].lineno} {eigen[-1].name}" if eigen else ""
    eintrag = {"zeit": now_iso(), "quelle": quelle, "methode": methode, "pfad": (pfad or "").split("?")[0][:200],
               "fehler": f"{type(e).__name__}: {str(e)[:200]}", "stelle": stelle, "konto": konto}
    with SERVER_ERRORS_LOCK:
        SERVER_ERRORS.appendleft(eintrag)
    print(f"FEHLER {eintrag['zeit']} {quelle} {methode} {eintrag['pfad']}", file=sys.stderr)
    traceback.print_exception(type(e), e, e.__traceback__, file=sys.stderr)
    return eintrag


def backup_loop():
    while True:
        try:
            daily_backup()
        except Exception as e:  # noqa
            print("Sicherung fehlgeschlagen:", e)
            record_error(e, quelle="Nächtliche Sicherung")
        threading.Event().wait(3600)


def backup_liste():
    files = sorted(BACKUPS.glob("studio-????-??-??.db"), reverse=True)
    return [{"name": f.name, "groesse": f.stat().st_size,
             "zeit": datetime.fromtimestamp(f.stat().st_mtime, TZ).isoformat(timespec="seconds")} for f in files]


# ---------------------------------------------------------------------------
# Postfach (Phase 9): mehrere Mailkonten, live per IMAP, wie im Hub. Passwort je Konto in secrets ("mailkonto:<id>").
# ---------------------------------------------------------------------------
PF_POLL_SEKUNDEN = 120


SIG_DIR = STATIC / "signatur"
START_ZEIT = now_iso()


def signatur_teile(conn, adresse, vorschau=False):
    """(Text, HTML) der Signatur im Design wie im Hub, aus den Angaben unter Einstellungen. Bilder liegen öffentlich unter /signatur/,
    damit Mailprogramme sie laden können. vorschau=True: Bilder relativ, damit die Vorschau auch ohne Domain lädt."""
    try:
        tpl = re.sub(r"<!--.*?-->\s*", "", (SIG_DIR / "signatur.html").read_text(encoding="utf-8"), flags=re.S)
    except OSError:
        return "", ""
    g = lambda k: (get_setting(conn, k) or "").strip()  # noqa: E731
    e = htmlmod.escape
    basis = "/signatur/" if vorschau or not DOMAIN else f"https://{DOMAIN}/signatur/"
    name, telefon, insta = g("fotograf_name"), g("fotograf_telefon"), g("fotograf_instagram").lstrip("@")
    web = g("fotograf_weblink")
    web_url = web if web.startswith(("http://", "https://")) else (f"https://{web}" if web else "")
    tel = re.sub(r"[^\d+]", "", telefon)
    tel = "+49" + tel[1:] if tel.startswith("0") and not tel.startswith("00") else tel   # zum Anrufen im internationalen Format
    zeilen = [(f"mailto:{adresse}", "icon-mail.png", adresse, f"E-Mail: {adresse}")] if adresse else []
    if telefon:
        zeilen.append((f"tel:{tel}", "icon-phone.png", telefon, f"Telefon: {telefon}"))
    if web_url:
        zeilen.append((web_url, "icon-web.png", re.sub(r"^https?://(www\.)?", "", web_url).rstrip("/"), f"Web: {web_url}"))
    if insta:
        zeilen.append((f"https://instagram.com/{insta}", "icon-insta.png", f"@{insta}", f"Instagram: https://instagram.com/{insta}"))
    reihe = ('<tr><td valign="middle" style="padding:0 8px 6px 0;"><a href="{u}" style="text-decoration:none;"><img src="{b}{i}" width="18" height="18" alt="" '
             'style="display:block;border:0;"></a></td><td valign="middle" style="padding:0 0 6px 0;font-size:13px;line-height:18px;">'
             '<a href="{u}" style="color:#333333;text-decoration:none;">{t}</a></td></tr>')
    fuss = [x for x in (g("fotograf_firma"), " | ".join(x for x in (g("fotograf_strasse"), g("fotograf_plz_ort")) if x)) if x]
    html = (tpl.replace("{{BASIS}}", basis).replace("{{GRUSS}}", e(g("signatur_gruss"))).replace("{{NAME}}", e(name))
            .replace("{{ROLLE}}", e(g("signatur_rolle"))).replace("{{WEB}}", e(web_url or "#"))
            .replace("{{ZEILEN}}", "\n".join(reihe.format(u=e(u), b=basis, i=i, t=e(t)) for u, i, t, _ in zeilen))
            .replace("{{FUSS}}", "<br>".join(e(x) for x in fuss)).strip())
    text = "\n".join([g("signatur_gruss"), "", name, g("signatur_rolle"), ""] + [z[3] for z in zeilen] + ([""] + fuss if fuss else []))
    return re.sub(r"\n{3,}", "\n\n", text).strip(), html


def konto_cfg(conn, kid):
    """Zugangsdaten eines Mailkontos für postfach.py. Fehlt etwas, meldet postfach_open das verständlich."""
    k = conn.execute("SELECT * FROM mailkonten WHERE id=?", (kid,)).fetchone()
    if not k:
        raise BadRequest("Dieses Mailkonto gibt es nicht.")
    imap = (k["imap_host"] or "").strip() or re.sub(r"^smtp\.", "imap.", (k["smtp_host"] or "").strip())
    port = k["smtp_port"] or 465
    sicherheit = k["smtp_security"] or {465: "ssl", 587: "starttls"}.get(port, "starttls")
    from email.utils import formataddr
    sig_text, sig_html = signatur_teile(conn, k["adresse"]) if k["design_signatur"] != 0 else (k["signatur"] or "", "")
    return {"id": k["id"], "name": k["name"] or k["adresse"], "adresse": k["adresse"], "signatur": sig_text, "signatur_html": sig_html,
            "imap": imap if re.fullmatch(r"[A-Za-z0-9.-]{3,200}", imap or "") else "", "imap_port": k["imap_port"] or 993,
            "smtp_host": k["smtp_host"] or "", "smtp_port": port, "smtp_security": sicherheit,
            "smtp_user": (k["benutzer"] or k["adresse"] or "").strip(), "smtp_password": secret_get(conn, f"mailkonto:{k['id']}"),
            "smtp_from": formataddr((k["absender_name"], k["adresse"])) if k["absender_name"] else k["adresse"]}


def aktive_konten(conn):
    return [konto_cfg(conn, r["id"]) for r in conn.execute("SELECT id FROM mailkonten WHERE IFNULL(aktiv, 1)=1 ORDER BY sort, id")]


PF_BULK_MAX = 200    # "An jeden einzeln senden": höchstens so viele Empfänger (wie Hub 5.13)


def pf_send_einzeln(sender, rcpts, subject, text, html, user):
    """An jeden Empfänger eine eigene Mail, nacheinander mit kurzer Pause (Versandgrenzen der Anbieter), Kopien unter Gesendet,
    am Ende Protokoll und Push. Läuft ab 6 Empfängern im Hintergrund."""
    import imaplib
    ok, failed, raws = 0, [], []
    for a in rcpts:
        o = {}
        if pfm.send_mail(sender, a, subject, text, out=o, html=html):
            failed.append(a)
        else:
            ok += 1
            raws.append(o.get("raw"))
        if len(rcpts) > 1:
            time.sleep(1)
    with contextlib.suppress(Exception):
        box = pfm.postfach_open(sender)[0]
        try:
            sent = pfm.pf_role_folder(box, "sent")
            for raw in raws if sent else []:
                if raw:
                    box.append(imap_quote(sent), "(\\Seen)", imaplib.Time2Internaldate(time.time()), raw)
        finally:
            with contextlib.suppress(Exception):
                box.logout()
    with db() as conn:
        audit(conn, user, "Mail gesendet", "postfach", sender["id"], subject[:100],
              {"An": f"{ok} von {len(rcpts)} einzeln" + (f", nicht verschickt: {', '.join(failed[:10])}" if failed else ""), "Von": sender["adresse"]})
    if len(rcpts) > 5:
        send_push_async("Einzelversand fertig", f"{subject[:60]}: {ok} von {len(rcpts)} Mails raus" + (f", {len(failed)} fehlgeschlagen" if failed else ""),
                        "/#/mail", "einzeln")
    return ok, failed


def pf_mark_handled(kid, uid, aktion):
    """Neue Mail als erledigt markieren; die Push-Meldung auf den Geräten wird ersetzt und schließt sich."""
    with db() as conn:
        row = conn.execute("SELECT * FROM mail_eingang WHERE konto_id=? AND uid=? AND status='neu'", (kid, int(uid))).fetchone()
        if not row:
            return False
        conn.execute("UPDATE mail_eingang SET status='erledigt', aktion=?, erledigt_am=? WHERE id=?", (aktion, now_iso(), row["id"]))
    send_push_async(f"Erledigt: {row['betreff'][:80]}", f"Die Mail wurde {aktion}.", "/#/mail", f"mail-{row['id']}", "done")
    return True


def pf_poll(cfg):
    """Neue ungelesene Mails im Posteingang eines Kontos melden (wie pf_poll im Hub). Erster Lauf: nur den Stand merken."""
    from email import policy
    from email.parser import BytesHeaderParser
    kid = cfg["id"]
    m = pfm.postfach_open(cfg)[0]
    neu, fertig = [], []
    try:
        m.select("INBOX", readonly=True)
        uv = (m.untagged_responses.get("UIDVALIDITY") or [b""])[0]
        uv = uv.decode() if isinstance(uv, bytes) else str(uv)
        with db() as conn:
            last = int(secret_get(conn, f"pf:{kid}:last_uid") or 0)
            known_uv = secret_get(conn, f"pf:{kid}:uidvalidity") or ""
        typ, data = m.uid("SEARCH", None, "ALL")
        uids = [int(x) for x in (data[0] or b"").split()]
        if not known_uv or known_uv != uv:   # erster Lauf oder Postfach neu aufgebaut: nichts Altes melden
            with db() as conn:
                secret_set(conn, f"pf:{kid}:uidvalidity", uv)
                secret_set(conn, f"pf:{kid}:last_uid", str(max(uids or [0])))
            return 0
        frisch = [u for u in uids if u > last]
        if frisch:
            typ, data = m.uid("FETCH", ",".join(map(str, frisch[-50:])), "(UID FLAGS BODY.PEEK[HEADER.FIELDS (FROM SUBJECT MESSAGE-ID)])")
            for x in data or []:
                if not isinstance(x, tuple):
                    continue
                um = re.search(rb"UID (\d+)", x[0])
                if not um or b"\\Seen" in x[0]:
                    continue
                h = BytesHeaderParser(policy=policy.compat32).parsebytes(x[1])
                neu.append((int(um.group(1)), pf_head(h.get("Subject")) or "(ohne Betreff)", pf_head(h.get("From")), (h.get("Message-ID") or "")[:300]))
            with db() as conn:
                secret_set(conn, f"pf:{kid}:last_uid", str(max(frisch)))
        with db() as conn:
            offen = conn.execute("SELECT * FROM mail_eingang WHERE konto_id=? AND status='neu' AND uidvalidity=?", (kid, int(uv or 0))).fetchall()
        if offen:   # außerhalb beantwortet oder verschwunden zählt als erledigt
            typ, data = m.uid("FETCH", ",".join(str(r["uid"]) for r in offen), "(UID FLAGS)")
            flags = {}
            for x in data or []:
                line = x[0] if isinstance(x, tuple) else x
                if isinstance(line, bytes):
                    um = re.search(rb"UID (\d+)", line)
                    if um:
                        flags[int(um.group(1))] = line
            for r in offen:
                f = flags.get(r["uid"])
                if f is None:
                    fertig.append((r["uid"], "gelöscht oder verschoben"))
                elif b"\\Answered" in f:
                    fertig.append((r["uid"], "beantwortet"))
    finally:
        with contextlib.suppress(Exception):
            m.logout()
    ids = {}
    with db() as conn:
        for uid, betreff, absender, mid in neu:
            ids[uid] = conn.execute("INSERT INTO mail_eingang (konto_id, uidvalidity, uid, message_id, betreff, absender, status, erkannt_am) "
                                    "VALUES (?, ?, ?, ?, ?, ?, 'neu', ?)", (kid, int(uv or 0), uid, mid, betreff[:250], absender[:250], now_iso())).lastrowid
    if len(neu) <= 3:
        for uid, betreff, absender, _ in neu:
            send_push(f"Neue Mail: {betreff[:80]}", f"von {pf_name(absender)} an {cfg['adresse']}", f"/#/mail/{kid}/m/INBOX/{uid}", f"mail-{ids[uid]}")
    else:
        send_push(f"{len(neu)} neue Mails an {cfg['adresse']}", ", ".join(b[:40] for _, b, *_ in neu[:3]) + " ...", f"/#/mail/{kid}", "mail-sammel")
    for uid, aktion in fertig:
        pf_mark_handled(kid, uid, aktion)
    return len(neu)


PF_LETZTER = {"zeit": 0}


def pf_poll_alle():
    if time.time() - PF_LETZTER["zeit"] < PF_POLL_SEKUNDEN:
        return
    PF_LETZTER["zeit"] = time.time()
    with db() as conn:
        konten = [k for k in aktive_konten(conn) if k["smtp_password"] and k["imap"]]
    for cfg in konten:
        try:
            pf_poll(cfg)
        except Exception as e:  # noqa: ein Konto mit Fehler hält die anderen nicht auf
            print(f"Postfach-Abruf {cfg['adresse']}:", repr(e)[:200])
            if not isinstance(e, (pfm.PostfachError, OSError)):   # Netz- und Anmeldefehler des Mailservers sind keine Programmfehler
                record_error(e, quelle="Postfach-Abruf")


PF_STATUS = {"zeit": 0, "daten": None}
PF_STATUS_LOCK = threading.Lock()


def pf_status():
    """Ungelesene Mails je Konto (für die Zahl im Menü), höchstens jede Minute frisch vom Server."""
    with PF_STATUS_LOCK:
        if PF_STATUS["daten"] is not None and time.time() - PF_STATUS["zeit"] < 60:
            return PF_STATUS["daten"]
    with db() as conn:
        konten = aktive_konten(conn)
    out = []
    for cfg in konten:
        try:
            out.append({"id": cfg["id"], "name": cfg["name"], "adresse": cfg["adresse"], "unseen": pfm.pf_unseen(cfg), "fehler": ""})
        except Exception as e:  # noqa
            out.append({"id": cfg["id"], "name": cfg["name"], "adresse": cfg["adresse"], "unseen": 0, "fehler": str(e)[:200]})
    daten = {"unseen": sum(k["unseen"] for k in out), "konten": out}
    with PF_STATUS_LOCK:
        PF_STATUS.update(zeit=time.time(), daten=daten)
    return daten


def kunde_zur_adresse(conn, absender):
    """Passt die Absenderadresse zu einem Kontakt, gehört die Mail zu dessen Kunden."""
    from email.utils import parseaddr
    adr = parseaddr(absender or "")[1].strip().lower()
    if not adr:
        return None
    r = conn.execute("SELECT c.id AS kontakt_id, c.name AS kontakt, k.id AS kunde_id, k.name AS kunde FROM kontakte c JOIN kunden k ON k.id = c.kunde_id "
                     "WHERE lower(trim(c.email))=? ORDER BY k.archiviert, c.id LIMIT 1", (adr,)).fetchone()
    return row_dict(r) if r else None


# ---------------------------------------------------------------------------
# Phase 10: Ausgaben, Übersicht im Aufbau einer EÜR, Monatssperre, Export. Vorbereitung für Finom und die Steuerberatung,
# ausdrücklich keine amtliche Buchhaltung und keine Abgabe ans Finanzamt.
# ---------------------------------------------------------------------------
def monat_gesperrt(conn, iso_datum):
    return bool(iso_datum) and bool(conn.execute("SELECT 1 FROM monats_sperren WHERE monat=?", (str(iso_datum)[:7],)).fetchone())


def sperre_betroffen(table, r):
    """Datum, das für die Sperre zählt: Ausgaben nach Belegdatum, Einnahmen nach Zahldatum (nur bezahlte)."""
    if not r:
        return None
    if table in ("ausgaben", "fahrten"):
        return r.get("datum") if isinstance(r, dict) else r["datum"]
    if table == "zahlungen":
        d = r if isinstance(r, dict) else row_dict(r)
        return d.get("zahldatum") if d.get("status") == "Bezahlt" else None
    return None


def sperre_pruefen(conn, table, old, row, data):
    """Änderungen in gesperrten Monaten nur mit Grund. Rückgabe: der Grund (für das Protokoll) oder ""."""
    if table not in ("ausgaben", "zahlungen", "fahrten"):
        return ""
    betroffen = [d for d in (sperre_betroffen(table, old), sperre_betroffen(table, row)) if d and monat_gesperrt(conn, d)]
    if not betroffen:
        return ""
    if old is not None and row is not None and table == "zahlungen":
        # reine Finom-Häkchen und Notizen ändern nichts an den Zahlen
        kern = ("betrag_cent", "status", "zahldatum")
        if all(str(old[k] if old[k] is not None else "") == str(row.get(k) if row.get(k) is not None else "") for k in kern):
            return ""
    grund = str((data or {}).get("sperr_grund") or "").strip()[:300]
    if not grund:
        d = betroffen[0]
        raise BadRequest(f"Der Monat {d[5:7]}.{d[:4]} ist gesperrt. "
                         "Änderungen nur mit Grund, er steht dann im Protokoll.")
    return grund


def euer(conn, jahr):
    """Übersicht im Aufbau einer EÜR je Monat (Cent). Einnahmen: bezahlte Zahlungen nach Zahldatum. Ausgaben nach Belegdatum,
    Anlagegüter getrennt, weil die Abschreibung die Steuerberatung festlegt. Ergebnis = Einnahmen minus Ausgaben ohne Anlagegüter."""
    j = str(jahr)
    ein = [0] * 12
    for r in conn.execute("SELECT zahldatum, betrag_cent FROM zahlungen WHERE status='Bezahlt' AND substr(zahldatum, 1, 4)=?", (j,)):
        ein[int(r["zahldatum"][5:7]) - 1] += r["betrag_cent"] or 0
    aus, anlage, kat = [0] * 12, [0] * 12, {}
    namen = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM ausgaben_kategorien")}
    for r in conn.execute("SELECT datum, betrag_cent, kategorie_id, anlagegut FROM ausgaben WHERE substr(datum, 1, 4)=? AND betrag_cent IS NOT NULL", (j,)):
        mo = int(r["datum"][5:7]) - 1
        if r["anlagegut"]:
            anlage[mo] += r["betrag_cent"]
            continue
        aus[mo] += r["betrag_cent"]
        name = namen.get(r["kategorie_id"], "ohne Kategorie")
        kat.setdefault(name, [0] * 12)[mo] += r["betrag_cent"]
    gesperrt = {r[0] for r in conn.execute("SELECT monat FROM monats_sperren WHERE monat LIKE ?", (j + "-%",))}
    return {"jahr": int(jahr), "einnahmen": ein, "ausgaben": aus, "anlagegueter": anlage, "ergebnis": [e - a for e, a in zip(ein, aus)],
            "kategorien": sorted(([k, v, sum(v)] for k, v in kat.items()), key=lambda x: -x[2]),
            "summe": {"einnahmen": sum(ein), "ausgaben": sum(aus), "anlagegueter": sum(anlage), "ergebnis": sum(ein) - sum(aus)},
            "gesperrt": sorted(gesperrt),
            "unvollstaendig": conn.execute("SELECT COUNT(*) FROM ausgaben WHERE IFNULL(datum, '')='' OR betrag_cent IS NULL").fetchone()[0]}


def betrag_csv(cent):
    return "" if cent is None else eur_text(cent).replace(" €", "").replace(".", "")


def csv_text(kopf, zeilen):
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(kopf)
    for z in zeilen:
        w.writerow([csv_zelle(x) for x in z])
    return "﻿" + buf.getvalue()


def export_einnahmen(conn, von, bis):
    rows = conn.execute("SELECT z.*, a.begegnung, a.datum, k.name AS kunde, c.name AS zahler FROM zahlungen z JOIN auftraege a ON a.id = z.auftrag_id "
                        "LEFT JOIN kunden k ON k.id = a.kunde_id LEFT JOIN kontakte c ON c.id = z.zahler_id "
                        "WHERE z.status='Bezahlt' AND z.zahldatum >= ? AND z.zahldatum <= ? ORDER BY z.zahldatum, z.id", (von, bis))
    return csv_text(["Zahldatum", "Kunde", "Auftrag", "Datum Auftrag", "Art", "Zahler", "Zahlart", "Betrag", "Finom-Rechnung"],
                    [(datum_text(r["zahldatum"]), r["kunde"], r["begegnung"], datum_text(r["datum"]), r["art"], r["zahler"], r["zahlart"],
                      betrag_csv(r["betrag_cent"]), r["finom_rechnungsnr"]) for r in rows])


def beleg_name(r):
    """Verständlicher Dateiname im ZIP: 2026-11-03_Lieferant_12,34_ID.pdf"""
    teil = re.sub(r"[^\w.,-]+", "-", (r["lieferant"] or "ohne-Lieferant"), flags=re.U).strip("-")[:40] or "Beleg"
    endung = Path(r["datei"]).suffix
    return f"{r['datum'] or 'ohne-Datum'}_{teil}_{betrag_csv(r['betrag_cent']) or 'ohne-Betrag'}_{r['id']}{endung}"


def export_ausgaben(conn, von, bis):
    namen = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM ausgaben_kategorien")}
    rows = conn.execute("SELECT * FROM ausgaben WHERE datum >= ? AND datum <= ? ORDER BY datum, id", (von, bis))
    return csv_text(["Datum", "Lieferant", "Kategorie", "Betrag brutto", "Steuersatz %", "Steuerbetrag", "Zahlart", "Anlagegut", "Auftrag", "Notiz", "Beleg"],
                    [(datum_text(r["datum"]), r["lieferant"], namen.get(r["kategorie_id"], ""), betrag_csv(r["betrag_cent"]),
                      "" if r["steuersatz"] is None else r["steuersatz"], betrag_csv(r["steuer_cent"]), r["zahlart"], "ja" if r["anlagegut"] else "",
                      r["auftrag_id"] or "", r["notiz"], beleg_name(r) if r["datei"] else "") for r in rows])


def export_belege_zip(conn, von, bis):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for r in conn.execute("SELECT * FROM ausgaben WHERE datum >= ? AND datum <= ? AND IFNULL(datei, '') != '' ORDER BY datum, id", (von, bis)):
            pfad = UPLOADS / r["datei"]
            if pfad.is_file():
                z.write(pfad, beleg_name(r))
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Phase 11: Fahrtenbuch. Maßgeblich ist der Kilometerstand vom Tacho; GPS und Import sind Vorschlag und Kontrolle.
# Ob das Finanzamt das Fahrtenbuch anerkennt, entscheidet am Ende das Finanzamt.
# ---------------------------------------------------------------------------
GPS_MAX_UNGENAU_M = 50      # schlechtere Punkte werden verworfen
GPS_LUECKE_S = 60           # mehr als 60 Sekunden ohne Punkt: Lücke (Bildschirm aus, andere App vorne)


def entfernung_m(a, b):
    """Luftlinie zwischen zwei Punkten (lat, lon) in Metern (Haversine, Erdradius 6371 km)."""
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(h))


def gps_strecke(punkte):
    """punkte: [(zeit ISO, lat, lon)] zeitlich sortiert. Rückgabe: (Meter, Lücken [{von, bis, sekunden}])."""
    meter, luecken = 0.0, []
    for p0, p1 in zip(punkte, punkte[1:]):
        meter += entfernung_m(p0[1:3], p1[1:3])
        sek = (datetime.fromisoformat(p1[0]) - datetime.fromisoformat(p0[0])).total_seconds()
        if sek > GPS_LUECKE_S:
            luecken.append({"von": p0[0], "bis": p1[0], "sekunden": int(sek)})
    return int(round(meter)), luecken


def km_pruefung(conn, fahrzeug_id):
    """Lückenlose Kilometerfolge: Beginn jeder Fahrt = Ende der vorherigen (erste: Anfangsstand des Fahrzeugs)."""
    fz = conn.execute("SELECT km_start FROM fahrzeuge WHERE id=?", (fahrzeug_id,)).fetchone()
    vorher = fz["km_start"] if fz else None
    out = []
    for f in conn.execute("SELECT id, datum, beginn, km_start, km_ende FROM fahrten WHERE fahrzeug_id=? AND art != 'storniert' "
                          "ORDER BY datum, IFNULL(beginn, ''), id", (fahrzeug_id,)):
        if f["km_start"] is not None and vorher is not None and f["km_start"] != vorher:
            out.append({"fahrt_id": f["id"], "datum": f["datum"], "erwartet": vorher, "ist": f["km_start"],
                        "art": "Lücke" if f["km_start"] > vorher else "Überschneidung"})
        if f["km_ende"] is not None:
            vorher = f["km_ende"]
    return out


def fahrten_auswertung(conn, jahr, fahrzeug_id):
    km = {a: 0 for a in FAHRT_ARTEN if a != "storniert"}
    offen = 0
    for f in conn.execute("SELECT art, km_start, km_ende FROM fahrten WHERE fahrzeug_id=? AND substr(datum, 1, 4)=? AND art != 'storniert'",
                          (fahrzeug_id, str(jahr))):
        if f["km_start"] is None or f["km_ende"] is None:
            offen += 1
            continue
        km[f["art"]] = km.get(f["art"], 0) + f["km_ende"] - f["km_start"]
    gesamt = sum(km.values())
    return {"jahr": int(jahr), "km": km, "gesamt": gesamt, "unvollstaendig": offen,
            "anteil": {a: (round(v * 1000 / gesamt) / 10 if gesamt else 0) for a, v in km.items()}}


def fahrt_vorschlaege(conn, tag):
    """Aufträge mit Ort und Kilometern der letzten 60 Tage, zu denen es noch keine Fahrt gibt."""
    seit = (date.fromisoformat(tag) - timedelta(days=60)).isoformat()
    return [row_dict(r) for r in conn.execute(
        "SELECT a.id AS auftrag_id, a.datum, a.uhrzeit, a.ort, a.km, a.begegnung, a.kunde_id, k.name AS kunde FROM auftraege a "
        "LEFT JOIN kunden k ON k.id = a.kunde_id WHERE a.datum >= ? AND a.datum <= ? AND IFNULL(a.km, 0) > 0 AND a.status != 'Abgesagt' "
        "AND IFNULL(a.archiviert, 0)=0 AND NOT EXISTS (SELECT 1 FROM fahrten f WHERE f.auftrag_id = a.id) ORDER BY a.datum DESC", (seit, tag))]


def export_fahrten(conn, von, bis):
    fz = {r["id"]: f"{r['name']} {r['kennzeichen'] or ''}".strip() for r in conn.execute("SELECT * FROM fahrzeuge")}
    anz = {r[0]: r[1] for r in conn.execute("SELECT fahrt_id, COUNT(*) FROM fahrt_aenderungen GROUP BY fahrt_id")}
    rows = conn.execute("SELECT * FROM fahrten WHERE datum >= ? AND datum <= ? ORDER BY fahrzeug_id, datum, IFNULL(beginn, ''), id", (von, bis))
    return csv_text(["Fahrzeug", "Datum", "Beginn", "Ende", "km Beginn", "km Ende", "km", "Start", "Ziel", "Zweck", "Geschäftspartner", "Art",
                     "Umweg-Begründung", "Quelle", "GPS-Strecke km", "Erfasst am", "Änderungen"],
                    [(fz.get(r["fahrzeug_id"], ""), datum_text(r["datum"]), r["beginn"], r["ende"], r["km_start"], r["km_ende"],
                      (r["km_ende"] - r["km_start"]) if r["km_start"] is not None and r["km_ende"] is not None else "",
                      r["start_ort"], r["ziel_ort"], r["zweck"], r["partner"], r["art"], r["umweg_grund"], r["quelle"],
                      f"{r['strecke_m'] / 1000:.1f}".replace(".", ",") if r["strecke_m"] else "", r["erfasst_am"], anz.get(r["id"], 0)) for r in rows])


# Import (zum Beispiel Driversnote): CSV hochladen, Spalten zuordnen, Dubletten erkennen.
# shortcut: nur CSV, kein Excel. Das genaue Format wird mit einer echten Export-Datei festgelegt; bei Excel als CSV speichern.
IMPORT_FELDER = ("datum", "beginn", "ende", "km_start", "km_ende", "strecke_km", "start_ort", "ziel_ort", "zweck", "partner", "art")
DATUMSFORMATE = {"TT.MM.JJJJ": "%d.%m.%Y", "JJJJ-MM-TT": "%Y-%m-%d", "TT/MM/JJJJ": "%d/%m/%Y", "MM/TT/JJJJ": "%m/%d/%Y"}


def import_csv_lesen(raw):
    for enc in ("utf-8-sig", "cp1252"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    try:
        dialekt = csv.Sniffer().sniff(text[:5000], delimiters=";,\t")
    except csv.Error:
        dialekt = csv.excel
    zeilen = [z for z in csv.reader(io.StringIO(text), dialekt) if any(x.strip() for x in z)]
    if len(zeilen) < 2:
        raise BadRequest("Die Datei enthält keine Fahrten (erwartet: Kopfzeile und mindestens eine Zeile).")
    return zeilen[0], zeilen[1:]


def zahl(v):
    v = str(v or "").strip().replace(" ", "")
    if not v:
        return None
    if "," in v and "." in v:   # 12.345,6 oder 12,345.6
        v = v.replace(".", "").replace(",", ".") if v.rfind(",") > v.rfind(".") else v.replace(",", "")
    else:
        v = v.replace(",", ".")
    return float(v)


def import_zeile(z, zuordnung, fmt):
    def feld(k):
        i = zuordnung.get(k)
        return z[i].strip() if isinstance(i, int) and 0 <= i < len(z) else ""
    d = datetime.strptime(feld("datum")[:10], DATUMSFORMATE[fmt]).date().isoformat()
    out = {"datum": d}
    for k in ("beginn", "ende"):
        m = re.search(r"(\d{1,2}):(\d{2})", feld(k))
        out[k] = f"{int(m.group(1)):02d}:{m.group(2)}" if m else ""
    for k in ("km_start", "km_ende"):
        v = zahl(feld(k))
        out[k] = int(round(v)) if v is not None else None
    s_ = zahl(feld("strecke_km"))
    out["strecke_m"] = int(round(s_ * 1000)) if s_ is not None else None
    for k in ("start_ort", "ziel_ort", "zweck", "partner"):
        out[k] = feld(k)[:300]
    a = feld("art").lower()
    out["art"] = "privat" if a.startswith(("priv", "personal")) else "Wohnung und Arbeitsstätte" if ("arbeit" in a or "commut" in a) else "betrieblich"
    return out


def import_fahrten(conn, fahrzeug_id, raw, name, zuordnung, fmt, user):
    if fmt not in DATUMSFORMATE:
        raise BadRequest("Unbekanntes Datumsformat.")
    if not isinstance(zuordnung, dict) or not isinstance(zuordnung.get("datum"), int):
        raise BadRequest("Bitte mindestens die Spalte für das Datum zuordnen.")
    if not conn.execute("SELECT 1 FROM fahrzeuge WHERE id=?", (fahrzeug_id,)).fetchone():
        raise BadRequest("Bitte ein Fahrzeug wählen.")
    kopf, zeilen = import_csv_lesen(raw)
    fname = secrets.token_hex(16) + ".csv"   # Original aufbewahren
    (UPLOADS / fname).write_bytes(raw)
    angelegt, dubletten, fehler = 0, 0, []
    for nr, z in enumerate(zeilen, 2):
        try:
            f = import_zeile(z, zuordnung, fmt)
        except (ValueError, KeyError) as e:
            fehler.append(f"Zeile {nr}: {e}")
            continue
        if conn.execute("SELECT 1 FROM fahrten WHERE fahrzeug_id=? AND datum=? AND IFNULL(beginn, '')=? AND "
                        "(IFNULL(km_start, -1)=IFNULL(?, -1) AND IFNULL(ziel_ort, '')=?) AND art != 'storniert'",
                        (fahrzeug_id, f["datum"], f["beginn"], f["km_start"], f["ziel_ort"])).fetchone():
            dubletten += 1
            continue
        try:
            speichern(conn, "fahrten", {**f, "fahrzeug_id": fahrzeug_id, "quelle": "Driversnote"}, None, user,
                      fest={"import_datei": f"{fname}|{name[:100]}", "strecke_m": f["strecke_m"]})
            angelegt += 1
        except BadRequest as e:
            fehler.append(f"Zeile {nr}: {e}")
    audit(conn, user, "Fahrten importiert", "fahrten", None, name[:100], {"angelegt": angelegt, "Dubletten": dubletten, "Fehler": len(fehler)})
    return {"angelegt": angelegt, "dubletten": dubletten, "fehler": fehler[:50], "spalten": kopf}


# ---------------------------------------------------------------------------
# Digitale Verträge: aus einer Vorlage je Kunde vorbereiten, auf dem Tablet unterschreiben, als PDF unter Verträge ablegen.
# Unterschrieben wird mit Stift auf dem Tablet (einfache elektronische Signatur). Danach ist nichts mehr änderbar;
# die Prüfsumme (SHA-256) über Text, Eingaben und Unterschriftsbilder steht im PDF und lässt sich jederzeit nachrechnen.
# ---------------------------------------------------------------------------
UNTERSCHRIFT_MAX = 1536 * 1024


def werte_normal(roh):
    """Eingaben eines Vertrags: {"felder": {Name: Text}, "haken": {Nr: bool}}, alles andere fliegt raus."""
    if isinstance(roh, str):
        try:
            roh = json.loads(roh or "{}")
        except ValueError:
            roh = {}
    roh = roh if isinstance(roh, dict) else {}
    f = roh.get("felder") if isinstance(roh.get("felder"), dict) else {}
    h = roh.get("haken") if isinstance(roh.get("haken"), dict) else {}
    return {"felder": {str(k)[:80]: str(v)[:2000] for k, v in f.items() if v is not None and str(v).strip() != ""},
            "haken": {str(k)[:6]: bool(v) for k, v in h.items() if str(k).isdigit()}}


def auto_werte(conn, kunde_id, kontakt_id, auftrag_id, person_id=None):
    """Was das Tool selbst ausfüllen kann: Fotograf (Einstellungen), Kunde, Kontakt, Auftrag, heutiges Datum."""
    g = lambda k: get_setting(conn, k)  # noqa: E731
    out = {"Fotograf Name": g("fotograf_name"), "Fotograf Firma": g("fotograf_firma"), "Fotograf Straße": g("fotograf_strasse"),
           "Fotograf PLZ Ort": g("fotograf_plz_ort"), "Fotograf E-Mail": g("fotograf_email"), "Fotograf Telefon": g("fotograf_telefon"),
           "Fotograf Weblink": g("fotograf_weblink"), "Heute": datum_text(heute())}
    k = conn.execute("SELECT * FROM kunden WHERE id=?", (kunde_id,)).fetchone()
    c = conn.execute("SELECT * FROM kontakte WHERE id=?", (kontakt_id,)).fetchone() if kontakt_id else \
        conn.execute("SELECT * FROM kontakte WHERE kunde_id=? AND IFNULL(anonymisiert, 0)=0 ORDER BY id LIMIT 1", (kunde_id,)).fetchone()
    if c:
        out.update({"Ansprechpartner": c["name"] or "", "Kunde E-Mail": c["email"] or "", "Kunde Telefon": c["telefon"] or ""})
    if k:   # Anschrift und Kontakt des Kunden; eigene Mail und Telefon des Kunden gehen vor die der Ansprechperson
        out["Kunde"] = k["name"]
        if k["ansprechpartner"]:
            out["Ansprechpartner"] = k["ansprechpartner"]
        strasse = " ".join(x for x in (k["strasse"], k["hausnummer"]) if x)
        out.update({x: y for x, y in {"Straße + Hausnummer": strasse, "PLZ": k["plz"], "Wohnort": k["ort"], "Sitz": k["ort"],
                                       "PLZ Ort": " ".join(z for z in (k["plz"], k["ort"]) if z), "Land": k["land"], "Weblink": k["website"],
                                       "Kunde E-Mail": k["email"], "Kunde Telefon": k["telefon"], "Geburtsdatum": datum_text(k["geburtsdatum"]),
                                       "Vertreten durch": k["vertreten_durch"]}.items() if y})
        if k["typ"] == "Einzelperson":
            out["Name, Vorname"] = ", ".join(x for x in (k["nachname"], k["vorname"]) if x) or k["name"]
    a = conn.execute("SELECT * FROM auftraege WHERE id=?", (auftrag_id,)).fetchone() if auftrag_id else None
    if a:
        out.update({"Datum": datum_text(a["datum"]), "Ort": a["ort"] or "", "Uhrzeit": a["uhrzeit"] or "",
                    "Betrag": eur_text(a["betrag_cent"]).replace(" €", ""), "Name der Veranstaltung": a["begegnung"] or ""})
    pe = conn.execute("SELECT * FROM shooting_personen WHERE id=?", (person_id,)).fetchone() if person_id else None
    if pe:   # Vertrag für eine bestimmte Person: ihre Angaben statt der des Kunden
        out.update({"Name, Vorname": pe["name"], "Kunde E-Mail": pe["email"] or "", "Kunde Telefon": pe["telefon"] or "",
                    "Abteilung / Funktion": pe["funktion"] or ""})
    return {k: v for k, v in out.items() if v}


def vertrag_vorbereiten(conn, table, vals, old):
    if table == "vertragsvorlagen":
        if old and "text" in vals and (vals["text"] or "") != (old["text"] or ""):
            vals["version"] = (old["version"] or 1) + 1
        return
    if old and old["status"] != "Entwurf":
        raise BadRequest("Dieser Vertrag ist unterschrieben und lässt sich nicht mehr ändern.")
    if "werte" in vals:
        vals["werte"] = json.dumps(werte_normal(vals["werte"]), ensure_ascii=False)
    if old:
        for k in ("vorlage_id",):
            vals.pop(k, None)
        return
    v = conn.execute("SELECT * FROM vertragsvorlagen WHERE id=?", (vals.get("vorlage_id"),)).fetchone()
    if not v:
        raise BadRequest("Bitte eine Vorlage wählen.")
    vals["text"] = vals.get("text") or v["text"]
    vals["vorlage_version"] = v["version"]
    vals["titel"] = vals.get("titel") or v["name"]
    vals["status"] = "Entwurf"
    w = werte_normal(vals.get("werte"))
    namen = vd.felder(vd.parse(vals["text"]))
    w["felder"] = {**{k: x for k, x in auto_werte(conn, vals.get("kunde_id"), vals.get("kontakt_id"), vals.get("auftrag_id"),
                                                    vals.get("person_id")).items() if k in namen},
                   **w["felder"]}
    vals["werte"] = json.dumps(w, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Shooting-Planung: je Shooting-Art die nötigen Verträge, dazu je Person in einer Rolle ein eigener Vertrag
# ---------------------------------------------------------------------------
SHOOTING_ARTEN = {
    "Portrait-Shooting": {"vertraege": ["Shootingvertrag", "Datenschutzinformation"],
                          "personen": {"Model": "Model-Release", "Location-Eigentümer": "Property-Release"}},
    "Event": {"vertraege": ["Eventshooting", "Datenschutzinformation"],
              "personen": {"Model": "Model-Release", "Location-Eigentümer": "Property-Release"}},
    "TFP-Shooting": {"vertraege": ["Datenschutzinformation"],
                     "personen": {"Model": "TFP-Vertrag", "Location-Eigentümer": "Property-Release"}},
    "Firmenshooting": {"vertraege": ["Firmenshooting", "Datenschutzinformation"],
                       "personen": {"Mitarbeitende": "Einwilligung Mitarbeitende", "Location-Eigentümer": "Property-Release"}},
    "Sport / Verein": {"vertraege": ["Einwilligungs- und Nutzungsvereinbarung"], "personen": {"Model": "Model-Release"}},
    "Sponsoring": {"vertraege": ["Sponsoring"], "personen": {}},
}
PERSONEN_ROLLEN = ("Model", "Mitarbeitende", "Location-Eigentümer", "Ansprechpartner", "Gast", "Begleitperson")
PACKLISTE_VORSCHLAG = ["Kamera-Bodys", "Objektive", "Akkus geladen", "Speicherkarten leer und formatiert", "Blitz und Ersatzakkus",
                       "Ladegerät", "Reinigungstuch", "Tablet mit Stift für die Verträge"]   # Vorschlag, in den Einstellungen je Art änderbar


def packlisten(conn):
    try:
        gespeichert = json.loads(get_setting(conn, "packlisten") or "{}")
    except ValueError:
        gespeichert = {}
    return {art: gespeichert.get(art, PACKLISTE_VORSCHLAG) for art in SHOOTING_ARTEN}


def liste_normal(roh, mit_zeit=False, max_n=300):
    out = []
    for x in (roh if isinstance(roh, list) else [])[:max_n]:
        if not isinstance(x, dict) or not str(x.get("text") or "").strip():
            continue
        e = {"text": str(x["text"]).strip()[:300]}
        if mit_zeit:
            z = str(x.get("zeit") or "").strip()
            e["zeit"] = z if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", z) else ""
        else:
            e["erledigt"] = bool(x.get("erledigt"))
        out.append(e)
    return out


def shooting_plan(conn, a):
    """Plan zum Auftrag, beim ersten Aufruf angelegt (Art aus dem Paket geraten, Packliste aus der Vorlage)."""
    r = conn.execute("SELECT * FROM shootingplaene WHERE auftrag_id=?", (a["id"],)).fetchone()
    if r:
        return r
    paket = conn.execute("SELECT name FROM pakete WHERE id=?", (a["paket_id"],)).fetchone()
    art = "Sport / Verein" if paket and re.search(r"spiel|sport", paket["name"], re.I) else "Portrait-Shooting"
    pack = [{"text": t, "erledigt": False} for t in packlisten(conn)[art]]
    conn.execute("INSERT INTO shootingplaene (auftrag_id, art, treffpunkt, ablauf, motive, packliste, notizen, geaendert_am) VALUES (?, ?, ?, '[]', '[]', ?, '', ?)",
                 (a["id"], art, a["ort"] or "", json.dumps(pack, ensure_ascii=False), now_iso()))
    return conn.execute("SELECT * FROM shootingplaene WHERE auftrag_id=?", (a["id"],)).fetchone()


def vorlage_fuer(conn, art):
    return conn.execute("SELECT id, name FROM vertragsvorlagen WHERE art=? AND IFNULL(aktiv, 1)=1 ORDER BY sort, id LIMIT 1", (art,)).fetchone()


def benoetigte_vertraege(conn, a, plan):
    """Welche Verträge die Shooting-Art und die eingetragenen Personen brauchen, und was davon schon vorbereitet ist."""
    regel = SHOOTING_ARTEN.get(plan["art"], {"vertraege": [], "personen": {}})
    docs = [row_dict(r) for r in conn.execute("SELECT d.*, v.art AS vorlage_art FROM vertragsdokumente d LEFT JOIN vertragsvorlagen v ON v.id = d.vorlage_id "
                                              "WHERE d.auftrag_id=?", (a["id"],))]
    out = []

    def eintrag(art, person=None):
        v = vorlage_fuer(conn, art)
        d = next((x for x in docs if x["vorlage_art"] == art and x["person_id"] == (person["id"] if person else None)), None)
        out.append({"art": art, "vorlage_id": v["id"] if v else None, "vorlage_name": v["name"] if v else "", "person_id": person["id"] if person else None,
                    "person_name": person["name"] if person else "", "doc_id": d["id"] if d else None, "status": d["status"] if d else ""})
    for art in regel["vertraege"]:
        eintrag(art)
    for pe in conn.execute("SELECT * FROM shooting_personen WHERE auftrag_id=? ORDER BY rolle, name, id", (a["id"],)):
        if pe["rolle"] in regel["personen"]:
            eintrag(regel["personen"][pe["rolle"]], pe)
    return out


def fotograf_unterschrift(conn):
    """Hinterlegte Unterschrift von Silas als JPEG-Bytes oder None."""
    f = get_setting(conn, "fotograf_unterschrift")
    return (UPLOADS / f).read_bytes() if f and re.fullmatch(r"[0-9a-f]{32}\.jpg", f) and (UPLOADS / f).is_file() else None


def jpeg_aus_dataurl(roh):
    m = re.match(r"^data:image/jpeg;base64,(.+)$", str(roh or ""), re.S)
    if not m:
        raise BadRequest("Unterschrift fehlt oder ist kein Bild.")
    try:
        b = base64.b64decode(m.group(1), validate=True)
        vd.jpeg_info(b)
    except ValueError:
        raise BadRequest("Unterschrift ist kein gültiges Bild.")
    if len(b) > UNTERSCHRIFT_MAX:
        raise BadRequest("Das Bild der Unterschrift ist zu groß.")
    return b


def vertrag_pruefsumme(text, werte, sigs, abgeschlossen_am):
    daten = {"text": text, "werte": werte, "abgeschlossen_am": abgeschlossen_am,
             "unterschriften": [{k: x[k] for k in ("rolle", "name", "ort", "zeit", "sha256")} for x in sigs]}
    return hashlib.sha256(json.dumps(daten, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def vertrag_abschliessen(conn, d, data, user, ip, geraet):
    """Unterschriften prüfen und speichern, PDF erzeugen, unter Verträge ablegen. Alles oder nichts (eine Transaktion)."""
    if d["status"] != "Entwurf":
        raise BadRequest("Dieser Vertrag ist schon unterschrieben.")
    werte = werte_normal(data.get("werte") if data.get("werte") is not None else d["werte"])
    d = {**row_dict(d), "text": vd.mit_konditionen(d["text"], d["konditionen"]), "konditionen": ""}
    bloecke = vd.parse(d["text"])
    eingang = data.get("unterschriften") if isinstance(data.get("unterschriften"), dict) else {}
    ort = str(data.get("ort") or "").strip()[:100]
    jetzt = datetime.now(TZ)
    zeit, zeit_text = jetzt.isoformat(timespec="seconds"), jetzt.strftime("%d.%m.%Y, %H:%M Uhr")
    sigs, pdf_sigs, neue_dateien = [], {}, []
    try:
        for u in vd.unterschriften(bloecke):
            rolle = u["rolle"]
            if vd.ist_fotograf(rolle):
                bild = fotograf_unterschrift(conn)
                if not bild:
                    raise BadRequest("Bitte zuerst deine eigene Unterschrift in den Einstellungen hinterlegen.")
                name = get_setting(conn, "fotograf_name") or "Fotograf"
            else:
                e = eingang.get(rolle) if isinstance(eingang.get(rolle), dict) else {}
                if not e.get("bild"):
                    if u["pflicht"]:
                        raise BadRequest(f"Es fehlt die Unterschrift: {rolle}.")
                    continue
                bild, name = jpeg_aus_dataurl(e["bild"]), str(e.get("name") or "").strip()[:120]
                if not name:
                    raise BadRequest(f"Bitte den Namen zur Unterschrift eingeben: {rolle}.")
            fname = secrets.token_hex(16) + ".jpg"
            (UPLOADS / fname).write_bytes(bild)
            neue_dateien.append(fname)
            sigs.append({"rolle": rolle, "name": name, "ort": ort, "zeit": zeit, "datei": fname, "sha256": hashlib.sha256(bild).hexdigest()})
            pdf_sigs[rolle] = {"name": name, "ort": ort, "zeit_text": zeit_text, "bild": bild}
        pruef = vertrag_pruefsumme(d["text"], werte, sigs, zeit)
        kunde = conn.execute("SELECT name FROM kunden WHERE id=?", (d["kunde_id"],)).fetchone()
        v = conn.execute("SELECT name, art FROM vertragsvorlagen WHERE id=?", (d["vorlage_id"],)).fetchone()
        protokoll = [("Vertrag Nr.", d["id"]), ("Vorlage", f"{v['name'] if v else d['titel']}, Version {d['vorlage_version'] or 1}"),
                     ("Kunde", kunde["name"] if kunde else ""), ("Abgeschlossen am", zeit_text), ("Ort", ort or "nicht angegeben"),
                     ("Unterschriften", ", ".join(f"{x['rolle']}: {x['name']}" for x in sigs) or "keine"),
                     ("Gerät", geraet[:160]), ("IP-Adresse", ip),
                     ("Verfahren", "Unterschrift mit Stift auf dem Tablet im Studio-Tool (einfache elektronische Signatur)"),
                     ("Prüfsumme SHA-256", pruef)]
        logo = (VORLAGEN_DIR / "logo.jpg").read_bytes() if (VORLAGEN_DIR / "logo.jpg").is_file() else None
        pdf = vd.vertrag_pdf(d["text"], werte["felder"], werte["haken"], pdf_sigs,
                             f"{d['titel']} · Vertrag Nr. {d['id']} · Prüfsumme {pruef[:16]}", protokoll, logo)
        pdf_name = secrets.token_hex(16) + ".pdf"
        (UPLOADS / pdf_name).write_bytes(pdf)
        neue_dateien.append(pdf_name)
        anzeige = re.sub(r"[^\w .,-]+", "-", f"{d['titel']} {kunde['name'] if kunde else ''} {jetzt:%Y-%m-%d}", flags=re.U).strip()[:110] + ".pdf"
        vid = conn.execute("INSERT INTO vertraege (kunde_id, art, beginn, datei, datei_name, notizen, archiviert, erstellt_am, geaendert_am) "
                           "VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)",
                           (d["kunde_id"], (v["art"] if v and v["art"] in VERTRAG_ARTEN else "Shootingvertrag"), jetzt.date().isoformat(),
                            pdf_name, anzeige, f"Digital unterschrieben (Vertrag Nr. {d['id']}), Prüfsumme {pruef}", now_iso(), now_iso())).lastrowid
        conn.execute("UPDATE vertragsdokumente SET text=?, konditionen='', werte=?, status='Unterschrieben', unterschriften=?, pruefsumme=?, "
                     "abgeschlossen_am=?, abschluss_ip=?, abschluss_geraet=?, vertrag_id=?, geaendert_am=? WHERE id=?",
                     (d["text"], json.dumps(werte, ensure_ascii=False), json.dumps(sigs, ensure_ascii=False), pruef, zeit, ip, geraet[:300], vid,
                      now_iso(), d["id"]))
        audit(conn, user, "Vertrag unterschrieben", "vertragsdokumente", d["id"], d["titel"],
              {"Unterschriften": [f"{x['rolle']}: {x['name']}" for x in sigs], "Prüfsumme": pruef, "Gerät": geraet[:160]})
    except Exception:
        for f in neue_dateien:   # die Transaktion wird zurückgerollt, die Dateien gehen mit
            datei_loeschen(f)
        raise
    return vid


def vertrag_nachpruefen(conn, d):
    """Prüfsumme aus den gespeicherten Daten und Unterschriftsbildern neu rechnen."""
    sigs = json.loads(d["unterschriften"] or "[]")
    for x in sigs:
        p_ = UPLOADS / x["datei"]
        if not p_.is_file() or hashlib.sha256(p_.read_bytes()).hexdigest() != x["sha256"]:
            return False
    return vertrag_pruefsumme(d["text"], werte_normal(d["werte"]), sigs, d["abgeschlossen_am"]) == d["pruefsumme"]


def audit_label(table, r):
    if table == "auftraege":
        return f"{datum_text(r['datum'])} {r['begegnung'] or ''}".strip()
    if table == "zahlungen":
        return f"{r['art']} zu Auftrag {r['auftrag_id']}"
    if table == "lieferlinks":
        return f"{r['typ']}-Link zu Auftrag {r['auftrag_id']}"
    if table == "mailkonten":
        return r["adresse"] or ""
    if table == "mail_verweise":
        return r["betreff"] or r["message_id"] or ""
    if table == "fahrten":
        return f"Fahrt {datum_text(r['datum'])} {r['ziel_ort'] or ''}".strip()
    if table == "vertragsdokumente":
        return r["titel"] or "Vertrag"
    if table == "ausgaben":
        return f"{datum_text(r['datum'])} {r['lieferant'] or ''} {eur_text(r['betrag_cent']) if r['betrag_cent'] is not None else ''}".strip()
    if table == "vertraege":
        return f"{r['art']} ab {datum_text(r['beginn'])}"
    keys = r.keys()
    return next((r[k] for k in ("name", "titel") if k in keys and r[k]), "")


def speichern(conn, table, data, old, user, fest=None):
    """Eintrag anlegen (old=None) oder ändern, mit allen Regeln der Tabelle. fest: Werte, die nur der Server setzt
    (zum Beispiel die Serien-Kennung). Rückgabe: der gespeicherte Eintrag als dict."""
    cols = TABLES[table]
    now = now_iso()
    rid = old["id"] if old else None
    vals = clean_values(table, data)
    for f in SERVER_FIELDS.get(table, ()):
        vals.pop(f, None)
    vals.update(fest or {})
    if table == "zahlungen":
        zahlung_vorbereiten(conn, vals, old)
    if table in ("vertragsvorlagen", "vertragsdokumente"):
        vertrag_vorbereiten(conn, table, vals, old)
    if table == "lieferlinks":
        lieferlink_vorbereiten(conn, vals, old)
    if table == "kunden":
        kunde_vorbereiten(conn, vals, old)
    if not old:   # Vorgaben, damit die Prüfung auch beim Anlegen greift
        for k, d in (("typ", "Verein"), ("status", "Angefragt")):
            if k in cols and table in ("kunden", "auftraege") and not vals.get(k):
                vals[k] = d
    row = {**(row_dict(old) if old else {}), **vals}
    check_row(conn, table, row)
    if table == "mail_verteiler" and "adressen" in vals:
        vals["adressen"] = row["adressen"]   # von check_row bereinigt: eine Adresse je Zeile, ohne Doppelte
    grund = sperre_pruefen(conn, table, old, row, data)
    if table == "fahrten":
        if not old:
            vals["erfasst_am"] = now   # Zeitpunkt der Erfassung, steht fest
        if row.get("art") == "storniert" and (not old or old["art"] != "storniert") and not (grund or str(data.get("grund") or "").strip()):
            raise BadRequest("Eine Fahrt wird nicht gelöscht, sondern storniert. Bitte einen Grund angeben, er steht im Änderungsverlauf.")
    if table == "auftraege":
        if row.get("paket_id") and not (row.get("sportart") or "").strip():
            p = conn.execute("SELECT sportart FROM pakete WHERE id=?", (row["paket_id"],)).fetchone()
            if p and p["sportart"]:
                vals["sportart"] = row["sportart"] = p["sportart"]
        pr = auftrag_preise(conn, row, old)
        pr.pop("berechnet_cent")
        vals.update(pr)
        if not old or old["datum"] != row["datum"]:
            tage = int(get_setting(conn, "lieferfrist_tage") or 0)
            vals["lieferfrist"] = (date.fromisoformat(row["datum"]) + timedelta(days=tage)).isoformat()
    if "geaendert_am" in cols:
        vals["geaendert_am"] = now
    if old:
        if vals:
            conn.execute(f"UPDATE {table} SET {', '.join(k + '=?' for k in vals)} WHERE id=?", list(vals.values()) + [rid])
        changes = {k: [old[k], v] for k, v in vals.items()
                   if k not in AUDIT_SKIP and str(old[k] if old[k] is not None else "") != str(v if v is not None else "")}
    else:
        if "erstellt_am" in cols:
            vals["erstellt_am"] = now
        rid = conn.execute(f"INSERT INTO {table} ({', '.join(vals)}) VALUES ({', '.join('?' for _ in vals)})",
                           list(vals.values())).lastrowid
        changes = {k: v for k, v in vals.items() if k not in AUDIT_SKIP and v not in (None, "")}
    if table in ("auftraege", "zahlungen"):
        zahlung_sync(conn, rid if table == "auftraege" else row["auftrag_id"])
    if table == "aufgaben":
        if row.get("status") == "Erledigt" and (not old or old["status"] != "Erledigt"):
            conn.execute("UPDATE aufgaben SET erledigt_am=? WHERE id=?", (now, rid))
            # wiederkehrend: die nächste Aufgabe entsteht beim Erledigen, die erledigte bleibt als Verlauf
            nxt = naechstes(date.fromisoformat(row["faellig"]), row.get("wiederholung") or "") if row.get("faellig") else None
            if nxt:
                conn.execute("INSERT INTO aufgaben (titel, faellig, prioritaet, status, wiederholung, kunde_id, auftrag_id, notizen, sort, "
                             "erstellt_am, geaendert_am) VALUES (?, ?, ?, 'Offen', ?, ?, ?, ?, ?, ?, ?)",
                             (row["titel"], nxt.isoformat(), row.get("prioritaet") or "Mittel", row["wiederholung"], row.get("kunde_id"),
                              row.get("auftrag_id"), row.get("notizen"), row.get("sort") or 0, now, now))
        elif row.get("status") != "Erledigt" and old and old["status"] == "Erledigt":
            conn.execute("UPDATE aufgaben SET erledigt_am=NULL WHERE id=?", (rid,))
    if table == "auftraege" and not old:
        aufgaben_aus_vorlagen(conn, {**row, "id": rid})
    if table == "lieferlinks" and not old:   # erster Link: der Auftrag gilt als geliefert
        a = conn.execute("SELECT * FROM auftraege WHERE id=?", (row["auftrag_id"],)).fetchone()
        if a and a["status"] in ("Angefragt", "Bestätigt", "Fotografiert"):
            conn.execute("UPDATE auftraege SET status='Geliefert', geaendert_am=? WHERE id=?", (now, a["id"]))
            audit(conn, user, "geändert", "auftraege", a["id"], audit_label("auftraege", a),
                  {"status": [a["status"], "Geliefert"], "Grund": "Galerie-Link eingetragen"})
    r = conn.execute(f"SELECT * FROM {table} WHERE id=?", (rid,)).fetchone()
    if changes and grund:
        changes["Grund (gesperrter Monat)"] = grund
    if table == "fahrten" and old:   # jede Änderung mit altem und neuem Wert, bleibt sichtbar
        g = grund or str(data.get("grund") or "").strip()[:300]
        for k, v in changes.items():
            if k in TABLES["fahrten"] and isinstance(v, list):
                alt, neu = v
                conn.execute("INSERT INTO fahrt_aenderungen (fahrt_id, zeitpunkt, feld, alt, neu, grund) VALUES (?, ?, ?, ?, ?, ?)",
                             (rid, now, k, "" if alt is None else str(alt), "" if neu is None else str(neu), g))
    if changes:
        audit(conn, user, "geändert" if old else "neu", table, rid, audit_label(table, r), changes)
    out = row_dict(r)
    if table == "auftraege":
        mit_ampel(conn, [out])
    if table == "vertraege":
        mit_fristen([out])
    # Warnung bei Überschneidungen (gespeichert wird trotzdem)
    if table == "termine" and not out.get("ganztaegig"):
        b, e = termin_zeit(out)
        out["ueberschneidungen"] = ueberschneidungen(conn, b, e, ("termin", rid))
    if table == "auftraege" and out.get("uhrzeit") and out.get("status") != "Abgesagt":
        b = datetime.fromisoformat(f"{out['datum']}T{out['uhrzeit']}")
        out["ueberschneidungen"] = ueberschneidungen(conn, b, b + timedelta(minutes=ICS_DAUER_MIN), ("auftrag", rid))
    return out


def auftraege_im_zeitraum(conn, von, bis):
    rows = [row_dict(r) for r in conn.execute(
        "SELECT a.*, k.name AS kunde FROM auftraege a LEFT JOIN kunden k ON k.id = a.kunde_id "
        "WHERE IFNULL(a.archiviert, 0)=0 AND a.datum >= ? AND a.datum <= ? ORDER BY a.datum, a.uhrzeit, a.id", (von, bis))]
    return mit_ampel(conn, rows)


def dashboard(conn, tag):
    t = date.fromisoformat(tag)
    lief = lieferung_uebersicht(conn, tag)
    u = umsatz(conn, t.year)
    offen = [row_dict(r) for r in conn.execute(
        "SELECT z.id, z.betrag_cent, z.art, a.id AS auftrag_id, a.datum, a.begegnung, k.name AS kunde FROM zahlungen z "
        "JOIN auftraege a ON a.id = z.auftrag_id LEFT JOIN kunden k ON k.id = a.kunde_id "
        "WHERE z.status='Offen' AND a.status != 'Abgesagt' ORDER BY a.datum, z.id")]
    vertraege = mit_fristen([row_dict(r) for r in conn.execute(
        "SELECT v.*, k.name AS kunde FROM vertraege v LEFT JOIN kunden k ON k.id = v.kunde_id WHERE IFNULL(v.archiviert, 0)=0")])
    grenze = (t + timedelta(days=60)).isoformat()
    return {
        "heute": tag,
        "termine": [a for a in auftraege_im_zeitraum(conn, tag, (t + timedelta(days=14)).isoformat()) if a["status"] != "Abgesagt"],
        "ueberfaellig": lief["ueberfaellig"],
        "offen": offen, "offen_summe": sum(z["betrag_cent"] or 0 for z in offen),
        "links_ablauf": lief["laeuft_ab"],
        "vertraege": sorted((v for v in vertraege if v["kuendigen_bis"] and tag <= v["kuendigen_bis"] <= grenze),
                            key=lambda v: v["kuendigen_bis"]),
        "umsatz_jahr": u["summe"], "umsatz_grenze": u["grenze"], "jahr": t.year,
        "aufgaben": [row_dict(r) for r in conn.execute(
            "SELECT * FROM aufgaben WHERE status != 'Erledigt' AND faellig != '' AND faellig <= ? ORDER BY faellig, prioritaet='Niedrig', "
            "prioritaet='Mittel', id", (tag,))],
        "eigene_termine": [e for e in kalender_eintraege(conn, tag, (t + timedelta(days=14)).isoformat()) if e["art"] == "termin"],
        "mails_neu": [row_dict(r) for r in conn.execute("SELECT e.id, e.konto_id, e.uid, e.betreff, e.absender, e.erkannt_am, k.adresse FROM mail_eingang e "
                                                         "JOIN mailkonten k ON k.id = e.konto_id WHERE e.status='neu' ORDER BY e.id DESC LIMIT 20")],
    }


def kalender_eintraege(conn, von, bis):
    """Alles, was der Kalender zeigt, im Zeitraum von bis bis (JJJJ-MM-TT). art: auftrag, lieferfrist, vertrag, ablauf."""
    out = []
    for a in auftraege_im_zeitraum(conn, von, bis):
        out.append({"art": "auftrag", "id": a["id"], "datum": a["datum"], "uhrzeit": a["uhrzeit"] or "", "titel": a["begegnung"] or "Auftrag",
                    "ort": a["ort"] or "", "kunde": a["kunde"] or "", "status": a["status"], "ampel": a["ampel"]})
    for a in mit_ampel(conn, [row_dict(r) for r in conn.execute(
            "SELECT * FROM auftraege WHERE IFNULL(archiviert, 0)=0 AND lieferfrist >= ? AND lieferfrist <= ?", (von, bis))]):
        if a["ampel"] in ("rot", "gelb"):
            out.append({"art": "lieferfrist", "id": a["id"], "datum": a["lieferfrist"], "uhrzeit": "", "titel": "Lieferfrist: " + (a["begegnung"] or "Auftrag")})
    for v in mit_fristen([row_dict(r) for r in conn.execute(
            "SELECT v.*, k.name AS kunde FROM vertraege v LEFT JOIN kunden k ON k.id = v.kunde_id WHERE IFNULL(v.archiviert, 0)=0")]):
        if v["kuendigen_bis"] and von <= v["kuendigen_bis"] <= bis:
            out.append({"art": "vertrag", "id": v["id"], "datum": v["kuendigen_bis"], "uhrzeit": "", "titel": f"Kündigen bis: {v['kunde'] or ''} ({v['art']})"})
    for l in conn.execute("SELECT l.id, l.auftrag_id, l.typ, l.laeuft_ab_am, a.begegnung FROM lieferlinks l JOIN auftraege a ON a.id = l.auftrag_id "
                          "WHERE l.laeuft_ab_am >= ? AND l.laeuft_ab_am <= ?", (von, bis)):
        out.append({"art": "ablauf", "id": l["auftrag_id"], "datum": l["laeuft_ab_am"], "uhrzeit": "", "titel": f"{l['typ']}-Link läuft ab: {l['begegnung'] or ''}"})
    v_, b_ = date.fromisoformat(von), date.fromisoformat(bis)
    for t in conn.execute("SELECT * FROM termine").fetchall():
        for tb, te in termin_vorkommen(row_dict(t), v_, b_):
            if tb.date() < v_:
                continue
            out.append({"art": "termin", "id": t["id"], "datum": tb.date().isoformat(), "uhrzeit": "" if t["ganztaegig"] else tb.strftime("%H:%M"),
                        "bis": "" if t["ganztaegig"] else te.strftime("%H:%M"), "titel": t["titel"], "ort": t["ort"] or "", "termin_art": t["art"] or ""})
    for a in conn.execute("SELECT id, titel, faellig, prioritaet FROM aufgaben WHERE status != 'Erledigt' AND faellig >= ? AND faellig <= ?", (von, bis)):
        out.append({"art": "aufgabe", "id": a["id"], "datum": a["faellig"], "uhrzeit": "", "titel": a["titel"], "prioritaet": a["prioritaet"]})
    with FREMD_LOCK:
        fremd = list(FREMD["termine"])
    for f in fremd:
        if von <= f["datum"] <= bis:
            out.append({"art": "extern", "id": 0, **f})
    return sorted(out, key=lambda e: (e["datum"], e["uhrzeit"] or "99"))


# ---------------------------------------------------------------------------
# Fremder Kalender (ICS-Link, zum Beispiel Dienstplan): nur anzeigen, nie ins eigene Kalender-Abo übernehmen.
# Der Link liegt in secrets ("ics_import_url"), abgerufen wird alle 30 Minuten im Hintergrund.
# ---------------------------------------------------------------------------
FREMD_LOCK = threading.Lock()
FREMD = {"termine": [], "zeit": "", "fehler": ""}
FREMD_MAX = 5 * 1024 * 1024
FREMD_TAGE = 400   # Vorkommen von heute minus 30 bis plus 400 Tage


def fremd_url_ok(url):
    """Nur https, kein Server im eigenen Netz (sonst könnte der Link den Server auf interne Adressen schicken)."""
    u = urlparse(str(url or ""))
    if u.scheme != "https" or not u.hostname or len(url) > 2000:
        return False
    try:
        for info in socket.getaddrinfo(u.hostname, u.port or 443, proto=socket.IPPROTO_TCP):
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
                return False
    except (OSError, ValueError):
        return False
    return True


def ics_lesen(text, heute_d=None):
    """Einfacher ICS-Leser für VEVENTs: SUMMARY, LOCATION, DTSTART/DTEND (mit TZID, UTC oder ganztägig), RRULE mit FREQ,
    INTERVAL, COUNT, UNTIL. shortcut: BYDAY, EXDATE und geänderte Einzeltermine (RECURRENCE-ID) werden nicht ausgewertet;
    reicht für einfache Dienstpläne, bei Bedarf erweitern."""
    heute_d = heute_d or date.fromisoformat(heute())
    von, bis = heute_d - timedelta(days=30), heute_d + timedelta(days=FREMD_TAGE)
    zeilen = []
    for z in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if z[:1] in (" ", "\t") and zeilen:
            zeilen[-1] += z[1:]
        else:
            zeilen.append(z)

    def zeit(name, params, wert):
        tz = next((p.split("=", 1)[1] for p in params if p.upper().startswith("TZID=")), None)
        if "VALUE=DATE" in [p.upper() for p in params] or re.fullmatch(r"\d{8}", wert):
            return datetime.strptime(wert[:8], "%Y%m%d"), True
        dt = datetime.strptime(wert[:15], "%Y%m%dT%H%M%S")
        if wert.endswith("Z"):
            return dt.replace(tzinfo=ZoneInfo("UTC")).astimezone(TZ).replace(tzinfo=None), False
        if tz:
            try:
                return dt.replace(tzinfo=ZoneInfo(tz.strip('"'))).astimezone(TZ).replace(tzinfo=None), False
            except Exception:  # noqa: unbekannte Zeitzone: als Ortszeit nehmen
                pass
        return dt, False

    def text_(v):
        return v.replace("\\n", " ").replace("\\N", " ").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")

    out, ev = [], None
    for z in zeilen:
        if z == "BEGIN:VEVENT":
            ev = {}
        elif z == "END:VEVENT" and ev is not None:
            try:
                if "DTSTART" in ev and ev.get("STATUS", ("", [], ""))[2].upper() != "CANCELLED":
                    b, ganz = zeit(*ev["DTSTART"])
                    e = zeit(*ev["DTEND"])[0] if "DTEND" in ev else b + (timedelta(days=1) if ganz else timedelta(hours=1))
                    regel = dict(x.split("=", 1) for x in ev.get("RRULE", ("", [], ""))[2].split(";") if "=" in x)
                    freq = {"DAILY": "täglich", "WEEKLY": "wöchentlich", "MONTHLY": "monatlich", "YEARLY": "jährlich"}.get(regel.get("FREQ", ""), "")
                    schritt = max(1, int(regel.get("INTERVAL", "1") or 1))
                    anzahl = int(regel["COUNT"]) if regel.get("COUNT", "").isdigit() else None
                    ende_r = datetime.strptime(regel["UNTIL"][:8], "%Y%m%d").date() if regel.get("UNTIL") else None
                    x, n = b, 0
                    while n < 3000:
                        if x.date() > bis or (ende_r and x.date() > ende_r) or (anzahl is not None and n >= anzahl):
                            break
                        if x.date() >= von:
                            out.append({"datum": x.date().isoformat(), "uhrzeit": "" if ganz else x.strftime("%H:%M"),
                                        "bis": "" if ganz else (x + (e - b)).strftime("%H:%M"),
                                        "titel": text_(ev.get("SUMMARY", ("", [], "Termin"))[2])[:200], "ort": text_(ev.get("LOCATION", ("", [], ""))[2])[:200]})
                        if not freq:
                            break
                        n += 1
                        if freq in ("monatlich", "jährlich"):
                            x = datetime.combine(plus_monate(b.date(), n * schritt * (1 if freq == "monatlich" else 12)), b.time())
                        else:
                            x = b + n * schritt * timedelta(days=1 if freq == "täglich" else 7)
            except (ValueError, KeyError):
                pass   # einzelner kaputter Termin: überspringen, der Rest zählt
            ev = None
        elif ev is not None and ":" in z:
            kopf, wert = z.split(":", 1)
            name, *params = kopf.split(";")
            ev[name.upper()] = (name.upper(), params, wert)
    return out


def fremd_abrufen():
    with db() as conn:
        url = secret_get(conn, "ics_import_url")
    if not url:
        with FREMD_LOCK:
            FREMD.update(termine=[], zeit="", fehler="")
        return
    try:
        if not fremd_url_ok(url):
            raise ValueError("Der Link muss mit https:// beginnen und auf einen Server im Internet zeigen.")
        req = urllib.request.Request(url, headers={"User-Agent": "Studio-Tool/" + VERSION, "Accept": "text/calendar"})
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read(FREMD_MAX + 1)
        if len(raw) > FREMD_MAX:
            raise ValueError("Der Kalender ist größer als 5 MB.")
        termine = ics_lesen(raw.decode("utf-8", "replace"))
        with FREMD_LOCK:
            FREMD.update(termine=termine, zeit=now_iso(), fehler="")
    except Exception as e:  # noqa: Netz, Format, Zertifikat
        with FREMD_LOCK:
            FREMD.update(zeit=now_iso(), fehler=str(e)[:200] or e.__class__.__name__)


# ---------------------------------------------------------------------------
# Hintergrund: Erinnerungen per Push (Termine mit Vorlauf, Aufgaben am Fälligkeitstag um 8 Uhr) und fremder Kalender
# ---------------------------------------------------------------------------
AUFGABEN_UHRZEIT = 8


def erinnerungen_faellig(conn, jetzt):
    """Was jetzt erinnert werden soll und noch nicht erinnert wurde: Liste (schluessel, titel, text, url)."""
    out = []
    tag = jetzt.date()
    for t in conn.execute("SELECT * FROM termine WHERE erinnerung_min IS NOT NULL").fetchall():
        for tb, _ in termin_vorkommen(row_dict(t), tag - timedelta(days=1), tag + timedelta(days=8)):
            wann = tb - timedelta(minutes=t["erinnerung_min"] or 0)
            if wann <= jetzt <= tb + timedelta(minutes=10):   # verpasste Erinnerung höchstens bis 10 Minuten nach Beginn nachholen
                out.append((f"termin:{t['id']}:{tb.isoformat()}", "Termin" + ("" if t["ganztaegig"] else f" um {tb:%H:%M}"),
                            t["titel"] + (f", {t['ort']}" if t["ort"] else ""), "/#/kalender"))
    if jetzt.hour >= AUFGABEN_UHRZEIT:
        for a in conn.execute("SELECT id, titel FROM aufgaben WHERE status != 'Erledigt' AND faellig=?", (tag.isoformat(),)):
            out.append((f"aufgabe:{a['id']}:{tag.isoformat()}", "Aufgabe fällig", a["titel"], "/#/aufgaben"))
    return [x for x in out if not conn.execute("SELECT 1 FROM erinnerungen WHERE schluessel=?", (x[0],)).fetchone()]


def erinnern(jetzt=None):
    jetzt = jetzt or datetime.now(TZ).replace(tzinfo=None)
    with db() as conn:
        faellig = erinnerungen_faellig(conn, jetzt)
        for schluessel, *_ in faellig:   # vor dem Senden merken: lieber einmal verpasst als doppelt
            conn.execute("INSERT OR IGNORE INTO erinnerungen (schluessel, zeit) VALUES (?, ?)", (schluessel, jetzt.isoformat()))
        conn.execute("DELETE FROM erinnerungen WHERE zeit < ?", ((jetzt - timedelta(days=60)).isoformat(),))
    for schluessel, titel, text, url in faellig:
        send_push(titel, text, url, schluessel.rsplit(":", 1)[0])
    return len(faellig)


def hintergrund_loop():
    letzter_abruf = 0
    while True:
        try:
            erinnern()
        except Exception as e:  # noqa
            print("Erinnerungen fehlgeschlagen:", e)
            record_error(e, quelle="Erinnerungen")
        if time.time() - letzter_abruf > 1800:
            letzter_abruf = time.time()
            fremd_abrufen()
        if HINTERGRUND_EXTRA:
            for f in HINTERGRUND_EXTRA:
                try:
                    f()
                except Exception as e:  # noqa
                    print("Hintergrund fehlgeschlagen:", e)
                    record_error(e, quelle="Hintergrund")
        threading.Event().wait(60)


HINTERGRUND_EXTRA = []   # weitere Aufgaben je Minute (Postfach-Abruf, Phase 9)


def ics_text(v):
    return str(v or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\\n").replace("\n", "\\n")


def ics_falten(zeile):
    """RFC 5545: Zeilen höchstens 75 Bytes, Fortsetzung beginnt mit einem Leerzeichen."""
    b = zeile.encode("utf-8")
    teile = []
    while len(b) > 75:
        cut = 75 if not teile else 74
        while cut > 0 and (b[cut] & 0xC0) == 0x80:   # nicht mitten in einem UTF-8-Zeichen trennen
            cut -= 1
        teile.append(b[:cut].decode("utf-8"))
        b = b[cut:]
    teile.append(b.decode("utf-8"))
    return "\r\n ".join(teile)


ICS_DAUER_MIN = 120   # shortcut: Aufträge haben keine Endzeit, im Kalender-Abo stehen sie mit 2 Stunden; bei Bedarf Feld "Ende" ergänzen


def ics_kalender(conn):
    """Kalender-Abo: nur Termin, Ort und Begegnung. Keine Beträge, keine Kontaktdaten."""
    stamp = datetime.now(TZ).astimezone(ZoneInfo("UTC")).strftime("%Y%m%dT%H%M%SZ")
    host = DOMAIN or "studio-tool.local"
    z = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//silasgrbwsk.fotografie//Studio-Tool//DE", "CALSCALE:GREGORIAN",
         "X-WR-CALNAME:Studio-Tool", "X-WR-TIMEZONE:Europe/Berlin"]
    seit = (date.fromisoformat(heute()) - timedelta(days=90)).isoformat()
    for a in conn.execute("SELECT * FROM auftraege WHERE IFNULL(archiviert, 0)=0 AND status != 'Abgesagt' AND datum >= ? ORDER BY datum",
                          (seit,)):
        z += ["BEGIN:VEVENT", f"UID:auftrag-{a['id']}@{host}", f"DTSTAMP:{stamp}"]
        if a["uhrzeit"]:
            beginn = datetime.fromisoformat(f"{a['datum']}T{a['uhrzeit']}").replace(tzinfo=TZ).astimezone(ZoneInfo("UTC"))
            z += [f"DTSTART:{beginn:%Y%m%dT%H%M%SZ}", f"DTEND:{beginn + timedelta(minutes=ICS_DAUER_MIN):%Y%m%dT%H%M%SZ}"]
        else:
            d = date.fromisoformat(a["datum"])
            z += [f"DTSTART;VALUE=DATE:{d:%Y%m%d}", f"DTEND;VALUE=DATE:{d + timedelta(days=1):%Y%m%d}"]
        z.append("SUMMARY:" + ics_text(a["begegnung"] or "Auftrag"))
        if a["ort"]:
            z.append("LOCATION:" + ics_text(a["ort"]))
        z.append("END:VEVENT")
    # eigene Termine, Wiederholungen als einzelne Vorkommen im nächsten Jahr
    h = date.fromisoformat(heute())
    for t in conn.execute("SELECT * FROM termine").fetchall():
        for tb, te in termin_vorkommen(row_dict(t), h - timedelta(days=90), h + timedelta(days=365)):
            z += ["BEGIN:VEVENT", f"UID:termin-{t['id']}-{tb:%Y%m%dT%H%M}@{host}", f"DTSTAMP:{stamp}"]
            if t["ganztaegig"]:
                z += [f"DTSTART;VALUE=DATE:{tb:%Y%m%d}", f"DTEND;VALUE=DATE:{te:%Y%m%d}"]
            else:
                u = ZoneInfo("UTC")
                z += [f"DTSTART:{tb.replace(tzinfo=TZ).astimezone(u):%Y%m%dT%H%M%SZ}", f"DTEND:{te.replace(tzinfo=TZ).astimezone(u):%Y%m%dT%H%M%SZ}"]
            z.append("SUMMARY:" + ics_text(t["titel"]))
            if t["ort"]:
                z.append("LOCATION:" + ics_text(t["ort"]))
            z.append("END:VEVENT")
    z.append("END:VCALENDAR")
    return "\r\n".join(ics_falten(x) for x in z) + "\r\n"


def serie_anlegen(conn, data, user):
    """Mehrere Aufträge eines Kunden in einem Schritt. Alles oder nichts: ein Fehler rollt die ganze Serie zurück."""
    termine = data.get("termine")
    if not isinstance(termine, list) or not 1 <= len(termine) <= 100:
        raise BadRequest("Bitte 1 bis 100 Termine angeben.")
    gemeinsam = {k: data.get(k) for k in ("kunde_id", "paket_id", "ort", "sportart", "km", "spieler", "status", "notizen") if k in data}
    serie = secrets.token_hex(6)
    out = []
    for i, t in enumerate(termine, 1):
        if not isinstance(t, dict):
            raise BadRequest(f"Termin {i}: ungültige Angaben.")
        try:
            out.append(speichern(conn, "auftraege", {**gemeinsam, **{k: t.get(k) for k in ("datum", "uhrzeit", "begegnung") if t.get(k)}},
                                 None, user, fest={"serie": serie}))
        except BadRequest as e:
            raise BadRequest(f"Termin {i}: {e}")
    return out


# ---------------------------------------------------------------------------
# Push-Mitteilungen (wie send_push im Hub). Ein Nutzer, also gehen sie an alle angemeldeten Geräte.
# Inhalt nur Titel und kurzer Text, der Service Worker speichert nichts.
# ---------------------------------------------------------------------------
def vapid_keys(conn):
    raw = secret_get(conn, "vapid_d")
    if not raw:
        d, _ = webpush.ec_keypair()
        raw = format(d, "064x")
        secret_set(conn, "vapid_d", raw)
    d = int(raw, 16)
    return d, webpush.ec_pub_bytes(webpush._ec_mul(d, webpush._EC_G))


def badge_zahl(conn):
    """Zahl am App-Symbol: überfällige und heute fällige Aufgaben plus neue Mails."""
    aufgaben = conn.execute("SELECT COUNT(*) FROM aufgaben WHERE status != 'Erledigt' AND faellig != '' AND faellig <= ?",
                            (heute(),)).fetchone()[0]
    mails = conn.execute("SELECT COUNT(*) FROM mail_eingang WHERE status='neu'").fetchone()[0]
    return aufgaben + mails


def push_send_one(sub, payload, d, pub, contact):
    u = urlparse(sub["endpoint"])
    claims = {"aud": f"{u.scheme}://{u.netloc}", "exp": int(time.time()) + 12 * 3600, "sub": contact}
    head = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode()) + "." + \
        b64u(json.dumps(claims, separators=(",", ":")).encode())
    jwt = head + "." + b64u(webpush.ec_sign(d, head.encode()))
    body = webpush.webpush_encrypt(b64u_dec(sub["p256dh"]), b64u_dec(sub["auth"]), json.dumps(payload, ensure_ascii=False).encode())
    req = urllib.request.Request(sub["endpoint"], data=body, method="POST", headers={
        "Authorization": f"vapid t={jwt}, k={b64u(pub)}", "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
        "TTL": "86400", "Urgency": "high"})
    try:
        with urllib.request.urlopen(req, timeout=12) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:  # noqa
        return 0


def send_push(title, body, url="/", tag="studio", kind="show"):
    """Push an alle Geräte. Abgelaufene Abos (404/410) werden entfernt. Rückgabe: Zahl erfolgreicher Zustellungen."""
    with db() as conn:
        subs = conn.execute("SELECT * FROM push_abos").fetchall()
        if not subs:
            return 0
        d, pub = vapid_keys(conn)
        badge = badge_zahl(conn)
    contact = SITE_URL if SITE_URL.startswith("https://") else "mailto:studio-tool@example.invalid"
    payload = {"title": str(title)[:120], "body": str(body)[:300], "url": url if str(url).startswith("/") else "/",
               "tag": str(tag)[:60], "type": kind, "badge": badge}
    ok = 0
    for row in subs:
        st = push_send_one(row, payload, d, pub, contact)
        with db() as conn:
            if st in (404, 410):
                conn.execute("DELETE FROM push_abos WHERE id=?", (row["id"],))
            elif 200 <= st < 300:
                ok += 1
                conn.execute("UPDATE push_abos SET zuletzt_ok=? WHERE id=?", (now_iso(), row["id"]))
    return ok


def send_push_async(*a, **kw):
    threading.Thread(target=lambda: send_push(*a, **kw), daemon=True).start()


class _Discard:
    """Bei HEAD-Anfragen: Inhalt verwerfen, Leeren und Schließen an die echte Verbindung weitergeben."""
    def __init__(self, real):
        self.real = real

    def write(self, data):
        return len(data)

    def __getattr__(self, name):
        return getattr(self.real, name)


class PayloadTooLarge(Exception):
    pass


# Öffentlich erreichbare Dateien (Anmeldeseite). Alles andere unter /static nur mit Sitzung.
PUBLIC_STATIC = {"style.css", "login.js", "theme.js", "icon.svg", "logo.png", "icon-192.png", "icon-512.png", "icon-maskable-512.png", "apple-touch-icon.png"}


class Handler(BaseHTTPRequestHandler):
    server_version = "StudioTool/" + VERSION
    sys_version = ""
    timeout = 60

    def log_message(self, fmt, *args):  # ruhige Konsole
        if "--verbose" in sys.argv:
            super().log_message(fmt, *args)

    # -- Antworten --------------------------------------------------------
    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        # eigene Regel, sonst setzt Caddy geolocation=() und das GPS im Fahrtenbuch ginge nicht
        self.send_header("Permissions-Policy", "geolocation=(self), camera=(), microphone=(), interest-cohort=()")
        # Nur eigene Skripte, Stile und Bilder. Keine Inline-Skripte, keine fremden Quellen.
        style_src, self._style_src = getattr(self, "_style_src", "'self'"), "'self'"   # nur die Signatur-Vorschau erlaubt Inline-Styles
        self.send_header("Content-Security-Policy", f"default-src 'self'; script-src 'self'; style-src {style_src}; "
                                                    "img-src 'self' data: https://tile.openstreetmap.org; "
                                                    "connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; "
                                                    "frame-ancestors 'none'")
        super().end_headers()
        if getattr(self, "head_only", False):   # HEAD: Kopfzeilen wie bei GET, aber ohne Inhalt
            self.wfile = _Discard(self.wfile)

    def send_json(self, obj, status=200, headers=None):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path: Path):
        if not path.is_file():
            return self.send_error(404)
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        if path.suffix == ".js":
            ctype = "text/javascript"
        if path.suffix == ".webmanifest":
            ctype = "application/manifest+json"
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text/") else ""))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def serve_under(self, root: Path, rest):
        target = (root / "/".join(rest)).resolve()
        if root.resolve() not in target.parents:
            return self.send_error(403)
        return self.send_file(target)

    def redirect(self, to, cookie=None):
        self.send_response(302)
        self.send_header("Location", to)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def read_json(self, limit=MAX_JSON):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise PayloadTooLarge()
        if length > limit or length < 0:
            raise PayloadTooLarge()
        raw = self.rfile.read(length) if length else b""
        try:
            data = json.loads(raw.decode("utf-8")) if raw else {}
        except (ValueError, UnicodeDecodeError):
            raise BadRequest("Ungültige Daten")
        if not isinstance(data, dict):
            raise BadRequest("Ungültige Daten")
        return data

    def parts(self):
        return [unquote(p) for p in urlparse(self.path).path.strip("/").split("/") if p]

    # -- Anfragende Person ------------------------------------------------
    def client_ip(self):
        if TRUST_PROXY:   # nur hinter Caddy: Caddy setzt X-Forwarded-For selbst
            fwd = self.headers.get("X-Forwarded-For", "")
            if fwd:
                return fwd.split(",")[0].strip()[:64]
        return self.client_address[0]

    def session_token(self):
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == COOKIE:
                return v
        return ""

    def current_user(self):
        if hasattr(self, "_user"):
            return self._user
        self._user = None
        tok = self.session_token()
        if tok:
            with db() as conn:
                r = conn.execute("SELECT u.id, u.username, u.display_name, u.active, s.expires, s.nur_vertrag, s.last_seen, s.created_at FROM sessions s "
                                 "JOIN users u ON u.id = s.user_id WHERE s.token_hash=?", (token_hash(tok),)).fetchone()
                jetzt = time.time()
                zuletzt = r["last_seen"] if r and r["last_seen"] else (r["expires"] - SESSION_DAYS * 86400 if r else 0)
                if r and r["expires"] > jetzt and r["active"] and jetzt - zuletzt < SESSION_IDLE_DAYS * 86400:
                    if jetzt - (r["last_seen"] or 0) > 60:
                        conn.execute("UPDATE sessions SET last_seen=? WHERE token_hash=?", (jetzt, token_hash(tok)))
                    on = twofa_enabled(conn, r["id"])
                    self._user = {"id": r["id"], "username": r["username"], "display_name": r["display_name"] or r["username"],
                                  "twofa": on, "must_2fa": not on and twofa_required(conn), "nur_vertrag": r["nur_vertrag"]}
                elif r:
                    conn.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash(tok),))
        return self._user

    def cookie_header(self, value, max_age):
        parts = [f"{COOKIE}={value}", "Path=/", "HttpOnly", "SameSite=Lax", f"Max-Age={max_age}"]
        if SECURE_COOKIES:
            parts.append("Secure")
        return "; ".join(parts)

    def start_session(self, user_id):
        tok = secrets.token_urlsafe(32)
        with db() as conn:
            conn.execute("DELETE FROM sessions WHERE expires < ?", (time.time(),))
            conn.execute("INSERT INTO sessions (token_hash, user_id, expires, created_at, ip, user_agent) VALUES (?, ?, ?, ?, ?, ?)",
                         (token_hash(tok), user_id, time.time() + SESSION_DAYS * 86400, now_iso(), self.client_ip(),
                          (self.headers.get("User-Agent") or "")[:200]))
            conn.execute("UPDATE users SET last_login=? WHERE id=?", (now_iso(), user_id))
            geraet = device_label(self.headers.get("User-Agent"))
            kannte = conn.execute("SELECT COUNT(*) FROM bekannte_geraete WHERE user_id=?", (user_id,)).fetchone()[0]
            neu = conn.execute("INSERT OR IGNORE INTO bekannte_geraete (user_id, geraet, erstmals) VALUES (?, ?, ?)",
                               (user_id, geraet, now_iso())).rowcount
            name = conn.execute("SELECT username FROM users WHERE id=?", (user_id,)).fetchone()[0]
        if neu and kannte:
            sicherheitswarnung(f"neues Gerät {geraet}", f"Anmeldung von einem neuen Gerät: {geraet}, IP {self.client_ip()} (Konto {name}).",
                               {"id": user_id, "display_name": name})
        return tok

    # -- Routing ----------------------------------------------------------
    def do_GET(self):
        self.handle_request("GET")

    def do_HEAD(self):   # z. B. curl -I nach dem Deployment
        self.head_only = True
        self.handle_request("GET")

    def do_POST(self):
        self.handle_request("POST")

    def do_PUT(self):
        self.handle_request("PUT")

    def do_DELETE(self):
        self.handle_request("DELETE")

    def handle_request(self, method):
        self.__dict__.pop("_user", None)   # Anmeldung nie von einer früheren Anfrage derselben Verbindung übernehmen
        try:
            self.route(method)
        except PayloadTooLarge:
            self.send_json({"error": "Anfrage zu groß"}, 413)
        except BadRequest as e:
            self.send_json({"error": str(e)}, 400)
        except sqlite3.IntegrityError:   # foreign_keys: Verweis ungültig oder es hängt noch etwas an dem Eintrag
            self.send_json({"error": "Das geht nicht: Der Eintrag wird noch verwendet oder verweist auf etwas, das es nicht gibt. "
                                     "Benutzte Einträge bitte archivieren statt löschen."}, 400)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:  # noqa: unerwarteter Fehler: allgemeine Meldung an den Browser, Details ins Log und in die Fehler-Übersicht
            user = getattr(self, "_user", None)
            record_error(e, method, self.path, (user or {}).get("username", ""))
            with contextlib.suppress(Exception):   # waren die Kopfzeilen schon gesendet, geht keine Antwort mehr
                self.send_json({"error": "Da ist etwas schiefgelaufen. Der Fehler wurde gespeichert, bitte später erneut versuchen."}, 500)

    def route(self, method):
        p = self.parts()
        head = p[0] if p else ""

        # ---- öffentlich ----
        if method == "GET" and p == ["healthz"]:
            return self.send_json({"ok": True, "version": VERSION})
        if method == "GET" and head == "kalender" and len(p) == 2 and re.fullmatch(r"[A-Za-z0-9_-]{20,80}\.ics", p[1]):
            return self.ics_abo(p[1][:-4])
        if method == "GET" and p == ["robots.txt"]:
            body = b"User-agent: *\nDisallow: /\n"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        if method == "GET" and head == "signatur" and len(p) == 2 and re.fullmatch(r"[a-z0-9-]{1,40}\.png", p[1]):   # Bilder der Mail-Signatur
            return self.serve_under(SIG_DIR, p[1:])
        if method == "GET" and head == "static" and len(p) == 2 and p[1] in PUBLIC_STATIC:
            return self.serve_under(STATIC, p[1:])
        if method == "GET" and p in (["manifest.webmanifest"], ["sw.js"]):   # App auf dem Home-Bildschirm, ohne Anmeldung abrufbar
            return self.send_file(STATIC / p[0])
        if method == "GET" and p == ["favicon.ico"]:
            return self.serve_under(STATIC, ["icon.svg"])
        if method == "GET" and p == ["login"]:
            if self.current_user():
                return self.redirect("/")
            return self.send_file(STATIC / "login.html")
        if head == "auth":
            return self.api_auth(method, p[1:])

        # ---- ab hier nur mit Anmeldung ----
        user = self.current_user()
        if not user:
            if head == "api":
                return self.send_json({"error": "Nicht angemeldet"}, 401)
            return self.redirect("/login")
        if method != "GET" and self.headers.get(CSRF_HEADER) != "1":
            return self.send_json({"error": "Ungültige Anfrage"}, 403)
        if user["nur_vertrag"] and not tablet_erlaubt(method, p, user["nur_vertrag"]):
            if head == "api":
                return self.send_json({"error": "Das Tablet ist für einen Vertrag gesperrt. Zum Entsperren den Code eingeben.",
                                       "tablet": user["nur_vertrag"]}, 403)
            return self.redirect("/")

        if method == "GET" and not p:
            return self.send_file(STATIC / "index.html")
        if method == "GET" and head == "static" and len(p) >= 2:
            return self.serve_under(STATIC, p[1:])
        if head == "api":
            return self.api(method, p[1:], user)
        return self.send_error(404)

    # -- Anmeldung --------------------------------------------------------
    def api_auth(self, method, p):
        name = p[0] if p else ""
        if method != "POST" or self.headers.get(CSRF_HEADER) != "1":
            return self.send_json({"error": "Ungültige Anfrage"}, 403)
        if name == "login":
            ip = self.client_ip()
            locked_msg = f"Zu viele Fehlversuche. Bitte in {ACCOUNT_LOCK_MINUTES} Minuten erneut versuchen."
            if ip_blocked(ip):
                return self.send_json({"error": locked_msg}, 429)
            data = self.read_json()
            username = str(data.get("username") or "").strip()[:80]
            password = str(data.get("password") or "")[:200]
            with db() as conn:
                u = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
                if u and not u["active"]:
                    u = None
                if account_locked(u, username):
                    ip_failed(ip)
                    time.sleep(0.6)
                    return self.send_json({"error": locked_msg}, 429)
                if u:
                    ok = check_pw(password, u["pw_hash"])
                else:
                    dummy_check_pw(password)
                    ok = False
                need = False
                if ok:
                    if pw_needs_rehash(u["pw_hash"]):   # alter, schwächerer Hash: mit dem richtigen Passwort neu berechnen
                        conn.execute("UPDATE users SET pw_hash=? WHERE id=?", (hash_pw(password), u["id"]))
                    need = twofa_enabled(conn, u["id"])
                    if not need:
                        account_ok(conn, u["id"])
                        audit(conn, {"id": u["id"], "display_name": u["display_name"]}, "Angemeldet", "users", u["id"],
                              u["username"], {"ip": ip})
                else:
                    ip_failed(ip)
                    locked = account_failed(conn, u, username)
            if not ok:
                time.sleep(0.6)
                return self.send_json({"error": locked_msg if locked else "Benutzername oder Passwort falsch."}, 429 if locked else 401)
            if need:   # Passwort stimmt, jetzt noch der Code aus der App (Sitzung erst danach)
                return self.send_json({"need_2fa": True, "ticket": twofa_ticket_new(u["id"])})
            tok = self.start_session(u["id"])
            return self.send_json({"ok": True}, headers={"Set-Cookie": self.cookie_header(tok, SESSION_DAYS * 86400)})
        if name == "login2":
            ip = self.client_ip()
            locked_msg = f"Zu viele Fehlversuche. Bitte in {ACCOUNT_LOCK_MINUTES} Minuten erneut versuchen."
            if ip_blocked(ip):
                return self.send_json({"error": locked_msg}, 429)
            data = self.read_json()
            th = token_hash(str(data.get("ticket") or ""))
            with FAILED_LOCK:
                t = TWOFA_TICKETS.get(th)
                if t and (t["expires"] < time.time() or t["tries"] >= ACCOUNT_FAIL_MAX):
                    TWOFA_TICKETS.pop(th, None)
                    t = None
            if not t:
                return self.send_json({"error": "Die Anmeldung ist abgelaufen. Bitte noch einmal mit Benutzername und Passwort anmelden.",
                                       "restart": True}, 400)
            with db() as conn:
                u = conn.execute("SELECT * FROM users WHERE id=? AND active=1", (t["uid"],)).fetchone()
                if not u or account_locked(u, ""):
                    with FAILED_LOCK:
                        TWOFA_TICKETS.pop(th, None)
                    return self.send_json({"error": locked_msg, "restart": True}, 429)
                kind = twofa_check(conn, u["id"], str(data.get("code") or "")[:40])
                if kind:
                    account_ok(conn, u["id"])
                    with FAILED_LOCK:
                        TWOFA_TICKETS.pop(th, None)
                    left = len(json.loads(twofa_row(conn, u["id"])["recovery"] or "[]"))
                    audit(conn, {"id": u["id"], "display_name": u["display_name"]}, "Angemeldet", "users", u["id"], u["username"],
                          {"ip": ip, "zweiter Faktor": "Wiederherstellungscode" if kind == "recovery" else "App"})
                else:
                    ip_failed(ip)
                    locked = account_failed(conn, u, u["username"])
                    with FAILED_LOCK:
                        t["tries"] += 1
            if not kind:
                time.sleep(0.6)
                if locked:
                    return self.send_json({"error": locked_msg, "restart": True}, 429)
                return self.send_json({"error": "Der Code stimmt nicht. Bitte den aktuellen Code aus der App eingeben."}, 401)
            tok = self.start_session(u["id"])
            extra = {"recovery_left": left, "next": "/#/sicherheit"} if kind == "recovery" else {}
            return self.send_json({"ok": True, **extra}, headers={"Set-Cookie": self.cookie_header(tok, SESSION_DAYS * 86400)})
        if name == "logout":
            tok = self.session_token()
            user = self.current_user()
            with db() as conn:
                if tok:
                    conn.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash(tok),))
                if user:
                    audit(conn, user, "Abgemeldet", "users", user["id"], user["username"])
            return self.send_json({"ok": True}, headers={"Set-Cookie": self.cookie_header("", 0)})
        return self.send_json({"error": "Unbekannt"}, 404)

    # -- API --------------------------------------------------------------
    def api(self, method, p, user):
        head = p[0] if p else ""
        if head == "me" and p[1:2] == ["2fa"]:
            return self.api_twofa(method, p[2:], user)
        # Zwei-Faktor ist Pflicht, aber noch nicht eingerichtet: nur Profil und Einrichtung erreichbar
        if user["must_2fa"] and head != "me":
            return self.send_json({"error": "Bitte zuerst die Zwei-Faktor-Anmeldung einrichten.", "need_2fa": True}, 403)
        if method == "GET" and head == "me":
            return self.send_json({"user": user, "version": VERSION, "domain": DOMAIN})
        if method == "POST" and p == ["me", "passwort"]:
            return self.api_passwort(user)
        if method == "GET" and p == ["protokoll"]:
            with db() as conn:
                return self.send_json([row_dict(r) for r in conn.execute(
                    "SELECT time, user_name, action, table_name, record_id, label, details FROM audit_log ORDER BY id DESC LIMIT 300")])
        if p == ["sicherungen"] and method in ("GET", "POST"):
            if method == "POST":
                name = daily_backup(neu=True)
                with db() as conn:
                    audit(conn, user, "Sicherung erstellt", "", None, name.name)
            return self.send_json(backup_liste())
        if method == "GET" and head == "umsatz" and p[1:] in ([], ["csv"]):
            jahr = (parse_qs(urlparse(self.path).query).get("jahr") or [""])[0]
            jahr = int(jahr) if re.fullmatch(r"20[0-9]{2}", jahr) else int(heute()[:4])
            with db() as conn:
                if not p[1:]:
                    return self.send_json(umsatz(conn, jahr))
                body = umsatz_csv(conn, jahr).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="umsatz-{jahr}.csv"')
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return self.wfile.write(body)
        if head == "datei" and len(p) == 3 and p[1] in DATEI_TABELLEN and re.fullmatch(r"[0-9]{1,9}", p[2]):
            return self.api_datei(method, p[1], int(p[2]), user)
        if head == "push":
            return self.api_push(method, p[1:])
        if method == "GET" and p == ["badge"]:
            with db() as conn:
                return self.send_json({"badge": badge_zahl(conn)})
        if p == ["tablet", "entsperren"] and method == "POST":   # mit 2FA-Code (sonst Passwort); Fehlversuche zählen wie beim Login
            ip = self.client_ip()
            code = str(self.read_json().get("code") or "")[:200]
            with db() as conn:
                fehler, st = bestaetigung_pruefen(conn, user["id"], code, ip)
                if fehler:
                    audit(conn, user, "Tablet entsperren fehlgeschlagen", "users", user["id"], user["username"], {"ip": ip})
                    return self.send_json({"error": fehler}, st)
                conn.execute("UPDATE sessions SET nur_vertrag=NULL WHERE token_hash=?", (token_hash(self.session_token()),))
                audit(conn, user, "Tablet-Modus beendet", "vertragsdokumente", user["nur_vertrag"], "")
            return self.send_json({"ok": True})
        if p == ["reauth"] and method == "POST":   # erneute Bestätigung: einmaliger Schein für einen Download (2 Minuten)
            data = self.read_json()
            zweck = str(data.get("zweck") or "")
            if zweck not in ("export",):
                raise BadRequest("Unbekannter Zweck.")
            with db() as conn:
                fehler, st = bestaetigung_pruefen(conn, user["id"], str(data.get("code") or "")[:200], self.client_ip())
                if fehler:
                    audit(conn, user, "Bestätigung fehlgeschlagen", "users", user["id"], user["username"], {"Zweck": zweck})
                    return self.send_json({"error": fehler}, st)
            return self.send_json({"ticket": reauth_ticket_new(user["id"], zweck)})
        if head == "geraete" and method in ("GET", "DELETE", "POST"):   # angemeldete Geräte des eigenen Kontos
            eigen = token_hash(self.session_token())
            with db() as conn:
                if method == "DELETE" and len(p) == 2 and re.fullmatch(r"[0-9a-f]{16}", p[1]):
                    if eigen.startswith(p[1]):
                        raise BadRequest("Dieses Gerät meldest du über Abmelden ab.")
                    n = conn.execute("DELETE FROM sessions WHERE user_id=? AND substr(token_hash, 1, 16)=?", (user["id"], p[1])).rowcount
                    audit(conn, user, "Gerät abgemeldet", "users", user["id"], user["username"], {"Sitzungen": n})
                elif method == "POST" and p[1:] == ["andere"]:
                    n = conn.execute("DELETE FROM sessions WHERE user_id=? AND token_hash != ?", (user["id"], eigen)).rowcount
                    audit(conn, user, "Alle anderen Geräte abgemeldet", "users", user["id"], user["username"], {"Sitzungen": n})
                elif method != "GET" or p[1:]:
                    return self.send_json({"error": "Unbekannte Schnittstelle"}, 404)
                rows = conn.execute("SELECT * FROM sessions WHERE user_id=? AND expires > ? ORDER BY COALESCE(last_seen, 0) DESC",
                                    (user["id"], time.time())).fetchall()
            return self.send_json([{"id": r["token_hash"][:16], "geraet": device_label(r["user_agent"]), "ip": r["ip"] or "",
                                    "seit": r["created_at"], "zuletzt": datetime.fromtimestamp(r["last_seen"], TZ).isoformat(timespec="seconds") if r["last_seen"] else "",
                                    "dieses": r["token_hash"] == eigen, "tablet": bool(r["nur_vertrag"])} for r in rows])
        if p == ["fehler"] and method in ("GET", "DELETE"):   # Fehler-Übersicht
            with SERVER_ERRORS_LOCK:
                if method == "DELETE":
                    SERVER_ERRORS.clear()
                liste = list(SERVER_ERRORS)
            if method == "DELETE":
                with db() as conn:
                    audit(conn, user, "Fehlerliste geleert", "", None, "")
            return self.send_json({"fehler": liste, "seit": START_ZEIT})
        if method == "GET" and p == ["signatur"]:
            with db() as conn:
                text, html = signatur_teile(conn, get_setting(conn, "fotograf_email") or "info@beispiel.de", vorschau=True)
            if "text=1" in urlparse(self.path).query:
                return self.send_json({"text": text})
            body = f'<!doctype html><meta charset="utf-8"><title>Signatur</title><body style="margin:20px;background:#fff">{html}</body>'.encode()
            self._style_src = "'self' 'unsafe-inline'"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return self.wfile.write(body)
        if method == "GET" and p == ["dashboard"]:
            with db() as conn:
                try:
                    layout = json.loads(get_setting(conn, f"dash_layout_{user['id']}") or "null")
                except ValueError:
                    layout = None
                return self.send_json({**dashboard(conn, heute()), "layout": layout})
        if method == "PUT" and p == ["dashlayout"]:   # eigene Auswahl der Startseite (wie Hub 5.16), je Konto
            data = self.read_json().get("layout")
            if data is None:
                neu = None
            else:
                if not isinstance(data, list) or len(data) > 40:
                    raise BadRequest("Ungültige Auswahl.")
                neu, gesehen = [], set()
                for w in data:
                    k = str((w or {}).get("k") or "") if isinstance(w, dict) else ""
                    if not re.fullmatch(r"[a-z_]{1,30}", k) or k in gesehen:
                        raise BadRequest("Ungültige Auswahl.")
                    gesehen.add(k)
                    neu.append({"k": k, "an": bool(w.get("an")), "breit": bool(w.get("breit"))})
            with db() as conn:
                set_setting(conn, f"dash_layout_{user['id']}", json.dumps(neu) if neu is not None else "")
            return self.send_json({"layout": neu})
        if method == "GET" and p == ["kalender"]:
            q = parse_qs(urlparse(self.path).query)
            von, bis = (q.get("von") or [""])[0], (q.get("bis") or [""])[0]
            try:
                if date.fromisoformat(bis) - date.fromisoformat(von) > timedelta(days=400) or bis < von:
                    raise ValueError
            except ValueError:
                raise BadRequest("Zeitraum bitte als von und bis (JJJJ-MM-TT), höchstens 400 Tage.")
            with db() as conn:
                return self.send_json(kalender_eintraege(conn, von, bis))
        if p == ["kalender", "abo"] and method in ("GET", "POST", "DELETE"):
            with db() as conn:
                if method == "POST":   # neuer Link: der alte gilt danach nicht mehr. Gespeichert wird nur der Hash.
                    tok = secrets.token_urlsafe(32)
                    set_setting(conn, "ics_token_hash", token_hash(tok))
                    audit(conn, user, "Kalender-Abo neu erstellt", "settings", None, "Kalender-Abo")
                    return self.send_json({"aktiv": True, "link": f"{SITE_URL}/kalender/{tok}.ics"})
                if method == "DELETE":
                    set_setting(conn, "ics_token_hash", "")
                    audit(conn, user, "Kalender-Abo abgeschaltet", "settings", None, "Kalender-Abo")
                return self.send_json({"aktiv": bool(get_setting(conn, "ics_token_hash"))})
        if method == "GET" and head == "euer" and not p[1:]:
            q = parse_qs(urlparse(self.path).query)
            jahr = (q.get("jahr") or [""])[0]
            with db() as conn:
                return self.send_json(euer(conn, int(jahr) if re.fullmatch(r"20[0-9]{2}", jahr) else int(heute()[:4])))
        if head == "sperren":
            return self.api_sperren(method, p[1:], user)
        if head == "vertragsdokumente" and len(p) == 3 and re.fullmatch(r"[0-9]{1,9}", p[1]) and p[2] in ("abschluss", "senden", "pruefen", "auto", "pdf", "tablet"):
            return self.api_vertrag(method, int(p[1]), p[2], user)
        if head == "planung" and len(p) in (2, 3) and re.fullmatch(r"[0-9]{1,9}", p[1]):
            return self.api_planung(method, int(p[1]), p[2] if len(p) == 3 else "", user)
        if p == ["packlisten"]:
            with db() as conn:
                if method == "PUT":
                    data = self.read_json()
                    neu = {art: [str(t).strip()[:200] for t in (data.get(art) or []) if str(t).strip()][:100] for art in SHOOTING_ARTEN if isinstance(data.get(art), list)}
                    set_setting(conn, "packlisten", json.dumps({**packlisten(conn), **neu}, ensure_ascii=False))
                    audit(conn, user, "geändert", "settings", None, "Packlisten")
                return self.send_json({"arten": list(SHOOTING_ARTEN), "listen": packlisten(conn)})
        if p == ["unterschrift"]:
            return self.api_unterschrift(method, user)
        if head == "fahrtenbuch":
            return self.api_fahrtenbuch(method, p[1:], user)
        if method == "GET" and (head == "export" or p == ["umsatz", "csv"]):   # Exporte nur nach erneuter Bestätigung (einmaliger Schein)
            if not reauth_ticket_use((parse_qs(urlparse(self.path).query).get("ticket") or [""])[0], user["id"], "export"):
                return self.send_json({"error": "Bitte den Download mit deinem Code bestätigen.", "reauth": True}, 403)
            sicherheitswarnung(f"Export {'/'.join(p)}", f"Export heruntergeladen: {'/'.join(p)}.", user)
        if method == "GET" and head == "export" and len(p) == 2 and p[1] in ("einnahmen.csv", "ausgaben.csv", "belege.zip", "fahrten.csv"):
            q = parse_qs(urlparse(self.path).query)
            von, bis = (q.get("von") or [""])[0], (q.get("bis") or [""])[0]
            try:
                if date.fromisoformat(bis) < date.fromisoformat(von):
                    raise ValueError
            except ValueError:
                raise BadRequest("Zeitraum bitte als von und bis (JJJJ-MM-TT).")
            with db() as conn:
                if p[1] == "belege.zip":
                    body, ctype = export_belege_zip(conn, von, bis), "application/zip"
                else:
                    body = {"einnahmen.csv": export_einnahmen, "ausgaben.csv": export_ausgaben, "fahrten.csv": export_fahrten}[p[1]](conn, von, bis).encode("utf-8")
                    ctype = "text/csv; charset=utf-8"
                audit(conn, user, "Export", "", None, p[1], {"von": von, "bis": bis})
            name = f"{p[1].split('.')[0]}_{von}_bis_{bis}.{p[1].split('.')[1]}"
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return self.wfile.write(body)
        if head == "postfach":
            return self.api_postfach(method, p[1:], user)
        if head == "mailkonten" and len(p) == 3 and re.fullmatch(r"[0-9]{1,9}", p[1]) and p[2] in ("passwort", "pruefen"):
            return self.api_mailkonto(method, int(p[1]), p[2], user)
        if p[:2] == ["kalender", "fremd"]:
            return self.api_fremd(method, p[2:], user)
        if method == "POST" and p == ["auftraege", "serie"]:
            with db() as conn:
                return self.send_json(serie_anlegen(conn, self.read_json(), user), 201)
        if method == "GET" and p == ["lieferung"]:
            with db() as conn:
                return self.send_json(lieferung_uebersicht(conn, heute()))
        if method == "GET" and p == ["abrechnen"]:
            with db() as conn:
                return self.send_json(abrechnen(conn))
        if method == "POST" and p == ["auftraege", "vorschau"]:   # Preis für das Formular, speichert nichts
            data = self.read_json()
            vals = clean_values("auftraege", data)
            with db() as conn:
                old = conn.execute("SELECT * FROM auftraege WHERE id=?", (vals_id(data),)).fetchone()
                row = {**(row_dict(old) if old else {}), **vals}
                fest = ("grundpreis_cent", "inkl_spieler", "zusatz_je_spieler_cent", "anfahrt_frei_km", "anfahrt_cent_je_km")
                return self.send_json({**{k: row.get(k) for k in fest}, **auftrag_preise(conn, row, old)})
        if head in API_TABLES and (len(p) == 1 or (len(p) == 2 and re.fullmatch(r"[0-9]{1,9}", p[1]))):
            return self.api_table(method, head, int(p[1]) if len(p) == 2 else None, user)
        if head == "einstellungen" and not p[1:]:
            with db() as conn:
                if method == "PUT":
                    data = self.read_json()
                    changes = {}
                    for k in EDITABLE_SETTINGS:
                        if k not in data:
                            continue
                        v = str(data[k]).strip()
                        if k in TEXT_SETTINGS:
                            if len(v) > 200 or re.search(r"[\x00-\x1f]", v):
                                raise BadRequest("Angabe zu lang oder mit Steuerzeichen.")
                        elif not (re.fullmatch(r"[0-9]{1,9}", v) or (v == "" and k == "umsatzgrenze_cent")):
                            raise BadRequest(f"{k}: bitte eine ganze Zahl ab 0 eingeben.")
                        alt = get_setting(conn, k)
                        if alt != v:
                            set_setting(conn, k, v)
                            changes[k] = [alt, v]
                    if changes:
                        audit(conn, user, "geändert", "settings", None, "Einstellungen", changes)
                elif method != "GET":
                    return self.send_json({"error": "Methode nicht erlaubt"}, 405)
                return self.send_json({k: get_setting(conn, k) for k in DEFAULT_SETTINGS})
        return self.send_json({"error": "Unbekannte Schnittstelle"}, 404)

    # -- Tabellen (/api/<tabelle>[/<id>]) ----------------------------------
    def api_table(self, method, table, rid, user):
        cols = TABLES[table]
        now = now_iso()
        with db() as conn:
            old = conn.execute(f"SELECT * FROM {table} WHERE id=?", (rid,)).fetchone() if rid is not None else None
            if rid is not None and not old:
                return self.send_json({"error": "Diesen Eintrag gibt es nicht."}, 404)
            if method == "GET":
                rows = [row_dict(r) for r in ([old] if old else conn.execute(f"SELECT * FROM {table} ORDER BY {ORDER[table]}"))]
                if table == "auftraege":
                    mit_ampel(conn, rows)
                if table == "vertraege":
                    mit_fristen(rows)
                if table == "mailkonten":
                    for r_ in rows:
                        r_["passwort_gesetzt"] = bool(secret_get(conn, f"mailkonto:{r_['id']}"))
                return self.send_json(rows[0] if old else rows)

            if (method == "POST" and rid is None) or (method == "PUT" and old):
                out = speichern(conn, table, self.read_json(), old, user)
                return self.send_json(out, 200 if old else 201)

            if method == "DELETE" and old:
                grund = sperre_pruefen(conn, table, old, None, {"sperr_grund": parse_qs(urlparse(self.path).query).get("grund", [""])[0]})
                # Endgültig löschen geht nur, wenn nichts daran hängt: sonst meldet die Datenbank einen Fehler
                # (IntegrityError, siehe handle_request) und alles wird zurückgerollt.
                if table == "kunden":
                    conn.execute("DELETE FROM kontakte WHERE kunde_id=?", (rid,))
                    conn.execute("UPDATE aufgaben SET kunde_id=NULL WHERE kunde_id=?", (rid,))
                    conn.execute("UPDATE termine SET kunde_id=NULL WHERE kunde_id=?", (rid,))
                if table == "pakete":
                    conn.execute("DELETE FROM aufgaben_vorlagen WHERE paket_id=?", (rid,))
                if table == "shooting_personen":
                    conn.execute("DELETE FROM vertragsdokumente WHERE person_id=? AND status='Entwurf'", (rid,))
                    conn.execute("UPDATE vertragsdokumente SET person_id=NULL WHERE person_id=?", (rid,))
                if table == "auftraege":   # Planung und Vertragsentwürfe gehören zum Auftrag; unterschriebene Verträge verhindern das Löschen
                    conn.execute("DELETE FROM vertragsdokumente WHERE auftrag_id=? AND status='Entwurf'", (rid,))
                    conn.execute("UPDATE vertragsdokumente SET person_id=NULL WHERE person_id IN (SELECT id FROM shooting_personen WHERE auftrag_id=?)", (rid,))
                    conn.execute("DELETE FROM shooting_personen WHERE auftrag_id=?", (rid,))
                    conn.execute("DELETE FROM shootingplaene WHERE auftrag_id=?", (rid,))
                if table == "vertragsdokumente" and old["status"] != "Entwurf":
                    raise BadRequest("Unterschriebene Verträge lassen sich nicht löschen.")
                if table == "vertraege" and conn.execute("SELECT 1 FROM vertragsdokumente WHERE vertrag_id=?", (rid,)).fetchone():
                    raise BadRequest("Dieser Vertrag wurde digital unterschrieben und lässt sich nicht löschen. Bitte archivieren.")
                if table == "fahrten":   # Fahrten werden storniert, nicht gelöscht; nur eine leere, nicht beendete GPS-Aufzeichnung darf weg
                    if not (old["quelle"] == "GPS" and old["km_ende"] is None):
                        raise BadRequest("Fahrten lassen sich nicht löschen. Bitte als storniert markieren, mit Grund.")
                    conn.execute("DELETE FROM fahrt_punkte WHERE fahrt_id=?", (rid,))
                if table == "fahrzeuge" and conn.execute("SELECT 1 FROM fahrten WHERE fahrzeug_id=?", (rid,)).fetchone():
                    raise BadRequest("Zu diesem Fahrzeug gibt es Fahrten. Bitte auf inaktiv stellen statt löschen.")
                if table == "mailkonten":   # Zugangsdaten, Abrufstand und Verweise des Kontos gehen mit
                    conn.execute("DELETE FROM secrets WHERE key=? OR key LIKE ?", (f"mailkonto:{rid}", f"pf:{rid}:%"))
                    conn.execute("DELETE FROM mail_eingang WHERE konto_id=?", (rid,))
                    conn.execute("UPDATE aufgaben SET mail_verweis_id=NULL WHERE mail_verweis_id IN (SELECT id FROM mail_verweise WHERE konto_id=?)", (rid,))
                    conn.execute("DELETE FROM mail_verweise WHERE konto_id=?", (rid,))
                if table == "mail_verweise":
                    conn.execute("UPDATE aufgaben SET mail_verweis_id=NULL WHERE mail_verweis_id=?", (rid,))
                if table == "auftraege":   # nur, solange keine Zahlung erfasst ist: die offenen Zahlungen gehen mit
                    if conn.execute("SELECT 1 FROM zahlungen WHERE auftrag_id=? AND (status != 'Offen' OR IFNULL(finom_abgerechnet, 0))",
                                    (rid,)).fetchone():
                        raise BadRequest("Zu diesem Auftrag ist schon eine Zahlung erfasst. Bitte archivieren statt löschen.")
                    conn.execute("DELETE FROM zahlungen WHERE auftrag_id=?", (rid,))
                    conn.execute("DELETE FROM aufgaben WHERE auftrag_id=?", (rid,))   # die Aufgaben gehören zum Auftrag
                    conn.execute("UPDATE termine SET auftrag_id=NULL WHERE auftrag_id=?", (rid,))
                if table == "zahlungen":
                    if old["art"] != "Anzahlung":
                        raise BadRequest("Die Zahlung gehört zum Auftrag und lässt sich nicht einzeln löschen.")
                    if old["status"] != "Offen" or old["finom_abgerechnet"]:
                        raise BadRequest("Nur eine offene Anzahlung lässt sich löschen. Sonst bitte den Status ändern.")
                conn.execute(f"DELETE FROM {table} WHERE id=?", (rid,))
                if table == "zahlungen":
                    zahlung_sync(conn, old["auftrag_id"])
                if table in DATEI_TABELLEN:
                    datei_loeschen(old["datei"])
                audit(conn, user, "gelöscht", table, rid, audit_label(table, old),
                      {**{k: v for k, v in row_dict(old).items() if k not in AUDIT_SKIP and v not in (None, "")},
                       **({"Grund (gesperrter Monat)": grund} if grund else {})})
                return self.send_json({"ok": True})
        return self.send_json({"error": "Methode nicht erlaubt"}, 405)

    # -- Digitale Verträge: abschließen, mailen, nachprüfen ------------------
    def api_vertrag(self, method, did, was, user):
        with db() as conn:
            d = conn.execute("SELECT * FROM vertragsdokumente WHERE id=?", (did,)).fetchone()
            if not d:
                return self.send_json({"error": "Diesen Vertrag gibt es nicht."}, 404)
            if was == "tablet" and method == "POST":   # dieses Gerät auf den Vertrag sperren, bevor der Kunde es bekommt
                if d["status"] != "Entwurf":
                    raise BadRequest("Dieser Vertrag ist schon unterschrieben.")
                conn.execute("UPDATE sessions SET nur_vertrag=? WHERE token_hash=?", (did, token_hash(self.session_token())))
                audit(conn, user, "Tablet-Modus gestartet", "vertragsdokumente", did, d["titel"])
                return self.send_json({"ok": True, "nur_vertrag": did})
            if was == "pdf" and method == "GET":   # Entwurf zum Ausdrucken: leere Felder und Unterschriften als Linie, ohne Prüfsumme
                if d["status"] != "Entwurf":
                    raise BadRequest("Der unterschriebene Vertrag liegt als PDF unter Verträge.")
                werte = werte_normal(d["werte"])
                for k, v in auto_werte(conn, d["kunde_id"], d["kontakt_id"], d["auftrag_id"], d["person_id"]).items():
                    werte["felder"].setdefault(k, v)   # wie im Editor: leere Felder aus den aktuellen Daten
                logo = (VORLAGEN_DIR / "logo.jpg").read_bytes() if (VORLAGEN_DIR / "logo.jpg").is_file() else None
                pdf = vd.vertrag_pdf(vd.mit_konditionen(d["text"], d["konditionen"]), werte["felder"], werte["haken"], {},
                                     f"ENTWURF, nicht unterschrieben · {d['titel']} · Vertrag Nr. {d['id']} · Stand {datum_text(heute())}", [], logo)
                name = re.sub(r'[^\w.\- ()äöüÄÖÜß]', "_", f"Entwurf {d['titel']}")[:120] + ".pdf"
                art = "inline" if "ansehen=1" in urlparse(self.path).query else "attachment"
                self.send_response(200)
                self.send_header("Content-Type", "application/pdf")
                self.send_header("Content-Disposition", f"{art}; filename*=UTF-8''{quote(name)}")
                self.send_header("Content-Length", str(len(pdf)))
                self.send_header("Cache-Control", "private, no-store")
                self.end_headers()
                return self.wfile.write(pdf)
            if was == "auto" and method == "GET":   # aktuelle Werte aus Firma, Kunde, Kontakt, Auftrag und Person (füllt leere Felder im Editor)
                return self.send_json(auto_werte(conn, d["kunde_id"], d["kontakt_id"], d["auftrag_id"], d["person_id"]))
            if was == "pruefen" and method == "GET":
                if d["status"] != "Unterschrieben":
                    return self.send_json({"ok": False, "grund": "noch nicht unterschrieben"})
                return self.send_json({"ok": vertrag_nachpruefen(conn, d), "pruefsumme": d["pruefsumme"]})
            if was == "abschluss" and method == "POST":
                vertrag_abschliessen(conn, d, self.read_json(limit=8 * 1024 * 1024), user, self.client_ip(),
                                     self.headers.get("User-Agent") or "")
                return self.send_json(row_dict(conn.execute("SELECT * FROM vertragsdokumente WHERE id=?", (did,)).fetchone()))
            if was == "senden" and method == "POST":
                data = self.read_json()
                if d["status"] != "Unterschrieben":
                    raise BadRequest("Erst nach der Unterschrift lässt sich der Vertrag verschicken.")
                an = str(data.get("an") or "").strip()
                if not re.fullmatch(r"[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+", an):
                    raise BadRequest("Bitte eine gültige E-Mail-Adresse eingeben.")
                kid = data.get("konto")
                if not str(kid or "").isdigit():
                    raise BadRequest("Bitte ein Mailkonto wählen.")
                cfg = konto_cfg(conn, int(kid))
                v = conn.execute("SELECT datei, datei_name FROM vertraege WHERE id=?", (d["vertrag_id"],)).fetchone()
                pdf = (UPLOADS / v["datei"]).read_bytes()
                betreff = str(data.get("betreff") or d["titel"])[:200]
                koerper = str(data.get("text") or "")[:20000]
                text = koerper + (("\n\n" + cfg["signatur"]) if cfg["signatur"] else "")
                html = (f'<div style="font-family:Arial,Helvetica,sans-serif;font-size:14px;line-height:20px;color:#1a1a1a;">'
                        f'{htmlmod.escape(koerper).replace(chr(10), "<br>")}</div>' + (f'<div style="margin-top:16px;">{cfg["signatur_html"]}</div>' if cfg["signatur_html"] else "")) \
                    if cfg["signatur_html"] else None
                titel, name = d["titel"], v["datei_name"]
        out = {}
        err = pfm.send_mail(cfg, an, betreff, text, attachments=[(name, pdf, "application", "pdf")], out=out, html=html)
        if err:
            raise BadRequest(f"Versand fehlgeschlagen: {err}")
        hinweis = ""
        try:   # Kopie unter Gesendet, wie im Postfach
            import imaplib
            m, _ = pfm.postfach_open(cfg)
            try:
                sent = pfm.pf_role_folder(m, "sent")
                if sent and out.get("raw"):
                    m.append(imap_quote(sent), "(\\Seen)", imaplib.Time2Internaldate(time.time()), out["raw"])
            finally:
                with contextlib.suppress(Exception):
                    m.logout()
        except Exception as e:  # noqa
            hinweis = f"Verschickt, aber nicht unter Gesendet abgelegt ({type(e).__name__})."
        with db() as conn:
            audit(conn, user, "Vertrag per Mail verschickt", "vertragsdokumente", did, titel, {"An": an, "Von": cfg["adresse"]})
        return self.send_json({"ok": True, "hinweis": hinweis})

    # -- Shooting-Planung (/api/planung/<auftrag>[/vertraege]) --------------
    def api_planung(self, method, aid, was, user):
        with db() as conn:
            a = conn.execute("SELECT * FROM auftraege WHERE id=?", (aid,)).fetchone()
            if not a:
                return self.send_json({"error": "Diesen Auftrag gibt es nicht."}, 404)
            plan = shooting_plan(conn, a)
            if method == "PUT" and not was:
                data = self.read_json()
                art = data.get("art", plan["art"])
                if art not in SHOOTING_ARTEN:
                    raise BadRequest("Unbekannte Shooting-Art.")
                vals = {"art": art, "treffpunkt": str(data.get("treffpunkt", plan["treffpunkt"]) or "")[:300],
                        "notizen": str(data.get("notizen", plan["notizen"]) or "")[:5000], "geaendert_am": now_iso()}
                for k, mit_zeit in (("ablauf", True), ("motive", False), ("packliste", False)):
                    if k in data:
                        vals[k] = json.dumps(liste_normal(data[k], mit_zeit), ensure_ascii=False)
                conn.execute(f"UPDATE shootingplaene SET {', '.join(k + '=?' for k in vals)} WHERE id=?", [*vals.values(), plan["id"]])
                if art != plan["art"]:
                    audit(conn, user, "geändert", "shootingplaene", plan["id"], audit_label("auftraege", a), {"Shooting-Art": [plan["art"], art]})
                plan = shooting_plan(conn, a)
            elif method == "POST" and was == "vertraege":   # ausgewählte Verträge als Entwurf vorbereiten
                auswahl = self.read_json().get("auswahl")
                if not isinstance(auswahl, list) or not auswahl:
                    raise BadRequest("Bitte mindestens einen Vertrag auswählen.")
                offen = {(x["vorlage_id"], x["person_id"]): x for x in benoetigte_vertraege(conn, a, plan) if not x["doc_id"] and x["vorlage_id"]}
                neu = []
                for w in auswahl[:100]:
                    if not isinstance(w, dict):
                        continue
                    key = (w.get("vorlage_id"), w.get("person_id"))
                    x = offen.pop(key, None)
                    if not x:
                        continue   # nicht nötig oder schon vorbereitet
                    titel = None
                    if x["person_id"]:
                        titel = f"{x['vorlage_name']}: {x['person_name']}"
                    neu.append(speichern(conn, "vertragsdokumente", {"vorlage_id": x["vorlage_id"], "kunde_id": a["kunde_id"], "auftrag_id": aid,
                                                                     "person_id": x["person_id"], "titel": titel}, None, user)["id"])
                if not neu:
                    raise BadRequest("Diese Verträge sind schon vorbereitet.")
            elif method != "GET" or was:
                return self.send_json({"error": "Unbekannte Schnittstelle"}, 404)
            personen = [row_dict(r) for r in conn.execute("SELECT * FROM shooting_personen WHERE auftrag_id=? ORDER BY rolle, name, id", (aid,))]
            return self.send_json({"plan": {**row_dict(plan), **{k: json.loads(plan[k] or "[]") for k in ("ablauf", "motive", "packliste")}},
                                   "personen": personen, "vertraege": benoetigte_vertraege(conn, a, plan),
                                   "arten": {k: v for k, v in SHOOTING_ARTEN.items()}, "rollen": PERSONEN_ROLLEN})

    # -- Eigene Unterschrift (/api/unterschrift): einmal hinterlegen, wird bei Rolle Fotograf/Künstler eingesetzt --
    def api_unterschrift(self, method, user):
        with db() as conn:
            if method == "GET":
                bild = fotograf_unterschrift(conn)
                if not bild:
                    return self.send_json({"error": "Noch keine Unterschrift hinterlegt."}, 404)
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(bild)))
                self.send_header("Cache-Control", "private, no-store")
                self.end_headers()
                return self.wfile.write(bild)
            alt = get_setting(conn, "fotograf_unterschrift")
            if method == "PUT":
                bild = jpeg_aus_dataurl(self.read_json(limit=4 * 1024 * 1024).get("bild"))
                fname = secrets.token_hex(16) + ".jpg"
                (UPLOADS / fname).write_bytes(bild)
                set_setting(conn, "fotograf_unterschrift", fname)
                audit(conn, user, "Eigene Unterschrift hinterlegt", "settings", None, "Unterschrift")
            elif method == "DELETE":
                set_setting(conn, "fotograf_unterschrift", "")
                audit(conn, user, "Eigene Unterschrift entfernt", "settings", None, "Unterschrift")
            else:
                return self.send_json({"error": "Methode nicht erlaubt"}, 405)
        if alt:   # unterschriebene Verträge haben eine eigene Kopie, die alte Datei wird nicht mehr gebraucht
            datei_loeschen(alt)
        return self.send_json({"ok": True})

    # -- Fahrtenbuch (/api/fahrtenbuch/...) --------------------------------
    def api_fahrtenbuch(self, method, p, user):
        sub = p[0] if p else ""
        q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
        with db() as conn:
            if method == "GET" and sub == "pruefung":
                return self.send_json({str(r["id"]): km_pruefung(conn, r["id"]) for r in conn.execute("SELECT id FROM fahrzeuge")})
            if method == "GET" and sub == "auswertung":
                jahr = q.get("jahr") or ""
                fz = q.get("fahrzeug") or ""
                if not re.fullmatch(r"20[0-9]{2}", jahr) or not fz.isdigit():
                    raise BadRequest("Bitte Jahr und Fahrzeug angeben.")
                return self.send_json(fahrten_auswertung(conn, int(jahr), int(fz)))
            if method == "GET" and sub == "vorschlaege":
                return self.send_json(fahrt_vorschlaege(conn, heute()))
            if method == "POST" and sub == "import":
                data = self.read_json(limit=DATEI_MAX * 4 // 3 + 4096)
                m = re.match(r"^data:[\w/+.-]*;base64,(.*)$", str(data.get("data") or ""), re.S)
                if not m:
                    raise BadRequest("Ungültige Datei.")
                raw = base64.b64decode(m.group(1))
                if len(raw) > DATEI_MAX:
                    raise BadRequest("Die Datei ist zu groß.")
                if data.get("nur_vorschau"):
                    kopf, zeilen = import_csv_lesen(raw)
                    return self.send_json({"spalten": kopf, "zeilen": zeilen[:5], "anzahl": len(zeilen)})
                fz = data.get("fahrzeug_id")
                return self.send_json(import_fahrten(conn, int(fz) if str(fz or "").isdigit() else 0, raw, str(data.get("name") or "import.csv"),
                                                     data.get("zuordnung"), str(data.get("datumsformat") or ""), user))
            if len(p) == 3 and sub == "fahrt" and p[1].isdigit() and p[2] in ("punkte", "aenderungen"):
                fid = int(p[1])
                f = conn.execute("SELECT * FROM fahrten WHERE id=?", (fid,)).fetchone()
                if not f:
                    return self.send_json({"error": "Diese Fahrt gibt es nicht."}, 404)
                if p[2] == "aenderungen" and method == "GET":
                    return self.send_json([row_dict(r) for r in conn.execute("SELECT * FROM fahrt_aenderungen WHERE fahrt_id=? ORDER BY id", (fid,))])
                if p[2] == "punkte" and method == "POST":   # Punkte einer laufenden GPS-Aufzeichnung, in Paketen
                    if f["quelle"] != "GPS":
                        raise BadRequest("Zu dieser Fahrt lassen sich keine GPS-Punkte mehr speichern.")
                    pts = self.read_json(limit=4 * 1024 * 1024).get("punkte")
                    if not isinstance(pts, list) or len(pts) > 5000:
                        raise BadRequest("Ungültige Punkte.")
                    neu = 0
                    for x in pts:
                        try:
                            t = datetime.fromisoformat(str(x["t"]).replace("Z", "+00:00")).astimezone(TZ).replace(tzinfo=None).isoformat(timespec="seconds")
                            lat, lon, acc = float(x["lat"]), float(x["lon"]), float(x.get("acc") or 9999)
                        except (KeyError, TypeError, ValueError):
                            continue
                        if not (-90 <= lat <= 90 and -180 <= lon <= 180) or acc > GPS_MAX_UNGENAU_M:
                            continue   # ungenaue Punkte verwerfen
                        conn.execute("INSERT INTO fahrt_punkte (fahrt_id, zeit, lat, lon, genauigkeit) VALUES (?, ?, ?, ?, ?)", (fid, t, lat, lon, acc))
                        neu += 1
                    alle = [(r["zeit"], r["lat"], r["lon"]) for r in conn.execute("SELECT zeit, lat, lon FROM fahrt_punkte WHERE fahrt_id=? ORDER BY zeit, id", (fid,))]
                    meter, luecken = gps_strecke(alle)
                    conn.execute("UPDATE fahrten SET strecke_m=?, luecken=? WHERE id=?", (meter, len(luecken), fid))
                    return self.send_json({"gespeichert": neu, "strecke_m": meter, "luecken": len(luecken)})
                if p[2] == "punkte" and method == "GET":
                    alle = [(r["zeit"], r["lat"], r["lon"]) for r in conn.execute("SELECT zeit, lat, lon FROM fahrt_punkte WHERE fahrt_id=? ORDER BY zeit, id", (fid,))]
                    meter, luecken = gps_strecke(alle)
                    return self.send_json({"punkte": [[x[1], x[2], x[0]] for x in alle], "strecke_m": meter, "luecken": luecken})
        return self.send_json({"error": "Unbekannte Schnittstelle"}, 404)

    # -- Monatssperre (/api/sperren[/JJJJ-MM]) -----------------------------
    def api_sperren(self, method, p, user):
        with db() as conn:
            if method == "POST" and not p:
                monat = str(self.read_json().get("monat") or "")
                if not re.fullmatch(r"20[0-9]{2}-(0[1-9]|1[0-2])", monat):
                    raise BadRequest("Monat bitte als JJJJ-MM.")
                conn.execute("INSERT OR IGNORE INTO monats_sperren (monat, gesperrt_am) VALUES (?, ?)", (monat, now_iso()))
                audit(conn, user, "Monat gesperrt", "monats_sperren", None, monat)
            elif method == "DELETE" and len(p) == 1 and re.fullmatch(r"20[0-9]{2}-[0-9]{2}", p[0]):
                grund = (parse_qs(urlparse(self.path).query).get("grund") or [""])[0].strip()[:300]
                if not grund:
                    raise BadRequest("Entsperren nur mit Grund, er steht im Protokoll.")
                conn.execute("DELETE FROM monats_sperren WHERE monat=?", (p[0],))
                audit(conn, user, "Monat entsperrt", "monats_sperren", None, p[0], {"Grund": grund})
            elif method != "GET" or p:
                return self.send_json({"error": "Unbekannte Schnittstelle"}, 404)
            return self.send_json([row_dict(r) for r in conn.execute("SELECT * FROM monats_sperren ORDER BY monat DESC")])

    # -- Mailkonto: Passwort setzen, Verbindung prüfen ---------------------
    def api_mailkonto(self, method, kid, was, user):
        with db() as conn:
            if not conn.execute("SELECT 1 FROM mailkonten WHERE id=?", (kid,)).fetchone():
                return self.send_json({"error": "Dieses Mailkonto gibt es nicht."}, 404)
            if was == "passwort" and method == "PUT":
                pw = str(self.read_json().get("passwort") or "")
                if not pw or len(pw) > 300:
                    raise BadRequest("Bitte das Passwort eingeben.")
                secret_set(conn, f"mailkonto:{kid}", pw)
                audit(conn, user, "Passwort des Mailkontos gesetzt", "mailkonten", kid, "")
                PF_STATUS["daten"] = None
                return self.send_json({"ok": True})
            if was == "pruefen" and method == "POST":
                cfg = konto_cfg(conn, kid)
            else:
                return self.send_json({"error": "Methode nicht erlaubt"}, 405)
        return self.send_json(pfm.mail_account_check(cfg))   # meldet sich an SMTP und IMAP an, verschickt nichts

    # -- Postfach (/api/postfach/<sub>?konto=<id>), nach api_postfach im Hub --
    def api_postfach(self, method, p, user):
        sub = p[0] if p else ""
        q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
        if sub == "status" and method == "GET":
            return self.send_json(pf_status())
        if sub == "konten" and method == "GET":
            with db() as conn:
                return self.send_json([{"id": k["id"], "name": k["name"], "adresse": k["adresse"], "bereit": bool(k["smtp_password"] and k["imap"])}
                                       for k in aktive_konten(conn)])
        body = self.read_json() if method == "POST" else {}
        kid = str(q.get("konto") or body.get("konto") or "")
        if not kid.isdigit():
            raise BadRequest("Bitte ein Mailkonto wählen.")
        kid = int(kid)
        folder = str(q.get("folder") or body.get("folder") or "INBOX")[:200]
        uid = str(q.get("uid") or body.get("uid") or "")
        if uid and not uid.isdigit():
            raise BadRequest("Ungültige Mail.")
        with db() as conn:
            cfg = konto_cfg(conn, kid)
        m = None
        try:
            if sub == "verweis" and method == "POST":   # Mail mit Kunde oder Auftrag verknüpfen (gespeichert wird nur der Verweis)
                data = body
                with db() as conn:
                    out = speichern(conn, "mail_verweise", {"konto_id": kid, "ordner": folder, "message_id": str(data.get("message_id") or "")[:300],
                                                            "betreff": str(data.get("betreff") or "")[:250], "absender": str(data.get("absender") or "")[:250],
                                                            "kunde_id": data.get("kunde_id") or None, "auftrag_id": data.get("auftrag_id") or None}, None, user)
                return self.send_json(out, 201)
            if sub == "handled" and method == "POST":   # "Erledigt": in den Ordner Erledigt verschieben
                if not uid:
                    raise BadRequest("Ungültige Mail.")
                ok = pf_mark_handled(kid, int(uid), "als erledigt markiert") if folder == "INBOX" else True
                try:
                    moved = pfm.pf_move_to_done(folder, int(uid), cfg, str(body.get("dest") or "")[:200])
                except Exception as e:  # noqa
                    return self.send_json({"ok": ok, "moved": False, "note": f"Erledigt, aber nicht verschoben: {e}"})
                return self.send_json({"ok": ok, "moved": bool(moved), "folder": moved[0] if moved else folder, "uid": moved[1] if moved else int(uid)})
            if sub == "move" and method == "POST":   # in einen anderen Ordner verschieben (ohne Erledigt-Vermerk, wie Hub 5.21)
                target = str(body.get("target") or "")[:200]
                if not uid or not target or target == folder:
                    raise BadRequest("Bitte einen anderen Ordner wählen.")
                moved = pfm.pf_move_to_done(folder, int(uid), cfg, target, any_dest=True)
                if folder == "INBOX":
                    pf_mark_handled(kid, int(uid), "verschoben")
                with PF_STATUS_LOCK:
                    PF_STATUS["daten"] = None
                return self.send_json({"ok": True, "folder": moved[0] if moved else folder, "uid": moved[1] if moved else int(uid)})
            m, _ = pfm.postfach_open(cfg)
            if sub == "folder" and method == "POST":   # eigene Ordner: anlegen (auch als Unterordner), umbenennen oder verschieben, löschen (nur leer)
                return self.pf_ordner(m, cfg, body, user)
            if sub == "allread" and method == "POST":   # alle ungelesenen Mails des Ordners als gelesen (Hub 5.04)
                pfm.pf_select(m, folder, readonly=False)
                typ, res = m.uid("SEARCH", None, "UNSEEN")
                uids = (res[0] or b"").split() if typ == "OK" and res else []
                for i in range(0, len(uids), 500):   # in Blöcken, damit der Befehl nicht zu lang wird
                    m.uid("STORE", b",".join(uids[i:i + 500]).decode(), "+FLAGS", "(\\Seen)")
                with PF_STATUS_LOCK:
                    PF_STATUS["daten"] = None
                return self.send_json({"ok": True, "count": len(uids)})
            if sub == "draft" and method == "POST":   # Entwurf im Ordner Entwürfe speichern, der alte Entwurf wird ersetzt (Hub 5.11)
                import imaplib
                from email.message import EmailMessage
                from email.utils import formatdate, make_msgid
                drafts = pfm.pf_role_folder(m, "drafts")
                if not drafts:
                    raise BadRequest("Dieses Postfach hat keinen Ordner für Entwürfe.")
                one = lambda k, n: re.sub(r"[\r\n]+", " ", str(body.get(k) or "")).strip()[:n]   # noqa: E731 keine Zeilenumbrüche in Kopfzeilen
                msg = EmailMessage()
                msg["From"] = pfm.mail_sender(cfg)[0]
                for kopf, key in (("To", "to"), ("Cc", "cc")):
                    if one(key, 2000):
                        msg[kopf] = one(key, 2000)
                msg["Subject"] = one("subject", 250)
                msg["Date"], msg["Message-ID"] = formatdate(localtime=True), make_msgid()
                msg.set_content(str(body.get("body") or "")[:100000])
                typ, _ = m.append(imap_quote(drafts), "(\\Draft \\Seen)", imaplib.Time2Internaldate(time.time()), msg.as_bytes())
                if typ != "OK":
                    raise BadRequest("Entwurf konnte nicht gespeichert werden.")
                old = body.get("replace") if isinstance(body.get("replace"), dict) else {}
                if old:
                    with contextlib.suppress(Exception):
                        pfm.pf_drop_draft(m, str(old.get("folder") or "")[:200], old.get("uid"))
                return self.send_json({"ok": True, "folder": drafts})
            if sub == "folders" and method == "GET":
                if not pfm.pf_done_folder(m, create=False):   # Ordner "Erledigt" immer anzeigen
                    with contextlib.suppress(Exception):
                        pfm.pf_done_folder(m)
                folders = pfm.postfach_folders(m)
                for f in folders:
                    if not f["role"] and f["label"].upper().startswith("INBOX."):   # Strato und Co.: "INBOX.Kunden" als "Kunden" zeigen
                        f["label"] = f["label"][6:]
                    if f["role"] == "inbox":
                        typ, data = m.status(imap_quote(f["name"]), "(UNSEEN)")
                        mm = re.search(rb"UNSEEN (\d+)", data[0] if data else b"")
                        f["unseen"] = int(mm.group(1)) if mm else 0
                with db() as conn:
                    konten = [{"id": k["id"], "name": k["name"], "adresse": k["adresse"]} for k in aktive_konten(conn)]
                return self.send_json({"folders": folders, "konto": kid, "adresse": cfg["adresse"], "name": cfg["name"], "konten": konten,
                                       "signatur": cfg["signatur"], "quota": pfm.pf_quota(m)})
            if sub == "messages" and method == "GET":
                from email import policy
                from email.parser import BytesHeaderParser
                pfm.pf_select(m, folder)
                term = (q.get("q") or "").strip()[:100]
                if term:
                    m.literal = term.encode("utf-8")   # als Literal, damit auch Umlaute gesucht werden können
                    typ, data = m.uid("SEARCH", "CHARSET", "UTF-8", "TEXT")
                else:
                    typ, data = m.uid("SEARCH", None, "ALL")
                uids = (data[0] or b"").split()[::-1]
                page = int(q.get("page") or 0) if (q.get("page") or "0").isdigit() else 0
                sel = uids[page * pfm.PF_PAGE:(page + 1) * pfm.PF_PAGE]
                items = []
                if sel:
                    typ, data = m.uid("FETCH", b",".join(sel), "(UID FLAGS RFC822.SIZE BODYSTRUCTURE BODY.PEEK[HEADER.FIELDS (FROM TO SUBJECT DATE)])")
                    for x in data or []:
                        if not isinstance(x, tuple):
                            continue
                        meta = x[0]
                        um = re.search(rb"UID (\d+)", meta)
                        if not um:
                            continue
                        h = BytesHeaderParser(policy=policy.compat32).parsebytes(x[1])
                        fl = re.search(rb"FLAGS \(([^)]*)\)", meta)
                        flags = (fl.group(1) if fl else b"").decode()
                        low = meta.lower()
                        items.append({"uid": int(um.group(1)), "from": pf_head(h.get("From")), "to": pf_head(h.get("To")),
                                      "subject": pf_head(h.get("Subject")) or "(ohne Betreff)", "date": h.get("Date") or "",
                                      "seen": "\\Seen" in flags, "answered": "\\Answered" in flags, "flagged": "\\Flagged" in flags,
                                      "attachment": b'"attachment"' in low or b'("name"' in low or b'"filename"' in low})
                    items.sort(key=lambda i: -i["uid"])
                    with db() as conn:
                        frisch = {r["uid"]: r["status"] for r in conn.execute("SELECT uid, status FROM mail_eingang WHERE konto_id=?", (kid,))} if folder == "INBOX" else {}
                        for it in items:
                            it["inbox"] = frisch.get(it["uid"], "")
                            k_ = kunde_zur_adresse(conn, it["from"])
                            it["kunde"] = k_["kunde"] if k_ else ""
                return self.send_json({"folder": folder, "total": len(uids), "page": page, "pages": max(1, -(-len(uids) // pfm.PF_PAGE)), "items": items})
            if sub == "message" and method == "GET" and uid:
                msg, flags = pfm.pf_message(m, folder, uid, mark_seen=q.get("peek") != "1")
                mid = (msg.get("Message-ID") or "").strip()
                with db() as conn:
                    kunde = kunde_zur_adresse(conn, pf_head(msg.get("Reply-To")) or pf_head(msg.get("From")))
                    verweise = [row_dict(r) for r in conn.execute(
                        "SELECT v.*, k.name AS kunde, a.begegnung, a.datum FROM mail_verweise v LEFT JOIN kunden k ON k.id = v.kunde_id "
                        "LEFT JOIN auftraege a ON a.id = v.auftrag_id WHERE v.message_id=? AND v.message_id != '' ORDER BY v.id", (mid,))]
                    ib = conn.execute("SELECT status, aktion, erledigt_am FROM mail_eingang WHERE konto_id=? AND uid=? ORDER BY id DESC",
                                      (kid, int(uid))).fetchone() if folder == "INBOX" else None
                return self.send_json({"konto": kid, "uid": int(uid), "folder": folder, "message_id": mid, "kunde": kunde, "verweise": verweise,
                                       "inbox": row_dict(ib) if ib else None, "signatur": cfg["signatur"], "adresse": cfg["adresse"],
                                       "from": pf_head(msg.get("From")), "to": pf_head(msg.get("To")), "cc": pf_head(msg.get("Cc")),
                                       "reply_to": pf_head(msg.get("Reply-To")), "subject": pf_head(msg.get("Subject")) or "(ohne Betreff)",
                                       "date": msg.get("Date") or "", "text": pfm.pf_text(msg), "attachments": pfm.pf_attachments(msg),
                                       "answered": b"\\Answered" in flags, "draft": b"\\Draft" in flags})
            if sub == "finde" and method == "GET":   # Mail zu einem Verweis wiederfinden (sie kann inzwischen in Erledigt liegen)
                with db() as conn:
                    v = conn.execute("SELECT * FROM mail_verweise WHERE id=? AND konto_id=?", (int(q.get("verweis") or 0), kid)).fetchone()
                if not v or not v["message_id"]:
                    return self.send_json({"error": "Verweis nicht gefunden."}, 404)
                for f in [v["ordner"] or "INBOX"] + [x["name"] for x in pfm.postfach_folders(m) if x["name"] != v["ordner"]]:
                    with contextlib.suppress(Exception):
                        pfm.pf_select(m, f)
                        typ, d2 = m.uid("SEARCH", None, "HEADER", "Message-ID", v["message_id"])
                        found = (d2[0] or b"").split()
                        if found:
                            return self.send_json({"folder": f, "uid": int(found[-1])})
                return self.send_json({"error": "Die Mail ist im Postfach nicht mehr zu finden."}, 404)
            if sub == "attachment" and method == "GET" and uid and (q.get("i") or "").isdigit():
                msg, _ = pfm.pf_message(m, folder, uid, mark_seen=False)
                parts = list(msg.iter_attachments())
                i = int(q["i"])
                if i >= len(parts):
                    return self.send_json({"error": "Anhang nicht gefunden."}, 404)
                data = parts[i].get_payload(decode=True) or b""
                name = re.sub(r'[^\w.\- ()äöüÄÖÜß]', "_", pf_head(parts[i].get_filename() or "") or f"anhang-{i + 1}")[:150]
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")   # nie im Tool anzeigen (kein HTML/SVG im eigenen Kontext)
                self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(name)}")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return self.wfile.write(data)
            if sub == "flag" and method == "POST":
                if not uid:
                    raise BadRequest("Ungültige Mail.")
                pfm.pf_select(m, folder, readonly=False)
                flag = {"seen": "\\Seen", "flagged": "\\Flagged"}.get(body.get("flag") or "seen", "\\Seen")
                m.uid("STORE", uid, "+FLAGS" if body.get("value") else "-FLAGS", f"({flag})")
                with PF_STATUS_LOCK:
                    PF_STATUS["daten"] = None
                return self.send_json({"ok": True})
            if sub == "delete" and method == "POST":
                if not uid:
                    raise BadRequest("Ungültige Mail.")
                msg, _ = pfm.pf_message(m, folder, uid, mark_seen=False)
                trash = pfm.pf_role_folder(m, "trash")
                pfm.pf_select(m, folder, readonly=False)
                if trash and trash != folder:
                    typ, _ = m.uid("COPY", uid, imap_quote(trash))
                    if typ != "OK":
                        raise BadRequest("Verschieben in den Papierkorb fehlgeschlagen.")
                    aktion = "in den Papierkorb"
                else:
                    aktion = "endgültig gelöscht"
                m.uid("STORE", uid, "+FLAGS", "(\\Deleted)")
                m.expunge()
                if folder == "INBOX":
                    pf_mark_handled(kid, int(uid), "gelöscht")
                with db() as conn:
                    audit(conn, user, "Mail gelöscht", "postfach", kid, pf_head(msg.get("Subject"))[:100], {"Von": pf_head(msg.get("From")), "Wohin": aktion})
                return self.send_json({"ok": True, "action": aktion})
            if sub == "send" and method == "POST":
                return self.pf_senden(m, cfg, body, user)
            return self.send_json({"error": "Unbekannte Schnittstelle"}, 404)
        except PostfachError as e:
            return self.send_json({"error": str(e)}, 400)
        except BadRequest:
            raise
        except Exception as e:  # noqa
            return self.send_json({"error": f"Fehler beim Postfach: {type(e).__name__}: {e}"}, 502)
        finally:
            if m is not None:
                with contextlib.suppress(Exception):
                    m.logout()

    def pf_senden(self, m, cfg, data, user):
        """Antworten, Allen antworten, Weiterleiten, Neue Mail (wie im Hub). Absender: das gewählte Konto ("von")."""
        from email.utils import getaddresses
        addr_re = r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+"

        def addrs(v):
            out = [a for _, a in getaddresses([str(v or "")]) if a]
            return out if all(re.fullmatch(addr_re, a) for a in out) else None
        to, cc = addrs(data.get("to")), addrs(data.get("cc"))
        separate = bool(data.get("separate")) and bool(to) and len(to) > 1   # an jeden einzeln: jede Mail nennt nur den eigenen Empfänger
        subject = str(data.get("subject") or "").strip()[:250]
        text_body = str(data.get("body") or "")[:100000]
        qd = data.get("quote") if isinstance(data.get("quote"), dict) else {}
        q_head, q_text, q_fwd = str(qd.get("head") or "")[:2000], str(qd.get("text") or "")[:200000], bool(qd.get("forward"))
        if separate:
            to = list(dict.fromkeys(to + (cc or [])))
            cc = []
        if not to or cc is None or len(to) + len(cc) > (PF_BULK_MAX if separate else 20):
            raise BadRequest(f"Bitte gültige Empfänger angeben (mehrere mit Komma, höchstens 20, einzeln senden bis {PF_BULK_MAX}).")
        if not subject or not text_body.strip():
            raise BadRequest("Bitte Betreff und Text ausfüllen.")
        von = str(data.get("von") or cfg["id"])
        sender = cfg
        if von.isdigit() and int(von) != cfg["id"]:
            with db() as conn:
                sender = konto_cfg(conn, int(von))
        headers = {}
        reply = data.get("reply") if isinstance(data.get("reply"), dict) else None
        if reply and str(reply.get("uid") or "").isdigit():
            orig, _ = pfm.pf_message(m, str(reply.get("folder") or "INBOX")[:200], str(reply["uid"]), mark_seen=False)
            mid = (orig.get("Message-ID") or "").strip()
            if mid:
                headers = {"In-Reply-To": mid, "References": ((orig.get("References") or "") + " " + mid).strip()}
        sig = sender["signatur"] if data.get("signature", True) is not False else ""
        quoted = (q_text if q_fwd else "\n".join("> " + zeile for zeile in q_text.split("\n"))) if q_text else ""
        text = text_body.rstrip() + (("\n\n" + sig) if sig else "") + (("\n\n\n" + q_head + "\n" + quoted) if (q_head or quoted) else "")
        para = lambda t: htmlmod.escape(t).replace("\n", "<br>\n")  # noqa: E731
        html = ('<div style="font-family:Arial,Helvetica,sans-serif;font-size:14px;line-height:20px;color:#1a1a1a;">' + para(text_body.rstrip()) + "</div>"
                + ((f'<div style="margin-top:16px;">{sender["signatur_html"]}</div>' if sender.get("signatur_html") else
                    f'<div style="font-family:Arial,Helvetica,sans-serif;font-size:13px;line-height:19px;color:#444444;margin-top:16px;">{para(sig)}</div>') if sig else "")
                + ((f'<div style="font-family:Arial,Helvetica,sans-serif;font-size:13px;color:#555555;margin-top:20px;">{para(q_head)}</div>'
                    f'<blockquote style="margin:6px 0 0;padding-left:12px;border-left:3px solid #dddddd;color:#555555;font-family:Arial,Helvetica,sans-serif;font-size:13px;">{para(q_text)}</blockquote>')
                   if (q_head or q_text) else ""))
        draft = data.get("draft") if isinstance(data.get("draft"), dict) else None
        if draft:   # gesendeter Entwurf verschwindet aus Entwürfe
            with contextlib.suppress(Exception):
                pfm.pf_drop_draft(m, str(draft.get("folder") or "")[:200], draft.get("uid"))
        if separate:
            if len(to) > 5:
                threading.Thread(target=pf_send_einzeln, args=(sender, to, subject, text, html, user), daemon=True).start()
                return self.send_json({"ok": True, "von": sender["adresse"],
                                       "note": f"{len(to)} Mails werden jetzt einzeln verschickt. Du bekommst eine Nachricht, wenn alle raus sind."})
            ok, failed = pf_send_einzeln(sender, to, subject, text, html, user)
            if not ok:
                raise BadRequest("Versand fehlgeschlagen.")
            return self.send_json({"ok": True, "von": sender["adresse"], "note": f"{ok} Mails einzeln verschickt" + (f", nicht an: {', '.join(failed)}" if failed else "")})
        out = {}
        err = pfm.send_mail(sender, ", ".join(to), subject, text, headers=headers, cc=cc, out=out, html=html)
        if err:
            raise BadRequest(f"Versand fehlgeschlagen: {err}")
        note = ""
        try:
            if reply and str(reply.get("uid") or "").isdigit():
                pfm.pf_select(m, str(reply.get("folder") or "INBOX")[:200], readonly=False)
                m.uid("STORE", str(reply["uid"]), "+FLAGS", "(\\Answered)")
            if out.get("raw"):
                import imaplib
                box = m if sender["id"] == cfg["id"] else pfm.postfach_open(sender)[0]   # Kopie in "Gesendet" des Kontos, über das verschickt wurde
                try:
                    sent = pfm.pf_role_folder(box, "sent")
                    if sent:
                        box.append(imap_quote(sent), "(\\Seen)", imaplib.Time2Internaldate(time.time()), out["raw"])
                finally:
                    if box is not m:
                        with contextlib.suppress(Exception):
                            box.logout()
        except Exception as e:  # noqa
            note = f"Verschickt, aber nicht unter Gesendet abgelegt ({type(e).__name__})."
        src = data.get("source") if isinstance(data.get("source"), dict) else None
        if reply and str(reply.get("uid") or "").isdigit() and str(reply.get("folder") or "INBOX") == "INBOX":
            pf_mark_handled(cfg["id"], int(reply["uid"]), "beantwortet")
        elif src and str(src.get("uid") or "").isdigit() and str(src.get("folder") or "INBOX") == "INBOX":
            pf_mark_handled(cfg["id"], int(src["uid"]), "weitergeleitet")
        with db() as conn:
            audit(conn, user, "Mail gesendet", "postfach", sender["id"], subject[:100], {"An": ", ".join(to + cc), "Von": sender["adresse"]})
        return self.send_json({"ok": True, "note": note, "von": sender["adresse"]})

    def pf_ordner(self, m, cfg, body, user):
        """Eigene Ordner anlegen, umbenennen oder verschieben, löschen (nur leer, ohne Unterordner), wie Hub 5.20/5.21."""
        action = str(body.get("action") or "create")
        name = re.sub(r"\s+", " ", str(body.get("name") or "")).strip()
        parent = str(body.get("parent") or "")[:200]
        folders = pfm.postfach_folders(m)
        old = str(body.get("folder") or "")[:200]
        cur = next((x for x in folders if x["name"] == old and x["role"] == ""), None)
        wer = {"Postfach": cfg["adresse"]}
        if action not in ("create", "rename", "delete"):
            raise BadRequest("Unbekannte Aktion.")
        if action in ("rename", "delete") and not cur:
            raise BadRequest("Nur eigene Ordner lassen sich bearbeiten. Bitte die Seite neu laden.")
        if action == "delete":
            if cur["delim"] and any(x["name"].startswith(old + cur["delim"]) for x in folders):
                raise BadRequest("Der Ordner hat noch Unterordner. Bitte diese zuerst löschen oder verschieben.")
            typ, data = m.status(imap_quote(old), "(MESSAGES)")
            cnt = re.search(rb"MESSAGES (\d+)", data[0] if data and isinstance(data[0], bytes) else b"")
            if not cnt or int(cnt.group(1)):
                raise BadRequest(f"Der Ordner ist nicht leer ({int(cnt.group(1)) if cnt else '?'} Mails). Bitte die Mails zuerst verschieben oder löschen.")
            with contextlib.suppress(Exception):
                m.unsubscribe(imap_quote(old))
            typ, _d = m.delete(imap_quote(old))
            if typ != "OK":
                raise BadRequest("Der Mailserver hat den Ordner nicht gelöscht.")
            with db() as conn:
                audit(conn, user, "Ordner gelöscht", "postfach", cfg["id"], pfm.imap_utf7_decode(old)[:100], wer)
            return self.send_json({"ok": True})
        par = next((x for x in folders if x["name"] == parent), None) if parent else None
        if parent and not par:
            raise BadRequest("Den übergeordneten Ordner gibt es nicht mehr. Bitte die Seite neu laden.")
        delim = (par or cur or next((x for x in folders if x["delim"]), {})).get("delim") or "."
        if not 1 <= len(name) <= 60 or any(c in name for c in {delim, ".", "/", "\\", "*", "%", '"'}) or any(ord(c) < 32 for c in name):
            raise BadRequest("Bitte einen Namen mit höchstens 60 Zeichen, ohne Punkt, Schrägstrich, Stern, Prozent und Anführungszeichen.")
        enc = pfm.imap_utf7_encode(name)
        if action == "rename":
            if par and (parent == old or parent.startswith(old + delim)):
                raise BadRequest("Ein Ordner kann nicht in sich selbst oder seinen Unterordner verschoben werden.")
            top = "INBOX" + delim if not par and old.upper().startswith("INBOX" + delim) else ""   # Namensraum „INBOX.“ beibehalten
            new = par["name"] + delim + enc if par else top + enc
            if new == old:
                return self.send_json({"ok": True, "name": old})
            if new.lower() != old.lower() and new.lower() in {x["name"].lower() for x in folders}:
                raise BadRequest("Diesen Ordner gibt es schon.")
            typ, _d = m.rename(imap_quote(old), imap_quote(new))
            if typ != "OK":
                raise BadRequest("Der Mailserver hat den Ordner nicht umbenannt.")
            with contextlib.suppress(Exception):
                m.unsubscribe(imap_quote(old))
            for x in pfm.postfach_folders(m):   # neuer Name und Unterordner abonnieren (manche Programme zeigen nur Abonnierte)
                if x["name"] == new or x["name"].startswith(new + delim):
                    with contextlib.suppress(Exception):
                        m.subscribe(imap_quote(x["name"]))
            with db() as conn:
                like = re.sub(r"([%_\\])", r"\\\1", old + delim) + "%"   # Verweise auf Mails ziehen mit (auch Unterordner)
                conn.execute("UPDATE mail_verweise SET ordner=? || substr(ordner, ?) WHERE konto_id=? AND (ordner=? OR ordner LIKE ? ESCAPE '\\')",
                             (new, len(old) + 1, cfg["id"], old, like))
                audit(conn, user, "Ordner geändert", "postfach", cfg["id"], pfm.imap_utf7_decode(new)[:100],
                      {"Ordner": [pfm.imap_utf7_decode(old)[:100], pfm.imap_utf7_decode(new)[:100]], **wer})
            return self.send_json({"ok": True, "name": new})
        lower = {pfm.imap_utf7_decode(x["name"]).lower() for x in folders}
        full = par["name"] + delim + enc if par else enc
        if pfm.imap_utf7_decode(full).lower() in lower or (not par and ("inbox" + delim + name).lower() in lower):
            raise BadRequest("Diesen Ordner gibt es schon.")
        made = pfm.pf_create_folder(m, full, top=not par)
        if not made:
            raise BadRequest("Der Mailserver hat den Ordner nicht angelegt.")
        with db() as conn:
            audit(conn, user, "Ordner angelegt", "postfach", cfg["id"], pfm.imap_utf7_decode(made)[:100], wer)
        return self.send_json({"ok": True, "name": made})

    # -- Fremder Kalender (/api/kalender/fremd) -----------------------------
    def api_fremd(self, method, p, user):
        if method == "POST" and p == ["abrufen"]:
            fremd_abrufen()
        elif method == "PUT" and not p:
            url = str(self.read_json().get("url") or "").strip()
            if url.startswith("webcal://"):
                url = "https://" + url[len("webcal://"):]
            if not fremd_url_ok(url):
                raise BadRequest("Der Link muss mit https:// (oder webcal://) beginnen und auf einen Server im Internet zeigen.")
            with db() as conn:
                secret_set(conn, "ics_import_url", url)
                audit(conn, user, "Fremden Kalender eingetragen", "settings", None, urlparse(url).hostname or "")
            fremd_abrufen()
        elif method == "DELETE" and not p:
            with db() as conn:
                secret_set(conn, "ics_import_url", "")
                audit(conn, user, "Fremden Kalender entfernt", "settings", None, "")
            fremd_abrufen()
        elif method != "GET" or p:
            return self.send_json({"error": "Unbekannte Schnittstelle"}, 404)
        with db() as conn:
            url = secret_get(conn, "ics_import_url")
        with FREMD_LOCK:   # der Link selbst wird nie ausgegeben, nur der Servername
            return self.send_json({"aktiv": bool(url), "host": urlparse(url).hostname if url else "", "zeit": FREMD["zeit"],
                                   "fehler": FREMD["fehler"], "anzahl": len(FREMD["termine"])})

    # -- Push-Abos dieses Geräts (/api/push/...) ---------------------------
    def api_push(self, method, p):
        sub = p[0] if p else ""
        with db() as conn:
            if method == "GET" and sub == "key":
                _, pub = vapid_keys(conn)
                return self.send_json({"key": b64u(pub), "geraete": conn.execute("SELECT COUNT(*) FROM push_abos").fetchone()[0]})
            if method == "POST" and sub == "subscribe":
                data = self.read_json()
                ep, keys = str(data.get("endpoint") or ""), data.get("keys") or {}
                if not push_endpoint_ok(ep):
                    raise BadRequest("Dieser Push-Dienst wird nicht unterstützt.")
                try:
                    ec_pub_point(b64u_dec(keys.get("p256dh")))
                    if len(b64u_dec(keys.get("auth"))) != 16:
                        raise ValueError
                except (ValueError, TypeError, AttributeError):
                    raise BadRequest("Ungültiges Push-Abo.")
                conn.execute("DELETE FROM push_abos WHERE endpoint=?", (ep,))
                conn.execute("INSERT INTO push_abos (endpoint, p256dh, auth, geraet, angelegt_am) VALUES (?, ?, ?, ?, ?)",
                             (ep, keys["p256dh"], keys["auth"], (self.headers.get("User-Agent") or "")[:200], now_iso()))
                return self.send_json({"ok": True})
            if method == "POST" and sub == "unsubscribe":
                conn.execute("DELETE FROM push_abos WHERE endpoint=?", (str(self.read_json().get("endpoint") or ""),))
                return self.send_json({"ok": True})
        if method == "POST" and sub == "test":
            n = send_push("Studio-Tool", "Push-Mitteilungen funktionieren.", "/#/einstellungen", "test")
            return self.send_json({"ok": n > 0, "zugestellt": n})
        return self.send_json({"error": "Unbekannte Schnittstelle"}, 404)

    # -- Kalender-Abo (öffentlich, nur mit dem geheimen Link) -------------
    def ics_abo(self, tok):
        with db() as conn:
            soll = get_setting(conn, "ics_token_hash")
            if not soll or not hmac.compare_digest(soll, token_hash(tok)):
                time.sleep(0.3)
                return self.send_error(404)
            body = ics_kalender(conn).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/calendar; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "private, max-age=300")
        self.end_headers()
        return self.wfile.write(body)

    # -- Dateien zu Verträgen und Dokumenten (/api/datei/<tabelle>/<id>) ----
    def api_datei(self, method, table, rid, user):
        with db() as conn:
            r = conn.execute(f"SELECT * FROM {table} WHERE id=?", (rid,)).fetchone()
            if not r:
                return self.send_json({"error": "Diesen Eintrag gibt es nicht."}, 404)
            if method == "POST":
                data = self.read_json(limit=DATEI_MAX * 4 // 3 + 4096)
                grund = sperre_pruefen(conn, table, r, row_dict(r), data) if table == "ausgaben" else ""
                if table == "vertraege" and conn.execute("SELECT 1 FROM vertragsdokumente WHERE vertrag_id=?", (rid,)).fetchone():
                    raise BadRequest("Das PDF eines digital unterschriebenen Vertrags lässt sich nicht ersetzen.")
                fname, anzeige, groesse = datei_speichern(data.get("data"), data.get("name"), DATEI_TABELLEN[table])
                vals = {"datei": fname, "datei_name": anzeige}
                if table == "dokumente":
                    vals.update(groesse=groesse, hochgeladen_am=now_iso())
                conn.execute(f"UPDATE {table} SET {', '.join(k + '=?' for k in vals)} WHERE id=?", [*vals.values(), rid])
                audit(conn, user, "Datei hochgeladen", table, rid, anzeige, {"Größe": groesse, **({"Grund (gesperrter Monat)": grund} if grund else {})})
                alt = r["datei"]
                out = row_dict(conn.execute(f"SELECT * FROM {table} WHERE id=?", (rid,)).fetchone())
            elif method == "GET":
                if not r["datei"] or not (UPLOADS / r["datei"]).is_file():
                    return self.send_json({"error": "Keine Datei vorhanden."}, 404)
                body = (UPLOADS / r["datei"]).read_bytes()
                ctype = next(v[2] for v in DATEI_ARTEN.values() if r["datei"].endswith(v[1]))
                art = "attachment" if "download=1" in urlparse(self.path).query else "inline"
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Disposition", f"{art}; filename*=UTF-8''{quote(r['datei_name'] or r['datei'])}")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "private, no-store")
                self.end_headers()
                return self.wfile.write(body)
            else:
                return self.send_json({"error": "Methode nicht erlaubt"}, 405)
        if alt and alt != fname:   # erst nach dem Speichern: die alte Datei wird nicht mehr gebraucht
            datei_loeschen(alt)
        return self.send_json(out)

    # -- Eigenes Passwort ändern (/api/me/passwort) -------------------------
    def api_passwort(self, user):
        data = self.read_json()
        neu = str(data.get("neu") or "")[:200]
        with db() as conn:
            pw_hash = conn.execute("SELECT pw_hash FROM users WHERE id=?", (user["id"],)).fetchone()["pw_hash"]
        if not check_pw(str(data.get("alt") or "")[:200], pw_hash):
            ip_failed(self.client_ip())
            time.sleep(0.6)
            return self.send_json({"error": "Das aktuelle Passwort stimmt nicht."}, 400)
        prob = pw_problem(neu)
        if prob:
            raise BadRequest(prob)
        with db() as conn:
            conn.execute("UPDATE users SET pw_hash=? WHERE id=?", (hash_pw(neu), user["id"]))
            # andere Geräte müssen sich neu anmelden, diese Sitzung bleibt
            conn.execute("DELETE FROM sessions WHERE user_id=? AND token_hash != ?", (user["id"], token_hash(self.session_token())))
            audit(conn, user, "Passwort geändert", "users", user["id"], user["username"])
        return self.send_json({"ok": True})

    # -- Zwei-Faktor des eigenen Kontos (/api/me/2fa) ----------------------
    def api_twofa(self, method, p, user):
        what = p[0] if p else ""
        uid = user["id"]
        if method == "GET" and not what:
            with db() as conn:
                r = twofa_row(conn, uid)
                on = bool(r and r["enabled"])
                return self.send_json({"enabled": on, "required": twofa_required(conn),
                                       "recovery_left": len(json.loads(r["recovery"] or "[]")) if on else 0,
                                       "enabled_at": r["enabled_at"] if on else None})
        if method != "POST" or what not in ("setup", "enable", "recovery", "disable"):
            return self.send_json({"error": "Unbekannte Schnittstelle"}, 404)
        data = self.read_json()
        if what in ("setup", "recovery", "disable"):   # nur mit dem Passwort (schützt vor fremder Nutzung einer offenen Sitzung)
            with db() as conn:
                pw_hash = conn.execute("SELECT pw_hash FROM users WHERE id=?", (uid,)).fetchone()["pw_hash"]
            if not check_pw(str(data.get("password") or "")[:200], pw_hash):
                ip_failed(self.client_ip())
                time.sleep(0.6)
                return self.send_json({"error": "Das Passwort stimmt nicht."}, 400)
        with db() as conn:
            r = twofa_row(conn, uid)
            on = bool(r and r["enabled"])
            if what == "setup":
                if on:
                    return self.send_json({"error": "Die Zwei-Faktor-Anmeldung ist schon eingerichtet."}, 400)
                secret = base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")
                conn.execute("INSERT INTO user_2fa (user_id, enabled, pending_secret, pending_expires) VALUES (?, 0, ?, ?) "
                             "ON CONFLICT(user_id) DO UPDATE SET pending_secret=excluded.pending_secret, "
                             "pending_expires=excluded.pending_expires", (uid, secret, time.time() + 900))
                return self.send_json({"secret": secret, "uri": totp_uri(secret, user["username"]), "issuer": TOTP_ISSUER,
                                       "account": user["username"]})
            if what == "enable":
                if on:
                    return self.send_json({"error": "Die Zwei-Faktor-Anmeldung ist schon eingerichtet."}, 400)
                if not r or not r["pending_secret"] or (r["pending_expires"] or 0) < time.time():
                    return self.send_json({"error": "Die Einrichtung ist abgelaufen. Bitte noch einmal starten."}, 400)
                step = totp_match(r["pending_secret"], data.get("code"))
                if not step:
                    time.sleep(0.4)
                    return self.send_json({"error": "Der Code stimmt nicht. Prüfe, ob die Uhrzeit am Handy stimmt, "
                                                    "und gib den aktuellen Code ein."}, 400)
                codes, hashes = recovery_new()
                conn.execute("UPDATE user_2fa SET secret=pending_secret, pending_secret=NULL, pending_expires=NULL, enabled=1, "
                             "last_step=?, recovery=?, enabled_at=? WHERE user_id=?", (step, json.dumps(hashes), now_iso(), uid))
                # andere Geräte müssen sich neu anmelden, diese Sitzung bleibt
                conn.execute("DELETE FROM sessions WHERE user_id=? AND token_hash != ?", (uid, token_hash(self.session_token())))
                audit(conn, user, "Zwei-Faktor-Anmeldung eingerichtet", "users", uid, user["username"])
                return self.send_json({"ok": True, "codes": codes})
            if what == "recovery":
                if not on:
                    return self.send_json({"error": "Die Zwei-Faktor-Anmeldung ist nicht eingerichtet."}, 400)
                codes, hashes = recovery_new()
                conn.execute("UPDATE user_2fa SET recovery=? WHERE user_id=?", (json.dumps(hashes), uid))
                audit(conn, user, "Neue Wiederherstellungscodes", "users", uid, user["username"])
                return self.send_json({"ok": True, "codes": codes})
            # disable
            if not on:
                return self.send_json({"error": "Die Zwei-Faktor-Anmeldung ist nicht eingerichtet."}, 400)
            if twofa_required(conn):
                return self.send_json({"error": "Die Zwei-Faktor-Anmeldung ist Pflicht und lässt sich hier nicht ausschalten. "
                                                "Notfall: auf dem Server python server.py 2fa-reset <name>."}, 400)
            conn.execute("DELETE FROM user_2fa WHERE user_id=?", (uid,))
            audit(conn, user, "Zwei-Faktor-Anmeldung ausgeschaltet", "users", uid, user["username"])
            return self.send_json({"ok": True})


def cli():
    cmd = sys.argv[1]
    init_db()
    if cmd == "users":
        with db() as conn:
            for r in conn.execute("SELECT username, active, last_login FROM users ORDER BY id"):
                print(f"{r['username']:20} {'aktiv' if r['active'] else 'inaktiv':8} zuletzt: {r['last_login'] or '-'}")
        return
    if len(sys.argv) < 3:
        print(f"Aufruf: python server.py {cmd} <benutzername>")
        sys.exit(2)
    name = sys.argv[2]
    if cmd == "2fa-reset":
        try:
            twofa_reset(name)
        except ValueError as e:
            print(e)
            sys.exit(1)
        print(f"Zwei-Faktor-Anmeldung für {name} zurückgesetzt. Beim nächsten Login muss sie neu eingerichtet werden.")
        return
    pw = getpass.getpass("Neues Passwort (mindestens 10 Zeichen): ")
    if pw != getpass.getpass("Passwort wiederholen: "):
        print("Die Passwörter stimmen nicht überein.")
        sys.exit(1)
    try:
        if cmd == "adduser":
            create_user(name, pw)
            print(f"Benutzer {name} wurde angelegt.")
        else:
            set_password(name, pw)
            print(f"Passwort für {name} wurde gesetzt, alte Sitzungen sind abgemeldet.")
    except ValueError as e:
        print(e)
        sys.exit(1)


def make_server(host=HOST, port=PORT):
    init_db()
    bootstrap_admin()
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.daemon_threads = True
    return httpd


def main():
    if len(sys.argv) > 1 and sys.argv[1] in ("adduser", "passwd", "users", "2fa-reset"):
        return cli()
    httpd = make_server()
    threading.Thread(target=backup_loop, daemon=True).start()
    HINTERGRUND_EXTRA.append(pf_poll_alle)
    threading.Thread(target=hintergrund_loop, daemon=True).start()
    print("=" * 56)
    print(f"  {APP_NAME} {VERSION}")
    print(f"  Läuft unter http://{'127.0.0.1' if HOST in ('0.0.0.0', '::') else HOST}:{PORT}/")
    print(f"  Daten: {DATA}")
    if user_count() == 0:
        print("  Noch kein Benutzer. Anlegen mit: python server.py adduser <name>")
        print("  oder STUDIO_ADMIN_USER und STUDIO_ADMIN_PASSWORD in der .env setzen.")
    print("=" * 56, flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
