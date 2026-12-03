# The Stampede — Purple Team

The Stampede is a UNO student community web application where students can discover and create campus events, connect with other students, and participate in activities. Students can use the platform to find events, clubs, tutoring opportunities, and other campus connections.

## Technologies

- Python 3.12+
- Django 5.2.17
- Django Allauth 65.20.1
- SQLite
- HTML and CSS
- Git and GitHub

## Start Locally (Windows PowerShell)

From the project folder:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py runserver
```

Open the local development server at:

```text
http://127.0.0.1:8000/
```

## Start Locally (WSL / Linux)

From the project folder:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Open the local development server at:

```text
http://127.0.0.1:8000/
```

## Authentication

Students register using a username, a UNO email address ending in `@unomaha.edu`, and a password.

Email verification is required before accessing the main application features. Django Allauth handles email verification and account authentication.

Protected features require an authenticated account with a verified UNO email address. Verification confirms access to the email inbox but does not independently verify current student enrollment.

## Main Features

- **User Accounts:** Register, log in, log out, and verify UNO email addresses.
- **Home Feed:** Browse upcoming Stamps created by the student community.
- **Create Stamps:** Create campus events with titles, descriptions, dates, times, locations, categories, costs, and participant limits.
- **Search and Filtering:** Search Stamps by keywords and filter by category, date, location, cost, and availability.
- **Stamp Management:** View, edit, and cancel or delete Stamps according to available permissions.
- **Participation:** Join and leave Stamps and view participation information.
- **User Profiles:** View and edit profiles, including display names, biographies, interests, and campus locations.
- **Following:** Follow other students and discover events from followed users.
- **Recommendations:** Discover events based on community activity and followed users.
- **Reporting:** Report inappropriate content where reporting functionality is available.

## Database

The project uses SQLite for local development. Django migrations manage database schema changes.

Run migrations after pulling project updates:

```bash
python manage.py migrate
```

The database file and user accounts are not included in the repository. Each developer can create a local database by running migrations.

## Checks and Tests

Run Django's system check:

```bash
python manage.py check
```

Check for missing migrations:

```bash
python manage.py makemigrations --check --dry-run
```

Run the project test suite:

```bash
python manage.py test
```

The current test suite contains 29 tests covering authentication, participation, homepage behavior, and search functionality.

## Project Structure

```text
The-Stampede/
├── stampede/          # Main Django project configuration
├── stamps/            # Main application
│   ├── migrations/    # Database migrations
│   ├── templates/     # HTML templates
│   ├── static/        # CSS and static assets
│   ├── models.py      # Database models
│   ├── views.py       # Application views
│   ├── home_views.py  # Homepage and feed functionality
│   ├── forms.py       # Application forms
│   └── tests.py       # Application tests
├── requirements.txt   # Python dependencies
├── manage.py          # Django management utility
└── db.sqlite3         # Local development database
```

## Development Notes

- Use a verified UNO email address to access protected features.
- Do not commit private credentials, secret keys, or local environment files.
- Run migrations after pulling changes that introduce new database migrations.
- Run the test suite before committing changes.
- Keep dependencies synchronized with `requirements.txt`.

## Team

Purple Team — The Stampede