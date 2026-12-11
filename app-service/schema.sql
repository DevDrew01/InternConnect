CREATE TABLE IF NOT EXISTS companies (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, name VARCHAR(200) NOT NULL, class_code VARCHAR(100) NOT NULL,
 UNIQUE KEY company_batch (name, class_code)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS login_attempts (
 attempt_key CHAR(64) PRIMARY KEY, failures INT NOT NULL DEFAULT 0,
 blocked_until DATETIME NULL, updated_at DATETIME NOT NULL,
 INDEX attempt_cleanup (updated_at)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS partner_accounts (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, email VARCHAR(254) NOT NULL UNIQUE, name VARCHAR(150) NOT NULL,
 password_hash VARCHAR(255) NOT NULL, company_id BIGINT NOT NULL,
 FOREIGN KEY (company_id) REFERENCES companies(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS posting_sessions (
 token_hash CHAR(64) PRIMARY KEY, account_id BIGINT NOT NULL, expires_at DATETIME NOT NULL,
 FOREIGN KEY (account_id) REFERENCES partner_accounts(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS partner_profiles (
 account_id BIGINT PRIMARY KEY, category VARCHAR(150) NOT NULL,
 avatar MEDIUMTEXT NOT NULL, status VARCHAR(20) NOT NULL DEFAULT 'pending', created_at DATETIME NOT NULL,
 FOREIGN KEY (account_id) REFERENCES partner_accounts(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS job_postings (
 id VARCHAR(64) PRIMARY KEY, company_id BIGINT NOT NULL, payload JSON NOT NULL,
 latitude DOUBLE NULL, longitude DOUBLE NULL, status VARCHAR(10) NOT NULL, posted_at DATE NOT NULL,
 FOREIGN KEY (company_id) REFERENCES companies(id), INDEX company_status (company_id, status)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS student_batches (
 code VARCHAR(100) PRIMARY KEY, program VARCHAR(150) NOT NULL,
 school VARCHAR(200) NOT NULL, theme VARCHAR(20) NOT NULL DEFAULT 'sky',
 status VARCHAR(20) NOT NULL DEFAULT 'active'
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS student_accounts (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, email VARCHAR(254) NOT NULL UNIQUE,
 password_hash VARCHAR(255) NOT NULL, name VARCHAR(150) NOT NULL,
 student_number VARCHAR(100) NOT NULL, class_code VARCHAR(100) NOT NULL,
 school_email VARCHAR(254) NOT NULL DEFAULT '', personal_email VARCHAR(254) NOT NULL DEFAULT '',
 avatar MEDIUMTEXT NOT NULL, status VARCHAR(20) NOT NULL DEFAULT 'pending',
 created_at DATETIME NOT NULL,
 FOREIGN KEY (class_code) REFERENCES student_batches(code)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS student_sessions (
 token_hash CHAR(64) PRIMARY KEY, account_id BIGINT NOT NULL, expires_at DATETIME NOT NULL,
 FOREIGN KEY (account_id) REFERENCES student_accounts(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS student_resumes (
 account_id BIGINT PRIMARY KEY, payload JSON NOT NULL, updated_at DATETIME NOT NULL,
 FOREIGN KEY (account_id) REFERENCES student_accounts(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS internship_applications (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, student_id BIGINT NOT NULL, posting_id VARCHAR(64) NOT NULL,
 company_id BIGINT NOT NULL, title VARCHAR(200) NOT NULL, internship BOOLEAN NOT NULL,
 resume_snapshot JSON NOT NULL, status VARCHAR(20) NOT NULL DEFAULT 'Pending',
 created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL,
 UNIQUE KEY student_posting (student_id,posting_id),
 FOREIGN KEY (student_id) REFERENCES student_accounts(id),
 FOREIGN KEY (posting_id) REFERENCES job_postings(id),
 FOREIGN KEY (company_id) REFERENCES companies(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS coordinator_accounts (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, email VARCHAR(254) NOT NULL UNIQUE,
 password_hash VARCHAR(255) NOT NULL, name VARCHAR(150) NOT NULL,
 program VARCHAR(150) NOT NULL, school VARCHAR(200) NOT NULL, theme VARCHAR(20) NOT NULL,
 school_email VARCHAR(254) NOT NULL DEFAULT '', personal_email VARCHAR(254) NOT NULL DEFAULT '',
 avatar MEDIUMTEXT NOT NULL, status VARCHAR(20) NOT NULL DEFAULT 'active', created_at DATETIME NOT NULL
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS coordinator_batches (
 class_code VARCHAR(100) PRIMARY KEY, coordinator_id BIGINT NOT NULL,
 term VARCHAR(150) NOT NULL DEFAULT 'Initial batch', created_at DATETIME NOT NULL,
 FOREIGN KEY (class_code) REFERENCES student_batches(code),
 FOREIGN KEY (coordinator_id) REFERENCES coordinator_accounts(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS coordinator_sessions (
 token_hash CHAR(64) PRIMARY KEY, account_id BIGINT NOT NULL, expires_at DATETIME NOT NULL,
 FOREIGN KEY (account_id) REFERENCES coordinator_accounts(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS official_placements (
 student_id BIGINT PRIMARY KEY, application_id BIGINT NOT NULL UNIQUE, coordinator_id BIGINT NOT NULL,
 schedule JSON NOT NULL, endorsement JSON NOT NULL, acceptance JSON NOT NULL, confirmed_at DATETIME NOT NULL,
 FOREIGN KEY (student_id) REFERENCES student_accounts(id),
 FOREIGN KEY (application_id) REFERENCES internship_applications(id),
 FOREIGN KEY (coordinator_id) REFERENCES coordinator_accounts(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS student_attendance (
 student_id BIGINT NOT NULL, work_date DATE NOT NULL, clock_in DATETIME(6) NOT NULL,
 clock_out DATETIME(6) NULL, payload JSON NOT NULL, review VARCHAR(20) NOT NULL DEFAULT '',
 reviewed_by BIGINT NULL, note JSON NULL, PRIMARY KEY(student_id,work_date),
 FOREIGN KEY(student_id) REFERENCES student_accounts(id),
 FOREIGN KEY(reviewed_by) REFERENCES coordinator_accounts(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS attendance_holidays (
 class_code VARCHAR(100) NOT NULL, holiday_date DATE NOT NULL, name VARCHAR(150) NOT NULL,
 kind VARCHAR(40) NOT NULL, created_by BIGINT NOT NULL, created_at DATETIME NOT NULL,
 PRIMARY KEY(class_code,holiday_date), FOREIGN KEY(created_by) REFERENCES coordinator_accounts(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS attendance_absences (
 student_id BIGINT NOT NULL, work_date DATE NOT NULL, review VARCHAR(20) NOT NULL DEFAULT '',
 reviewed_by BIGINT NULL, note JSON NULL, created_at DATETIME NOT NULL,
 PRIMARY KEY(student_id,work_date), FOREIGN KEY(student_id) REFERENCES student_accounts(id),
 FOREIGN KEY(reviewed_by) REFERENCES coordinator_accounts(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS attendance_attempts (
 id BIGINT AUTO_INCREMENT PRIMARY KEY, student_id BIGINT NOT NULL, attempted_at DATETIME(6) NOT NULL,
 action VARCHAR(3) NOT NULL, outcome VARCHAR(10) NOT NULL, reasons VARCHAR(200) NOT NULL DEFAULT '',
 distance_m INT NULL, accuracy_m DOUBLE NULL, radius_m INT NULL,
 INDEX attempts_student_time (student_id,attempted_at), FOREIGN KEY(student_id) REFERENCES student_accounts(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS classwork_tasks (
 id VARCHAR(64) PRIMARY KEY, class_code VARCHAR(100) NOT NULL, payload JSON NOT NULL,
 created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL,
 FOREIGN KEY(class_code) REFERENCES student_batches(code)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS narrative_reports (
 task_id VARCHAR(64) NOT NULL, student_id BIGINT NOT NULL, raw MEDIUMTEXT NOT NULL,
 bullet TEXT NOT NULL, status VARCHAR(30) NOT NULL, submitted_at DATETIME NOT NULL,
 version INT NOT NULL, feedback TEXT NOT NULL DEFAULT ('') , score DOUBLE NULL,
 grade_feedback TEXT NOT NULL DEFAULT (''), reviewed_by BIGINT NULL, reviewed_at DATETIME NULL,
 PRIMARY KEY(task_id,student_id), FOREIGN KEY(task_id) REFERENCES classwork_tasks(id),
 FOREIGN KEY(student_id) REFERENCES student_accounts(id),
 FOREIGN KEY(reviewed_by) REFERENCES coordinator_accounts(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS resume_drafts (
 task_id VARCHAR(64) NOT NULL, student_id BIGINT NOT NULL, report_version INT NOT NULL,
 method VARCHAR(30) NOT NULL, bullet_count INT NOT NULL, created_at DATETIME NOT NULL,
 PRIMARY KEY(task_id,student_id,report_version),
 FOREIGN KEY(task_id,student_id) REFERENCES narrative_reports(task_id,student_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS resume_bullets (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, task_id VARCHAR(64) NOT NULL, student_id BIGINT NOT NULL,
 report_version INT NOT NULL, position INT NOT NULL, source_text TEXT NOT NULL, draft VARCHAR(500) NOT NULL,
 final_text VARCHAR(500) NOT NULL, skills JSON NOT NULL, status VARCHAR(20) NOT NULL DEFAULT 'Pending',
 accuracy TINYINT NULL, clarity TINYINT NULL, professionalism TINYINT NULL, unsupported BOOLEAN NULL,
 created_at DATETIME NOT NULL, decided_by BIGINT NULL, decided_at DATETIME NULL,
 UNIQUE KEY(task_id,student_id,report_version,position),
 FOREIGN KEY(task_id,student_id,report_version) REFERENCES resume_drafts(task_id,student_id,report_version),
 FOREIGN KEY(decided_by) REFERENCES coordinator_accounts(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS resume_skipped (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, task_id VARCHAR(64) NOT NULL, student_id BIGINT NOT NULL,
 report_version INT NOT NULL, position INT NOT NULL, source_text TEXT NOT NULL, reason VARCHAR(30) NOT NULL,
 skills JSON NOT NULL, bullet_id BIGINT NULL, created_at DATETIME NOT NULL,
 UNIQUE KEY(task_id,student_id,report_version,position),
 FOREIGN KEY(task_id,student_id,report_version) REFERENCES resume_drafts(task_id,student_id,report_version),
 FOREIGN KEY(bullet_id) REFERENCES resume_bullets(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS resume_bullet_seals (
 bullet_id BIGINT PRIMARY KEY, student_id BIGINT NOT NULL, task_id VARCHAR(64) NOT NULL,
 content_hash CHAR(64) NOT NULL, sealed_at DATETIME NOT NULL, INDEX seal_student (student_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS resume_bullet_checks (
 bullet_id BIGINT PRIMARY KEY, warnings JSON NOT NULL, checked JSON NOT NULL, reason VARCHAR(300) NOT NULL
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS resume_bullet_corrections (
 bullet_id BIGINT PRIMARY KEY, action VARCHAR(10) NOT NULL, new_bullet_id BIGINT NULL, reason VARCHAR(300) NOT NULL,
 decided_by BIGINT NOT NULL, decided_at DATETIME NOT NULL, request_id BIGINT NULL, content_hash CHAR(64) NULL,
 UNIQUE KEY(new_bullet_id), FOREIGN KEY(bullet_id) REFERENCES resume_bullets(id),
 FOREIGN KEY(new_bullet_id) REFERENCES resume_bullets(id), FOREIGN KEY(decided_by) REFERENCES coordinator_accounts(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS resume_correction_requests (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, student_id BIGINT NOT NULL, task_id VARCHAR(64) NOT NULL, bullet_id BIGINT NULL,
 skipped_id BIGINT NULL, message VARCHAR(500) NOT NULL, status VARCHAR(10) NOT NULL DEFAULT 'Open', open_key VARCHAR(30) NULL,
 answer VARCHAR(300) NOT NULL DEFAULT '', created_at DATETIME NOT NULL, decided_by BIGINT NULL, decided_at DATETIME NULL,
 UNIQUE KEY(open_key), INDEX request_student (student_id,created_at), FOREIGN KEY(student_id) REFERENCES student_accounts(id),
 FOREIGN KEY(bullet_id) REFERENCES resume_bullets(id), FOREIGN KEY(skipped_id) REFERENCES resume_skipped(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS resume_codes (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, code CHAR(12) NOT NULL, student_id BIGINT NOT NULL, bullet_lines JSON NOT NULL,
 created_at DATETIME NOT NULL, withdrawn_at DATETIME NULL, UNIQUE KEY(code), INDEX code_student (student_id,created_at),
 FOREIGN KEY(student_id) REFERENCES student_accounts(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS program_settings (
 program VARCHAR(150) PRIMARY KEY, required_hours INT NOT NULL, updated_by BIGINT NOT NULL, updated_at DATETIME NOT NULL,
 FOREIGN KEY(updated_by) REFERENCES coordinator_accounts(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS resume_bullet_display (
 student_id BIGINT PRIMARY KEY, payload JSON NOT NULL, updated_at DATETIME NOT NULL,
 FOREIGN KEY(student_id) REFERENCES student_accounts(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS vault_verifications (
 letter_id BIGINT NOT NULL, version INT NOT NULL, verified_by BIGINT NOT NULL, verified_at DATETIME NOT NULL,
 PRIMARY KEY(letter_id,version), FOREIGN KEY(verified_by) REFERENCES coordinator_accounts(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS vault_change_requests (
 id BIGINT AUTO_INCREMENT PRIMARY KEY, company_id BIGINT NOT NULL, target VARCHAR(10) NOT NULL, target_id BIGINT NOT NULL,
 action VARCHAR(10) NOT NULL, requested_by_role VARCHAR(20) NOT NULL, requested_by_id BIGINT NOT NULL,
 state VARCHAR(10) NOT NULL DEFAULT 'pending', created_at DATETIME NOT NULL, decided_at DATETIME NULL, decided_by BIGINT NULL,
 INDEX request_company (company_id,state), INDEX request_target (target,target_id),
 FOREIGN KEY(company_id) REFERENCES companies(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS managed_companies (
 company_id BIGINT PRIMARY KEY, industry VARCHAR(150) NOT NULL DEFAULT '', contact VARCHAR(200) NOT NULL DEFAULT '',
 created_by BIGINT NOT NULL, created_at DATETIME NOT NULL,
 FOREIGN KEY(company_id) REFERENCES companies(id), FOREIGN KEY(created_by) REFERENCES coordinator_accounts(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS company_agreements (
 id BIGINT AUTO_INCREMENT PRIMARY KEY, company_id BIGINT NOT NULL, valid_until DATE NOT NULL, payload JSON NOT NULL,
 owner_role VARCHAR(20) NOT NULL, owner_id BIGINT NOT NULL, uploaded_at DATETIME NOT NULL,
 verified_by BIGINT NULL, verified_at DATETIME NULL, INDEX agreement_company (company_id),
 FOREIGN KEY(company_id) REFERENCES companies(id), FOREIGN KEY(verified_by) REFERENCES coordinator_accounts(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS placement_completions (
 student_id BIGINT PRIMARY KEY, completed_by BIGINT NOT NULL, completed_at DATETIME NOT NULL,
 FOREIGN KEY(student_id) REFERENCES student_accounts(id), FOREIGN KEY(completed_by) REFERENCES coordinator_accounts(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS notification_receipts (
 role VARCHAR(20) NOT NULL, account_id BIGINT NOT NULL, event_id CHAR(64) NOT NULL,
 read_at DATETIME NOT NULL, PRIMARY KEY(role,account_id,event_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS audit_events (
 id BIGINT AUTO_INCREMENT PRIMARY KEY, class_code VARCHAR(100) NOT NULL,
 actor_role VARCHAR(20) NOT NULL, actor_id BIGINT NOT NULL, subject_id BIGINT NOT NULL,
 resource_id VARCHAR(64) NOT NULL, action VARCHAR(200) NOT NULL, status VARCHAR(30) NOT NULL,
 created_at DATETIME NOT NULL, INDEX audit_batch_id (class_code,id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS student_alumni (
 student_id BIGINT PRIMARY KEY, source VARCHAR(20) NOT NULL, state VARCHAR(20) NOT NULL DEFAULT 'pending',
 graduation_year SMALLINT NOT NULL, requested_at DATETIME NOT NULL, decided_at DATETIME NULL, decided_by BIGINT NULL,
 FOREIGN KEY (student_id) REFERENCES student_accounts(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS vault_letters (
 id BIGINT AUTO_INCREMENT PRIMARY KEY, company_id BIGINT NOT NULL, student_id BIGINT NOT NULL,
 kind VARCHAR(20) NOT NULL, payload JSON NOT NULL, history JSON NOT NULL,
 owner_role VARCHAR(20) NOT NULL, owner_id BIGINT NOT NULL, version INT NOT NULL,
 updated_at DATETIME NOT NULL, UNIQUE KEY student_company_letter(company_id,student_id,kind),
 FOREIGN KEY(company_id) REFERENCES companies(id), FOREIGN KEY(student_id) REFERENCES student_accounts(id)
) ENGINE=InnoDB;
-- Emailed sign-up codes (email_codes.py, PLAN.md D12). Only hashes of codes and tokens are kept.
CREATE TABLE IF NOT EXISTS email_codes (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, email VARCHAR(254) NOT NULL, code_hash CHAR(64) NOT NULL,
 attempts INT NOT NULL DEFAULT 0, sent_at DATETIME NOT NULL, expires_at DATETIME NOT NULL,
 token_hash CHAR(64) NULL, token_expires_at DATETIME NULL, used_at DATETIME NULL,
 INDEX email_codes_email (email, sent_at), UNIQUE KEY email_codes_token (token_hash)
) ENGINE=InnoDB;

-- Interns whose personal data was removed 5 years after graduation (retention.py, PLAN.md Phase 13D, D8).
CREATE TABLE IF NOT EXISTS retention_removals (
 student_id BIGINT PRIMARY KEY, graduated_on DATE NOT NULL, removed_at DATETIME NOT NULL,
 FOREIGN KEY (student_id) REFERENCES student_accounts(id)
) ENGINE=InnoDB;

-- Alumni data deletion requests, approved or held by the coordinator (deletion_requests.py, PLAN.md row 34).
CREATE TABLE IF NOT EXISTS data_deletion_requests (
 student_id BIGINT PRIMARY KEY, state VARCHAR(10) NOT NULL, hold_reason VARCHAR(300) NOT NULL DEFAULT '',
 requested_at DATETIME NOT NULL, held_at DATETIME NULL, processed_at DATETIME NULL, decided_by BIGINT NULL,
 FOREIGN KEY (student_id) REFERENCES student_accounts(id), FOREIGN KEY (decided_by) REFERENCES coordinator_accounts(id)
) ENGINE=InnoDB;
