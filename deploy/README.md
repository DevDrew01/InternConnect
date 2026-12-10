# Putting InternConnect on a server

One school, one server (PLAN.md Phase 13, D20). Written for a rented Linux server (Ubuntu 24.04 LTS, 2 CPUs, 4 GB
memory, 25 GB disk is enough for a pilot). Nothing here has been tried on a real server yet: go through it once on the
server before the pilot and note what differed.

Everything the system stores, uploaded files included, lives in MySQL. The website (`pages/`, `assets/`) is plain files
served by nginx. The two Python services listen on 127.0.0.1 only; nginx is the only way in, over HTTPS.

```
visitor --HTTPS--> nginx --+-- /pages, /assets   (files)
                           +-- /app-api  -> 127.0.0.1:8001  app API (MySQL)
                           +-- /ai-api   -> 127.0.0.1:8000  AI service (Sentence-BERT, O*NET)
```

## What you need first

| Item | Notes |
|---|---|
| A server | Any provider; Ubuntu 24.04 LTS. Allow ports 22, 80 and 443 only. |
| A web address | For example `stjude.internconnect.ph` (D20). Point its DNS A record at the server. |
| An email service | Any SMTP service (school mail, or a sending service). You need host, port, user, password and a from-address. |
| Secrets | Two random values (capture secret, coordinator sign-up key). |

## 1. Install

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
```

## 2. Database

Edit the three passwords in `deploy/database-accounts.sql`, then:

```sh
sudo mysql < deploy/database-accounts.sql
```

The API uses `internconnect_app` (read and write rows only). Table changes run with `internconnect_admin`:

```sh
cd /opt/internconnect
sudo -u internconnect env IC_DB_USER=internconnect_admin IC_DB_PASSWORD='<admin password>' \
  ai-service/.venv/bin/python app-service/manage.py init
```

Run the same `init` after every update that adds a table (the update notes say so). It only adds; it never drops.

## 3. Settings

```sh
sudo mkdir -p /etc/internconnect
sudo cp deploy/app.env.example /etc/internconnect/app.env
sudo cp deploy/ai.env.example /etc/internconnect/ai.env
sudo chown root:internconnect /etc/internconnect/*.env && sudo chmod 640 /etc/internconnect/*.env
sudo nano /etc/internconnect/app.env    # fill in every CHANGE value
```

Make each secret with `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`. With `IC_ENV=production` the app API
refuses to start and lists what is missing (`app-service/production.py`), so a half-filled file is caught at once.

Edit `assets/school.json` for the school (name, email ending, logos, programs, hours, distance); the API checks it at
start-up too.

## 4. Services

```sh
sudo cp deploy/internconnect-ai.service deploy/internconnect-app.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now internconnect-ai internconnect-app
sudo systemctl status internconnect-app      # "active (running)"; if not: sudo journalctl -u internconnect-app -n 50
curl -s http://127.0.0.1:8001/health         # {"status":"ok","database":"mysql"}
```

The AI service needs about a minute after start-up to load the model and build the career list.

## 5. nginx and HTTPS

```sh
sudo cp deploy/nginx-internconnect.conf /etc/nginx/sites-available/internconnect
sudo sed -i 's/SCHOOL.example.ph/stjude.internconnect.ph/g' /etc/nginx/sites-available/internconnect
sudo ln -s /etc/nginx/sites-available/internconnect /etc/nginx/sites-enabled/
sudo rm /etc/nginx/sites-enabled/default
sudo certbot certonly --nginx -d stjude.internconnect.ph
sudo nginx -t && sudo systemctl reload nginx
```

Open `https://<address>/` and sign up as the first coordinator with the sign-up key. Check that `https://<address>/app-service/main.py`
and `https://<address>/.local/` answer 404. Once HTTPS works for good, turn on the `Strict-Transport-Security` line in
`deploy/security-headers.conf`.

## 6. Backups

```sh
sudo install -m 750 deploy/backup.sh /usr/local/bin/internconnect-backup
printf '[client]\nuser=internconnect_backup\npassword=<backup password>\n' | sudo tee /etc/internconnect/backup.cnf >/dev/null
sudo chmod 600 /etc/internconnect/backup.cnf
echo '15 2 * * * root /usr/local/bin/internconnect-backup' | sudo tee /etc/cron.d/internconnect-backup
sudo /usr/local/bin/internconnect-backup     # first backup now
sudo sh deploy/restore-test.sh               # prove it restores (then once a month)
```

Copy `/var/backups/internconnect` to a second place the school approves. A backup on the same disk does not survive the disk.

## Everyday tasks

Run these in `/opt/internconnect` as the `internconnect` user with the settings loaded, for example
`sudo -u internconnect sh -c 'set -a; . /etc/internconnect/app.env; ai-service/.venv/bin/python app-service/manage.py <command>'`.

| Task | `manage.py` command |
|---|---|
| Stop a coordinator signing in (sessions end at once; their classes take no new sign-ups) | `deactivate-coordinator --email <email>` |
| Let them in again | `reactivate-coordinator --email <email>` |
| Check every sealed resume line | `verify-resume` |
| Update the system | `git pull`, then `init` with the admin account (step 2), then `sudo systemctl restart internconnect-ai internconnect-app` |

## Before the pilot

- Go through this file on the server and fix what differed.
- Run the speed check on the server for Chapter 4 (PLAN.md row 41); the development PC numbers are not the pilot's.
- Agree who looks after the server, who holds the secrets, and who answers when it is down (D20, administrators).
