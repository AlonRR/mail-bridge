# Setting up mail-bridge

The owner's steps, done once, by hand. None of them runs through an agent: every sign-in, key and
secret is typed by the owner in their own terminal or browser, in your own terminal window, not
through an agent's `!` prompt, so sign-in codes stay out of any transcript.

The bridge runs on a small Linux container on the home server, on its SSD (D22 (a), 27 Nov 2026).
Below, `<node>` is the home server's SSH alias, `<ctid>` the container's number, `<ct-ip>` its
address and `<machine>` its bus machine name; all come from the home server's maintainers. The
container takes no root SSH: root reaches it through the node, as
`ssh -t <node> pct exec <ctid> -- <command>`, written `CT <command>` below. `pct exec`'s PATH
has no `/usr/local/bin`, so `CT mail-bridge ...` means
`ssh -t <node> pct exec <ctid> -- /usr/local/bin/mail-bridge ...`. Those steps reach the
home server, so do them between 09:00 and 22:00. On the container:

- the code is in `/opt/mail-bridge`, installed by `deploy/push.sh <node> <ctid>` from a clone at
  home;
- the service user `mail-bridge` has its home at `/var/lib/mail-bridge`, a volume left out of
  backups (D23 (a)); the bridge's files are in `~/.local/state/mail-bridge` there;
- as root, `mail-bridge <command>` runs the bridge as the service user;
- a systemd timer, `mail-bridge-poll.timer`, runs a poll every 5 minutes.

Checked 27 Nov 2026 from search summaries of the providers' help pages; a step that looks different
on screen is reported back rather than guessed.

## 1. Microsoft: one app registration for both Microsoft mailboxes

1. The registration needs a directory (an Entra tenant) to live in. A personal Outlook account
   has none: signed in at <https://entra.microsoft.com> it lands in Microsoft's own "Microsoft
   Services" tenant and is refused with `AADSTS50020` (found 28 Nov 2026; the portal offered no
   way to create one). The school's directory is no way round it: a student signing in to the
   Azure portal there was refused by the school's Conditional Access (error 53003, same day).
   So the registration lives in a directory of your own (D30 (a), 28 Nov 2026): at
   <https://portal.azure.com>, signed in with the personal account, sign up for the free Azure
   account, which makes a "Default Directory". Then open <https://entra.microsoft.com>, check the
   top right shows that directory, and go on.
2. **App registrations → New registration.**
   - Name: `mail-bridge`.
   - Supported account types: **Accounts in any organizational directory and personal Microsoft
     accounts** (so the school account and the personal one both work).
   - Redirect URI: leave empty.
   - **Register.**
3. On the app's **Overview**, copy the **Application (client) ID**. It is not a secret; it goes in
   the container's `config.toml` (step 4).
4. **Authentication → Advanced settings → Allow public client flows: Yes → Save.** This allows the
   device-code sign-in with no client secret.
5. **API permissions → Add a permission → Microsoft Graph → Delegated permissions →** tick
   **Mail.Read** and **offline_access** → **Add permissions.** Do not add any permission that can
   send, move or delete mail.

If the school sign-in (step 6 below) says the app needs an administrator's approval, stop there:
that is a decision for the owner, not something to work around.

## 2. Google: one project for every Gmail account

1. Open <https://console.cloud.google.com>, signed in with the Gmail account that should own the
   project, and create a project named `mail-bridge`.
2. **APIs & Services → Library → Gmail API → Enable.**
3. **Google Auth Platform** (the OAuth consent screen) **→ Get started:** app name `mail-bridge`,
   your support email, audience **External**, your contact email → **Create.**
4. **Data access → Add or remove scopes:** add `https://www.googleapis.com/auth/gmail.readonly`
   (read-only) → **Update → Save.**
5. **Branding:** Gmail's read-only scope is a restricted one, so Google wants a home page and a
   privacy policy link before the app can leave Testing (found 28 Nov 2026). Use this repo's GitHub
   Pages site: home page `https://<github-user>.github.io/mail-bridge/`, privacy policy
   `https://<github-user>.github.io/mail-bridge/PRIVACY.html`, authorized domain
   `<github-user>.github.io` → **Save.**
