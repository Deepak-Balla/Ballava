import React from 'react';
import { Header } from '../ui.jsx';
import { go } from '../lib.js';
import { t, LANGS } from '../i18n.js';

export default function More({ prefs, setPrefs, auth, members, savedDishes, supportUnread = 0 }) {
  const links = [
    ['settings', '⚙️', t('Settings'), t("Theme, colour, text size, voice, Chef and more")],
    ['saved', '❤️', t("Saved dishes"), savedDishes.length ? t("{count} saved", { count: savedDishes.length }) : t("Tap ♡ on any dish to keep it here")],
    ['family', '👪', t('Family'), members.length ? t("{count} added", { count: members.length }) : t("Diets, allergies and goals")],
    ['bachao', '🛟', t("Bachao!"), t("Rescue a dish that went wrong")],
    ['ai', '✨', t("Recipe Studio"), t("Get any recipe by name, invent one, or scan your fridge")],
    ['support', '🙋', t("Help & support"), supportUnread ? (supportUnread === 1 ? t('1 new reply from the team') : t('{count} new replies from the team', { count: supportUnread })) : t("Report a problem or ask the Ballava team"), supportUnread],
    ['account', '👤', t('Account'), auth.user ? auth.user.name : t("Sign in to share with family")],
  ];
  return (
    <div className="screen">
      <Header title={t('More')} />
      <div className="menu">
        {links.map(([id, icon, label, hint, badge]) => (
          <button key={id} className="menu-item" onClick={() => go(id)} aria-label={badge ? `${label}, ${hint}` : label}>
            <span className="menu-icon" aria-hidden="true">{icon}</span>
            <span><b>{label}{badge ? <span className="pill warn">{t("New")}</span> : null}</b><span className="muted small">{hint}</span></span>
            <span className="muted" aria-hidden="true">›</span>
          </button>
        ))}
        <a className="menu-item" href="/privacy">
          <span className="menu-icon" aria-hidden="true">🔒</span>
          <span><b>{t("Privacy policy")}</b><span className="muted small">{t("What Ballava keeps, who sees it, and how to delete it")}</span></span>
          <span className="muted" aria-hidden="true">›</span>
        </a>
      </div>
      <div className="card">
        <h3>{t('Language')}</h3>
        <div className="chips wrap" role="group" aria-label={t("Language")}>
          {LANGS.map(([id, label]) => <button key={id} className={'chip' + ((prefs.lang || 'en') === id ? " on" : '')} aria-pressed={(prefs.lang || 'en') === id} onClick={() => setPrefs(p => ({ ...p, lang: id }))}>{label}</button>)}
        </div>
        <p className="muted small">{t("The whole app changes, recipes and spoken steps too. Say hands-free commands in English: next, back, timer.")}</p>
      </div>
    </div>
  );
}
