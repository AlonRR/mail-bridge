# Setting up mail-bridge

The owner's steps, done once, by hand. None of them runs through an agent: every sign-in and every
secret is typed by the owner in their own terminal or browser. Run commands from the repo folder in
your own PowerShell window, not through an agent's `!` prompt, so sign-in codes stay out of any
transcript.

The data folder is `%LOCALAPPDATA%\mail-bridge`. Its `config.toml` holds the local settings
(bus addresses, Home Assistant URL and notify service, the Microsoft client id).

Checked 27 Nov 2026 from search summaries of the providers' help pages; a step that looks different
on screen is reported back rather than guessed.

## 1. Microsoft: one app registration for both Microsoft mailboxes

1. Open <https://entra.microsoft.com> and sign in with the personal Outlook account. Since 2024
   every registration lives in a directory; if the portal offers to create one, accept (it is free).
2. **App registrations → New registration.**
   - Name: `mail-bridge`.
   - Supported account types: **Accounts in any organizational directory and personal Microsoft
     accounts** (so the school account and the personal one both work).
   - Redirect URI: leave empty.
   - **Register.**
3. On the app's **Overview**, copy the **Application (client) ID**. It is not a secret. Put it in
   `config.toml` under `[graph]` as `client_id = "..."`.
4. **Authentication → Advanced settings → Allow public client flows: Yes → Save.** This allows the
   device-code sign-in with no client secret.
5. **API permissions → Add a permission → Microsoft Graph → Delegated permissions →** tick
   **Mail.Read** and **offline_access** → **Add permissions.** Do not add any permission that can
   send, move or delete mail.

If the school sign-in (step 4 below) says the app needs an administrator's approval, stop there:
that is a decision for the owner, not something to work around.

## 2. Google: one project for every Gmail account

1. Open <https://console.cloud.google.com>, signed in with the Gmail account that should own the
   project, and create a project named `mail-bridge`.
2. **APIs & Services → Library → Gmail API → Enable.**
3. **Google Auth Platform** (the OAuth consent screen) **→ Get started:** app name `mail-bridge`,
   your support email, audience **External**, your contact email → **Create.**
4. **Data access → Add or remove scopes:** add `https://www.googleapis.com/auth/gmail.readonly`
   (read-only) → **Update → Save.**
5. **Audience → Publish app → In production.** In *Testing* the sign-in expires every 7 days.
   The app stays unverified; that only means a warning screen at sign-in.
6. **Clients → Create client → Application type: Desktop app**, name `mail-bridge` → **Create →
   Download JSON.** Save it as `%LOCALAPPDATA%\mail-bridge\google-client.json`. Keep it out of
   git and out of chat.

## 3. Home Assistant: a token for the sign-in-expired notification

1. In Home Assistant, open your **profile** (bottom left) → **Security** → **Long-lived access
   tokens → Create token**, name `mail-bridge`, and copy it.
2. In your terminal: `uv run mail-bridge login ha`, and paste it at the hidden prompt. It goes to
   Windows Credential Manager.

## 4. Each mailbox

Mailbox names are short local labels: lowercase letters, digits and hyphens.

The school mailbox goes first, because it is the one most likely to stop: since November 2020 a
user in a work or school tenant cannot approve a new multitenant app from an unverified publisher
unless the school's own consent policy allows it. A screen saying the app **needs admin approval**
is that, and the next step is the owner's decision.

```powershell
uv run mail-bridge add-mailbox school graph
uv run mail-bridge login school         # prints a link and a code: open it, enter the code, sign in

uv run mail-bridge add-mailbox outlook graph
uv run mail-bridge login outlook

uv run mail-bridge add-mailbox gmail-1 gmail
uv run mail-bridge login gmail-1        # a browser opens: pick the account; on "Google hasn't
                                        # verified this app", Advanced -> Go to mail-bridge
# ...repeat add-mailbox and login for each Gmail account (gmail-2, gmail-3, ...)
```

A mailbox's first run reads nothing old: it starts from that moment.

## 5. Check

```powershell
uv run mail-bridge poll     # one run
uv run mail-bridge status   # each mailbox should say ok
```

## When a sign-in expires

The bridge stops reading that mailbox, sends one Home Assistant notification and one bus `fyi` to
the desktop's admin session (both wait for 09:00 at night), and carries on with the others. Run
`uv run mail-bridge login <mailbox>` again.
