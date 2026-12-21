# DeepVision CRM Backend

## Setup

From the workspace root in PowerShell:

```powershell
py -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
Copy-Item backend/.env.example backend/.env
```

Set `DATABASE_URL` to a PostgreSQL database reserved for DeepVision CRM. Generate a Fernet key for `MFA_ENCRYPTION_KEY` with:

```powershell
backend/.venv/Scripts/python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Never commit `backend/.env`. The local `.env` is ignored by `backend/.gitignore`.

## Database

Apply migrations:

```powershell
backend/.venv/Scripts/alembic.exe -c backend/alembic.ini upgrade head
```

The initial migration creates identity/security tables and the four system roles. It does not create user accounts or default passwords.

Before enabling login, set `AUTH_SECRET_KEY` to a cryptographically random value of at least 32 characters and set `MFA_ENCRYPTION_KEY` to the generated Fernet key. Then create the first Admin interactively (password input is not echoed):

```powershell
Set-Location .\backend
.\.venv\Scripts\python.exe -m app.cli create-initial-admin
```

If an Admin has lost access to their authenticator, an operator with access to this local server can reset that Admin's enrollment:

```powershell
Set-Location .\backend
.\.venv\Scripts\python.exe -m app.cli reset-admin-mfa
```

The command asks for the active Admin email twice, disables the existing enrollment, deletes recovery codes, and revokes that account's sessions. The next password sign-in displays a new QR code. Use this only after verifying the account owner; do not use it to bypass MFA for a production account.

## Run

```powershell
backend/.venv/Scripts/python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

`GET http://127.0.0.1:8000/api/v1/health` performs a read-only database check. It returns HTTP 503 with a generic status when the database is unavailable; connection details are not returned.

## Test

```powershell
backend/.venv/Scripts/python.exe -c "import sys, pytest; sys.path.insert(0, 'backend'); raise SystemExit(pytest.main(['-q', 'backend/tests']))"
```

The current backend includes authentication/RBAC, organization and intern records, attendance/leave, projects/tasks/time logs, meetings/announcements/notifications/approvals, reports, audit logging, and role-scoped access management. Some requested flows remain incomplete; track them in `../planning/STATUS_SUMMARY.md`.

## Secrets and Accounts

There are no production default users, email addresses, or passwords. The interactive `create-initial-admin` command creates the first account using values typed by the operator. Login will fail closed until `AUTH_SECRET_KEY` (at least 32 random characters) and `MFA_ENCRYPTION_KEY` (Fernet key) are configured in the ignored local `.env`.

For local demo evaluation, the repository also includes `seed_demo.py`, which intentionally creates demonstration accounts when run from the backend folder:

- `admin@deepvision.demo` / `Demo@Admin2024!`
- `ceo@deepvision.demo` / `Demo@CEO2024!`
- `teamlead@deepvision.demo` / `Demo@Lead2024!`
- `employee@deepvision.demo` / `Demo@Emp2024!`
- `intern@deepvision.demo` / `Demo@Intern2024!`

These values are only for local demo seeding and must not be used for production, committed to source, or treated as a real system default.

For a local development auth secret, generate a random value with:

```powershell
backend/.venv/Scripts/python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

For production, also set `COOKIE_SECURE=true`, use HTTPS, set a restricted `CORS_ORIGINS`, and use a dedicated PostgreSQL database and secret manager. Never place real credentials in this document or in the repository.