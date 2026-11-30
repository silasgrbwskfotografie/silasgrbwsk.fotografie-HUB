/* Studio-Tool: Seiten ab Phase 2 (Kunden, Aufträge, Einstellungen) und der Bearbeiten-Dialog (wie editRecord im Hub) */

/* ---------- Geld eingeben: "67,20" <-> 6720 Cent ---------- */
function centVon(text) {
  const t = String(text ?? '').replace(/[\s€]/g, '');
  if (t === '') return '';
  const m = /^(\d{1,7})(?:[.,](\d{1,2}))?$/.exec(t);
  if (!m) throw new Error('Betrag bitte in der Form 12,34 eingeben.');
  return Number(m[1]) * 100 + Number((m[2] || '').padEnd(2, '0'));
}
function euroEingabe(cent) {
  return cent === '' || cent == null ? '' : euro(cent).replace(' €', '').replace(/\./g, '');
}

/* ---------- Formularfelder ----------
   Feld: { key, label, type: text|number|euro|date|time|email|select|textarea|check, options: [[wert, text]], required, full, list, def } */
function fieldHtml(f, val) {
  const id = 'f_' + f.key;
  const req = f.required ? ' required' : '';
  const v = val ?? '';
  if (f.type === 'check') {
    return `<div class="field${f.full ? ' full' : ''}"><label class="check"><input type="checkbox" id="${id}" name="${f.key}"${Number(v) ? ' checked' : ''}> ${esc(f.label)}</label></div>`;
  }
  if (f.type === 'radio') {
    return `<div class="field${f.full ? ' full' : ''}"><span class="lbl">${esc(f.label)}</span><div class="radio-row">${f.options.map(([w, t]) =>
      `<label class="check"><input type="radio" name="${f.key}" value="${esc(w)}"${String(w) === String(v) ? ' checked' : ''}> ${esc(t)}</label>`).join('')}</div></div>`;
  }
  if (f.type === 'file') {
    return `<div class="field${f.full ? ' full' : ''}"><label for="${id}">${esc(f.label)}</label>
      <input class="input" id="${id}" name="${f.key}" type="file" accept="${esc(f.accept || '')}">${v ? `<span class="muted small">Vorhanden: ${esc(v)}. Eine neue Datei ersetzt sie.</span>` : ''}</div>`;
  }
  let input;
  if (f.type === 'select') {
    input = `<select class="input" id="${id}" name="${f.key}"${req}>` + f.options.map(([w, t]) =>
      `<option value="${esc(w)}"${String(w) === String(v) ? ' selected' : ''}>${esc(t)}</option>`).join('') + '</select>';
  } else if (f.type === 'textarea') {
    input = `<textarea class="input" id="${id}" name="${f.key}" rows="3">${esc(v)}</textarea>`;
  } else if (f.type === 'euro') {
    input = `<input class="input" id="${id}" name="${f.key}" inputmode="decimal" value="${esc(euroEingabe(v))}" placeholder="0,00"${req}>`;
  } else if (f.type === 'number') {
    input = `<input class="input" id="${id}" name="${f.key}" type="number" min="0" step="1" inputmode="numeric" value="${esc(v)}"${req}>`;
  } else {
    const list = f.list ? ` list="${id}_l"` : '';
    input = `<input class="input" id="${id}" name="${f.key}" type="${f.type || 'text'}" value="${esc(v)}"${list}${req}>`
      + (f.list ? `<datalist id="${id}_l">${f.list.map(x => `<option value="${esc(x)}">`).join('')}</datalist>` : '');
  }
  return `<div class="field${f.full ? ' full' : ''}"><label for="${id}">${esc(f.label)}</label>${input}</div>`;
}

function readForm(form, fields) {
  const out = {};
  for (const f of fields) {
    if (f.type === 'file') continue;   // Dateien lädt editRecord nach dem Speichern hoch
    const el = form.elements[f.key];
    if (!el) continue;
    out[f.key] = f.type === 'check' ? (el.checked ? 1 : 0) : f.type === 'euro' ? centVon(el.value) : el.value.trim();
  }
  return out;
}

/* Dialog zum Anlegen und Bearbeiten. opts: fix (feste Werte), extra (HTML unter den Feldern), bind(form),
   danach(was, gespeichert) statt Neuzeichnen der Seite. was: 'save' | 'arch' | 'del'. ohneLoeschen: kein Löschknopf.
   umwandeln(daten): Daten vor dem Senden umbauen, ein Fehler erscheint als Meldung */
function editRecord(table, title, fields, rec = {}, opts = {}) {
  const dlg = $('#modal');
  const archivierbar = rec.id && 'archiviert' in rec;
  dlg.innerHTML = `<form class="modal-box"><h2>${esc(title)}</h2>
    <div class="form-grid">${fields.map(f => fieldHtml(f, rec[f.key] ?? f.def)).join('')}</div>${opts.extra || ''}
    <div class="modal-foot"><span class="btn-row">
      ${rec.id && !opts.ohneLoeschen ? '<button type="button" class="btn danger" data-act="del">Löschen</button>' : ''}
      ${archivierbar ? `<button type="button" class="btn" data-act="arch">${rec.archiviert ? 'Wiederherstellen' : 'Archivieren'}</button>` : ''}
    </span><span class="btn-row"><button type="button" class="btn" data-act="close">Abbrechen</button>
      <button class="btn primary">Speichern</button></span></div></form>`;
  const form = $('form', dlg);
  // Leeres Pflichtfeld oder falsches Format: Feld ins Bild holen und nennen (auf dem iPad bleibt die Browser-Blase sonst oft unsichtbar)
  form.addEventListener('invalid', (ev) => {
    if (form._invalidGemeldet) return;
    form._invalidGemeldet = true;
    setTimeout(() => { form._invalidGemeldet = false; }, 50);
    const el = ev.target;
    el.scrollIntoView({ block: 'center' });
    const label = el.closest('.field')?.querySelector('label, .lbl')?.textContent.trim() || 'Feld';
    toast(`${label}: ${el.validationMessage || 'bitte ausfüllen'}`);
  }, true);
  const fertig = (msg, was, r) => { dlg.close(); toast(msg); (opts.danach || router)(was, r); };
  const url = table + (rec.id ? '/' + rec.id : '');
  form.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    try {
      let body = { ...readForm(form, fields), ...(opts.fix || {}) };
      if (opts.umwandeln) body = opts.umwandeln(body);
      let r;
      try { r = await api(url, rec.id ? 'PUT' : 'POST', body); }
      catch (e) {
        if (!/ist gesperrt/.test(e.message)) throw e;
        const grund = prompt(e.message + '\n\nGrund für die Änderung:');
        if (!grund) return;
        r = await api(url, rec.id ? 'PUT' : 'POST', { ...body, sperr_grund: grund });
      }
      try {
        for (const f of fields.filter(x => x.type === 'file')) {
          const file = form.elements[f.key].files[0];
          if (file) await dateiHochladen(table, r.id, file);
        }
      } catch (e) {   // der Eintrag ist schon gespeichert: Dialog schließen, sonst legt ein zweiter Versuch ihn doppelt an
        return fertig('Gespeichert, aber ohne Datei: ' + e.message, 'save', r);
      }
      const ue = (r && r.ueberschneidungen) || [];
      fertig(ue.length ? 'Gespeichert. Achtung, zur selben Zeit: ' + ue.map(x => x.titel).join(', ') : 'Gespeichert', 'save', r);
    } catch (e) { toast(e.message); }
  });
  form.addEventListener('click', async (ev) => {
    const act = ev.target.dataset.act;
    if (act === 'close') return dlg.close();
    try {
      if (act === 'arch') { await api(url, 'PUT', { archiviert: rec.archiviert ? 0 : 1 }); fertig(rec.archiviert ? 'Wiederhergestellt' : 'Archiviert', 'arch'); }
      if (act === 'del' && confirm('Diesen Eintrag endgültig löschen? Das lässt sich nicht rückgängig machen.')) {
        try { await api(url, 'DELETE'); }
        catch (e) {
          if (!/ist gesperrt/.test(e.message)) throw e;
          const grund = prompt(e.message + '\n\nGrund für das Löschen:');
          if (!grund) return;
          await api(url + '?grund=' + encodeURIComponent(grund), 'DELETE');
        }
        fertig('Gelöscht', 'del');
      }
    } catch (e) { toast(e.message); }
  });
  if (opts.bind) opts.bind(form);
  dlg.showModal();
}

/* Filter bleiben beim Neuzeichnen einer Seite erhalten */
const Filter = { kSuche: '', kArchiv: false, aKunde: '', aStatus: '', aVon: '', aBis: '', aArchiv: false };
const STATUS_AUFTRAG = ['Angefragt', 'Bestätigt', 'Fotografiert', 'Geliefert', 'Abgeschlossen', 'Abgesagt'];
const KUNDEN_TYPEN = ['Verein', 'Sparte', 'Firma', 'Einzelperson'];
const KUNDEN_TYP_TEXT = { Verein: 'Verein', Sparte: 'Sparte eines Vereins', Firma: 'Unternehmen', Einzelperson: 'Natürliche Person' };
const VORWAHLEN = ['+49', '+31', '+43', '+41', '+45', '+32', '+33', '+44', '+48', '+352'];
const byId = (list, id) => list.find(x => x.id == id);

/* ---------- Kunden ---------- */
App.pages.kunden = async (view) => {
  const [kunden, kontakte, auftraege] = await Promise.all([api('kunden'), api('kontakte'), api('auftraege')]);
  // Felder je Art (wie in Finom): Unternehmen, Verein und Sparte haben Firmenangaben, die natürliche Person Vor- und Nachname
  const ORG = ['Verein', 'Sparte', 'Firma'], PERSON = ['Einzelperson'];
  const kundeFelder = (k) => [
    { key: 'typ', label: 'Art', type: 'radio', full: true, options: KUNDEN_TYPEN.map(t => [t, KUNDEN_TYP_TEXT[t]]), def: 'Verein' },
    { key: 'parent_id', label: 'Gehört zu Verein', type: 'select', nur: ['Sparte'],
      options: [['', 'bitte wählen']].concat(kunden.filter(x => !x.parent_id && x.id !== k.id).map(x => [x.id, x.name])) },
    { key: 'land', label: 'Land', def: 'Deutschland', full: true },
    { key: 'name', label: 'Name', nur: ORG, pflicht: true, full: true },
    { key: 'vorname', label: 'Vorname', nur: PERSON, pflicht: true },
    { key: 'nachname', label: 'Nachname', nur: PERSON, pflicht: true },
    { key: 'ust_id', label: 'USt-ID', nur: ORG },
    { key: 'steuernummer', label: 'Steuernummer' },
    { key: 'vereinsregister', label: 'Vereinsregister (zum Beispiel VR 1234, Amtsgericht Aurich)', nur: ['Verein'], full: true },
    { key: 'vertreten_durch', label: 'Vertreten durch (Vorstand, Geschäftsführung)', nur: ORG, full: true },
    { key: 'strasse', label: 'Straße', pflicht: true },
    { key: 'hausnummer', label: 'Nr.' },
    { key: 'plz', label: 'Postleitzahl', pflicht: true },
    { key: 'ort', label: 'Ort', pflicht: true },
    { key: 'ansprechpartner', label: 'Name des Ansprechpartners' },
    { key: 'email', label: 'E-Mail-Adresse', type: 'email', pflicht: true },
    { key: 'vorwahl', label: 'Vorwahl', type: 'select', options: VORWAHLEN.map(x => [x, x]), def: '+49' },
    { key: 'telefon', label: 'Telefonnummer', type: 'tel' },
    { key: 'website', label: 'Website oder Instagram' },
    { key: 'geburtsdatum', label: 'Geburtsdatum', type: 'date', nur: PERSON },
    { key: 'kundennummer', label: 'Kundennummer (leer: wird vergeben)' },
    { key: 'notizen', label: 'Notizen', type: 'textarea', full: true },
  ];
  const kundeExtra = '<p class="muted small">Anschrift, E-Mail, Telefon und Geburtsdatum füllen die digitalen Verträge automatisch aus.</p>';
  // Telefon: Vorwahl getrennt wählen (+49 ...), gespeichert als eine Nummer
  const kundeRec = (k) => {
    const m = /^(\+\d{1,3})\s*(.*)$/.exec(k.telefon || '');
    return { ...k, vorwahl: m ? m[1] : '+49', telefon: m ? m[2] : (k.telefon || '') };
  };
  const kundeOpts = {
    extra: kundeExtra,
    bind: (form) => {
      const felder = kundeFelder({});
      const zeigen = () => {
        const typ = form.elements.typ.value;
        for (const f of felder) {
          const el = form.elements[f.key];
          if (!el || !el.closest) continue;
          const an = !f.nur || f.nur.includes(typ);
          el.closest('.field').classList.toggle('hidden', !an);
          el.required = an && !!f.pflicht;
        }
        form.querySelector('[for="f_name"]').textContent = { Verein: 'Vereinsname', Sparte: 'Name der Sparte', Firma: 'Firmenname' }[typ] || 'Name';
        form.querySelector('[for="f_steuernummer"]').textContent = typ === 'Einzelperson' ? 'Steuerkennzeichen' : 'Steuernummer';
      };
      form.addEventListener('change', (ev) => { if (ev.target.name === 'typ') zeigen(); });
      zeigen();
    },
    umwandeln: (d) => {
      const { vorwahl, ...rest } = d;
      const nr = (d.telefon || '').trim().replace(/^0+/, '');
      rest.telefon = nr ? (nr.startsWith('+') ? nr : `${vorwahl} ${nr}`) : '';
      if (d.typ === 'Einzelperson') rest.name = [d.vorname, d.nachname].filter(Boolean).join(' ');
      else { rest.vorname = ''; rest.nachname = ''; }
      if (d.typ !== 'Sparte') rest.parent_id = '';
      return rest;
    },
  };
  const kontaktFelder = [
    { key: 'name', label: 'Name', required: true },
    { key: 'rolle', label: 'Rolle (zum Beispiel Trainer, Zahler)' },
    { key: 'telefon', label: 'Telefon', type: 'tel' },
    { key: 'email', label: 'E-Mail', type: 'email' },
    { key: 'instagram', label: 'Instagram' },
    { key: 'notizen', label: 'Notizen', type: 'textarea', full: true },
  ];
  view.innerHTML = head('Kunden', 'Vereine, Sparten und Einzelpersonen mit Ansprechpersonen')
    + `<div class="toolbar"><button class="btn primary" id="kNeu">Kunde anlegen</button>
      <input class="input" id="kSuche" type="search" placeholder="Suchen" aria-label="Kunden suchen" value="${esc(Filter.kSuche)}">
      <label class="check"><input type="checkbox" id="kArchiv"${Filter.kArchiv ? ' checked' : ''}> Archivierte zeigen</label></div>
      <div class="grid" id="kListe"></div>`;
  const draw = () => {
    const q = Filter.kSuche.toLowerCase();
    const passt = k => (Filter.kArchiv || !k.archiviert) && (!q || k.name.toLowerCase().includes(q)
      || kontakte.some(c => c.kunde_id === k.id && (c.name || '').toLowerCase().includes(q)));
    const liste = kunden.filter(passt);
    $('#kListe').innerHTML = liste.length ? liste.map(k => {
      const eltern = k.parent_id ? byId(kunden, k.parent_id) : null;
      const n = auftraege.filter(a => a.kunde_id === k.id).length;
      const ks = kontakte.filter(c => c.kunde_id === k.id);
      return `<div class="card${k.archiviert ? ' muted' : ''}">
        <div class="row-head"><button type="button" class="linkbtn" data-kunde="${k.id}"><b>${esc(k.name)}</b></button>
          <span class="badge plain">${esc(KUNDEN_TYP_TEXT[k.typ] || k.typ)}</span>${k.kundennummer ? `<span class="muted small">${esc(k.kundennummer)}</span>` : ''}${k.archiviert ? '<span class="badge warn">archiviert</span>' : ''}
          <span class="muted small">${eltern ? 'gehört zu ' + esc(eltern.name) + ' · ' : ''}${n} ${n === 1 ? 'Auftrag' : 'Aufträge'}</span></div>
        ${(() => { const t = [[k.strasse, k.hausnummer].filter(Boolean).join(' '), [k.plz, k.ort].filter(Boolean).join(' '), k.ansprechpartner, k.email, k.telefon].filter(Boolean);
          return t.length ? `<p class="small muted">${t.map(esc).join(' · ')}</p>` : ''; })()}
        ${k.notizen ? `<p class="small pre">${esc(k.notizen)}</p>` : ''}
        <ul class="kontakte">${ks.map(c => `<li><button type="button" class="linkbtn" data-kontakt="${c.id}">${esc(c.name)}</button>
          <span class="muted small">${[c.rolle, c.telefon, c.email, c.instagram].filter(Boolean).map(esc).join(' · ')}</span></li>`).join('')}</ul>
        <div class="btn-row"><button type="button" class="btn sm" data-kontakt-neu="${k.id}">Kontakt hinzufügen</button>
          <button type="button" class="btn sm" data-rechnung="${k.id}">Rechnung senden</button></div></div>`;
    }).join('') : `<div class="card"><p class="muted">${kunden.length ? 'Kein Kunde passt zur Suche.' : 'Noch keine Kunden. Lege den ersten an.'}</p></div>`;
  };
  draw();
  $('#kNeu').addEventListener('click', () => editRecord('kunden', 'Kunde anlegen', kundeFelder({}), kundeRec({}), kundeOpts));
  $('#kSuche').addEventListener('input', (ev) => { Filter.kSuche = ev.target.value; draw(); });
  $('#kArchiv').addEventListener('change', (ev) => { Filter.kArchiv = ev.target.checked; draw(); });
  $('#kListe').addEventListener('click', (ev) => {
    const d = ev.target.closest('button')?.dataset || {};
    if (d.kunde) { const k = byId(kunden, d.kunde); editRecord('kunden', 'Kunde bearbeiten', kundeFelder(k), kundeRec(k), kundeOpts); }
    if (d.kontakt) editRecord('kontakte', 'Kontakt bearbeiten', kontaktFelder, byId(kontakte, d.kontakt));
    if (d.rechnung) rechnungSenden({ kunde_id: Number(d.rechnung) });
    if (d.kontaktNeu) editRecord('kontakte', 'Kontakt für ' + byId(kunden, d.kontaktNeu).name, kontaktFelder, {}, { fix: { kunde_id: Number(d.kontaktNeu) } });
  });
};

/* ---------- Aufträge ---------- */
/* Dialog für einen Auftrag. d: { auftraege, kunden, pakete }, opts wie bei editRecord */
function auftragDialog(a, d, opts = {}) {
  const sportarten = [...new Set(d.auftraege.map(x => x.sportart).filter(Boolean))].sort();
  const felder = [
    { key: 'kunde_id', label: 'Kunde', type: 'select', required: true,
      options: [['', 'bitte wählen']].concat(d.kunden.filter(k => !k.archiviert || k.id === a.kunde_id).map(k => [k.id, k.name])) },
    { key: 'paket_id', label: 'Paket', type: 'select',
      options: [['', 'Eigene Angabe (ohne Paket)']].concat(d.pakete.filter(p => p.aktiv || p.id === a.paket_id).map(p => [p.id, `${p.name} (${euro(p.grundpreis_cent)})`])) },
    { key: 'datum', label: 'Datum', type: 'date', required: true },
    { key: 'uhrzeit', label: 'Uhrzeit', type: 'time' },
    { key: 'begegnung', label: 'Begegnung oder Anlass', full: true },
    { key: 'ort', label: 'Ort' },
    { key: 'sportart', label: 'Sportart', list: sportarten },
    { key: 'spieler', label: 'Anzahl Spieler (für Spielershooting)', type: 'number' },
    { key: 'km', label: 'Kilometer, einfache Strecke ab Emden', type: 'number' },
    { key: 'status', label: 'Status', type: 'select', options: STATUS_AUFTRAG.map(x => [x, x]), def: 'Angefragt' },
    { key: 'betrag_manuell', label: 'Betrag von Hand festlegen', type: 'check' },
    { key: 'betrag_cent', label: 'Betrag in Euro', type: 'euro' },
    { key: 'leistung', label: 'Leistung (bei eigener Angabe, steht auch auf der Rechnung)', type: 'textarea', full: true },
    { key: 'notizen', label: 'Notizen', type: 'textarea', full: true },
  ];
  // Preis im Formular: rechnet der Server (eine Stelle für die Preislogik), gespeichert wird dabei nichts
  const bind = (form) => {
    const box = $('#preisBox', form);
    const el = form.elements;
    let timer;
    const leistungFeld = el.leistung.closest('.field');
    const rechnen = async () => {
      const eigen = !el.paket_id.value;   // ohne Paket: Betrag und Leistung kommen von Hand
      if (eigen) el.betrag_manuell.checked = true;
      el.betrag_manuell.disabled = eigen;
      el.betrag_cent.disabled = !el.betrag_manuell.checked;
      leistungFeld.classList.toggle('hidden', !eigen && !el.leistung.value);
      el.leistung.required = eigen;
      if (eigen) {
        try {
          const p = await api('auftraege/vorschau', 'POST', { id: a.id, paket_id: null, spieler: el.spieler.value, km: el.km.value });
          box.textContent = 'Eigene Angabe: Betrag und Leistung selbst eintragen.' + (p.anfahrt_cent ? ` Anfahrt laut Einstellungen wären ${euro(p.anfahrt_cent)}.` : '');
        } catch (e) { box.textContent = e.message; }
        return;
      }
      try {
        const p = await api('auftraege/vorschau', 'POST', { id: a.id, paket_id: el.paket_id.value, spieler: el.spieler.value, km: el.km.value });
        const teile = ['Paket ' + euro(p.grundpreis_cent)];
        if (p.zusatzspieler_cent) teile.push(`Zusatzspieler ${euro(p.zusatzspieler_cent)}`);
        if (p.anfahrt_cent) teile.push(`Anfahrt ${euro(p.anfahrt_cent)}`);
        box.textContent = (el.betrag_manuell.checked ? 'Berechnet wären: ' : 'Betrag: ') + teile.join(' + ') + ' = ' + euro(p.berechnet_cent);
        if (!el.betrag_manuell.checked) el.betrag_cent.value = euroEingabe(p.berechnet_cent);
      } catch (e) { box.textContent = e.message; }
    };
    ['paket_id', 'spieler', 'km', 'betrag_manuell'].forEach(k => el[k].addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(rechnen, 250); }));
    rechnen();
  };
  editRecord('auftraege', opts.titel || (a.id ? 'Auftrag bearbeiten' : 'Auftrag anlegen'), felder, a,
    { ...opts, bind, extra: '<p class="preisbox" id="preisBox" role="status"></p>' });
}

App.pages.auftraege = async (view) => {
  const [auftraege, kunden, pakete] = await Promise.all([api('auftraege'), api('kunden'), api('pakete')]);
  view.innerHTML = head('Aufträge und Spiele')
    + `<div class="toolbar"><button class="btn primary" id="aNeu">Auftrag anlegen</button><button class="btn" id="aSerie">Serie anlegen</button><button class="btn" id="aShoot">Neues Shooting planen</button>
      <select class="input" id="aKunde" aria-label="Kunde"><option value="">Alle Kunden</option>${kunden.map(k => `<option value="${k.id}"${String(k.id) === Filter.aKunde ? ' selected' : ''}>${esc(k.name)}</option>`).join('')}</select>
      <select class="input" id="aStatus" aria-label="Status"><option value="">Jeder Status</option>${STATUS_AUFTRAG.map(x => `<option${x === Filter.aStatus ? ' selected' : ''}>${x}</option>`).join('')}</select>
      <label class="check">von <input class="input" type="date" id="aVon" value="${esc(Filter.aVon)}"></label>
      <label class="check">bis <input class="input" type="date" id="aBis" value="${esc(Filter.aBis)}"></label>
      <label class="check"><input type="checkbox" id="aArchiv"${Filter.aArchiv ? ' checked' : ''}> Archivierte zeigen</label></div>
      <div class="card" id="aListe"></div>`;
  const draw = () => {
    const liste = auftraege.filter(a => (Filter.aArchiv || !a.archiviert) && (!Filter.aKunde || String(a.kunde_id) === Filter.aKunde)
      && (!Filter.aStatus || a.status === Filter.aStatus) && (!Filter.aVon || a.datum >= Filter.aVon) && (!Filter.aBis || a.datum <= Filter.aBis));
    if (!liste.length) {
      $('#aListe').innerHTML = `<p class="muted">${auftraege.length ? 'Kein Auftrag passt zum Filter.' : 'Noch keine Aufträge. Lege zuerst einen Kunden an, dann den ersten Auftrag.'}</p>`;
      return;
    }
    const summe = liste.filter(a => a.status !== 'Abgesagt').reduce((sum, a) => sum + a.betrag_cent, 0);
    // auf dem Handy wird jede Zeile zur Karte (style.css: .tbl.karten)
    $('#aListe').innerHTML = `<table class="tbl karten"><thead><tr><th>Datum</th><th>Begegnung</th><th>Kunde</th><th>Paket</th><th>Status</th><th class="num">Betrag</th></tr></thead><tbody>`
      + liste.map(a => `<tr${a.archiviert || a.status === 'Abgesagt' ? ' class="muted"' : ''}>
        <td class="k-datum nowrap">${ampelPunkt(a)}${datum(a.datum)}${a.uhrzeit ? ` <span class="muted small">${esc(a.uhrzeit)} Uhr</span>` : ''}</td>
        <td class="k-titel"><a class="linkbtn" href="#/auftrag/${a.id}"><b>${esc(a.begegnung || 'ohne Titel')}</b></a>
          ${a.ort || a.sportart ? `<br><span class="muted small">${[a.sportart, a.ort].filter(Boolean).map(esc).join(' · ')}</span>` : ''}</td>
        <td class="k-kunde">${esc(byId(kunden, a.kunde_id)?.name || '')}</td><td class="k-paket">${esc(byId(pakete, a.paket_id)?.name || 'Eigene Angabe')}</td>
        <td class="k-status"><select class="input sm" data-status="${a.id}" aria-label="Status ändern">${STATUS_AUFTRAG.map(x => `<option${x === a.status ? ' selected' : ''}>${x}</option>`).join('')}</select></td>
        <td class="k-betrag num">${euro(a.betrag_cent)}${a.betrag_manuell ? ' <span class="muted small">von Hand</span>' : ''}</td></tr>`).join('')
      + `</tbody></table><p class="muted small">${liste.length} ${liste.length === 1 ? 'Auftrag' : 'Aufträge'}, Summe ohne abgesagte: <b>${euro(summe)}</b></p>`;
  };
  draw();
  $('#aNeu').addEventListener('click', () => auftragDialog({}, { auftraege, kunden, pakete },
    { danach: (was, r) => { location.hash = '#/auftrag/' + r.id; } }));
  $('#aSerie').addEventListener('click', () => serieDialog(kunden, pakete, auftraege));
  $('#aShoot').addEventListener('click', () => auftragDialog({}, { auftraege, kunden, pakete },
    { titel: 'Neues Shooting planen', danach: (was, r) => { location.hash = '#/planung/' + r.id; } }));
  ['aKunde', 'aStatus', 'aVon', 'aBis'].forEach(key =>
    $('#' + key).addEventListener('change', (ev) => { Filter[key] = ev.target.value; draw(); }));
  $('#aArchiv').addEventListener('change', (ev) => { Filter.aArchiv = ev.target.checked; draw(); });
  $('#aListe').addEventListener('change', async (ev) => {
    const id = ev.target.dataset.status;
    if (!id) return;
    try {
      Object.assign(byId(auftraege, id), await api('auftraege/' + id, 'PUT', { status: ev.target.value }));
      toast('Status: ' + ev.target.value);
    } catch (e) { toast(e.message); }
    draw();
  });
};

/* ---------- Ein Auftrag: alles an einer Stelle (#/auftrag/<id>) ---------- */
App.pages.auftrag = async (view, id) => {
  const [a, auftraege, kunden, pakete, kontakte, alleLinks, vorlagen] = await Promise.all(
    [api('auftraege/' + Number(id)), api('auftraege'), api('kunden'), api('pakete'), api('kontakte'),
      api('lieferlinks'), api('vorlagen')]);
  const links = alleLinks.filter(l => l.auftrag_id === a.id);
  const aufgaben = (await api('aufgaben')).filter(x => x.auftrag_id === a.id);
  const kunde = byId(kunden, a.kunde_id) || {};
  const zusatzN = a.inkl_spieler ? Math.max(0, (a.spieler || 0) - a.inkl_spieler) : 0;
  const kmN = Math.max(0, (a.km || 0) - a.anfahrt_frei_km);
  const berechnet = a.grundpreis_cent + a.zusatzspieler_cent + a.anfahrt_cent;
  const zeile = (k, v) => v ? `<tr><td class="muted">${k}</td><td>${v}</td></tr>` : '';
  const ks = kontakte.filter(c => c.kunde_id === a.kunde_id);
  view.innerHTML = head(a.begegnung || 'Auftrag ohne Titel', `${datum(a.datum)}${a.uhrzeit ? ', ' + a.uhrzeit + ' Uhr' : ''} · ${kunde.name || ''}`)
    + `<div class="toolbar"><a class="btn" href="#/auftraege">Zur Liste</a>
      <button class="btn primary" id="aEdit">Bearbeiten</button><button class="btn" id="aDup">Duplizieren</button><button class="btn" id="aRechnung">Rechnung senden</button>
      <select class="input" id="aStat" aria-label="Status ändern">${STATUS_AUFTRAG.map(x => `<option${x === a.status ? ' selected' : ''}>${x}</option>`).join('')}</select>
      ${a.archiviert ? '<span class="badge warn">archiviert</span>' : ''}</div>
    <div class="grid g2">
      <div class="card"><h2>Auftrag</h2><table class="tbl"><tbody>
        ${zeile('Kunde', esc(kunde.name))}${zeile('Paket', a.paket_id ? esc(byId(pakete, a.paket_id)?.name) : 'Eigene Angabe')}${zeile('Leistung', esc(a.leistung))}
        ${zeile('Datum', datum(a.datum) + (a.uhrzeit ? ', ' + esc(a.uhrzeit) + ' Uhr' : ''))}${zeile('Ort', esc(a.ort))}${zeile('Sportart', esc(a.sportart))}
        ${zeile('Spieler', a.spieler)}${zeile('Kilometer', a.km ? a.km + ' km einfache Strecke' : '')}
        ${zeile('Lieferfrist', datum(a.lieferfrist) + ' ' + ampelText(a))}</tbody></table>
        ${a.notizen ? `<p class="small pre">${esc(a.notizen)}</p>` : ''}</div>
      <div class="card"><h2>Preis</h2><table class="tbl"><tbody>
        ${a.paket_id ? `<tr><td>Paket</td><td class="num">${euro(a.grundpreis_cent)}</td></tr>` : ''}
        ${zusatzN ? `<tr><td>${zusatzN} Zusatzspieler zu je ${euro(a.zusatz_je_spieler_cent)}</td><td class="num">${euro(a.zusatzspieler_cent)}</td></tr>` : ''}
        ${a.anfahrt_cent ? `<tr><td>Anfahrt: ${kmN} km zu je ${euro(a.anfahrt_cent_je_km)} (${a.anfahrt_frei_km} km frei)</td><td class="num">${euro(a.anfahrt_cent)}</td></tr>` : ''}
        <tr><td><b>Betrag</b></td><td class="num"><b>${euro(a.betrag_cent)}</b></td></tr></tbody></table>
        ${a.betrag_manuell && a.paket_id ? `<p class="muted small">Von Hand festgelegt. Berechnet wären ${euro(berechnet)}.</p>` : ''}
        ${a.paket_id ? '' : '<p class="muted small">Eigene Angabe ohne Paket, Betrag von Hand.</p>'}</div>
      <div class="card"><h2>Ansprechpersonen</h2>${ks.length ? `<ul class="kontakte">${ks.map(c => `<li><b>${esc(c.name)}</b>
        <span class="muted small">${esc(c.rolle || '')}</span><br>${[c.telefon && `<a href="tel:${esc(c.telefon)}">${esc(c.telefon)}</a>`,
          c.email && `<a href="mailto:${esc(c.email)}">${esc(c.email)}</a>`, esc(c.instagram || '')].filter(Boolean).join(' · ')}</li>`).join('')}</ul>`
        : '<p class="muted">Bei diesem Kunden ist noch kein Kontakt hinterlegt.</p>'}</div>
      <div class="card"><h2>Bilder</h2><div id="lListe">${links.map(linkZeile).join('') || '<p class="muted">Noch kein Galerie-Link.</p>'}</div>
        <button type="button" class="btn sm" id="lNeu">Link hinzufügen</button></div>
      <div class="card"><h2>Aufgaben</h2><div id="tListe">${aufgabenListe(aufgaben)}</div>
        <button type="button" class="btn sm" id="tNeu">Aufgabe hinzufügen</button></div>
      <div class="card" id="plKarte"></div>
    </div>`;
  planungKarte($('#plKarte'), a);
  const d = { auftraege, kunden, pakete };
  aufgabenBinden($('#tListe'), aufgaben, kunden, auftraege);
  $('#tNeu').addEventListener('click', () => aufgabeDialog({ auftrag_id: a.id, kunde_id: a.kunde_id }, kunden, auftraege));
  $('#aRechnung').addEventListener('click', () => rechnungSenden({ kunde_id: a.kunde_id, auftrag_id: a.id }));
  $('#aEdit').addEventListener('click', () => auftragDialog(a, d, { danach: (was) => { if (was === 'del') location.hash = '#/auftraege'; else router(); } }));
  // Kopie ohne Datum, Status und Betrag: die Preise kommen neu aus dem Paket
  $('#aDup').addEventListener('click', () => auftragDialog(
    Object.fromEntries(['kunde_id', 'paket_id', 'uhrzeit', 'begegnung', 'ort', 'sportart', 'spieler', 'km', 'notizen'].map(k => [k, a[k]])), d,
    { titel: 'Auftrag duplizieren', danach: (was, r) => { location.hash = '#/auftrag/' + r.id; } }));
  $('#aStat').addEventListener('change', async (ev) => {
    try { await api('auftraege/' + a.id, 'PUT', { status: ev.target.value }); toast('Status: ' + ev.target.value); } catch (e) { toast(e.message); }
  });
  $('#lNeu').addEventListener('click', () => linkDialog({}, a, ks));
  $('#lListe').addEventListener('click', (ev) => {
    const b = ev.target.closest('button')?.dataset || {};
    if (b.link) linkDialog(byId(links, b.link), a, ks);
    if (b.nachricht) nachrichtDialog(byId(links, b.nachricht), a, ks, vorlagen);
  });
};

