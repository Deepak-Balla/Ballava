import React, { useEffect, useState } from 'react';
import { getCatalog } from '../catalog.js';
import { api } from '../lib.js';
import { Header } from '../ui.jsx';
import { t, tText, currentLang } from '../i18n.js';

// Offline fallback: a simple word search over the fixes kept on the phone.
// Words are split on spaces and punctuation only, so Hindi, Telugu and Tamil words stay whole.
const localSearch = q => {
  const words = q.toLowerCase().split(/[\s,.;:!?()"'/]+/).filter(w => w.length > 1);
  const all = getCatalog().rescues;
  return words.length ? all.filter(r => words.some(w => [r.title, tText(r.title), r.keywords].join(' ').toLowerCase().includes(w))) : all;
};
// Typed in Hindi, Telugu or Tamil script: the server only knows English and Hinglish words, so search here.
const nonLatin = q => /[^\u0000-\u024f]/.test(q);

export function BachaoList() {
  const [q, setQ] = useState('');
  const [open, setOpen] = useState(null);
  const [items, setItems] = useState(() => getCatalog().rescues);
  useEffect(() => {
    // Python (kitchen/engine.py -> find_rescue) finds the best fixes.
    let live = true;
    const timer = setTimeout(() => {
      if (currentLang() !== 'en' && nonLatin(q)) { setItems(localSearch(q)); return; }
      api('rescue', { text: q }).then(r => live && setItems(r)).catch(() => live && setItems(localSearch(q)));
    }, q ? 200 : 0);
    return () => { live = false; clearTimeout(timer); };
  }, [q]);
  return (
    <div className="bachao">
      <input className="search" value={q} onChange={e => setQ(e.target.value)} placeholder={t("Search: salty, burnt, watery, spicy…")} aria-label={t("Search problems")} />
      {items.length === 0 && <p className="muted">{t("No match. Try \"salty\", \"burnt\" or \"safe\".")}</p>}
      <div className="rescue-list">
        {items.map(r => (
          <div key={r.id} className={'rescue' + (open === r.id ? " open" : '')}>
            <button className="rescue-head" onClick={() => setOpen(open === r.id ? null : r.id)} aria-expanded={open === r.id}>
              {tText(r.title)}<span aria-hidden="true">{open === r.id ? '−' : '+'}</span>
            </button>
            {open === r.id && (
              <div className="rescue-body">
                <ol>{r.fixes.map((f, i) => <li key={i}>{tText(f)}</li>)}</ol>
                {r.myth && <div className="note info"><b>{t("Myth check:")}</b> {tText(r.myth)}</div>}
                {r.safety && <div className="note bad"><b>{t("Safety:")}</b> {tText(r.safety)}</div>}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

export default function Bachao() {
  return (
    <div className="screen">
      <Header title={t("Bachao! Kitchen rescue")} />
      <p className="muted">{t("Something went wrong? Don't panic. Most dishes can be saved.")}</p>
      <BachaoList />
    </div>
  );
}
