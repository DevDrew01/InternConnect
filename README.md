# InternConnect

An internship monitoring portal with AI-assisted resume drafting, job postings and content-based matching. Work in progress.

## Set up on a new Windows PC

The repository holds the code only. The Python environment, the AI model, the O*NET data, the database and your accounts are not in it.

### 1. Install

- Git
- Python 3.14
- MySQL Server 8.0, running as a Windows service, with a user that may create a database

### 2. Get the code

```powershell
git clone -b feature/ai-service https://github.com/DevDrew01/InternConnect.git
```

```powershell
cd InternConnect
```

`-b feature/ai-service` selects the branch with the latest work. Run every command below from this folder.

### 3. Install the Python packages

```powershell
py -3.14 -m venv ai-service\.venv
```

```powershell
ai-service\.venv\Scripts\python.exe -m pip install -r ai-service\requirements.txt -r app-service\requirements.txt
```

### 4. Get the matching model (about 90 MB)

```powershell
ai-service\.venv\Scripts\python.exe ai-service\download_model.py
```

Without it the servers still start and the AI health check still says `ok`, but every match score is unavailable.

### 5. Get the O*NET data

Either copy the `ai-service\onet_data` folder (about 43 MB) from a PC that already runs InternConnect, or download the O*NET 31.0 CSV ZIP from <https://www.onetcenter.org/database.html>, save it as `ai-service\onet_data\onet_database.zip` and run:

```powershell
ai-service\.venv\Scripts\python.exe ai-service\download_onet_data.py
```

Without it, career suggestions and occupation lookups are unavailable.

### 6. Start

```powershell
.\start-local.cmd -InitDatabase
```

The first run asks for the MySQL username and password and saves them, encrypted for that Windows user only, in `.local\`. `-InitDatabase` creates the database and tables without touching existing records; use it again after pulling a change that adds tables. Day to day, run `.\start-local.cmd` alone.

Keep the window open and go to <http://127.0.0.1:5500/pages/auth/login.html>. Ports 5500, 8000 and 8001 must be free.

### 7. Create the first accounts

The database starts empty.

1. Sign up as a school coordinator and choose a new class code.
2. Interns and partner companies sign up with that class code.
3. The coordinator approves them under Requests.

Sign-up codes are not emailed on a local setup: they are printed in the server window.

## Optional: grammar fixes on resume lines

A local model (Qwen2.5-1.5B-Instruct, about 3 GB) can suggest grammar fixes on drafted resume lines. It is off by default and needs about 7 GB of free memory. Download it once:

```powershell
ai-service\.venv\Scripts\python.exe ai-service\download_model.py --resume-model
```

Then start with it turned on:

```powershell
$env:IC_RESUME_MODEL = '1'; .\start-local.cmd
```

## More

- [Account and data API](app-service/README.md)
- [AI service](ai-service/README.md)
- [Local startup and page styling](scripts/LOCAL_STARTUP.md)
- [Server deployment](deploy/README.md)
