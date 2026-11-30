/* Studio-Tool: Kernfunktionen (API, Router, Formatierung), Startseite und Sicherheit. Weitere Seiten: pages.js */

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const App = { me: null, pages: {} };

/* ---------- API ---------- */
async function api(path, method = 'GET', body) {
  const opt = { method, headers: { 'X-Studio': '1' } };
  if (body !== undefined) {
    opt.headers['Content-Type'] = 'application/json';
    opt.body = JSON.stringify(body);
  }
  const r = await fetch('/api/' + path, opt);
  if (r.status === 401) { location.href = '/login'; throw new Error('Nicht angemeldet'); }
  const data = await r.json().catch(() => null);
  if (!r.ok) throw new Error((data && data.error) || 'Fehler ' + r.status);
  return data;
}

/* ---------- Formatierung: Euro aus Cent, Datum TT.MM.JJJJ ---------- */
function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
function euro(cent) {
  const c = Math.round(Number(cent) || 0);
  const sign = c < 0 ? '-' : '';
  const abs = Math.abs(c);
  const e = Math.floor(abs / 100).toString().replace(/\B(?=(\d{3})+(?!\d))/g, '.');
  return `${sign}${e},${String(abs % 100).padStart(2, '0')} €`;
}
function datum(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || '');
  return m ? `${m[3]}.${m[2]}.${m[1]}` : '';
}
function toast(msg) {
  const t = $('#toast');
  // Ein offenes Fenster (dialog) liegt über allem: die Meldung muss hinein, sonst ist sie unsichtbar
  (document.querySelector('dialog[open]') || document.body).appendChild(t);
  t.textContent = msg;
  t.classList.remove('hidden');
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.add('hidden'), 3000);
}

