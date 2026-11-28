#!/usr/bin/env bash
# Install or update mail-bridge on its Linux container. Run as root on the container, on stdin:
#   deploy/push.sh <node> <ctid>   (from a clone: streams the tree, then runs this)
# Idempotent: a second run updates the code and leaves the data folder alone.
# It never touches a sign-in grant, the bus config or a key.
set -euo pipefail
# pct exec's PATH has no /usr/local/bin, where the container keeps uv and the bus client.
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

SRC=/opt/mail-bridge/src
VENV=/opt/mail-bridge/venv
DATA=/var/lib/mail-bridge
UNIT_DIR=/etc/systemd/system

id mail-bridge >/dev/null || { echo "no user mail-bridge: the container build makes it" >&2; exit 1; }
[ -d "$SRC/src/mail_bridge" ] || { echo "no source at $SRC: run deploy/push.sh" >&2; exit 1; }
UV=$(command -v uv || true)
[ -n "$UV" ] || UV=$(getent passwd mail-bridge | cut -d: -f6)/.local/bin/uv
[ -x "$UV" ] || { echo "uv not found" >&2; exit 1; }

# Data folder: owner only. It is the user's home, a volume left out of backups. The bridge's
# own files go in ~/.local/state/mail-bridge (paths.py); made here so the owner can copy the
# Google client file in before the first run.
install -d -o mail-bridge -g mail-bridge -m 700 "$DATA" "$DATA/.local" "$DATA/.local/state" \
  "$DATA/.local/state/mail-bridge" "$DATA/.ssh"
chmod 700 "$DATA"
[ "$(getent passwd mail-bridge | cut -d: -f7)" != /usr/sbin/nologin ] ||
  echo "warning: mail-bridge's shell is nologin, so the SSH read key cannot run" >&2

# Code and venv: root-owned, readable, so the service user cannot change its own code.
cd "$SRC"
UV_PROJECT_ENVIRONMENT="$VENV" "$UV" sync --frozen --no-dev --no-editable --quiet
chmod -R go-w /opt/mail-bridge

# `mail-bridge ...` as root runs it as the service user, with its home: for sign-ins and checks.
cat > /usr/local/bin/mail-bridge <<'EOF'
#!/bin/sh
# Installed by mail-bridge deploy/install.sh. Runs the bridge as its service user.
PATH=/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
export PATH
if [ "$(id -un)" = mail-bridge ]; then
  exec /opt/mail-bridge/venv/bin/python -m mail_bridge "$@"
fi
exec runuser -u mail-bridge -- env HOME=/var/lib/mail-bridge \
  /opt/mail-bridge/venv/bin/python -m mail_bridge "$@"
EOF
chmod 755 /usr/local/bin/mail-bridge

install -m 644 "$SRC/deploy/mail-bridge-poll.service" "$UNIT_DIR/"
install -m 644 "$SRC/deploy/mail-bridge-poll.timer" "$UNIT_DIR/"
systemctl daemon-reload
systemctl enable --now mail-bridge-poll.timer

"$VENV/bin/python" -c "import mail_bridge, sys; print('mail-bridge installed, python', sys.version.split()[0])"
systemctl list-timers mail-bridge-poll.timer --no-pager | head -3
