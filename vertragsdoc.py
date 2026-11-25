"""Digitale Verträge: Vorlagen lesen, Felder füllen, unterschriebenes PDF erzeugen. Nur Standardbibliothek.

Schreibweise der Vorlagen (siehe vorlagen/LIESMICH.md): "# Titel", "## Überschrift", "- Aufzählung", "[ ]" / "[x]" Ankreuzfeld,
"{{Bezeichnung}}" Feld, "{{Unterschrift: Rolle}}" Pflicht-Unterschrift, "{{Unterschrift?: Rolle}}" freiwillige Unterschrift.
Das PDF nutzt die Standardschrift Helvetica (in jedem PDF-Programm vorhanden) und bettet die Unterschriften als JPEG ein.
"""
import re
import zlib

FELD_RE = re.compile(r"\{\{\s*Unterschrift\??\s*:[^}]*\}\}|\{\{\s*([^{}]{1,80}?)\s*\}\}|\[( |x|X)\]")
SIG_RE = re.compile(r"\s*\{\{\s*Unterschrift(\?)?\s*:\s*([^{}]{1,80}?)\s*\}\}\s*")
FOTOGRAF_ROLLEN = ("fotograf", "künstler")   # diese Rollen bekommen die hinterlegte Unterschrift von Silas


KONDITIONEN_TITEL = "Besondere Vereinbarungen"


def mit_konditionen(text, konditionen):
    """Eigene Konditionen eines Vertrags als Abschnitt "Besondere Vereinbarungen" vor der ersten Unterschrift einfügen.
    Der freie Text bekommt keine Felder und Kästchen (sonst verschöbe sich die Nummerierung der Kästchen): { und [ werden ersetzt."""
    k = (konditionen or "").replace("\r\n", "\n").strip()
    if not k:
        return text
    sauber = "\n".join(z.replace("{", "(").replace("}", ")").replace("[", "(").replace("]", ")").rstrip() for z in k.split("\n"))
    abschnitt = f"## {KONDITIONEN_TITEL}\n{sauber}\n"
    zeilen = (text or "").replace("\r\n", "\n").split("\n")
    i = next((n for n, z in enumerate(zeilen) if SIG_RE.fullmatch(z.rstrip())), len(zeilen))
    return "\n".join(zeilen[:i]).rstrip("\n") + "\n\n" + abschnitt + "\n" + "\n".join(zeilen[i:])


def parse(text):
    """Text der Vorlage in Blöcke: titel, h, li, p (mit Teilen: str, {"feld"}, {"box"}), sig, leer."""
    bloecke, box = [], 0
    for roh in (text or "").replace("\r\n", "\n").replace("­", "").split("\n"):
        zeile = roh.rstrip()
        if not zeile.strip():
            bloecke.append({"t": "leer"})
            continue
        m = SIG_RE.fullmatch(zeile)
        if m:
            bloecke.append({"t": "sig", "rolle": m.group(2), "pflicht": not m.group(1)})
            continue
        t = "p"
        for pre, art in (("# ", "titel"), ("## ", "h"), ("- ", "li")):
            if zeile.startswith(pre):
                t, zeile = art, zeile[len(pre):]
                break
        teile, pos = [], 0
        for m in FELD_RE.finditer(zeile):
            if m.start() > pos:
                teile.append(zeile[pos:m.start()])
            if m.group(2) is not None:
                box += 1
                teile.append({"box": box, "vor": m.group(2) in "xX"})
            elif m.group(1):
                teile.append({"feld": m.group(1)})
            else:
                teile.append(m.group(0))   # Unterschrift mitten im Satz: bleibt als Text stehen
            pos = m.end()
        if pos < len(zeile):
            teile.append(zeile[pos:])
        bloecke.append({"t": t, "teile": teile})
    return bloecke


def felder(bloecke):
    """Feldbezeichnungen in der Reihenfolge des ersten Auftretens."""
    out = []
    for b in bloecke:
        for x in b.get("teile", []):
            if isinstance(x, dict) and "feld" in x and x["feld"] not in out:
                out.append(x["feld"])
    return out


def unterschriften(bloecke):
    return [{"rolle": b["rolle"], "pflicht": b["pflicht"]} for b in bloecke if b["t"] == "sig"]


