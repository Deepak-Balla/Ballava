// Sign-in codes by WhatsApp or SMS (kitchen/security.py sends them), used in three places:
// - signing in with a mobile number (a new number makes an account),
// - signing in to an email account without its password: the code goes by email (through Supabase), or on WhatsApp or by
//   SMS to the mobile number saved on the account,
// - adding or changing the mobile number in Account (and, as an option, right after making an account with an email).
import React, { useEffect, useId, useState } from 'react';
import { api } from './lib.js';
import { t } from './i18n.js';

const WAYS = { whatsapp: ['💬', 'WhatsApp'], sms: ['📱', 'SMS'], email: ['✉️', 'Email'] };
const INSTEAD = { whatsapp: 'Send on WhatsApp instead', sms: 'Send by SMS instead', email: 'Send by email instead' };

/** "WhatsApp or SMS", "WhatsApp" or "SMS": how a code can reach a mobile number on this server. */
export const phoneWays = channels => (channels.includes('whatsapp') && channels.includes('sms') ? t("WhatsApp or SMS")
  : channels.includes('whatsapp') ? t("WhatsApp") : t("SMS"));

function useRun() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const run = async fn => {
    setBusy(true); setError('');
    try { await fn(); } catch (e) { setError(t(e.message)); }
    setBusy(false);
  };
  return [busy, error, run];
}

// On Android, Chrome reads the code from the SMS by itself (its last line names this site) and fills it in.
function useSmsCode(sent, fill) {
  useEffect(() => {
    if (sent?.channel !== 'sms' || !('OTPCredential' in window)) return undefined;
    const stop = new AbortController();
    navigator.credentials.get({ otp: { transport: ['sms'] }, signal: stop.signal }).then(c => { if (c?.code) fill(c.code); }).catch(() => {});
    return () => stop.abort();
  }, [sent]);
}

function ChannelChips({ channels, value, onChange }) {
  const id = useId();
  if (channels.length < 2) return null;
  return (
    <div className="send-by">
      <span className="muted small" id={id}>{t("Send the code by")}</span>
      <div className="chips method" role="group" aria-labelledby={id}>
        {channels.map(c => (
          <button type="button" key={c} className={'chip' + (value === c ? ' on' : '')} aria-pressed={value === c} onClick={() => onChange(c)}>
            <span aria-hidden="true">{WAYS[c][0]}</span> {t(WAYS[c][1])}
          </button>
        ))}
      </div>
    </div>
  );
}

function SentNote({ sent }) {
  const text = sent.channel === 'whatsapp' ? t("We sent a code on WhatsApp to {to}.", { to: sent.to })
    : sent.channel === 'sms' ? t("We sent a code by SMS to {to}.", { to: sent.to })
      : t("We sent an email to {to}. Type its code here, or tap its link. Check spam too.", { to: sent.to });
  return (
    <>
      <div className="note info" role="status">{text}</div>
      {sent.devCode && <div className="note info">{t("Test mode: nothing was sent. Your code is")} <b>{sent.devCode}</b>.</div>}
    </>
  );
}

function CodeInput({ sent, value, onChange }) {
  const email = sent.channel === 'email'; // Supabase's email codes can be longer
  return (
    <label>{email ? t("Code from the email") : t("6-digit code")}
      <input inputMode="numeric" value={value} onChange={e => onChange(e.target.value.replace(/\D/g, '').slice(0, email ? 10 : 6))}
        autoComplete="one-time-code" maxLength={email ? 10 : 6} required autoFocus />
    </label>
  );
}

// Didn't get it? The same way again, the other way, or a different number (or email).
function Again({ channels, sent, busy, send, change, changeLabel }) {
  return (
    <div className="code-again">
      <button type="button" className="btn link sm" disabled={busy} onClick={() => send(sent.channel)}>{t("Send again")}</button>
      {channels.filter(c => c !== sent.channel).map(c => (
        <button key={c} type="button" className="btn link sm" disabled={busy} onClick={() => send(c)}>{t(INSTEAD[c])}</button>
      ))}
      <button type="button" className="btn link sm" onClick={change}>{changeLabel}</button>
    </div>
  );
}

/** Signing in with a mobile number. A new number makes an account, so the name and the agreement are asked too. */
export function PhoneSignIn({ channels, onDone, Consent }) {
  const [phone, setPhone] = useState('');
  const [way, setWay] = useState(channels[0]);
  const [sent, setSent] = useState(null); // {channel, to, devCode?}
  const [code, setCode] = useState('');
  const [name, setName] = useState('');
  const [consent, setConsent] = useState(false);
  const [busy, error, run] = useRun();
  useSmsCode(sent, setCode);

  const send = via => run(async () => { setSent(await api('auth/otp/request', { phone, channel: via })); setWay(via); setCode(''); });
  const submit = e => {
    e.preventDefault();
    if (!sent) return send(way);
    return run(async () => onDone(await api('auth/otp/verify', { phone, code, name, consent })));
  };

  return (
    <form className="card form" onSubmit={submit}>
      <h3>{t("Sign in with your mobile number")}</h3>
      <label>{t("Mobile number")}<input type="tel" value={phone} onChange={e => setPhone(e.target.value)} autoComplete="tel" placeholder="98765 43210" disabled={!!sent} required /></label>
      {!sent && <ChannelChips channels={channels} value={way} onChange={setWay} />}
      {sent && (
        <>
          <SentNote sent={sent} />
          <CodeInput sent={sent} value={code} onChange={setCode} />
          <label>{t("Your name")}<input value={name} onChange={e => setName(e.target.value)} autoComplete="name" placeholder={t("e.g. Asha")} /></label>
          <Consent value={consent} onChange={setConsent} />
          <p className="muted small">{t("Already have an account on this number? Just enter the code.")}</p>
        </>
      )}
      {error && <div className="note bad" role="alert">{error}</div>}
      <button className="btn primary big" type="submit" disabled={busy}>{busy ? t("Please wait…") : sent ? t("Verify and continue") : t("Send code")}</button>
      {sent ? <Again channels={channels} sent={sent} busy={busy} send={send} change={() => { setSent(null); setCode(''); }} changeLabel={t("Change number")} />
        : <p className="muted small">{t("New or returning, the same code works: a new number creates an account.")}</p>}
    </form>
  );
}