/* ---------- Bildauslieferung: Bausteine ---------- */
const AMPEL = { rot: 'überfällig', gelb: 'fällig', gruen: 'geliefert', keine: '' };
const ampelPunkt = a => a.ampel && a.ampel !== 'keine'
  ? `<span class="ampel ${a.ampel}" role="img" aria-label="Lieferung ${AMPEL[a.ampel]}" title="Lieferung ${AMPEL[a.ampel]}"></span>` : '';
const ampelText = a => a.ampel && a.ampel !== 'keine'
  ? `<span class="badge ${{ rot: 'bad', gelb: 'warn', gruen: 'ok' }[a.ampel]}">${AMPEL[a.ampel]}</span>` : '';

function tageBis(iso) {
  const h = new Date(); h.setHours(0, 0, 0, 0);
  const [y, m, t] = iso.split('-').map(Number);
  return Math.round((new Date(y, m - 1, t) - h) / 86400000);
}
function ablaufText(iso) {
  if (!iso) return '';
  const n = tageBis(iso);
  const cls = n < 0 ? 'bad' : n <= 7 ? 'warn' : 'plain';
  const txt = n < 0 ? `abgelaufen am ${datum(iso)}` : n === 0 ? 'läuft heute ab' : `läuft ab am ${datum(iso)}`;
  return `<span class="badge ${cls}">${txt}</span>`;
}

function linkZeile(l) {
  return `<div class="link-zeile"><div class="row-head"><b>${esc(l.typ)}</b>${ablaufText(l.laeuft_ab_am)}</div>
    <a href="${esc(l.url)}" target="_blank" rel="noopener noreferrer" class="url">${esc(l.url)}</a>
    <span class="muted small">${[l.empfaenger && 'für ' + l.empfaenger, l.hinweis].filter(Boolean).map(esc).join(' · ')}</span>
    <div class="btn-row"><button type="button" class="btn sm" data-nachricht="${l.id}">Nachricht</button>
      <button type="button" class="btn sm" data-link="${l.id}">Bearbeiten</button></div></div>`;
}

function linkDialog(l, a, ks) {
  const felder = [
    { key: 'typ', label: 'Typ', type: 'select', options: [['Picdrop', 'Picdrop'], ['pCloud', 'pCloud'], ['Sonstiges', 'Sonstiges']], def: 'Picdrop' },
    { key: 'laeuft_ab_am', label: 'Läuft ab am (leer bei Picdrop: Laufzeit aus den Einstellungen)', type: 'date' },
    { key: 'url', label: 'Link (https://...)', type: 'url', required: true, full: true },
    { key: 'empfaenger', label: 'Empfänger', list: ks.map(c => c.name) },
    { key: 'hinweis', label: 'Hinweis (zum Beispiel mit Wasserzeichen, für Spieler)' },
  ];
  editRecord('lieferlinks', l.id ? 'Link bearbeiten' : 'Galerie-Link hinzufügen', felder, l, {
    fix: l.id ? {} : { auftrag_id: a.id },
    extra: l.id ? '' : '<p class="muted small">Mit dem ersten Link gilt der Auftrag als geliefert. Steht er noch davor, wechselt der Status auf Geliefert.</p>',
  });
}

/* Platzhalter: {name} {spiel} {datum} {link} {ablauf} */
function vorlageFuellen(text, l, a, ks) {
  const w = { name: l.empfaenger || ks[0]?.name || '', spiel: a.begegnung || '', datum: datum(a.datum), link: l.url, ablauf: datum(l.laeuft_ab_am) };
  return text.replace(/\{(name|spiel|datum|link|ablauf)\}/g, (m, k) => w[k]);
}

function nachrichtDialog(l, a, ks, vorlagen) {
  const dlg = $('#modal');
  if (!vorlagen.length) return toast('Noch keine Vorlage. Lege eine unter Bildauslieferung an.');
  dlg.innerHTML = `<div class="modal-box"><h2>Nachricht zum Link</h2>
    <div class="field"><label for="n_vorlage">Vorlage</label><select class="input" id="n_vorlage">${vorlagen.map(v => `<option value="${v.id}">${esc(v.name)}</option>`).join('')}</select></div>
    <div class="field"><label for="n_text">Text (hier noch anpassbar)</label><textarea class="input" id="n_text" rows="9"></textarea></div>
    <div class="modal-foot"><span></span><span class="btn-row"><button type="button" class="btn" id="n_zu">Schließen</button>
      <button type="button" class="btn primary" id="n_copy">Text kopieren</button></span></div></div>`;
  const fuellen = () => { $('#n_text').value = vorlageFuellen(byId(vorlagen, $('#n_vorlage').value).text, l, a, ks); };
  $('#n_vorlage').addEventListener('change', fuellen);
  $('#n_zu').addEventListener('click', () => dlg.close());
  $('#n_copy').addEventListener('click', () => copyText($('#n_text').value));
  fuellen();
  dlg.showModal();
}

/* ---------- Bildauslieferung: Fristen, Abläufe, Vorlagen ---------- */
App.pages.lieferung = async (view) => {
  const [u, vorlagen] = await Promise.all([api('lieferung'), api('vorlagen')]);
  const auftragZeile = a => `<tr><td class="nowrap">${ampelPunkt(a)}${datum(a.datum)}</td>
    <td><a class="linkbtn" href="#/auftrag/${a.id}"><b>${esc(a.begegnung || 'ohne Titel')}</b></a><br><span class="muted small">${esc(a.kunde)}</span></td>
    <td class="num">bis ${datum(a.lieferfrist)}</td></tr>`;
  const linkTabelle = list => `<table class="tbl"><tbody>${list.map(l => `<tr>
    <td><a class="linkbtn" href="#/auftrag/${l.auftrag_id}"><b>${esc(l.begegnung || 'ohne Titel')}</b></a>
      <br><span class="muted small">${esc(l.kunde)} · ${esc(l.typ)}${l.empfaenger ? ' für ' + esc(l.empfaenger) : ''}</span></td>
    <td class="num">${ablaufText(l.laeuft_ab_am)}</td></tr>`).join('')}</tbody></table>`;
  const vorlageFelder = [
    { key: 'name', label: 'Name', required: true, full: true },
    { key: 'text', label: 'Text. Platzhalter: {name} {spiel} {datum} {link} {ablauf}', type: 'textarea', full: true },
    { key: 'sort', label: 'Reihenfolge', type: 'number' },
  ];
  view.innerHTML = head('Bildauslieferung', 'Lieferfristen, Galerie-Links und Nachrichtenvorlagen')
    + `<div class="grid g2">
      <div class="card"><h2>Überfällig</h2>${u.ueberfaellig.length ? `<table class="tbl"><tbody>${u.ueberfaellig.map(auftragZeile).join('')}</tbody></table>`
        : '<p class="muted">Nichts überfällig.</p>'}</div>
      <div class="card"><h2>Fällig</h2>${u.faellig.length ? `<table class="tbl"><tbody>${u.faellig.map(auftragZeile).join('')}</tbody></table>`
        : '<p class="muted">Keine Galerie fällig.</p>'}</div>
      <div class="card"><h2>Links laufen in 7 Tagen ab</h2>${u.laeuft_ab.length ? linkTabelle(u.laeuft_ab) : '<p class="muted">Kein Link läuft bald ab.</p>'}</div>
      <div class="card"><h2>Abgelaufen (letzte 30 Tage)</h2>${u.abgelaufen.length ? linkTabelle(u.abgelaufen) : '<p class="muted">Kein Link abgelaufen.</p>'}</div>
      <div class="card"><h2>Nachrichtenvorlagen</h2>
        <ul class="kontakte">${vorlagen.map(v => `<li><button type="button" class="linkbtn" data-vorlage="${v.id}"><b>${esc(v.name)}</b></button>
          <p class="muted small pre">${esc(v.text)}</p></li>`).join('')}</ul>
        <button type="button" class="btn sm" id="vNeu">Vorlage hinzufügen</button>
        <p class="muted small">Die Nachricht zu einem Link erstellst du auf der Seite des Auftrags, Knopf "Nachricht".</p></div>
    </div>`;
  $('#vNeu').addEventListener('click', () => editRecord('vorlagen', 'Vorlage hinzufügen', vorlageFelder));
  // an die Inhaltsfläche dieser Seite hängen, nicht an #view: der bleibt für alle Seiten und sammelte sonst Handler
  $('.grid', view).addEventListener('click', (ev) => {
    const id = ev.target.closest('button')?.dataset.vorlage;
    if (id) editRecord('vorlagen', 'Vorlage bearbeiten', vorlageFelder, byId(vorlagen, id));
  });
};

/* ---------- Zahlungen: Bausteine ---------- */
const STATUS_ZAHLUNG = ['Offen', 'Bezahlt', 'Erlassen'];
const ZAHLARTEN = ['Bar', 'Überweisung', 'PayPal'];
const zahlBadge = st => `<span class="badge ${st === 'Bezahlt' ? 'ok' : st === 'Offen' ? 'warn' : 'plain'}">${esc(st)}</span>`;

function zahlungZeile(z, kontakte) {
  const zahler = z.zahler_id ? byId(kontakte, z.zahler_id)?.name : '';
  const info = [z.status === 'Bezahlt' && z.zahldatum ? 'am ' + datum(z.zahldatum) : '', z.zahlart, zahler ? 'von ' + zahler : '',
    z.finom_abgerechnet ? 'Finom' + (z.finom_rechnungsnr ? ' ' + z.finom_rechnungsnr : '') : ''].filter(Boolean);
  return `<div class="zahl-zeile"><div><b>${esc(z.art)}</b> ${zahlBadge(z.status)}<br>
    <span class="muted small">${info.map(esc).join(' · ') || 'noch nichts erfasst'}</span></div>
    <div class="num"><b>${euro(z.betrag_cent)}</b><br><button type="button" class="btn sm" data-zahlung="${z.id}">Erfassen</button></div></div>`;
}

/* Dialog für Zahlung oder Anzahlung. Zahler: zuerst die Kontakte des Kunden, dann alle anderen (bei der HSG zahlt oft ein Spieler). */
function zahlungDialog(z, kontakte, kunden, kundeId, opts = {}) {
  const eigene = kontakte.filter(c => c.kunde_id === kundeId);
  const andere = kontakte.filter(c => c.kunde_id !== kundeId).map(c => [c.id, `${c.name} (${byId(kunden, c.kunde_id)?.name || ''})`]);
  const felder = [
    ...(z.art === 'Anzahlung' ? [{ key: 'betrag_cent', label: 'Betrag der Anzahlung in Euro', type: 'euro', required: true }] : []),
    { key: 'status', label: 'Status', type: 'select', options: STATUS_ZAHLUNG.map(x => [x, x]) },
    { key: 'zahldatum', label: 'Zahldatum (leer: heute, wenn bezahlt)', type: 'date' },
    { key: 'zahlart', label: 'Zahlart', type: 'select', options: [['', 'noch offen']].concat(ZAHLARTEN.map(x => [x, x])) },
    { key: 'zahler_id', label: 'Zahler', type: 'select', options: [['', 'nicht festgelegt']].concat(eigene.map(c => [c.id, c.name]), andere) },
    { key: 'finom_abgerechnet', label: 'In Finom abgerechnet', type: 'check' },
    { key: 'finom_rechnungsnr', label: 'Finom-Rechnungsnummer' },
    { key: 'notizen', label: 'Notizen', type: 'textarea', full: true },
  ];
  const titel = z.id ? `${z.art} erfassen (${euro(z.betrag_cent)})` : 'Anzahlung hinzufügen';
  editRecord('zahlungen', titel, felder, z, { ...opts, ohneLoeschen: z.art !== 'Anzahlung',
    extra: z.art === 'Zahlung' ? '<p class="muted small">Der Betrag kommt aus dem Auftrag, abzüglich einer Anzahlung. Ändern lässt er sich im Auftrag.</p>' : '' });
}

/* ---------- Zahlungen: offen, noch abzurechnen, Umsatz ---------- */
App.pages.zahlungen = async (view) => {
  const jahr = Filter.uJahr || new Date().getFullYear();
  const [zahlungen, auftraege, kunden, kontakte, abr, u] = await Promise.all(
    [api('zahlungen'), api('auftraege'), api('kunden'), api('kontakte'), api('abrechnen'), api('umsatz?jahr=' + jahr)]);
  const auftrag = id => byId(auftraege, id) || {};
  const offen = zahlungen.filter(z => z.status === 'Offen' && auftrag(z.auftrag_id).status !== 'Abgesagt')
    .sort((x, y) => (auftrag(x.auftrag_id).datum || '').localeCompare(auftrag(y.auftrag_id).datum || ''));
  const titel = a => `<a class="linkbtn" href="#/auftrag/${a.id}"><b>${esc(a.begegnung || 'ohne Titel')}</b></a>`;
  const MONATE = ['Januar', 'Februar', 'März', 'April', 'Mai', 'Juni', 'Juli', 'August', 'September', 'Oktober', 'November', 'Dezember'];
  const anteil = u.grenze ? Math.round(u.summe / u.grenze * 100) : null;

  view.innerHTML = head('Zahlungen', 'Offene Beträge, Abrechnung in Finom und Umsatz')
    + `<div class="grid g2">
      <div class="card"><h2>Offen: ${euro(offen.reduce((sum, z) => sum + z.betrag_cent, 0))}</h2>
        ${offen.length ? `<table class="tbl"><tbody>${offen.map(z => { const a = auftrag(z.auftrag_id); return `<tr>
          <td class="nowrap">${datum(a.datum)}</td><td>${titel(a)}<br><span class="muted small">${esc(byId(kunden, a.kunde_id)?.name || '')}${z.art === 'Anzahlung' ? ' · Anzahlung' : ''}</span></td>
          <td class="num">${euro(z.betrag_cent)}<br><button type="button" class="btn sm" data-zahlung="${z.id}">Erfassen</button></td></tr>`; }).join('')}</tbody></table>`
          : '<p class="muted">Keine offenen Zahlungen.</p>'}</div>
      <div class="card"><h2>Noch in Finom abzurechnen</h2>
        ${abr.length ? abr.map(x => `<div class="abrechnen">
          <div class="row-head"><b>${esc(x.kunde)}</b><span class="muted small">${esc(x.art)}, bezahlt am ${datum(x.zahldatum)}${x.zahler ? ', von ' + esc(x.zahler) : ''}</span>
            <span class="num"><b>${euro(x.betrag_cent)}</b></span></div>
          <pre class="leistung">${esc(x.text)}</pre>
          <form class="btn-row" data-finom="${x.id}"><button type="button" class="btn sm" data-copy="${x.id}">Text kopieren</button>
            <input class="input sm" name="nr" placeholder="Rechnungsnummer" aria-label="Finom-Rechnungsnummer">
            <button class="btn sm primary">Abgerechnet</button></form></div>`).join('')
          : '<p class="muted">Alles abgerechnet. Hier erscheinen bezahlte Zahlungen ohne Finom-Häkchen.</p>'}</div>
      <div class="card"><h2>Umsatz ${jahr}</h2>
        <div class="toolbar"><select class="input sm" id="uJahr" aria-label="Jahr">${u.jahre.map(j => `<option${j === jahr ? ' selected' : ''}>${j}</option>`).join('')}</select>
          <a class="btn sm" href="/api/umsatz/csv?jahr=${jahr}" download>CSV herunterladen</a></div>
        <p>Bezahlt im Jahr ${jahr}: <b>${euro(u.summe)}</b></p>
        ${anteil === null ? '<p class="muted small">Umsatzgrenze ist noch nicht festgelegt (Einstellungen).</p>'
          : `<div class="balken${anteil >= 80 ? ' warn' : ''}"><span></span></div>
            <p class="muted small">${anteil} % der Grenze von ${euro(u.grenze)} aus den Einstellungen. Welche Regel für dich gilt, klärst du mit der Steuerberatung.</p>`}
        <table class="tbl"><thead><tr><th>Monat</th><th class="num">Betrag</th></tr></thead><tbody>
          ${u.monate.map((c, i) => `<tr${c ? '' : ' class="muted"'}><td>${MONATE[i]}</td><td class="num">${euro(c)}</td></tr>`).join('')}</tbody></table>
        <p class="muted small">Gezählt wird nach Zahldatum, nur bezahlte Zahlungen.</p></div>
      <div class="card"><h2>Umsatz ${jahr} je Kunde</h2>
        ${u.kunden.length ? `<table class="tbl"><tbody>${u.kunden.map(([k, c]) => `<tr><td>${esc(k)}</td><td class="num">${euro(c)}</td></tr>`).join('')}</tbody></table>`
          : '<p class="muted">Noch kein Umsatz in diesem Jahr.</p>'}</div>
    </div>`;
  // Breite des Balkens per JS: die CSP erlaubt keine style-Attribute im HTML
  $$('.balken span', view).forEach(el => { el.style.width = Math.min(100, anteil) + '%'; });
  $('#uJahr').addEventListener('change', (ev) => { Filter.uJahr = Number(ev.target.value); router(); });
  // an die Inhaltsfläche dieser Seite hängen, nicht an #view: der bleibt für alle Seiten und sammelte sonst Handler
  $('.grid', view).addEventListener('click', async (ev) => {
    const d = ev.target.closest('button')?.dataset || {};
    if (d.zahlung) { const z = byId(zahlungen, d.zahlung); zahlungDialog(z, kontakte, kunden, auftrag(z.auftrag_id).kunde_id); }
    if (d.copy) copyText(byId(abr, d.copy).text);
  });
  $('.grid', view).addEventListener('submit', async (ev) => {
    const id = ev.target.dataset.finom;
    if (!id) return;
    ev.preventDefault();
    try {
      await api('zahlungen/' + id, 'PUT', { finom_abgerechnet: 1, finom_rechnungsnr: ev.target.elements.nr.value.trim() });
      toast('Als abgerechnet markiert');
      router();
    } catch (e) { toast(e.message); }
  });
};

/* ---------- Protokoll: wer hat wann was geändert ---------- */
App.pages.protokoll = async (view) => {
  const rows = await api('protokoll');
  const details = (text) => {
    try {
      return Object.entries(JSON.parse(text)).map(([k, v]) => Array.isArray(v) ? `${k}: ${v[0] ?? ''} → ${v[1] ?? ''}` : `${k}: ${v}`).join(', ');
    } catch (e) { return text || ''; }
  };
  view.innerHTML = head('Protokoll', 'Die letzten 300 Einträge: Anmeldungen und jede Änderung')
    + `<div class="card"><table class="tbl karten proto"><thead><tr><th>Zeit</th><th>Aktion</th><th>Eintrag</th><th>Einzelheiten</th></tr></thead><tbody>`
    + rows.map(r => `<tr><td class="k-datum nowrap">${datum(r.time)} ${esc((r.time || '').slice(11, 16))}</td>
      <td class="k-titel"><b>${esc(r.action)}</b> <span class="muted small">${esc(r.user_name)}</span></td>
      <td class="k-kunde">${esc([r.table_name, r.label].filter(Boolean).join(': '))}</td>
      <td class="k-rest small">${esc(details(r.details))}</td></tr>`).join('')
    + '</tbody></table></div>';
};

/* ---------- Einstellungen: Pakete und Werte ---------- */
App.pages.einstellungen = async (view) => {
  const [pakete, s, sich] = await Promise.all([api('pakete'), api('einstellungen'), api('sicherungen')]);
  const paketFelder = [
    { key: 'name', label: 'Name', required: true, full: true },
    { key: 'sportart', label: 'Sportart (füllt den Auftrag aus)' },
    { key: 'grundpreis_cent', label: 'Grundpreis in Euro', type: 'euro', required: true },
    { key: 'sort', label: 'Reihenfolge', type: 'number' },
    { key: 'inkl_spieler', label: 'Spieler inklusive (0 = ohne Staffel)', type: 'number' },
    { key: 'zusatzspieler_cent', label: 'Preis je weiterem Spieler in Euro', type: 'euro' },
    { key: 'finom_text', label: 'Leistungstext für die Rechnung in Finom', type: 'textarea', full: true },
    { key: 'aktiv', label: 'Aktiv (für neue Aufträge wählbar)', type: 'check', def: 1 },
  ];
  const werte = [
    { key: 'anfahrt_frei_km', label: 'Anfahrt frei bis (km)', type: 'number', required: true },
    { key: 'anfahrt_cent_je_km', label: 'Preis je weiterem km in Euro', type: 'euro', required: true },
    { key: 'lieferfrist_tage', label: 'Lieferfrist nach dem Spiel (Tage)', type: 'number', required: true },
    { key: 'picdrop_tage', label: 'Picdrop-Laufzeit (Tage)', type: 'number', required: true },
  ];
  view.innerHTML = head('Einstellungen', 'Preisänderungen gelten nur für neue Aufträge, bestehende behalten ihre Preise')
    + `<div class="grid g2">
      <div class="card"><h2>Pakete</h2><table class="tbl" id="pListe"><thead><tr><th>Paket</th><th class="num">Preis</th><th>Zusatz</th></tr></thead><tbody>
        ${pakete.map(p => `<tr${p.aktiv ? '' : ' class="muted"'}><td><button type="button" class="linkbtn" data-paket="${p.id}"><b>${esc(p.name)}</b></button>${p.aktiv ? '' : ' (inaktiv)'}</td>
          <td class="num">${euro(p.grundpreis_cent)}</td>
          <td class="small">${p.inkl_spieler ? `bis ${p.inkl_spieler} Spieler, jeder weitere ${euro(p.zusatzspieler_cent)}` : ''}</td></tr>`).join('')}
        </tbody></table><button type="button" class="btn sm" id="pNeu">Paket hinzufügen</button></div>
      <div class="card"><h2>Werte</h2><form id="werteForm">${werte.map(f => fieldHtml(f, s[f.key])).join('')}
        <button class="btn primary">Speichern</button></form></div>
      <div class="card"><h2>Sicherung</h2>
        <p>${sich.length ? `Letzte Sicherung: <b>${datum(sich[0].zeit)}, ${esc(sich[0].zeit.slice(11, 16))} Uhr</b> (${sich.length} vorhanden)` : 'Noch keine Sicherung vorhanden.'}</p>
        <p class="muted small">Jede Nacht entsteht automatisch eine Kopie der Datenbank im Ordner data/backups. Behalten werden 14 Tagesstände und 6 Monatsstände.
          Die Kopien liegen auf demselben Rechner wie das Tool, die Ablage außerhalb folgt in Phase 6.</p>
        <button type="button" class="btn sm" id="sichNeu">Jetzt sichern</button></div>
      <div class="card" id="pushCard"></div>
      <div class="card" id="avCard"></div>
      <div class="card" id="mkCard"></div>
      <div class="card" id="fgCard"></div>
      <div class="card" id="pkCard"></div>
    </div>`;
  pushKarte($('#pushCard'));
  vorlagenKarte($('#avCard'), pakete);
  mailkontenKarte($('#mkCard'));
  fotografKarte($('#fgCard'), s);
  packlistenKarte($('#pkCard'));
  $('#sichNeu').addEventListener('click', async () => {
    try { await api('sicherungen', 'POST', {}); toast('Sicherung erstellt'); router(); } catch (e) { toast(e.message); }
  });
  $('#pNeu').addEventListener('click', () => editRecord('pakete', 'Paket hinzufügen', paketFelder));
  $('#pListe').addEventListener('click', (ev) => {
    const id = ev.target.closest('button')?.dataset.paket;
    if (id) editRecord('pakete', 'Paket bearbeiten', paketFelder, byId(pakete, id));
  });
  $('#werteForm').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    try {
      await api('einstellungen', 'PUT', readForm(ev.target, werte));
      toast('Gespeichert');
    } catch (e) { toast(e.message); }
  });
};

/* ---------- Dateien ---------- */
const DATEI_MAX_MB = 15;
async function dateiHochladen(table, id, file) {
  if (file.size > DATEI_MAX_MB * 1024 * 1024) throw new Error(`Die Datei ist größer als ${DATEI_MAX_MB} MB.`);
  const data = await new Promise((ok, fehler) => {
    const fr = new FileReader();
    fr.onload = () => ok(fr.result);
    fr.onerror = () => fehler(new Error('Die Datei ließ sich nicht lesen.'));
    fr.readAsDataURL(file);
  });
  return api(`datei/${table}/${id}`, 'POST', { name: file.name, data });
}
const dateiKnoepfe = (table, x) => x.datei ? `<a class="btn sm" href="/api/datei/${table}/${x.id}" target="_blank" rel="noopener">Ansehen</a>
  <a class="btn sm" href="/api/datei/${table}/${x.id}?download=1">Herunterladen</a>` : '<span class="muted small">keine Datei</span>';
const groesse = n => n > 1048576 ? (n / 1048576).toFixed(1).replace('.', ',') + ' MB' : Math.max(1, Math.round((n || 0) / 1024)) + ' KB';

/* ---------- Verträge und Dokumente ---------- */
const VERTRAG_ARTEN = ['Saisonvertrag', 'Einwilligungs- und Nutzungsvereinbarung', 'Sponsoring', 'Model-Release', 'TFP-Vertrag', 'Property-Release',
  'Datenschutzinformation', 'Shootingvertrag', 'Firmenshooting', 'Einwilligung Mitarbeitende', 'Eventshooting'];
function fristBadge(v) {
  if (!v.kuendigen_bis) return '';
  const n = tageBis(v.kuendigen_bis);
  if (n < 0) return `<span class="badge plain">Frist war ${datum(v.kuendigen_bis)}</span>`;
  return `<span class="badge ${n <= 14 ? 'bad' : n <= 60 ? 'warn' : 'plain'}">kündigen bis ${datum(v.kuendigen_bis)}</span>`;
}

App.pages.vertraege = async (view) => {
  const [vertraege, dokumente, kunden] = await Promise.all([api('vertraege'), api('dokumente'), api('kunden')]);
  const kname = id => byId(kunden, id)?.name || '';
  const kundenOpt = (id) => [['', 'bitte wählen']].concat(kunden.filter(k => !k.archiviert || k.id === id).map(k => [k.id, k.name]));
  const vertragFelder = v => [
    { key: 'kunde_id', label: 'Kunde', type: 'select', required: true, options: kundenOpt(v.kunde_id) },
    { key: 'art', label: 'Art', type: 'select', required: true, options: [['', 'bitte wählen']].concat(VERTRAG_ARTEN.map(x => [x, x])) },
    { key: 'beginn', label: 'Beginn', type: 'date', required: true },
    { key: 'mindestlaufzeit_monate', label: 'Mindestlaufzeit (Monate)', type: 'number' },
    { key: 'kuendigungsfrist_wert', label: 'Kündigungsfrist', type: 'number' },
    { key: 'kuendigungsfrist_einheit', label: 'Einheit der Frist', type: 'select', options: [['Monate', 'Monate'], ['Wochen', 'Wochen'], ['Tage', 'Tage']], def: 'Monate' },
    { key: 'verlaengerung_monate', label: 'Verlängert sich automatisch um (Monate, leer: endet)', type: 'number' },
    { key: 'ende', label: 'Festes Ende (optional, sonst aus der Mindestlaufzeit)', type: 'date' },
    { key: 'datei', label: 'Unterschriebener Vertrag (PDF)', type: 'file', accept: 'application/pdf,.pdf', full: true },
    { key: 'notizen', label: 'Notizen', type: 'textarea', full: true },
  ];
  const dokFelder = d => [
    { key: 'kunde_id', label: 'Kunde', type: 'select', required: true, options: kundenOpt(d.kunde_id) },
    { key: 'titel', label: 'Titel (zum Beispiel Akkreditierung 2026)', required: true },
    { key: 'datei', label: 'Datei (PDF)', type: 'file', accept: 'application/pdf,.pdf', full: true },
    { key: 'notizen', label: 'Notizen', type: 'textarea', full: true },
  ];
  const aktiv = vertraege.filter(v => !v.archiviert);
  view.innerHTML = head('Verträge und Dokumente', 'Fristen werden berechnet, ohne Gewähr: maßgeblich ist der Vertrag')
    + `<div class="toolbar"><button class="btn primary" id="vNeu">Vertrag anlegen</button><button class="btn" id="dNeu">Dokument hochladen</button></div>
    <div class="grid">
      <div class="card" id="vListe"><h2>Verträge</h2>${aktiv.length ? `<table class="tbl karten"><thead><tr><th>Kunde</th><th>Art</th><th>Laufzeit</th><th>Frist</th><th>Datei</th></tr></thead><tbody>
        ${aktiv.map(v => `<tr><td class="k-titel"><button type="button" class="linkbtn" data-vertrag="${v.id}"><b>${esc(kname(v.kunde_id))}</b></button></td>
          <td class="k-kunde">${esc(v.art)}</td>
          <td class="k-datum">ab ${datum(v.beginn)}${v.laufzeit_ende ? ` bis ${datum(v.laufzeit_ende)}` : ''}<br><span class="muted small">${esc(v.vertrag_status)}</span></td>
          <td class="k-status">${fristBadge(v)}</td><td class="k-rest">${dateiKnoepfe('vertraege', v)}</td></tr>`).join('')}</tbody></table>`
        : '<p class="muted">Noch keine Verträge.</p>'}
        ${vertraege.length > aktiv.length ? `<p class="muted small">${vertraege.length - aktiv.length} archiviert, über Bearbeiten wiederherstellbar.</p>` : ''}</div>
      <div class="card" id="dListe"><h2>Dokumente</h2>${dokumente.length ? `<table class="tbl karten"><thead><tr><th>Kunde</th><th>Titel</th><th>Hochgeladen</th><th>Datei</th></tr></thead><tbody>
        ${dokumente.map(d => `<tr><td class="k-kunde">${esc(kname(d.kunde_id))}</td>
          <td class="k-titel"><button type="button" class="linkbtn" data-dok="${d.id}"><b>${esc(d.titel)}</b></button>${d.datei_name ? `<br><span class="muted small">${esc(d.datei_name)}, ${groesse(d.groesse)}</span>` : ''}</td>
          <td class="k-datum">${datum(d.hochgeladen_am)}</td><td class="k-rest">${dateiKnoepfe('dokumente', d)}</td></tr>`).join('')}</tbody></table>`
        : '<p class="muted">Noch keine Dokumente.</p>'}</div>
    </div>`;
  $('#vNeu').addEventListener('click', () => editRecord('vertraege', 'Vertrag anlegen', vertragFelder({})));
  digitaleVertraege($('.grid', view), kunden);
  $('#dNeu').addEventListener('click', () => editRecord('dokumente', 'Dokument hochladen', dokFelder({})));
  $('#vListe').addEventListener('click', (ev) => {
    const id = ev.target.closest('button')?.dataset.vertrag;
    if (id) { const v = byId(vertraege, id); editRecord('vertraege', 'Vertrag bearbeiten', vertragFelder(v), { ...v, datei: v.datei_name }); }
  });
  $('#dListe').addEventListener('click', (ev) => {
    const id = ev.target.closest('button')?.dataset.dok;
    if (id) { const d = byId(dokumente, id); editRecord('dokumente', 'Dokument bearbeiten', dokFelder(d), { ...d, datei: d.datei_name }); }
  });
};

