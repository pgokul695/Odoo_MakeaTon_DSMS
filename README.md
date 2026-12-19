# FirstGear · Driving School Management System

Phase 1 includes the [authentication and visual foundation](docs/authentication.md), school selection and persistent appearance settings. The web client uses Next.js App Router, TypeScript, Tailwind and Lucide. The API uses FastAPI, Pydantic, SQLAlchemy 2, psycopg, Alembic, Argon2id, PyJWT and Resend. A second FastAPI process serves synthetic vehicle data. Phase 2 adds the authenticated application shell, central navigation/action registry, command palette (`Ctrl+K`/`Cmd+K`), PostgreSQL-backed global search, personalised widget-based dashboard, school-scoped workspace preferences, notification & action centre foundations, and the first-party extension/capability registry. See [architecture](docs/architecture.md), [database](docs/database.md), [design system](docs/design-system.md), [frontend architecture](docs/frontend-architecture.md), [extension architecture](docs/extension-architecture.md), [implementation status](docs/implementation-status.md), [testing](docs/testing.md), [decisions](docs/decisions/README.md), [requirements](docs/requirements.md) and [roadmap](docs/roadmap.md).

## Initial setup

Use Linux, Python 3.12+ (tested with 3.13), uv, Node 24 LTS with npm, OpenSSL and native PostgreSQL (tested with 18). Use ordinary user privileges for all application commands. Start in the repository root unless stated otherwise.

### PostgreSQL

