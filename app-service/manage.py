"""Server-side administration establishes company ownership."""
import argparse
from getpass import getpass
from pathlib import Path
import mysql.connector
from db import database, settings
from security import hash_password


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('init')
    batch = commands.add_parser('add-batch')
    for field in ('code', 'program', 'school'):
        batch.add_argument('--' + field, required=True)
    batch.add_argument('--theme', choices=['sky', 'emerald', 'rose'], default='sky')
    approve = commands.add_parser('approve-student')
    approve.add_argument('--email', required=True)
    approve_coordinator = commands.add_parser('approve-coordinator', help='let a newly registered coordinator sign in')
    approve_coordinator.add_argument('--email', required=True)
    reject_coordinator = commands.add_parser('reject-coordinator', help='remove a coordinator sign-up that was never approved')
    reject_coordinator.add_argument('--email', required=True)
    for name, text in (('deactivate-coordinator', 'stop a coordinator from signing in and close their sessions'),
                       ('reactivate-coordinator', 'let a deactivated coordinator sign in again')):
        commands.add_parser(name, help=text).add_argument('--email', required=True)
    check = commands.add_parser('check-production', help='check the settings of every school copy on a server (nothing is changed)')
    check.add_argument('--folder', default='/etc/internconnect', help='folder with one sub-folder per school (app.env, school.json)')
    check.add_argument('--database', action='store_true', help='also look for local test accounts in each school\'s database')
    commands.add_parser('verify-resume', help='check every approved resume bullet against its hash')
    retention = commands.add_parser('retention', help='list, or with --apply remove, the personal data of interns who graduated 5 or more years ago')
    retention.add_argument('--apply', action='store_true', help='remove the data (without it, only a list)')
    retention.add_argument('--photos-older-than', type=int, metavar='DAYS', help='also remove time-in photos and exact locations older than DAYS')
    commands.add_parser('generate-data-key', help='print a new key for IC_DATA_KEY (encrypts stored photos, attendance coordinates and scanned files)')
    commands.add_parser('encrypt-existing', help='encrypt photos, coordinates and files saved before IC_DATA_KEY was set (safe to repeat)')
    commands.add_parser('seal-resume-bullets', help='one time: seal bullets approved before sealing existed')
    assign = commands.add_parser('assign-batch')
    assign.add_argument('--email', required=True)
    assign.add_argument('--code', required=True)
    partner = commands.add_parser('add-partner')
    for field in ('email', 'name', 'company', 'batch'):
        partner.add_argument('--' + field, required=True)
    dev = commands.add_parser('dev-accounts', help='create one local test account per role (local database only)')
    dev.add_argument('--reset-passwords', action='store_true', help='give the existing dev accounts new passwords')
    args = parser.parse_args()
    if args.command == 'generate-data-key':
        from field_crypto import new_key
        print(new_key())
        return
    if args.command == 'encrypt-existing':
        from field_crypto import encrypt_existing, KeyMissing
        try:
            with database() as connection:
                done = encrypt_existing(connection.cursor(dictionary=True))
        except KeyMissing as error:
            raise SystemExit(str(error)) from None
        print('Encrypted: ' + ', '.join(f'{count} {name}' for name, count in done.items()) + '.')
        return
    if args.command == 'check-production':
        import server_check
        found = server_check.run(args.folder, args.database)
        for line in found:
            print('PROBLEM ' + line)
        print(f'{len(found)} problem(s) found.' if found else 'Every school copy is ready.')
        if found:
            raise SystemExit(1)
        return
    if args.command == 'dev-accounts':
        from dev_accounts import run
        run(reset=args.reset_passwords)
        return
    if args.command == 'init':
        config = settings()
        name = config.pop('database')
        with mysql.connector.connect(**config) as connection:
            connection.cursor().execute(f'CREATE DATABASE IF NOT EXISTS {name} CHARACTER SET utf8mb4')
        with database() as connection:
            cursor = connection.cursor()
            for statement in Path(__file__).with_name('schema.sql').read_text().split(';'):
                if statement.strip():
                    cursor.execute(statement)
        print('Database schema initialized successfully. Existing records preserved.')
        return
    if args.command == 'assign-batch':
        with database() as connection:
            cursor = connection.cursor(dictionary=True)
            cursor.execute('SELECT id,program FROM coordinator_accounts WHERE email=%s', (args.email.strip().lower(),))
            account = cursor.fetchone()
            cursor.execute('SELECT program FROM student_batches WHERE code=%s FOR UPDATE', (args.code.strip(),))
            batch = cursor.fetchone()
            if not account or not batch or account['program'] != batch['program']:
                raise SystemExit('Coordinator and batch must exist and have the same program.')
            cursor.execute('SELECT coordinator_id FROM coordinator_batches WHERE class_code=%s', (args.code.strip(),))
            owner = cursor.fetchone()
            if owner and owner['coordinator_id'] != account['id']:
                raise SystemExit('This batch already belongs to another coordinator. No changes made.')
            cursor.execute('INSERT INTO coordinator_batches (class_code,coordinator_id,created_at) VALUES (%s,%s,UTC_TIMESTAMP()) ON DUPLICATE KEY UPDATE class_code=VALUES(class_code)', (args.code.strip(), account['id']))
        print('Batch assigned. Refresh the coordinator portal.')
        return
    if args.command == 'add-batch':
        if not all(value.strip() for value in (args.code, args.program, args.school)):
            raise SystemExit('Batch fields must not be empty.')
        with database() as connection:
            connection.cursor().execute('INSERT INTO student_batches (code,program,school,theme) VALUES (%s,%s,%s,%s) ON DUPLICATE KEY UPDATE code=VALUES(code)',
                                        (args.code.strip(), args.program.strip(), args.school.strip(), args.theme))
        print('Batch is registered. Existing batch settings are preserved.')
        return
    if args.command == 'retention':
        import retention as kept
        if args.photos_older_than is not None and args.photos_older_than < 1:
            raise SystemExit('--photos-older-than needs a number of days of 1 or more.')
        with database() as connection:
            cursor = connection.cursor(dictionary=True)
            due, undated = kept.due(cursor), kept.undated(cursor)
            photos = kept.remove_old_photos(cursor, args.photos_older_than) if args.photos_older_than else 0
            if not args.apply:
                connection.rollback()
        for student in due:
            print(f"{'Removed' if args.apply else 'Due'}: intern #{student['id']} (graduated {student['graduated'].isoformat()})")
        if args.apply:
            for student in due:
                with database() as connection:
                    kept.remove_student(connection.cursor(dictionary=True), student)
        verb = 'removed' if args.apply else 'due for removal (run again with --apply)'
        print(f'{len(due)} intern(s) {verb}; {undated} intern(s) without a graduation date are kept.')
        if args.photos_older_than:
            print(f"{photos} attendance day(s) {'had' if args.apply else 'have'} photos or exact locations older than {args.photos_older_than} days"
                  f"{'; removed.' if args.apply else '.'}")
        return
    if args.command == 'verify-resume':
        from resume_seals import FINE, all_students, check
        with database() as connection:
            cursor = connection.cursor(dictionary=True)
            results = check(cursor, all_students(cursor))
        problems = [item for item in results if item['state'] not in FINE]
        for item in problems:
            print(f"PROBLEM bullet #{item['bulletId']} (student id {item['studentId']}, task {item['taskId']}): {item['state']}")
        withdrawn = sum(item['state'] == 'withdrawn' for item in results)
        print(f'Checked {len(results)} approved resume bullet(s): {len(results) - len(problems) - withdrawn} intact, {len(problems)} with a problem, {withdrawn} withdrawn on record.')
        if problems:
            raise SystemExit(1)
        return
    if args.command == 'seal-resume-bullets':
        from resume_seals import seal_unsealed
        with database() as connection:
            sealed = seal_unsealed(connection.cursor(dictionary=True))
        print(f'Sealed {len(sealed)} bullet(s) approved before sealing existed.')
        return
    if args.command == 'approve-coordinator':
        with database() as connection:
            cursor = connection.cursor()
            cursor.execute('SELECT status,name,school FROM coordinator_accounts WHERE email=%s FOR UPDATE', (args.email.strip().lower(),))
            found = cursor.fetchone()
            if not found or found[0] not in ('pending', 'active'):
                raise SystemExit('No pending or active coordinator found for this email.')
            cursor.execute("UPDATE coordinator_accounts SET status='active' WHERE email=%s AND status='pending'", (args.email.strip().lower(),))
        print(f'Coordinator approved: {found[1]} ({found[2]}). They can now sign in.')
        return
    if args.command in ('deactivate-coordinator', 'reactivate-coordinator'):
        from coordinator_auth import set_coordinator_active
        try:
            with database() as connection:
                name = set_coordinator_active(connection.cursor(dictionary=True), args.email, args.command == 'reactivate-coordinator')
        except ValueError as error:
            raise SystemExit(str(error)) from None
        print(f"Coordinator {'reactivated' if args.command == 'reactivate-coordinator' else 'deactivated'}: {name}.")
        return
    if args.command == 'reject-coordinator':
        from coordinator_auth import reject_pending
        try:
            with database() as connection:
                name, codes = reject_pending(connection.cursor(dictionary=True), args.email)
        except ValueError as error:
            raise SystemExit(str(error)) from None
        print(f"Coordinator sign-up rejected: {name}. Freed email and class code(s): {', '.join(codes) or 'none'}.")
        return
    if args.command == 'approve-student':
        with database() as connection:
            cursor = connection.cursor()
            cursor.execute('SELECT status FROM student_accounts WHERE email=%s FOR UPDATE', (args.email.strip().lower(),))
            found = cursor.fetchone()
            if not found or found[0] not in ('pending', 'active'):
                raise SystemExit('No pending or active student found for this email.')
            cursor.execute("UPDATE student_accounts SET status='active' WHERE email=%s AND status='pending'", (args.email.strip().lower(),))
        print('Student approved. They can now sign in.')
        return
    password = getpass('Partner password (at least 12 characters): ')
    if len(password) < 12 or password != getpass('Confirm password: '):
        raise SystemExit('Passwords must match and contain at least 12 characters.')
    with database() as connection:
        cursor = connection.cursor()
        cursor.execute('INSERT INTO companies (name,class_code) VALUES (%s,%s) ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)', (args.company.strip(), args.batch.strip()))
        company_id = cursor.lastrowid
        cursor.execute('INSERT INTO partner_accounts (email,name,password_hash,company_id) VALUES (%s,%s,%s,%s)', (args.email.strip().lower(), args.name.strip(), hash_password(password), company_id))
    print('Partner account created. Sign in through the existing Industry Partner login.')


if __name__ == '__main__':
    main()
