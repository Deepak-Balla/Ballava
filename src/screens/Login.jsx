import React, { useEffect, useState } from 'react';
import { api } from '../lib.js';
import SupabaseSignIn from './SupabaseSignIn.jsx';
import { AddPhone, EmailCodeSignIn, PhoneSignIn, phoneWays } from '../PhoneCode.jsx';
import { t } from '../i18n.js';
import { PasswordField } from '../ui.jsx';

function Consent({ value, onChange }) {
  return (
    <label className="check consent">
      <input type="checkbox" checked={value} onChange={e => onChange(e.target.checked)} />
      <span>{t("I agree that Ballava stores my family's food and health details (like diets, allergies and meals) to personalise suggestions. Meals, saved dishes and chats are deleted after 6 months, and so is an account nobody uses for 6 months. I can download or delete everything anytime.")} <a href="/privacy" target="_blank" rel="noopener">{t("Privacy policy")}</a></span>
    </label>
  );
}

const csrfToken = () => (document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/) || [])[1] || '';

// Admins sign in to the admin portal (Django's /admin), never to the family app. This form sends them straight there.
// It's the only admin sign-in page: /admin, a wrong password and signing out of the portal all come back here.
const ADMIN_PROBLEMS = {
  wrong: 'That admin username or password is not right. (Family accounts use the sign-in on the main page.)',
  locked: 'Too many tries. Please wait 15 minutes and try again.',
};
// The admin page they were going to, from /?next=/admin/... (only pages of the admin portal).
const adminNext = () => { const n = new URLSearchParams(location.search).get('next') || ''; return /^\/admin\/[^/]?/.test(n) && !n.startsWith('//') ? n : '/admin/'; };

function AdminSignIn({ admin, problem }) {
  useEffect(() => { if (!csrfToken()) api('auth/config').catch(() => {}); }, []);
  // Django checks that the form carries the browser's current security (CSRF) token. On a first visit several answers
  // arrive at once, each with a new token, so it's read at the moment the form is sent, never earlier.
  const send = async e => {
    const form = e.currentTarget;
    if (!csrfToken()) {
      e.preventDefault();
      await api('auth/config').catch(() => {});
      form.elements.csrfmiddlewaretoken.value = csrfToken();
      form.submit();
      return;
    }
    form.elements.csrfmiddlewaretoken.value = csrfToken();
  };
  if (admin) {
    return (
      <div className="card form admin-signin">
        <p>{t("You're signed in to the admin portal as")} <b>{admin}</b>.</p>
        <a className="btn primary big" href={adminNext()}>{t("Open the admin portal")}</a>
      </div>
    );
  }
  return (
    <form className="card form admin-signin" method="post" action="admin/login/" onSubmit={send}>
      <p className="muted small">{t("For the people who run Ballava: recipes, ingredients, announcements and users. Family accounts can't sign in here.")}</p>
      {ADMIN_PROBLEMS[problem] && <div className="note bad" role="alert">{t(ADMIN_PROBLEMS[problem])}</div>}
      <input type="hidden" name="csrfmiddlewaretoken" defaultValue="" />
      <input type="hidden" name="next" value={adminNext()} />
      <label>{t("Admin username")}<input name="username" autoComplete="username" required /></label>
      <PasswordField label={t("Admin password")} name="password" autoComplete="current-password" required />
      <button className="btn primary big" type="submit">{t("Sign in to admin")}</button>
      <p className="muted small">{t("Forgot it? On the server, run")} <code>python manage.py changepassword &lt;username&gt;</code>.</p>
    </form>
  );
}

