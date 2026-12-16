# Local startup on Windows

Stop any servers already running on ports 5500, 8000 and 8001. Keep the MySQL
Windows service running. From the repository root, run:

```powershell
.\start-local.cmd
```

The first run prompts for the MySQL username and password. Credentials are saved
in `.local/mysql-credential.xml` using Windows DPAPI encryption, tied to this
Windows user and computer. `.local/` is excluded from Git. Do not share the file.
To replace the credentials, run `start-local.cmd -ResetCredentials`.

The launcher starts the website (5500), account API (8001) and AI API (8000).
Keep its window open; Ctrl+C stops them together. It refuses occupied ports and
does not stop services started elsewhere. If one child exits, the others stop.
This launcher serves localhost only; it is for development on this computer.

Open http://127.0.0.1:5500/pages/auth/login.html after the services report ready.
The local model and O*NET files must already be installed for AI features.

For initial setup or a new schema update, use:

```powershell
.\start-local.cmd -InitDatabase
```

This initializes the schema before starting the services, using the saved
credentials. Daily startup does not initialize the database. A database error
stops startup. Initialization requires a user allowed to create the database and
tables; runtime accounts can use narrower permissions.

This does not configure automatic startup after Windows sign-in or production
hosting. It replaces the separate manual development commands with one launcher.

## Page styling

The pages load a prebuilt stylesheet, `assets/css/tailwind.css`, instead of
compiling Tailwind in the browser. It keeps only the class names Tailwind finds
in `pages/` and `assets/js/`. After adding a class name that the pages did not
use before, rebuild it once (Node.js needed):

```powershell
npm install
npm run build:css
```

Then change the `?v=` tag on the `tailwind.css` link in the pages. Write class
names out in full in the code (for example `bg-emerald-50`), never pieced
together, or the build will miss them.

Every page also carries the same Content-Security-Policy (a meta tag after the
viewport tag). It allows scripts only from this site and the pinned jsPDF files,
so inline `<script>` blocks and `onclick="..."` attributes do not run. When a
page needs a new CDN file, add it with an `integrity` hash and add its exact URL
to the policy in every page; `tests/js/pages.test.js` checks both.

## Testing on a phone (camera and location)

Phones allow the camera and location only on HTTPS pages, so time in cannot be tried at
http://127.0.0.1:5500. With the servers running (`.\start-local.cmd`), run:

    ai-service\.venv\Scripts\python.exe scripts\phone_preview.py

and open the address it prints on a phone on the same Wi-Fi. It serves `pages/` and
`assets/` over HTTPS and passes `/app-api/` and `/ai-api/` to the two services, the same
layout as `deploy/nginx-internconnect.conf`. The certificate is made on this PC
(`.local\phone-preview\`), so the phone warns once that the connection is not private:
choose Advanced, then continue. The first time, Windows asks whether Python may use the
network: allow it on private networks only (the Wi-Fi must be set to Private). Anyone on
the same Wi-Fi can reach the address while it runs, so stop it with Ctrl+C when done.
Development only, never on a real server.
