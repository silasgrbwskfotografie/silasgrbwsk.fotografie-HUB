# Änderungen

Die oberste Versionsnummer muss mit `VERSION` in `server.py` übereinstimmen (prüft die automatische Prüfung bei jedem Push).

## 0.29 (30.11.2026)
- Automatische Prüfung bei jedem Push (GitHub Actions, `.github/workflows/pruefen.yml`): Syntax von Python und JavaScript,
  gleiche Versionsnummer in `server.py` und hier, alle Tests und ein Rauchtest gegen einen frischen Testserver (`tests/smoke.py`)
- Rauchtest: Start mit leerer Datenbank, Kopfzeilen (CSP, nosniff), Sperren ohne Anmeldung und ohne CSRF-Kopfzeile,
  Pflicht zur Zwei-Faktor-Anmeldung, verbotener Upload, Export ohne Bestätigung, am Ende keine Serverfehler
- Changelog und Arbeitsregeln in der CLAUDE.md ergänzt

## 0.28 (30.11.2026)
- Angemeldete Geräte unter Sicherheit: Gerät, IP, letzte Nutzung, seit wann; einzeln oder alle anderen abmelden
- Abmeldung nach 7 Tagen ohne Nutzung (längstens 30 Tage)
- Sicherheitswarnungen per Push und im Protokoll: neues Gerät, gesperrtes Konto, viele Fehlversuche einer IP, Export; gleiche Warnung höchstens alle 30 Minuten
- Exporte (Einnahmen, Ausgaben, Belege, Fahrten, Umsatz) nur nach erneuter Bestätigung mit Code: einmaliger Schein, 2 Minuten
- Tests ohne echtes Netz

## 0.27 (30.11.2026)
- Tablet-Modus serverseitig: beim Unterschreiben ist die Sitzung des Geräts auf diesen einen Vertrag gesperrt, Entsperren nur mit 2FA-Code
- Rechnung per Mail: Betreff mit Auftrag, Datum und Ort

## 0.26 (30.11.2026)
- Unerwartete Serverfehler: allgemeine Meldung an den Browser, Details ins Server-Log; Fehler-Übersicht der letzten 100 Fehler (Verwaltung, Fehler)
- Docker-Update mit `--pull` (Sicherheitsupdates des Grundsystems)

## 0.25 (30.11.2026)
- Rechnung per Mail senden (Auftrag, Kundenkarte, Mail): Finom-Link, Standardtext als Vorlage, auf Wunsch Galerie-Link

## 0.24 (30.11.2026)
- Mail-Signatur im Design wie im Emden Tigers Hub (Logo, Gold, Symbole, Webseite), Bilder öffentlich unter `/signatur/`

## 0.23 (29.11.2026)
- Fehlermeldungen erscheinen im offenen Fenster (lagen vorher unsichtbar dahinter), leere Pflichtfelder werden angezeigt

## 0.22 (25.11.2026)
- Eigene Konditionen in Verträgen („Besondere Vereinbarungen“ vor den Unterschriften) mit Bausteinen

## 0.21 (25.11.2026)
- Vertragsentwurf als PDF ansehen und herunterladen; Start wartet auf alle Skripte (behebt leere Seiten)

## 0.20 (25.11.2026)
- Abbrechen beim Unterschreiben führt zurück; Hinweis auf neue Version; Finanzen, Zahlungen und Umsatz ausgeblendet

## 0.19 (25.11.2026)
- Verträge ansehen (ohne Eingabefelder), Kunde und Auftrag ändern, neue Fassung für unterschriebene Verträge

## 0.18 (25.11.2026)
- Vertragseditor zeigt vorausgefüllte Werte und füllt leere Felder aus aktuellen Firmen- und Kundendaten

## 0.17 (25.11.2026)
- Kundenformular je Art wie in Finom (Verein, Sparte, Unternehmen, natürliche Person), Kundennummer

## 0.16 (25.11.2026)
- Kundendaten für Verträge, Auftrag ohne Paket (eigene Angabe), Pakete aus der Preisliste 2026

## 0.15 (25.11.2026)
- Übernahmen aus dem Emden Tigers Hub: Design hell/dunkel, Menü oben, Startseite aus Widgets, Postfach-Funktionen, Notizen, scrypt 2^15

## 0.14 (25.11.2026)
- Shooting-Planung mit Vertragspaketen, Vorlage Eventshooting

## 0.13 (25.11.2026)
- Digitale Verträge: Vorlagen, Editor, Unterschrift auf dem Tablet, PDF mit Prüfsumme

## Bis 0.12 (13. bis 14.11.2026)
- Phasen 1 bis 11: Grundgerüst mit Anmeldung und Zwei-Faktor, Kunden und Aufträge, Zahlungen, Bildauslieferung, Verträge und Dokumente,
  Startseite und Kalender, iPhone-App mit Push, Termine und Aufgaben, Postfach, Ausgaben, Fahrtenbuch
