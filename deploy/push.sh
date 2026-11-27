#!/usr/bin/env bash
# Stream this clone's committed tree to the container and run install.sh there, as root.
#   deploy/push.sh <ssh-host>
# Ships HEAD only (git archive), so local edits and untracked files never leave the machine.
set -euo pipefail
host=${1:?usage: deploy/push.sh <ssh-host>}
cd "$(git rev-parse --show-toplevel)"
git diff --quiet HEAD || echo "note: uncommitted changes are not shipped" >&2
git archive --format=tar HEAD |
  ssh "$host" 'rm -rf /opt/mail-bridge/src.new && mkdir -p /opt/mail-bridge/src.new &&
    tar -x -C /opt/mail-bridge/src.new && rm -rf /opt/mail-bridge/src &&
    mv /opt/mail-bridge/src.new /opt/mail-bridge/src'
ssh "$host" 'bash -s' < deploy/install.sh
echo "shipped $(git rev-parse --short HEAD) to $host"