6. **Audience → Publish app → In production.** In *Testing* the sign-in expires every 7 days.
   The app stays unverified; that only means a warning screen at sign-in.
7. **Clients → Create client → Application type: Desktop app**, name `mail-bridge` → **Create →
   Download JSON.** Keep it out of git and out of chat. Step 4 copies it to the container.

## 3. Install on the container

From a clone of this repo at home, once the container exists:

```bash
deploy/push.sh <node> <ctid>   # ships the committed tree and runs deploy/install.sh as root
```

It is safe to run again: it updates the code and leaves the data folder alone.

## 4. Settings and the Google client file

Copy the Google client file in, owner-only, without it passing through a terminal:

```bash
ssh <node> 'pct exec <ctid> -- sh -c "umask 077 && cat > /root/gc.new && install -o mail-bridge -g mail-bridge -m 600 /root/gc.new /var/lib/mail-bridge/.local/state/mail-bridge/google-client.json && rm /root/gc.new"' < path/to/the/download.json
```

(`/dev/stdin` cannot be opened inside the unprivileged container, so `cat` reads the stream and
`install` sets the owner and mode; found on the first deploy, 28 Nov 2026.)

The settings file, `/var/lib/mail-bridge/.local/state/mail-bridge/config.toml`, holds no secret;
the bridge's maintainers can write it once the container's machine name and the client id are
known. Its shape:

```toml
[bus]
from = "<machine>/mail-bridge"
admin = "<admin session's bus address>"

[graph]
client_id = "<the Application (client) ID from step 1>"

[ha]
url = "http://<home assistant address>:8123"
service = "<notify service of the phone>"

[mail]
timezone = "Asia/Jerusalem"
read_limit = 8000
```

## 5. Home Assistant: a token for the sign-in-expired notification

1. In Home Assistant, open your **profile** (bottom left) → **Security** → **Long-lived access
   tokens → Create token**, name `mail-bridge`, and copy it.
2. `CT mail-bridge login ha`, and paste it at the hidden prompt. It is stored in an
   owner-only file on the container.

## 6. Each mailbox

Mailbox names are short local labels: lowercase letters, digits and hyphens.

The school mailbox goes first, because it is the one most likely to stop: since November 2020 a
user in a work or school tenant cannot approve a new multitenant app from an unverified publisher
unless the school's own consent policy allows it. A screen saying the app **needs admin approval**
is that, and the next step is the owner's decision.

Microsoft mailboxes sign in with a code you enter in your browser at home. A school that refuses
the code (error 53003) may still take a browser sign-in: add the redirect URI `http://localhost`
(platform *Mobile and desktop applications*) to the registration, then run
`CT mail-bridge login school --no-browser --port 8765` and paste back the `http://localhost:8765/...`
address the browser ends on, as for Gmail below (D31 (a), 28 Nov 2026).


```bash
CT mail-bridge add-mailbox school graph
CT mail-bridge login school       # prints a link and a code: open the link at home, enter the code
CT mail-bridge add-mailbox outlook graph
CT mail-bridge login outlook
```

Gmail signs in by pasting back the address your browser ends on:

```bash
CT mail-bridge add-mailbox gmail-1 gmail
CT mail-bridge login gmail-1 --no-browser --port 8765
```

Open the printed link at home and pick the account; on "Google hasn't verified this app", choose
Advanced, then Go to mail-bridge. The browser then ends on a `http://localhost:8765/...` page that
does not load. Copy that page's whole address and paste it at the hidden prompt; it holds a one-time
code, so keep it out of chat. Repeat for gmail-2, gmail-3, ...

A mailbox's first run reads nothing old: it starts from that moment.

## 7. The read key for sessions at home

Sessions on the home desktop fetch a matched mail's text with `mail-bridge read <ref>` over SSH,
through a key that can run nothing else (D24 (a), 27 Nov 2026). Since D52 (a) (3 Dec 2026) the same
key also runs `events` (see below). On the desktop:

```bash
ssh-keygen -t ed25519 -N "" -C mail-bridge-read -f ~/.ssh/mail-bridge-read
```

- `-t ed25519`: a small modern key. `-N ""`: no passphrase, so a session can use it unattended;
  what limits it is the line below, which lets it run only `read <ref>` and `events`, with no
  shell, no forwarding and no terminal.
- `-f`: its own file, so it is never offered for anything else.

Then put its public half on the container, behind the fixed command:

```bash
printf 'restrict,command="/opt/mail-bridge/venv/bin/python -m mail_bridge serve-read" %s\n' \
  "$(cat ~/.ssh/mail-bridge-read.pub)" |
  ssh <node> 'pct exec <ctid> -- sh -c "umask 077 && cat > /root/ak.new && install -o mail-bridge -g mail-bridge -m 600 /root/ak.new /var/lib/mail-bridge/.ssh/authorized_keys && rm /root/ak.new"'
```

And an entry in the desktop's `~/.ssh/config`:

```
Host mail-bridge-read
    HostName <ct-ip>
    User mail-bridge
    IdentityFile ~/.ssh/mail-bridge-read
    IdentitiesOnly yes
```

Take the container's host key over the trusted route, not on first use: read it through the node
and compare it with what the container offers before adding it (found 28 Nov 2026):

```bash
k=$(ssh <node> 'pct exec <ctid> -- cat /etc/ssh/ssh_host_ed25519_key.pub' | awk '{print $1, $2}' | tr -d '\r')
s=$(ssh-keyscan -t ed25519 <ct-ip> 2>/dev/null | grep -v '^#' | awk '{print $2, $3}' | tr -d '\r')
[ -n "$k" ] && [ "$k" = "$s" ] && echo "<ct-ip> $k" >> ~/.ssh/known_hosts
```

A session then runs `ssh mail-bridge-read read 7f3a9c`. Anything else is refused: checked on 28 Nov
2026 with `status`, a bad ref and no command (each refused, exit 2), and a port forward (refused as
"administratively prohibited").

The same key also runs `events` (D52 (a)): `ssh mail-bridge-read events --json --days 7` prints the
coming calendar events (section 9 sets the calendar up). Only `events`, `events --days N` (1 to 60)
and `events --json` are allowed, in any order; every other form is refused with exit 2. No change
to the key or its `authorized_keys` line is needed: the limit lives in `serve-read`.

### The register key

Sessions add and remove their own registrations through a second key, fixed to
`serve-register`, which allows `subscribe`, `unsubscribe` and `list` and nothing else (D48 (a),
1 Dec 2026). Make it as the read key, with its own file:

```bash
ssh-keygen -t ed25519 -N "" -C mail-bridge-register -f ~/.ssh/mail-bridge-register
```

Then add its line to the container's `authorized_keys`, keeping the read key's line:

```bash
printf 'restrict,command="/opt/mail-bridge/venv/bin/python -m mail_bridge serve-register" %s\n' \
  "$(cat ~/.ssh/mail-bridge-register.pub)" |
  ssh <node> 'pct exec <ctid> -- sh -c "umask 077 && cat >> /var/lib/mail-bridge/.ssh/authorized_keys"'
```

And a second entry in the desktop's `~/.ssh/config` (the host key is the one already taken):

```
Host mail-bridge-register
    HostName <ct-ip>
    User mail-bridge
    IdentityFile ~/.ssh/mail-bridge-register
    IdentitiesOnly yes
```

A session then runs, for example,
`ssh mail-bridge-register subscribe --address <its bus address> --name parcels --keyword "has shipped"`.
Checked on 1 Dec 2026: `status`, `read <ref>` and no command were each refused (exit 2); `list`
and a test registration added then removed worked, and each queued its notice to the admin
session.

## 8. Check

```bash
CT systemctl start mail-bridge-poll.service    # one run now
CT mail-bridge status                          # each mailbox should say ok
ssh mail-bridge-read status                          # must be refused
```

