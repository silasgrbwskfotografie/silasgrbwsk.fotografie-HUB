/* Darstellung (Automatisch, Hell, Dunkel) vor dem ersten Bild setzen, pro Gerät gemerkt (wie im Hub) */
try { var t = localStorage.getItem('studio_theme'); if (t === 'light' || t === 'dark') document.documentElement.dataset.theme = t; } catch (e) { /* ohne Speicher: Automatisch */ }
