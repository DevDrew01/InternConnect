# Putting InternConnect on a server

One server can hold one school or several (PLAN.md Phase 13 and 17, D20 and D25). Each school has its own copy: its own
database, app API process, settings file, logos, keys, web address and backups. One AI service is shared by all of them;
it keeps no school data. Written for a rented Linux server (Ubuntu 24.04 LTS, 2 CPUs, 4 GB memory, 25 GB disk is enough
for a pilot). Nothing here has been tried on a real server yet: go through it once on the server before the pilot and note
what differed.

Everything a school's system stores, uploaded files included, lives in that school's MySQL database. The website
(`pages/`, `assets/`) is plain files served by nginx. The Python services listen on 127.0.0.1 only; nginx is the only way
in, over HTTPS.

```
visitor --HTTPS--> nginx --+-- /pages, /assets   (files; the school's own school.json and logos)
(one address per school)   +-- /app-api  -> 127.0.0.1:<school's port>  app API of that school (its own MySQL database)
                           +-- /ai-api   -> 127.0.0.1:8000            AI service (Sentence-BERT, O*NET), shared
```

A school is named by a short folder name such as `stjude` (lowercase letters, digits, `-`). Its files live in
`/etc/internconnect/<school>/`:

| File | What it is |
|---|---|
| `app.env` | Port, database, keys and email settings (`deploy/app.env.example`) |
| `school.json` | The school's name, programs, hours, email ending, privacy contact and retention years |
| `logos/` | Its two logo images, named in `school.json` as `assets/school/<file>` |
| `backup.cnf` | The backup account's login |

## What you need first

| Item | Notes |
|---|---|
| A server | Any provider; Ubuntu 24.04 LTS. Allow ports 22, 80 and 443 only. |
| A web address per school | For example `stjude.internconnect.ph` (D20). Point its DNS A record at the server. |
| An email service | Any SMTP service (school mail, or a sending service). You need host, port, user, password and a from-address. |
| Secrets | Per school: capture secret, coordinator sign-up key, data key, and three database passwords. |

## 1. Install (once per server)

```sh
sudo apt update && sudo apt install -y nginx mysql-server python3 python3-venv git certbot python3-certbot-nginx
sudo adduser --system --group --home /opt/internconnect internconnect
sudo git clone <repository address> /opt/internconnect
cd /opt/internconnect
sudo python3 -m venv ai-service/.venv
sudo ai-service/.venv/bin/pip install -r ai-service/requirements.txt -r app-service/requirements.txt
sudo ai-service/.venv/bin/python ai-service/download_model.py       # Sentence-BERT model
sudo ai-service/.venv/bin/python ai-service/download_onet_data.py   # O*NET 31.0 data
sudo chown -R internconnect:internconnect /opt/internconnect
sudo mkdir -p /etc/internconnect && sudo cp deploy/ai.env.example /etc/internconnect/ai.env
sudo nano /etc/internconnect/ai.env     # list every school's address in IC_AI_ALLOWED_ORIGINS
sudo cp deploy/internconnect-ai.service 'deploy/internconnect-app@.service' /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now internconnect-ai
```

The AI service needs about a minute after start-up to load the model and build the career list.

## 2. A school's database (once per school)

The examples use `stjude`; write `_` for `-` in the database part. Make three passwords, then:

```sh
cd /opt/internconnect
sed -e 's/SCHOOL/stjude/g' -e 's/CHANGE-app-password/<app password>/' -e 's/CHANGE-admin-password/<admin password>/' \
    -e 's/CHANGE-backup-password/<backup password>/' deploy/database-accounts.sql | sudo mysql
```

Each school gets its own database and accounts, so one school's login cannot read another's. The API uses
`internconnect_stjude_app` (read and write rows only). Table changes run with `internconnect_stjude_admin`:

```sh
sudo -u internconnect env IC_DB_NAME=internconnect_stjude IC_DB_USER=internconnect_stjude_admin IC_DB_PASSWORD='<admin password>' \
  ai-service/.venv/bin/python app-service/manage.py init
```

Run the same `init` for every school after an update that adds a table (the update notes say so). It only adds; it never
drops.

## 3. A school's settings (once per school)

```sh
sudo mkdir -p /etc/internconnect/stjude/logos
sudo cp deploy/app.env.example /etc/internconnect/stjude/app.env
sudo cp assets/school.json /etc/internconnect/stjude/school.json                 # start from the shipped file
sudo cp assets/img/phinma-sjcdc-logo-left.png /etc/internconnect/stjude/logos/left.png
sudo cp assets/img/phinma-sjcdc-logo-right.png /etc/internconnect/stjude/logos/right.png
sudo chown -R root:internconnect /etc/internconnect/stjude && sudo chmod 640 /etc/internconnect/stjude/*.env
sudo nano /etc/internconnect/stjude/app.env       # fill in every CHANGE value; port 8001 for the first school, 8002 next
sudo nano /etc/internconnect/stjude/school.json   # name, programs, email ending, privacy contact, retention years;
                                                  # logos: "assets/school/left.png" and "assets/school/right.png"
```

Make each secret with `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`, a different one for every school.
With `IC_ENV=production` the app API refuses to start and lists what is missing (`app-service/production.py`), so a
half-filled file is caught at once. The school's name, programs, hours and distance come from `school.json`; the API checks
it at start-up too. Only the `stjude` copy may use the file that ships with the project; any other school must write its
own (the check in step 7 fails on a copied file).

## 4. A school's app API

```sh
sudo systemctl enable --now internconnect-app@stjude
sudo systemctl status internconnect-app@stjude      # "active (running)"; if not: sudo journalctl -u internconnect-app@stjude -n 50
curl -s http://127.0.0.1:8001/health                # {"status":"ok","database":"mysql"}  (use that school's port)
```

## 5. nginx and HTTPS (per school)

```sh
sed -e 's/SCHOOL/stjude/g' -e 's/DOMAIN/stjude.internconnect.ph/g' -e 's/PORT/8001/g' deploy/nginx-school.conf \
  | sudo tee /etc/nginx/sites-available/internconnect-stjude >/dev/null
sudo ln -s /etc/nginx/sites-available/internconnect-stjude /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default
sudo certbot certonly --nginx -d stjude.internconnect.ph
sudo nginx -t && sudo systemctl reload nginx
```

Open `https://<address>/` and sign up as the first coordinator with the sign-up key. Check that
`https://<address>/app-service/main.py` and `https://<address>/.local/` answer 404, and that
`https://<address>/assets/school.json` shows this school's name. Once HTTPS works for good, turn on the
`Strict-Transport-Security` line in `deploy/security-headers.conf`. Sessions are cookies for the school's own address, so a
sign-in at one school is not accepted at another.

## 6. Backups (per school)

```sh
sudo install -m 750 deploy/backup.sh /usr/local/bin/internconnect-backup
printf '[client]\nuser=internconnect_stjude_backup\npassword=<backup password>\n' | sudo tee /etc/internconnect/stjude/backup.cnf >/dev/null
sudo chmod 600 /etc/internconnect/stjude/backup.cnf
echo '15 2 * * * root /usr/local/bin/internconnect-backup stjude' | sudo tee /etc/cron.d/internconnect-backup-stjude
sudo /usr/local/bin/internconnect-backup stjude     # first backup now
sudo sh deploy/restore-test.sh stjude               # prove it restores (then once a month)
```

Copy `/var/backups/internconnect/stjude` to a second place the school approves. A backup on the same disk does not survive
the disk. Each school's backup restores alone.

## 7. Check the settings

```sh
sudo -u internconnect sh -c 'cd /opt/internconnect; ai-service/.venv/bin/python app-service/manage.py check-production --database'
```