## 9. The calendar (D50 (a), 3 Dec 2026)

The bridge can read the owner's Outlook calendar, read-only, with its own sign-in that asks only for
`Calendars.Read`. The mail sign-ins are not touched and never ask for this permission. Consent is
given to the app, so what keeps them to mail is that the bridge never requests more for them.

1. In the Entra app registration of section 1: **API permissions**, **Add a permission**,
   **Microsoft Graph**, **Delegated permissions**, `Calendars.Read`. Nothing else, and no admin
   consent is needed on a personal account.
2. On the container, add the source, then sign in (in your own terminal, with `ssh -t`; the same
   `--no-browser --port N` form as for a mailbox works when the device code is refused):

   ```bash
   CT mail-bridge add-calendar outlook-cal
   CT mail-bridge login outlook-cal
   ```

   (`CT` stands for however you run `mail-bridge` on the container, as in the sections above.)
3. The first check, which shows whether a subscribed internet calendar (a Moodle iCal feed) appears
   in Graph at all:

   ```bash
   CT mail-bridge calendars
   CT mail-bridge events --days 7
   ```

4. A session asks for changes with `subscribe --calendar outlook-cal` over the register key
   (section 7), with no keywords. Settings in `config.toml`: `[calendar] days = 14` is how far
   ahead each poll looks (optional).
5. Sessions at home read the events over the read key: `ssh mail-bridge-read events --json`.

### The Moodle feed (D58 (a), 4 Dec 2026)

The bridge can also read the Moodle calendar itself, as an iCal feed, read-only. The feed's URL holds
an access key: whoever has it can read the calendar. It is written to an owner-only file by you, and
the bridge reads it only to make its request.

1. In Moodle: **Calendar**, **Import or export calendars**, **Export calendar**, choose **All
   events** (and the time span you want), then **Get calendar URL**. Copy the URL; do not send it
   to anyone, and do not put it in a chat or a file in git.
2. On the container, add the source (this also makes the owner-only `feeds` folder):

   ```bash
   CT mail-bridge add-feed moodle
   ```

3. Write the URL to its file without it passing through a terminal argument or the shell history.
   Run this, paste the URL and press Enter; it ends by itself once it has the line (the URL shows
   on your screen as you paste it, but is in no command line). Don't press Ctrl-D: in a Windows
   terminal it is no end of input, and keys pressed while it seemed stuck landed in the file
   (4 Dec 2026):

   ```bash
   ssh <node> 'pct exec <ctid> -- sh -c "umask 077 && head -n 1 > /root/feed.new && install -o mail-bridge -g mail-bridge -m 600 /root/feed.new /var/lib/mail-bridge/.local/state/mail-bridge/feeds/moodle.url && rm /root/feed.new"'
   ```

   (Same method as section 4. The folder must exist and belong to the service user, which
   `add-feed` takes care of; run it first. Only the file's first line is read. To renew the URL
   later, run the same line again: the bridge notices the newer file and reads at once.)
4. Check:

   ```bash
   CT mail-bridge calendars     # moodle: (feed)
   CT mail-bridge events --days 14
   ```

   `events` prints `moodle: fetched <time>` on stderr: the feed is fetched at most every
   `[calendar] feed_minutes` (default 30), so the list can be that old.
5. A session asks for changes with `subscribe --calendar moodle` over the register key, like any
   calendar. `events --json --full` also gives each event's `uid`, `description`, `categories` and
   `modified`.
6. If the key is revoked or Moodle shows a login page instead of the calendar, the bridge sends one
   admin `fyi` and one phone notice ("feed URL expired"). Export a new URL (step 1) and repeat step 3.
   A feed with no URL file yet waits quietly and sends no alert. The new dependency `icalendar` is
   in `uv.lock`, so the next `deploy/push.sh` installs it.

## When a sign-in expires

The bridge stops reading that mailbox, sends one Home Assistant notification and one bus `fyi` to
the desktop's admin session (both wait for 09:00 at night), and carries on with the others. Run
the mailbox's `login` again, as in step 6.
