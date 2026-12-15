-- Two database accounts (PLAN.md Phase 13). Run once as root:  sudo mysql < deploy/database-accounts.sql
-- after replacing both passwords. The API uses internconnect_app, which cannot change tables or other databases.
-- manage.py init (creating and adding tables) runs with internconnect_admin, only during an update.
CREATE DATABASE IF NOT EXISTS internconnect CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;

CREATE USER IF NOT EXISTS 'internconnect_app'@'localhost' IDENTIFIED BY 'CHANGE-app-password';
GRANT SELECT, INSERT, UPDATE, DELETE ON internconnect.* TO 'internconnect_app'@'localhost';

CREATE USER IF NOT EXISTS 'internconnect_admin'@'localhost' IDENTIFIED BY 'CHANGE-admin-password';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, REFERENCES ON internconnect.* TO 'internconnect_admin'@'localhost';

-- The backup script reads with this account.
CREATE USER IF NOT EXISTS 'internconnect_backup'@'localhost' IDENTIFIED BY 'CHANGE-backup-password';
GRANT SELECT, LOCK TABLES, SHOW VIEW, TRIGGER, EVENT ON internconnect.* TO 'internconnect_backup'@'localhost';
GRANT PROCESS ON *.* TO 'internconnect_backup'@'localhost';
FLUSH PRIVILEGES;