/* ---------- Serie: mehrere Spieltage eines Kunden auf einmal ---------- */
/* Eine Zeile je Termin: "TT.MM.JJJJ HH:MM Begegnung", Uhrzeit und Begegnung sind freiwillig */
function serieZeilen(text) {
  const zeilen = String(text || '').split('\n').map(z => z.trim()).filter(Boolean);
  if (!zeilen.length) throw new Error('Bitte mindestens einen Termin eintragen.');
  return zeilen.map((z, i) => {
    const m = /^(\d{1,2})\.(\d{1,2})\.(\d{2}|\d{4})(?:\s+(\d{1,2}):(\d{2}))?(?:\s+(.*))?$/.exec(z);
    if (!m) throw new Error(`Zeile ${i + 1}: bitte als TT.MM.JJJJ, optional mit Uhrzeit und Begegnung.`);
    const jahr = m[3].length === 2 ? '20' + m[3] : m[3];
    return { datum: `${jahr}-${m[2].padStart(2, '0')}-${m[1].padStart(2, '0')}`, uhrzeit: m[4] ? `${m[4].padStart(2, '0')}:${m[5]}` : '',
      begegnung: (m[6] || '').trim() };
  });
}

function serieDialog(kunden, pakete, auftraege) {
  const sportarten = [...new Set(auftraege.map(x => x.sportart).filter(Boolean))].sort();
  const felder = [
    { key: 'kunde_id', label: 'Kunde', type: 'select', required: true, options: [['', 'bitte wählen']].concat(kunden.filter(k => !k.archiviert).map(k => [k.id, k.name])) },
    { key: 'paket_id', label: 'Paket', type: 'select', required: true, options: [['', 'bitte wählen']].concat(pakete.filter(p => p.aktiv).map(p => [p.id, `${p.name} (${euro(p.grundpreis_cent)})`])) },
    { key: 'ort', label: 'Ort (für alle gleich)' },
    { key: 'sportart', label: 'Sportart', list: sportarten },
    { key: 'km', label: 'Kilometer, einfache Strecke ab Emden', type: 'number' },
    { key: 'status', label: 'Status', type: 'select', options: STATUS_AUFTRAG.map(x => [x, x]), def: 'Bestätigt' },
    { key: 'termine_text', label: 'Termine, einer je Zeile: TT.MM.JJJJ HH:MM Begegnung', type: 'textarea', full: true, required: true },
  ];
  editRecord('auftraege/serie', 'Serie anlegen', felder, {}, {
    extra: '<p class="muted small">Beispiel: <code>07.03.2027 19:30 HSG Emden gegen TuS</code>. Jeder Termin wird ein eigener Auftrag mit eigener Zahlung.</p>',
    umwandeln: (d) => { const { termine_text: t, ...rest } = d; return { ...rest, termine: serieZeilen(t) }; },
    danach: (was, r) => { toast(`${r.length} Aufträge angelegt`); router(); },
  });
}

/* ---------- Datum ---------- */
const isoTag = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const WOCHENTAGE = ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So'];
const MONATSNAMEN = ['Januar', 'Februar', 'März', 'April', 'Mai', 'Juni', 'Juli', 'August', 'September', 'Oktober', 'November', 'Dezember'];

/* ---------- Startseite ---------- */
/* ---------- Start: Kennzahlen-Leiste und Widgets (wie Hub 5.16/5.19), Auswahl unter "Anpassen", gespeichert im Konto ---------- */
const DASH_STANDARD = [['woche', true, true], ['termine', true, false], ['aufgaben', true, false], ['mails', true, false], ['lieferungen', true, false],
  ['links', true, false], ['vertraege', true, false], ['schnell', true, false]];
function dashWidgets(d) {
  const liste = (rows, zeile, leer) => rows.length ? `<table class="tbl"><tbody>${rows.map(zeile).join('')}</tbody></table>` : `<p class="muted small">${leer}</p>`;
  const auftragLink = a => `<a class="linkbtn" href="#/auftrag/${a.auftrag_id || a.id}"><b>${esc(a.begegnung || 'ohne Titel')}</b></a>`;
  const termine = [...d.termine, ...d.eigene_termine].sort((x, y) => (x.datum + (x.uhrzeit || '99')).localeCompare(y.datum + (y.uhrzeit || '99')));
  const tage = [...Array(7)].map((_, i) => { const t = new Date(d.heute + 'T12:00'); t.setDate(t.getDate() + i); return t.toISOString().slice(0, 10); });
  const WT = ['So', 'Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa'];
  return {
    woche: { titel: 'Diese Woche', link: '#/kalender', html: () => `<div class="dash-agenda">${tage.map((t, i) => `<div class="ad${i === 0 ? ' today' : ''}">
      <div class="ad-d">${WT[new Date(t + 'T12:00').getDay()]} ${t.slice(8, 10)}.${t.slice(5, 7)}.</div>
      ${termine.filter(x => x.datum === t).map(x => `<a class="ev${x.art === 'termin' ? '' : ' auftrag'}" href="${x.art === 'termin' ? '#/kalender/termin/' + x.id : '#/auftrag/' + x.id}"
        title="${esc(x.titel || x.begegnung || '')}">${x.uhrzeit ? esc(x.uhrzeit) + ' ' : ''}${esc(x.titel || x.begegnung || 'Auftrag')}</a>`).join('')}</div>`).join('')}</div>` },
    termine: { titel: 'Nächste 14 Tage', link: '#/kalender', n: termine.length, html: () => liste(termine,
      a => a.art === 'termin' ? `<tr><td class="nowrap">${datum(a.datum)}${a.uhrzeit ? `<br><span class="muted small">${esc(a.uhrzeit)} Uhr</span>` : ''}</td>
        <td><a class="linkbtn" href="#/kalender/termin/${a.id}"><b>${esc(a.titel)}</b></a><br><span class="muted small">${esc(a.ort || '')}</span></td><td><span class="kal-chip termin">Termin</span></td></tr>`
      : `<tr><td class="nowrap">${ampelPunkt(a)}${datum(a.datum)}${a.uhrzeit ? `<br><span class="muted small">${esc(a.uhrzeit)} Uhr</span>` : ''}</td>
        <td>${auftragLink(a)}<br><span class="muted small">${esc([a.kunde, a.ort].filter(Boolean).join(' · '))}</span></td><td>${esc(a.status)}</td></tr>`, 'Keine Termine in den nächsten 14 Tagen.') },
    aufgaben: { titel: 'Aufgaben heute und überfällig', link: '#/aufgaben', n: d.aufgaben.length, html: () => `<div id="startAufgaben">${aufgabenListe(d.aufgaben, true)}</div>` },
    mails: { titel: 'Neue Mails', link: '#/mail', n: d.mails_neu.length, html: () => `<div id="startMails">${liste(d.mails_neu, x => `<tr>
      <td><a class="linkbtn" href="#/mail/${x.konto_id}/m/INBOX/${x.uid}"><b>${esc(x.betreff)}</b></a><br><span class="muted small">von ${esc(pfName(x.absender))} an ${esc(x.adresse)}</span></td>
      <td class="num"><button type="button" class="btn sm" data-mailerledigt="${x.konto_id}|${x.uid}">Erledigt</button></td></tr>`, 'Keine neuen Mails.')}</div>` },
    lieferungen: { titel: 'Überfällige Lieferungen', link: '#/lieferung', n: d.ueberfaellig.length, html: () => liste(d.ueberfaellig, a => `<tr><td class="nowrap">${ampelPunkt(a)}${datum(a.datum)}</td>
      <td>${auftragLink(a)}<br><span class="muted small">${esc(a.kunde)}</span></td><td class="num">Frist ${datum(a.lieferfrist)}</td></tr>`, 'Nichts überfällig.') },
    links: { titel: 'Links laufen in 7 Tagen ab', link: '#/lieferung', n: d.links_ablauf.length, html: () => liste(d.links_ablauf, l => `<tr><td>${auftragLink(l)}<br>
      <span class="muted small">${esc(l.kunde)} · ${esc(l.typ)}</span></td><td class="num">${ablaufText(l.laeuft_ab_am)}</td></tr>`, 'Kein Link läuft bald ab.') },
    vertraege: { titel: 'Vertragsfristen (60 Tage)', link: '#/vertraege', n: d.vertraege.length, html: () => liste(d.vertraege, v => `<tr><td><a class="linkbtn" href="#/vertraege"><b>${esc(v.kunde || '')}</b></a><br>
      <span class="muted small">${esc(v.art)}</span></td><td class="num">${fristBadge(v)}</td></tr>`, 'Keine Kündigungsfrist in den nächsten 60 Tagen.') },
    schnell: { titel: 'Schnellzugriff', html: () => `<div class="dash-quick">${[['#/auftraege', 'Aufträge'], ['#/vertraege', 'Verträge'], ['#/mail', 'Mail'],
      ['#/kunden', 'Kunden'], ['#/kalender', 'Kalender'], ['#/notizen', 'Notizen']].map(([h, t]) => `<a href="${h}">${t}</a>`).join('')}</div>` },
  };
}
function dashLayout(gespeichert) {
  const std = DASH_STANDARD.map(([k, an, breit]) => ({ k, an, breit }));
  if (!Array.isArray(gespeichert)) return std;
  const da = gespeichert.filter(w => std.some(s => s.k === w.k));
  return [...da, ...std.filter(s => !da.some(w => w.k === s.k)).map(s => ({ ...s, an: false }))];   // neue Widgets erst aus, damit die eigene Auswahl bleibt
}

App.pages.start = async (view) => {
  const d = await api('dashboard');
  const W = dashWidgets(d);
  const layout = dashLayout(d.layout);
  const wt = new Date(d.heute + 'T12:00').toLocaleDateString('de-DE', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
  const kpi = (href, label, wert, heiss) => `<a href="${href}"><small>${label}</small><b${heiss ? ' class="hot"' : ''}>${wert}</b></a>`;
  view.innerHTML = `<div class="dash-head"><h1>Hallo ${esc(App.me.display_name || App.me.username)}<small>${esc(wt)}</small></h1>
      <div class="btn-row"><a class="btn sm" href="#/auftraege">Aufträge</a><button type="button" class="btn sm" id="dashEdit">Anpassen</button></div></div>
    <div class="dash-kpis">${kpi('#/kalender', 'Termine 14 Tage', d.termine.length + d.eigene_termine.length)}${kpi('#/aufgaben', 'Aufgaben fällig', d.aufgaben.length, d.aufgaben.length)}
      ${kpi('#/mail', 'Neue Mails', d.mails_neu.length, d.mails_neu.length)}${kpi('#/lieferung', 'Lieferung überfällig', d.ueberfaellig.length, d.ueberfaellig.length)}</div>
    <div class="dash-grid">${layout.filter(w => w.an && W[w.k]).map(w => { const x = W[w.k]; return `<div class="card dash-w${w.breit ? ' w2' : ''}">
      <div class="dash-wh"><h3>${esc(x.titel)}${x.n ? `<span>${x.n}</span>` : ''}</h3>${x.link ? `<a href="${x.link}">Alle</a>` : ''}</div>
      <div class="dash-wb">${x.html()}</div></div>`; }).join('') || '<div class="card"><p class="muted">Alle Widgets sind ausgeblendet. Unter "Anpassen" wieder einschalten.</p></div>'}</div>`;
  $$('.balken span[data-breite]', view).forEach(el => { el.style.width = el.dataset.breite + '%'; });
  if ($('#startAufgaben')) aufgabenBinden($('#startAufgaben'), d.aufgaben, [], []);
  $('#startMails')?.addEventListener('click', async (ev) => {
    const v = ev.target.closest('button')?.dataset.mailerledigt;
    if (!v) return;
    const [k, u] = v.split('|');
    try { const r = await api('postfach/handled', 'POST', { konto: Number(k), folder: 'INBOX', uid: Number(u) }); toast(r.note || 'Erledigt'); badgeSync(); router(); }
    catch (e) { toast(e.message); }
  });
  $('#dashEdit').addEventListener('click', () => dashAnpassen(layout, W));
};

/* Widgets an- und ausschalten, sortieren, normal oder breit */
function dashAnpassen(layout, W) {
  const dlg = $('#modal');
  const l = layout.map(w => ({ ...w }));
  const zeichnen = () => {
    $('#dashListe', dlg).innerHTML = l.map((w, i) => `<div class="dash-edit-row${w.an ? '' : ' off'}">
      <label class="check"><input type="checkbox" data-an="${i}"${w.an ? ' checked' : ''}> ${esc(W[w.k].titel)}</label>
      <span class="btn-row"><button type="button" class="btn sm" data-breit="${i}" aria-pressed="${w.breit}">${w.breit ? 'breit' : 'normal'}</button>
        <button type="button" class="btn sm" data-hoch="${i}" aria-label="nach oben"${i ? '' : ' disabled'}>↑</button>
        <button type="button" class="btn sm" data-runter="${i}" aria-label="nach unten"${i < l.length - 1 ? '' : ' disabled'}>↓</button></span></div>`).join('');
  };
  dlg.innerHTML = `<div class="modal-box"><h2>Startseite anpassen</h2><div id="dashListe"></div>
    <div class="modal-foot"><button type="button" class="btn" id="dashStd">Standard</button><span class="btn-row"><button type="button" class="btn" id="dashZu">Abbrechen</button>
      <button type="button" class="btn primary" id="dashOk">Speichern</button></span></div></div>`;
  zeichnen();
  $('#dashListe', dlg).addEventListener('click', (ev) => {
    const b = ev.target.closest('button');
    if (!b) return;
    const d = b.dataset;
    if (d.breit) l[d.breit].breit = !l[d.breit].breit;
    if (d.hoch) { const i = Number(d.hoch); [l[i - 1], l[i]] = [l[i], l[i - 1]]; }
    if (d.runter) { const i = Number(d.runter); [l[i + 1], l[i]] = [l[i], l[i + 1]]; }
    zeichnen();
  });
  $('#dashListe', dlg).addEventListener('change', (ev) => { const i = ev.target.dataset.an; if (i !== undefined) { l[i].an = ev.target.checked; zeichnen(); } });
  const speichern = async (wert) => {
    try { await api('dashlayout', 'PUT', { layout: wert }); dlg.close(); toast('Startseite gespeichert'); router(); } catch (e) { toast(e.message); }
  };
  $('#dashZu').addEventListener('click', () => dlg.close());
  $('#dashOk').addEventListener('click', () => speichern(l));
  $('#dashStd').addEventListener('click', () => speichern(null));
  dlg.showModal();
}

/* ---------- Kalender ---------- */
const KAL_ARTEN = { auftrag: 'Aufträge', termin: 'Termine', aufgabe: 'Aufgaben', lieferfrist: 'Lieferfristen', vertrag: 'Vertragsfristen',
  ablauf: 'Link-Abläufe', extern: 'Fremder Kalender' };
const kalLink = e => e.art === 'vertrag' ? '#/vertraege' : e.art === 'aufgabe' ? '#/aufgaben' : e.art === 'termin' ? `#/kalender/termin/${e.id}`
  : e.art === 'extern' ? '' : `#/auftrag/${e.id}`;
function kalChip(e) {
  const txt = `${e.uhrzeit ? esc(e.uhrzeit) + (e.bis ? ' bis ' + esc(e.bis) : '') + ' ' : ''}${esc(e.titel)}${e.ort && e.art !== 'auftrag' ? ', ' + esc(e.ort) : ''}`;
  const href = kalLink(e);
  return href ? `<a class="kal-chip ${e.art}${e.status === 'Abgesagt' ? ' abgesagt' : ''}" href="${href}">${txt}</a>` : `<span class="kal-chip ${e.art}">${txt}</span>`;
}
const TERMIN_ARTEN = ['Besprechung', 'Shooting-Vorbereitung', 'Privat geblockt', 'Sonstiges'];
const ERINNERUNGEN = [['', 'keine'], ['0', 'zu Beginn'], ['15', '15 Minuten vorher'], ['30', '30 Minuten vorher'], ['60', '1 Stunde vorher'],
  ['120', '2 Stunden vorher'], ['1440', '1 Tag vorher']];
const WIEDERHOLUNG_OPT = [['', 'keine'], ['täglich', 'täglich'], ['wöchentlich', 'wöchentlich'], ['monatlich', 'monatlich'], ['jährlich', 'jährlich']];

function terminDialog(t, kunden, danach) {
  const felder = [
    { key: 'titel', label: 'Titel', required: true, full: true },
    { key: 'tag', label: 'Datum', type: 'date', required: true },
    { key: 'ganztaegig', label: 'Ganztägig', type: 'check' },
    { key: 'von', label: 'Von', type: 'time' },
    { key: 'bis', label: 'Bis', type: 'time' },
    { key: 'ort', label: 'Ort' },
    { key: 'art', label: 'Art', type: 'select', options: [['', 'ohne']].concat(TERMIN_ARTEN.map(x => [x, x])) },
    { key: 'wiederholung', label: 'Wiederholung', type: 'select', options: WIEDERHOLUNG_OPT },
    { key: 'wiederholung_bis', label: 'Wiederholen bis (leer: ohne Ende)', type: 'date' },
    { key: 'erinnerung_min', label: 'Erinnerung per Push', type: 'select', options: ERINNERUNGEN },
    { key: 'kunde_id', label: 'Kunde (optional)', type: 'select', options: [['', 'ohne']].concat(kunden.filter(k => !k.archiviert || k.id === t.kunde_id).map(k => [k.id, k.name])) },
    { key: 'notizen', label: 'Notizen', type: 'textarea', full: true },
  ];
  const rec = { ...t, tag: (t.beginn || '').slice(0, 10), von: (t.beginn || '').slice(11, 16), bis: (t.ende || '').slice(11, 16),
    erinnerung_min: t.erinnerung_min ?? '' };
  editRecord('termine', t.id ? 'Termin bearbeiten' : 'Termin anlegen', felder, rec, {
    umwandeln: (d) => {
      const { tag, von, bis, ...rest } = d;
      if (!d.ganztaegig && !von) throw new Error('Bitte eine Uhrzeit angeben oder "Ganztägig" wählen.');
      return { ...rest, beginn: d.ganztaegig ? tag : `${tag}T${von}`, ende: d.ganztaegig ? '' : (bis ? `${tag}T${bis}` : '') };
    },
    danach: danach || (() => { location.hash = '#/kalender'; }),
  });
}

App.pages.kalender = async (view, ...rest) => {
  if (!Filter.kArten) Filter.kArten = Object.keys(KAL_ARTEN);
  if (!Filter.kAnsicht) Filter.kAnsicht = matchMedia('(max-width: 700px)').matches ? 'liste' : 'monat';
  const t0 = new Date((Filter.kDatum || isoTag(new Date())) + 'T12:00');
  const y = t0.getFullYear(), mo = t0.getMonth() + 1;
  let start, ende, titel;
  if (Filter.kAnsicht === 'woche') {
    start = new Date(t0); start.setDate(t0.getDate() - (t0.getDay() + 6) % 7);
    ende = new Date(start); ende.setDate(start.getDate() + 6);
    titel = `Woche vom ${datum(isoTag(start))} bis ${datum(isoTag(ende))}`;
  } else if (Filter.kAnsicht === 'tag') {
    start = new Date(t0); ende = new Date(t0);
    titel = `${WOCHENTAGE[(t0.getDay() + 6) % 7]}, ${datum(isoTag(t0))}`;
  } else {
    const erster = new Date(y, mo - 1, 1), letzter = new Date(y, mo, 0);
    start = Filter.kAnsicht === 'monat' ? new Date(y, mo - 1, 1 - (erster.getDay() + 6) % 7) : erster;
    ende = Filter.kAnsicht === 'monat' ? new Date(y, mo - 1, letzter.getDate() + 6 - (letzter.getDay() + 6) % 7) : letzter;
    titel = `${MONATSNAMEN[mo - 1]} ${y}`;
  }
  const [alle, abo, fremd, kunden] = await Promise.all([api(`kalender?von=${isoTag(start)}&bis=${isoTag(ende)}`), api('kalender/abo'),
    api('kalender/fremd'), api('kunden')]);
  const eintraege = alle.filter(e => Filter.kArten.includes(e.art));
  const amTag = {};
  eintraege.forEach(e => (amTag[e.datum] = amTag[e.datum] || []).push(e));
  const heute = isoTag(new Date());
  const tagesListe = t => { const d = new Date(t + 'T12:00'); return `<div class="kal-agenda${t === heute ? ' heute' : ''}">
    <div class="kal-datum"><b>${WOCHENTAGE[(d.getDay() + 6) % 7]}, ${datum(t)}</b> <button type="button" class="linkbtn small muted" data-neu="${t}">+ Termin</button></div>
    ${(amTag[t] || []).map(kalChip).join('') || '<span class="muted small">frei</span>'}</div>`; };

  let inhalt;
  if (Filter.kAnsicht === 'monat') {
    let zellen = '';
    for (let d = new Date(start); d <= ende; d.setDate(d.getDate() + 1)) {
      const t = isoTag(d);
      zellen += `<div class="kal-tag${d.getMonth() !== mo - 1 ? ' fremd' : ''}${t === heute ? ' heute' : ''}">
        <button type="button" class="kal-nr linkbtn" data-tag="${t}" aria-label="${datum(t)} anzeigen">${d.getDate()}</button>${(amTag[t] || []).map(kalChip).join('')}</div>`;
    }
    inhalt = `<div class="kal-monat">${WOCHENTAGE.map(w => `<div class="kal-kopf">${w}</div>`).join('')}${zellen}</div>`;
  } else if (Filter.kAnsicht === 'woche' || Filter.kAnsicht === 'tag') {
    const tage = [];
    for (let d = new Date(start); d <= ende; d.setDate(d.getDate() + 1)) tage.push(isoTag(d));
    inhalt = `<div class="kal-woche">${tage.map(tagesListe).join('')}</div>`;
  } else {
    const tage = Object.keys(amTag).sort();
    inhalt = tage.length ? tage.map(tagesListe).join('') : '<p class="muted">In diesem Monat steht nichts an.</p>';
  }

  view.innerHTML = head('Kalender', titel)
    + `<div class="toolbar"><button class="btn sm" data-schritt="-1" aria-label="Zurück">‹</button><button class="btn sm" data-schritt="0">Heute</button>
      <button class="btn sm" data-schritt="1" aria-label="Weiter">›</button>
      <select class="input sm" id="kAnsicht" aria-label="Ansicht">${[['monat', 'Monat'], ['woche', 'Woche'], ['tag', 'Tag'], ['liste', 'Liste']].map(([k, t]) =>
        `<option value="${k}"${Filter.kAnsicht === k ? ' selected' : ''}>${t}</option>`).join('')}</select>
      <button class="btn sm primary" id="tNeuKal">Termin anlegen</button></div>
    <div class="toolbar kal-filter">${Object.entries(KAL_ARTEN).map(([k, t]) => `<label class="check"><input type="checkbox" data-art="${k}"${Filter.kArten.includes(k) ? ' checked' : ''}> <span class="kal-chip ${k}">${t}</span></label>`).join('')}</div>
    <div class="card" id="kalInhalt">${inhalt}</div>
    <div class="grid g2 kal-unten">
    <div class="card" id="aboCard"><h2>Kalender-Abo fürs iPhone</h2>
      <p class="muted small">Ein geheimer Link, den der iPhone-Kalender regelmäßig abruft: Einstellungen, Kalender, Accounts, Account hinzufügen, Andere,
        Kalenderabo hinzufügen. Er zeigt Aufträge und eigene Termine, nur Zeit, Ort und Titel, keine Beträge und keine Kontaktdaten. Klappt erst auf dem Server.</p>
      <p>${abo.aktiv ? '<span class="badge ok">eingerichtet</span>' : '<span class="badge plain">nicht eingerichtet</span>'}</p>
      <div id="aboLink"></div>
      <div class="btn-row"><button type="button" class="btn sm" id="aboNeu">${abo.aktiv ? 'Neuen Link erstellen (alter gilt dann nicht mehr)' : 'Link erstellen'}</button>
        ${abo.aktiv ? '<button type="button" class="btn sm danger" id="aboAus">Abschalten</button>' : ''}</div></div>
    <div class="card" id="fremdCard"><h2>Fremder Kalender einblenden</h2>
      <p class="muted small">ICS-Link eines anderen Kalenders, zum Beispiel Dienstplan oder privater Kalender. Die Termine erscheinen nur hier im Kalender,
        nie im Kalender-Abo. Abgerufen wird alle 30 Minuten. Der Link wird geschützt gespeichert und nicht wieder angezeigt.</p>
      ${fremd.aktiv ? `<p><span class="badge ${fremd.fehler ? 'bad' : 'ok'}">${fremd.fehler ? 'Fehler beim Abruf' : 'eingebunden'}</span> ${esc(fremd.host)}
        ${fremd.zeit ? `<br><span class="muted small">Zuletzt abgerufen ${datum(fremd.zeit)}, ${esc(fremd.zeit.slice(11, 16))} Uhr, ${fremd.anzahl} Termine.</span>` : ''}
        ${fremd.fehler ? `<br><span class="small">${esc(fremd.fehler)}</span>` : ''}</p>` : ''}
      <form class="btn-row" id="fremdForm"><input class="input" type="url" name="url" placeholder="https:// oder webcal://" aria-label="ICS-Link" required>
        <button class="btn sm primary">${fremd.aktiv ? 'Ersetzen' : 'Einbinden'}</button></form>
      ${fremd.aktiv ? '<div class="btn-row"><button type="button" class="btn sm" id="fremdAbruf">Jetzt abrufen</button><button type="button" class="btn sm danger" id="fremdAus">Entfernen</button></div>' : ''}</div>
    </div>`;

  const schieben = n => {
    const d = new Date(t0);
    if (n === 0) return isoTag(new Date());
    if (Filter.kAnsicht === 'woche') d.setDate(d.getDate() + 7 * n);
    else if (Filter.kAnsicht === 'tag') d.setDate(d.getDate() + n);
    else { d.setDate(1); d.setMonth(d.getMonth() + n); }
    return isoTag(d);
  };
  $('.toolbar', view).addEventListener('click', (ev) => {
    const n = ev.target.closest('button')?.dataset.schritt;
    if (n === undefined) return;
    Filter.kDatum = schieben(Number(n));
    router();
  });
  $('#kAnsicht').addEventListener('change', (ev) => { Filter.kAnsicht = ev.target.value; router(); });
  $$('[data-art]', view).forEach(cb => cb.addEventListener('change', () => {
    Filter.kArten = $$('[data-art]', view).filter(x => x.checked).map(x => x.dataset.art);
    router();
  }));
  $('#kalInhalt').addEventListener('click', (ev) => {
    const b = ev.target.closest('button')?.dataset || {};
    if (b.tag) { Filter.kDatum = b.tag; Filter.kAnsicht = 'tag'; router(); }
    if (b.neu) terminDialog({ beginn: b.neu }, kunden, () => router());
  });
  $('#tNeuKal').addEventListener('click', () => terminDialog({ beginn: Filter.kAnsicht === 'tag' ? isoTag(t0) : isoTag(new Date()) }, kunden, () => router()));
  $('#aboNeu').addEventListener('click', async () => {
    if (abo.aktiv && !confirm('Neuen Link erstellen? Der bisherige Link funktioniert danach nicht mehr.')) return;
    try {
      const r = await api('kalender/abo', 'POST', {});
      $('#aboLink').innerHTML = `<p class="warnline small">Diesen Link jetzt kopieren und im iPhone eintragen. Er wird nur dieses eine Mal angezeigt.</p>
        <div class="btn-row"><input class="input" id="aboUrl" readonly value="${esc(r.link)}" aria-label="Kalender-Link"><button type="button" class="btn sm" id="aboCopy">Kopieren</button></div>`;
      $('#aboCopy').addEventListener('click', () => copyText(r.link));
      $('#aboNeu').textContent = 'Neuen Link erstellen (alter gilt dann nicht mehr)';
      abo.aktiv = true;
    } catch (e) { toast(e.message); }
  });
  $('#aboAus')?.addEventListener('click', async () => {
    if (!confirm('Kalender-Abo abschalten? Der iPhone-Kalender bekommt danach keine Termine mehr.')) return;
    try { await api('kalender/abo', 'DELETE'); toast('Abgeschaltet'); router(); } catch (e) { toast(e.message); }
  });
  $('#fremdForm').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    try { const r = await api('kalender/fremd', 'PUT', { url: ev.target.elements.url.value.trim() }); toast(r.fehler ? 'Gespeichert, aber: ' + r.fehler : `${r.anzahl} Termine eingelesen`); router(); }
    catch (e) { toast(e.message); }
  });
  $('#fremdAbruf')?.addEventListener('click', async () => { const r = await api('kalender/fremd/abrufen', 'POST', {}); toast(r.fehler || `${r.anzahl} Termine eingelesen`); router(); });
  $('#fremdAus')?.addEventListener('click', async () => {
    if (!confirm('Fremden Kalender entfernen?')) return;
    await api('kalender/fremd', 'DELETE'); toast('Entfernt'); router();
  });
  if (rest[0] === 'termin' && rest[1]) {   // #/kalender/termin/<id>: Termin direkt bearbeiten
    try { terminDialog(await api('termine/' + Number(rest[1])), kunden); } catch (e) { toast(e.message); }
  }
};

