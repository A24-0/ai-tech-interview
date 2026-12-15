#!/bin/sh
set -eu
umask 077
: "${PGDATABASE:?Specify the source database}"
: "${BACKUP_DIR:?Specify a private backup directory}"
mkdir -p "$BACKUP_DIR"
tmp=$(mktemp "$BACKUP_DIR/.interview.XXXXXXXX")
trap 'rm -f "$tmp"' EXIT
pg_dump --no-owner --no-acl -Fc -f "$tmp"
pg_restore --list "$tmp" >/dev/null
dest="$BACKUP_DIR/interview-$(date -u +%Y%m%dT%H%M%SZ)-$$.dump"
mv "$tmp" "$dest"
printf '%s\n' "$dest"