/**
 * Signing in to an email account with a code instead of the password. `channels`: the mobile ways set up here.
 * `byEmail`: {send(email), verify(email, code)} when codes can also go by email (Supabase). `onDone(answer)` after a
 * code by WhatsApp or SMS; a code by email finishes through `byEmail.verify`.
 */
export function EmailCodeSignIn({ channels, byEmail, email: typed = '', onDone, onBack }) {
  const ways = [...(byEmail ? ['email'] : []), ...channels];
  const [email, setEmail] = useState(typed);
  const [way, setWay] = useState(ways[0]);
  const [sent, setSent] = useState(null);
  const [code, setCode] = useState('');
  const [busy, error, run] = useRun();
  useSmsCode(sent, setCode);
  const address = () => email.trim().toLowerCase();

  const send = via => run(async () => {
    if (via === 'email') { await byEmail.send(address()); setSent({ channel: 'email', to: address() }); } else setSent(await api('auth/email-code/request', { email: address(), channel: via }));
    setWay(via); setCode('');
  });
  const submit = e => {
    e.preventDefault();
    if (!sent) return send(way);
    return run(async () => { if (sent.channel === 'email') await byEmail.verify(address(), code); else await onDone(await api('auth/email-code/verify', { email: address(), code })); });
  };

  return (
    <form className="card form" onSubmit={submit}>
      <h3>{t("Sign in with a code")}</h3>
      <p className="muted small">{t("No password needed: we send you a code, and you type it here.")}</p>
      <label>{t("Email")}<input type="email" value={email} onChange={e => setEmail(e.target.value)} autoComplete="email" required disabled={!!sent} /></label>
      {!sent && <ChannelChips channels={ways} value={way} onChange={setWay} />}
      {!sent && way !== 'email' && <p className="muted small">{t("It goes to the mobile number saved on your account.")}</p>}
      {sent && <SentNote sent={sent} />}
      {sent && <CodeInput sent={sent} value={code} onChange={setCode} />}
      {error && <div className="note bad" role="alert">{error}</div>}
      <button className="btn primary big" type="submit" disabled={busy}>{busy ? t("Please wait…") : sent ? t("Sign in") : t("Send code")}</button>
      {sent && <Again channels={ways} sent={sent} busy={busy} send={send} change={() => { setSent(null); setCode(''); }} changeLabel={t("Change email")} />}
      <button type="button" className="btn link center-btn" onClick={onBack}>{t("Use my password instead")}</button>
    </form>
  );
}

/** Adding or changing this account's mobile number: a code goes to the number first. `onSaved(user)` once it's saved. */
export function AddPhone({ channels, onSaved, onCancel, cancelLabel }) {
  const [phone, setPhone] = useState('');
  const [way, setWay] = useState(channels[0]);
  const [sent, setSent] = useState(null);
  const [code, setCode] = useState('');
  const [busy, error, run] = useRun();
  useSmsCode(sent, setCode);

  const send = via => run(async () => { setSent(await api('account/phone/request', { phone, channel: via })); setWay(via); setCode(''); });
  const submit = e => {
    e.preventDefault();
    if (!sent) return send(way);
    return run(async () => onSaved((await api('account/phone/verify', { phone, code })).user));
  };

  return (
    <form className="form add-phone" onSubmit={submit}>
      <label>{t("Mobile number")}<input type="tel" value={phone} onChange={e => setPhone(e.target.value)} autoComplete="tel" placeholder="98765 43210" disabled={!!sent} required autoFocus /></label>
      {!sent && <ChannelChips channels={channels} value={way} onChange={setWay} />}
      {sent && <SentNote sent={sent} />}
      {sent && <CodeInput sent={sent} value={code} onChange={setCode} />}
      {error && <div className="note bad" role="alert">{error}</div>}
      <div className="row">
        <button className="btn primary" type="submit" disabled={busy}>{busy ? t("Please wait…") : sent ? t("Save number") : t("Send code")}</button>
        {onCancel && <button type="button" className="btn ghost" onClick={onCancel}>{cancelLabel || t("Cancel")}</button>}
      </div>
      {sent && <Again channels={channels} sent={sent} busy={busy} send={send} change={() => { setSent(null); setCode(''); }} changeLabel={t("Change number")} />}
    </form>
  );
}