/* ---------- Aufgaben ---------- */
const PRIO_KLASSE = { Hoch: 'bad', Mittel: 'plain', Niedrig: 'plain' };
function aufgabenListe(liste, kurz) {
  if (!liste.length) return '<p class="muted">Keine Aufgaben.</p>';
  const heute = isoTag(new Date());
  return `<ul class="aufgaben">${liste.map(x => `<li class="${x.status === 'Erledigt' ? 'erledigt' : ''}">
    <input type="checkbox" data-erledigt="${x.id}" aria-label="${esc(x.titel)} erledigt"${x.status === 'Erledigt' ? ' checked' : ''}>
    <div><button type="button" class="linkbtn" data-aufgabe="${x.id}"><b>${esc(x.titel)}</b></button>
      ${x.prioritaet === 'Hoch' ? `<span class="badge ${PRIO_KLASSE.Hoch}">hoch</span>` : ''}${x.status === 'In Arbeit' ? '<span class="badge warn">in Arbeit</span>' : ''}
      ${x.wiederholung ? `<span class="muted small">(${esc(x.wiederholung)})</span>` : ''}
      <br><span class="small ${x.faellig && x.faellig < heute && x.status !== 'Erledigt' ? 'rot' : 'muted'}">${x.faellig ? 'fällig ' + datum(x.faellig) : 'ohne Datum'}</span>
      ${!kurz && x.auftrag_id ? ` <a class="small" href="#/auftrag/${x.auftrag_id}">zum Auftrag</a>` : ''}
      ${x.mail_verweis_id ? ` <a class="small" href="#/mail/verweis/${x.mail_verweis_id}">zur Mail</a>` : ''}</div></li>`).join('')}</ul>`;
}
function aufgabenBinden(box, liste, kunden, auftraege) {
  box.addEventListener('change', async (ev) => {
    const id = ev.target.dataset.erledigt;
    if (!id) return;
    try {
      await api('aufgaben/' + id, 'PUT', { status: ev.target.checked ? 'Erledigt' : 'Offen' });
      toast(ev.target.checked ? 'Erledigt' : 'Wieder offen');
      ev.target.closest('li').classList.toggle('erledigt', ev.target.checked);
      badgeSync();
    } catch (e) { toast(e.message); ev.target.checked = !ev.target.checked; }
  });
  box.addEventListener('click', async (ev) => {
    const id = ev.target.closest('button')?.dataset.aufgabe;
    if (!id) return;
    const [k, a] = kunden.length ? [kunden, auftraege] : await Promise.all([api('kunden'), api('auftraege')]);
    aufgabeDialog(byId(liste, id), k, a);
  });
}
function aufgabeDialog(x, kunden, auftraege) {
  const felder = [
    { key: 'titel', label: 'Titel', required: true, full: true },
    { key: 'faellig', label: 'Fällig am', type: 'date' },
    { key: 'prioritaet', label: 'Priorität', type: 'select', options: [['Mittel', 'Mittel'], ['Hoch', 'Hoch'], ['Niedrig', 'Niedrig']] },
    { key: 'status', label: 'Status', type: 'select', options: [['Offen', 'Offen'], ['In Arbeit', 'In Arbeit'], ['Erledigt', 'Erledigt']] },
    { key: 'wiederholung', label: 'Wiederholen (neue Aufgabe beim Erledigen)', type: 'select', options: WIEDERHOLUNG_OPT },
    { key: 'kunde_id', label: 'Kunde', type: 'select', options: [['', 'ohne']].concat(kunden.filter(k => !k.archiviert || k.id === x.kunde_id).map(k => [k.id, k.name])) },
    { key: 'auftrag_id', label: 'Auftrag', type: 'select', options: [['', 'ohne']].concat(auftraege.filter(a => !a.archiviert || a.id === x.auftrag_id).slice(-200)
      .map(a => [a.id, `${datum(a.datum)} ${a.begegnung || ''}`])) },
    { key: 'notizen', label: 'Notizen', type: 'textarea', full: true },
  ];
  editRecord('aufgaben', x.id ? 'Aufgabe bearbeiten' : 'Aufgabe anlegen', felder, x,
    { danach: () => { badgeSync(); router(); }, fix: x.mail_verweis_id ? { mail_verweis_id: x.mail_verweis_id } : {} });
}

App.pages.aufgaben = async (view) => {
  const [alle, kunden, auftraege] = await Promise.all([api('aufgaben'), api('kunden'), api('auftraege')]);
  const heute = isoTag(new Date());
  const w = new Date(); w.setDate(w.getDate() + 6 - (w.getDay() + 6) % 7);
  const sonntag = isoTag(w);
  const offen = alle.filter(x => x.status !== 'Erledigt');
  const ANSICHTEN = {
    heute: ['Heute', offen.filter(x => x.faellig && x.faellig <= heute)],
    woche: ['Diese Woche', offen.filter(x => x.faellig && x.faellig <= sonntag)],
    ueberfaellig: ['Überfällig', offen.filter(x => x.faellig && x.faellig < heute)],
    alle: ['Alle offenen', offen],
    erledigt: ['Erledigt', alle.filter(x => x.status === 'Erledigt').sort((a, b) => (b.erledigt_am || '').localeCompare(a.erledigt_am || '')).slice(0, 100)],
  };
  const an = Filter.tAnsicht || 'heute';
  view.innerHTML = head('Aufgaben')
    + `<form class="toolbar" id="tSchnell"><input class="input" name="titel" placeholder="Neue Aufgabe" aria-label="Neue Aufgabe" required>
      <input class="input" type="date" name="faellig" value="${heute}" aria-label="Fällig am"><button class="btn primary">Hinzufügen</button></form>
    <div class="toolbar tabs">${Object.entries(ANSICHTEN).map(([k, [t, l]]) => `<button type="button" class="btn sm${k === an ? ' primary' : ''}" data-ansicht="${k}">${t} (${l.length})</button>`).join('')}</div>
    <div class="card" id="tListe">${aufgabenListe(ANSICHTEN[an][1])}</div>`;
  $('.tabs', view).addEventListener('click', (ev) => { const k = ev.target.closest('button')?.dataset.ansicht; if (k) { Filter.tAnsicht = k; router(); } });
  $('#tSchnell').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    try { await api('aufgaben', 'POST', { titel: ev.target.elements.titel.value.trim(), faellig: ev.target.elements.faellig.value }); toast('Angelegt'); badgeSync(); router(); }
    catch (e) { toast(e.message); }
  });
  aufgabenBinden($('#tListe'), alle, kunden, auftraege);
};

/* ---------- Einstellungen: Aufgaben-Vorlagen je Paket ---------- */
async function vorlagenKarte(box, pakete) {
  const vorlagen = await api('aufgaben_vorlagen');
  const felder = [
    { key: 'paket_id', label: 'Paket', type: 'select', required: true, options: pakete.map(p => [p.id, p.name]) },
    { key: 'titel', label: 'Aufgabe', required: true },
    { key: 'tage_offset', label: 'Fällig: Tage nach dem Auftrag (negativ: davor)', type: 'text' },
    { key: 'prioritaet', label: 'Priorität', type: 'select', options: [['Mittel', 'Mittel'], ['Hoch', 'Hoch'], ['Niedrig', 'Niedrig']] },
    { key: 'sort', label: 'Reihenfolge', type: 'number' },
  ];
  const tage = n => n === 0 ? 'am Tag des Auftrags' : n > 0 ? `${n} ${n === 1 ? 'Tag' : 'Tage'} danach` : `${-n} ${n === -1 ? 'Tag' : 'Tage'} vorher`;
  box.innerHTML = `<h2>Aufgaben je Paket</h2><p class="muted small">Diese Aufgaben entstehen automatisch beim Anlegen eines Auftrags.</p>
    ${pakete.map(p => { const v = vorlagen.filter(x => x.paket_id === p.id); return `<details><summary><b>${esc(p.name)}</b> <span class="muted small">(${v.length})</span></summary>
      <ul class="kontakte">${v.map(x => `<li><button type="button" class="linkbtn" data-av="${x.id}">${esc(x.titel)}</button> <span class="muted small">${tage(x.tage_offset || 0)}</span></li>`).join('')}</ul>
      <button type="button" class="btn sm" data-avneu="${p.id}">Aufgabe hinzufügen</button></details>`; }).join('')}`;
  box.addEventListener('click', (ev) => {
    const b = ev.target.closest('button')?.dataset || {};
    if (b.av) editRecord('aufgaben_vorlagen', 'Vorlage bearbeiten', felder, byId(vorlagen, b.av));
    if (b.avneu) editRecord('aufgaben_vorlagen', 'Vorlage hinzufügen', felder, { paket_id: Number(b.avneu), tage_offset: 0 });
  });
}

/* ---------- Postfach (nach App.pages.postfach im Hub): mehrere Konten, live per IMAP, nur Text ---------- */
const pfDate = d => { const x = new Date(d); if (isNaN(x)) return esc(d || '');
  return new Date().toDateString() === x.toDateString() ? x.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' })
    : x.toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: '2-digit' }); };
const pfAddr = f => { const m = String(f || '').match(/<([^>]+)>/); return (m ? m[1] : String(f || '')).trim(); };
const pfName = f => { const m = String(f || '').match(/^\s*"?([^"<]*?)"?\s*<([^>]+)>/); return m ? (m[1].trim() || m[2]) : String(f || ''); };
const pfEnc = s => encodeURIComponent(s);
const pfIstErledigt = f => f.split(/[./]/).pop().trim().toLowerCase() === 'erledigt';

async function refreshMailBadge() {
  let n = 0;
  try { n = (await api('postfach/status')).unseen || 0; } catch { return; }
  $$('[data-mailbadge]').forEach(b => { b.textContent = n > 99 ? '99+' : n; b.classList.toggle('hidden', !n); b.title = n === 1 ? '1 ungelesene Mail' : `${n} ungelesene Mails`; });
}
setTimeout(refreshMailBadge, 2000);
setInterval(() => { if (!document.hidden) refreshMailBadge(); }, 60000);

App.pages.mail = async (view, ...args) => {
  if (args[0] === 'verweis') {   // aus einer Aufgabe: die verknüpfte Mail wiederfinden
    try {
      const v = await api('mail_verweise/' + Number(args[1]));
      const f = await api(`postfach/finde?konto=${v.konto_id}&verweis=${v.id}`);
      location.replace(`#/mail/${v.konto_id}/m/${pfEnc(f.folder)}/${f.uid}`);
    } catch (e) { view.innerHTML = head('Mail') + `<div class="card"><p>${esc(e.message)}</p></div>`; }
    return;
  }
  const konten = await api('postfach/konten');
  if (!konten.length) {
    view.innerHTML = head('Mail') + `<div class="card"><p>Noch kein Mailkonto eingerichtet.</p><p class="muted small">Unter Einstellungen, Mailkonten ein Postfach hinterlegen
      (Adresse, SMTP-Server, Passwort). Bei Gmail braucht es ein App-Passwort.</p><a class="btn" href="#/einstellungen">Zu den Einstellungen</a></div>`;
    return;
  }
  const kid = Number(args[0]) || konten[0].id;
  App._pf = App._pf || {};
  const st = App._pf[kid] || (App._pf[kid] = { folder: 'INBOX', page: 0, q: '' });
  if (args[1] === 'f' && args[2]) { st.folder = decodeURIComponent(args[2]); st.page = 0; }
  view.innerHTML = head('Mail') + '<div class="card"><p class="muted">Postfach wird geladen ...</p></div>';
  let info;
  try { info = await api(`postfach/folders?konto=${kid}`); }
  catch (e) {
    view.innerHTML = head('Mail') + `<div class="card"><b>Postfach nicht erreichbar</b><p>${esc(e.message)}</p><a class="btn" href="#/einstellungen">Zu den Einstellungen</a></div>`;
    return;
  }
  const folders = info.folders;
  if (!folders.some(f => f.name === st.folder)) st.folder = (folders.find(f => f.role === 'inbox') || folders[0] || { name: 'INBOX' }).name;
  const pre = `#/mail/${kid}`;
  const boxen = info.konten.length > 1 ? `<div class="pf-boxes">${info.konten.map(k => `<a href="#/mail/${k.id}" class="${k.id === kid ? 'active' : ''}">${esc(k.adresse)}</a>`).join('')}</div>` : '';
  const q = info.quota;
  const mb = n => n >= 1073741824 ? (n / 1073741824).toFixed(1).replace('.', ',') + ' GB' : Math.round(n / 1048576) + ' MB';
  view.innerHTML = `<div class="page-head pf-head"><h1>Mail<small>${esc(info.adresse)}</small></h1>
      <div class="btn-row"><button class="btn primary" id="pfNeu">Neue Mail</button><button class="btn" id="pfRechnung">Rechnung senden</button><button class="btn" id="pfVert">Verteiler</button>
        <a class="btn" href="${pre}/f/${pfEnc(st.folder)}">Aktualisieren</a></div></div>
    <div class="pf-layout"><nav class="pf-folders" aria-label="Ordner">${boxen}${folders.map(f => `<a href="${pre}/f/${pfEnc(f.name)}"
      class="${f.name === st.folder ? 'active' : ''}${f.depth ? ' sub d' + Math.min(4, f.depth) : ''}">
      <span>${esc(f.label)}</span>${f.unseen ? ` <span class="badge bad">${f.unseen}</span>` : ''}</a>`).join('')}
      <button type="button" class="pf-newdir" id="pfOrdnerNeu">+ Neuer Ordner</button>
      ${q ? `<div class="pf-quota${q.warn ? ' warn' : ''}"><div class="balken${q.warn ? ' warn' : ''}"><span data-breite="${Math.min(100, Math.round(q.used / q.limit * 100))}"></span></div>
        <span class="small">${mb(q.used)} von ${mb(q.limit)} belegt, ${mb(Math.max(0, q.limit - q.used))} frei</span></div>` : ''}</nav>
      <div id="pfMain"><div class="card"><p class="muted">Lädt ...</p></div></div></div>`;
  $$('.pf-quota [data-breite]', view).forEach(el => { el.style.width = el.dataset.breite + '%'; });
  const ctx = { kid, info, konten: info.konten, folders };
  $('#pfNeu').addEventListener('click', () => pfCompose(ctx, {}));
  $('#pfVert').addEventListener('click', () => pfVerteiler());
  $('#pfRechnung').addEventListener('click', () => rechnungSenden());
  $('#pfOrdnerNeu').addEventListener('click', () => pfOrdnerDialog(ctx, null));
  const main = $('#pfMain');
  if (args[1] === 'm' && args[3]) return pfShow(main, ctx, decodeURIComponent(args[2]), args[3]);
  const ordner = folders.find(f => f.name === st.folder) || {};
  const rolle = ordner.role || '';
  const schnellErledigt = !pfIstErledigt(st.folder) && !['sent', 'drafts', 'trash', 'junk'].includes(rolle);
  const sel = new Set();
  let selMode = false;

  const liste = async () => {
    main.innerHTML = '<div class="card"><p class="muted">Lädt ...</p></div>';
    let r;
    try { r = await api(`postfach/messages?konto=${kid}&folder=${pfEnc(st.folder)}&page=${st.page}${st.q ? '&q=' + pfEnc(st.q) : ''}`); }
    catch (e) { main.innerHTML = `<div class="card"><p>${esc(e.message)}</p></div>`; return; }
    sel.clear();
    const gesendet = rolle === 'sent';
    main.innerHTML = `<form class="toolbar" id="pfSuche"><input class="input" name="q" placeholder="Suchen (Absender, Betreff, Text)" value="${esc(st.q)}" aria-label="Mails suchen">
        <button class="btn sm">Suchen</button>${st.q ? '<button type="button" class="btn sm" id="pfAlle">Alle zeigen</button>' : ''}
        <span class="muted small">${r.total} Mail${r.total === 1 ? '' : 's'}</span>
        ${r.items.length ? `<button type="button" class="btn sm" id="pfSelMode">${selMode ? 'Fertig' : 'Auswählen'}</button>` : ''}
        ${r.items.some(m => !m.seen) ? '<button type="button" class="btn sm" id="pfAllRead" title="Alle Mails in diesem Ordner als gelesen markieren">Alle gelesen</button>' : ''}
        ${rolle === '' ? '<button type="button" class="btn sm" id="pfOrdnerEdit">Ordner bearbeiten</button>' : ''}</form>
      <div id="pfBulk"></div>
      <div class="card pf-list${selMode ? ' sel' : ''}">${r.items.map(m => `<a class="pf-row ${m.seen ? '' : 'unread'}" href="${pre}/m/${pfEnc(st.folder)}/${m.uid}" data-uid="${m.uid}">
          ${selMode ? '<span class="pf-check" aria-hidden="true"></span>' : ''}
          <span class="pf-from">${esc(pfName(gesendet ? m.to : m.from))}</span>
          <span class="pf-subj">${m.inbox === 'neu' ? '<span class="badge bad">neu</span> ' : ''}${m.answered ? '<span class="badge plain" title="beantwortet">beantwortet</span> ' : ''}${esc(m.subject)}
            ${m.attachment ? ' <span class="badge plain">Anhang</span>' : ''}${m.kunde ? ` <span class="badge ok">${esc(m.kunde)}</span>` : ''}</span>
          <span class="pf-date">${pfDate(m.date)}${schnellErledigt && !selMode ? `<button type="button" class="pf-done" data-done="${m.uid}" title="Erledigt: in einen Ordner verschieben" aria-label="Erledigt">✓</button>` : ''}</span></a>`).join('')
          || '<p class="muted pf-leer">Keine Mails.</p>'}</div>
      ${r.pages > 1 ? `<div class="btn-row">${st.page > 0 ? '<button class="btn sm" id="pfNeuer">Neuere</button>' : ''}<span class="muted small">Seite ${r.page + 1} von ${r.pages}</span>
        ${st.page < r.pages - 1 ? '<button class="btn sm" id="pfAelter">Ältere</button>' : ''}</div>` : ''}`;
    const bulk = () => {
      $('#pfBulk').innerHTML = selMode ? `<div class="toolbar pf-bulk"><b>${sel.size} ausgewählt</b>
        <button type="button" class="btn sm" data-bulk="alle">Alle auf dieser Seite</button>
        ${sel.size ? `<button type="button" class="btn sm" data-bulk="gelesen">Gelesen</button><button type="button" class="btn sm" data-bulk="ungelesen">Ungelesen</button>
          ${schnellErledigt ? '<button type="button" class="btn sm" data-bulk="erledigt">Erledigt</button>' : ''}<button type="button" class="btn sm" data-bulk="verschieben">Verschieben</button>
          <button type="button" class="btn sm danger" data-bulk="loeschen">Löschen</button>` : '<span class="muted small">Mails antippen, um sie zu markieren</span>'}</div>` : '';
      $$('.pf-row', main).forEach(a => a.classList.toggle('picked', sel.has(Number(a.dataset.uid))));
    };
    bulk();
    $('#pfSuche').addEventListener('submit', (ev) => { ev.preventDefault(); st.q = ev.target.elements.q.value.trim(); st.page = 0; liste(); });
    $('#pfAlle')?.addEventListener('click', () => { st.q = ''; st.page = 0; liste(); });
    $('#pfNeuer')?.addEventListener('click', () => { st.page--; liste(); });
    $('#pfAelter')?.addEventListener('click', () => { st.page++; liste(); });
    $('#pfSelMode')?.addEventListener('click', () => { selMode = !selMode; liste(); });
    $('#pfOrdnerEdit')?.addEventListener('click', () => pfOrdnerDialog(ctx, ordner));
    $('#pfAllRead')?.addEventListener('click', async () => {
      try { const x = await api('postfach/allread', 'POST', { konto: kid, folder: st.folder }); toast(`${x.count} als gelesen markiert`); badgeSync(); router(); } catch (e) { toast(e.message); }
    });
    main.querySelector('.pf-list').addEventListener('click', async (ev) => {
      const done = ev.target.closest('[data-done]');
      const row = ev.target.closest('.pf-row');
      if (done) {
        ev.preventDefault(); ev.stopPropagation();
        const ziel = await pfZiel(ctx, 'Erledigt: wohin damit?', st.folder, false);
        if (ziel === null) return;
        done.disabled = true;
        try { const x = await api('postfach/handled', 'POST', { konto: kid, folder: st.folder, uid: Number(done.dataset.done), dest: ziel }); toast(x.note || 'Erledigt'); badgeSync(); liste(); }
        catch (e) { toast(e.message); done.disabled = false; }
        return;
      }
      if (selMode && row) {   // im Auswahlmodus markiert ein Tippen die Zeile, statt sie zu öffnen
        ev.preventDefault();
        const u = Number(row.dataset.uid);
        sel.has(u) ? sel.delete(u) : sel.add(u);
        bulk();
      }
    });
    $('#pfBulk').addEventListener('click', async (ev) => {
      const was = ev.target.closest('[data-bulk]')?.dataset.bulk;
      if (!was) return;
      if (was === 'alle') { r.items.forEach(m => sel.add(m.uid)); return bulk(); }
      const uids = [...sel];
      let ziel = '';
      if (was === 'erledigt' || was === 'verschieben') {
        ziel = await pfZiel(ctx, was === 'erledigt' ? 'Erledigt: wohin damit?' : 'Verschieben nach', st.folder, was === 'verschieben');
        if (ziel === null || (was === 'verschieben' && !ziel)) return;
      }
      if (was === 'loeschen' && !confirm(`${uids.length} Mail${uids.length === 1 ? '' : 's'} löschen? Sie kommen in den Papierkorb, im Papierkorb selbst werden sie endgültig gelöscht.`)) return;
      // shortcut: eine Anfrage je Mail (jede mit eigener IMAP-Anmeldung), reicht für eine Seite mit 40 Mails
      let ok = 0;
      for (const uid of uids) {
        try {
          if (was === 'gelesen' || was === 'ungelesen') await api('postfach/flag', 'POST', { konto: kid, folder: st.folder, uid, flag: 'seen', value: was === 'gelesen' });
          if (was === 'erledigt') await api('postfach/handled', 'POST', { konto: kid, folder: st.folder, uid, dest: ziel });
          if (was === 'verschieben') await api('postfach/move', 'POST', { konto: kid, folder: st.folder, uid, target: ziel });
          if (was === 'loeschen') await api('postfach/delete', 'POST', { konto: kid, folder: st.folder, uid });
          ok++;
        } catch (e) { toast(e.message); }
      }
      toast(`${ok} von ${uids.length} erledigt`);
      selMode = false;
      badgeSync();
      if (was === 'gelesen' || was === 'ungelesen') liste(); else router();
    });
  };
  liste();
  refreshMailBadge();
};

/* Zielordner wählen: für Erledigt (Erledigt, Archiv, eigene Ordner) oder Verschieben (alle außer Entwürfe und Gesendet).
   Liefert den Ordnernamen, '' für den Standard Erledigt oder null bei Abbruch */
function pfZiel(ctx, titel, aktuell, alle) {
  const dlg = $('#modal');
  const liste = ctx.folders.filter(f => f.name !== aktuell && !['drafts', 'sent'].includes(f.role) && (alle || !['trash', 'junk', 'inbox'].includes(f.role)));
  return new Promise((fertig) => {
    let wert = null;
    dlg.innerHTML = `<div class="modal-box"><h2>${esc(titel)}</h2><div class="pf-dest">${alle ? '' : '<button type="button" class="pf-dest-btn" data-ziel=""><b>Erledigt</b> <span class="muted small">Standard</span></button>'}
      ${liste.filter(f => alle || !pfIstErledigt(f.name)).map(f => `<button type="button" class="pf-dest-btn${f.depth ? ' sub d' + Math.min(4, f.depth) : ''}" data-ziel="${esc(f.name)}">${esc(f.label)}</button>`).join('')}</div>
      <div class="modal-foot"><span></span><button type="button" class="btn" id="pzZu">Abbrechen</button></div></div>`;
    dlg.addEventListener('close', () => fertig(wert), { once: true });
    $('#pzZu').addEventListener('click', () => dlg.close());
    $('.pf-dest', dlg).addEventListener('click', (ev) => { const b = ev.target.closest('[data-ziel]'); if (b) { wert = b.dataset.ziel; dlg.close(); } });
    dlg.showModal();
  });
}

/* Eigene Ordner: anlegen (auch als Unterordner), umbenennen, verschieben, löschen (nur leer) */
function pfOrdnerDialog(ctx, f) {
  const dlg = $('#modal');
  const eigene = ctx.folders.filter(x => x.role === '' && (!f || (x.name !== f.name && !x.name.startsWith(f.name + (f.delim || '.')))));
  const elter = f ? (ctx.folders.find(x => f.delim && f.name.startsWith(x.name + f.delim) && f.name.slice(x.name.length + 1).indexOf(f.delim) < 0 && x.role === '') || {}).name || '' : '';
  dlg.innerHTML = `<form class="modal-box"><h2>${f ? 'Ordner bearbeiten' : 'Neuer Ordner'}</h2>
    <div class="field"><label for="po_name">Name</label><input class="input" id="po_name" maxlength="60" value="${esc(f ? f.label : '')}" required></div>
    <div class="field"><label for="po_parent">Liegt in</label><select class="input" id="po_parent"><option value="">oberste Ebene</option>
      ${eigene.map(x => `<option value="${esc(x.name)}"${x.name === elter ? ' selected' : ''}>${'  '.repeat(x.depth || 0)}${esc(x.label)}</option>`).join('')}</select></div>
    <p class="muted small">Ohne Punkt, Schrägstrich, Stern, Prozent und Anführungszeichen. Unterordner ziehen beim Verschieben mit.</p>
    <div class="modal-foot"><span>${f ? '<button type="button" class="btn danger" id="poDel">Löschen</button>' : ''}</span>
      <span class="btn-row"><button type="button" class="btn" id="poZu">Abbrechen</button><button class="btn primary">Speichern</button></span></div></form>`;
  const senden = async (body) => {
    try {
      const r = await api('postfach/folder', 'POST', { konto: ctx.kid, ...body });
      dlg.close();
      toast(body.action === 'delete' ? 'Ordner gelöscht' : 'Gespeichert');
      location.hash = `#/mail/${ctx.kid}/f/${pfEnc(body.action === 'delete' ? 'INBOX' : r.name)}`;
    } catch (e) { toast(e.message); }
  };
  $('#poZu').addEventListener('click', () => dlg.close());
  $('#poDel')?.addEventListener('click', () => { if (confirm('Diesen Ordner löschen? Das geht nur, wenn er leer ist.')) senden({ action: 'delete', folder: f.name }); });
  $('form', dlg).addEventListener('submit', (ev) => {
    ev.preventDefault();
    senden({ action: f ? 'rename' : 'create', folder: f ? f.name : '', name: $('#po_name').value, parent: $('#po_parent').value });
  });
  dlg.showModal();
}

/* Verteiler: gespeicherte Empfängerlisten, beim Schreiben einfügen */
async function pfVerteiler() {
  const listen = await api('mail_verteiler');
  const felder = [
    { key: 'name', label: 'Name', required: true, full: true },
    { key: 'adressen', label: 'Adressen (eine je Zeile)', type: 'textarea', full: true },
    { key: 'sort', label: 'Reihenfolge', type: 'number' },
  ];
  const dlg = $('#modal');
  const n = v => (v.adressen || '').split('\n').filter(Boolean).length;
  dlg.innerHTML = `<div class="modal-box"><h2>Verteiler</h2>
    ${listen.length ? `<ul class="kontakte">${listen.map(v => `<li><button type="button" class="linkbtn" data-vt="${v.id}"><b>${esc(v.name)}</b></button>
      <span class="muted small">${n(v)} Adresse${n(v) === 1 ? '' : 'n'}</span></li>`).join('')}</ul>` : '<p class="muted">Noch kein Verteiler.</p>'}
    <p class="muted small">Beim Schreiben einer Mail lässt sich ein Verteiler einfügen. Mit "An jeden einzeln senden" sieht jede Person nur sich als Empfänger.</p>
    <div class="modal-foot"><button type="button" class="btn" id="vtNeu">Verteiler anlegen</button><button type="button" class="btn" id="vtZu">Schließen</button></div></div>`;
  const nachher = () => pfVerteiler();
  $('#vtZu').addEventListener('click', () => dlg.close());
  $('#vtNeu').addEventListener('click', () => dlg.close() || editRecord('mail_verteiler', 'Verteiler anlegen', felder, {}, { danach: nachher }));
  $('.kontakte', dlg)?.addEventListener('click', (ev) => {
    const id = ev.target.closest('[data-vt]')?.dataset.vt;
    if (id) { dlg.close(); editRecord('mail_verteiler', 'Verteiler bearbeiten', felder, byId(listen, id), { danach: nachher }); }
  });
  if (!dlg.open) dlg.showModal();
}

async function pfShow(main, ctx, folder, uid) {
  let m;
  try { m = await api(`postfach/message?konto=${ctx.kid}&folder=${pfEnc(folder)}&uid=${Number(uid)}`); }
  catch (e) { main.innerHTML = `<div class="card"><p>${esc(e.message)}</p></div>`; return; }
  const zurueck = `#/mail/${ctx.kid}/f/${pfEnc(folder)}`;
  main.innerHTML = `<div class="card pf-msg">
      <div class="btn-row pf-knoepfe"><a class="btn sm" href="${zurueck}">Zurück</a>
        <button class="btn sm primary" id="pmAntw">Antworten</button><button class="btn sm" id="pmAlle">Allen antworten</button><button class="btn sm" id="pmWeiter">Weiterleiten</button>
        ${m.draft ? '<button class="btn sm primary" id="pmEntwurf">Weiter bearbeiten</button>' : ''}
        ${pfIstErledigt(folder) ? '' : '<button class="btn sm" id="pmErledigt" title="In einen Ordner verschieben und als erledigt markieren">Erledigt</button>'}
        <button class="btn sm" id="pmMove">Verschieben</button>
        <button class="btn sm" id="pmUngelesen">Als ungelesen</button><button class="btn sm danger" id="pmLoeschen">Löschen</button></div>
      <div class="pf-tasks">
        ${m.kunde ? `<span class="badge ok">Kunde: ${esc(m.kunde.kunde)}</span><span class="small muted">über ${esc(m.kunde.kontakt)}</span>` : ''}
        ${m.verweise.map(v => `<span class="badge plain">verknüpft: ${v.auftrag_id ? `<a href="#/auftrag/${v.auftrag_id}">${datum(v.datum)} ${esc(v.begegnung || 'Auftrag')}</a>` : esc(v.kunde || '')}</span>`).join('')}
        ${m.inbox ? (m.inbox.status === 'neu' ? '<span class="badge bad">Neu, noch nicht erledigt</span>' : `<span class="badge ok">Erledigt</span><span class="small muted">${esc(m.inbox.aktion || '')}</span>`) : ''}
      </div>
      <div class="btn-row pf-aus"><span class="muted small">Daraus machen:</span><button class="btn sm" id="pmAuftrag">Auftrag</button><button class="btn sm" id="pmTermin">Termin</button>
        <button class="btn sm" id="pmAufgabe">Aufgabe</button><button class="btn sm" id="pmVerknuepfen">Mit Kunde oder Auftrag verknüpfen</button></div>
      <h2 class="pf-betreff">${esc(m.subject)}</h2>
      <div class="small"><b>Von:</b> ${esc(m.from)}</div>
      <div class="small"><b>An:</b> ${esc(m.to)}${m.cc ? ` <b>Cc:</b> ${esc(m.cc)}` : ''}</div>
      <div class="small muted">${esc(isNaN(new Date(m.date)) ? m.date : new Date(m.date).toLocaleString('de-DE'))}${m.answered ? ' · beantwortet' : ''}</div>
      ${m.attachments.length ? `<div class="pf-att">${m.attachments.map(a => `<a class="btn sm" href="/api/postfach/attachment?konto=${ctx.kid}&folder=${pfEnc(folder)}&uid=${m.uid}&i=${a.i}">${esc(a.name)} <span class="muted">${groesse(a.size)}</span></a>`).join('')}</div>` : ''}
      <pre class="pf-text">${esc(m.text || '(kein Text)')}</pre></div>`;
  refreshMailBadge();
  const zitat = () => ({ head: `Am ${isNaN(new Date(m.date)) ? m.date : new Date(m.date).toLocaleString('de-DE')} schrieb ${m.from}:`, text: m.text || '' });
  const re = s => /^(re|aw):/i.test(s) ? s : 'Re: ' + s;
  const ich = ctx.konten.map(k => k.adresse.toLowerCase());
  const basis = { reply: { folder, uid: m.uid }, name: pfName(m.reply_to || m.from) };
  $('#pmAntw').addEventListener('click', () => pfCompose(ctx, { ...basis, to: pfAddr(m.reply_to || m.from), subject: re(m.subject), quote: zitat() }));
  $('#pmAlle').addEventListener('click', () => {
    const andere = [m.to, m.cc].join(',').split(',').map(pfAddr).filter(a => a && a.includes('@') && !ich.includes(a.toLowerCase()));
    pfCompose(ctx, { ...basis, to: pfAddr(m.reply_to || m.from), cc: [...new Set(andere)].join(', '), subject: re(m.subject), quote: zitat() });
  });
  $('#pmWeiter').addEventListener('click', () => pfCompose(ctx, { subject: /^(fwd|wg):/i.test(m.subject) ? m.subject : 'WG: ' + m.subject, source: { folder, uid: m.uid },
    quote: { head: `---------- Weitergeleitete Nachricht ----------\nVon: ${m.from}\nDatum: ${m.date}\nBetreff: ${m.subject}\nAn: ${m.to}`, text: m.text || '', forward: true },
    note: m.attachments.length ? 'Anhänge werden nicht mit weitergeleitet. Bei Bedarf herunterladen und selbst anhängen.' : '' }));
  $('#pmErledigt')?.addEventListener('click', async () => {
    const ziel = await pfZiel(ctx, 'Erledigt: wohin damit?', folder, false);
    if (ziel === null) return;
    try { const r = await api('postfach/handled', 'POST', { konto: ctx.kid, folder, uid: m.uid, dest: ziel }); toast(r.note || 'Erledigt und verschoben'); badgeSync(); location.hash = zurueck; }
    catch (e) { toast(e.message); }
  });
  $('#pmMove').addEventListener('click', async () => {
    const ziel = await pfZiel(ctx, 'Verschieben nach', folder, true);
    if (!ziel) return;
    try { await api('postfach/move', 'POST', { konto: ctx.kid, folder, uid: m.uid, target: ziel }); toast('Verschoben'); badgeSync(); location.hash = zurueck; }
    catch (e) { toast(e.message); }
  });
  $('#pmEntwurf')?.addEventListener('click', () => pfCompose(ctx, { to: m.to, cc: m.cc, subject: m.subject === '(ohne Betreff)' ? '' : m.subject, body: m.text || '',
    draft: { folder, uid: m.uid } }));
  $('#pmUngelesen').addEventListener('click', async () => { await api('postfach/flag', 'POST', { konto: ctx.kid, folder, uid: m.uid, flag: 'seen', value: false }); toast('Als ungelesen markiert'); location.hash = zurueck; });
  $('#pmLoeschen').addEventListener('click', async () => {
    if (!confirm('Diese Mail löschen? Sie kommt in den Papierkorb, im Papierkorb selbst wird sie endgültig gelöscht.')) return;
    try { const r = await api('postfach/delete', 'POST', { konto: ctx.kid, folder, uid: m.uid }); toast(r.action === 'endgültig gelöscht' ? 'Endgültig gelöscht' : 'In den Papierkorb verschoben'); location.hash = zurueck; }
    catch (e) { toast(e.message); }
  });
  // Aus der Mail etwas anlegen: der Verweis merkt sich nur Konto, Ordner und Message-ID, die Mail bleibt im Postfach
  const verweis = (extra = {}) => api('postfach/verweis', 'POST', { konto: ctx.kid, folder, message_id: m.message_id, betreff: m.subject, absender: m.from, ...extra });
  const notiz = `Aus Mail von ${m.from}, ${m.subject}`;
  $('#pmAuftrag').addEventListener('click', async () => {
    const [kunden, pakete, auftraege] = await Promise.all([api('kunden'), api('pakete'), api('auftraege')]);
    auftragDialog({ kunde_id: m.kunde?.kunde_id, begegnung: m.subject.replace(/^(re|aw|wg|fwd):\s*/i, ''), notizen: notiz }, { kunden, pakete, auftraege },
      { danach: async (was, r) => { if (m.message_id) await verweis({ auftrag_id: r.id, kunde_id: r.kunde_id }).catch(() => {}); location.hash = '#/auftrag/' + r.id; } });
  });
  $('#pmTermin').addEventListener('click', async () => terminDialog({ titel: m.subject.replace(/^(re|aw|wg|fwd):\s*/i, ''), beginn: isoTag(new Date()), kunde_id: m.kunde?.kunde_id, notizen: notiz },
    await api('kunden'), () => toast('Termin angelegt')));
  $('#pmAufgabe').addEventListener('click', async () => {
    try {
      const v = m.message_id ? await verweis({ kunde_id: m.kunde?.kunde_id }) : null;
      const [kunden, auftraege] = await Promise.all([api('kunden'), api('auftraege')]);
      aufgabeDialog({ titel: 'Mail beantworten: ' + m.subject, faellig: isoTag(new Date()), kunde_id: m.kunde?.kunde_id, mail_verweis_id: v?.id }, kunden, auftraege);
    } catch (e) { toast(e.message); }
  });
  $('#pmVerknuepfen').addEventListener('click', async () => {
    if (!m.message_id) return toast('Diese Mail hat keine Message-ID und lässt sich nicht verknüpfen.');
    const [kunden, auftraege] = await Promise.all([api('kunden'), api('auftraege')]);
    const felder = [
      { key: 'kunde_id', label: 'Kunde', type: 'select', options: [['', 'ohne']].concat(kunden.filter(k => !k.archiviert).map(k => [k.id, k.name])) },
      { key: 'auftrag_id', label: 'Auftrag', type: 'select', options: [['', 'ohne']].concat(auftraege.filter(a => !a.archiviert).slice(-200).map(a => [a.id, `${datum(a.datum)} ${a.begegnung || ''}`])) },
    ];
    editRecord('postfach/verweis', 'Mail verknüpfen', felder, { kunde_id: m.kunde?.kunde_id },
      { fix: { konto: ctx.kid, folder, message_id: m.message_id, betreff: m.subject, absender: m.from }, danach: () => pfShow(main, ctx, folder, uid) });
  });
}

