# Native Linux Deployment Guide (Phase 9)

FirstGear preserves native local development and deploys natively on Linux using `systemd` and `nginx` without requiring Docker.

## Services
1. **Backend API (`deploy/systemd/firstgear-api.service`)**: Runs `uvicorn app.main:app --host 127.0.0.1 --port 8000 --proxy-headers`.
2. **Frontend Web (`deploy/systemd/firstgear-web.service`)**: Runs `npm run start -- --hostname 127.0.0.1 --port 3000` after `npm run build`.
3. **Operational Worker (`deploy/systemd/firstgear-worker.service` + `.timer`)**: Runs `python -m app.worker --once` every 60 seconds for schedule recovery and lesson reminders.
4. **Mock MoRTH (`deploy/systemd/firstgear-morth.service`, optional internal-only)**: Runs on `127.0.0.1:8001`; must **not** be exposed publicly via nginx.
5. **Reverse Proxy (`deploy/nginx/firstgear.conf`)**: Terminates HTTPS, forwards `/api/` and `/health` to `127.0.0.1:8000` and `/` to `127.0.0.1:3000`, and sets security headers.

## Pre-Deployment Checklist
- Run `uv run alembic upgrade head && uv run alembic check` in `backend/`.
- Set `APP_ENV=production`, a 64-hex `JWT_SECRET_KEY`, `FRONTEND_URL=https://...`, `EMAIL_PROVIDER=resend` + `RESEND_API_KEY`, and `RAZORPAY_MODE=test` in `/etc/firstgear/backend.env` (`chmod 600`).
- Verify `GET /health` returns `{"status": "ok", "database": "ok", "worker_mode": "native"}`.
