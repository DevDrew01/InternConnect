#!/bin/sh
# Nightly database backup (PLAN.md Phase 13). Everything the system keeps, uploaded files included, is in MySQL.
# Install: sudo install -m 750 deploy/backup.sh /usr/local/bin/internconnect-backup
#          /etc/internconnect/backup.cnf (chmod 600):  [client] user=internconnect_backup password=...
#          cron:  15 2 * * *  /usr/local/bin/internconnect-backup
# Copy /var/backups/internconnect to a second place (another machine or storage the school approves) as well:
# a backup on the same disk does not survive the disk. The dump holds personal data: keep its copies as private as the server.
set -eu
DIR=/var/backups/internconnect
KEEP_DAYS=30
mkdir -p "$DIR"
chmod 700 "$DIR"
FILE="$DIR/internconnect-$(date +%Y%m%d-%H%M%S).sql.gz"
mysqldump --defaults-extra-file=/etc/internconnect/backup.cnf --single-transaction --routines --no-tablespaces \
  internconnect | gzip -9 > "$FILE.partial"
mv "$FILE.partial" "$FILE"
chmod 600 "$FILE"
# Backups older than KEEP_DAYS days are removed, so the folder does not fill the disk.
find "$DIR" -name 'internconnect-*.sql.gz' -mtime +"$KEEP_DAYS" -delete
echo "Backup written: $FILE"