async function pfCompose(ctx, d) {
  const dlg = $('#modal');
  const [vorlagen, verteiler] = await Promise.all([api('vorlagen').catch(() => []), api('mail_verteiler').catch(() => [])]);
  const q = d.quote || null;
  dlg.innerHTML = `<form class="modal-box" id="pcForm"><h2>${d.reply ? 'Antworten' : d.source ? 'Weiterleiten' : d.draft ? 'Entwurf' : 'Neue Mail'}</h2>
    ${ctx.konten.length > 1 ? `<div class="field"><label for="pc_von">Absender</label><select class="input" id="pc_von">${ctx.konten.map(k => `<option value="${k.id}"${k.id === ctx.kid ? ' selected' : ''}>${esc(k.adresse)}</option>`).join('')}</select></div>`
      : `<p class="muted small">Absender: <b>${esc(ctx.info.adresse)}</b></p>`}
    <div class="field"><label for="pc_to">An</label><input class="input" id="pc_to" value="${esc(d.to || '')}" placeholder="name@beispiel.de, mehrere mit Komma" required></div>
    ${verteiler.length ? `<div class="field"><label for="pc_vt">Verteiler einfügen</label><select class="input" id="pc_vt"><option value="">keiner</option>
      ${verteiler.map(v => `<option value="${v.id}">${esc(v.name)}</option>`).join('')}</select></div>` : ''}
    <div class="field"><label class="check"><input type="checkbox" id="pc_einzeln"> An jeden einzeln senden (jede Person sieht nur sich, bis 200 Empfänger)</label></div>
    <div class="field"><label for="pc_cc">Cc (optional)</label><input class="input" id="pc_cc" value="${esc(d.cc || '')}"></div>
    <div class="field"><label for="pc_subj">Betreff</label><input class="input" id="pc_subj" value="${esc(d.subject || '')}" maxlength="250" required></div>
    ${vorlagen.length ? `<div class="field"><label for="pc_vorlage">Textvorlage einfügen</label><select class="input" id="pc_vorlage"><option value="">keine</option>
      ${vorlagen.map(v => `<option value="${v.id}">${esc(v.name)}</option>`).join('')}</select></div>` : ''}
    <div class="field"><label for="pc_body">Text</label><textarea class="input" id="pc_body" rows="10">${esc(d.body || '')}</textarea>
      ${d.note ? `<small class="muted">${esc(d.note)}</small>` : ''}</div>
    ${ctx.info.signatur ? `<div class="field"><label class="check"><input type="checkbox" id="pc_sig" checked> Signatur anhängen</label><pre class="pf-sig" id="pc_sigtext">${esc(ctx.info.signatur)}</pre></div>` : ''}
    ${q ? `<details><summary class="small">${q.forward ? 'Weitergeleitete Nachricht' : 'Ursprüngliche Nachricht'} (wird angehängt)</summary><pre class="pf-text pf-zitat">${esc(q.head + '\n' + q.text)}</pre></details>` : ''}
    <p class="muted small">Die Mail landet zusätzlich im Ordner Gesendet des Kontos, über das sie verschickt wird.</p>
    <div class="modal-foot" id="pcFoot"><button type="button" class="btn" id="pcDraft">Als Entwurf speichern</button><span class="btn-row"><button type="button" class="btn" id="pcZu">Abbrechen</button>
      <button class="btn primary" id="pcSend">Senden</button></span></div></form>`;
  dlg.showModal();
  $('#pc_body').focus();
  const felder = ['pc_to', 'pc_cc', 'pc_subj', 'pc_body'];
  const stand = () => felder.map(id => $('#' + id).value).join('\u0000');
  const anfang = stand();
  let fertig = false;
  const entwurf = async () => {
    try {
      await api('postfach/draft', 'POST', { konto: ctx.kid, to: $('#pc_to').value, cc: $('#pc_cc').value, subject: $('#pc_subj').value, body: $('#pc_body').value,
        replace: d.draft || null });
      fertig = true; dlg.close(); toast('Als Entwurf gespeichert');
      if (d.draft) router();
    } catch (e) { toast(e.message); }
  };
  // Schließen einer geänderten Mail fragt nach (Hub 5.11): als Entwurf speichern, verwerfen oder weiter schreiben
  const schliessen = () => {
    if (fertig || stand() === anfang) { fertig = true; return dlg.close(); }
    $('#pcFoot').innerHTML = `<span class="small">Die Mail ist geändert.</span><span class="btn-row"><button type="button" class="btn" id="pcWeg">Verwerfen</button>
      <button type="button" class="btn" id="pcWeiter">Weiter schreiben</button><button type="button" class="btn primary" id="pcDraft2">Als Entwurf speichern</button></span>`;
    $('#pcWeg').addEventListener('click', () => { fertig = true; dlg.close(); });
    $('#pcWeiter').addEventListener('click', () => { $('#pcFoot').innerHTML = fuss; binden(); });
    $('#pcDraft2').addEventListener('click', entwurf);
  };
  const fuss = $('#pcFoot').innerHTML;
  const binden = () => { $('#pcZu').addEventListener('click', schliessen); $('#pcDraft').addEventListener('click', entwurf); };
  binden();
  dlg.addEventListener('cancel', (ev) => { if (!fertig && stand() !== anfang) { ev.preventDefault(); schliessen(); } });   // Esc
  dlg.addEventListener('close', () => { fertig = true; }, { once: true });   // der Dialog wird wiederverwendet: danach greift die Esc-Abfrage nicht mehr
  $('#pc_sig')?.addEventListener('change', (e) => $('#pc_sigtext').classList.toggle('hidden', !e.target.checked));
  $('#pc_vt')?.addEventListener('change', (e) => {
    const v = byId(verteiler, e.target.value);
    if (!v) return;
    const da = $('#pc_to').value.split(',').map(x => x.trim()).filter(Boolean);
    $('#pc_to').value = [...new Set([...da, ...v.adressen.split('\n').filter(Boolean)])].join(', ');
    if (v.adressen.split('\n').filter(Boolean).length > 1) $('#pc_einzeln').checked = true;
    e.target.value = '';
  });
  $('#pc_vorlage')?.addEventListener('change', (e) => {
    const v = byId(vorlagen, e.target.value);
    if (!v) return;
    const t = v.text.replace(/\{name\}/g, d.name || '');
    const b = $('#pc_body');
    b.value = b.value ? b.value.replace(/\s*$/, '') + '\n\n' + t : t;
  });
  $('#pcForm').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const btn = $('#pcSend'); btn.disabled = true; btn.textContent = 'Wird gesendet ...';
    try {
      const r = await api('postfach/send', 'POST', { konto: ctx.kid, von: $('#pc_von') ? Number($('#pc_von').value) : ctx.kid, to: $('#pc_to').value, cc: $('#pc_cc').value,
        subject: $('#pc_subj').value, body: $('#pc_body').value, quote: q, signature: $('#pc_sig') ? $('#pc_sig').checked : false, reply: d.reply || null, source: d.source || null,
        separate: $('#pc_einzeln').checked, draft: d.draft || null });
      fertig = true; dlg.close(); toast(r.note || 'Mail gesendet'); badgeSync();
      if (d.reply || d.source || d.draft) router();
    } catch (e) { toast(e.message); btn.disabled = false; btn.textContent = 'Senden'; }
  });
}

/* ---------- Einstellungen: Mailkonten ---------- */
async function mailkontenKarte(box) {
  const konten = await api('mailkonten');
  const felder = [
    { key: 'name', label: 'Name (zum Beispiel Studio oder Privat)' },
    { key: 'adresse', label: 'E-Mail-Adresse', type: 'email', required: true },
    { key: 'absender_name', label: 'Name im Absender (optional)' },
    { key: 'smtp_host', label: 'SMTP-Server (zum Beispiel smtp.gmail.com)', required: true },
    { key: 'smtp_port', label: 'SMTP-Port (465 oder 587)', type: 'number', def: 465 },
    { key: 'imap_host', label: 'IMAP-Server (leer: aus dem SMTP-Server, smtp. wird imap.)' },
    { key: 'imap_port', label: 'IMAP-Port', type: 'number', def: 993 },
    { key: 'benutzer', label: 'Benutzername (leer: die Adresse)' },
    { key: 'design_signatur', label: 'Signatur im Design (Logo, Symbole, aus Einstellungen: Deine Angaben)', type: 'check', def: 1, full: true },
    { key: 'signatur', label: 'Eigene Text-Signatur (nur ohne Design)', type: 'textarea', full: true },
    { key: 'aktiv', label: 'Aktiv (im Postfach zeigen und abrufen)', type: 'check', def: 1 },
    { key: 'sort', label: 'Reihenfolge', type: 'number' },
  ];
  box.innerHTML = `<h2>Mailkonten</h2>
    <p class="muted small">Postfächer für die Seite Mail. Das Passwort wird geschützt gespeichert und nie wieder angezeigt.
      Gmail: ein App-Passwort verwenden (Google-Konto, Sicherheit, Bestätigung in zwei Schritten, App-Passwörter).</p>
    ${konten.length ? `<ul class="kontakte">${konten.map(k => `<li><button type="button" class="linkbtn" data-mk="${k.id}"><b>${esc(k.adresse)}</b></button>
      ${k.aktiv ? '' : '<span class="badge plain">aus</span>'} ${k.passwort_gesetzt ? '' : '<span class="badge bad">Passwort fehlt</span>'}
      <br><span class="muted small">${esc(k.smtp_host)}${k.smtp_port ? ':' + esc(k.smtp_port) : ''}</span>
      <div class="btn-row"><button type="button" class="btn sm" data-mkpw="${k.id}">Passwort setzen</button><button type="button" class="btn sm" data-mkcheck="${k.id}">Verbindung prüfen</button></div></li>`).join('')}</ul>`
      : '<p class="muted">Noch kein Mailkonto.</p>'}
    <button type="button" class="btn sm" id="mkNeu">Mailkonto hinzufügen</button>`;
  $('#mkNeu', box).addEventListener('click', () => editRecord('mailkonten', 'Mailkonto hinzufügen', felder, {}));
  box.addEventListener('click', async (ev) => {
    const b = ev.target.closest('button')?.dataset || {};
    if (b.mk) editRecord('mailkonten', 'Mailkonto bearbeiten', felder, byId(konten, b.mk));
    if (b.mkpw) {
      const dlg = $('#modal');
      dlg.innerHTML = `<form class="modal-box" id="mkPwForm"><h2>Passwort für ${esc(byId(konten, b.mkpw).adresse)}</h2>
        <input type="text" autocomplete="username" value="${esc(byId(konten, b.mkpw).adresse)}" hidden>
        <div class="field"><label for="mk_pw">Passwort (bei Gmail das App-Passwort)</label><input class="input" type="password" id="mk_pw" autocomplete="new-password" required></div>
        <div class="modal-foot"><span></span><span class="btn-row"><button type="button" class="btn" id="mkPwZu">Abbrechen</button><button class="btn primary">Speichern</button></span></div></form>`;
      dlg.showModal();
      $('#mkPwZu').addEventListener('click', () => dlg.close());
      $('#mkPwForm').addEventListener('submit', async (e) => {
        e.preventDefault();
        try { await api(`mailkonten/${b.mkpw}/passwort`, 'PUT', { passwort: $('#mk_pw').value }); dlg.close(); toast('Passwort gespeichert'); router(); }
        catch (err) { toast(err.message); }
      });
    }
    if (b.mkcheck) {
      ev.target.disabled = true; ev.target.textContent = 'Prüfe ...';
      try {
        const r = await api(`mailkonten/${b.mkcheck}/pruefen`, 'POST', {});
        alert(`Versand (SMTP): ${r.smtp === 'ok' ? 'in Ordnung' : r.smtp}\nEmpfang (IMAP): ${r.imap === 'ok' ? 'in Ordnung' : r.imap}`);
      } catch (e) { toast(e.message); }
      ev.target.disabled = false; ev.target.textContent = 'Verbindung prüfen';
    }
  });
}

/* ---------- Ausgaben und Steuer-Vorbereitung (keine amtliche Buchhaltung) ---------- */
const ZAHLARTEN_AUSGABE = ['Überweisung', 'Karte', 'Lastschrift', 'PayPal', 'Bar'];
function ausgabeDialog(x, kategorien, auftraege) {
  const felder = [
    { key: 'datum', label: 'Datum des Belegs', type: 'date' },
    { key: 'betrag_cent', label: 'Betrag brutto in Euro', type: 'euro' },
    { key: 'lieferant', label: 'Lieferant oder Händler' },
    { key: 'kategorie_id', label: 'Kategorie', type: 'select', options: [['', 'ohne']].concat(kategorien.filter(k => k.aktiv || k.id === x.kategorie_id).map(k => [k.id, k.name])) },
    { key: 'steuersatz', label: 'Steuersatz', type: 'select', options: [['', 'nicht angegeben'], ['19', '19 %'], ['7', '7 %'], ['0', '0 %']] },
    { key: 'steuer_cent', label: 'Steuerbetrag in Euro', type: 'euro' },
    { key: 'zahlart', label: 'Zahlart', type: 'select', options: [['', 'nicht angegeben']].concat(ZAHLARTEN_AUSGABE.map(z => [z, z])) },
    { key: 'auftrag_id', label: 'Zu Auftrag (optional)', type: 'select', options: [['', 'ohne']].concat(auftraege.filter(a => !a.archiviert || a.id === x.auftrag_id).slice(-200)
      .map(a => [a.id, `${datum(a.datum)} ${a.begegnung || ''}`])) },
    { key: 'anlagegut', label: 'Anlagegut (zum Beispiel Kamera, Objektiv): Abschreibung legt die Steuerberatung fest', type: 'check', full: true },
    { key: 'datei', label: 'Beleg (PDF oder Foto)', type: 'file', accept: 'application/pdf,image/jpeg,image/png', full: true },
    { key: 'notiz', label: 'Notiz', type: 'textarea', full: true },
  ];
  editRecord('ausgaben', x.id ? 'Ausgabe bearbeiten' : 'Ausgabe erfassen', felder, { ...x, datei: x.datei_name }, {
    extra: '<p class="muted small">Datum oder Betrag können fehlen, der Beleg erscheint dann als unvollständig. Den Steuerbetrag rechnet das Tool als Vorschlag aus Betrag und Satz.</p>',
    bind: (form) => {   // Steuerbetrag vorschlagen, solange er leer ist: brutto * Satz / (100 + Satz)
      const el = form.elements;
      const vorschlag = () => {
        if (el.steuer_cent.value || !el.steuersatz.value) return;
        try { const b = centVon(el.betrag_cent.value), satz = Number(el.steuersatz.value); if (b !== '') el.steuer_cent.value = euroEingabe(Math.round(b * satz / (100 + satz))); } catch { /* Betrag noch unvollständig */ }
      };
      el.steuersatz.addEventListener('change', vorschlag);
      el.betrag_cent.addEventListener('change', vorschlag);
    },
  });
}

App.pages.ausgaben = async (view) => {
  const jahr = Filter.eJahr || new Date().getFullYear();
  const [e, ausgaben, kategorien, auftraege] = await Promise.all([api('euer?jahr=' + jahr), api('ausgaben'), api('ausgaben_kategorien'), api('auftraege')]);
  const kname = id => byId(kategorien, id)?.name || '';
  const unvollst = ausgaben.filter(x => !x.datum || x.betrag_cent === null);
  const imJahr = ausgaben.filter(x => (x.datum || '').startsWith(String(jahr)));
  const jahre = [...new Set([new Date().getFullYear(), jahr, ...ausgaben.map(x => Number((x.datum || '').slice(0, 4))).filter(Boolean)])].sort((a, b) => b - a);
  const zeile = x => `<tr><td class="nowrap">${x.datum ? datum(x.datum) : '<span class="badge warn">ohne Datum</span>'}</td>
    <td><button type="button" class="linkbtn" data-ausgabe="${x.id}"><b>${esc(x.lieferant || 'ohne Lieferant')}</b></button>
      <br><span class="muted small">${esc(kname(x.kategorie_id))}${x.anlagegut ? ' · Anlagegut' : ''}${x.notiz ? ' · ' + esc(x.notiz.slice(0, 60)) : ''}</span></td>
    <td class="num">${x.betrag_cent === null ? '<span class="badge warn">ohne Betrag</span>' : euro(x.betrag_cent)}</td>
    <td class="num">${x.datei ? `<a class="btn sm" href="/api/datei/ausgaben/${x.id}" target="_blank" rel="noopener">Beleg</a>` : '<span class="muted small">kein Beleg</span>'}</td></tr>`;
  const von = `${jahr}-01-01`, bis = `${jahr}-12-31`;
  view.innerHTML = head('Ausgaben und Steuer', 'Vorbereitung für Finom und die Steuerberatung, keine amtliche Buchhaltung und keine Abgabe ans Finanzamt')
    + `<div class="toolbar"><button class="btn primary" id="eNeu">Ausgabe erfassen</button>
      <select class="input sm" id="eJahr" aria-label="Jahr">${jahre.map(j => `<option${j === jahr ? ' selected' : ''}>${j}</option>`).join('')}</select></div>
    <div class="grid">
      ${unvollst.length ? `<div class="card" id="eUnv"><h2>Unvollständig (${unvollst.length})</h2><table class="tbl"><tbody>${unvollst.map(zeile).join('')}</tbody></table></div>` : ''}
      <div class="card"><h2>Übersicht ${jahr} im Aufbau einer EÜR</h2>
        <div class="tbl-wrap"><table class="tbl" id="eEuer"><thead><tr><th>Monat</th><th class="num">Einnahmen</th><th class="num">Ausgaben</th><th class="num">Ergebnis</th><th>Monat abschließen</th></tr></thead><tbody>
        ${MONATSNAMEN.map((mn, i) => { const m = `${jahr}-${String(i + 1).padStart(2, '0')}`; const zu = e.gesperrt.includes(m); return `<tr>
          <td>${mn}</td><td class="num">${euro(e.einnahmen[i])}</td><td class="num">${euro(e.ausgaben[i])}</td><td class="num ${e.ergebnis[i] < 0 ? 'rot' : ''}">${euro(e.ergebnis[i])}</td>
          <td>${zu ? `<span class="badge ok">gesperrt</span> <button type="button" class="btn sm" data-entsperren="${m}">Entsperren</button>` : `<button type="button" class="btn sm" data-sperren="${m}">Sperren</button>`}</td></tr>`; }).join('')}
        <tr class="summe"><td><b>Jahr</b></td><td class="num"><b>${euro(e.summe.einnahmen)}</b></td><td class="num"><b>${euro(e.summe.ausgaben)}</b></td>
          <td class="num"><b>${euro(e.summe.ergebnis)}</b></td><td></td></tr></tbody></table></div>
        <p class="muted small">Einnahmen: bezahlte Zahlungen nach Zahldatum. Ausgaben nach Belegdatum, ohne Anlagegüter.
          Anlagegüter ${jahr}: <b>${euro(e.summe.anlagegueter)}</b>, die Abschreibung legt die Steuerberatung fest. Gesperrte Monate lassen sich nur mit Grund ändern, er steht im Protokoll.</p>
        ${e.kategorien.length ? `<h2 class="zwischen">Ausgaben je Kategorie</h2><table class="tbl"><tbody>${e.kategorien.map(([k, , sum]) => `<tr><td>${esc(k)}</td><td class="num">${euro(sum)}</td></tr>`).join('')}</tbody></table>` : ''}</div>
      <div class="card" id="eListe"><h2>Ausgaben ${jahr} (${imJahr.length})</h2>${imJahr.length ? `<table class="tbl"><tbody>${imJahr.map(zeile).join('')}</tbody></table>` : '<p class="muted">Noch keine Ausgaben in diesem Jahr.</p>'}</div>
      <div class="card"><h2>Export</h2>
        <div class="toolbar"><label class="check">von <input class="input sm" type="date" id="exVon" value="${von}"></label><label class="check">bis <input class="input sm" type="date" id="exBis" value="${bis}"></label></div>
        <div class="btn-row"><a class="btn sm" data-export="einnahmen.csv">Einnahmen (CSV)</a><a class="btn sm" data-export="ausgaben.csv">Ausgaben (CSV)</a><a class="btn sm" data-export="belege.zip">Belege (ZIP)</a><a class="btn sm" data-export="fahrten.csv">Fahrten (CSV)</a></div>
        <p class="muted small">CSV mit Semikolon für Excel, Beträge mit Komma. Belege im ZIP heißen Datum_Lieferant_Betrag. Fahrten kommen aus dem Fahrtenbuch. DATEV nur, wenn die Steuerberatung es verlangt.</p></div>
      <div class="card" id="eKat"><h2>Kategorien</h2><ul class="kontakte">${kategorien.map(k => `<li><button type="button" class="linkbtn" data-kat="${k.id}">${esc(k.name)}</button>${k.aktiv ? '' : ' <span class="badge plain">aus</span>'}</li>`).join('')}</ul>
        <button type="button" class="btn sm" id="katNeu">Kategorie hinzufügen</button><p class="muted small">Welche Kategorien gelten, mit der Steuerberatung abstimmen.</p></div>
    </div>`;
  const katFelder = [{ key: 'name', label: 'Name', required: true }, { key: 'sort', label: 'Reihenfolge', type: 'number' }, { key: 'aktiv', label: 'Aktiv', type: 'check', def: 1 }];
  const exportLinks = () => $$('[data-export]', view).forEach(l => { l.href = `/api/export/${l.dataset.export}?von=${$('#exVon').value}&bis=${$('#exBis').value}`; });
  exportLinks();
  $('#exVon').addEventListener('change', exportLinks);
  $('#exBis').addEventListener('change', exportLinks);
  $('#eNeu').addEventListener('click', () => ausgabeDialog({ datum: isoTag(new Date()) }, kategorien, auftraege));
  $('#eJahr').addEventListener('change', (ev) => { Filter.eJahr = Number(ev.target.value); router(); });
  $('#katNeu').addEventListener('click', () => editRecord('ausgaben_kategorien', 'Kategorie hinzufügen', katFelder));
  $('.grid', view).addEventListener('click', async (ev) => {
    const b = ev.target.closest('button')?.dataset || {};
    if (b.ausgabe) ausgabeDialog(byId(ausgaben, b.ausgabe), kategorien, auftraege);
    if (b.kat) editRecord('ausgaben_kategorien', 'Kategorie bearbeiten', katFelder, byId(kategorien, b.kat));
    if (b.sperren && confirm(`Monat ${b.sperren.slice(5)}.${b.sperren.slice(0, 4)} abschließen? Danach sind Änderungen nur mit Grund möglich.`)) {
      try { await api('sperren', 'POST', { monat: b.sperren }); toast('Monat gesperrt'); router(); } catch (e) { toast(e.message); }
    }
    if (b.entsperren) {
      const grund = prompt('Grund für das Entsperren (steht im Protokoll):');
      if (grund) { try { await api(`sperren/${b.entsperren}?grund=${encodeURIComponent(grund)}`, 'DELETE'); toast('Entsperrt'); router(); } catch (e) { toast(e.message); } }
    }
  });
};

/* ---------- Fahrtenbuch: Tacho maßgeblich, GPS und Import als Vorschlag und Kontrolle ---------- */
const FAHRT_ARTEN = ['betrieblich', 'privat', 'Wohnung und Arbeitsstätte', 'storniert'];
const ART_BADGE = { betrieblich: 'ok', privat: 'plain', 'Wohnung und Arbeitsstätte': 'warn', storniert: 'bad' };
const kmText = f => f.km_start != null && f.km_ende != null ? (f.km_ende - f.km_start).toLocaleString('de-DE') + ' km' : '<span class="badge warn">km fehlen</span>';

function fahrtDialog(f, d, opts = {}) {
  const felder = [
    { key: 'fahrzeug_id', label: 'Fahrzeug', type: 'select', required: true, options: d.fahrzeuge.filter(x => x.aktiv || x.id === f.fahrzeug_id).map(x => [x.id, `${x.name} ${x.kennzeichen || ''}`]) },
    { key: 'datum', label: 'Datum', type: 'date', required: true },
    { key: 'beginn', label: 'Uhrzeit Beginn', type: 'time' },
    { key: 'ende', label: 'Uhrzeit Ende', type: 'time' },
    { key: 'km_start', label: 'Kilometerstand Beginn (Tacho)', type: 'number' },
    { key: 'km_ende', label: 'Kilometerstand Ende (Tacho)', type: 'number' },
    { key: 'start_ort', label: 'Start (Adresse)' },
    { key: 'ziel_ort', label: 'Ziel (Adresse)' },
    { key: 'zweck', label: 'Zweck', full: true },
    { key: 'partner', label: 'Geschäftspartner' },
    { key: 'art', label: 'Art', type: 'select', options: FAHRT_ARTEN.filter(x => x !== 'storniert' || f.id).map(x => [x, x]), def: 'betrieblich' },
    { key: 'umweg_grund', label: 'Begründung bei Umweg', full: true },
    { key: 'kunde_id', label: 'Kunde', type: 'select', options: [['', 'ohne']].concat(d.kunden.filter(k => !k.archiviert || k.id === f.kunde_id).map(k => [k.id, k.name])) },
    { key: 'auftrag_id', label: 'Auftrag', type: 'select', options: [['', 'ohne']].concat(d.auftraege.filter(x => !x.archiviert || x.id === f.auftrag_id).slice(-200).map(x => [x.id, `${datum(x.datum)} ${x.begegnung || ''}`])) },
    { key: 'notiz', label: 'Notiz', type: 'textarea', full: true },
    ...(f.id ? [{ key: 'grund', label: 'Grund der Änderung (steht im Änderungsverlauf)', full: true }] : []),
  ];
  editRecord('fahrten', opts.titel || (f.id ? 'Fahrt bearbeiten' : 'Fahrt erfassen'), felder, f, {
    ohneLoeschen: !(f.quelle === 'GPS' && f.km_ende == null),
    extra: (opts.hinweis ? `<p class="warnline small">${esc(opts.hinweis)}</p>` : '')
      + (f.id ? `<p class="muted small">Erfasst am ${datum(f.erfasst_am)}, ${esc((f.erfasst_am || '').slice(11, 16))} Uhr. Quelle: ${esc(f.quelle)}.
        Fahrten werden nicht gelöscht: Art "storniert" mit Grund wählen. Jede Änderung bleibt im Verlauf sichtbar.</p>` : ''),
    danach: opts.danach,
  });
}

/* Karte: OpenStreetMap-Kacheln, die Strecke als Linie darüber (eigene kleine Umsetzung, keine Bibliothek).
   Die Kartenbilder kommen von tile.openstreetmap.org: deren Server sehen IP und angezeigte Gegend. */
