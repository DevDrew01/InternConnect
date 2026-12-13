#!/bin/sh
# Proves a backup can be restored, without touching the live database (PLAN.md Phase 13: "tested backups").
# Restores the newest backup into a scratch database, compares row counts of the main tables, then removes the scratch
# copy. Run as root once a month and after every change to the backup:  sudo sh deploy/restore-test.sh
set -eu
FILE=$(ls -1t /var/backups/internconnect/internconnect-*.sql.gz | head -n 1)
SCRATCH=internconnect_restore_test
echo "Restoring $FILE into $SCRATCH"
mysql -e "DROP DATABASE IF EXISTS $SCRATCH; CREATE DATABASE $SCRATCH CHARACTER SET utf8mb4;"
gunzip -c "$FILE" | mysql "$SCRATCH"
for table in student_accounts coordinator_accounts partner_accounts student_batches student_attendance \
             internship_applications narrative_reports resume_bullets vault_letters audit_events; do
  printf '%-26s live %8s   restored %8s\n' "$table" \
    "$(mysql -N -e "SELECT COUNT(*) FROM internconnect.$table" 2>/dev/null || echo '-')" \
    "$(mysql -N -e "SELECT COUNT(*) FROM $SCRATCH.$table" 2>/dev/null || echo '-')"
done
mysql -e "DROP DATABASE $SCRATCH;"
echo "Restore test finished; the scratch copy was removed. Counts may differ by what changed since the backup."
