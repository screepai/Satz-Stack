#!/usr/bin/env bash
# Set up Satz Stack alongside Syntax Stack: clone into /opt/stacks/satz-stack if missing,
# or back up an existing directory and turn it into a checkout. Install a cron job every 5 minutes.
#
# Run as the owner of the stack directory (or its parent when missing), with docker access:
#   ssh <user>@<server> 'bash -s' < deploy/server-setup.sh
#
# Existing directories are backed up to ~/satz-stack-backup-<date>.tgz before checkout.
# Untracked server files such as .env (tutor token) stay in place. Safe to re-run.
# Env names stay SYNTAX_STACK_*: REPO defaults to https://github.com/screepai/Syntax-Stack.git,
# BRANCH to main, DIR to /opt/stacks/satz-stack, PORT to 8001 (see update.sh).
set -euo pipefail

REPO="${SYNTAX_STACK_REPO:-https://github.com/screepai/Syntax-Stack.git}"
BRANCH="${SYNTAX_STACK_BRANCH:-main}"
DIR="${SYNTAX_STACK_DIR:-/opt/stacks/satz-stack}"
LOG="$HOME/satz-stack-update.log"

for cmd in git docker curl flock crontab; do
  command -v "$cmd" >/dev/null || { echo "Missing '$cmd' on the server; install it first." >&2; exit 1; }
done
DIR="$(readlink -m "$DIR")"
case "$DIR" in
  /opt/stacks/syntax-stack|/opt/stacks/syntax-stack/*)
    echo "Refusing to modify the live Syntax Stack directory: $DIR" >&2; exit 1 ;;
esac

if [[ -d "$DIR" ]]; then
  backup="$HOME/satz-stack-backup-$(date +%Y%m%d-%H%M%S-%N).tgz"
  tar -czf "$backup" -C "$(dirname "$DIR")" "$(basename "$DIR")"
  echo "Backup: $backup"
else
  mkdir -p "$(dirname "$DIR")"
  git clone -q --branch "$BRANCH" --single-branch "$REPO" "$DIR"
fi

cd "$DIR"
if [[ ! -d .git ]]; then
  git init -q -b "$BRANCH"
  git remote add origin "$REPO"
fi
git remote set-url origin "$REPO"
git fetch -q origin "$BRANCH"
# -f: the files already here came from release bundles; GitHub is the source of truth now.
git checkout -q -f -B "$BRANCH" "origin/$BRANCH"
echo "Checkout: $(git log -1 --format='%h %s')"

# Always invoked through bash: git stores the script without the executable bit, and every
# `git reset --hard` in update.sh would strip a chmod +x again.
bash deploy/update.sh --force

line="*/5 * * * * bash $DIR/deploy/update.sh >> $LOG 2>&1"
( crontab -l 2>/dev/null | grep -vF "$DIR/deploy/update.sh" || true; echo "$line" ) | crontab -
echo "Cron: $line"
echo "Setup finished. Push to $BRANCH and the server picks it up within 5 minutes (log: $LOG)."