async function karteDialog(fid) {
  const g = await api(`fahrtenbuch/fahrt/${fid}/punkte`);
  const dlg = $('#modal');
  dlg.innerHTML = `<div class="modal-box"><h2>GPS-Strecke</h2><div id="karte" class="karte"></div>
    <p class="muted small">${(g.strecke_m / 1000).toLocaleString('de-DE', { maximumFractionDigits: 1 })} km aus ${g.punkte.length} Punkten.
      ${g.luecken.length ? `<b>${g.luecken.length} Lücke${g.luecken.length === 1 ? '' : 'n'}</b> in der Aufzeichnung (gestrichelt), zum Beispiel Bildschirm aus oder andere App vorne: ` +
        g.luecken.map(l => `${l.von.slice(11, 16)} bis ${l.bis.slice(11, 16)} Uhr`).join(', ') + '.' : 'Ohne Lücken.'}
      Maßgeblich bleibt der Tacho.</p>
    <div class="modal-foot"><span></span><button type="button" class="btn" id="kZu">Schließen</button></div></div>`;
  $('#kZu').addEventListener('click', () => dlg.close());
  dlg.showModal();
  const box = $('#karte');
  if (g.punkte.length < 2) { box.innerHTML = '<p class="muted">Zu wenige Punkte für eine Karte.</p>'; return; }
  const W = box.clientWidth || 600, H = box.clientHeight || 360;
  const welt = (lat, lon, z) => { const n = 256 * 2 ** z, r = lat * Math.PI / 180;
    return [(lon + 180) / 360 * n, (1 - Math.log(Math.tan(r) + 1 / Math.cos(r)) / Math.PI) / 2 * n]; };
  const lats = g.punkte.map(p => p[0]), lons = g.punkte.map(p => p[1]);
  let z = 17;
  for (; z > 3; z--) {
    const [x1, y1] = welt(Math.max(...lats), Math.min(...lons), z), [x2, y2] = welt(Math.min(...lats), Math.max(...lons), z);
    if (x2 - x1 < W - 40 && y2 - y1 < H - 40) break;
  }
  const [ax, ay] = welt(Math.max(...lats), Math.min(...lons), z), [bx, by] = welt(Math.min(...lats), Math.max(...lons), z);
  const ox = (ax + bx) / 2 - W / 2, oy = (ay + by) / 2 - H / 2;
  const max = 2 ** z;
  for (let tx = Math.floor(ox / 256); tx <= Math.floor((ox + W) / 256); tx++) {
    for (let ty = Math.floor(oy / 256); ty <= Math.floor((oy + H) / 256); ty++) {
      if (ty < 0 || ty >= max) continue;
      const img = document.createElement('img');
      img.src = `https://tile.openstreetmap.org/${z}/${((tx % max) + max) % max}/${ty}.png`;
      img.alt = ''; img.referrerPolicy = 'origin'; img.className = 'kachel'; img.width = 256; img.height = 256;
      img.style.left = (tx * 256 - ox) + 'px'; img.style.top = (ty * 256 - oy) + 'px';
      box.appendChild(img);
    }
  }
  const xy = g.punkte.map(p => { const [x, y] = welt(p[0], p[1], z); return [x - ox, y - oy, p[2]]; });
  let linien = '';
  for (let i = 1; i < xy.length; i++) {
    const luecke = (new Date(xy[i][2]) - new Date(xy[i - 1][2])) / 1000 > 60;
    linien += `<line x1="${xy[i - 1][0].toFixed(1)}" y1="${xy[i - 1][1].toFixed(1)}" x2="${xy[i][0].toFixed(1)}" y2="${xy[i][1].toFixed(1)}" class="${luecke ? 'luecke' : 'spur'}"/>`;
  }
  box.insertAdjacentHTML('beforeend', `<svg class="strecke" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" aria-label="Gefahrene Strecke">${linien}
    <circle cx="${xy[0][0]}" cy="${xy[0][1]}" r="6" class="start"/><circle cx="${xy[xy.length - 1][0]}" cy="${xy[xy.length - 1][1]}" r="6" class="ziel"/></svg>
    <div class="osm-hinweis">© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap-Mitwirkende</a></div>`);
}

async function verlaufDialog(fid) {
  const v = await api(`fahrtenbuch/fahrt/${fid}/aenderungen`);
  const dlg = $('#modal');
  dlg.innerHTML = `<div class="modal-box"><h2>Änderungsverlauf</h2>${v.length ? `<table class="tbl"><thead><tr><th>Zeitpunkt</th><th>Feld</th><th>Alt</th><th>Neu</th><th>Grund</th></tr></thead><tbody>
    ${v.map(x => `<tr><td class="nowrap">${datum(x.zeitpunkt)} ${esc(x.zeitpunkt.slice(11, 16))}</td><td>${esc(x.feld)}</td><td>${esc(x.alt)}</td><td>${esc(x.neu)}</td><td>${esc(x.grund)}</td></tr>`).join('')}
    </tbody></table>` : '<p class="muted">Seit der Erfassung nicht geändert.</p>'}<div class="modal-foot"><span></span><button type="button" class="btn" id="vZu">Schließen</button></div></div>`;
  $('#vZu').addEventListener('click', () => dlg.close());
  dlg.showModal();
}

/* GPS-Aufzeichnung: nur solange die Seite vorne und der Bildschirm an ist (Grenze von Web-Apps am iPhone) */
App.gps = null;
async function gpsSenden() {
  const g = App.gps;
  if (!g || !g.puffer.length) return;
  const teil = g.puffer.splice(0);
  try { const r = await api(`fahrtenbuch/fahrt/${g.fahrt.id}/punkte`, 'POST', { punkte: teil }); g.meter = r.strecke_m; g.luecken = r.luecken; }
  catch { g.puffer.unshift(...teil); }   // ohne Netz: später noch einmal
  gpsAnzeige();
}
function gpsAnzeige() {
  const p = $('#gpsPanel');
  const g = App.gps;
  if (!p) return;
  if (!g) { p.innerHTML = ''; p.classList.add('hidden'); return; }
  const min = Math.floor((Date.now() - g.start) / 60000);
  p.classList.remove('hidden');
  p.innerHTML = `<b>GPS-Aufzeichnung läuft</b> seit ${min} Min. · ${(g.meter / 1000).toLocaleString('de-DE', { maximumFractionDigits: 1 })} km · ${g.anzahl} Punkte
    ${g.genau ? ` · Genauigkeit ${Math.round(g.genau)} m` : ''}${g.luecken ? ` · <span class="rot">${g.luecken} Lücke${g.luecken === 1 ? '' : 'n'}</span>` : ''}
    <br><span class="small">Bildschirm anlassen und das Studio-Tool vorne lassen, sonst stoppt das iPhone die Aufzeichnung.</span>
    <div class="btn-row"><button type="button" class="btn sm danger" id="gpsStopp">Stopp</button></div>`;
  $('#gpsStopp').addEventListener('click', gpsStopp);
}
async function gpsStart(fahrt) {
  const g = App.gps = { fahrt, start: Date.now(), puffer: [], anzahl: 0, meter: 0, luecken: 0, genau: 0, wake: null };
  const wach = async () => { try { g.wake = await navigator.wakeLock?.request('screen'); } catch { /* nicht unterstützt */ } };
  await wach();
  g.sichtbar = () => { if (document.visibilityState === 'visible' && App.gps) wach(); };
  document.addEventListener('visibilitychange', g.sichtbar);
  g.watch = navigator.geolocation.watchPosition(pos => {
    g.puffer.push({ t: new Date(pos.timestamp).toISOString(), lat: pos.coords.latitude, lon: pos.coords.longitude, acc: pos.coords.accuracy });
    g.anzahl++; g.genau = pos.coords.accuracy; gpsAnzeige();
  }, err => toast('GPS: ' + (err.code === 1 ? 'Standort nicht erlaubt' : 'kein Signal')), { enableHighAccuracy: true, maximumAge: 0, timeout: 30000 });
  g.timer = setInterval(gpsSenden, 15000);
  gpsAnzeige();
}
async function gpsStopp() {
  const g = App.gps;
  if (!g) return;
  navigator.geolocation.clearWatch(g.watch);
  clearInterval(g.timer);
  document.removeEventListener('visibilitychange', g.sichtbar);
  try { await g.wake?.release(); } catch { /* egal */ }
  await gpsSenden();
  App.gps = null;
  gpsAnzeige();
  const [f, fahrzeuge, kunden, auftraege] = await Promise.all([api('fahrten/' + g.fahrt.id), api('fahrzeuge'), api('kunden'), api('auftraege')]);
  const jetzt = new Date();
  const vorschlag = f.km_start != null ? f.km_start + Math.round((f.strecke_m || 0) / 1000) : null;
  fahrtDialog({ ...f, ende: `${String(jetzt.getHours()).padStart(2, '0')}:${String(jetzt.getMinutes()).padStart(2, '0')}`, km_ende: f.km_ende ?? vorschlag },
    { fahrzeuge, kunden, auftraege }, { titel: 'Fahrt abschließen', hinweis: `GPS-Strecke ${((f.strecke_m || 0) / 1000).toLocaleString('de-DE', { maximumFractionDigits: 1 })} km. Kilometerstand Ende bitte vom Tacho übernehmen, der Vorschlag ist nur gerechnet.` });
}

async function importDialog(d) {
  const dlg = $('#modal');
  dlg.innerHTML = `<form class="modal-box" id="imForm"><h2>Fahrten importieren (zum Beispiel aus Driversnote)</h2>
    <p class="muted small">CSV-Datei wählen (Excel-Dateien vorher als CSV speichern). Danach die Spalten zuordnen. Doppelte Fahrten werden erkannt und übersprungen,
      die Originaldatei wird aufbewahrt, importierte Fahrten sind als "Driversnote" markiert.</p>
    <div class="field"><label for="imDatei">Datei</label><input class="input" type="file" id="imDatei" accept=".csv,text/csv" required></div>
    <div id="imZuordnung"></div>
    <div class="modal-foot"><span></span><span class="btn-row"><button type="button" class="btn" id="imZu">Abbrechen</button><button class="btn primary" id="imLos" disabled>Importieren</button></span></div></form>`;
  dlg.showModal();
  $('#imZu').addEventListener('click', () => dlg.close());
  let dataUrl = '', name = '';
  const FELDER = [['datum', 'Datum'], ['beginn', 'Uhrzeit Beginn'], ['ende', 'Uhrzeit Ende'], ['km_start', 'Tacho Beginn'], ['km_ende', 'Tacho Ende'],
    ['strecke_km', 'Strecke (km)'], ['start_ort', 'Start'], ['ziel_ort', 'Ziel'], ['zweck', 'Zweck'], ['partner', 'Geschäftspartner'], ['art', 'Art (privat, geschäftlich)']];
  $('#imDatei').addEventListener('change', async (ev) => {
    const file = ev.target.files[0];
    if (!file) return;
    name = file.name;
    dataUrl = await new Promise(ok => { const fr = new FileReader(); fr.onload = () => ok(fr.result); fr.readAsDataURL(file); });
    try {
      const v = await api('fahrtenbuch/import', 'POST', { data: dataUrl, nur_vorschau: true });
      const raten = (k, t) => v.spalten.findIndex(sp => sp.toLowerCase().includes(t.toLowerCase().split(' ')[0]));
      $('#imZuordnung').innerHTML = `<p class="small">${v.anzahl} Zeilen gefunden. Erste Zeile: ${esc(v.zeilen[0].join(' | '))}</p>
        <div class="form-grid">
        <div class="field"><label for="imFz">Fahrzeug</label><select class="input" id="imFz">${d.fahrzeuge.map(f => `<option value="${f.id}">${esc(f.name)} ${esc(f.kennzeichen || '')}</option>`).join('')}</select></div>
        <div class="field"><label for="imFmt">Datumsformat</label><select class="input" id="imFmt">${['TT.MM.JJJJ', 'JJJJ-MM-TT', 'TT/MM/JJJJ', 'MM/TT/JJJJ'].map(x => `<option>${x}</option>`).join('')}</select></div>
        ${FELDER.map(([k, t]) => `<div class="field"><label for="im_${k}">${t}</label><select class="input" id="im_${k}" data-feld="${k}"><option value="">nicht vorhanden</option>
          ${v.spalten.map((sp, i) => `<option value="${i}"${raten(k, t) === i ? ' selected' : ''}>${esc(sp)}</option>`).join('')}</select></div>`).join('')}</div>`;
      $('#imLos').disabled = false;
    } catch (e) { toast(e.message); }
  });
  $('#imForm').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const zuordnung = {};
    $$('[data-feld]', dlg).forEach(sel => { if (sel.value !== '') zuordnung[sel.dataset.feld] = Number(sel.value); });
    try {
      const r = await api('fahrtenbuch/import', 'POST', { data: dataUrl, name, fahrzeug_id: Number($('#imFz').value), zuordnung, datumsformat: $('#imFmt').value });
      dlg.close();
      alert(`${r.angelegt} Fahrten importiert, ${r.dubletten} doppelte übersprungen.${r.fehler.length ? '\n\nNicht übernommen:\n' + r.fehler.join('\n') : ''}`);
      router();
    } catch (e) { toast(e.message); }
  });
}

App.pages.fahrten = async (view, ...rest) => {
  const [fahrzeuge, alle, kunden, auftraege, pruefung, vorschlaege] = await Promise.all([api('fahrzeuge'), api('fahrten'), api('kunden'), api('auftraege'),
    api('fahrtenbuch/pruefung'), api('fahrtenbuch/vorschlaege')]);
  const d = { fahrzeuge, kunden, auftraege };
  const fzFelder = [{ key: 'name', label: 'Name', required: true }, { key: 'kennzeichen', label: 'Kennzeichen' },
    { key: 'km_start', label: 'Kilometerstand bei Beginn des Fahrtenbuchs', type: 'number' }, { key: 'aktiv', label: 'Aktiv', type: 'check', def: 1 }];
  if (!fahrzeuge.length) {
    view.innerHTML = head('Fahrtenbuch') + `<div class="card"><p>Zuerst ein Fahrzeug anlegen.</p><button class="btn primary" id="fzNeu">Fahrzeug anlegen</button></div>`;
    $('#fzNeu').addEventListener('click', () => editRecord('fahrzeuge', 'Fahrzeug anlegen', fzFelder, {}));
    return;
  }
  const fz = byId(fahrzeuge, Filter.fFz) || fahrzeuge.find(f => f.aktiv) || fahrzeuge[0];
  const jahr = Number(rest[0] === 'druck' ? rest[1] : 0) || Filter.fJahr || new Date().getFullYear();
  const fahrten = alle.filter(f => f.fahrzeug_id === fz.id && f.datum.startsWith(String(jahr)));
  const aw = await api(`fahrtenbuch/auswertung?jahr=${jahr}&fahrzeug=${fz.id}`);
  const warn = pruefung[String(fz.id)] || [];
  const auswertung = `<table class="tbl"><tbody>${Object.entries(aw.km).map(([a, k]) => `<tr><td>${esc(a)}</td><td class="num">${k.toLocaleString('de-DE')} km</td>
    <td class="num">${String(aw.anteil[a]).replace('.', ',')} %</td></tr>`).join('')}<tr class="summe"><td><b>Gesamt</b></td><td class="num"><b>${aw.gesamt.toLocaleString('de-DE')} km</b></td><td></td></tr></tbody></table>
    ${aw.unvollstaendig ? `<p class="small rot">${aw.unvollstaendig} Fahrt${aw.unvollstaendig === 1 ? '' : 'en'} ohne vollständige Kilometerstände.</p>` : ''}`;
  const tabelle = `<table class="tbl karten fahrten"><thead><tr><th>Datum</th><th>Strecke</th><th>Zweck</th><th>Art</th><th class="num">km</th><th></th></tr></thead><tbody>
    ${fahrten.map(f => `<tr class="${f.art === 'storniert' ? 'muted' : ''}"><td class="k-datum nowrap">${datum(f.datum)}${f.beginn ? `<br><span class="muted small">${esc(f.beginn)}${f.ende ? ' bis ' + esc(f.ende) : ''}</span>` : ''}</td>
      <td class="k-titel"><button type="button" class="linkbtn" data-fahrt="${f.id}"><b>${esc(f.start_ort || '?')} nach ${esc(f.ziel_ort || '?')}</b></button>
        <br><span class="muted small">Tacho ${f.km_start ?? '?'} bis ${f.km_ende ?? '?'}</span></td>
      <td class="k-kunde">${esc(f.zweck || '')}${f.partner ? `<br><span class="muted small">${esc(f.partner)}</span>` : ''}</td>
      <td class="k-status"><span class="badge ${ART_BADGE[f.art] || 'plain'}">${esc(f.art)}</span>${f.quelle !== 'Hand' ? ` <span class="badge plain">${esc(f.quelle)}</span>` : ''}</td>
      <td class="k-betrag num">${kmText(f)}${f.strecke_m ? `<br><span class="muted small">GPS ${(f.strecke_m / 1000).toLocaleString('de-DE', { maximumFractionDigits: 1 })} km${f.luecken ? ', Lücken' : ''}</span>` : ''}</td>
      <td class="k-rest nowrap">${f.quelle === 'GPS' ? `<button type="button" class="btn sm" data-karte="${f.id}">Karte</button>` : ''}<button type="button" class="btn sm" data-verlauf="${f.id}">Verlauf</button></td></tr>`).join('')}
    </tbody></table>`;

  if (rest[0] === 'druck') {   // Druckansicht: im Browser "Drucken" und "Als PDF speichern"
    view.innerHTML = `<div class="druck-kopf"><h1>Fahrtenbuch ${jahr}</h1><p>${esc(fz.name)} ${esc(fz.kennzeichen || '')}, erstellt am ${datum(isoTag(new Date()))}</p>
      <div class="btn-row nicht-drucken"><button class="btn primary" id="drucken">Drucken oder als PDF speichern</button><a class="btn" href="#/fahrten">Zurück</a></div></div>
      <h2>Auswertung</h2>${auswertung}<h2>Fahrten</h2>${tabelle.replace(/<td class="k-rest nowrap">[\s\S]*?<\/td><\/tr>/g, '</tr>').replace('<th></th>', '')}`;
    $('#drucken').addEventListener('click', () => window.print());
    return;
  }

  const jahre = [...new Set([new Date().getFullYear(), jahr, ...alle.map(f => Number(f.datum.slice(0, 4)))])].sort((a, b) => b - a);
  const letzterKm = alle.filter(f => f.fahrzeug_id === fz.id && f.km_ende != null && f.art !== 'storniert')
    .sort((a, b) => (b.datum + (b.beginn || '')).localeCompare(a.datum + (a.beginn || '')))[0]?.km_ende ?? fz.km_start;
  view.innerHTML = head('Fahrtenbuch', 'Maßgeblich ist der Kilometerstand vom Tacho. Ob das Finanzamt das Fahrtenbuch anerkennt, entscheidet das Finanzamt.')
    + `<div id="gpsPanel" class="gps-panel hidden" role="status"></div>
    <div class="toolbar"><select class="input sm" id="fFz" aria-label="Fahrzeug">${fahrzeuge.map(f => `<option value="${f.id}"${f.id === fz.id ? ' selected' : ''}>${esc(f.name)} ${esc(f.kennzeichen || '')}</option>`).join('')}</select>
      <select class="input sm" id="fJahr" aria-label="Jahr">${jahre.map(j => `<option${j === jahr ? ' selected' : ''}>${j}</option>`).join('')}</select>
      <button class="btn primary" id="fNeu">Fahrt erfassen</button><button class="btn" id="gpsLos"${App.gps ? ' disabled' : ''}>GPS-Fahrt starten</button><button class="btn" id="fImport">Importieren</button></div>
    <div class="grid">
      ${warn.length ? `<div class="card"><h2>Kilometerfolge prüfen (${warn.length})</h2><ul class="kontakte">${warn.map(w => `<li><button type="button" class="linkbtn" data-fahrt="${w.fahrt_id}">${datum(w.datum)}</button>:
        ${w.art} bei Kilometerstand ${w.ist}, erwartet ${w.erwartet} (${Math.abs(w.ist - w.erwartet)} km). Bitte mit Tacho, Werkstatt- und Tankbelegen abgleichen.</li>`).join('')}</ul></div>` : ''}
      ${vorschlaege.length ? `<div class="card"><h2>Vorschläge aus Aufträgen</h2><ul class="kontakte">${vorschlaege.map(v => `<li><b>${datum(v.datum)}</b> ${esc(v.ort)}, ${esc(v.begegnung || '')}
        <span class="muted small">(${esc(v.kunde || '')}, ${v.km} km einfach)</span> <button type="button" class="btn sm" data-vorschlag="${v.auftrag_id}">Als Fahrt übernehmen</button></li>`).join('')}</ul></div>` : ''}
      <div class="card" id="fListe"><h2>Fahrten ${jahr} (${fahrten.length})</h2>${fahrten.length ? tabelle : '<p class="muted">Noch keine Fahrten in diesem Jahr.</p>'}</div>
      <div class="grid g2">
        <div class="card"><h2>Auswertung ${jahr}</h2>${auswertung}
          <div class="btn-row"><a class="btn sm" href="/api/export/fahrten.csv?von=${jahr}-01-01&bis=${jahr}-12-31">CSV</a><a class="btn sm" href="#/fahrten/druck/${jahr}">Drucken oder PDF</a></div></div>
        <div class="card" id="fzKarte"><h2>Fahrzeuge</h2><ul class="kontakte">${fahrzeuge.map(f => `<li><button type="button" class="linkbtn" data-fz="${f.id}"><b>${esc(f.name)}</b></button>
          <span class="muted small">${esc(f.kennzeichen || '')}${f.km_start != null ? ', Anfangsstand ' + f.km_start : ''}</span>${f.aktiv ? '' : ' <span class="badge plain">inaktiv</span>'}</li>`).join('')}</ul>
          <button type="button" class="btn sm" id="fzNeu">Fahrzeug hinzufügen</button></div>
      </div>
    </div>`;
  gpsAnzeige();
  $('#fFz').addEventListener('change', (ev) => { Filter.fFz = Number(ev.target.value); router(); });
  $('#fJahr').addEventListener('change', (ev) => { Filter.fJahr = Number(ev.target.value); router(); });
  $('#fNeu').addEventListener('click', () => fahrtDialog({ fahrzeug_id: fz.id, datum: isoTag(new Date()), km_start: letzterKm, art: 'betrieblich' }, d));
  $('#fImport').addEventListener('click', () => importDialog(d));
  $('#fzNeu').addEventListener('click', () => editRecord('fahrzeuge', 'Fahrzeug hinzufügen', fzFelder, {}));
  $('#gpsLos').addEventListener('click', async () => {
    if (!('geolocation' in navigator)) return toast('Dieses Gerät kann keinen Standort liefern.');
    const jetzt = new Date();
    const km = prompt('Kilometerstand vom Tacho zu Beginn:', letzterKm ?? '');
    if (km === null) return;
    try {
      const f = await api('fahrten', 'POST', { fahrzeug_id: fz.id, datum: isoTag(jetzt), beginn: `${String(jetzt.getHours()).padStart(2, '0')}:${String(jetzt.getMinutes()).padStart(2, '0')}`,
        km_start: km.trim() === '' ? '' : Number(km.replace(/\D/g, '')), quelle: 'GPS', art: 'betrieblich' });
      await gpsStart(f);
      $('#gpsLos').disabled = true;
    } catch (e) { toast(e.message); }
  });
  $('.grid', view).addEventListener('click', (ev) => {
    const b = ev.target.closest('button')?.dataset || {};
    if (b.fahrt) fahrtDialog(byId(alle, b.fahrt), d);
    if (b.karte) karteDialog(Number(b.karte)).catch(e => toast(e.message));
    if (b.verlauf) verlaufDialog(Number(b.verlauf)).catch(e => toast(e.message));
    if (b.fz) editRecord('fahrzeuge', 'Fahrzeug bearbeiten', fzFelder, byId(fahrzeuge, b.fz));
    if (b.vorschlag) {
      const v = vorschlaege.find(x => x.auftrag_id === Number(b.vorschlag));
      fahrtDialog({ fahrzeug_id: fz.id, datum: v.datum, km_start: letzterKm, km_ende: letzterKm != null ? letzterKm + 2 * v.km : null, start_ort: 'Emden', ziel_ort: v.ort,
        zweck: `Fotografie: ${v.begegnung || 'Auftrag'}`, partner: v.kunde, kunde_id: v.kunde_id, auftrag_id: v.auftrag_id, art: 'betrieblich' }, d,
        { titel: 'Fahrt aus Auftrag', hinweis: `Vorschlag: ${v.km} km einfach, hin und zurück ${2 * v.km} km. Kilometerstände bitte vom Tacho übernehmen.` });
    }
  });
};

/* ---------- Digitale Verträge: Vorlage wählen, für einen Kunden vorbereiten, auf dem Tablet unterschreiben ----------
   Schreibweise wie vertragsdoc.py: "# Titel", "## Überschrift", "- Punkt", "[ ]" / "[x]", "{{Feld}}", "{{Unterschrift: Rolle}}", "{{Unterschrift?: Rolle}}" */
const V_FELD = /\{\{\s*Unterschrift\??\s*:[^}]*\}\}|\{\{\s*([^{}]{1,80}?)\s*\}\}|\[( |x|X)\]/g;
const V_SIG = /^\s*\{\{\s*Unterschrift(\?)?\s*:\s*([^{}]{1,80}?)\s*\}\}\s*$/;
const vIstFotograf = r => /^(fotograf|künstler)/i.test(r.trim());

/* Eigene Konditionen vor der ersten Unterschrift einfügen (wie mit_konditionen in vertragsdoc.py) */
function vMitKonditionen(text, konditionen) {
  const k = String(konditionen || '').replace(/\r\n/g, '\n').trim();
  if (!k) return text;
  const sauber = k.split('\n').map(z => z.replace(/\{/g, '(').replace(/\}/g, ')').replace(/\[/g, '(').replace(/\]/g, ')').replace(/\s+$/, '')).join('\n');
  const zeilen = String(text || '').replace(/\r\n/g, '\n').split('\n');
  let i = zeilen.findIndex(z => V_SIG.test(z.replace(/\s+$/, '')));
  if (i < 0) i = zeilen.length;
  return zeilen.slice(0, i).join('\n').replace(/\n+$/, '') + '\n\n## Besondere Vereinbarungen\n' + sauber + '\n\n' + zeilen.slice(i).join('\n');
}

function vParse(text) {
  const bloecke = [];
  let box = 0;
  for (let zeile of String(text || '').replace(/\r\n/g, '\n').replace(/­/g, '').split('\n')) {
    zeile = zeile.replace(/\s+$/, '');
    if (!zeile.trim()) { bloecke.push({ t: 'leer' }); continue; }
    const m = V_SIG.exec(zeile);
    if (m) { bloecke.push({ t: 'sig', rolle: m[2], pflicht: !m[1] }); continue; }
    let t = 'p';
    for (const [pre, art] of [['# ', 'titel'], ['## ', 'h'], ['- ', 'li']]) if (zeile.startsWith(pre)) { t = art; zeile = zeile.slice(pre.length); break; }
    const teile = [];
    let pos = 0;
    for (const f of zeile.matchAll(V_FELD)) {
      if (f.index > pos) teile.push(zeile.slice(pos, f.index));
      if (f[2] !== undefined) teile.push({ box: ++box, vor: /x/i.test(f[2]) });
      else if (f[1]) teile.push({ feld: f[1] });
      else teile.push(f[0]);
      pos = f.index + f[0].length;
    }
    if (pos < zeile.length) teile.push(zeile.slice(pos));
    bloecke.push({ t, teile });
  }
  return bloecke;
}

/* Dokument als HTML. modus: 'bearbeiten' (Felder und Kästchen änderbar), 'lesen'. sig(rolle, pflicht) liefert das HTML für Unterschriften. */
function vDokHtml(bloecke, werte, modus, sig) {
  const f = werte.felder || {}, h = werte.haken || {};
  const teil = x => {
    if (typeof x === 'string') return esc(x);
    if ('box' in x) {
      const an = x.box in h ? h[x.box] : x.vor;
      return modus === 'bearbeiten' ? `<input type="checkbox" class="v-box" data-box="${x.box}"${an ? ' checked' : ''} aria-label="Ankreuzfeld ${x.box}">`
        : `<span class="v-kasten">${an ? '✕' : ''}</span>`;
    }
    const w = f[x.feld] || '';
    return modus === 'bearbeiten' ? `<input class="v-feld" data-feld="${esc(x.feld)}" value="${esc(w)}" placeholder="${esc(x.feld)}" aria-label="${esc(x.feld)}" size="${Math.max(8, Math.min(40, (w || x.feld).length + 2))}">`
      : (w ? `<b>${esc(w)}</b>` : '<span class="v-leer">_______________</span>');
  };
  return bloecke.map(b => {
    if (b.t === 'leer') return '<div class="v-abstand"></div>';
    if (b.t === 'sig') return sig(b.rolle, b.pflicht);
    const inhalt = b.teile.map(teil).join('');
    return b.t === 'titel' ? `<h1 class="v-titel">${inhalt}</h1>` : b.t === 'h' ? `<h3 class="v-h">${inhalt}</h3>`
      : b.t === 'li' ? `<div class="v-li">${inhalt}</div>` : `<div class="v-p">${inhalt}</div>`;
  }).join('');
}

/* Eingaben aus dem Dokument lesen; gleiche Feldnamen haben denselben Wert */
function vWerte(box) {
  const felder = {}, haken = {};
  $$('.v-feld', box).forEach(i => { if (i.value.trim()) felder[i.dataset.feld] = i.value.trim(); });
  $$('.v-box', box).forEach(c => { haken[c.dataset.box] = c.checked; });
  return { felder, haken };
}
function vFelderKoppeln(box) {
  box.addEventListener('input', (ev) => {
    const n = ev.target.dataset?.feld;
    if (!n) return;
    $$('.v-feld', box).forEach(i => { if (i !== ev.target && i.dataset.feld === n) i.value = ev.target.value; });
  });
}

/* Karte auf der Seite Verträge: Entwürfe und unterschriebene digitale Verträge */
async function digitaleVertraege(grid, kunden) {
  const [doks, vorlagen] = await Promise.all([api('vertragsdokumente'), api('vertragsvorlagen')]);
  const kname = id => byId(kunden, id)?.name || '';
  grid.insertAdjacentHTML('afterbegin', `<div class="card" id="digiKarte"><h2>Digitale Verträge</h2>
    <div class="btn-row"><button type="button" class="btn primary" id="digiNeu">Vertrag vorbereiten</button><a class="btn" href="#/vertragsvorlagen">Vorlagen bearbeiten</a></div>
    ${doks.length ? `<table class="tbl karten"><tbody>${doks.map(d => `<tr><td class="k-titel"><a class="linkbtn" href="#/vertrag/${d.id}/ansehen"><b>${esc(d.titel)}</b></a></td>
      <td class="k-kunde">${esc(kname(d.kunde_id))}</td>
      <td class="k-status">${d.status === 'Unterschrieben' ? `<span class="badge ok">unterschrieben ${datum(d.abgeschlossen_am)}</span>` : '<span class="badge warn">Entwurf</span>'}</td>
      <td class="k-rest"><span class="btn-row"><a class="btn sm" href="#/vertrag/${d.id}/ansehen">Ansehen</a>${d.status === 'Entwurf'
        ? `<a class="btn sm" href="#/vertrag/${d.id}">Bearbeiten</a><a class="btn sm" href="/api/vertragsdokumente/${d.id}/pdf">PDF</a>
          <a class="btn sm primary" href="#/unterschreiben/${d.id}">Unterschreiben</a>`
        : `<a class="btn sm" href="/api/datei/vertraege/${d.vertrag_id}" target="_blank" rel="noopener">PDF</a>`}</span></td></tr>`).join('')}</tbody></table>`
      : '<p class="muted small">Noch kein digitaler Vertrag. Wähle eine Vorlage und einen Kunden, dann unterschreibt der Kunde auf dem Tablet.</p>'}</div>`);
  $('#digiNeu').addEventListener('click', async () => {
    const [kontakte, auftraege] = await Promise.all([api('kontakte'), api('auftraege')]);
    const felder = [
      { key: 'vorlage_id', label: 'Vorlage', type: 'select', required: true, options: [['', 'bitte wählen']].concat(vorlagen.filter(v => v.aktiv).map(v => [v.id, v.name])) },
      { key: 'kunde_id', label: 'Kunde', type: 'select', required: true, options: [['', 'bitte wählen']].concat(kunden.filter(k => !k.archiviert).map(k => [k.id, k.name])) },
      { key: 'kontakt_id', label: 'Ansprechperson (optional)', type: 'select', options: [['', 'erste des Kunden']].concat(kontakte.map(c => [c.id, `${c.name} (${kname(c.kunde_id)})`])) },
      { key: 'auftrag_id', label: 'Auftrag (optional, füllt Datum, Ort und Betrag)', type: 'select', options: [['', 'ohne']].concat(auftraege.filter(a => !a.archiviert).slice(-200).map(a => [a.id, `${datum(a.datum)} ${a.begegnung || ''} (${kname(a.kunde_id)})`])) },
    ];
    editRecord('vertragsdokumente', 'Vertrag vorbereiten', felder, {}, { danach: (was, r) => { location.hash = '#/vertrag/' + r.id; } });
  });
}

