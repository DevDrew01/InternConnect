# InternConnect

OJT monitoring portal for interns, coordinators and partner companies. Thesis project (BSCS), PHINMA - St. Jude College Dasmariñas.

Not deployed yet, runs locally only.

## Features

- Attendance with camera photo and location check
- Reports, with resume lines drafted from the approved ones
- Job matching and career suggestions (Sentence-BERT + O*NET, runs locally)
- Placements, documents and MOA tracking
- Alumni accounts

## Stack

HTML/JS + Tailwind, FastAPI, MySQL 8, Python 3.14

## Setup (Windows)

You need Git, Python 3.14 and MySQL Server 8.0 running.

```powershell
git clone https://github.com/DevDrew01/InternConnect.git
cd InternConnect
py -3.14 -m venv ai-service\.venv
ai-service\.venv\Scripts\python.exe -m pip install -r ai-service\requirements.txt -r app-service\requirements.txt
ai-service\.venv\Scripts\python.exe ai-service\download_model.py
```

For O*NET, download the 31.0 CSV zip from [onetcenter.org](https://www.onetcenter.org/database.html), save it as `ai-service\onet_data\onet_database.zip`, then:

```powershell
ai-service\.venv\Scripts\python.exe ai-service\download_onet_data.py
```

## Run

```powershell
.\start-local.cmd -InitDatabase
```

It asks for your MySQL login the first time. After that, plain `.\start-local.cmd` is enough (use `-InitDatabase` again if a pull adds tables).

Open http://127.0.0.1:5500/pages/auth/login.html

## Notes

- The database starts empty. Sign up as coordinator first and make a class code, then use it for interns and companies.
- Sign-up codes show up in the server window, not in your email.
- If match scores say unavailable, check that the model downloaded.
- Optional grammar fixes for resume lines (~3 GB download, needs ~7 GB RAM): run `download_model.py --resume-model`, then set `$env:IC_RESUME_MODEL = '1'` before starting.
- To try time in on a phone, see [Testing on a phone](scripts/LOCAL_STARTUP.md#testing-on-a-phone-camera-and-location).

## Docs

- [app-service](app-service/README.md)
- [ai-service](ai-service/README.md)
- [local setup details](scripts/LOCAL_STARTUP.md)
- [deployment](deploy/README.md)