It reads every school under `/etc/internconnect` and lists, in plain words, what is wrong: a missing or weak secret, a
school that shares a port, database, key or address with another, a copied St. Jude file, a missing privacy contact, and
local test accounts (`dev.*@example.com`) in a school's database. Nothing is changed. Run it after every change to a school
and before real people sign up; it ends with an error code when something is wrong.

## 8. Records kept after graduation

Interns' records are kept for the years in the school's `school.json` (`retentionYears`, 5 for St. Jude) after they graduate,
then their personal data is removed (D8; `app-service/retention.py`). The graduation date is the later of an approved alumni
graduation year and the day the coordinator marked the internship complete; an intern with neither is kept until one is
recorded. Hours, attendance decisions and statuses stay, so the class figures do not change; names, emails, student numbers,
photos, locations, letters, scans, reports and resume lines are emptied; every audit entry stays, with the name replaced by
"Former intern".

```sh
sudo -u internconnect sh -c 'cd /opt/internconnect; set -a; . /etc/internconnect/stjude/app.env; ai-service/.venv/bin/python app-service/manage.py retention'
sudo install -o internconnect -m 640 /dev/null /var/log/internconnect-retention-stjude.log
echo "30 3 1 * * internconnect cd /opt/internconnect && set -a && . /etc/internconnect/stjude/app.env && ai-service/.venv/bin/python app-service/manage.py retention --apply >> /var/log/internconnect-retention-stjude.log 2>&1" | sudo tee /etc/cron.d/internconnect-retention-stjude
```

The first line only lists who is due (intern numbers, no names). The cron line removes them on the first of each month. If
the school's data protection officer sets a shorter time for time-in photos and exact locations, add
`--photos-older-than <days>` to the cron line. Removal cannot be undone in the app; the backups keep the old data for
30 days (`backup.sh`), so tell the officer that too.

## 9. Encryption key for photos, coordinates and scanned files

Make one key per school and keep it in that school's `app.env` as `IC_DATA_KEY` (the API will not start in production without
it):

```
python manage.py generate-data-key
```

Store a second copy somewhere that is not the database backups (a password manager or a sealed envelope held by the
administrator). Without the key, restored backups contain photos and scans that cannot be opened. After the key is set, run
`python manage.py encrypt-existing` once to protect anything saved earlier (safe to repeat). Also turn on disk encryption on
the server and, if the host allows it, MySQL tablespace encryption: those cover the data this key does not (see
`app-service/README.md`).

## Adding another school

Repeat steps 2 to 8 with its own folder name, database, port (the next free one), address and keys, add its address to
`IC_AI_ALLOWED_ORIGINS` in `ai.env` and restart the AI service, then run step 7 again. Its `school.json` must be its own: name,
controller, privacy contact, programs, email ending and logos. Until a second school joins, nothing else is needed.

## Everyday tasks

Run these in `/opt/internconnect` as the `internconnect` user with that school's settings loaded, for example
`sudo -u internconnect sh -c 'set -a; . /etc/internconnect/stjude/app.env; ai-service/.venv/bin/python app-service/manage.py <command>'`.

| Task | `manage.py` command |
|---|---|
| Stop a coordinator signing in (sessions end at once; their classes take no new sign-ups) | `deactivate-coordinator --email <email>` |
| Let them in again | `reactivate-coordinator --email <email>` |
| Check every sealed resume line | `verify-resume` |
| List interns due for removal; `--apply` removes them | `retention` |
| Check every school's settings (not per school: reads `/etc/internconnect`) | `check-production --database` |
| Update the system | `git pull`, then `init` with each school's admin account (step 2), then `sudo systemctl restart internconnect-ai 'internconnect-app@*'` |

## Before the pilot

- Go through this file on the server and fix what differed.
- Run the speed check on the server for Chapter 4 (PLAN.md row 41); the development PC numbers are not the pilot's.
- Agree who looks after the server, who holds the secrets, and who answers when it is down (D20, administrators).