// Accounts already signed in on this browser: each tab can use a different one, like switching Google accounts.
function ChooseAccount({ accounts, onChoose }) {
  const [busy, setBusy] = useState('');
  return (
    <div className="card account-chooser">
      <h3>{t("Continue as")}</h3>
      <div className="menu">
        {accounts.map(a => (
          <button key={a.id} className="menu-item" disabled={!!busy} onClick={async () => { setBusy(a.id); try { await onChoose(a.id); } finally { setBusy(''); } }}>
            <span className="menu-icon" aria-hidden="true">👤</span>
            <span><b>{a.name}</b><span className="muted small">{busy === a.id ? t("Opening…") : a.contact}</span></span>
            <span className="muted" aria-hidden="true">›</span>
          </button>
        ))}
      </div>
      <p className="muted small">{t("Signed in on this browser. Or sign in to another account below: each tab can use its own.")}</p>
    </div>
  );
}

/**
 * The sign-in page. `accounts`: already signed in on this browser ("Continue as"). `admin`: the admin signed in here, if
 * any. `start`: 'admin' opens the Admin tab (from #/login/admin), with `problem` 'wrong' or 'locked' after a failed try.
 * With codes by WhatsApp or SMS set up on the server, people can also sign in with a mobile number, get an email account's
 * code on their phone, and add a number right after making an account (src/PhoneCode.jsx).
 */