def boxen(bloecke):
    return {str(x["box"]): x["vor"] for b in bloecke for x in b.get("teile", []) if isinstance(x, dict) and "box" in x}


def ist_fotograf(rolle):
    return rolle.strip().lower().startswith(FOTOGRAF_ROLLEN)


def titel(bloecke, ersatz="Vertrag"):
    for b in bloecke:
        if b["t"] in ("titel", "h") and b.get("teile"):
            return "".join(x if isinstance(x, str) else "" for x in b["teile"]).strip() or ersatz
    return ersatz


# ---------------------------------------------------------------------------
# PDF: A4, Helvetica (WinAnsi), Unterschriften und Logo als JPEG
# ---------------------------------------------------------------------------
_HELV = dict(zip(range(32, 127), (
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556, 556, 556, 556, 556,
    278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667,
    611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833,
    556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584)))
_HELV.update({0x80: 556, 0x84: 333, 0x91: 222, 0x92: 222, 0x93: 333, 0x94: 333, 0x95: 350, 0x96: 556, 0x97: 1000, 0xA7: 556, 0xB0: 400,
              0xD7: 584, 0xC4: 667, 0xD6: 778, 0xDC: 722, 0xE4: 556, 0xF6: 556, 0xFC: 556, 0xDF: 611, 0xE9: 556, 0xE8: 556, 0xC9: 667})
FETT_FAKTOR = 1.08   # shortcut: fette Schrift mit Sicherheitsaufschlag statt eigener Breitentabelle, reicht für sauberen Umbruch


def kodieren(s):
    return str(s).replace("­", "").replace("→", "->").encode("cp1252", "replace")


def breite(s, groesse, fett=False):
    return sum(_HELV.get(c, 600) for c in kodieren(s)) * groesse / 1000 * (FETT_FAKTOR if fett else 1)


def pdf_text(s):
    return kodieren(s).replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def jpeg_info(b):
    """Breite, Höhe, Farbkanäle eines JPEG (aus dem SOF-Marker). Ungültig: ValueError."""
    if b[:2] != b"\xff\xd8":
        raise ValueError("kein JPEG")
    i = 2
    while i + 9 < len(b):
        if b[i] != 0xFF:
            i += 1
            continue
        m = b[i + 1]
        if m in (0xC0, 0xC1, 0xC2):
            return int.from_bytes(b[i + 7:i + 9], "big"), int.from_bytes(b[i + 5:i + 7], "big"), b[i + 9]
        if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
            i += 2
            continue
        i += 2 + int.from_bytes(b[i + 2:i + 4], "big")
    raise ValueError("JPEG ohne Größenangabe")


