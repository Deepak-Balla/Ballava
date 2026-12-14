import React, { useEffect, useState } from 'react';
import { Header } from '../ui.jsx';
import { api, whatsappLink } from '../lib.js';
import { wipeDevice } from '../sync.js';
import { pinAccount, NONE } from '../account.js';
import { pushEndpoint, forgetAlerts } from '../alerts.js';
import { t } from '../i18n.js';
import { AddPhone, phoneWays } from '../PhoneCode.jsx';

function download(data) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }));
  const a = document.createElement('a');
  a.href = url; a.download = 'ballava-my-data.json'; a.click();
  URL.revokeObjectURL(url);
}

export default function Account({ auth, loadMe, signedOut, notify }) {
  const { user, household } = auth;
  const [code, setCode] = useState('');
  const [confirm, setConfirm] = useState('');
  const [busy, setBusy] = useState(false);
  const [ways, setWays] = useState([]); // how sign-in codes reach a mobile number on this server
  const [phone, setPhone] = useState(user?.phone || null);
  const [editPhone, setEditPhone] = useState(false);
  useEffect(() => { if (user) api('auth/config').then(c => setWays(c.channels || [])).catch(() => {}); }, [user?.id]);

  async function run(fn) {
    setBusy(true);
    try { await fn(); } catch (e) { notify(e.message); }
    setBusy(false);
  }

  if (!user) {
    return (
      <div className="screen">
        <Header title={t('Account')} back="more" />
        <div className="card">
          <h3>{t("You're using Ballava on this device only")}</h3>
          <p>{t("Sign in to keep your data safe if you change phones, and to share one kitchen with your family.")}</p>
          <button className="btn primary big" onClick={() => { try { localStorage.removeItem('ballava.guest'); } catch { /* ok */ } location.reload(); }}>{t('Sign in')}</button>
          <p className="muted small">{t("What you've added here moves into your account.")}</p>
        </div>
      </div>
    );
  }

  // Several accounts can be signed in on this browser, one per tab. Switching or adding opens a fresh page.
  const others = (auth.accounts || []).filter(a => a.id !== user.id);
  const reopen = (account, page) => { pinAccount(account); location.hash = page; location.reload(); };

  const invite = t("Join our family kitchen on Ballava! Open {origin}{pathname}, go to More, Account, and enter the code {value}", { origin: location.origin, pathname: location.pathname, value: household?.inviteCode });

  return (
    <div className="screen">
      <Header title={t('Account')} back="more" />
      <div className="card">
        <h3>{user.name}</h3>
        <p className="muted">{user.email || phone}</p>
        <button className="btn ghost" disabled={busy} onClick={() => run(async () => { const r = await api('auth/logout', { pushEndpoint: await pushEndpoint() }); if (r.pushRemoved) await forgetAlerts(); signedOut(); })}>{t('Sign out')}</button>
        <p className="muted small">{t("Signing out removes your family's data from this device. It stays safe in your account. Other accounts signed in on this browser stay signed in.")}</p>
      </div>

      {ways.length > 0 && (
        <div className="card phone-card">
          <h3>{t("📱 Mobile number")}</h3>
          {phone ? <p><b>{phone}</b></p> : <p className="muted">{t("No mobile number yet.")}</p>}
          <p className="muted small">{user.email ? t("Get sign-in codes by {ways} on it, also when you sign in with your email.", { ways: phoneWays(ways) })
            : t("You sign in with this number, with a code by {ways}.", { ways: phoneWays(ways) })}</p>
          {editPhone ? (
            <AddPhone channels={ways} onCancel={() => setEditPhone(false)}
              onSaved={saved => { setPhone(saved.phone); setEditPhone(false); notify(t("Mobile number saved")); }} />
          ) : (
            <div className="row">
              <button className="btn ghost" onClick={() => setEditPhone(true)}>{phone ? t("Change number") : t("Add mobile number")}</button>
              {phone && user.email && (
                <button className="btn link danger" disabled={busy}
                  onClick={() => run(async () => { await api('account/phone/remove', {}); setPhone(null); notify(t("Mobile number removed")); })}>{t("Remove")}</button>
              )}
            </div>
          )}
        </div>
      )}

      <div className="card accounts-here">
        <h3>{t("Accounts on this browser")}</h3>
        <p className="muted small">{t("Several people can stay signed in here at once, each in their own tab, like switching Google accounts. Each account's kitchen and family stay separate.")}</p>
        {others.map(a => (
          <div key={a.id} className="row between account-row">
            <span><b>{a.name}</b> <span className="muted small">{a.contact}</span></span>
            <button className="btn sm" onClick={() => reopen(a.id, '#/dashboard')}>{t("Switch")}</button>
          </div>
        ))}
        <button className="btn ghost" onClick={() => reopen(NONE, '#/login')}>{t("➕ Add another account")}</button>
        {others.length > 0 && (
          <button className="btn link danger" disabled={busy}
            onClick={() => run(async () => { const r = await api('auth/logout', { all: true, pushEndpoint: await pushEndpoint() }); if (r.pushRemoved) await forgetAlerts(); wipeDevice({ everyone: true }); reopen(NONE, '#/login'); })}>
            {t("Sign out of all accounts")}
          </button>
        )}
      </div>

      {household && (
        <div className="card">
          <h3>{household.name}</h3>
          <p className="muted small">{household.people.join(', ')}</p>
          <p>{t("Share this code so your family can use the same kitchen, plan and list:")}</p>
          <div className="invite-code" aria-label={t("Family code")}>{household.inviteCode}</div>
          <a className="btn whatsapp" href={whatsappLink(invite)} target="_blank" rel="noreferrer">{t("Invite on WhatsApp")}</a>
        </div>
      )}

      <form className="card form" onSubmit={e => {
        e.preventDefault();
        run(async () => { await api('household/join', { code }); await loadMe({ rejoined: true }); setCode(''); notify(t("You joined the family kitchen")); });
      }}>
        <h3>{t("Join a family")}</h3>
        <label>{t("Family code")}<input value={code} onChange={e => setCode(e.target.value)} autoCapitalize="characters" /></label>
        <button className="btn primary" type="submit" disabled={busy || !code.trim()}>{t("Join")}</button>
      </form>

      <div className="card form">
        <h3>{t("Your data")}</h3>
        <p className="small">{t("Everything you do is saved in your account: your kitchen, family, plan, food diary, saved dishes, calorie goal, chats with Chef and your support requests. Sign in on any phone or computer and it's all there.")}</p>
        <p className="muted small">{t("🧹 Kept for 6 months: meals in the diary, saved dishes, AI recipes and chats are deleted 6 months after their date, and support requests 6 months after they're resolved. An account nobody signs in to for 6 months is deleted with its data. Your kitchen, family and plan stay while you use Ballava.")}</p>
        <p className="small"><a href="/privacy">{t("Privacy policy")}</a>{t(": what Ballava keeps, who sees it, and your rights.")}</p>
        <p className="small"><a href="/terms">{t("Terms of use")}</a>{t(": the rules for using Ballava, and what it can't promise.")}</p>
        <button className="btn ghost" disabled={busy} onClick={() => run(async () => download(await api('account/export')))}>{t("Download my data")}</button>
        <details>
          <summary className="danger">{t("Delete my account")}</summary>
          <p className="small">{t("This permanently deletes your account. If nobody else is in your family, your family's data is deleted too. This cannot be undone.")}</p>
          <label>{t("Type DELETE to confirm")}<input value={confirm} onChange={e => setConfirm(e.target.value)} /></label>
          <button className="btn bachao" disabled={busy || confirm !== 'DELETE'} onClick={() => run(async () => { await api('account/delete', { confirm }); wipeDevice(); signedOut(); })}>{t("Delete forever")}</button>
        </details>
      </div>
    </div>
  );
}
