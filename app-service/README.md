# Shared postings API

This MySQL service is separate from the AI service on port 8000. It stores accounts, batch ownership and approvals, login limits, shared postings with GPS coordinates, resumes, application snapshots, confirmed placements, attendance, classwork tasks, narrative reports, reviews and grades. Database accounts read these records across browsers. Signed endorsement and acceptance letters in student folders are shared through MySQL between the owning coordinator, company and student, including before deployment. Other document-vault types, broader audit coverage, alumni transitions and some other OJT controls still use prototype storage; see `docs/implementation-progress.md` for acceptance status and remaining work.

## Setup

Install and start MySQL Server. The app does not install or start MySQL for you. Initialize the schema with an account allowed to create the database and its tables. The runtime account only needs SELECT, INSERT, UPDATE and DELETE on this database.

From the repository root:

```powershell
ai-service\.venv\Scripts\python.exe -m pip install -r app-service\requirements.txt
$env:IC_DB_HOST = '127.0.0.1'
$env:IC_DB_PORT = '3306'
$env:IC_DB_NAME = 'internconnect'
$env:IC_DB_USER = 'your_database_user'
$env:IC_DB_PASSWORD = Read-Host 'Database password'
ai-service\.venv\Scripts\python.exe app-service\manage.py init
```

Provision an approved partner account from the server terminal. This asks for a password without echoing it. Use the student's exact class/batch code so postings appear in that batch:

```powershell
ai-service\.venv\Scripts\python.exe app-service\manage.py add-partner --email hr@example.com --name 'HR Representative' --company 'Example Company' --batch PHINMA-CS-2026
```

Partner browser registration creates a pending database account using an active coordinator-owned class code. Its coordinator approves or rejects it in Requests. The administration command above remains available for provisioning approved accounts. Browser-supplied company names and role flags cannot authorize shared writes. Passwords use salted PBKDF2 hashes; eight-hour session tokens are stored as hashes on the server. Incorrect credentials are rejected; a service outage shows an error without consuming an attempt.

After five failed passwords, that role/email is locked for five minutes. Partner limits are persisted in the MySQL `login_attempts` table and serialized with a row lock. Re-run `manage.py init` on existing installations to create this additional table, then restart the API. Browser login shows remaining attempts and a countdown. Correct credentials clear failures; expired locks start a new attempt cycle.

Student, coordinator and partner authentication and login limits are enforced by the server. There is no built-in demo login: an earlier version of this file documented one, but nothing in the code accepts it any more, and unknown email/password combinations never open a session. To try each role locally, create the development accounts described under "Development accounts" below.

## Coordinator accounts and batch ownership

