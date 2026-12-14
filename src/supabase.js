// Talks to Supabase Auth (email with a code, password reset, Google). Used only when the server has it switched on.
// Nothing from Supabase is kept on this device: the short-lived token it gives goes straight to our own server
// (api('auth/supabase')), which starts the normal Ballava session.

const MESSAGES = {
  invalid_credentials: 'That email or password is not right.',
  email_not_confirmed: 'Please confirm your email first. We can send you a new code.',
  user_already_exists: 'An account with this email already exists. Please sign in.',
  email_exists: 'An account with this email already exists. Please sign in.',
  otp_expired: 'That code is not right, or it has expired. Please check it, or ask for a new one.',
  weak_password: 'Please choose a stronger password (at least 8 characters, not a common one).',
  same_password: 'That is already your password. Please choose a different one.',
  over_email_send_rate_limit: 'Too many emails were sent just now. Please wait a few minutes and try again.',
  over_request_rate_limit: 'Too many tries. Please wait a few minutes and try again.',
  signup_disabled: 'New accounts are closed right now.',
  email_address_invalid: 'Please enter a valid email address.',
  email_address_not_authorized: "Emails can't be sent to this address yet. (For the owner: set up custom SMTP in Supabase.)",
  user_banned: 'This account cannot sign in.',
  otp_disabled: 'No account uses this email yet. Create one instead.',
};
// Supabase couldn't hand the email to its sender (a wrong SMTP password, a sender address the mail service doesn't allow...).
// It answers 500 "Error sending confirmation email" (or "...recovery email"); its Auth logs say exactly why.
const EMAIL_NOT_SENT = "We couldn't send the email just now. Please try again in a few minutes. (For the owner: check the email sender (SMTP) settings and the Auth logs in Supabase.)";

