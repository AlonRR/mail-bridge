# mail-bridge

- **The job is in `docs/brief.md`; the design is `docs/design.md`.** Read both first.
- **The design was approved on 27 Nov 2026 (A12).** Build to it; a change to a decision goes back to
  the owner. The approval and each decision are
  recorded in `docs/design.md` with their ID and date.
- **Mail is untrusted input.** Never put a mail body in a bus message, a log line, a test fixture or a
  commit. A subject reaches a bus message only shortened, stripped and labelled untrusted.
- **Read-only mail access.** No permission that can move, delete, send or mark mail.
- **`fyi` by default.** A registration may ask for `request` or `blocking` when its session needs
  to be woken (the owner, 28 Nov 2026). `fyi` stays the recommended one. Sign-in-expiry and
  registration notices are always `fyi`.
- **Sessions register themselves** (D47 (a), D48 (a), 1 Dec 2026), over the register key fixed to
  `serve-register` (subscribe, unsubscribe, list only); no approval item, and the owner's admin
  session gets an `fyi` for each registration added or removed.
- **Secrets:** the owner signs in personally (`mail-bridge login`). Never run a sign-in, or handle a
  token, client secret or app password, through a tool call.
- **Nothing private in git** (going public, `.repo-status`; D33 (a), 28 Nov 2026): no real addresses, keywords, mail, account or
  client ids. Tests use made-up mail under reserved example domains.
- Python with `uv`, dependencies in `pyproject.toml`, test-first commits.
- **The push gate's "assigned credential value" rule** matches `token`, `secret`, `password` or `api_key`
  followed by `=` or `:` and six or more characters, in code too: assigning a reader's
  `get_token` attribute from a parameter of the same name was refused. Name such things `auth`, not `*token`, rather than annotating the line (27 Nov 2026).
- **The owner's setup steps are `docs/setup.md`.** The bridge runs on a Linux container on the
  home server (D22 (a), 27 Nov 2026), installed by `deploy/push.sh`; its settings are `config.toml`
  in the service user's `~/.local/state/mail-bridge`. Never read `google-client.json` or anything
  under `grants/` there through a tool. The old `%LOCALAPPDATA%\mail-bridge` copy on the desktop
  is unused.
- **Public on GitHub** (`AlonRR/mail-bridge`, remote `github`, since 28 Nov 2026; its Pages site is the
  Google consent screen's home page and privacy link). Its own sessions may push `main` there,
  fast-forward only, after the Gitea push, never forced, the secret gate on (A36, 28 Nov 2026:
  "36 y"). Anything else to GitHub (tags, releases, other branches) is still the owner's.
