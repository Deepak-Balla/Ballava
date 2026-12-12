import React, { useEffect, useRef, useState } from 'react';
import { api } from '../lib.js';
import { checkCode, finish, hasReturned, resendCode, sendReset, sendSignInCode, setPassword, signIn, signUp, startGoogle, takeReturned } from '../supabase.js';
import { EmailCodeSignIn } from '../PhoneCode.jsx';
import { PasswordField } from '../ui.jsx';
import { t } from '../i18n.js';

// Signing in with Supabase: email and password (with an emailed code for new accounts and forgotten passwords), or Google.
// Or with a code instead of the password: by email, or on WhatsApp or by SMS to the account's mobile number (`channels`).
// `mode` is 'signin' or 'signup'. `Consent` is the same agreement every new account sees. `onDone(answer)` once signed in.
export default function SupabaseSignIn({ config, channels = [], mode, setMode, onDone, Consent }) {
  const [stage, setStage] = useState('form'); // form | code | forgot | reset | newpass | consent | otp
  const [form, setForm] = useState({ name: '', email: '', password: '', again: '', code: '' });
  const [consent, setConsent] = useState(false);
  const [token, setToken] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [info, setInfo] = useState('');
  const set = k => e => setForm(f => ({ ...f, [k]: e.target.value }));
  const go = (next, note = '') => { setStage(next); setInfo(note); setError(''); setForm(f => ({ ...f, code: '', again: '', password: next === 'form' || next === 'code' ? f.password : '' })); };

  async function run(fn) {
    setBusy(true); setError('');
    try { await fn(); } catch (e) { setError(t(e.message)); }
    setBusy(false);
  }
  // Hand Supabase's token to our own server, which starts the session. New people agree to how their data is stored first.
  async function enter(session, agreed = consent) {
    const r = await api('auth/supabase', { accessToken: session, name: form.name, consent: agreed });
    if (r.needsConsent) {
      setToken(session);
      setForm(f => ({ ...f, name: f.name || r.name, email: r.email }));
      go('consent');
      return;
    }
    finish(config, session);
    await onDone(r);
  }

  useEffect(() => { // back from Google, or from a link in an email
    if (!hasReturned()) return;
    run(async () => {
      const r = await takeReturned(config);
      if (r.type === 'recovery') { setToken(r.token); go('newpass'); } else await enter(r.token);
    });
  }, []);
  const carry = useRef(''); // a message for the form we switch to
  useEffect(() => { setStage(s => (s === 'consent' || s === 'newpass' ? s : 'form')); setError(carry.current && t(carry.current)); setInfo(''); carry.current = ''; }, [mode]);

  const submit = e => {
    e.preventDefault();
    run(async () => {
      const email = form.email.trim().toLowerCase();
      if (stage === 'consent') return enter(token, true);
      if (stage === 'forgot') { await sendReset(config, email); return go('reset', t('If {email} has an account, an email is on its way. Tap its link, or type its code here. Check spam too.', { email })); }
      if (stage === 'code') return enter(await checkCode(config, { email, token: form.code, type: 'signup' }), true);
      // A new password is typed twice, so a slip of the finger can't lock anyone out. Checked before the code is used up.
      if ((stage === 'reset' || stage === 'newpass') && form.password !== form.again) throw new Error(t("The two passwords don't match. Please type them again."));
      if (stage === 'reset') { // the code works once, so keep what it gave us even if the new password is refused
        const session = await checkCode(config, { email, token: form.code, type: 'recovery' });
        setToken(session);
        setStage('newpass');
        setInfo('');
        await setPassword(config, session, form.password);
        return enter(session);
      }
      if (stage === 'newpass') { await setPassword(config, token, form.password); return enter(token); }
      if (mode === 'signup') {
        if (!consent) throw new Error(t("Please agree to how Ballava stores your family's food and health details."));
        let session;
        try { session = await signUp(config, { email, password: form.password, name: form.name.trim() }); } catch (err) {
          if (err.code !== 'user_already_exists' && err.code !== 'email_exists') throw err;
          carry.current = err.message; // to the sign-in form, with the email and password still filled in
          return setMode('signin');
        }
        return session ? enter(session, true) : go('code', t('We sent an email to {email}. Tap the link in it, or type its code here. Check spam too.', { email }));
      }
      try { return await enter(await signIn(config, { email, password: form.password })); } catch (err) {
        if (err.code !== 'email_not_confirmed') throw err;
        await resendCode(config, email);
        return go('code', t("Your email isn't confirmed yet. We sent a new email to {email}: tap its link, or type its code here.", { email }));
      }
    });
  };

  if (stage === 'otp') {
    return <EmailCodeSignIn channels={channels} email={form.email} onDone={onDone} onBack={() => go('form')}
      byEmail={{ send: address => sendSignInCode(config, address), verify: async (address, typed) => enter(await checkCode(config, { email: address, token: typed, type: 'email' }), false) }} />;
  }

  const email = <label>{t("Email")}<input type="email" value={form.email} onChange={set('email')} autoComplete="email" required disabled={stage === 'code' || stage === 'reset'} /></label>;
  const password = (label, isNew) => <PasswordField label={label} value={form.password} onChange={set('password')} autoComplete={!isNew && mode === 'signin' ? 'current-password' : 'new-password'} required minLength={!isNew && mode === 'signin' ? undefined : 8} />;
  const again = <PasswordField label={t("Confirm new password")} value={form.again} onChange={set('again')} autoComplete="new-password" required minLength={8} />;
  const code = <label>{t("Code from the email")}<input inputMode="numeric" value={form.code} onChange={set('code')} autoComplete="one-time-code" maxLength={10} required autoFocus /></label>;
  const name = <label>{t("Your name")}<input value={form.name} onChange={set('name')} autoComplete="name" placeholder={t("e.g. Asha")} required /></label>;
  const label = { consent: t("Agree and continue"), forgot: t("Email me a code"), code: t("Confirm and continue"), reset: t("Set new password"), newpass: t("Set new password"), form: mode === 'signup' ? t("Create account") : t("Sign in") }[stage];
  const titles = { form: mode === 'signup' ? t("Create your account") : t("Sign in"), consent: t("Welcome to Ballava!"), code: t("Confirm your email"), forgot: t("Forgot your password?"), reset: t("Choose a new password"), newpass: t("Choose a new password") };

  return (
    <form className="card form" onSubmit={submit}>
      {titles[stage] && <h3>{titles[stage]}</h3>}
      {info && <div className="note info" role="status">{info}</div>}

      {stage === 'form' && config.google && window.isSecureContext && ( /* Google needs https (or localhost) */
        <>
          <button type="button" className="btn big google" disabled={busy} onClick={() => run(() => startGoogle(config))}>
            <svg viewBox="0 0 48 48" width="20" height="20" aria-hidden="true"><path fill="#EA4335" d="M24 9.5c3.5 0 6.6 1.2 9.1 3.6l6.8-6.8C35.8 2.4 30.3 0 24 0 14.6 0 6.5 5.4 2.6 13.2l7.9 6.2C12.4 13.7 17.7 9.5 24 9.5z" /><path fill="#4285F4" d="M46.5 24.5c0-1.6-.1-3.1-.4-4.5H24v9h12.7c-.6 3-2.3 5.5-4.8 7.2l7.7 6C44.1 38 46.5 31.8 46.5 24.5z" /><path fill="#FBBC05" d="M10.5 28.6c-.5-1.5-.8-3-.8-4.6s.3-3.2.8-4.6l-7.9-6.2C.9 16.5 0 20.1 0 24s.9 7.5 2.6 10.8l7.9-6.2z" /><path fill="#34A853" d="M24 48c6.5 0 11.9-2.1 15.9-5.8l-7.7-6c-2.2 1.5-5 2.3-8.2 2.3-6.3 0-11.6-4.2-13.5-9.9l-7.9 6.2C6.5 42.6 14.6 48 24 48z" /></svg>
            {t("Continue with Google")}
          </button>
          <p className="or-line"><span>{t("or with your email")}</span></p>
        </>
      )}

      {stage === 'form' && mode === 'signup' && name}
      {(stage === 'form' || stage === 'forgot' || stage === 'code' || stage === 'reset') && email}
      {stage === 'form' && password(t("Password"), false)}
      {(stage === 'code' || stage === 'reset') && code}
      {(stage === 'reset' || stage === 'newpass') && <>{password(t("New password"), true)}{again}</>}
      {stage === 'consent' && <>{form.email && <p className="muted small">{form.email}</p>}{name}</>}
      {((stage === 'form' && mode === 'signup') || stage === 'consent') && <Consent value={consent} onChange={setConsent} />}

      {error && <div className="note bad" role="alert">{error}</div>}
      <button className="btn primary big" type="submit" disabled={busy || (stage === 'consent' && !consent)}>{busy ? t("Please wait…") : label}</button>

      {stage === 'form' && mode === 'signin' && (
        <div className="code-again center">
          <button type="button" className="btn link sm" onClick={() => go('otp')}>{t("Sign in with a code instead")}</button>
          <button type="button" className="btn link sm" onClick={() => go('forgot')}>{t("Forgot your password?")}</button>
        </div>
      )}
      {stage === 'code' && (
        <button type="button" className="btn link center-btn" disabled={busy} onClick={() => run(async () => { await resendCode(config, form.email.trim().toLowerCase()); setInfo(t("A new email is on its way.")); })}>{t("Send the email again")}</button>
      )}
      {stage !== 'form' && <button type="button" className="btn link center-btn" onClick={() => { setToken(''); go('form'); setMode('signin'); }}>{t("Back to sign in")}</button>}
    </form>
  );
}
