#!/bin/sh
# Nightly database backup: a compressed pg_dump into /backups, keeping the last $KEEP_DAYS days.
# Copy /backups off the server too (rclone to S3/Backblaze/Google Drive): see docs/PRODUCTION_SECURITY.md.
set -eu
KEEP_DAYS="${KEEP_DAYS:-14}"
while true; do
  f="/backups/gymos-$(date +%Y%m%d-%H%M).sql.gz"
  if pg_dump -h db -U gymos -d gymos --no-owner | gzip > "$f.tmp"; then
    mv "$f.tmp" "$f" && echo "backup ok: $f ($(du -h "$f" | cut -f1))"
  else
    rm -f "$f.tmp"; echo "BACKUP FAILED $(date)" >&2
  fi
  find /backups -name 'gymos-*.sql.gz' -mtime +"$KEEP_DAYS" -delete
  sleep 86400
done
