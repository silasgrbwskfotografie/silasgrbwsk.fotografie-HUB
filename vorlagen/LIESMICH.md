# Vertragsvorlagen

Diese Dateien werden beim ersten Start des Studio-Tools als Vorlagen angelegt (danach im Tool unter Verträge, Vorlagen bearbeiten).
Der Text stammt wortgleich aus Silas' Verträgen (Ordner `1. Intern/Verträge`), nur Lücken, Kästchen und Unterschriftslinien sind ersetzt.

Erste Zeile: `Art: ...` (Art des Vertrags im Tool), zweite Zeile leer, danach der Text.

| Schreibweise | Bedeutung |
|---|---|
| `# Titel` | Titel des Vertrags |
| `## Überschrift` | Abschnitt |
| `- Text` | Aufzählung |
| `[ ]` oder `[x]` | Ankreuzfeld (leer oder vorausgewählt), auch mitten im Satz |
| `{{Bezeichnung}}` | Feld; gleiche Bezeichnung, gleicher Wert |
| `{{Unterschrift: Rolle}}` | Pflicht-Unterschrift; Rolle `Fotograf` oder `Künstler` setzt die hinterlegte eigene Unterschrift ein |
| `{{Unterschrift?: Rolle}}` | freiwillige Unterschrift (zum Beispiel Erziehungsberechtigte, Zeuge) |
| Leerzeile | neuer Absatz |

Felder, die das Tool selbst füllt: `Fotograf Name`, `Fotograf Firma`, `Fotograf Straße`, `Fotograf PLZ Ort`, `Fotograf E-Mail`,
`Fotograf Telefon` (aus den Einstellungen), `Kunde`, `Ansprechpartner`, `Kunde E-Mail`, `Kunde Telefon` (aus Kunde und Kontakt),
`Datum`, `Ort`, `Betrag` (aus dem Auftrag), `Heute`.