/* Editor: Felder ausfüllen, Kästchen setzen, Text bei Bedarf für diesen Vertrag anpassen */
App.pages.vertrag = async (view, id, modus) => {
  const [d, kunden, vertraege, bausteine] = await Promise.all([api('vertragsdokumente/' + Number(id)), api('kunden'), api('vertraege'),
    api('vertrag_bausteine').catch(() => [])]);
  const werte = JSON.parse(d.werte || '{}');
  werte.felder = werte.felder || {};
  werte.haken = werte.haken || {};
  if (d.status !== 'Unterschrieben') {   // leere Felder aus den aktuellen Firmen- und Kundendaten nachfüllen, Eingaben bleiben
    const auto = await api(`vertragsdokumente/${d.id}/auto`).catch(() => ({}));
    for (const [k, v] of Object.entries(auto)) if (!werte.felder[k]) werte.felder[k] = v;
  }
  const kunde = byId(kunden, d.kunde_id) || {};
  const fertig = d.status === 'Unterschrieben';
  const lesen = fertig || modus === 'ansehen';   // Ansicht wie auf Papier, ohne Eingabefelder
  const sigs = JSON.parse(d.unterschriften || '[]');
  const sigHtml = (rolle, pflicht) => {
    if (fertig) { const x = sigs.find(s => s.rolle === rolle); return `<div class="v-sig"><b>Unterschrift ${esc(rolle)}</b>: ${x ? `${esc(x.name)}, ${esc(x.ort || '')} ${datum(x.zeit)} ${esc((x.zeit || '').slice(11, 16))} Uhr` : 'nicht geleistet (freiwillig)'}</div>`; }
    return `<div class="v-sig">Unterschrift <b>${esc(rolle)}</b>${pflicht ? '' : ' (freiwillig)'}${vIstFotograf(rolle) ? ': wird mit deiner hinterlegten Unterschrift gesetzt' : ': auf dem Tablet'}</div>`;
  };
  const zeichnen = () => {
    const dok = $('#vDok');
    const cur = !lesen && $$('.v-feld, .v-box', dok).length ? vWerte(dok) : null;   // erst nach dem ersten Zeichnen gibt es Eingaben
    const w = cur ? { felder: { ...werte.felder, ...cur.felder }, haken: { ...werte.haken, ...cur.haken } } : werte;
    const text = fertig ? d.text : vMitKonditionen($('#vText')?.value ?? d.text, $('#vKond')?.value ?? d.konditionen);
    dok.innerHTML = vDokHtml(vParse(text), w, lesen ? 'lesen' : 'bearbeiten', sigHtml);
  };
  view.innerHTML = head(d.titel, `${kunde.name || ''} · ${fertig ? 'unterschrieben am ' + datum(d.abgeschlossen_am) : 'Entwurf'}`)
    + `<div class="toolbar"><a class="btn" href="#/vertraege">Zur Liste</a>
      ${fertig ? `<a class="btn primary" href="/api/datei/vertraege/${d.vertrag_id}" target="_blank" rel="noopener">PDF ansehen</a>
        <button class="btn" id="vSenden">Per Mail senden</button><button class="btn" id="vPruefen">Prüfsumme prüfen</button>
        <button class="btn" id="vFassung" title="Der unterschriebene Vertrag bleibt unverändert">Neue Fassung erstellen</button>`
      : lesen ? `<a class="btn primary" href="#/vertrag/${d.id}">Bearbeiten</a><a class="btn" href="#/unterschreiben/${d.id}">Zum Unterschreiben</a>
        <a class="btn" href="/api/vertragsdokumente/${d.id}/pdf?ansehen=1" target="_blank" rel="noopener">PDF ansehen</a>
        <a class="btn" href="/api/vertragsdokumente/${d.id}/pdf">PDF herunterladen</a><button class="btn" id="vDrucken">Drucken</button>`
      : `<button class="btn" id="vSpeichern">Speichern</button><button class="btn" id="vAnsehen">Ansehen</button>
        <button class="btn primary" id="vUnterschreiben">Zum Unterschreiben</button><button class="btn" id="vPdf">PDF herunterladen</button>
        <button class="btn" id="vAngaben">Kunde und Auftrag</button>
        <button class="btn" id="vTextAn">Text anpassen</button><button class="btn danger" id="vLoeschen">Entwurf löschen</button>`}</div>
    ${fertig ? `<p class="muted small">Prüfsumme SHA-256: <code class="pruef">${esc(d.pruefsumme)}</code></p>` : ''}
    ${lesen && !fertig ? '<p class="muted small">Ansicht des Entwurfs. Leere Felder erscheinen als Linie, ändern über "Bearbeiten". Das PDF trägt den Vermerk "Entwurf, nicht unterschrieben" und lässt sich ausgedruckt von Hand ausfüllen und unterschreiben.</p>' : ''}
    ${lesen ? '' : `<div class="card" id="vKondKarte"><h2>Eigene Konditionen</h2>
      <p class="muted small">Eigener Text für diesen Vertrag, er erscheint als Abschnitt "Besondere Vereinbarungen" vor den Unterschriften.
        Eine Zeile mit "- " am Anfang wird ein Aufzählungspunkt. Felder und Kästchen gibt es hier nicht.</p>
      ${bausteine.length ? `<div class="field"><label for="vBaustein">Baustein einfügen</label><select class="input" id="vBaustein"><option value="">bitte wählen</option>
        ${bausteine.map(b => `<option value="${b.id}">${esc(b.name)}</option>`).join('')}</select></div>` : ''}
      <textarea class="input" id="vKond" rows="5" placeholder="Zum Beispiel: Der Fotograf darf die Bilder als Portfolio-Arbeit nutzen, solange ...">${esc(d.konditionen || '')}</textarea>
      <p class="small"><a href="#/vertragsvorlagen">Bausteine verwalten</a></p></div>`}
    <div class="card hidden${lesen ? ' nicht-drucken' : ''}" id="vTextKarte"><h2>Text dieses Vertrags</h2>
      <p class="muted small">Gilt nur für diesen Vertrag, die Vorlage bleibt gleich. Schreibweise: "## Überschrift", "- Punkt", "[ ]" Kästchen, "{{Feld}}", "{{Unterschrift: Rolle}}", "{{Unterschrift?: Rolle}}" freiwillig.</p>
      <textarea class="input v-text" id="vText" rows="16">${esc(d.text)}</textarea></div>
    <div class="card v-dok" id="vDok"></div>`;
  zeichnen();
  if (fertig) {
    $('#vPruefen').addEventListener('click', async () => {
      const r = await api(`vertragsdokumente/${d.id}/pruefen`);
      alert(r.ok ? 'Prüfsumme stimmt: Text, Eingaben und Unterschriften sind unverändert.' : 'ACHTUNG: Die Prüfsumme stimmt nicht mehr. Die gespeicherten Daten wurden verändert.');
    });
    $('#vSenden').addEventListener('click', () => vertragSenden(d, werte));
    // Unterschriebene Verträge bleiben unverändert (Prüfsumme). Anpassen heißt: neuer Entwurf mit Text und Eingaben dieser Fassung
    $('#vFassung').addEventListener('click', async () => {
      if (!confirm('Neue Fassung als Entwurf anlegen? Text und Eingaben werden übernommen, der unterschriebene Vertrag bleibt unverändert. Der Kunde unterschreibt die neue Fassung neu.')) return;
      try {
        const n = await api('vertragsdokumente', 'POST', { vorlage_id: d.vorlage_id, kunde_id: d.kunde_id, kontakt_id: d.kontakt_id, auftrag_id: d.auftrag_id,
          person_id: d.person_id, titel: d.titel.replace(/ \(neue Fassung\)$/, '') + ' (neue Fassung)', text: d.text, werte });
        toast('Neue Fassung angelegt');
        location.hash = '#/vertrag/' + n.id;
      } catch (e) { toast(e.message); }
    });
    return;
  }
  if (lesen) {
    $('#vDrucken').addEventListener('click', () => window.print());
    return;
  }
  vFelderKoppeln($('#vDok'));
  const speichern = async () => {
    const r = await api('vertragsdokumente/' + d.id, 'PUT', { text: $('#vText').value, konditionen: $('#vKond').value, werte: vWerte($('#vDok')) });
    Object.assign(d, r);
    return r;
  };
  $('#vText').addEventListener('input', () => { clearTimeout(zeichnen._t); zeichnen._t = setTimeout(zeichnen, 400); });
  $('#vKond').addEventListener('input', () => { clearTimeout(zeichnen._t); zeichnen._t = setTimeout(zeichnen, 400); });
  $('#vBaustein')?.addEventListener('change', (ev) => {
    const b = byId(bausteine, ev.target.value);
    if (!b) return;
    const k = $('#vKond');
    k.value = k.value.trim() ? k.value.replace(/\s*$/, '') + '\n' + b.text : b.text;
    ev.target.value = '';
    zeichnen();
  });
  $('#vTextAn').addEventListener('click', () => $('#vTextKarte').classList.toggle('hidden'));
  $('#vSpeichern').addEventListener('click', async () => { try { await speichern(); toast('Gespeichert'); } catch (e) { toast(e.message); } });
  $('#vUnterschreiben').addEventListener('click', async () => { try { await speichern(); location.hash = '#/unterschreiben/' + d.id; } catch (e) { toast(e.message); } });
  // erst speichern, damit das PDF die aktuellen Eingaben enthält
  $('#vPdf').addEventListener('click', async () => { try { await speichern(); location.href = `/api/vertragsdokumente/${d.id}/pdf`; } catch (e) { toast(e.message); } });
  $('#vAnsehen').addEventListener('click', async () => { try { await speichern(); location.hash = `#/vertrag/${d.id}/ansehen`; } catch (e) { toast(e.message); } });
  // Titel, Kunde, Ansprechperson und Auftrag ändern; danach füllt der Editor leere Felder aus den neuen Daten
  $('#vAngaben').addEventListener('click', async () => {
    try { await speichern(); } catch (e) { return toast(e.message); }
    const [kontakte, auftraege] = await Promise.all([api('kontakte'), api('auftraege')]);
    const kname = kid => byId(kunden, kid)?.name || '';
    const felder = [
      { key: 'titel', label: 'Titel', required: true, full: true },
      { key: 'kunde_id', label: 'Kunde', type: 'select', required: true, options: kunden.filter(k => !k.archiviert || k.id === d.kunde_id).map(k => [k.id, k.name]) },
      { key: 'kontakt_id', label: 'Ansprechperson', type: 'select', options: [['', 'erste des Kunden']].concat(kontakte.map(c => [c.id, `${c.name} (${kname(c.kunde_id)})`])) },
      { key: 'auftrag_id', label: 'Auftrag', type: 'select', options: [['', 'ohne']].concat(auftraege.filter(a => !a.archiviert || a.id === d.auftrag_id).slice(-200)
        .map(a => [a.id, `${datum(a.datum)} ${a.begegnung || ''} (${kname(a.kunde_id)})`])) },
    ];
    editRecord('vertragsdokumente', 'Kunde und Auftrag', felder, d, {
      ohneLoeschen: true,
      extra: '<p class="muted small">Bereits ausgefüllte Felder bleiben. Sollen Angaben des neuen Kunden übernommen werden, die Felder vorher leeren.</p>',
      danach: () => router(),
    });
  });
  $('#vLoeschen').addEventListener('click', async () => {
    if (!confirm('Diesen Entwurf löschen?')) return;
    try { await api('vertragsdokumente/' + d.id, 'DELETE'); toast('Gelöscht'); location.hash = '#/vertraege'; } catch (e) { toast(e.message); }
  });
};

async function vertragSenden(d, werte) {
  const konten = await api('postfach/konten').catch(() => []);
  if (!konten.length) return toast('Bitte zuerst ein Mailkonto in den Einstellungen einrichten.');
  const an = (werte.felder || {})['Kunde E-Mail'] || '';
  const dlg = $('#modal');
  dlg.innerHTML = `<form class="modal-box" id="vsForm"><h2>Vertrag per Mail senden</h2>
    <div class="field"><label for="vs_konto">Absender</label><select class="input" id="vs_konto">${konten.map(k => `<option value="${k.id}">${esc(k.adresse)}</option>`).join('')}</select></div>
    <div class="field"><label for="vs_an">An</label><input class="input" type="email" id="vs_an" value="${esc(an)}" required></div>
    <div class="field"><label for="vs_betreff">Betreff</label><input class="input" id="vs_betreff" value="${esc(d.titel)}" required></div>
    <div class="field"><label for="vs_text">Text</label><textarea class="input" id="vs_text" rows="6">Hallo,\n\nanbei der unterschriebene Vertrag als PDF.</textarea></div>
    <p class="muted small">Das PDF hängt an, die Signatur des Mailkontos kommt dazu. Eine Kopie landet unter Gesendet.</p>
    <div class="modal-foot"><span></span><span class="btn-row"><button type="button" class="btn" id="vsZu">Abbrechen</button><button class="btn primary" id="vsLos">Senden</button></span></div></form>`;
  dlg.showModal();
  $('#vsZu').addEventListener('click', () => dlg.close());
  $('#vsForm').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    $('#vsLos').disabled = true;
    try {
      const r = await api(`vertragsdokumente/${d.id}/senden`, 'POST', { konto: Number($('#vs_konto').value), an: $('#vs_an').value.trim(), betreff: $('#vs_betreff').value, text: $('#vs_text').value });
      dlg.close(); toast(r.hinweis || 'Verschickt');
    } catch (e) { toast(e.message); $('#vsLos').disabled = false; }
  });
}

/* Unterschriftsfeld für Stift, Finger oder Maus. Liefert { leer(), jpeg(), loeschen() } */
function unterschriftsfeld(canvas) {
  const ctx = canvas.getContext('2d');
  let striche = 0, zeichnet = false, letzt = null;
  const groesse = () => {
    const r = canvas.getBoundingClientRect(), dpr = Math.min(window.devicePixelRatio || 1, 3);
    canvas.width = Math.round(r.width * dpr); canvas.height = Math.round(r.height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, r.width, r.height);
    ctx.lineCap = 'round'; ctx.lineJoin = 'round'; ctx.strokeStyle = '#111';
    striche = 0;
  };
  const punkt = ev => { const r = canvas.getBoundingClientRect(); return { x: ev.clientX - r.left, y: ev.clientY - r.top, p: ev.pressure || 0.5 }; };
  canvas.addEventListener('pointerdown', (ev) => { ev.preventDefault(); canvas.setPointerCapture(ev.pointerId); zeichnet = true; letzt = punkt(ev); });
  canvas.addEventListener('pointermove', (ev) => {
    if (!zeichnet) return;
    ev.preventDefault();
    for (const e of (ev.getCoalescedEvents ? ev.getCoalescedEvents() : [ev])) {
      const p = punkt(e);
      ctx.lineWidth = ev.pointerType === 'pen' ? 1.2 + p.p * 2.4 : 2.4;
      ctx.beginPath(); ctx.moveTo(letzt.x, letzt.y); ctx.lineTo(p.x, p.y); ctx.stroke();
      letzt = p;
    }
    striche++;
  });
  const ende = () => { zeichnet = false; };
  canvas.addEventListener('pointerup', ende);
  canvas.addEventListener('pointercancel', ende);
  groesse();
  return { leer: () => striche < 3, jpeg: () => canvas.toDataURL('image/jpeg', 0.85), loeschen: groesse };
}

/* Unterschriftsmodus fürs Tablet: Vollbild, der Kunde füllt offene Felder aus und unterschreibt */
App.pages.unterschreiben = async (view, id) => {
  const d = await api('vertragsdokumente/' + Number(id));
  const zurueck = App.vorher && !App.vorher.startsWith('#/unterschreiben') ? App.vorher : `#/vertrag/${d.id}/ansehen`;
  if (d.status !== 'Entwurf') {
    if (!App.me.nur_vertrag) { location.hash = '#/vertrag/' + d.id; return; }
    document.body.classList.add('kiosk');   // schon unterschrieben, Gerät noch gesperrt (zum Beispiel nach Neuladen)
    view.innerHTML = `<div class="card kiosk-danke"><h1>Vielen Dank!</h1><p>Der Vertrag ist unterschrieben.</p>
      <button type="button" class="btn" id="k_frei">Gerät entsperren</button></div>`;
    $('#k_frei').addEventListener('click', () => tabletEntsperren(`#/vertrag/${d.id}/ansehen`));
    return;
  }
  if (App.me.nur_vertrag !== d.id) {   // Gerät sperren, bevor es der Kunde bekommt: der Server erlaubt dann nur noch diesen Vertrag
    await api(`vertragsdokumente/${d.id}/tablet`, 'POST', {});
    App.me = (await api('me')).user;
  }
  document.body.classList.add('kiosk');
  const werte = JSON.parse(d.werte || '{}');
  const bloecke = vParse(vMitKonditionen(d.text, d.konditionen));
  const pads = {};
  const sigHtml = (rolle, pflicht) => vIstFotograf(rolle)
    ? `<div class="v-sig fertig"><img src="/api/unterschrift" alt="Unterschrift ${esc(rolle)}" class="v-sigbild"><div class="small">Unterschrift ${esc(rolle)}</div></div>`
    : `<div class="v-sig" data-rolle="${esc(rolle)}"><div class="small"><b>Unterschrift ${esc(rolle)}</b>${pflicht ? '' : ' (freiwillig, nur wenn zutreffend)'}</div>
        <canvas class="v-pad" aria-label="Unterschriftsfeld ${esc(rolle)}"></canvas>
        <div class="btn-row"><input class="input" data-signame="${esc(rolle)}" placeholder="Vor- und Nachname" aria-label="Name zur Unterschrift ${esc(rolle)}">
          <button type="button" class="btn sm" data-padweg="${esc(rolle)}">Löschen</button></div></div>`;
  view.innerHTML = `<div class="kiosk-kopf"><img src="/static/logo.png" alt="silasgrbwsk. Fotografie" class="kiosk-logo"><span class="muted small">Bitte lesen, offene Felder ausfüllen und unterschreiben.</span></div>
    <div class="card v-dok gross" id="vDok">${vDokHtml(bloecke, werte, 'bearbeiten', sigHtml)}</div>
    <div class="card kiosk-ende">
      <div class="field"><label for="k_ort">Ort der Unterschrift</label><input class="input" id="k_ort" value="${esc((werte.felder || {}).Ort || '')}"></div>
      <label class="check"><input type="checkbox" id="k_ok"> Ich habe den Vertrag gelesen und bin mit dem Inhalt einverstanden.</label>
      <div class="btn-row"><button class="btn primary gross" id="k_los">Verbindlich unterschreiben</button><button type="button" class="btn" id="k_ab">Abbrechen</button></div>
      <p class="muted small">Die Unterschrift wird mit Zeitpunkt und Gerät gespeichert. Danach lässt sich der Vertrag nicht mehr ändern.</p></div>`;
  vFelderKoppeln($('#vDok'));
  // Abbrechen: zurück zur Seite davor (Liste, Ansicht oder Editor), sonst zur Ansicht des Vertrags; nichts wird gespeichert
  $('#k_ab').addEventListener('click', () => {
    if ($$('.v-sig[data-rolle]').some(el => !pads[el.dataset.rolle].leer()) && !confirm('Abbrechen? Die Unterschrift wird nicht gespeichert.')) return;
    tabletEntsperren(zurueck);
  });
  $$('.v-sig[data-rolle]').forEach(el => { pads[el.dataset.rolle] = unterschriftsfeld($('canvas', el)); });
  $('#vDok').addEventListener('click', (ev) => { const r = ev.target.closest('[data-padweg]')?.dataset.padweg; if (r) pads[r].loeschen(); });
  $('#k_los').addEventListener('click', async () => {
    if (!$('#k_ok').checked) return alert('Bitte bestätigen, dass der Vertrag gelesen wurde.');
    const unterschriften = {};
    for (const b of bloecke.filter(x => x.t === 'sig' && !vIstFotograf(x.rolle))) {
      const pad = pads[b.rolle], name = $(`[data-signame="${CSS.escape(b.rolle)}"]`).value.trim();
      if (pad.leer()) { if (b.pflicht) return alert(`Bitte unterschreiben: ${b.rolle}`); continue; }
      if (!name) return alert(`Bitte den Namen zur Unterschrift eingeben: ${b.rolle}`);
      unterschriften[b.rolle] = { name, bild: pad.jpeg() };
    }
    const btn = $('#k_los'); btn.disabled = true; btn.textContent = 'Wird gespeichert ...';
    try {
      await api(`vertragsdokumente/${d.id}/abschluss`, 'POST', { werte: vWerte($('#vDok')), unterschriften, ort: $('#k_ort').value.trim() });
      view.innerHTML = `<div class="card kiosk-danke"><h1>Vielen Dank!</h1><p>Der Vertrag ist unterschrieben.</p>
        <p class="muted small">Bitte das Tablet zurückgeben.</p><button type="button" class="btn" id="k_frei">Fertig</button></div>`;
      $('#k_frei').addEventListener('click', () => tabletEntsperren(`#/vertrag/${d.id}/ansehen`));
    } catch (e) { alert(e.message); btn.disabled = false; btn.textContent = 'Verbindlich unterschreiben'; }
  });
};

/* Vorlagen pflegen */
App.pages.vertragsvorlagen = async (view) => {
  const vorlagen = await api('vertragsvorlagen');
  const felder = [
    { key: 'name', label: 'Name', required: true, full: true },
    { key: 'art', label: 'Art (für die Ablage unter Verträge)', type: 'select', options: [['', 'ohne']].concat(VERTRAG_ARTEN.map(a => [a, a])) },
    { key: 'sort', label: 'Reihenfolge', type: 'number' },
    { key: 'aktiv', label: 'Aktiv (beim Vorbereiten wählbar)', type: 'check', def: 1 },
    { key: 'text', label: 'Text. "## Überschrift", "- Punkt", "[ ]" Kästchen, "{{Feld}}", "{{Unterschrift: Rolle}}", "{{Unterschrift?: Rolle}}" freiwillig', type: 'textarea', full: true },
  ];
  view.innerHTML = head('Vertragsvorlagen', 'Änderungen gelten für neu vorbereitete Verträge, unterschriebene bleiben wie sie sind')
    + `<div class="toolbar"><a class="btn" href="#/vertraege">Zurück</a><button class="btn primary" id="vvNeu">Vorlage anlegen</button></div>
    <div class="card"><table class="tbl"><tbody>${vorlagen.map(v => `<tr${v.aktiv ? '' : ' class="muted"'}><td><button type="button" class="linkbtn" data-vv="${v.id}"><b>${esc(v.name)}</b></button>
      <br><span class="muted small">${esc(v.art || '')} · Version ${v.version}</span></td>
      <td class="muted small">${vParse(v.text).filter(b => b.t === 'sig').map(b => esc(b.rolle)).join(', ')}</td></tr>`).join('')}</tbody></table></div>`;
  const bausteine = await api('vertrag_bausteine');
  const bFelder = [
    { key: 'name', label: 'Name (zum Beispiel Portfolio-Nutzung)', required: true, full: true },
    { key: 'text', label: 'Text', type: 'textarea', full: true },
    { key: 'sort', label: 'Reihenfolge', type: 'number' },
  ];
  view.insertAdjacentHTML('beforeend', `<div class="card" id="bsKarte"><h2>Bausteine für eigene Konditionen</h2>
    <p class="muted small">Wiederkehrende Absprachen, die sich im Vertrag unter "Eigene Konditionen" mit einem Klick einfügen lassen.</p>
    ${bausteine.length ? `<ul class="kontakte">${bausteine.map(b => `<li><button type="button" class="linkbtn" data-bs="${b.id}"><b>${esc(b.name)}</b></button>
      <br><span class="muted small">${esc((b.text || '').slice(0, 120))}${(b.text || '').length > 120 ? ' ...' : ''}</span></li>`).join('')}</ul>` : '<p class="muted">Noch keine Bausteine.</p>'}
    <button type="button" class="btn sm" id="bsNeu">Baustein anlegen</button></div>`);
  $('#bsNeu').addEventListener('click', () => editRecord('vertrag_bausteine', 'Baustein anlegen', bFelder, {}));
  $('#bsKarte').addEventListener('click', (ev) => {
    const bid = ev.target.closest('button')?.dataset.bs;
    if (bid) editRecord('vertrag_bausteine', 'Baustein bearbeiten', bFelder, byId(bausteine, bid));
  });
  $('#vvNeu').addEventListener('click', () => editRecord('vertragsvorlagen', 'Vorlage anlegen', felder, { text: '# Titel\n\nText\n\n{{Unterschrift: Fotograf}}\n\n{{Unterschrift: Kunde}}\n' }));
  view.addEventListener('click', (ev) => {
    const vid = ev.target.closest('button')?.dataset.vv;
    if (vid) editRecord('vertragsvorlagen', 'Vorlage bearbeiten', felder, byId(vorlagen, vid), { ohneLoeschen: false });
  });
};

/* Einstellungen: Angaben und hinterlegte Unterschrift des Fotografen */
async function fotografKarte(box, s) {
  const felder = [['fotograf_name', 'Name'], ['fotograf_firma', 'Firma'], ['fotograf_strasse', 'Straße und Hausnummer'], ['fotograf_plz_ort', 'PLZ und Ort'],
    ['fotograf_email', 'E-Mail'], ['fotograf_telefon', 'Telefon'], ['fotograf_weblink', 'Webseite'], ['fotograf_instagram', 'Instagram (ohne @)'],
    ['signatur_gruss', 'Grußformel der Mail-Signatur'], ['signatur_rolle', 'Rolle unter dem Namen in der Signatur']];
  const hat = await fetch('/api/unterschrift', { method: 'HEAD' }).then(r => r.ok).catch(() => false);
  box.innerHTML = `<h2>Deine Angaben für Verträge</h2>
    <form id="fgForm">${felder.map(([k, l]) => fieldHtml({ key: k, label: l }, s[k])).join('')}<div class="btn-row"><button class="btn sm primary">Speichern</button>
      <a class="btn sm" href="/api/signatur" target="_blank" rel="noopener">Mail-Signatur ansehen</a></div>
      <p class="muted small">Die Angaben füllen Verträge und die Mail-Signatur. Die Signatur hat das Design wie im Hub, mit Logo, Gold und Symbolen.</p></form>
    <h2 class="zwischen">Deine Unterschrift</h2>
    ${hat ? '<img src="/api/unterschrift" alt="Hinterlegte Unterschrift" class="v-sigbild">' : '<p class="muted">Noch keine Unterschrift hinterlegt. Sie wird bei Fotograf und Künstler automatisch eingesetzt.</p>'}
    <div class="btn-row"><button type="button" class="btn sm" id="fgSig">${hat ? 'Neu unterschreiben' : 'Unterschrift hinterlegen'}</button></div>`;
  $('#fgForm', box).addEventListener('submit', async (ev) => {
    ev.preventDefault();
    try { await api('einstellungen', 'PUT', Object.fromEntries(felder.map(([k]) => [k, ev.target.elements[k].value.trim()]))); toast('Gespeichert'); } catch (e) { toast(e.message); }
  });
  $('#fgSig', box).addEventListener('click', () => {
    const dlg = $('#modal');
    dlg.innerHTML = `<div class="modal-box"><h2>Unterschrift hinterlegen</h2><canvas class="v-pad" id="fgPad" aria-label="Unterschriftsfeld"></canvas>
      <div class="modal-foot"><button type="button" class="btn" id="fgWeg">Löschen</button><span class="btn-row"><button type="button" class="btn" id="fgZu">Abbrechen</button>
      <button type="button" class="btn primary" id="fgOk">Speichern</button></span></div></div>`;
    dlg.showModal();
    const pad = unterschriftsfeld($('#fgPad'));
    $('#fgWeg').addEventListener('click', pad.loeschen);
    $('#fgZu').addEventListener('click', () => dlg.close());
    $('#fgOk').addEventListener('click', async () => {
      if (pad.leer()) return toast('Bitte unterschreiben.');
      try { await api('unterschrift', 'PUT', { bild: pad.jpeg() }); dlg.close(); toast('Unterschrift gespeichert'); fotografKarte(box, s); } catch (e) { toast(e.message); }
    });
  });
}

/* ---------- App auf dem Home-Bildschirm und Push (nach dem Vorbild des Hubs) ---------- */
/* iPhone: Push geht nur, wenn das Tool als App auf dem Home-Bildschirm liegt (ab iOS 16.4) */
const istApp = () => matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
const istIOS = () => /iPhone|iPad|iPod/.test(navigator.userAgent) || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);
const pushMoeglich = () => 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
async function swReg() { return navigator.serviceWorker.getRegistration('/') || navigator.serviceWorker.register('/sw.js', { scope: '/' }); }
async function pushAbo() { try { const r = await swReg(); return r ? await r.pushManager.getSubscription() : null; } catch { return null; } }
async function pushEin() {
  if (!pushMoeglich()) throw new Error(istIOS() && !istApp() ? 'Auf dem iPhone gehen Mitteilungen nur, wenn das Studio-Tool als App auf dem Home-Bildschirm liegt: in Safari "Teilen", dann "Zum Home-Bildschirm", und das Tool von dort öffnen.' : 'Dieser Browser unterstützt keine Push-Mitteilungen.');
  if (await Notification.requestPermission() !== 'granted') throw new Error('Mitteilungen wurden nicht erlaubt. Das lässt sich in den Einstellungen des Handys oder Browsers ändern.');
  const { key } = await api('push/key');
  const raw = Uint8Array.from(atob(key.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - key.length % 4) % 4)), c => c.charCodeAt(0));
  const reg = await swReg(); await navigator.serviceWorker.ready;
  const sub = await reg.pushManager.getSubscription() || await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: raw });
  await api('push/subscribe', 'POST', sub.toJSON());
}
async function pushAus() {
  const sub = await pushAbo(); if (!sub) return;
  try { await api('push/unsubscribe', 'POST', { endpoint: sub.endpoint }); } catch { /* trotzdem abmelden */ }
  await sub.unsubscribe();
}
async function pushKarte(box) {
  const aktiv = pushMoeglich() && !!(await pushAbo());
  box.innerHTML = `<h2>Mitteilungen auf diesem Gerät</h2>
    <p>${aktiv ? '<span class="badge ok">eingeschaltet</span>' : '<span class="badge plain">aus</span>'}</p>
    <p class="muted small">Push für neue Mails, Termine und fällige Aufgaben. Inhalt nur Titel und kurzer Text.
      ${istIOS() && !istApp() ? 'Am iPhone zuerst in Safari "Teilen", "Zum Home-Bildschirm" und das Tool von dort öffnen.' : ''}
      Klappt nur über HTTPS, also erst auf dem Server.</p>
    <div class="btn-row">${aktiv ? '<button type="button" class="btn sm" id="pushTest">Test senden</button><button type="button" class="btn sm" id="pushAus">Ausschalten</button>'
      : '<button type="button" class="btn sm primary" id="pushEin">Einschalten</button>'}</div>`;
  $('#pushEin', box)?.addEventListener('click', async () => { try { await pushEin(); toast('Mitteilungen eingeschaltet'); pushKarte(box); } catch (e) { alert(e.message); } });
  $('#pushAus', box)?.addEventListener('click', async () => { await pushAus(); toast('Mitteilungen ausgeschaltet'); pushKarte(box); });
  $('#pushTest', box)?.addEventListener('click', async () => {
    try { const r = await api('push/test', 'POST', {}); toast(r.ok ? 'Test gesendet' : 'Nicht zugestellt. Ist das Gerät noch angemeldet?'); } catch (e) { toast(e.message); }
  });
}

/* Zahl am App-Symbol: überfällige Aufgaben und neue Mails, jede Minute und beim Zurückkehren in die App */
async function badgeSync() {
  try {
    const { badge } = await api('badge');
    if ('setAppBadge' in navigator) badge > 0 ? navigator.setAppBadge(badge) : navigator.clearAppBadge();
    App.badge = badge;
    if (App.nachBadge) App.nachBadge(badge);
  } catch { /* offline oder nicht unterstützt */ }
}

