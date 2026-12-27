#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEST="${1:-$ROOT/backups}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
ARCHIVE="$DEST/joiara-$STAMP.tar.gz"

mkdir -p "$DEST" "$DEST/tmp-$STAMP"
trap 'rm -rf "$DEST/tmp-$STAMP"' EXIT

if [ -f "$ROOT/data/joiara.db" ]; then
  if command -v sqlite3 >/dev/null 2>&1; then
    sqlite3 "$ROOT/data/joiara.db" ".backup '$DEST/tmp-$STAMP/joiara.db'"
  else
    cp "$ROOT/data/joiara.db" "$DEST/tmp-$STAMP/joiara.db"
    [ -f "$ROOT/data/joiara.db-wal" ] && cp "$ROOT/data/joiara.db-wal" "$DEST/tmp-$STAMP/" || true
    [ -f "$ROOT/data/joiara.db-shm" ] && cp "$ROOT/data/joiara.db-shm" "$DEST/tmp-$STAMP/" || true
  fi
fi

if [ -d "$ROOT/data/uploads" ]; then
  cp -a "$ROOT/data/uploads" "$DEST/tmp-$STAMP/uploads"
fi
if [ -d "$ROOT/data/requests" ]; then
  cp -a "$ROOT/data/requests" "$DEST/tmp-$STAMP/requests"
fi

tar -czf "$ARCHIVE" -C "$DEST/tmp-$STAMP" .
echo "Backup written: $ARCHIVE"
echo "Restore: stop backend, extract into ./data, restart."
