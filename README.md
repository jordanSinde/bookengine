# BookEngine

BookEngine is a local-first portfolio project for booking exclusive, one-hour venue slots. The backend supports one-hour slot generation, five-minute holds, authenticated confirmation and cancellation, and manager workflows. The React client supports search, availability, account access, confirmation, a printable receipt and reservation history. The manager workspace covers resources, schedules, the operational calendar, reservations and audit. The Concurrency Lab runs real PostgreSQL contention and checks the reservation invariants.

## Local quick start

Use Python 3.13, Node.js 22.12 or newer in the 22.x line, npm 10 and PostgreSQL 16. The backend requires a PostgreSQL database on loopback and keeps the development and test databases separate.

On macOS with Homebrew, install and start PostgreSQL 16, then add its tools to your shell's PATH.

```sh
brew install postgresql@16
brew services start postgresql@16
export PATH="$(brew --prefix postgresql@16)/bin:$PATH"
```

On a fresh local PostgreSQL instance, create the role and development database using an administrative connection. Replace the password in `backend/.env` with your local password. If the password contains URL-reserved characters, percent-encode them.

```sh
createuser --pwprompt --createdb bookengine
createdb --owner=bookengine bookengine_dev
```

The role's `CREATEDB` privilege lets pytest-django create and remove the dedicated `bookengine_test` database. Use a role and instance dedicated to local development.

```sh
cd backend
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -c 'import secrets; print(secrets.token_urlsafe(48))'
```

Set `SECRET_KEY` to the generated value and configure `DATABASE_URL` in `backend/.env`. For a password-authenticated local connection the URL takes the form `postgresql://bookengine:YOUR_PASSWORD@127.0.0.1:5432/bookengine_dev`. Confirm the database name and port before migrating. Set `DEMO_PASSWORD` to a local password that passes Django's validators before running `seed_demo`. Skip seeding for an empty catalog.

```sh
python manage.py migrate
python manage.py seed_demo
python manage.py runserver 127.0.0.1:8000
```

In a second terminal, from the repository root:

```sh
cd frontend
npm ci
npm run dev
```

Open the [client application](http://127.0.0.1:5173/) and check [the proxied database health endpoint](http://127.0.0.1:5173/api/v1/health/). Vite forwards `/api` to Django on port 8000. For a connection failure, verify the port with `pg_isready -h 127.0.0.1 -p 5432` and check the role, credentials and database name.

## Local demonstration

All demo accounts use the `DEMO_PASSWORD` set when they are first created.

| Role | E-mail |
| --- | --- |
| Client | `alice@bookengine.example.invalid` |
| Client | `samuel@bookengine.example.invalid` |
| Manager | `manager@bookengine.example.invalid` |

The seed command adds six fictional venues with local illustrations and hours for the next 30 Douala dates. It also adds future bookings, completed and cancelled examples, and manual closures. Repeating it on the same date preserves existing records, including changed passwords and prices. Later runs add missing upcoming dates and dated examples as the calendar rolls forward. Seeded past and future examples do not generate confirmation e-mail. [Image provenance](docs/DEMO_ASSETS.md)

Use the [client application](http://127.0.0.1:5173/) to book and manage a slot. Sign in with the demo manager account to open the [manager workspace](http://127.0.0.1:5173/manager). The [OpenAPI schema](http://127.0.0.1:8000/api/v1/schema/) and [API guide](docs/API.md) also describe the manager endpoints.

To change an existing local account role or add missing slots on demand:

```sh
python manage.py set_user_role manager@bookengine.example.invalid MANAGER
python manage.py generate_slots --days 30
```

Slot generation preserves existing rows and manual closures.

### Concurrency Lab

Set `DEBUG=true` and `ENABLE_LAB=true` in `backend/.env`, then restart Django on loopback. Sign in with the demo manager account and open the [Concurrency Lab](http://127.0.0.1:5173/lab) from the manager workspace. Start with **Dernier créneau** and 10 participants. The result lists the winning hold, the actual conflicts, the confirmed booking and the observed peak of overlapping calls.

The lab also runs double confirmation, expiration and cancellation followed by rebooking. Each execution uses a fresh private fixture and releases it after the workers finish. If the server process stopped abruptly, run `python manage.py cleanup_lab` to remove leftover lab fixtures while the lab is idle. The measured latencies describe the local execution. [Concurrency and isolation](docs/CONCURRENCY.md#concurrency-lab)

### Expiring holds

Availability and hold creation respect the deadline immediately. Use the expiration command to persist expired statuses in batches.

```sh
python manage.py expire_holds --batch-size 100
```

### Running the worker

From `backend/`, use one terminal for Django and another for the worker.

```sh
python manage.py run_worker
```

Use `python manage.py run_worker --once` to run a single bounded cycle. The worker persists expired holds and completed bookings and processes the confirmation outbox. The default file email backend writes to `backend/local-emails/`. Set `EMAIL_FILE_PATH` to change the directory or set `EMAIL_BACKEND` to Django's console email backend to inspect messages in the worker terminal.

The booking commits before any delivery attempt. The hold deadline and the displayed completion status still take effect when the worker is offline. See the [reservation API](docs/API.md#reservations) and the [locking rules](docs/CONCURRENCY.md).

## Local checks

Run these from `backend/`, with the virtual environment active:

```sh
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py spectacular --validate --fail-on-warn --file /tmp/bookengine-openapi.yml
pytest
ruff check .
ruff format --check .
```

Run these from `frontend/` after `npm ci`:

```sh
npm run lint
npm run typecheck
npm test
npm run build
npm run preview
```

The production preview uses [port 4173](http://127.0.0.1:4173/) and proxies the API to the same local Django server.

### End-to-end browser tests

With the backend virtual environment installed and local PostgreSQL running, run these from `frontend/`.

```sh
npx playwright install chromium
npm run test:e2e
```

The runner reads the PostgreSQL connection from `backend/.env` or the environment. Set `E2E_DATABASE_URL` to use a different local instance or role. The role needs to connect to the `postgres` maintenance database and create databases. The runner creates and drops a unique test database and uses ports 8019 and 4189, separate from the running demo. It starts Django and a Vite production preview, seeds fictional accounts and venues, and runs Playwright against both. Set `PLAYWRIGHT_CHANNEL=chrome` to use a locally installed Google Chrome. [Playwright installation](https://playwright.dev/docs/intro)

Append Playwright arguments after `--`, for example `npm run test:e2e -- --grep "contest"`. A failed run retains the Playwright trace under `frontend/test-results/`. The expiry case sets timestamps directly in its disposable database through a test-only script.

See [architecture](docs/ARCHITECTURE.md), [design notes](docs/DESIGN_NOTES.md) and [test results](docs/TEST_RESULTS.md).