async function call(config, path, body, { method = 'POST', token } = {}) {
  let res;
  try {
    res = await fetch(config.url + path, {
      method, headers: { 'Content-Type': 'application/json', apikey: config.key, ...(token ? { Authorization: 'Bearer ' + token } : {}) },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch { throw new Error('The sign-in service could not be reached. Please check your connection and try again.'); }
  let data = {};
  try { data = await res.json(); } catch { /* an empty answer */ }
  if (!res.ok) {
    const code = data.error_code || data.error || '';
    const notSent = res.status >= 500 && /error sending/i.test(String(data.msg || data.message || ''));
    throw Object.assign(new Error(MESSAGES[code] || (notSent ? EMAIL_NOT_SENT : res.status === 429 ? MESSAGES.over_request_rate_limit
      : data.msg || data.error_description || 'Signing in did not work. Please try again.')), { code: notSent ? 'email_not_sent' : code });
  }
  return data;
}

const back = () => location.origin + '/';

/** A token straight away, or null when an emailed code must be typed first. Throws `user_already_exists` for a taken email. */
export async function signUp(config, { email, password, name }) {
  const data = await call(config, `/signup?redirect_to=${encodeURIComponent(back())}`, { email, password, data: { name } });
  if (data.access_token) return data.access_token;
  // The email already has an account. With "Confirm email" on, Supabase still answers as if it made a new one, but sends
  // nothing; the user it describes has no ways to sign in. Say so, instead of waiting for an email that never comes.
  const identities = (data.user || data).identities;
  if (Array.isArray(identities) && identities.length === 0) throw Object.assign(new Error(MESSAGES.user_already_exists), { code: 'user_already_exists' });
  return null;
}
export const signIn = (config, { email, password }) => call(config, '/token?grant_type=password', { email, password }).then(d => d.access_token);
export const resendCode = (config, email) => call(config, `/resend?redirect_to=${encodeURIComponent(back())}`, { email, type: 'signup' });
export const sendReset = (config, email) => call(config, `/recover?redirect_to=${encodeURIComponent(back())}`, { email });
// A code to sign in without the password (Supabase's "magic link" email; its template needs {{ .Token }} for the code: DEPLOY.md).
export const sendSignInCode = (config, email) => call(config, `/otp?redirect_to=${encodeURIComponent(back())}`, { email, create_user: false });
/** `type`: 'signup', 'recovery' or 'email' (a sign-in code). */
export const checkCode = (config, { email, token, type }) => call(config, '/verify', { email, token: token.trim(), type }).then(d => d.access_token);
export const setPassword = (config, token, password) => call(config, '/user', { password }, { method: 'PUT', token });
// Our own session has started, so this sign-in at Supabase isn't needed any more.
export const finish = (config, token) => call(config, '/logout?scope=local', null, { token }).catch(() => {});

// ---- Google
// With Google's client ID (config.googleClientId): the browser goes to Google itself and comes straight back here with
// Google's signed ID token, which Supabase then checks. Google's account chooser names this site, not the Supabase project.
// The token is bound to this browser: Google signs in the hash of a random nonce, and only this browser holds the nonce.
// Without it: through Supabase, coming back with a one-time code that only this browser holds the key to use.
const GOOGLE = 'https://accounts.google.com/o/oauth2/v2/auth';
const NONCE = 'ballava.nonce';
const VERIFIER = 'ballava.pkce';
const base64 = bytes => btoa(String.fromCharCode(...bytes)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
const sha256 = text => crypto.subtle.digest('SHA-256', new TextEncoder().encode(text)).then(b => new Uint8Array(b));
export async function startGoogle(config) {
  if (config.googleClientId) {
    const nonce = base64(crypto.getRandomValues(new Uint8Array(32)));
    const hashed = Array.from(await sha256(nonce), b => b.toString(16).padStart(2, '0')).join(''); // Supabase compares hex
    localStorage.setItem(NONCE, nonce);
    location.href = `${GOOGLE}?${new URLSearchParams({ client_id: config.googleClientId, redirect_uri: back(), response_type: 'id_token', scope: 'openid email profile', nonce: hashed })}`;
    return;
  }
  const verifier = base64(crypto.getRandomValues(new Uint8Array(48)));
  const challenge = base64(await sha256(verifier));
  localStorage.setItem(VERIFIER, verifier);
  location.href = `${config.url}/authorize?${new URLSearchParams({ provider: 'google', redirect_to: back(), code_challenge: challenge, code_challenge_method: 's256' })}`;
}
async function finishGoogle(config, code) {
  const verifier = localStorage.getItem(VERIFIER);
  localStorage.removeItem(VERIFIER);
  if (!verifier) throw new Error('Please sign in again from this browser.');
  return (await call(config, '/token?grant_type=pkce', { auth_code: code, code_verifier: verifier })).access_token;
}
async function finishGoogleIdToken(config, idToken) {
  const nonce = localStorage.getItem(NONCE);
  localStorage.removeItem(NONCE);
  if (!nonce) throw new Error('Please sign in again from this browser.');
  return (await call(config, '/token?grant_type=id_token', { provider: 'google', id_token: idToken, nonce })).access_token;
}

// ---- Coming back from Google, or from a link in an email
let returned = null;
/** Call once, before the app starts: takes the sign-in details out of the address bar. */
export function captureReturn() {
  const query = new URLSearchParams(location.search);
  const hash = new URLSearchParams(location.hash.replace(/^#\/?/, ''));
  if (hash.get('id_token')) returned = { idToken: hash.get('id_token') }; // straight back from Google
  else if (hash.get('access_token')) returned = { token: hash.get('access_token'), type: hash.get('type') || '' };
  else if (query.get('code')) returned = { code: query.get('code') };
  else if (query.get('error') || hash.get('error')) {
    const from = query.get('error') ? query : hash;
    returned = { error: from.get('error_code') === 'otp_expired' ? 'That link has expired or was already used. Please sign in, or ask for a new code.' : from.get('error_description') || 'Signing in was cancelled.' };
  }
  if (returned) window.history.replaceState(null, '', location.pathname);
}
export const hasReturned = () => !!returned;
/** {token, type} from what came back, once. Throws when it failed. */
export async function takeReturned(config) {
  const r = returned;
  returned = null;
  if (!r) return null;
  if (r.error) throw new Error(r.error);
  if (r.idToken) return { token: await finishGoogleIdToken(config, r.idToken), type: 'google' };
  return r.token ? r : { token: await finishGoogle(config, r.code), type: 'google' };
}
