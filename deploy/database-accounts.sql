-- One school's database and three accounts (PLAN.md Phase 13 and 17C). Every school gets its own database and its own
-- accounts, so one school's login cannot read another's. Replace SCHOOL (the folder name with - written as _, for example
-- stjude) and the three passwords, then run once as root:
--   sed -e 's/SCHOOL/stjude/g' -e 's/CHANGE-app-password/.../' -e 's/CHANGE-admin-password/.../' -e 's/CHANGE-backup-password/.../' \
--       deploy/database-accounts.sql | sudo mysql
-- The API uses internconnect_SCHOOL_app, which cannot change tables or other databases.
-- manage.py init (creating and adding tables) runs with internconnect_SCHOOL_admin, only during an update.
CREATE DATABASE IF NOT EXISTS internconnect_SCHOOL CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;

CREATE USER IF NOT EXISTS 'internconnect_SCHOOL_app'@'localhost' IDENTIFIED BY 'CHANGE-app-password';
GRANT SELECT, INSERT, UPDATE, DELETE ON internconnect_SCHOOL.* TO 'internconnect_SCHOOL_app'@'localhost';

CREATE USER IF NOT EXISTS 'internconnect_SCHOOL_admin'@'localhost' IDENTIFIED BY 'CHANGE-admin-password';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, REFERENCES ON internconnect_SCHOOL.* TO 'internconnect_SCHOOL_admin'@'localhost';

-- The backup script reads with this account.
CREATE USER IF NOT EXISTS 'internconnect_SCHOOL_backup'@'localhost' IDENTIFIED BY 'CHANGE-backup-password';
GRANT SELECT, LOCK TABLES, SHOW VIEW, TRIGGER, EVENT ON internconnect_SCHOOL.* TO 'internconnect_SCHOOL_backup'@'localhost';
GRANT PROCESS ON *.* TO 'internconnect_SCHOOL_backup'@'localhost';
FLUSH PRIVILEGES;
