# Put Ballava online

About an hour, the first time. Everything here is free except the domain name.

| What | Tool | Cost | Why |
|---|---|---|---|
| Sign-in and database | **Supabase** | Free: 500 MB, 50,000 users a month | Email codes, password reset, Google, and a Postgres database, in one place |
| Hosting | **Render** | Free: 750 hours a month (enough for one app all month) | Runs your Dockerfile, updates itself when you push to GitHub, https included |
| Emails (sign-in codes) | **Resend** | Free: 3,000 a month, 100 a day | Supabase's own sender is only for testing |
| Google button | **Google Cloud** (sign-in only) | Free | "Continue with Google" |
| Domain and DNS | **Cloudflare** | About $10-11 a year for a .com | No one gives a .com away free. Until then: `something.onrender.com`, free |
| Keeping it awake | **UptimeRobot** or **cron-job.org** | Free | Free apps fall asleep; free databases pause |
| Error reports | **Sentry** | Free: 5,000 errors a month, one person | Emails you when something breaks, on the server or on a phone |
| Backups | **GitHub Actions** | Free | A locked copy of the database every week |

You can stop after step 3 with a working website, and do the rest any day.

## 1. Supabase: sign-in and database (15 minutes)

1. Make an account at [supabase.com](https://supabase.com) and a **New project**. Region: **Southeast Asia (Singapore)**. Save the database password it gives you somewhere safe.
2. **Turn the Data API off:** Integrations > Data API > *Enable Data API* off. Ballava doesn't use it. (Ballava also locks its own tables every time it starts, so this is a second lock on the same door.)
3. Copy these into a private note. You need them in step 2:
   - **Connect** (top of the page) > the **Direct** tab > **Session pooler**: the address with port **5432** and `pooler` in it. [This link](https://supabase.com/dashboard/project/_?showConnect=true&connectTab=direct&method=session) opens it. Only see *Transaction pooler*? Copy that one and change `6543` to `5432`. Put your database password in its place in the address (forgot it? *Reset database password*, also under Connect). This is `DATABASE_URL`. If the password has symbols like `@ / # :`, choose a new one with only letters and numbers.
   - **Connect** also shows the project URL, like `https://abcd.supabase.co` (`SUPABASE_URL`).
   - **Settings > API Keys:** the **publishable** key (`SUPABASE_PUBLISHABLE_KEY`) and a **secret** key (`SUPABASE_SECRET_KEY`). Create them there if there are none yet.
4. **Authentication > Sign In / Providers > Email:** *Confirm email* **on** (important: it's what stops anyone claiming someone else's address), minimum password length **8**.
5. **Authentication > Emails > Templates:** replace *Confirm sign up* with [deploy/emails/confirm-signup.html](deploy/emails/confirm-signup.html), *Reset password* with [deploy/emails/reset-password.html](deploy/emails/reset-password.html), and *Magic link* with [deploy/emails/sign-in-code.html](deploy/emails/sign-in-code.html) (for **Sign in with a code instead**). Each email has a button link and a 6-digit code: people tap the link, or type the code in Ballava (handy when the email is on another device). They only take effect once you use your own email sender (step 4): [since June 2026](https://supabase.com/changelog/46599-changes-to-email-template-customisation-on-free-tier), new free projects on Supabase's own sender send its standard email, with a link instead of a code. Ballava works with both.

Never put the secret key or the database password in GitHub, in a message, or anywhere but Render's settings.

## 2. Render: hosting (15 minutes)

1. Push this project to GitHub (`main`). Nothing secret is in it: `.env`, `data/` and backups are left out.
2. Make an account at [render.com](https://render.com) with your GitHub, then **New > Blueprint** and choose the repository. It reads [render.yaml](render.yaml).
3. It asks for the values from step 1, plus `ANTHROPIC_API_KEY` (Claude, for AI Chef: [platform.claude.com](https://platform.claude.com) > API Keys). Leave `SITE_DOMAIN` empty for now. **Apply**. (Using Gemini instead? In Render's **Environment** tab set `AI_PROVIDER` to `gemini` and add `GEMINI_API_KEY`.)
4. After some minutes your site is at `https://<name>.onrender.com`. Open it.
5. Back in Supabase, **Authentication > URL Configuration:** Site URL `https://<name>.onrender.com`, and add the redirect URL `https://<name>.onrender.com/**`.

Try it: create an account. Until you set up emails (step 4), Supabase's own sender only emails addresses in your Supabase team (2 an hour), so use the email you signed up to Supabase with.

## 3. Your admin, and the data you already have (10 minutes)

The online database is new and empty. On your computer, in this folder (PowerShell):

```powershell
# Save what is in your Docker app (it holds private family data: keep it safe)
docker compose exec -T web python manage.py export_data /tmp/backup.json
docker compose cp web:/tmp/backup.json backup.json

# Put it into Supabase. Paste your own DATABASE_URL between the quotes.
.venv\Scripts\python -m pip install -r requirements.txt
$env:DATABASE_URL = "postgresql://postgres.xxxx:password@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres"
.venv\Scripts\python manage.py migrate
.venv\Scripts\python manage.py import_data backup.json
Remove-Item Env:DATABASE_URL
Remove-Item backup.json
```

It refuses if the online database already has accounts, so nothing is ever overwritten: do this **before** creating accounts online (or delete them first). Your admin sign-in comes along. Starting fresh instead? Run `manage.py createsuperuser` in place of `import_data`.

People who already had a Ballava account sign in online with the **same email** (create account, or Google): they get everything they had. Old passwords aren't used any more. Admins still sign in at `/admin` with their own password.

## 4. Your own domain (20 minutes, about $10-11 a year)

1. Buy it at [Cloudflare](https://www.cloudflare.com/products/registrar/) (sold at cost, privacy included). Check there that the name is free to buy. If `ballava.com` is taken, try `.in`, `.app`, `getballava.com`...
2. In Render: your service > **Settings > Custom Domains > Add** your domain (www is added for you).
3. In Cloudflare > DNS: remove any `AAAA` records, then add two records, both **DNS only** (grey cloud): `CNAME  @  <name>.onrender.com` and `CNAME  www  <name>.onrender.com`. Under SSL/TLS choose **Full**.
4. Wait for Render to say *Verified* and *Certificate issued*. https is automatic.
5. In Render > **Environment**, set `SITE_DOMAIN` to your domain (`ballava.com`). WhatsApp vote links use it from then on.
6. In Supabase > Authentication > **URL Configuration**: Site URL `https://ballava.com`, and add the redirect URL `https://ballava.com/**`.

**Emails from "Ballava", to everyone, without a domain:** make a new Gmail address just for this, switch on 2-Step Verification, and create an app password at [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords). In Supabase > [SMTP settings](https://supabase.com/dashboard/project/_/auth/smtp): sender name `Ballava`, sender email and username = that Gmail address, host `smtp.gmail.com`, port `465`, password = the app password without spaces. Gmail allows about 500 emails a day. Set the subjects under Email Templates too.

**Emails from your own address** (needs the domain): make an account at [resend.com](https://resend.com), add the domain and copy the DNS records it shows into Cloudflare. Then in Supabase > Authentication > **Emails > SMTP Settings**: host `smtp.resend.com`, port `465`, user `resend`, password = a Resend API key, sender `hello@ballava.com`. Supabase then allows 30 emails an hour; raise it under *Rate Limits* when you need to. **Then paste the two email templates (step 1) again**: they work from now on.

## 5. "Continue with Google" (10 minutes)

1. [console.cloud.google.com](https://console.cloud.google.com) > new project > **Google Auth Platform**. Fill in the app name and your email, audience **External**.
2. **Clients > Create > Web application.** Authorized JavaScript origins: your site's address. Authorized redirect URIs: your site's address with a `/` at the end (`https://ballava.com/`, and `https://www.ballava.com/` too if people use www; `https://<name>.onrender.com/` until you have a domain).
3. Supabase > Authentication > **Sign In / Providers > Google**: switch on, paste the client ID and secret.
4. Render > **Environment**: set `GOOGLE_CLIENT_ID` to the same client ID. Then Google's "Choose an account" says *to continue to ballava.com*. Without it, Ballava reaches Google through Supabase, which needs the redirect URI `https://<project-ref>.supabase.co/auth/v1/callback` too (Supabase shows it on its Google page), and Google then names your Supabase address instead.
5. In Google, **Publish app**, so anyone can use it. (It may ask for a link to a privacy page.)

The button appears on the sign-in screen by itself within 5 minutes.

**Your name and logo on Google's screen (optional).** Google Auth Platform > **Branding**: add the logo, and the links: *Application home page* `https://your-domain/about`, *Privacy policy* `https://your-domain/privacy`, *Terms of service* `https://your-domain/terms`, and under *Authorized domains* keep only your own domain (remove any `supabase.co` redirect URI and domain left from before). Then **Verify branding**. It takes Google a few days. Afterwards the screen says *to continue to Ballava*, with your logo.

## 6. Keep it awake

A free Render app sleeps after 15 minutes without visitors, and takes up to a minute to wake. A free Supabase project pauses after a week without use. One free monitor fixes both: at [uptimerobot.com](https://uptimerobot.com) or [cron-job.org](https://cron-job.org), open `https://your-address/api/health` every 10 minutes. It also emails you when the site is down. (Render's rules don't mention such pings either way. If they ever mind, the app simply sleeps.) The same check also sends the daily phone alerts on time, if you've set them up (step 7).

## 7. Phone alerts (optional, 5 minutes)

A short daily message on the family's phones: food about to go off or gone off, staples running low, special days. On your computer, run `.venv\Scripts\python manage.py vapid_keys`. In Render, **Environment**, add `VAPID_PRIVATE_KEY` with the value it printed, and `VAPID_SUBJECT` as `mailto:` and your email (push services use it if something's wrong). Save; Render restarts the app. Then in the app: **Settings → 🔔 Phone alerts**. Keep the key: a new one means everyone turns alerts on again. More in the README, "Phone alerts".

## 8. Weather picks (nothing to do)

Families who pick their city in **Settings → 🌦️ Season and weather** get pakodas on rainy days and coolers on hot ones. The weather comes from [MET Norway](https://api.met.no), free (businesses included), with no key or account. Its terms ask each request to name the app and a contact, so Ballava sends your site's address, which Render fills in. To give an email instead, add `WEATHER_CONTACT` in Render's **Environment**. To turn the weather off, add `WEATHER_URL` with the value `off`. No weather showing? Render's **Logs** have a line starting "Weather for" with the reason. More in the README, "Seasonal and weather picks".

## 9. Sign-in codes by WhatsApp and SMS (optional, about an hour plus waiting for approvals)

With this, people can sign in with their mobile number, and email accounts can get their code on WhatsApp or by SMS instead of by email (to the number saved in **Account**). Each way switches on by itself once its keys are in Render's **Environment**; set up one or both. Codes only go to Indian (+91) numbers unless you add `PHONE_COUNTRY_CODES` (for example `91,971`): bots that request codes to foreign numbers can run up a bill fast. Each number can get 5 codes an hour, and each address 20.

**WhatsApp (Meta's WhatsApp Cloud API, about ₹0.12 a code plus GST, no DLT registration).** Meta lets only a **verified business** make the code template (step 3), so start verification first: it can take a few days.
1. At [business.facebook.com](https://business.facebook.com), make a business portfolio with **India** as its country (businesses outside India pay a much higher rate for codes to Indian numbers). In its settings, **Security Center > Start verification**, with your business's legal name, address and a document such as a GST, Udyam (MSME) or shop and establishment certificate. At [developers.facebook.com](https://developers.facebook.com/apps), **Create app**, choose the WhatsApp use case and your business portfolio.
2. **WhatsApp > API Setup:** add a phone number for Ballava to send from (one that isn't already on WhatsApp) and verify it. Copy its **Phone number ID** (`WHATSAPP_PHONE_ID`).
3. **WhatsApp Manager > Message templates > Create template:** category **Authentication**, name `ballava_code`, button **Copy code**. Add the languages you want (English, and Hindi, Telugu or Tamil if you like); Meta writes the words itself ("123456 is your verification code."). Wait for **Active** (usually minutes).
4. A token that doesn't expire: **Business settings > Users > System users > Add** (role Admin), **Assign assets** > your app and your WhatsApp account (full control), then **Generate token** with `whatsapp_business_messaging` and `whatsapp_business_management`. That's `WHATSAPP_TOKEN`. Keep it secret, like a password.
5. In Render, **Environment**: `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_ID`, and `WHATSAPP_LANGUAGES` with the template's languages, English first (for example `en,hi,te,ta`). If you named the template differently, also `WHATSAPP_TEMPLATE`.
6. Add a payment method in WhatsApp Manager (in rupees). If **Authentication** is greyed out in step 3, the business isn't verified yet: SMS and email codes work meanwhile.

**SMS (Twilio, about ₹7 a code, $0.083, no DLT paperwork).** That's 60 times WhatsApp's price, and a code in Hindi, Telugu or Tamil costs 2 to 3 times more, because SMS fits fewer of those letters in one message. Keep WhatsApp as the main way and SMS as the backup.
1. Make an account at [twilio.com](https://www.twilio.com) and **upgrade** it (add about $20 of credit). A trial account only sends to 5 numbers you verify, and can't send Ballava's own message text.
2. Copy the **Account SID** (`TWILIO_SID`) and **Auth Token** (`TWILIO_TOKEN`) from the Console. Buy a number (**Phone Numbers > Buy a number**, one that can send SMS) for `TWILIO_FROM`, or use a Messaging Service id (starts with `MG`).
3. **Messaging > Settings > Geo permissions:** tick **India** only (and any country in `PHONE_COUNTRY_CODES`).
4. In Render, **Environment**: `TWILIO_SID`, `TWILIO_TOKEN`, `TWILIO_FROM`.

Twilio reaches Indian numbers over its international route, which needs no DLT registration. For a cheaper Indian sender later, you'd register on DLT (business documents, 1-2 weeks) and switch.

To try it all on your own computer first: `OTP_DEV_MODE=1` in `.env` (with `DJANGO_DEBUG=1`) shows each code on screen instead of sending it.

## 10. Error reports (5 minutes, recommended)

1. Make an account at [sentry.io](https://sentry.io) (the free *Developer* plan). It asks where to keep your data: **EU (Germany)** or **US**. Either works; the privacy policy names the one you pick.
2. **Create project**, platform **Django**, and copy the **DSN** it shows (an address like `https://abc123@o456.ingest.de.sentry.io/789`). It isn't a password, but keep it out of GitHub anyway.
3. Render > **Environment**: add `SENTRY_DSN` with that address. Save; Render restarts the app.
4. Sentry emails you the first time each new error happens. It never receives who it was, cookies or what people typed (README, "Error reports"). Without Sentry, errors are still in Render's **Logs**.

## 11. Weekly backups (10 minutes)

Supabase's free plan keeps no backups, so GitHub makes one every Sunday, locked with a passphrase only you know.
1. Make a passphrase of **20 characters or more** (a password manager can make one), and save it there. Lost passphrase = backups nobody can open.
2. GitHub > your repository > **Settings > Secrets and variables > Actions > New repository secret**, twice: `DATABASE_URL` (the same Session pooler address as in Render) and `BACKUP_PASSPHRASE`.
3. **Actions > Weekly backup > Run workflow.** In a minute or two it's green, and the run has a **ballava-backup** file under *Artifacts*. GitHub keeps each one for 90 days.

To restore one into a **new, empty** database: download and unzip the artifact, then
```powershell
.venv\Scripts\python manage.py restore_backup ballava-2026-12-14.backup   # asks for the passphrase, writes ballava-2026-12-14.json
$env:DATABASE_URL = "the new database's address"
.venv\Scripts\python manage.py migrate
.venv\Scripts\python manage.py import_data ballava-2026-12-14.json
Remove-Item ballava-2026-12-14.json   # it holds families' private data
Remove-Item Env:DATABASE_URL
```
Because the repository is public, anyone can download the artifacts, but each one is encrypted with your passphrase (README, "Backups"). If the repository has no new commits for 60 days, GitHub pauses the schedule and emails you; **Enable workflow** turns it back on.

## 12. When the app is on Google Play

Render > **Environment**: add `PLAY_STORE_URL` with the app's Play Store address. The home page (`/about`) then shows a **Get it on Google Play** button. Give the Play Console `https://your-domain/about` as the website and `https://your-domain/privacy` as the privacy policy.

## What free doesn't include

- **Backups you can rewind to any minute.** Step 11 makes one a week. Supabase's paid plan adds daily backups and, as an extra, point-in-time recovery.
- **Speed.** Render's free plan has a tenth of a processor. Pages are quick; planning a week takes about 3 seconds; the first visit after sleeping, up to a minute. Their paid plans remove the sleeping.
- **A promise.** Free services can be slow, paused or changed. When real families depend on Ballava, pay for hosting first, then the database.

## If something isn't right

| You see | Do this |
|---|---|
| The deploy fails with `DATABASE_URL must look like...` or a password error | Use the **Session pooler** address, with your password filled in |
| `Set DJANGO_SECRET_KEY` | Render > Environment: add `DJANGO_SECRET_KEY`, any 50+ random characters |
| `SUPABASE_PUBLISHABLE_KEY holds a SECRET key` | The two keys are swapped. Make a new secret key in Supabase, since that one was in the wrong place |
| "Emails can't be sent to this address yet" | Step 4, *Emails from "Ballava"* |
| "We couldn't send the email just now" when creating an account | Supabase couldn't hand the email to your sender. Supabase > **Logs > Auth** says why: usually a wrong Gmail app password (16 letters, no spaces), a sender email that isn't the Gmail address itself, or with Resend a domain it hasn't verified yet. Fix it in step 4's SMTP settings and try again: nothing was saved |
| The email has a link but no code | Supabase is using its own sender, which sends its standard email. Set up your own sender (step 4), then paste the two templates (step 1.5) again. The link works meanwhile |
| The link in the email opens `localhost` or "page not found" | Supabase > Authentication > URL Configuration: Site URL and redirect URL as in step 2.5 (or 4.6 with your domain) |
| No weather in the app | Render > your service > **Logs**: search "Weather for", which says why |
| Google says `redirect_uri_mismatch` | Step 5's redirect URIs must match exactly: your address with `/` at the end (with `GOOGLE_CLIENT_ID`), or Supabase's (without). `www.` counts as a different address |
| Back from Google, an error about the ID token or its audience | `GOOGLE_CLIENT_ID` in Render must be the same client ID as in Supabase's Google page |
| After Google you land on the wrong address | Supabase > URL Configuration: add your address with `/**` at the end |
| "An account with this email already exists" | Supabase > Email provider: switch *Confirm email* on |
| A code on WhatsApp never arrives | The number may not be on WhatsApp: tap **Send by SMS instead**. Otherwise check the template is **Active**, and Render > **Logs** for "WhatsApp code failed" (Meta's reason follows) |
| "We could not send the code by SMS" | Render > **Logs**: "SMS code failed" says why. Usually no credit, a trial account, or India not ticked in Twilio's Geo permissions |
| "Codes can't be sent to numbers in that country yet" | Add the country code to `PHONE_COUNTRY_CODES` (and to Twilio's Geo permissions) |
| Changes don't show | Render > your service > Events: wait for *Deploy live*, then reload |
| The weekly backup fails with "Add the DATABASE_URL and BACKUP_PASSPHRASE secrets" | Step 11.2: both secrets, spelled exactly so, under **Actions** secrets (not *Environments* or *Codespaces*) |
| The backup fails to connect | `DATABASE_URL` must be the Session pooler address (port 5432), as in Render. The Direct address doesn't work from GitHub |
| No emails from Sentry | Check `SENTRY_DSN` is set in Render, then Sentry > **Alerts**: there should be a rule that emails you on a new issue (Sentry offers one when you make the project; add it if not) |

Moving elsewhere later is easy: it's an ordinary Docker image and an ordinary Postgres database. Any host that runs Docker works with the same settings (`PORT`, `DJANGO_SECRET_KEY`, `DJANGO_SECURE=1`, `DATABASE_URL`, `SITE_DOMAIN`, and the Supabase ones).
