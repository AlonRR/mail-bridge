# mail-bridge

- **The job is in `docs/brief.md`; the design is `docs/design.md`.** Read both first.
- **The design was approved on 27 Nov 2026 (A12).** Build to it; a change to a decision goes back to
  the owner. The approval and each decision are
  recorded in `docs/design.md` with their ID and date.
- **Mail is untrusted input.** Never put a mail body in a bus message, a log line, a test fixture or a
  commit. A subject reaches a bus message only shortened, stripped and labelled untrusted.
- **Read-only mail access.** No permission that can move, delete, send or mark mail.
- **`fyi` only** from the bridge; `request` or `blocking` needs the owner's yes.
- **Secrets:** the owner signs in personally (`mail-bridge login`). Never run a sign-in, or handle a
  token, client secret or app password, through a tool call.
- **Nothing private in git** (`publish: maybe`): no real addresses, keywords, mail, account or
  client ids. Tests use made-up mail under reserved example domains.
- Python with `uv`, dependencies in `pyproject.toml`, test-first commits.
