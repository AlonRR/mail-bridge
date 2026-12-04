# mail-bridge

Watches a person's mailboxes, read-only, for keywords and senders that agent sessions have registered,
and tells each such session with one `fyi` on an agent message bus: the sender, the subject, the date
and a link to the message. Never the body.

**Status:** design approved (27 Nov 2026); being built test-first. The design is
[docs/design.md](docs/design.md); the brief that started it is [docs/brief.md](docs/brief.md).

What it reads: Microsoft 365 / Outlook through Microsoft Graph, and Gmail through the Gmail API, with
read-only permissions. It runs as a scheduled poller on a small Linux server at home (a systemd timer),
so nothing on the home network is exposed to the internet. Setting it up: [docs/setup.md](docs/setup.md).
What it does with mail: [PRIVACY.md](PRIVACY.md).

**Calendar (read-only).** `mail-bridge add-calendar <name>` and `login <name>` set up a separate
`Calendars.Read` sign-in. Then:

- `mail-bridge events [--days N] [--json [--full]]` prints the coming events sorted by start (N is 1 to 60,
  default 14). With `--json` it is a list of objects with exactly the keys `title`, `start`, `end`
  (ISO 8601 with offset), `all_day` and `calendar`. Titles are untrusted text, stripped of control
  characters and never shortened. `--json --full` adds `uid`, `description`, `categories` and
  `modified` (null where the source has none); `--full` needs `--json`.
- `mail-bridge calendars` lists the calendar names, as a first check after signing in; a feed shows
  as `<name>: (feed)`.
- `mail-bridge subscribe --address A --name N --calendar <name>` registers a session for one
  `fyi` per poll when an event is added, changed or removed (subject `calendar change: N`).

**Feed (read-only).** A second kind of calendar source: an iCal feed, such as a Moodle calendar
export URL. `mail-bridge add-feed <name>` adds it; its URL holds an access key, so the owner writes
it to an owner-only file (`feeds/<name>.url` in the data folder) and the bridge never prints, logs
or stores it. The bridge fetches the feed with one GET, no more often than `[calendar] feed_minutes`
(default 30), keeps the last parse in `state.db`, and its events join `events` and the calendar
change signal beside the Outlook calendar (`subscribe --calendar <name>` works for a feed too).
Setup: [docs/setup.md](docs/setup.md), section 9.

The design is in [docs/design.md](docs/design.md), *Calendar*.

What never enters this repository: real registrations, mail, addresses, tokens or client ids. They live
in owner-only files on the machine it runs on. The repo holds code and a made-up example
([examples/subscriptions.example.toml](examples/subscriptions.example.toml)).

Licence: [MPL-2.0](LICENSE).

_Parts of this repository were drafted with the help of an LLM agent; reviewed and verified locally._