class Pdf:
    B, H = 595.28, 841.89

    def __init__(self):
        self.seiten, self.bilder = [], {}

    def seite(self):
        self.seiten.append([])

    def _c(self, s):
        self.seiten[-1].append(s if isinstance(s, bytes) else s.encode("latin-1"))

    def text(self, x, y, s, groesse=10, fett=False, grau=0):
        self._c(f"BT {grau:.2f} g /{'F2' if fett else 'F1'} {groesse} Tf {x:.2f} {y:.2f} Td (".encode() + pdf_text(s) + b") Tj ET")

    def linie(self, x1, y1, x2, y2, w=0.6, grau=0):
        self._c(f"{grau:.2f} G {w} w {x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S")

    def kasten(self, x, y, w, h, kreuz=False):
        self._c(f"0 G 0.8 w {x:.2f} {y:.2f} {w:.2f} {h:.2f} re S")
        if kreuz:
            self.linie(x + 1.8, y + 1.8, x + w - 1.8, y + h - 1.8, 1.1)
            self.linie(x + 1.8, y + h - 1.8, x + w - 1.8, y + 1.8, 1.1)

    def bild(self, name, daten, x, y, w, h):
        if name not in self.bilder:
            self.bilder[name] = (daten, *jpeg_info(daten))
        self._c(f"q {w:.2f} 0 0 {h:.2f} {x:.2f} {y:.2f} cm /{name} Do Q")

    def bytes(self):
        objs = []

        def neu(inhalt):
            objs.append(inhalt)
            return len(objs)
        f1 = neu(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
        f2 = neu(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
        xo = {}
        for name, (daten, w, h, kanaele) in self.bilder.items():
            cs = "/DeviceGray" if kanaele == 1 else "/DeviceCMYK" if kanaele == 4 else "/DeviceRGB"
            xo[name] = neu(f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace {cs} /BitsPerComponent 8 "
                           f"/Filter /DCTDecode /Length {len(daten)} >>\nstream\n".encode() + daten + b"\nendstream")
        res = f"<< /Font << /F1 {f1} 0 R /F2 {f2} 0 R >> /XObject << {' '.join(f'/{n} {i} 0 R' for n, i in xo.items())} >> >>"
        pages_id = len(objs) + 1 + 2 * len(self.seiten)
        kids = []
        for inhalt in self.seiten:
            roh = zlib.compress(b"\n".join(inhalt))
            c = neu(f"<< /Length {len(roh)} /Filter /FlateDecode >>\nstream\n".encode() + roh + b"\nendstream")
            kids.append(neu(f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 {self.B} {self.H}] /Resources {res} /Contents {c} 0 R >>".encode()))
        assert neu(f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>".encode()) == pages_id
        cat = neu(f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode())
        out, xref = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"), []
        for i, inhalt in enumerate(objs, 1):
            xref.append(len(out))
            out += f"{i} 0 obj\n".encode() + inhalt + b"\nendobj\n"
        start = len(out)
        out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{x:010d} 00000 n \n".encode() for x in xref)
        out += f"trailer\n<< /Size {len(objs) + 1} /Root {cat} 0 R >>\nstartxref\n{start}\n%%EOF\n".encode()
        return bytes(out)


class Satz:
    """Fließtext mit Umbruch über mehrere Seiten."""
    L, R, OBEN, UNTEN = 56, 56, 78, 64

    def __init__(self, pdf, logo=None):
        self.pdf, self.logo, self.y = pdf, logo, 0
        self.neue_seite()

    @property
    def breite(self):
        return self.pdf.B - self.L - self.R

    def neue_seite(self):
        self.pdf.seite()
        if self.logo:
            w, h, _ = jpeg_info(self.logo)
            bh = 26
            self.pdf.bild("Logo", self.logo, self.pdf.B - self.R - bh * w / h, self.pdf.H - 30 - bh, bh * w / h, bh)
        self.y = self.pdf.H - self.OBEN

    def platz(self, h):
        if self.y - h < self.UNTEN:
            self.neue_seite()

    def absatz(self, teile, groesse=10, fett=False, einzug=0, punkt=False, werte=None, haken=None, abstand=3):
        """teile: str, {"feld": Name} oder {"box": Nr}. Feldwerte fett, leere Felder als Linie."""
        werte, haken = werte or {}, haken or {}
        zh = groesse * 1.38
        toks = []
        for x in teile:
            if isinstance(x, dict) and "box" in x:
                toks.append({"box": bool(haken.get(str(x["box"]), x.get("vor"))), "w": groesse * 0.9, "sp": False})
                continue
            if isinstance(x, dict):
                wert = str(werte.get(x["feld"], "") or "").strip()
                s, f = (wert, True) if wert else ("_______________", False)
            else:
                s, f = x, fett
            for m in re.finditer(r"\S+|\s+", s):
                if m.group().isspace():
                    if toks:
                        toks[-1]["sp"] = True
                else:
                    toks.append({"s": m.group(), "f": f, "w": breite(m.group(), groesse, f), "sp": False})
        x0 = self.L + einzug + (10 if punkt else 0)
        maxw = self.pdf.B - self.R - x0
        zeilen, akt, w = [], [], 0
        for t in toks:
            while "s" in t and t["w"] > maxw:   # überlanges Wort (zum Beispiel ein Link) hart trennen
                n = len(t["s"])
                while n > 1 and breite(t["s"][:n], groesse, t["f"]) > maxw:
                    n -= 1
                vorne = {**t, "s": t["s"][:n], "w": breite(t["s"][:n], groesse, t["f"]), "sp": False}
                if akt:
                    zeilen.append(akt)
                zeilen.append([vorne])
                akt, w = [], 0
                t = {**t, "s": t["s"][n:], "w": breite(t["s"][n:], groesse, t["f"])}
            sp = breite(" ", groesse) if akt and akt[-1]["sp"] else 0
            if akt and w + sp + t["w"] > maxw:
                zeilen.append(akt)
                akt, w, sp = [], 0, 0
            akt.append({**t, "x": w + sp})
            w += sp + t["w"]
        if akt:
            zeilen.append(akt)
        for i, z in enumerate(zeilen or [[]]):
            self.platz(zh)
            self.y -= zh
            if punkt and i == 0:
                self.pdf.text(self.L + einzug, self.y, "•", groesse)
            for t in z:
                if "box" in t:
                    self.pdf.kasten(x0 + t["x"], self.y - 1, groesse * 0.75, groesse * 0.75, t["box"])
                else:
                    self.pdf.text(x0 + t["x"], self.y, t["s"], groesse, t["f"])
        self.y -= abstand

    def unterschrift(self, rolle, sig):
        """sig: {"name", "zeit", "ort", "bild" (JPEG-Bytes)} oder None (freiwillig, nicht geleistet)."""
        if not sig:
            self.platz(18)
            self.y -= 14
            self.pdf.text(self.L, self.y, f"Unterschrift {rolle}: nicht geleistet (freiwillig)", 8.5, grau=0.45)
            self.y -= 4
            return
        self.platz(112)
        self.y -= 8
        w, h, _ = jpeg_info(sig["bild"])
        bh = 58
        bw = min(230, bh * w / h)
        bh = bw * h / w
        self.pdf.bild(f"U{abs(hash(sig['bild'])) % 10 ** 9}", sig["bild"], self.L, self.y - bh, bw, bh)
        self.y -= bh + 3
        self.pdf.linie(self.L, self.y, self.L + 250, self.y)
        self.y -= 12
        self.pdf.text(self.L, self.y, f"Unterschrift {rolle}" + (f": {sig['name']}" if sig.get("name") else ""), 9, True)
        self.y -= 12
        self.pdf.text(self.L, self.y, f"{sig.get('ort') or ''}{', ' if sig.get('ort') else ''}{sig.get('zeit_text', '')}", 9)
        self.y -= 10


def vertrag_pdf(text, werte, haken, sigs, kopf, protokoll, logo=None):
    """Fertiges PDF als Bytes. sigs: {Rolle: sig}. kopf: Fußzeile links. protokoll: [(Bezeichnung, Wert)] für das Abschlussprotokoll."""
    pdf = Pdf()
    s = Satz(pdf, logo)
    for b in parse(text):
        if b["t"] == "leer":
            s.y -= 5
        elif b["t"] == "titel":
            s.platz(40)
            s.absatz(b["teile"], 15, True, abstand=8)
        elif b["t"] == "h":
            s.platz(40)
            s.y -= 4
            s.absatz(b["teile"], 11, True, abstand=2)
        elif b["t"] == "li":
            s.absatz(b["teile"], 10, einzug=8, punkt=True, werte=werte, haken=haken, abstand=1)
        elif b["t"] == "p":
            s.absatz(b["teile"], 10, werte=werte, haken=haken, abstand=2)
        elif b["t"] == "sig":
            s.unterschrift(b["rolle"], sigs.get(b["rolle"]))
    if protokoll:   # Entwürfe zum Ausdrucken haben keins
        s.platz(60 + 13 * len(protokoll))
        s.y -= 18
        s.pdf.linie(s.L, s.y + 8, s.pdf.B - s.R, s.y + 8, 0.4, 0.6)
        s.absatz(["Abschlussprotokoll"], 10, True, abstand=2)
        for k, v in protokoll:
            s.absatz([f"{k}: ", str(v)], 8.5, abstand=0)
    n = len(pdf.seiten)
    for i in range(n):   # Fußzeile erst jetzt, die Seitenzahl steht erst am Ende fest; jede Seite kommt reihum ans Ende, n Runden = alte Reihenfolge
        pdf.seiten.append(pdf.seiten.pop(0))
        pdf.linie(56, 50, pdf.B - 56, 50, 0.4, 0.6)
        pdf.text(56, 38, kopf, 7.5, grau=0.35)
        rechts = f"Seite {i + 1} von {n}"
        pdf.text(pdf.B - 56 - breite(rechts, 7.5), 38, rechts, 7.5, grau=0.35)
    return pdf.bytes()