Run `manage.py init` again to add coordinator tables, then restart the API. Register using the existing Coordinator pages and a NEW class code (the Generate button supplies one). Signup atomically creates the coordinator, initial batch and ownership link; duplicate email/code conflicts roll back the whole signup. Program, school and theme come from that account when it creates additional batches. A newly registered coordinator is active at once and can sign in; there is no approval step (removed 2026-11-30 at the project owner's request), so anyone who can open the sign-up page can become a coordinator and have interns and partners join their class. A sign-up saved as `pending` before this change is activated at its next successful sign-in, or with this command (in a terminal that has the `IC_DB_*` variables set):

```powershell
ai-service\.venv\Scripts\python.exe app-service\manage.py approve-coordinator --email coordinator@example.com
```

An older sign-up that is still pending can be removed instead (only while its class has no interns or partner companies; the rejection is written to the audit table) so the email and code can be used again. There is no command or screen that removes or blocks an active coordinator:

```powershell
ai-service\.venv\Scripts\python.exe app-service\manage.py reject-coordinator --email coordinator@example.com
```

While an older sign-up is still pending, nobody can join its class.

On the sign-in page, "Create an Account" shows two blocks, Intern and Organization; Organization then shows School Coordinator and Partnered Company. Each sign-up page has a small progress bar per page.

Alumni (PLAN.md Phase 7A/7B): the "Alumni" block reuses the intern sign-up pages and posts to `POST /api/auth/alumni/register` (needs the `student_alumni` table: run `manage.py init`). Graduates give no class code: they pick a program, and the request goes to the longest-standing open class of an approved coordinator for that program (refused if there is none). That coordinator checks school records and approves it in Requests. Approved alumni see and apply to full-time and part-time jobs from their coordinator's classes, and cannot clock in or submit reports.

Privacy notice: the last page of every sign-up shows it, and every register route refuses a request without `consent: true`. Acceptance is written to the audit trail with the notice version (`PRIVACY_NOTICE_VERSION` in `student_auth.py`; change it with the wording). Accounts made before 2026-12-15 were not asked. A company's attendance list leaves out photos, coordinates and the intern's explanation.

Sign-up order (PLAN.md Phase 12): interns and partner companies enter the class code first. The page checks it with `GET /api/auth/class-code/{code}` (public; returns only program, school, theme and coordinator name; at most 30 checks per address per 10 minutes, counted in the API process), then asks for names, then email and password, and the account is created from that last page, so the password is never kept in browser storage. Interns no longer choose a program: the class code decides it. Coordinators fill names, school and program, then theme (Blue by default) and class code, then email and password. Any ordinary email ending is accepted (`.com.ph`, `.ph`, `.org`, `.net` ...); interns whose school email is not `@phinmaed.com` see a note but can continue. Partner companies pick an industry from a fixed list (`partner_auth.INDUSTRIES`, same list on the page), and the coordinator's Requests card says when a sign-up joins a company name that already has accounts.

Sign in as Coordinator. Batch create/rename/archive/restore/delete and Close Batch now update MySQL. Each page validates the session and loads owned batches and student profiles before initializing the page. Students sign up using these class codes, and appear in Requests. Approve permits server login; Reject removes the pending signup so it can register again. The API denies changes to another coordinator's batches/students and prevents deleting populated or last remaining batches. Other OJT operations, partner-link approval, alumni approval and audit entries remain local prototype data.

Existing browser-only coordinators must register again; old local records are retained, but server login never trusts their local passwords. Only server-owned batches appear for a database coordinator. An existing batch previously added by the admin can be linked explicitly by an administrator using:

```powershell
ai-service\.venv\Scripts\python.exe app-service\manage.py assign-batch --email coordinator@example.com --code PHINMA-CS-2026
```

This accepts only an unowned batch or its current owner, and requires the coordinator's program to match. Public signup cannot claim an existing batch. Refresh the portal after assigning it. Restoring the preceding frontend/API version provides rollback while keeping all added tables and local records intact.

## Student accounts

Re-run `manage.py init` to add the student tables without deleting existing data. Register each batch in the server before students use its code. For the existing demo program:

```powershell
ai-service\.venv\Scripts\python.exe app-service\manage.py add-batch --code PHINMA-CS-2026 --program 'BS Computer Science' --school 'PHINMA - St. Jude College Dasmariñas Cavite'
```

Restart the API, then use the existing Student registration pages. Signup stores the identity and hashed password in MySQL and redirects to login with a pending-approval message. The class must exist on the server and be active, and its coordinator (if it has one) must be approved; the class decides the student's program. Repeated emails return a conflict. The UI email confirmation code remains the existing `123456` testing stub; this is not production email verification.

Use the coordinator's Requests page to approve students. The trusted server terminal also retains the administration command:

```powershell
ai-service\.venv\Scripts\python.exe app-service\manage.py approve-student --email student@example.com
```

Approved students can sign in from another browser using the same email/password. Passwords are never returned to the browser. Login creates an eight-hour session, page startup checks `/api/auth/student/me`, and logout revokes the session. Invalid/expired/pending sessions cannot hydrate the student portal. The browser caches profile data for existing OJT screens, without a password; those screens' records remain local. Only server approval updates permit a pending student's login.

Existing browser-only students must register through the website again to create a MySQL account. Their local data is retained; after a successful database login, a matching cached account has its old plaintext password removed. No automatic password import occurs. For rollback, preserve the database and local records and restore the preceding frontend/API version; none of the new tables replace or drop the prototype records.

Check student and partner auth behavior without touching live data:

```powershell
ai-service\.venv\Scripts\python.exe -B -m unittest discover -s app-service -p 'test_*.py'
```

Run focused auth regression checks with `ai-service\.venv\Scripts\python.exe -B -m unittest discover -s app-service -p test_login_lockout.py`.

Start the app API in the same terminal as the database environment variables:

```powershell
ai-service\.venv\Scripts\python.exe -m uvicorn main:app --app-dir app-service --host 0.0.0.0 --port 8001
```

The AI service stays in its own terminal on port 8000. Visit /health on port 8001: it must return status: ok and database: mysql. Health now checks all implemented account, session, batch, login-limit and posting tables without reading user records. Missing tables return a database-unavailable error; run `manage.py init` with the database setup credentials, then restart the API. This checks table availability, not a complete registration/approval flow. In development mode only (`$env:IC_ENV = 'development'`), API documentation is at /docs and any `localhost` or `127.0.0.1` website may call the API. `start-local.cmd` sets this mode; when you start the API yourself for local work, set it in the same terminal first. Without it the documentation pages are off and only the origins in `IC_APP_ALLOWED_ORIGINS` are allowed, so never set it on a public server. Restarting the API does not erase postings.

## Browser flow

Serve the site with `py -m http.server 5500`. Sign in as the provisioned Industry Partner through the normal login screen. Create a posting, enter a place name, capture GPS at the internship site, and save. Edit/close/reopen now writes to MySQL. Existing local postings are preserved and are not automatically uploaded.

In another browser, use a student account with the same class code, then open Job Matching. It loads open postings for that batch from the server, including companies absent from that student's local storage. Distance uses posting GPS first. Student coordinates remain in page memory and are not sent to either server.

On HTTP development pages the app API defaults to the website hostname on port 8001. For another device, open the website using the server computer's LAN address rather than localhost, and set IC_APP_ALLOWED_ORIGINS on the server to that website's exact origin, for example http://192.168.1.10:5500. Allow the needed ports through the firewall. GPS generally requires HTTPS on a LAN address; localhost works for local development.

For HTTPS deployment use a same-origin reverse proxy at /app-api, or set window.IC_APP_API_BASE before loading postings-api.js. Serve both site and API through HTTPS. Set IC_APP_ALLOWED_ORIGINS to exact permitted frontend origins when they differ. Keep MySQL accessible only to the API server.

If a student posting read fails, the app explicitly reports local browser fallback. Failed saves by a server-authenticated partner remain errors and are never silently saved locally. Public posting reads expose only posting/company information, not accounts or credentials.

## Development accounts

To try every portal on your own computer, create one account per role in a local database (run `manage.py init` first):

```powershell
$env:IC_DB_HOST = '127.0.0.1'; $env:IC_DB_USER = 'your_database_user'; $env:IC_DB_PASSWORD = Read-Host 'Database password'
ai-service\.venv\Scripts\python.exe app-service\manage.py dev-accounts
```

It creates a coordinator who owns the batch `DEV-CS-2026`, an approved student with a saved resume, a second student waiting for the coordinator's approval, an approved partner whose company has one open sample internship, and an approved alumnus with a saved resume. Emails are `dev.coordinator@example.com`, `dev.student@example.com`, `dev.student.pending@example.com`, `dev.partner@example.com` and `dev.alumni@example.com` (`example.com` is reserved and never reaches a real person). Passwords are random, are never printed, and are written to `.local/dev-accounts.txt`, which Git ignores; delete that file and the accounts when you are done. Existing accounts keep their password; add `--reset-passwords` to replace them. The command refuses any database host other than this computer. Alumni see only Full-time and Part-time jobs, and none is seeded: post one as the partner to have something in the alumnus's Job Matching.

Things to try: sign in as the coordinator and approve the pending student under Requests; sign in as the student and apply to the sample internship in Job Matching; sign in as the partner to review the applicant; then have the coordinator upload the signed scans and deploy the student to start attendance.

To check every role's use cases automatically, run `app-service/e2e_check.py` against the running API; `docs/testing-guide.md` explains it, lists a manual walkthrough per role and says what is not covered.

## Attendance rules

Re-run `manage.py init` (or `start-local.cmd -InitDatabase`) to add three tables without touching existing data: `attendance_holidays`, `attendance_absences` and `attendance_attempts`. Then restart the API.

- **Verification.** A time-in or time-out is saved as a flagged record, with the reasons stored, when the measured distance is beyond the site radius ("out of radius"), the reported GPS accuracy is worse than the limit ("low GPS accuracy"), or a time-in has no live photo ("missing photo"). Remote days skip the radius and accuracy checks. Flagged days earn no hours until the coordinator accepts them. A time-in on a holiday or an unscheduled day is saved as "Outside schedule" for the same review.
- **Defaults.** The geofence radius defaults to 150 m (thesis Chapter 3) and is set per site. The accuracy limit defaults to 100 m and can be changed with the `IC_GPS_ACCURACY_LIMIT_M` environment variable (a positive number of metres); this default is a development choice, not a thesis value.
- **Attempts log.** Every clock attempt that reaches the handler is written to `attendance_attempts` with its outcome (`accepted`, `flagged` or `rejected`), reasons, measured distance, reported accuracy and radius. Refused attempts (no deployment, already timed in, no open time-in, worksite not configured) are logged too, in their own transaction. Requests rejected by schema validation (for example impossible coordinates) are not logged. See "Camera-only photos" below.
- **Camera-only photos.** The page has no file picker, gallery, drop target or `capture` input; the photo is a frame drawn from the live `getUserMedia` stream. The server backs this up as far as a browser allows: `POST /api/student/attendance/challenge` issues a signed capture code (180 s, bound to the student, HMAC key per process, or `IC_CAPTURE_SECRET` when several workers run); the page prints the code and time onto the picture; a time-in photo without a valid, unexpired code of the same student is refused (400 "photo not live", logged); the photo must be a JPEG no larger than 480 x 960 (else 422); a JPEG carrying Exif camera metadata is saved but flagged "photo has camera metadata". The code is stored as `captureCode`. This is not proof of a camera: a script or a virtual camera can still produce a valid frame, which only a native app or hardware attestation could stop.
- **Holidays.** Coordinators manage holidays and no-work days per batch (`GET/POST /api/coordinator/holidays`, `DELETE /api/coordinator/holidays/{class_code}/{date}`). Holidays are never absences; adding one removes unreviewed absences recorded for that day.
- **Absences.** A scheduled workday after deployment (starting the day after) and before today, with no clock-in and no holiday, is recorded in `attendance_absences` the first time attendance is read. Nothing is recorded for today, and no new absences are recorded once the required 486 hours are credited. The student can explain an absence; the coordinator excuses it or keeps it absent, and can undo that.
- **Audit.** Clock events, flagged outcomes, reviews, excuses, explanations and holiday changes are written to the audit log in the same transaction as the change. Since 2026-12-09 so are applications, company answers, deployment, self-declared resume saves (only when the resume changed, at most one entry per 30 minutes), intern and partner sign-up decisions, classwork tasks, class changes and partner postings (`audit.record`). Sign-in, sign-out and profile photos are not logged.

## Resume bullets from approved reports

Run `manage.py init` (adds `resume_drafts`, `resume_bullets`, `resume_skipped` and `resume_bullet_checks`) and restart both services. After a report is approved, the app API asks the AI service (`IC_AI_URL`, default `http://127.0.0.1:8000`) to draft bullets with `POST /api/resume/draft`: rule-based, using only the intern's own words, with the O*NET skills named in each sentence. Opening the task again retries any report that could not be drafted. Sentences that were left out are listed with the reason; the coordinator may turn one into a pending bullet (`POST /api/coordinator/resume-skipped/{id}/bullet`). Risky wording is marked (`resume_warnings.py`, `POST /api/coordinator/resume-bullets/{id}/check` for an edit): phone numbers, emails, ID numbers, and any number, skill, leadership word or results word that is not in the report must be removed. Leadership and results words from the report, likely names and long sentences need one tick (`checked`). Other words an edit adds, a limiting word it takes out, an edited left-out sentence and an unsupported claim need a short `reason` (10 to 300 characters). The server enforces all of it. The skills of an edit are checked with the AI service (`POST /api/resume/new-skills`); while it is down, only unchanged drafts can be approved. What was warned about, ticked and explained is stored in `resume_bullet_checks` and is part of the seal; older seals keep their own hash. The coordinator approves (and may edit) or rejects each bullet on the task page, with optional ratings; a decided bullet cannot change. Only approved bullets appear on the intern's resume and in new job applications. There is no language model, correction request or rating export yet.

Resume codes (PLAN.md step 16E, `resume_codes.py`, table `resume_codes`, needs `manage.py init`): each PDF the intern exports gets a random 12-letter code (`POST /api/student/resume-codes`) that stores the approved lines of that moment; the PDF prints the code and date on every page and its verified section uses those stored lines. A signed-in partner (`POST /api/partner/resume-codes/check`) or the intern's own coordinator (`POST /api/coordinator/resume-codes/check`) types the code to see the stored lines, each marked if it is no longer approved; a made-up code and a withdrawn one say so. Checks are limited per account and per address (`IC_RESUME_CODE_CHECK_LIMIT`, 20 per 10 minutes) and audited with only the last four letters. The intern lists and withdraws codes (`GET /api/student/resume-codes`, `POST /api/student/resume-codes/withdraw`), at most 30 new codes a day. Self-declared section titles that say "verified", "InternConnect" or "coordinator approved", in any spacing or look-alike letters, are refused when the resume is saved. A public check page for companies without an account waits for deployment.

Corrections (PLAN.md step 16F, `resume_corrections.py`, tables `resume_bullet_corrections` and `resume_correction_requests`, need `manage.py init`): a decided bullet is never edited. The coordinator withdraws (`POST /api/coordinator/resume-bullets/{id}/withdraw`) or replaces (`.../replace`, checked like an edit) an approved bullet, or reopens a rejected one (`.../reopen`, a new pending copy), always with a reason of 10 characters or more. The old bullet keeps its seal; a withdrawal or replacement is hashed and audited (`[correction sha256:...]`), so the integrity check and `manage.py verify-resume` read it as "withdrawn" and still report a correction added, changed or removed in the database. The intern lists their own bullets and left-out sentences (`GET /api/student/resume-bullets`, no drafting reasons) and asks for a correction (`POST /api/student/resume-corrections`, one open request per bullet or sentence, at most 20 open); making the change answers the request, or the coordinator declines it with an answer (`POST /api/coordinator/resume-corrections/{id}/decline`). Applications already sent keep their copy; a line withdrawn since then is marked "Withdrawn on (date)".

Report checks (PLAN.md step 16D, `report_checks.py`, no new table): `GET /api/coordinator/tasks/{task_id}/report-checks?email=` gives the class's own coordinator three notices on a submitted report, shown on the task page while it waits for review. Near copy: the share of three-word runs of content words shared with another report (the same intern's other reports, or any report of the coordinator's interns), counted against the shorter one; small words, the task's own wording and runs used by more than a quarter of the interns are left out, and short reports are not compared. The limit is `IC_REPORT_COPY_LIMIT` (default 0.5) and is **not calibrated**: set it from real reports. Attendance: no credited hours in the `IC_REPORT_ATTENDANCE_DAYS` days (default 14, not yet confirmed) up to the day of submission, in Philippine dates. Drafts: the drafting rules would draft no line, with the reasons (asks the AI service, saves nothing; when it does not answer, the page says so). The notices block nothing and no intern can read them.

Choosing resume lines (PLAN.md step 16H, `resume_display.py`, table `resume_bullet_display`, needs `manage.py init`): `GET /api/student/resume-bullets/display` lists the intern's approved, intact bullets in their chosen order with hidden marks, the task title and a "similar" group (lines sharing at least 60% of their content words, plain -s/-ed/-ing endings and a final -e ignored). `PUT` the same path with `{order, hidden}` (bullet ids only; any other field, a missing or extra id, or an id listed twice is refused) saves the choice and writes an audit entry. Hidden bullets stay stored, approved and sealed; they are left off new PDF codes (`POST /api/student/resume-codes` now also returns `approved`, the number of approved lines) and new job applications (the snapshot keeps `verifiedTotal`), and the company's copy says "N of M approved lines". With no choice saved every line shows in report order; a line approved later shows at the end. The coordinator's per-report view is not affected.

School settings and required hours (PLAN.md Phase 11, `school_settings.py`, `program_hours.py`, table `program_settings`, needs `manage.py init`): the school name, email ending, export logos, programs (name, code, default required hours), the school-wide default hours and the default attendance distance live in `assets/school.json`. The API reads it once at start-up and **refuses to start** when a value is missing or invalid; `IC_SCHOOL_FILE` points at another file. `GET /api/coordinator/program-hours` shows the coordinator's own program's required hours (the coordinator's value, else the file's default, with who changed it and when); `PUT` the same path with `{requiredHours}` (whole hours 1 to 2000, no other field) changes it for the program of the signed-in coordinator, writes an audit entry in each of their classes of that program and notifies the program's interns. The value applies at once to every intern of the program: completion (`placement_stages.py`), the stop on new absences (`attendance.py`), placement answers (`requiredHours`), `GET /api/coordinator/state` and `GET /api/auth/student/me`. Hours already credited are never changed. Times stay Philippine time in code; the GPS accuracy limit stays `IC_GPS_ACCURACY_LIMIT_M`.

### Tamper evidence

Run `manage.py init` again (adds `resume_bullet_seals`). Approving a bullet saves a SHA-256 hash of what was stored and writes it to the audit trail. The task page marks each approved bullet "Seal verified" or warns that it changed, and a bullet that does not verify is kept off the resume and off new applications. To check everything (exit code 1 on any problem), or, once, to seal bullets approved before this existed (a bullet ever sealed is never re-sealed):

```powershell
ai-service\.venv\Scripts\python.exe app-service\manage.py verify-resume
ai-service\.venv\Scripts\python.exe app-service\manage.py seal-resume-bullets
```

This reveals changes; it cannot prevent them, and a person who can rewrite the bullet, its seal and the audit entry together could hide one. Copies already stored in job applications are not checked.

## Placement stages and signed documents

Run `manage.py init` (adds `vault_verifications` and `placement_completions`) and restart the API. The vault holds endorsement and acceptance letters, signed DTRs and supervisor evaluations. A coordinator's upload counts at once; a partner's upload counts after the coordinator verifies that version in the vault. Statuses follow the evidence: Applied; Endorsed (verified endorsement); Accepted (both letters verified and the partner accepted); Deployed; Hours complete (486 credited hours and a verified DTR); Completed (the coordinator's decision, allowed only with a verified supervisor evaluation as well). Completion cannot be undone in the app and closes attendance. Other-party approval for edits is not built.

## Security headers and checks

Every API answer carries `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer` and `Cross-Origin-Resource-Policy: same-site`, and `Cache-Control: no-store` unless the route sets its own. The website needs the same headers from its web server: `deploy/security-headers.conf` is a ready nginx snippet (not tried on a real server yet). A Content-Security-Policy is not set because the pages use the Tailwind browser build and inline scripts. `check-all.cmd` at the project root runs every automated check on a throwaway database.

## Limits against abuse

Counted per network address in the server memory (they reset when the API restarts). Sign-ups: `IC_SIGNUP_LIMIT` per 10 minutes (default 40, set high enough for a class signing up on one school network). Failed sign-ins: `IC_LOGIN_FAILURE_LIMIT` per 10 minutes (default 30), in addition to the per-email lockout of 5 failures. The public postings list allows 120 requests per 10 minutes. Requests larger than `IC_MAX_REQUEST_BYTES` (default 4,700,000, a little above two 2 MB signed scans) are refused with 413 before they are read. Behind a reverse proxy every visitor shares the proxy address unless uvicorn runs with `--proxy-headers` and the proxy is trusted; set this up before deployment. Dates shown to people use the Philippine calendar (`localtime.py`).

## Running on a server (Phase 13)

Step-by-step guide, nginx site, services, settings example, database accounts and backups: `deploy/README.md`.

- `IC_ENV=production` makes the API refuse to start until the setup is safe (`production.py`): a random `IC_CAPTURE_SECRET`
  of 32+ characters, a database account other than root, https-only `IC_APP_ALLOWED_ORIGINS`, `IC_TRUSTED_PROXIES`,
  `IC_EMAIL_MODE=smtp` with `IC_SMTP_HOST` and `IC_SMTP_FROM`, and `IC_COORDINATOR_SIGNUP_KEY`.
- Behind nginx, limits count the visitor's address from `X-Forwarded-For`, trusted only from the addresses in
  `IC_TRUSTED_PROXIES` (`student_auth.client_address`).
- Emailed sign-up codes (`email_codes.py`, table `email_codes`, needs `manage.py init`): `POST /api/auth/email-code` sends a
  6-digit code (15 minutes, 5 tries, one a minute and five an hour per email, 20 per 10 minutes per address),
  `POST /api/auth/email-code/verify` returns a one-time token (30 minutes) that every sign-up route uses up in its own
  transaction. `IC_EMAIL_MODE`: `smtp` (`IC_SMTP_HOST`, `IC_SMTP_PORT` 587 STARTTLS or 465 SSL, `IC_SMTP_USER`,
  `IC_SMTP_PASSWORD`, `IC_SMTP_FROM`), `console` (the code is written to the API window; `start-local.cmd` sets it), or off
  when unset (no code asked; automated checks only). Only hashes are stored.
- Coordinator sign-up key: with `IC_COORDINATOR_SIGNUP_KEY` set, the coordinator sign-up page asks for it and the API
  refuses a wrong one (403). `manage.py deactivate-coordinator --email ...` stops a coordinator signing in, ends their
  sessions and closes their classes to new sign-ups; `reactivate-coordinator` undoes it. Both are audited per class.

## Records kept 5 years after graduation (Phase 13D)

`manage.py retention` lists interns whose graduation was 5 or more years ago (intern numbers only); `--apply` removes their
personal data in one transaction each and records it in `retention_removals` (needs `manage.py init`) and the audit trail;
`--photos-older-than DAYS` also removes old time-in photos and exact locations from everyone. Graduation date: the later of
an approved alumni graduation year (31 December) and the placement completion date. The resume integrity check leaves
removed interns out. See `retention.py` for every field that is emptied and `deploy/README.md` step 7 for the monthly run.

## Other-party approval in the vault

Run `manage.py init` (adds `vault_change_requests`) and restart the API. The uploader may replace or delete their own file. The other side (coordinator or company) uses **Request edit** or **Request delete**; the first side sees **Approve** and **Decline** and gets a notification. An approved delete happens at once (letters of a confirmed placement are still kept). An approved edit lets the requester replace the file one time; that replacement belongs to them, so a partner's replacement waits for the coordinator's verification. A signed agreement is never edited, only deleted: a company asking to delete its verified agreement needs the coordinator's approval. Declined requests can be asked again.

## Companies without an account

Run `manage.py init` (adds `managed_companies`) and restart the API. In Partner & MOA Directory, **Add partner** stores a company that will not use the portal. **Postings & applicants** lets the coordinator publish and close its postings, read the applicants' resumes and record Accepted or Not Selected (final). Its letters and agreements go in the vault and count at once. A company can be removed only while it has no open posting, application or file. If someone later signs up with the same company name, Requests warns the coordinator; once approved, that account handles the company and the coordinator can no longer act for it. Companies added in the browser before this change need one **Edit details > Save** to be stored.

## Partner agreements (MOA / MOU)

Run `manage.py init` (adds `company_agreements`) and restart the API. In a company vault, upload the signed agreement with the date it is valid until (PDF, JPG or PNG). A coordinator's upload counts at once; a partner's upload counts after the coordinator verifies it, and only one partner upload can wait at a time. The latest date among the counted agreements is the company's MOA date. The coordinator and the company's accounts get a notification from 90 days before that date and another once it has passed. An agreement is never edited: a renewal is a new upload. The uploader may delete their own upload, but a partner cannot delete a verified one.

## Acceptance checks

1. Provision two partners for different companies and sign in separately.
2. Partner A creates a posting with GPS. A student in the same batch sees its title and coordinates.
3. Refresh/restart the API: the posting remains.
4. Close it and refresh the student listing: it disappears. Reopen it: it returns.
5. Partner B cannot edit A's posting; the API returns 404.
6. Missing/expired authorization cannot write; wrong passwords are rejected.
7. Saving without GPS stores null coordinates, never an invented 0,0 location.

This migration covers account authentication, coordinator batches/student join approvals, and shared postings. Application submissions, alumni workflows, audits, and resume/attendance synchronization remain subsequent database work.

Speed and security check (PLAN.md Phase 8, `perf_security_check.py`, development only, **throwaway database only**): times clock-in with 20 interns at the same moment, the main coordinator, intern and partner pages with 20 users at once, and job matching against the thesis' 10-second target; sends four simultaneous time-ins from one intern (exactly one may be recorded); calls every intern, coordinator and partner route (111) with the other roles' tokens and a made-up token (all must answer 401 or 403); and checks made-up, altered, empty, other-role, signed-out and expired tokens for every role. It refuses to run without `--throwaway` and refuses `.local/dev-accounts.txt`. `check-all.cmd` runs it and keeps a Markdown and JSON report in the git-ignored `.local\perf-security\`. The numbers come from the computer it runs on; measure again on the pilot server before quoting them in Chapter 4.

Simultaneous time-ins (found by that check): MySQL cancelled 17 of 20 time-ins sent at the same moment as lock conflicts, and the intern saw "database unavailable". `db.retry_transaction` now runs such a transaction again (deadlock 1213 or lock wait 1205, up to three tries, short random pause); the clock route uses it. Any database error behind a 503 is now written to the server log (error number and route only).

Attendance verification metrics (thesis Table 4, PLAN.md row 40, `attendance_metrics.py`, development and research only, git-ignored):

- `scripted --throwaway --accounts <throwaway accounts file>` sends time-ins with a known right answer to a throwaway stack: inside the geofence and 140 m inside its 150 m edge (valid); 1 km and 170 m away, 450 m GPS accuracy, no photo, and five gallery-upload cases (PNG, full-size photo, camera metadata, no capture code, forged capture code) (invalid). It reports the acceptance rate of valid clock-ins, the false-rejection rate, the rejection rate of invalid attempts per kind (95% Wilson intervals) and the GPS accuracy distribution, and fails if any case is handled differently than designed. `check-all.cmd` runs it; report in `.local\attendance-metrics\`. These are designed cases, not pilot data.
- `logs --consent-list consent.txt --class <code> [--from YYYY-MM-DD --to YYYY-MM-DD]` reads the attempt log and the coordinator's reviews of the consenting interns only (read-only, needs `IC_DB_*`) and reports counts and rates, never names. A valid clock-in there is one the system accepted, or flagged and the coordinator then accepted; flagged days not yet reviewed are counted apart and left out of the rates. Schedule and holiday notes are not verification flags. Refusals during input checks (HTTP 422) are not in the log.

### Encrypted photos, coordinates and scanned files (row 33)

With `IC_DATA_KEY` set (`manage.py generate-data-key` prints one), `field_crypto.py` encrypts attendance photos, the coordinates of
each time in and time out, vault files and agreement files before they are saved (Fernet: AES-128 with an HMAC) and decrypts them when the API returns them. Only those
fields change: names, dates, statuses and hours stay readable, so every filter keeps working. A record saved before the key was
set still reads; `manage.py encrypt-existing` protects such records and is safe to repeat. `IC_ENV=production` refuses to start
without a valid key. Without the key a protected record is answered 503 ("the encryption key is missing or wrong"), never garbled.
**Lose the key and those photos, coordinates and files are gone**: keep a copy apart from the database backups. Not covered: the distance from the
worksite, company office locations, profile pictures, task attachments, resume PDFs, and the database's own files (use disk or MySQL
tablespace encryption on the server).
