import React, { useEffect, useState } from 'react';
import { api } from '../lib.js';
import SupabaseSignIn from './SupabaseSignIn.jsx';
import { t } from '../i18n.js';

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
      <label>{t("Admin password")}<input name="password" type="password" autoComplete="current-password" required /></label>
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
 */
export default function Login({ onDone, onGuest, onChoose, server, accounts = [], admin = null, start, problem }) {
  const [mode, setMode] = useState(start === 'admin' ? 'admin' : 'signin'); // signin | signup | phone | admin
  const [form, setForm] = useState({ name: '', email: '', password: '', phone: '', code: '' });
  const [consent, setConsent] = useState(false);
  const [codeSent, setCodeSent] = useState(false);
  const [devCode, setDevCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [config, setConfig] = useState(null); // how this server signs people in
  const set = k => e => setForm(f => ({ ...f, [k]: e.target.value }));

  useEffect(() => { api('auth/config').then(setConfig).catch(() => setConfig({ phone: false })); }, []);

  async function run(fn) {
    setBusy(true); setError('');
    try { await fn(); } catch (e) { setError(t(e.message)); }
    setBusy(false);
  }

  const submit = e => {
    e.preventDefault();
    run(async () => {
      if (mode === 'signup') await api('auth/signup', { name: form.name, email: form.email, password: form.password, consent });
      else if (mode === 'signin') await api('auth/login', { email: form.email, password: form.password });
      else if (!codeSent) {
        const r = await api('auth/otp/request', { phone: form.phone });
        setCodeSent(true);
        if (r.devCode) setDevCode(r.devCode);
        return;
      } else await api('auth/otp/verify', { phone: form.phone, code: form.code, name: form.name, consent });
      await onDone();
    });
  };

  const switchTo = id => { setMode(id); setError(''); setCodeSent(false); };
  // Under the form: a small way to the other one.
  const other = mode === 'signup'
    ? <p className="login-switch">{t("Already have an account?")} <button type="button" className="btn link inline" onClick={() => switchTo('signin')}>{t("Sign in")}</button></p>
    : mode === 'signin' ? <p className="login-switch">{t("Don't have an account?")} <button type="button" className="btn link inline" onClick={() => switchTo('signup')}>{t("Create one here")}</button></p> : null;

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

        {accounts.length > 0 && mode !== 'admin' && <ChooseAccount accounts={accounts} onChoose={onChoose} />}

        {mode === 'admin' ? <AdminSignIn admin={admin} problem={problem} /> : !config ? <p className="muted center" role="status">{t("One moment…")}</p> : config.supabase && mode !== 'phone' ? (
          <>
            {config.phone && <div className="chips method"><button type="button" className="chip" onClick={() => setMode('phone')}>{t("Use my phone number instead")}</button></div>}
            <SupabaseSignIn config={config.supabase} mode={mode} setMode={setMode} onDone={onDone} Consent={Consent} />
            {other}
          </>
        ) : (
        <>
        <form className="card form" onSubmit={submit}>
          {mode !== 'phone' && <h3>{mode === 'signup' ? t("Create your account") : t("Sign in")}</h3>}
          {config.phone && (
            <div className="chips method" role="group" aria-label={t("Sign in with")}>
              <button type="button" className={'chip' + (mode !== 'phone' ? " on" : '')} aria-pressed={mode !== 'phone'} onClick={() => { setMode(mode === 'phone' ? 'signin' : mode); setCodeSent(false); setError(''); }}>{t("Email")}</button>
              <button type="button" className={'chip' + (mode === 'phone' ? " on" : '')} aria-pressed={mode === 'phone'} onClick={() => { setMode('phone'); setError(''); }}>{t("Phone")}</button>
            </div>
          )}

          {(mode === 'signup' || (mode === 'phone' && codeSent)) && <label>{t("Your name")}<input value={form.name} onChange={set('name')} autoComplete="name" placeholder={t("e.g. Asha")} /></label>}

          {mode !== 'phone' && <>
            <label>{t("Email")}<input type="email" value={form.email} onChange={set('email')} autoComplete="email" required /></label>
            <label>{t("Password")}<input type="password" value={form.password} onChange={set('password')} autoComplete={mode === 'signup' ? 'new-password' : 'current-password'} required minLength={mode === 'signup' ? 8 : undefined} /></label>
          </>}

          {mode === 'phone' && <label>{t("Mobile number")}<input type="tel" value={form.phone} onChange={set('phone')} autoComplete="tel" placeholder="98765 43210" disabled={codeSent} required /></label>}
          {mode === 'phone' && codeSent && <label>{t("6-digit code")}<input inputMode="numeric" value={form.code} onChange={set('code')} autoComplete="one-time-code" maxLength={6} required /></label>}
          {devCode && codeSent && <div className="note info">{t("Test mode: no SMS was sent. Your code is")} <b>{devCode}</b>.</div>}

          {(mode === 'signup' || (mode === 'phone' && codeSent)) && <Consent value={consent} onChange={setConsent} />}
          {mode === 'phone' && codeSent && <p className="muted small">{t("Already have an account on this number? Just enter the code.")}</p>}

          {error && <div className="note bad" role="alert">{error}</div>}
          <button className="btn primary big" type="submit" disabled={busy}>
            {busy ? t("Please wait…") : mode === 'signin' ? t("Sign in") : mode === 'signup' ? t("Create account") : codeSent ? t("Verify and continue") : t("Send code")}
          </button>
          {mode === 'phone' && <p className="muted small">{t("New or returning, the same code works: a new number creates an account.")}</p>}
        </form>
        {other}
        </>
        )}

        {mode === 'admin' ? (
          <button type="button" className="btn link center-btn" onClick={() => switchTo('signin')}>{t("← Back to the family sign-in")}</button>
        ) : (
          <>
            <button className="btn link center-btn" onClick={onGuest}>{t("Continue without an account")}</button>
            <p className="muted small center">{t("Without an account, your data stays on this device only and can't be shared with family.")}</p>
            <p className="login-admin"><a href="/privacy">{t("Privacy policy")}</a> · <button type="button" className="btn link inline" onClick={() => switchTo('admin')}>{t("Admin sign-in")}</button></p>
          </>
        )}
        </div>
      </main>
    </div>
  );
}