/* Hinweis "Als App installieren" auf dem Handy, höchstens alle 30 Tage */
let installEvent = null;
addEventListener('beforeinstallprompt', (e) => { e.preventDefault(); installEvent = e; });
function installHinweis() {
  const handy = istIOS() || /Android/.test(navigator.userAgent);
  let spaeter = 0;
  try { spaeter = Number(localStorage.getItem('studio_install_spaeter') || 0); } catch { /* ohne Speicher */ }
  if (istApp() || !handy || Date.now() - spaeter < 30 * 864e5 || !App.me) return;
  const text = installEvent ? 'Studio-Tool als App installieren, dann liegt es mit einem Tipp auf dem Home-Bildschirm.'
    : istIOS() ? 'Als App: unten auf <b>Teilen</b> tippen, dann <b>Zum Home-Bildschirm</b>.' : 'Als App: oben rechts im Menü <b>App installieren</b> wählen.';
  document.body.insertAdjacentHTML('beforeend', `<div id="installHint" class="install-hint" role="dialog" aria-label="App installieren">
    <img src="/static/icon-192.png" alt="" width="44" height="44"><div class="ih-text">${text}</div>
    <div class="ih-btns">${installEvent ? '<button class="btn primary sm" id="ihJa">Installieren</button>' : ''}<button class="btn sm" id="ihSpaeter">${installEvent ? 'Später' : 'OK'}</button></div></div>`);
  $('#ihSpaeter').addEventListener('click', () => { try { localStorage.setItem('studio_install_spaeter', String(Date.now())); } catch { /* egal */ } $('#installHint').remove(); });
  $('#ihJa')?.addEventListener('click', async () => { const ev = installEvent; installEvent = null; $('#installHint').remove(); try { ev.prompt(); await ev.userChoice; } catch { /* abgelehnt */ } });
}

if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(() => {});
setTimeout(installHinweis, 4000);
setTimeout(badgeSync, 1500);
setInterval(badgeSync, 60000);
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') badgeSync(); });


/* ---------- Shooting-Planung je Auftrag (#/planung/<auftrag>) ----------
   Ablauf, Motive, Packliste und Plan speichern sich beim Tippen von selbst; Personen und Verträge über eigene Dialoge */
const PL_STATUS = { Entwurf: 'warn', Unterschrieben: 'ok' };

function plZeilen(liste, mitZeit) {
  return liste.map((x, i) => `<div class="pl-zeile" data-i="${i}">
    ${mitZeit ? `<input class="input sm" type="time" data-k="zeit" value="${esc(x.zeit || '')}" aria-label="Uhrzeit">`
      : `<input type="checkbox" data-k="erledigt"${x.erledigt ? ' checked' : ''} aria-label="erledigt">`}
    <input class="input sm" data-k="text" value="${esc(x.text)}" aria-label="Text">
    <button type="button" class="btn sm" data-weg="${i}" aria-label="Zeile entfernen">×</button></div>`).join('');
}

App.pages.planung = async (view, id) => {
  const aid = Number(id);
  const [a, kunden, r, vorlagen, docs, pl] = await Promise.all([api('auftraege/' + aid), api('kunden'), api('planung/' + aid),
    api('vertragsvorlagen'), api('vertragsdokumente'), api('packlisten')]);
  const plan = r.plan;
  const kunde = byId(kunden, a.kunde_id) || {};
  const bekannt = new Set(r.vertraege.map(x => x.doc_id).filter(Boolean));
  const weitere = docs.filter(d => d.auftrag_id === aid && !bekannt.has(d.id));
  const fehlend = r.vertraege.filter(x => !x.doc_id);
  const vZeile = (titel, sub, d) => `<tr><td><b>${esc(titel)}</b>${sub ? `<br><span class="muted small">${esc(sub)}</span>` : ''}</td>
    <td>${d ? `<span class="badge ${PL_STATUS[d.status] || 'plain'}">${esc(d.status)}</span>` : '<span class="badge bad">fehlt</span>'}</td>
    <td>${d ? `<a class="btn sm" href="#/vertrag/${d.id}">Öffnen</a>` : ''}</td></tr>`;
  view.innerHTML = head('Shooting-Planung', `${a.begegnung || 'Auftrag ohne Titel'} · ${datum(a.datum)}${a.uhrzeit ? ', ' + a.uhrzeit + ' Uhr' : ''} · ${kunde.name || ''}`)
    + `<div class="toolbar"><a class="btn" href="#/auftrag/${aid}">Zum Auftrag</a><span class="muted small" id="plStand">Änderungen speichern sich selbst.</span></div>
    <div class="grid g2">
      <div class="card"><h2>Shooting</h2>
        <div class="field"><label for="pl_art">Shooting-Art</label><select class="input" id="pl_art">${Object.keys(r.arten).map(x =>
          `<option${x === plan.art ? ' selected' : ''}>${esc(x)}</option>`).join('')}</select></div>
        <div class="field"><label for="pl_treff">Treffpunkt</label><input class="input" id="pl_treff" value="${esc(plan.treffpunkt || '')}"></div>
        <div class="field"><label for="pl_notiz">Notizen</label><textarea class="input" id="pl_notiz" rows="3">${esc(plan.notizen || '')}</textarea></div></div>
      <div class="card"><h2>Verträge</h2>
        <table class="tbl"><tbody>${r.vertraege.map(x => vZeile(x.vorlage_name || x.art, x.person_name ? 'für ' + x.person_name : '',
          x.doc_id && { id: x.doc_id, status: x.status })).join('')}
          ${weitere.map(d => vZeile(d.titel, 'zusätzlich', d)).join('')}</tbody></table>
        ${r.vertraege.some(x => !x.vorlage_id) ? '<p class="warnline small">Für eine Vertragsart gibt es keine aktive Vorlage. Bitte unter Vertragsvorlagen prüfen.</p>' : ''}
        <button type="button" class="btn sm primary" id="plVorb">${fehlend.length ? 'Fehlende Verträge vorbereiten' : 'Weiteren Vertrag vorbereiten'}</button>
        <p class="muted small">Welche Verträge nötig sind, richtet sich nach der Shooting-Art und den Personen (Model, Mitarbeitende, Location-Eigentümer).</p></div>
      <div class="card"><h2>Ablauf und Zeitplan</h2><div id="plAblauf"></div><button type="button" class="btn sm" data-neu="ablauf">Programmpunkt hinzufügen</button></div>
      <div class="card"><h2>Motivliste</h2><div id="plMotive"></div><button type="button" class="btn sm" data-neu="motive">Motiv hinzufügen</button></div>
      <div class="card"><h2>Beteiligte Personen</h2><div id="plPers">${r.personen.map(p => `<div class="link-zeile"><div class="row-head"><b>${esc(p.name)}</b>
          <span class="badge plain">${esc(p.rolle || '')}</span>${p.minderjaehrig ? '<span class="badge warn">minderjährig</span>' : ''}</div>
          <span class="muted small">${[p.funktion, p.telefon, p.email].filter(Boolean).map(esc).join(' · ')}</span>
          <div class="btn-row"><button type="button" class="btn sm" data-person="${p.id}">Bearbeiten</button></div></div>`).join('')
          || '<p class="muted">Noch niemand eingetragen.</p>'}</div>
        ${r.personen.some(p => p.minderjaehrig) ? '<p class="warnline small">Bei Minderjährigen unterschreiben die Erziehungsberechtigten mit.</p>' : ''}
        <button type="button" class="btn sm" id="plPNeu">Person hinzufügen</button></div>
      <div class="card"><h2>Packliste</h2><div id="plPack"></div>
        <div class="btn-row"><button type="button" class="btn sm" data-neu="packliste">Eintrag hinzufügen</button>
          <button type="button" class="btn sm" id="plPackV">Aus Vorlage füllen</button></div></div>
    </div>`;

  // Listen: der Stand liegt in plan, jede Änderung schreibt verzögert zurück
  const boxen = { ablauf: '#plAblauf', motive: '#plMotive', packliste: '#plPack' };
  const zeichnen = k => { $(boxen[k]).innerHTML = plZeilen(plan[k], k === 'ablauf') || '<p class="muted small">Noch leer.</p>'; };
  Object.keys(boxen).forEach(zeichnen);
  let timer;
  const speichern = async () => {
    clearTimeout(timer);
    timer = null;
    try {
      await api('planung/' + aid, 'PUT', { art: $('#pl_art').value, treffpunkt: $('#pl_treff').value, notizen: $('#pl_notiz').value,
        ablauf: plan.ablauf, motive: plan.motive, packliste: plan.packliste });
      $('#plStand').textContent = 'Gespeichert ' + new Date().toTimeString().slice(0, 5) + ' Uhr';
    } catch (e) { toast(e.message); }
  };
  const bald = () => { clearTimeout(timer); $('#plStand').textContent = 'Wird gespeichert ...'; timer = setTimeout(speichern, 800); };
  const vorher = async () => { if (timer) await speichern(); };   // vor Dialogen und Seitenwechsel nichts verlieren
  window.addEventListener('hashchange', vorher, { once: true });
  for (const k of Object.keys(boxen)) {
    const box = $(boxen[k]);
    box.addEventListener('input', (ev) => {
      const z = ev.target.closest('.pl-zeile');
      if (!z) return;
      const key = ev.target.dataset.k;
      plan[k][z.dataset.i][key] = key === 'erledigt' ? ev.target.checked : ev.target.value;
      bald();
    });
    box.addEventListener('click', (ev) => {
      const i = ev.target.dataset.weg;
      if (i === undefined) return;
      plan[k].splice(Number(i), 1);
      zeichnen(k);
      bald();
    });
  }
  view.addEventListener('click', (ev) => {
    const k = ev.target.dataset.neu;
    if (!k) return;
    plan[k].push(k === 'ablauf' ? { zeit: '', text: '' } : { text: '', erledigt: false });
    zeichnen(k);
    $(boxen[k] + ' .pl-zeile:last-child input[data-k="text"]').focus();
  });
  ['pl_treff', 'pl_notiz'].forEach(x => $('#' + x).addEventListener('input', bald));
  $('#pl_art').addEventListener('change', async () => { await speichern(); router(); });   // andere Art, andere Verträge
  $('#plPackV').addEventListener('click', () => {
    const da = new Set(plan.packliste.map(x => x.text.toLowerCase()));
    const neu = (pl.listen[$('#pl_art').value] || []).filter(t => !da.has(t.toLowerCase()));
    if (!neu.length) return toast('Alles aus der Vorlage steht schon auf der Liste.');
    plan.packliste.push(...neu.map(text => ({ text, erledigt: false })));
    zeichnen('packliste');
    bald();
  });

  const personFelder = [
    { key: 'name', label: 'Name', required: true },
    { key: 'rolle', label: 'Rolle', type: 'select', options: r.rollen.map(x => [x, x]), def: 'Model' },
    { key: 'funktion', label: 'Abteilung / Funktion' },
    { key: 'telefon', label: 'Telefon', type: 'tel' },
    { key: 'email', label: 'E-Mail', type: 'email' },
    { key: 'minderjaehrig', label: 'Minderjährig', type: 'check' },
    { key: 'notizen', label: 'Notizen', type: 'textarea', full: true },
  ];
  $('#plPNeu').addEventListener('click', async () => { await vorher(); editRecord('shooting_personen', 'Person hinzufügen', personFelder, {}, { fix: { auftrag_id: aid } }); });
  $('#plPers').addEventListener('click', async (ev) => {
    const pid = ev.target.dataset.person;
    if (!pid) return;
    await vorher();
    editRecord('shooting_personen', 'Person bearbeiten', personFelder, byId(r.personen, pid),
      { extra: '<p class="muted small">Löschen nimmt noch nicht unterschriebene Verträge dieser Person mit.</p>' });
  });
  $('#plVorb').addEventListener('click', async () => { await vorher(); vertraegeVorbereiten(a, fehlend, vorlagen.filter(v => v.aktiv !== 0), r.personen); });
};

/* Auswahl der Verträge: die nötigen sind angehakt, dazu auf Wunsch eine weitere Vorlage (für den Kunden oder eine Person) */
function vertraegeVorbereiten(a, fehlend, vorlagen, personen) {
  const dlg = $('#modal');
  dlg.innerHTML = `<form class="modal-box"><h2>Verträge vorbereiten</h2>
    ${fehlend.length ? fehlend.map((x, i) => `<label class="check"><input type="checkbox" name="v${i}"${x.vorlage_id ? ' checked' : ' disabled'}>
      ${esc(x.vorlage_name || x.art)}${x.person_name ? ' für ' + esc(x.person_name) : ''}${x.vorlage_id ? '' : ' <span class="muted small">(keine Vorlage)</span>'}</label>`).join('')
      : '<p class="muted">Alle nötigen Verträge sind schon vorbereitet.</p>'}
    <div class="form-grid"><div class="field"><label for="vv_extra">Zusätzlich</label><select class="input" id="vv_extra"><option value="">keine weitere Vorlage</option>
      ${vorlagen.map(v => `<option value="${v.id}">${esc(v.name)}</option>`).join('')}</select></div>
      <div class="field"><label for="vv_person">für</label><select class="input" id="vv_person"><option value="">den Kunden</option>
      ${personen.map(p => `<option value="${p.id}">${esc(p.name)}</option>`).join('')}</select></div></div>
    <p class="muted small">Die Verträge entstehen als Entwurf, vorausgefüllt aus Auftrag, Kunde und Person. Unterschrieben wird danach im Vertrag.</p>
    <div class="modal-foot"><span></span><span class="btn-row"><button type="button" class="btn" id="vv_zu">Abbrechen</button>
      <button class="btn primary">Vorbereiten</button></span></div></form>`;
  $('#vv_zu').addEventListener('click', () => dlg.close());
  $('form', dlg).addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const f = ev.target;
    const auswahl = fehlend.filter((x, i) => f.elements['v' + i]?.checked).map(x => ({ vorlage_id: x.vorlage_id, person_id: x.person_id }));
    const extra = Number($('#vv_extra').value);
    if (!auswahl.length && !extra) return toast('Bitte mindestens einen Vertrag auswählen.');
    try {
      if (auswahl.length) await api(`planung/${a.id}/vertraege`, 'POST', { auswahl });
      if (extra) {
        const pid = Number($('#vv_person').value) || null;
        const p = byId(personen, pid);
        await api('vertragsdokumente', 'POST', { vorlage_id: extra, kunde_id: a.kunde_id, auftrag_id: a.id, person_id: pid,
          titel: p ? `${byId(vorlagen, extra).name}: ${p.name}` : null });
      }
      dlg.close();
      toast('Verträge vorbereitet');
      router();
    } catch (e) { toast(e.message); }
  });
  dlg.showModal();
}

/* Kurzfassung auf der Auftragsseite */
async function planungKarte(box, a) {
  try {
    const r = await api('planung/' + a.id);
    const n = r.vertraege.length, da = r.vertraege.filter(x => x.doc_id).length, fertig = r.vertraege.filter(x => x.status === 'Unterschrieben').length;
    box.innerHTML = `<h2>Shooting-Planung</h2><p><b>${esc(r.plan.art)}</b>${r.plan.treffpunkt ? ' · Treffpunkt ' + esc(r.plan.treffpunkt) : ''}</p>
      <p class="small">${r.plan.ablauf.length} Programmpunkte · ${r.plan.motive.length} Motive · ${r.personen.length} Personen ·
        Packliste ${r.plan.packliste.filter(x => x.erledigt).length} von ${r.plan.packliste.length}</p>
      <p class="small">Verträge: ${da} von ${n} vorbereitet, ${fertig} unterschrieben
        ${da < n ? '<span class="badge bad">fehlen noch</span>' : n ? '<span class="badge ok">vollständig</span>' : ''}</p>
      <a class="btn sm primary" href="#/planung/${a.id}">Planung öffnen</a>`;
  } catch (e) { box.innerHTML = `<h2>Shooting-Planung</h2><p class="muted">${esc(e.message)}</p>`; }
}

/* Einstellungen: Packlisten-Vorlagen je Shooting-Art, ein Eintrag je Zeile */
async function packlistenKarte(box) {
  const r = await api('packlisten');
  box.innerHTML = `<h2>Packlisten-Vorlagen</h2><form><div class="field"><label for="pk_art">Shooting-Art</label>
    <select class="input" id="pk_art">${r.arten.map(x => `<option>${esc(x)}</option>`).join('')}</select></div>
    <div class="field"><label for="pk_text">Ein Eintrag je Zeile</label><textarea class="input" id="pk_text" rows="8"></textarea></div>
    <button class="btn primary">Speichern</button></form>`;
  const fuellen = () => { $('#pk_text', box).value = (r.listen[$('#pk_art', box).value] || []).join('\n'); };
  $('#pk_art', box).addEventListener('change', fuellen);
  fuellen();
  $('form', box).addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const art = $('#pk_art', box).value;
    try {
      r.listen = (await api('packlisten', 'PUT', { [art]: $('#pk_text', box).value.split('\n') })).listen;
      fuellen();
      toast('Packliste gespeichert');
    } catch (e) { toast(e.message); }
  });
}


/* ---------- Notizen als Kacheln (wie im Hub): Ideen, Locations, Ausrüstung ... ---------- */
let notizSuche = '';
App.pages.notizen = async (view) => {
  const notizen = await api('notizen');
  const felder = [
    { key: 'titel', label: 'Titel', required: true, full: true },
    { key: 'text', label: 'Notiz', type: 'textarea', full: true },
    { key: 'angeheftet', label: 'Oben anheften', type: 'check' },
  ];
  view.innerHTML = head('Notizen', 'Ideen, Locations, Ausrüstungswünsche und alles andere')
    + `<div class="toolbar"><button class="btn primary" id="ntNeu">Notiz anlegen</button>
      <input class="input" id="ntSuche" placeholder="Suchen" aria-label="Notizen durchsuchen" value="${esc(notizSuche)}"></div><div class="note-grid" id="ntGrid"></div>`;
  const zeichnen = () => {
    const t = notizSuche.toLowerCase();
    const liste = notizen.filter(n => !t || (n.titel + ' ' + (n.text || '')).toLowerCase().includes(t));
    $('#ntGrid').innerHTML = liste.map(n => `<button type="button" class="card note-card" data-nt="${n.id}">
      <h3>${n.angeheftet ? '<span class="badge plain">oben</span> ' : ''}${esc(n.titel)}</h3>
      <div class="note-prev">${esc(n.text || '')}</div><div class="note-meta">${datum(n.geaendert_am || n.erstellt_am)}</div></button>`).join('')
      || `<p class="muted">${notizen.length ? 'Keine Notiz passt zur Suche.' : 'Noch keine Notizen.'}</p>`;
  };
  zeichnen();
  $('#ntSuche').addEventListener('input', (ev) => { notizSuche = ev.target.value.trim(); zeichnen(); });
  // Textfeld im Dialog größer, damit längere Notizen bequem bleiben
  const groesser = (form) => { form.elements.text.rows = 14; };
  $('#ntNeu').addEventListener('click', () => editRecord('notizen', 'Notiz anlegen', felder, {}, { bind: groesser }));
  $('#ntGrid').addEventListener('click', (ev) => {
    const id = ev.target.closest('[data-nt]')?.dataset.nt;
    if (id) editRecord('notizen', 'Notiz bearbeiten', felder, byId(notizen, id), { bind: groesser });
  });
};

/* ---------- Rechnung per Mail: Finom-Link, Standardtext, auf Wunsch Galerie-Link; Versand über das Postfach (Signatur, Gesendet) ---------- */
const VORLAGE_RECHNUNG = 'Rechnung per Mail';
async function rechnungSenden(vor = {}) {
  const [konten, kunden, kontakte, auftraege, links, vorlagen] = await Promise.all([api('postfach/konten'), api('kunden'), api('kontakte'), api('auftraege'),
    api('lieferlinks'), api('vorlagen')]);
  const bereit = konten.filter(k => k.bereit);
  if (!bereit.length) return toast('Bitte zuerst unter Einstellungen ein Mailkonto mit Passwort einrichten.');
  const dlg = $('#modal');
  const vorlage = vorlagen.find(v => v.name === VORLAGE_RECHNUNG) || vorlagen[0];
  dlg.innerHTML = `<form class="modal-box" id="rsForm"><h2>Rechnung senden</h2>
    <div class="form-grid">
      <div class="field"><label for="rs_konto">Absender</label><select class="input" id="rs_konto">${bereit.map(k => `<option value="${k.id}">${esc(k.adresse)}</option>`).join('')}</select></div>
      <div class="field"><label for="rs_kunde">Kunde</label><select class="input" id="rs_kunde" required><option value="">bitte wählen</option>
        ${kunden.filter(k => !k.archiviert || k.id === vor.kunde_id).map(k => `<option value="${k.id}"${k.id === vor.kunde_id ? ' selected' : ''}>${esc(k.name)}</option>`).join('')}</select></div>
      <div class="field"><label for="rs_auftrag">Auftrag (optional)</label><select class="input" id="rs_auftrag"></select></div>
      <div class="field"><label for="rs_an">An</label><input class="input" id="rs_an" type="email" multiple required placeholder="name@beispiel.de"></div>
      <div class="field full"><label for="rs_finom">Link zur Rechnung (Finom)</label><input class="input" id="rs_finom" type="url" required placeholder="https://..."></div>
      <div class="field full"><label class="check"><input type="checkbox" id="rs_galerie_an"> Link zu den Bildern hinzufügen</label></div>
      <div class="field full hidden" id="rs_galerie_feld"><label for="rs_galerie">Link zu den Bildern</label><select class="input" id="rs_galerie_wahl"></select>
        <input class="input" id="rs_galerie" type="url" placeholder="https://... (oder oben einen Galerie-Link wählen)"></div>
      ${vorlagen.length > 1 ? `<div class="field"><label for="rs_vorlage">Textvorlage</label><select class="input" id="rs_vorlage">${vorlagen.map(v =>
        `<option value="${v.id}"${v.id === vorlage?.id ? ' selected' : ''}>${esc(v.name)}</option>`).join('')}</select></div>` : ''}
      <div class="field full"><label for="rs_betreff">Betreff</label><input class="input" id="rs_betreff" maxlength="250" required></div>
      <div class="field full"><label for="rs_text">Text</label><textarea class="input" id="rs_text" rows="10" required></textarea>
        <small class="muted">Der Text füllt sich aus der Vorlage "${esc(VORLAGE_RECHNUNG)}" (änderbar unter Bildauslieferung, Vorlagen). Deine Signatur kommt automatisch dazu.</small></div>
    </div>
    <div class="modal-foot"><span></span><span class="btn-row"><button type="button" class="btn" id="rsZu">Abbrechen</button><button class="btn primary" id="rsSend">Senden</button></span></div></form>`;
  const el = id => $('#' + id, dlg);
  let vonHand = false;   // hat Silas den Text selbst geändert, wird er nicht mehr überschrieben
  const kunde = () => byId(kunden, el('rs_kunde').value);
  const auftrag = () => byId(auftraege, el('rs_auftrag').value);
  const anrede = (k) => {
    if (!k) return '';
    const c = kontakte.find(x => x.kunde_id === k.id && !x.anonymisiert);
    return k.typ === 'Einzelperson' ? (k.vorname || k.name) : (k.ansprechpartner || c?.name || k.name);
  };
  const fuellen = () => {
    const k = kunde(), a = auftrag();
    const v = byId(vorlagen, el('rs_vorlage')?.value) || vorlage;
    const galerie = el('rs_galerie_an').checked ? el('rs_galerie').value.trim() : '';
    const w = { name: anrede(k), rechnung: el('rs_finom').value.trim(), anlass: a?.begegnung || '', datum: a ? datum(a.datum) : '', galerie,
      spiel: a?.begegnung || '', link: galerie };
    // Ohne Galerie-Link fällt der ganze Absatz mit {galerie} weg, sonst nur Zeilen mit leerem Platzhalter (zum Beispiel ohne Auftrag)
    const leer = z => (z.match(/\{(\w+)\}/g) || []).some(m => m.slice(1, -1) in w && !w[m.slice(1, -1)]);
    const text = (v?.text || 'Hallo {name},\n\ndeine Rechnung findest du hier:\n{rechnung}').replace(/\r\n/g, '\n').split(/\n\s*\n/)
      .filter(abs => galerie || !abs.includes('{galerie}'))
      .map(abs => abs.split('\n').filter(z => !leer(z)).join('\n')).filter(abs => abs.trim())
      .map((abs, i, alle) => i && alle[i - 1].trimEnd().endsWith(',') ? abs.charAt(0).toLowerCase() + abs.slice(1) : abs)   // nach "Moin zusammen," klein weiter
      .join('\n\n').replace(/\{(\w+)\}/g, (m, x) => x in w ? w[x] : m);
    if (!vonHand) el('rs_text').value = text;
    if (!el('rs_betreff').dataset.vonHand) {
      const auftragText = a ? [a.begegnung || 'Auftrag', a.datum ? 'am ' + datum(a.datum) : '', a.ort ? 'in ' + a.ort : ''].filter(Boolean).join(' ') : '';
      el('rs_betreff').value = 'Rechnung' + (auftragText ? ': ' + auftragText : '');
    }
  };
  const kundeGewaehlt = () => {
    const k = kunde();
    const eigene = auftraege.filter(a => k && a.kunde_id === k.id).sort((x, y) => (y.datum || '').localeCompare(x.datum || ''));
    el('rs_auftrag').innerHTML = '<option value="">ohne</option>' + eigene.map(a => `<option value="${a.id}"${a.id === vor.auftrag_id ? ' selected' : ''}>${datum(a.datum)} ${esc(a.begegnung || '')}</option>`).join('');
    const c = kontakte.find(x => k && x.kunde_id === k.id && x.email && !x.anonymisiert);
    el('rs_an').value = k ? (k.email || c?.email || '') : '';
    auftragGewaehlt();
  };
  const auftragGewaehlt = () => {
    const k = kunde(), a = auftrag();
    const ids = a ? [a.id] : auftraege.filter(x => k && x.kunde_id === k.id).map(x => x.id);
    const passend = links.filter(l => ids.includes(l.auftrag_id));
    el('rs_galerie_wahl').innerHTML = `<option value="">${passend.length ? 'Galerie-Link wählen' : 'kein Galerie-Link zum Auftrag hinterlegt'}</option>`
      + passend.map(l => `<option value="${esc(l.url)}">${esc(l.typ)}: ${esc(l.url)}</option>`).join('');
    if (passend.length === 1 && !el('rs_galerie').value) el('rs_galerie').value = passend[0].url;
    fuellen();
  };
  el('rs_kunde').addEventListener('change', kundeGewaehlt);
  el('rs_auftrag').addEventListener('change', auftragGewaehlt);
  el('rs_galerie_wahl').addEventListener('change', (ev) => { if (ev.target.value) el('rs_galerie').value = ev.target.value; fuellen(); });
  el('rs_galerie_an').addEventListener('change', (ev) => { el('rs_galerie_feld').classList.toggle('hidden', !ev.target.checked); el('rs_galerie').required = ev.target.checked; fuellen(); });
  ['rs_finom', 'rs_galerie'].forEach(id => el(id).addEventListener('input', fuellen));
  el('rs_vorlage')?.addEventListener('change', () => { vonHand = false; fuellen(); });
  el('rs_text').addEventListener('input', () => { vonHand = true; });
  el('rs_betreff').addEventListener('input', (ev) => { ev.target.dataset.vonHand = '1'; });
  el('rsZu').addEventListener('click', () => dlg.close());
  kundeGewaehlt();
  $('#rsForm').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    if (!/^https:\/\/\S+$/.test(el('rs_finom').value.trim())) return toast('Der Rechnungslink muss mit https:// beginnen.');
    if (!el('rs_text').value.includes(el('rs_finom').value.trim()) && !confirm('Der Rechnungslink steht nicht im Text. Trotzdem senden?')) return;
    const btn = el('rsSend'); btn.disabled = true; btn.textContent = 'Wird gesendet ...';
    try {
      const konto = Number(el('rs_konto').value);
      const r = await api('postfach/send', 'POST', { konto, von: konto, to: el('rs_an').value, cc: '', subject: el('rs_betreff').value, body: el('rs_text').value, signature: true });
      dlg.close();
      toast(r.note || `Rechnung an ${el('rs_an').value} gesendet`);
    } catch (e) { toast(e.message); btn.disabled = false; btn.textContent = 'Senden'; }
  });
  dlg.showModal();
}


/* ---------- Fehler-Übersicht: die letzten 100 Serverfehler seit dem Start (nur im Speicher, ohne Formularinhalte) ---------- */
App.pages.fehler = async (view) => {
  const r = await api('fehler');
  const zeit = z => `${datum(z)} ${String(z || '').slice(11, 19)}`;
  view.innerHTML = head('Fehler', `Seit dem letzten Start am ${zeit(r.seit)}. Nach einem Neustart oder Update ist die Liste leer.`)
    + `<div class="toolbar"><button class="btn" id="feNeu">Aktualisieren</button>${r.fehler.length ? '<button class="btn danger" id="feLeer">Liste leeren</button>' : ''}</div>
    <div class="card">${r.fehler.length ? `<table class="tbl karten proto"><thead><tr><th>Zeit</th><th>Wo</th><th>Fehler</th></tr></thead><tbody>
      ${r.fehler.map(f => `<tr><td class="k-datum nowrap">${zeit(f.zeit)}</td>
        <td class="k-titel"><b>${esc(f.methode ? f.methode + ' ' + f.pfad : f.quelle)}</b>${f.konto ? `<br><span class="muted small">${esc(f.konto)}</span>` : ''}</td>
        <td class="k-rest"><code class="small">${esc(f.fehler)}</code><br><span class="muted small">${esc(f.stelle)}</span></td></tr>`).join('')}</tbody></table>`
      : '<p class="muted">Keine Fehler seit dem letzten Start.</p>'}
      <p class="muted small">Gespeichert werden nur Zeit, Adresse ohne Parameter, Fehlerart und Code-Stelle, nie Eingaben. Die vollständigen Angaben stehen im Server-Log.</p></div>`;
  $('#feNeu').addEventListener('click', () => router());
  $('#feLeer')?.addEventListener('click', async () => {
    if (!confirm('Fehlerliste leeren?')) return;
    try { await api('fehler', 'DELETE'); toast('Liste geleert'); router(); } catch (e) { toast(e.message); }
  });
};


/* Tablet entsperren: nur mit dem Code aus der Authenticator-App (ohne Zwei-Faktor: Passwort). Der Server zählt Fehlversuche wie beim Login. */
function tabletEntsperren(ziel) {
  const dlg = $('#modal');
  const mitApp = App.me.twofa;
  dlg.innerHTML = `<form class="modal-box"><h2>Gerät entsperren</h2>
    <p class="muted small">Nur für den Fotografen. ${mitApp ? 'Code aus deiner Authenticator-App (oder ein Wiederherstellungscode).' : 'Dein Passwort.'}</p>
    <input type="text" autocomplete="username" value="${esc(App.me.username)}" hidden>
    <div class="field"><label for="te_code">${mitApp ? 'Code' : 'Passwort'}</label>
      <input class="input" id="te_code" ${mitApp ? 'inputmode="numeric" autocomplete="one-time-code" maxlength="20"' : 'type="password" autocomplete="current-password"'} required></div>
    <div class="modal-foot"><span></span><span class="btn-row"><button type="button" class="btn" id="teZu">Zurück zum Vertrag</button>
      <button class="btn primary">Entsperren</button></span></div></form>`;
  $('#teZu').addEventListener('click', () => dlg.close());
  $('form', dlg).addEventListener('submit', async (ev) => {
    ev.preventDefault();
    try {
      await api('tablet/entsperren', 'POST', { code: $('#te_code').value.trim() });
      App.me = (await api('me')).user;
      dlg.close();
      document.body.classList.remove('kiosk');
      toast('Gerät entsperrt');
      location.hash = ziel;
    } catch (e) { toast(e.message); $('#te_code').select(); }
  });
  dlg.showModal();
  $('#te_code').focus();
}