export default function Login({ onDone, onGuest, onChoose, server, accounts = [], admin = null, start, problem }) {
  const [mode, setMode] = useState(start === 'admin' ? 'admin' : 'signin'); // signin | signup | phone | admin
  const [form, setForm] = useState({ name: '', email: '', password: '' });
  const [consent, setConsent] = useState(false);
  const [codeInstead, setCodeInstead] = useState(false); // signing in to an email account with a code (no Supabase)
  const [addPhone, setAddPhone] = useState(false); // a new account may add its mobile number before going in
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [config, setConfig] = useState(null); // how this server signs people in
  const set = k => e => setForm(f => ({ ...f, [k]: e.target.value }));
  const ways = config?.channels || []; // how codes reach a mobile number here: 'whatsapp', 'sms'

  useEffect(() => { api('auth/config').then(setConfig).catch(() => setConfig({ phone: false, channels: [] })); }, []);

  async function run(fn) {
    setBusy(true); setError('');
    try { await fn(); } catch (e) { setError(t(e.message)); }
    setBusy(false);
  }
  // Someone just signed in. A brand-new account without a number may add one first (or skip it).
  async function signedIn(answer) {
    if (answer?.isNew && ways.length && !answer.user?.phone) setAddPhone(true);
    else await onDone();
  }

  const submit = e => {
    e.preventDefault();
    run(async () => {
      if (mode === 'signup') await signedIn(await api('auth/signup', { name: form.name, email: form.email, password: form.password, consent }));
      else { await api('auth/login', { email: form.email, password: form.password }); await onDone(); }
    });
  };

  const switchTo = id => { setMode(id); setError(''); setCodeInstead(false); };
  // Under the form: a small way to the other one.
  const other = mode === 'signup'
    ? <p className="login-switch">{t("Already have an account?")} <button type="button" className="btn link inline" onClick={() => switchTo('signin')}>{t("Sign in")}</button></p>
    : mode === 'signin' ? <p className="login-switch">{t("Don't have an account?")} <button type="button" className="btn link inline" onClick={() => switchTo('signup')}>{t("Create one here")}</button></p> : null;

  let panel;
  if (mode === 'admin') panel = <AdminSignIn admin={admin} problem={problem} />;
  else if (!config) panel = <p className="muted center" role="status">{t("One moment…")}</p>;
  else if (addPhone) {
    panel = (
      <div className="card form">
        <h3>{t("Add your mobile number?")}</h3>
        <p className="muted small">{t("Then you can also get sign-in codes by {ways}. You can add it later in Account too.", { ways: phoneWays(ways) })}</p>
        <AddPhone channels={ways} onSaved={() => onDone()} onCancel={() => onDone()} cancelLabel={t("Skip for now")} />
      </div>
    );
  } else {
    panel = (
      <>
        {ways.length > 0 && (
          <div className="segments login-method" role="group" aria-label={t("Sign in with")}>
            <button type="button" className={'seg' + (mode !== 'phone' ? " on" : '')} aria-pressed={mode !== 'phone'} onClick={() => switchTo('signin')}><span aria-hidden="true">✉️</span> {t("Email")}</button>
            <button type="button" className={'seg' + (mode === 'phone' ? " on" : '')} aria-pressed={mode === 'phone'} onClick={() => switchTo('phone')}><span aria-hidden="true">📱</span> {t("Mobile number")}</button>
          </div>
        )}
        {mode === 'phone' ? <PhoneSignIn channels={ways} onDone={signedIn} Consent={Consent} />
          : config.supabase ? <SupabaseSignIn config={config.supabase} channels={ways} mode={mode} setMode={setMode} onDone={signedIn} Consent={Consent} />
            : codeInstead ? <EmailCodeSignIn channels={ways} email={form.email} onDone={signedIn} onBack={() => setCodeInstead(false)} />
              : (
                <form className="card form" onSubmit={submit}>
                  <h3>{mode === 'signup' ? t("Create your account") : t("Sign in")}</h3>
                  {mode === 'signup' && <label>{t("Your name")}<input value={form.name} onChange={set('name')} autoComplete="name" placeholder={t("e.g. Asha")} /></label>}
                  <label>{t("Email")}<input type="email" value={form.email} onChange={set('email')} autoComplete="email" required /></label>
                  <PasswordField label={t("Password")} value={form.password} onChange={set('password')} autoComplete={mode === 'signup' ? 'new-password' : 'current-password'} required minLength={mode === 'signup' ? 8 : undefined} />
                  {mode === 'signup' && <Consent value={consent} onChange={setConsent} />}
                  {error && <div className="note bad" role="alert">{error}</div>}
                  <button className="btn primary big" type="submit" disabled={busy}>{busy ? t("Please wait…") : mode === 'signup' ? t("Create account") : t("Sign in")}</button>
                  {mode === 'signin' && ways.length > 0 && <button type="button" className="btn link center-btn" onClick={() => setCodeInstead(true)}>{t("Sign in with a code instead")}</button>}
                </form>
              )}
        {mode !== 'phone' && !codeInstead && other}
      </>
    );
  }

  return (
    <div className="app no-nav login-page">
      <main className="screen login-layout">
        <section className="hero">
          <div className="hero-brand">{t("Ballava")}</div>
          <p className="hero-tag">{t("Cooks with you today. For you tomorrow.")}</p>
          <p>{t("Stop wondering what to cook. Ballava plans your family's meals, remembers what you made, and keeps everyone's diet in mind.")}</p>
          <ul className="login-perks">
            <li>{t("🧑‍🍳 Ballava Chef: any recipe by name, with what you're missing")}</li>
            <li>{t("📊 A dashboard with every meal's calories")}</li>
            <li>{t("🗓️ A week of meals with no repeats, in one tap")}</li>
            <li>{t("👪 Every family member's diet, allergies and goals")}</li>
          </ul>
        </section>

        <div className="login-panel">
        {!server &&<div className="note warn">{t("You seem to be offline. You can still use Ballava on this device.")}</div>}

        {accounts.length > 0 && mode !== 'admin' && !addPhone && <ChooseAccount accounts={accounts} onChoose={onChoose} />}

        {panel}

        {mode === 'admin' ? (
          <button type="button" className="btn link center-btn" onClick={() => switchTo('signin')}>{t("← Back to the family sign-in")}</button>
        ) : !addPhone && (
          <>
            <button className="btn link center-btn" onClick={onGuest}>{t("Continue without an account")}</button>
            <p className="muted small center">{t("Without an account, your data stays on this device only and can't be shared with family.")}</p>
            <p className="login-admin"><a href="/about">{t("About Ballava")}</a> · <a href="/privacy">{t("Privacy policy")}</a> · <a href="/terms">{t("Terms of use")}</a> · <button type="button" className="btn link inline" onClick={() => switchTo('admin')}>{t("Admin sign-in")}</button></p>
          </>
        )}
        </div>
      </main>
    </div>
  );
}
