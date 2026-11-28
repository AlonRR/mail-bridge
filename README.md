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

What never enters this repository: real registrations, mail, addresses, tokens or client ids. They live
in owner-only files on the machine it runs on. The repo holds code and a made-up example
([examples/subscriptions.example.toml](examples/subscriptions.example.toml)).

Licence: [MPL-2.0](LICENSE).

_Parts of this repository were drafted with the help of an LLM agent; reviewed and verified locally._
