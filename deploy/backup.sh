#!/bin/sh
# Nightly database backup of one school (PLAN.md Phase 13 and 17C). Everything the system keeps, uploaded files included,
# is in that school's MySQL database.
# Usage: internconnect-backup SCHOOL      (SCHOOL is the school's folder name under /etc/internconnect, for example stjude)
# Install: sudo install -m 750 deploy/backup.sh /usr/local/bin/internconnect-backup
#          /etc/internconnect/SCHOOL/backup.cnf (chmod 600):  [client] user=internconnect_SCHOOL_backup password=...
#          cron:  15 2 * * *  root /usr/local/bin/internconnect-backup SCHOOL   (one line per school)
# The database name is read from /etc/internconnect/SCHOOL/app.env (IC_DB_NAME), so a school is never backed up under
# another's name. Copy /var/backups/internconnect/SCHOOL to a second place (another machine or storage the school approves)
# as well: a backup on the same disk does not survive the disk. The dump holds personal data: keep its copies as private as the server.
set -eu
[ $# -eq 1 ] || { echo "Usage: $0 SCHOOL" >&2; exit 2; }
SCHOOL="$1"
case "$SCHOOL" in *[!a-z0-9-]*|'') echo "School name: lowercase letters, digits and - only." >&2; exit 2;; esac
CONF="/etc/internconnect/$SCHOOL"
[ -f "$CONF/app.env" ] || { echo "No $CONF/app.env" >&2; exit 2; }
DB=$(sed -n 's/^IC_DB_NAME=//p' "$CONF/app.env" | head -n 1)
[ -n "$DB" ] || { echo "IC_DB_NAME is not set in $CONF/app.env" >&2; exit 2; }
DIR="/var/backups/internconnect/$SCHOOL"
KEEP_DAYS=30
mkdir -p "$DIR"
chmod 700 /var/backups/internconnect "$DIR"
FILE="$DIR/$DB-$(date +%Y%m%d-%H%M%S).sql.gz"
mysqldump --defaults-extra-file="$CONF/backup.cnf" --single-transaction --routines --no-tablespaces \
  "$DB" | gzip -9 > "$FILE.partial"
mv "$FILE.partial" "$FILE"
chmod 600 "$FILE"
# Backups older than KEEP_DAYS days are removed, so the folder does not fill the disk.
find "$DIR" -name "$DB-*.sql.gz" -mtime +"$KEEP_DAYS" -delete
echo "Backup written: $FILE"
