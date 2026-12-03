"""The run log: JSON lines, outside git. Events carry refs, counts and ids only, never a subject,
sender, link or body (D9)."""

import json
from datetime import UTC, datetime
from pathlib import Path

ALLOWED = {
    "event", "time", "mailbox", "count", "matches", "queued", "held", "sent", "failed",
    "ref", "bus_id", "channel", "error", "registration", "duration_s", "kind", "reason",
    "sources", "days", "calendar", "added", "changed", "removed",  # calendar counts, never a title
}  # fmt: skip


class EventLog:
    def __init__(self, path: Path, clock=None):
        self.path = Path(path)
        self.clock = clock or (lambda: datetime.now(UTC))
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, event: str, **fields) -> None:
        bad = set(fields) - ALLOWED
        if bad:
            raise ValueError(f"log fields not allowed: {sorted(bad)}")
        rec = {"time": self.clock().isoformat(timespec="seconds"), "event": event, **fields}
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def tail(self, n: int = 200) -> list[dict]:
        if not self.path.exists():
            return []
        lines = self.path.read_text(encoding="utf-8").splitlines()[-n:]
        out = []
        for line in lines:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return out