/* ---------- Navigation ---------- */
const TITLES = {
  start: 'Start', auftraege: 'Aufträge und Spiele', kunden: 'Kunden', zahlungen: 'Zahlungen', lieferung: 'Bildauslieferung',
  vertraege: 'Verträge und Dokumente', mail: 'Mail', kalender: 'Kalender', aufgaben: 'Aufgaben', einstellungen: 'Einstellungen',
  sicherheit: 'Sicherheit', auftrag: 'Auftrag', vertrag: 'Vertrag', unterschreiben: 'Unterschreiben', vertragsvorlagen: 'Vertragsvorlagen', planung: 'Shooting-Planung', notizen: 'Notizen', fehler: 'Fehler', protokoll: 'Protokoll', ausgaben: 'Ausgaben und Steuer', fahrten: 'Fahrtenbuch',
};
const ICONS = {
  start: '<path d="M3 11l9-8 9 8"/><path d="M5 10v10h5v-6h4v6h5V10"/>',
  auftraege: '<rect x="3" y="7" width="18" height="13" rx="2"/><circle cx="12" cy="13.5" r="3.5"/><path d="M8 7l1.5-3h5L16 7"/>',
  mail: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 7l9 6 9-6"/>',
  kalender: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 9h18M8 3v4M16 3v4"/>',
  aufgaben: '<path d="M9 6h11M9 12h11M9 18h11"/><path d="M3.5 6l1.5 1.5L7.5 5M3.5 12l1.5 1.5 2.5-2.5M3.5 18l1.5 1.5 2.5-2.5"/>',
  mehr: '<path d="M4 7h16M4 12h16M4 17h16"/>',
  auto: '<circle cx="12" cy="12" r="8"/><path d="M12 4a8 8 0 0 1 0 16z" fill="currentColor"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>',
};
const TABS = ['start', 'auftraege', 'mail', 'kalender', 'aufgaben'];
const TAB_LABELS = { start: 'Start', auftraege: 'Aufträge', mail: 'Mail', kalender: 'Kalender', aufgaben: 'Aufgaben' };
const icon = k => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[k]}</svg>`;

function renderTabbar() {
  $('#tabbar').innerHTML = TABS.map(t => `<a href="#/${t === 'start' ? '' : t}" data-tab="${t}">${icon(t)}<span>${TAB_LABELS[t]}</span>${t === 'mail' ? '<span class="tab-badge hidden" data-mailbadge></span>' : ''}</a>`).join('')
    + `<button type="button" id="tabMore">${icon('mehr')}<span>Mehr</span></button>`;
  $('#tabMore').addEventListener('click', () => document.body.classList.toggle('nav-open'));
}

/* ---------- Darstellung: Automatisch, Hell, Dunkel (pro Gerät gemerkt, theme.js setzt sie vor dem ersten Bild) ---------- */
const THEME_KEY = 'studio_theme';
const THEMES = [['auto', 'Auto', 'Automatisch'], ['light', 'Hell', 'Hell'], ['dark', 'Dunkel', 'Dunkel']];
const THEME_ICON = { auto: 'auto', light: 'sun', dark: 'moon' };
function themeGet() { try { const t = localStorage.getItem(THEME_KEY); return t === 'light' || t === 'dark' ? t : 'auto'; } catch { return 'auto'; } }
function themeSet(t) {
  try { t === 'auto' ? localStorage.removeItem(THEME_KEY) : localStorage.setItem(THEME_KEY, t); } catch { /* ohne Speicher nur bis zum Neuladen */ }
  if (t === 'auto') delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = t;
  themeKnoepfe();
}
function themeKnoepfe() {
  const th = themeGet();
  $$('.theme-sw, .tn-theme').forEach(box => {
    const kurz = box.classList.contains('tn-theme');
    box.innerHTML = THEMES.map(([k, l, lang]) => `<button type="button" data-theme-set="${k}" class="${th === k ? 'on' : ''}" aria-pressed="${th === k}"
      title="${lang}"${kurz ? ` aria-label="${lang}"` : ''}>${icon(THEME_ICON[k])}${kurz ? '' : l}</button>`).join('');
  });
}
document.addEventListener('click', (ev) => { const b = ev.target.closest('[data-theme-set]'); if (b) themeSet(b.dataset.themeSet); });

/* ---------- Leiste oben ab Tablet (wie Hub 5.19): gebaut aus #nav, Gruppen als Aufklappmenüs ---------- */
function renderTopnav() {
  const bar = $('#topnav');
  const top = [], groups = [];
  let cur = null;
  for (const el of $('#nav').children) {
    if (el.classList.contains('nav-group')) { cur = { label: el.textContent.trim(), items: [] }; groups.push(cur); continue; }
    if (el.matches('a[data-page]')) (cur ? cur.items : top).push(el);
  }
  const badge = a => a.querySelector('[data-mailbadge]') ? ' <span class="tn-count hidden" data-mailbadge></span>' : '';
  const link = a => `<a href="${a.getAttribute('href')}" data-tp="${a.dataset.page}">${esc(a.firstChild.textContent.trim())}${badge(a)}</a>`;
  const name = App.me.display_name || App.me.username || '?';
  bar.innerHTML = `<a class="tn-brand" href="#/" aria-label="Start"><img src="/static/logo.png" alt="silasgrbwsk. Fotografie"></a>
    <nav class="tn-pills">${top.map(link).join('')}${groups.filter(g => g.items.length).map(g => `<div class="tn-dd">
      <button type="button" aria-haspopup="true" aria-expanded="false">${esc(g.label)}${g.items.some(a => a.querySelector('[data-mailbadge]')) ? ' <span class="tn-count hidden" data-mailbadge></span>' : ''}</button>
      <div class="tn-menu"><div class="tn-box">${g.items.map(link).join('')}</div></div></div>`).join('')}</nav>
    <div class="tn-tools"><div class="tn-theme" role="group" aria-label="Darstellung"></div>
      <div class="tn-dd tn-me"><button type="button" aria-haspopup="true" aria-expanded="false" title="${esc(name)}"><span class="tn-av">${esc(name.trim().charAt(0).toUpperCase())}</span></button>
        <div class="tn-menu"><div class="tn-box"><div class="tn-who"><b>${esc(name)}</b><span>${esc(App.me.username)}</span></div>
          <a href="#/sicherheit" data-tp="sicherheit">Sicherheit</a><button type="button" id="tnLogout">Abmelden</button>
          <span class="tn-ver">${esc(App.version ? 'Version ' + App.version : '')}</span></div></div></div></div>`;
  $$('.tn-dd > button', bar).forEach(b => b.addEventListener('click', (e) => {   // Klick (auch Touch und Tastatur) öffnet, zweites Mal oder daneben schließt
    e.stopPropagation();
    const dd = b.parentElement, open = !dd.classList.contains('open');
    closeTopnav();
    dd.classList.toggle('open', open);
    b.setAttribute('aria-expanded', String(open));
  }));
  $('#tnLogout').addEventListener('click', abmelden);
  themeKnoepfe();
}
function closeTopnav() { $$('#topnav .tn-dd.open').forEach(x => { x.classList.remove('open'); x.firstElementChild.setAttribute('aria-expanded', 'false'); }); }
document.addEventListener('click', (e) => { if (!e.target.closest('#topnav .tn-dd')) closeTopnav(); });
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeTopnav(); });
function markTopnav(navPage) {
  $$('#topnav [data-tp]').forEach(a => a.classList.toggle('on', a.dataset.tp === navPage));
  $$('#topnav .tn-dd:not(.tn-me)').forEach(dd => dd.classList.toggle('on', !!dd.querySelector(`[data-tp="${navPage}"]`)));
  closeTopnav();
}
async function abmelden() {
  await fetch('/auth/logout', { method: 'POST', headers: { 'X-Studio': '1' } });
  location.href = '/login';
}

let aktuelleSeite = '';
// Ausgeblendet auf Wunsch von Silas: keine Einnahmen, Zahlungen, Ausgaben und kein Fahrtenbuch im Tool (Daten und Server bleiben,
// zum Wiedereinschalten Seite hier entfernen und den Menüeintrag in index.html zurückholen)
const AUSGEBLENDET = ['zahlungen', 'ausgaben', 'fahrten'];
async function router() {
  App.vorher = aktuelleSeite;   // für "Abbrechen": zurück dorthin, woher man kam
  aktuelleSeite = location.hash || '#/';
  const [name, ...rest] = location.hash.replace(/^#\/?/, '').split('/');
  const page = App.pages[name] && !AUSGEBLENDET.includes(name) ? name : 'start';
  const navPage = ['auftrag', 'planung'].includes(page) ? 'auftraege' : ['vertrag', 'unterschreiben', 'vertragsvorlagen'].includes(page) ? 'vertraege' : page;
  if (page !== 'unterschreiben') document.body.classList.remove('kiosk');
  // Zwei-Faktor ist Pflicht, aber noch nicht eingerichtet: nur die Seite Sicherheit
  if (App.me.must_2fa && page !== 'sicherheit') { location.hash = '#/sicherheit'; return; }
  // Tablet-Modus: der Server lässt nur diesen einen Vertrag zu, die Oberfläche bleibt auf seiner Seite
  if (App.me.nur_vertrag && !(page === 'unterschreiben' && Number(rest[0]) === App.me.nur_vertrag)) { location.hash = '#/unterschreiben/' + App.me.nur_vertrag; return; }
  document.body.classList.remove('nav-open');
  $$('#nav a').forEach(a => a.classList.toggle('active', a.dataset.page === navPage));
  $$('#tabbar [data-tab]').forEach(a => a.classList.toggle('active', a.dataset.tab === navPage));
  markTopnav(navPage);
  $('#topTitle').textContent = TITLES[page];
  document.title = TITLES[page] + ' · Studio-Tool';
  const view = $('#view');
  view.innerHTML = '<p class="muted">Lädt ...</p>';
  try {
    await App.pages[page](view, ...rest);
  } catch (e) {
    view.innerHTML = `<div class="card"><b>Fehler</b><p>${esc(e.message)}</p></div>`;
  }
  $('#main').scrollTop = 0;
}

function head(title, sub) {
  return `<div class="page-head"><h1>${esc(title)}${sub ? `<small>${esc(sub)}</small>` : ''}</h1></div>`;
}

/* Seiten, die in späteren Phasen gebaut werden */
const LATER = {
};
Object.entries(LATER).forEach(([key, [phase, text]]) => {
  App.pages[key] = async (view) => {
    view.innerHTML = head(TITLES[key]) + `<div class="card empty"><span class="badge">Phase ${phase}</span><p>${esc(text)}</p>
      <p class="muted small">Dieser Bereich wird in Phase ${phase} gebaut.</p></div>`;
  };
});

/* ---------- Sicherheit: Zwei-Faktor-Anmeldung (wie im Hub) ---------- */
App.pages.sicherheit = async (view) => {
  view.innerHTML = head('Sicherheit', 'Anmeldung mit Passwort und Code aus der App') + '<div class="card" id="tfCard"></div><div class="card" id="geraeteCard"></div>'
    + `<div class="card" id="pwCard"><h2>Passwort ändern</h2><form id="pwForm">
      <input type="text" autocomplete="username" value="${esc(App.me.username)}" hidden>
      <div class="field"><label for="pw_alt">Aktuelles Passwort</label><input class="input" type="password" id="pw_alt" autocomplete="current-password" required></div>
      <div class="field"><label for="pw_neu">Neues Passwort (mindestens 10 Zeichen)</label><input class="input" type="password" id="pw_neu" autocomplete="new-password" minlength="10" required></div>
      <div class="field"><label for="pw_neu2">Neues Passwort wiederholen</label><input class="input" type="password" id="pw_neu2" autocomplete="new-password" minlength="10" required></div>
      <button class="btn">Passwort ändern</button>
      <p class="muted small">Andere Geräte werden dabei abgemeldet.</p></form></div>`;
  $('#pwForm').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    if ($('#pw_neu').value !== $('#pw_neu2').value) return toast('Die neuen Passwörter stimmen nicht überein.');
    try {
      await api('me/passwort', 'POST', { alt: $('#pw_alt').value, neu: $('#pw_neu').value });
      ev.target.reset();
      toast('Passwort geändert');
    } catch (e) { toast(e.message); }
  });
  geraeteKarte($('#geraeteCard'));
  await twofaCard($('#tfCard'));
};

/* Angemeldete Geräte: wo das Konto angemeldet ist, einzeln oder alle anderen abmelden */
async function geraeteKarte(box) {
  const liste = await api('geraete');
  const zeit = z => z ? `${datum(z)} ${String(z).slice(11, 16)} Uhr` : 'unbekannt';
  box.innerHTML = `<h2>Angemeldete Geräte</h2>
    <p class="muted small">Ohne Nutzung bleibt ein Gerät 7 Tage angemeldet, längstens 30 Tage. Fremdes Gerät in der Liste? Abmelden und das Passwort ändern.</p>
    <ul class="kontakte">${liste.map(g => `<li><b>${esc(g.geraet)}</b>${g.dieses ? ' <span class="badge ok">dieses Gerät</span>' : ''}${g.tablet ? ' <span class="badge warn">Tablet-Modus</span>' : ''}
      <br><span class="muted small">IP ${esc(g.ip)} · zuletzt ${zeit(g.zuletzt)} · angemeldet seit ${zeit(g.seit)}</span>
      ${g.dieses ? '' : `<div class="btn-row"><button type="button" class="btn sm" data-geraet="${esc(g.id)}">Abmelden</button></div>`}</li>`).join('')}</ul>
    ${liste.length > 1 ? '<button type="button" class="btn sm danger" id="geraeteAlle">Alle anderen abmelden</button>' : ''}`;
  box.onclick = async (ev) => {
    const id = ev.target.closest('[data-geraet]')?.dataset.geraet;
    try {
      if (id && confirm('Dieses Gerät abmelden?')) { await api('geraete/' + id, 'DELETE'); toast('Abgemeldet'); geraeteKarte(box); }
      if (ev.target.id === 'geraeteAlle' && confirm('Alle anderen Geräte abmelden?')) { await api('geraete/andere', 'POST', {}); toast('Alle anderen abgemeldet'); geraeteKarte(box); }
    } catch (e) { toast(e.message); }
  };
}

/* Fenster für den Code aus der Authenticator-App (ohne Zwei-Faktor: Passwort). senden(code) prüft beim Server;
   ein Fehler bleibt im Fenster stehen, damit man es erneut versuchen kann. */
function codeDialog(titel, hinweis, knopf, senden, abbruchText = 'Abbrechen') {
  const dlg = $('#modal');
  const mitApp = App.me.twofa;
  dlg.innerHTML = `<form class="modal-box"><h2>${esc(titel)}</h2>
    <p class="muted small">${esc(hinweis)} ${mitApp ? 'Code aus deiner Authenticator-App (oder ein Wiederherstellungscode).' : 'Dein Passwort.'}</p>
    <input type="text" autocomplete="username" value="${esc(App.me.username)}" hidden>
    <div class="field"><label for="cd_code">${mitApp ? 'Code' : 'Passwort'}</label>
      <input class="input" id="cd_code" ${mitApp ? 'inputmode="numeric" autocomplete="one-time-code" maxlength="20"' : 'type="password" autocomplete="current-password"'} required></div>
    <div class="modal-foot"><span></span><span class="btn-row"><button type="button" class="btn" id="cdZu">${esc(abbruchText)}</button>
      <button class="btn primary">${esc(knopf)}</button></span></div></form>`;
  $('#cdZu').addEventListener('click', () => dlg.close());
  $('form', dlg).addEventListener('submit', async (ev) => {
    ev.preventDefault();
    try { await senden($('#cd_code').value.trim()); dlg.close(); } catch (e) { toast(e.message); $('#cd_code').select(); }
  });
  dlg.showModal();
  $('#cd_code').focus();
}

/* Exporte (CSV, Belege-ZIP) nur nach erneuter Bestätigung: einmaliger Schein, 2 Minuten gültig */
document.addEventListener('click', (ev) => {
  const a = ev.target.closest('a[href^="/api/export/"], a[href^="/api/umsatz/csv"]');
  if (!a) return;
  ev.preventDefault();
  const url = a.getAttribute('href');
  codeDialog('Download bestätigen', 'Exporte enthalten Geschäftsdaten.', 'Herunterladen', async (code) => {
    const r = await api('reauth', 'POST', { zweck: 'export', code });
    location.href = url + (url.includes('?') ? '&' : '?') + 'ticket=' + encodeURIComponent(r.ticket);
  });
}, true);

function pwField() {
  return `<input type="text" autocomplete="username" value="${esc(App.me.username)}" hidden>
    <div class="field"><label for="tf_pw">Dein Passwort zur Bestätigung</label>
    <input class="input" type="password" id="tf_pw" autocomplete="current-password"></div>`;
}

async function copyText(text) {
  try { await navigator.clipboard.writeText(text); toast('Kopiert'); } catch (e) { toast('Kopieren nicht möglich, bitte von Hand markieren'); }
}

async function twofaCard(box) {
  const st = await api('me/2fa');
  const showCodes = codes => {
    box.innerHTML = `<h2>Wiederherstellungscodes</h2>
      <p class="warnline">Speichere diese Codes jetzt, zum Beispiel im Passwort-Manager oder ausgedruckt. Sie werden nur dieses eine Mal angezeigt.
        Jeder Code funktioniert genau einmal, falls du dein Handy nicht zur Hand hast.</p>
      <pre class="codes">${codes.map(esc).join('\n')}</pre>
      <div class="btn-row"><button class="btn" id="tf_copy">Codes kopieren</button><button class="btn primary" id="tf_done">Gespeichert, weiter</button></div>`;
    $('#tf_copy', box).addEventListener('click', () => copyText(codes.join('\n')));
    $('#tf_done', box).addEventListener('click', async () => {
      App.me = (await api('me')).user;
      if (location.hash === '#/sicherheit') twofaCard(box); else location.hash = '#/sicherheit';
    });
  };
  if (!st.enabled) {
    box.innerHTML = `<h2>Zwei-Faktor-Anmeldung</h2>
      ${st.required ? '<p class="warnline"><b>Die Zwei-Faktor-Anmeldung ist Pflicht.</b> Bis sie eingerichtet ist, ist nur diese Seite erreichbar.</p>' : ''}
      <p class="muted">Schützt das Studio-Tool, auch wenn jemand dein Passwort kennt: Bei der Anmeldung kommt zusätzlich ein Code aus einer
        Authenticator-App dazu, zum Beispiel die Passwörter-App am iPhone, Google Authenticator, Microsoft Authenticator oder 2FAS.</p>
      <form id="tf_form">${pwField()}<button class="btn primary">Einrichten</button></form>`;
    $('#tf_form', box).addEventListener('submit', async (ev) => {
      ev.preventDefault();
      let s;
      try { s = await api('me/2fa/setup', 'POST', { password: $('#tf_pw', box).value }); } catch (e) { return toast(e.message); }
      const qr = window.qrSvg ? window.qrSvg(s.uri, 220) : null;
      const grouped = s.secret.match(/.{1,4}/g).join(' ');
      box.innerHTML = `<h2>Zwei-Faktor-Anmeldung einrichten</h2>
        <ol class="steps">
          <li>Authenticator-App auf dem Handy öffnen.</li>
          ${qr ? `<li>In der App "QR-Code scannen" wählen und diesen Code scannen:<div class="qr">${qr}</div>
            <span class="muted small">Der QR-Code entsteht hier im Browser und enthält deinen geheimen Schlüssel. Nicht abfotografieren oder weitergeben.</span></li>` : ''}
          <li>${qr ? 'Oder direkt am iPhone' : 'Am Handy'}: <a class="btn sm" href="${esc(s.uri)}">In der App öffnen</a><br>
            Sonst in der App "Schlüssel eingeben" wählen:<br>
            Konto: <b>${esc(s.issuer)} (${esc(s.account)})</b><br>
            Schlüssel: <code class="secret">${esc(grouped)}</code> <button type="button" class="btn sm" id="tf_cp">Kopieren</button><br>
            <span class="muted small">zeitbasiert, 6 Ziffern, 30 Sekunden</span></li>
          <li>Den 6-stelligen Code aus der App hier eingeben:</li>
        </ol>
        <form id="tf_form2"><div class="field"><label for="tf_code">Code aus der App</label>
          <input class="input" id="tf_code" inputmode="numeric" autocomplete="one-time-code" maxlength="7"></div>
          <div class="btn-row"><button type="button" class="btn" id="tf_cancel">Abbrechen</button><button class="btn primary">Bestätigen und einschalten</button></div></form>`;
      $('#tf_cp', box).addEventListener('click', () => copyText(s.secret));
      $('#tf_cancel', box).addEventListener('click', () => twofaCard(box));
      $('#tf_code', box).focus();
      $('#tf_form2', box).addEventListener('submit', async (ev2) => {
        ev2.preventDefault();
        try {
          const r = await api('me/2fa/enable', 'POST', { code: $('#tf_code', box).value });
          toast('Zwei-Faktor-Anmeldung ist eingeschaltet');
          showCodes(r.codes);
        } catch (e) { toast(e.message); }
      });
    });
    return;
  }
  const wenig = st.recovery_left <= 2;
  box.innerHTML = `<h2>Zwei-Faktor-Anmeldung <span class="badge ok">eingeschaltet</span></h2>
    <p class="muted">Bei der Anmeldung fragt das Studio-Tool nach dem Code aus deiner Authenticator-App.
      ${st.enabled_at ? 'Eingerichtet am ' + datum(st.enabled_at) + '.' : ''}</p>
    <p class="${wenig ? 'warnline' : 'muted small'}">Übrige Wiederherstellungscodes: <b>${st.recovery_left}</b>${wenig ? '. Erzeuge bitte neue.' : ''}</p>
    <form id="tf_form">${pwField()}<button class="btn">Neue Wiederherstellungscodes</button></form>
    <p class="muted small">Handy verloren und keine Codes mehr? Dann auf dem Server
      <code>python server.py 2fa-reset ${esc(App.me.username)}</code> ausführen (im Container), danach neu einrichten.</p>`;
  $('#tf_form', box).addEventListener('submit', async (ev) => {
    ev.preventDefault();
    if (!confirm('Neue Wiederherstellungscodes erzeugen? Die bisherigen gelten danach nicht mehr.')) return;
    try { const r = await api('me/2fa/recovery', 'POST', { password: $('#tf_pw', box).value }); showCodes(r.codes); } catch (e) { toast(e.message); }
  });
}

/* ---------- Start ---------- */
async function boot() {
  try {
    const info = await api('me');
    App.me = info.user;
    App.version = info.version || '';
  } catch (e) { return; }
  $('#whoami').textContent = App.me.display_name || App.me.username;
  $('#logoutBtn').addEventListener('click', abmelden);
  $('#navShade').addEventListener('click', () => document.body.classList.remove('nav-open'));
  renderTabbar();
  renderTopnav();
  // Nach einem Update auf dem Server: beim Zurückkehren in den Tab darauf hinweisen, damit kein alter Programmstand weiterläuft
  document.addEventListener('visibilitychange', async () => {
    if (document.hidden || !App.version) return;
    try {
      const h = await (await fetch('/healthz', { cache: 'no-store' })).json();
      if (h.version && h.version !== App.version && !$('#updateHinweis')) {   // Hinweis statt Neuladen: ungespeicherte Eingaben gehen nicht verloren
        document.body.insertAdjacentHTML('beforeend', `<div class="update-hinweis" id="updateHinweis" role="status">Neue Version ${esc(h.version)} verfügbar.
          <button type="button" class="btn sm primary" id="updateLaden">Neu laden</button></div>`);
        $('#updateLaden').addEventListener('click', () => location.reload());
      }
    } catch { /* offline: nichts tun */ }
  });
  window.addEventListener('hashchange', router);
  router();
}
// erst starten, wenn auch pages.js geladen ist (sonst fehlen die Seiten, wenn der Server schneller antwortet als das Skript lädt)
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
