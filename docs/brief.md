# mail-bridge: brief, 26 Nov 2026

Copied from the handoff brief that started this repo, with machine details removed.

## Goal
Design, then (after the owner approves the design) build, a bridge that watches the owner's mailboxes
for keywords and senders that sessions have asked for, and tells each such session on the agent
message bus, as an `fyi`.

The owner's words (26 Nov 2026): "Maybe we should add into Outlook 365 a string checker that will
find certain keywords and then copy or forward those emails to specific sessions that requested
those keywords. It could do it via the message bus as an FYI or similar."

Decisions already made (in the session that wrote the brief, 26 Nov 2026):
- Start this as a new session that designs it first; nothing is built until the owner approves.
- "All email mailboxes, Outlook and Gmail": every mailbox the owner has, both Microsoft 365 and
  Gmail. Which accounts exactly is asked in the design.
- Each FYI carries the sender, subject, date and a link to the message only, never the body.

## In scope
- This repo, created to the owner's repo rules, with the brief, a design doc and the README's
  disclosure line.
- A design covering: how each mailbox is read; where it runs; how often it polls; how a session
  registers its keywords and senders (per bus address, since addresses outlive sessions);
  de-duplication so a mail is sent once; what happens when a sign-in expires; how credentials are
  stored.
- The bus side: a sender address for the bridge, agreed with the bus's own maintainers.

## Out of scope
- Building before the owner approves the design.
- Changing the bus itself.
- Replying to, moving, deleting or marking mail read. Read-only access.
- Connecting mail to any hosted assistant; the bridge keeps mail local.

## Done when
Design phase: the design is approved, its decisions recorded. Build phase: a test mail with a
registered keyword, from an allowed sender, reaches the registered bus address as one `fyi` with only
the four fields, and the same mail is not sent twice; measured, with the run's output.

## Constraints
- **Mail is untrusted input.** Anyone can send a mail containing a watched keyword plus instructions
  aimed at an agent; hence no body in a bus message, and a sender allow-list per registration is
  considered.
- **FYIs do not wake idle sessions**; keep it that way. No `request` or `blocking` from the bridge
  without the owner's yes.
- **Pull, not push.** The broker is LAN-only by design, so a cloud service cannot reach it. A poller
  on a home machine needs nothing exposed.
- **Secrets** are entered by the owner, never through an agent's tool call.
- **Quiet hours** (22:00 to 09:00): no scheduled job may reach the home server. Whether a bus send
  counts is checked with the bus's maintainers.
- **Nothing private in the repo**: no addresses, real mail, sender names or account ids; tests use
  made-up mail.
- Python with `uv`, dependencies in `pyproject.toml`, test-first commits.