For [Ubuntu](https://www.postgresql.org/download/linux/ubuntu/)

```sh
sudo apt update
sudo apt install postgresql postgresql-client
sudo systemctl enable --now postgresql
```

For [Fedora](https://www.postgresql.org/download/linux/redhat/), run initialization only on a fresh installation without an existing cluster.

```sh
sudo dnf install postgresql-server postgresql
sudo postgresql-setup --initdb
sudo systemctl enable --now postgresql
```

Create two unprivileged roles with different local passwords and their databases. Use a URL-safe password or percent-encode it in URLs.

```sh
sudo -u postgres createuser --pwprompt driving_school
sudo -u postgres createuser --pwprompt driving_school_test
sudo -u postgres createdb -O driving_school driving_school
sudo -u postgres createdb -O driving_school_test driving_school_test
sudo -u postgres psql -c 'REVOKE CONNECT ON DATABASE driving_school FROM PUBLIC'
sudo -u postgres psql -c 'REVOKE CONNECT ON DATABASE driving_school_test FROM PUBLIC'
sudo -u postgres psql -c 'GRANT CONNECT ON DATABASE driving_school TO driving_school'
sudo -u postgres psql -c 'GRANT CONNECT ON DATABASE driving_school_test TO driving_school_test'
psql -h localhost -U driving_school -d driving_school
```

Exit psql with `\q`. If TCP authentication uses ident, find the file with `sudo -u postgres psql -c 'show hba_file'`. Add these entries before broader host rules and reload PostgreSQL with `sudo systemctl reload postgresql`. Keep local peer administration intact.

```text
host driving_school driving_school 127.0.0.1/32 scram-sha-256
host driving_school driving_school ::1/128 scram-sha-256
host driving_school_test driving_school_test 127.0.0.1/32 scram-sha-256
host driving_school_test driving_school_test ::1/128 scram-sha-256
```

### Configure and migrate

```sh
cd backend
uv sync --locked
cp .env.example .env
chmod 600 .env
sed -i "s/^JWT_SECRET_KEY=.*/JWT_SECRET_KEY=$(openssl rand -hex 32)/" .env
# Edit DATABASE_URL in .env to use your development role password
uv run alembic upgrade head
uv run alembic check
uv run python -m app.seed
cd ../services/mock-morth
uv sync --locked
cp .env.example .env
cd ../../frontend
npm ci
cp .env.example .env.local
```

The backend reads its own .env from its working directory. Keep APP_ENV=development locally. Set FRONTEND_URL to the browser origin without a trailing slash. NEXT_PUBLIC_API_URL is public and includes /api/v1. Use localhost consistently on both ports. Production and staging require HTTPS, a private generated JWT key, real database settings and Resend. Rotate JWT_SECRET_KEY to invalidate every session.

### Start services

From the root run `python3 scripts/dev.py` for labeled logs and Ctrl+C shutdown, or run each line in a separate terminal.

```sh
cd backend && uv run uvicorn app.main:app --reload --port 8000
cd frontend && npm run dev
cd services/mock-morth && uv run uvicorn app.main:app --reload --port 8001
```

Open [the app](http://localhost:3000), [backend docs](http://localhost:8000/docs) or [mock docs](http://localhost:8001/docs). Both APIs expose GET /health. In backend, run `uv run python -m app.integrations.morth` to check MORTH_API_BASE_URL. For debugging, remove --reload and attach your IDE to the corresponding .venv interpreter.

### Development-only accounts

Both schools use the password `Gear-demo-2026!`. Use `firstgear.owner@example.com` or replace owner with an alias below. Substitute hilltop for firstgear to test isolation. Re-running the seed skips existing school slugs. Only FirstGear enables open student and parent registration, using code `firstgear`.

| Aliases | Access |
| --- | --- |
| owner, admin, office | Owner, administrator, office staff respectively |
| isha, rahul | Instructors assigned to Arya and Dev respectively |
| arya, dev | Students |
| maya, sam | Parents linked to Arya and Dev respectively |

Owners and admins use School users to invite, adjust roles and toggle memberships. For **global** account control only a trusted backend operator runs `uv run python -m app.accounts firstgear.arya@example.com deactivate` or uses activate. This revokes sessions and outstanding account tokens. Never seed a production database.

### Email walkthrough

For local testing run the launcher with `EMAIL_PROVIDER=development python3 scripts/dev.py` from the root. The development provider writes private JSON messages to backend/.outbox. Open the newest matching file locally and copy the complete URL from the text field including its fragment. Never serve, share or commit this directory. Delete development messages when finished.

1. Sign in as owner, open School users and invite a fresh address. Open the link, enter a name and password and accept. For an existing address, review the school and role, then sign in inline or use the matching active session.
2. Create an account with code firstgear and another fresh address. Open the verification link and confirm. Check for a welcome message. Use Resend verification if needed.
3. Choose Forgot password for a verified user. Open the reset link, submit a new password and look for the password changed message. Previous sessions should fail on their next request.

Wait at least a minute before reissuing a link. Invitation resend replaces any outstanding link for that school, email and role. A failed invitation submission returns 502 and the saved invitation can be reissued. Verification and reset requests intentionally return generic responses. Check email.failed events for submission errors. Provider acceptance does not establish inbox delivery.

For [Resend](https://resend.com/docs/send-with-python), verify a sending domain and create a sending key. Set EMAIL_PROVIDER=resend, RESEND_API_KEY, EMAIL_FROM and optionally EMAIL_REPLY_TO in backend/.env, then restart. Disable tracking on private links and test fragment preservation. Never use real recipients in automated tests.

### Checks

```sh
cd backend
TEST_DATABASE_URL='postgresql+psycopg://driving_school_test:YOUR_TEST_PASSWORD@localhost:5432/driving_school_test' uv run pytest -q
cd ../services/mock-morth
uv run pytest -q
cd ../../frontend
npm run lint && npm run typecheck && npm run build
```

The backend suite requires a distinct local database ending in _test. It creates tables inside a temporary transaction-scoped schema and rolls back. Alembic runs separately against the configured development database. Browser smoke checks should cover the email walkthrough, mobile navigation, switching schools and signing out.

### Phase 1 upgrade and browser smoke test

For an existing installation keep your environment files. Run `uv sync --locked` and `uv run alembic upgrade head` inside backend, then `npm ci` in frontend. No reseed or database reset is required. Use the account menu to change appearance. Multiple active schools without a valid saved choice trigger a picker inside /dashboard.

Run the optional Chromium check against a **disposable seeded development database** on the default ports. It creates synthetic accounts, memberships, preferences and private messages. Start the native stack with EMAIL_PROVIDER=development. The test checks the local outbox response header before interacting. Use a separate terminal from the repository root.

```sh
browser_tools=$(mktemp -d)
npm install --prefix "$browser_tools" playwright
"$browser_tools/node_modules/.bin/playwright" install chromium
NODE_PATH="$browser_tools/node_modules" LOCAL_AUTH_SMOKE=1 node scripts/auth-smoke.cjs
```

Optional SMOKE_IMAGES points to an existing private directory for screenshots. The script checks login, school isolation, invitation activation, registration, verification, reset and old cookie invalidation, theme restoration, invalid link recovery and membership selection. Review mock and API test commands above separately.

### Troubleshooting

- For connection errors check `pg_isready -h localhost`, port 5432, role passwords and database ownership. Run migrations from backend before seeding.
- For 403 errors verify scheme, hostname and port, account verification and membership. All writes require the exact Origin and X-CSRF header with value 1. Swagger on port 8000 cannot perform browser writes with the default origin.
- For 401 responses sign in again. For 429 responses allow a minute before retrying. Check local clocks and use only the latest unconsumed link.
- If ports are busy stop conflicting dev processes or update both frontend and backend origins. Rebuild Next after changing public deployment variables.
