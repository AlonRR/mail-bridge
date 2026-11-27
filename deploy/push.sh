#!/usr/bin/env bash
# Stream this clone's committed tree to the container and run install.sh there, as root.
#   deploy/push.sh <node> <ctid>
# The container takes no root SSH; root reaches it through its Proxmox node with `pct exec`.
# Ships HEAD only (git archive), so local edits and untracked files never leave the machine.
# It reaches the home server, so not in quiet hours (22:00 to 09:00).
set -euo pipefail
node=${1:?usage: deploy/push.sh <node> <ctid>}
ctid=${2:?usage: deploy/push.sh <node> <ctid>}
case "$ctid" in *[!0-9]*) echo "ctid must be a number" >&2; exit 2 ;; esac
cd "$(git rev-parse --show-toplevel)"
git diff --quiet HEAD || echo "note: uncommitted changes are not shipped" >&2
git archive --format=tar HEAD |
  ssh "$node" "pct exec $ctid -- sh -c \"rm -rf /opt/mail-bridge/src.new && mkdir -p /opt/mail-bridge/src.new && tar -x -C /opt/mail-bridge/src.new && rm -rf /opt/mail-bridge/src && mv /opt/mail-bridge/src.new /opt/mail-bridge/src\""
ssh "$node" "pct exec $ctid -- bash -s" < deploy/install.sh
echo "shipped $(git rev-parse --short HEAD) to CT $ctid"
