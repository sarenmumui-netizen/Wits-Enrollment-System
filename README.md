# CIT University — Unofficial Student Portal Prototype

An independent educational prototype built with Django, Bootstrap 5, and SQLite. It uses fictional people and academic records; it is not affiliated with or connected to CIT University, a real university portal, banking service, or payment provider.

## Requirements

- Python 3.10+
- pip

## Local setup

From the project directory:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Open `http://127.0.0.1:8000/`.

## Demo accounts

The sample records are fictional. Only run the seed command on a fresh local demo database. New accounts have no usable passwords until you set them interactively. Use unique demo passwords and never enter university credentials or real student information.

```powershell
python manage.py changepassword julia.santos
python manage.py changepassword marco.reyes
python manage.py changepassword portal.admin
```

The accounts above are the sample student, instructor and administrator respectively. Django stores password hashes in the local database, which is excluded from Git.

## Included workflows

- Student-only profile, grade, ledger, schedule, curriculum, and evaluation views
- Enrollment selection with unit caps, prerequisites, duplicate prevention, capacity checks, and schedule-conflict detection
- Fictional tuition assessment and simulated enrollment fee payment
- Administrators enter marks from 0 to 5 in Django Admin. The final grade is independent of exam marks. A final grade of 3 or above passes. Blank finals remain pending and are excluded from the unit-weighted GWA.
- Announcements, unread notifications, and mark-as-read
- Responsive portal layout and a plotted Monday–Sunday schedule
- Django admin for administrator-managed data

## Configuration and production database

Local development uses SQLite and generates a temporary signing key at startup unless DJANGO_SECRET_KEY is set. Restarting without a persistent key invalidates existing sessions. Set `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, and `DJANGO_ALLOWED_HOSTS` in the environment before deployment. For PostgreSQL, set `DATABASE_URL` to a PostgreSQL connection string supplied privately. Keep credentials outside source control and disable debug mode outside local development. PostgreSQL support is provided by `psycopg`.

## Validation

```powershell
python manage.py check
python manage.py makemigrations
python manage.py migrate
python manage.py test
```

The UI loads Bootstrap and Font Awesome from their public CDNs; an internet connection is needed for those external visual assets.
