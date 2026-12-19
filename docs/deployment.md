# FirstGear Deployment Guide

This guide covers native Linux production deployment for FirstGear on an existing PostgreSQL server behind an existing Cloudflare Tunnel (`cloudflared`) at **`https://firstgear.gokulp.online`**, without introducing Docker, Kubernetes, or extra reverse proxies.

## 1. Server Prerequisites

- Linux host (x86_64/arm64) with `systemd`
- Python `3.12+` and `uv`
- Node.js `20+` and `npm`
- PostgreSQL `15+` (existing server instance on `127.0.0.1:5432`)
- `openssl`, `pg_dump`, `pg_restore`
- Optional OCR system tools: `pdftotext` (`poppler-utils`) and `tesseract` (`tesseract-ocr`)
- Existing `cloudflared` daemon (do **not** modify `cloudflared.service` automatically)

## 2. Port Allocations

Only the Next.js frontend is exposed publicly through Cloudflare Tunnel. FastAPI and Mock MoRTH bind strictly to loopback.

| Service | Bind Address | Exposure |
|---|---|---|
| Next.js Frontend (`firstgear-frontend`) | `127.0.0.1:5015` | Public via Cloudflare Tunnel (`https://firstgear.gokulp.online`) |
| FastAPI Backend (`firstgear-backend`) | `127.0.0.1:5014` | Internal only (proxied by Next.js `/api/v1/*` rewrites) |
| Mock MoRTH (`firstgear-morth`) | `127.0.0.1:5013` | Internal only (`MORTH_API_BASE_URL=http://127.0.0.1:5013`) |
| PostgreSQL | `127.0.0.1:5432` | Internal only |

## 3. PostgreSQL Setup

Create a dedicated non-superuser role and database (`firstgear_deployment`):

```sql
CREATE USER firstgear_app WITH PASSWORD 'STRONG_RANDOM_PASSWORD' NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE DATABASE firstgear_deployment OWNER firstgear_app;
\c firstgear_deployment
CREATE EXTENSION IF NOT EXISTS pgcrypto;
```

## 4. Environment Configuration

Templates live in `deploy/env/`:

- `deploy/env/backend.env.example` → `deploy/env/backend.env` (or `/etc/firstgear/backend.env` for systemd)
- `deploy/env/frontend.env.example` → `deploy/env/frontend.env` (or `/etc/firstgear/frontend.env`)
- `deploy/env/morth.env.example` → `deploy/env/morth.env` (or `/etc/firstgear/morth.env`)

Key variables:
- **Backend**: `APP_ENV=production`, `DATABASE_URL`, `JWT_SECRET_KEY` (32+ bytes hex via `openssl rand -hex 32`), `FRONTEND_URL=https://firstgear.gokulp.online`, `TRUSTED_ORIGINS_CSV=https://firstgear.gokulp.online`, `TRUSTED_HOSTS_CSV=firstgear.gokulp.online,127.0.0.1,localhost`, `EMAIL_PROVIDER=resend`, `RESEND_API_KEY`, `EMAIL_FROM`, `MORTH_API_BASE_URL=http://127.0.0.1:5013`, `PAYMENT_PROVIDER=razorpay`, `RAZORPAY_MODE=test`, `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, `STORAGE_DIR=/var/lib/firstgear/uploads`.
- **Frontend**: `PORT=5015`, `HOSTNAME=127.0.0.1`, `BACKEND_INTERNAL_URL=http://127.0.0.1:5014`, `NEXT_PUBLIC_APP_URL=https://firstgear.gokulp.online`, `NEXT_PUBLIC_RAZORPAY_KEY_ID`, `NEXT_PUBLIC_APP_DEBUG_UI=false`.
- **Mock MoRTH**: `MORTH_HOST=127.0.0.1`, `MORTH_PORT=5013`.

Always restrict secret file permissions (`chmod 600`) and never commit `.env` files.

## 5. Automated Runner (`./deploy.sh`)

```bash
./deploy.sh setup                          # Check prereqs, create env files, install deps, migrate, build
./deploy.sh build                          # Build Next.js production bundle
./deploy.sh start                          # Verify DB -> start MoRTH -> Backend -> Worker -> Frontend
./deploy.sh stop                           # Stop only FirstGear-managed PIDs
./deploy.sh restart                        # Stop and start in dependency order
./deploy.sh status                         # Show service PID status
./deploy.sh logs [service] [--follow|-f]   # Tail redacted logs (frontend|backend|morth|worker|all)
./deploy.sh migrate                        # Backup populated DB, then run alembic upgrade head
./deploy.sh seed-demo [--with-extensions]  # Explicit demo seeding (never auto-run)
./deploy.sh health                         # Probe PostgreSQL, MoRTH, Backend, and Frontend
./deploy.sh backup                         # Backup PostgreSQL dump + persistent STORAGE_DIR
./deploy.sh update                         # Pull branch, sync deps, migrate, rebuild, restart
```

## 6. systemd Installation (Optional Persistent Services)

For production boot persistence without touching `cloudflared.service`:

```bash
sudo ./deploy/systemd/install-systemd.sh /opt/firstgear
sudo cp deploy/env/backend.env /etc/firstgear/backend.env
sudo cp deploy/env/frontend.env /etc/firstgear/frontend.env
sudo cp deploy/env/morth.env /etc/firstgear/morth.env
sudo chown firstgear:firstgear /etc/firstgear/*.env
sudo chmod 600 /etc/firstgear/*.env
sudo systemctl start firstgear.target
```

Check status and logs with `systemctl status firstgear.target` and `journalctl -u firstgear-backend -f`.

## 7. Cloudflare Tunnel & DNS Configuration

Add an ingress rule to your existing `/etc/cloudflared/config.yml` **above** the catch-all `http_status:404` rule:

```yaml
ingress:
  - hostname: firstgear.gokulp.online
    service: http://127.0.0.1:5015
```

Register DNS via Cloudflare Tunnel:

```bash
cloudflared tunnel route dns <TUNNEL_NAME> firstgear.gokulp.online
sudo systemctl reload cloudflared
```

Do **not** expose ports `5013` or `5014` in Cloudflare ingress rules.

## 8. Demo Provisioning

Seeding is strictly explicit and never runs automatically on startup:

```bash
./deploy.sh seed-demo --with-extensions
```

## 9. Persistent Storage, Backups & Rollback

- **Persistent Uploads**: Stored in `STORAGE_DIR` (`/var/lib/firstgear/uploads`), outside `frontend/.next` and temporary directories.
- **Backup**: `./deploy.sh backup` runs `scripts/backup.sh` to create timestamped `database.dump` + `documents.tar.gz` + `SHA256SUMS` (excluding `.env` secrets).
- **Restore**: `./scripts/restore.sh ./backups/<STAMP>` with `TARGET_DATABASE_URL` and `TARGET_STORAGE_DIR`.
- **Rollback**: Stop services (`./deploy.sh stop`), restore the pre-migration backup via `scripts/restore.sh`, check out the previous commit, run `./deploy.sh build && ./deploy.sh start`.

## 10. Troubleshooting

- **`Invalid request origin` (403)**: Ensure `FRONTEND_URL=https://firstgear.gokulp.online` and `TRUSTED_ORIGINS_CSV` include the exact HTTPS origin, and `uvicorn` runs with `--proxy-headers --forwarded-allow-ips=127.0.0.1`.
- **Port already in use**: Check `ss -tlnp | grep -E '5013|5014|5015'`. Never kill unrelated processes; adjust `FRONTEND_PORT`/`BACKEND_PORT`/`MORTH_PORT` if needed.
- **Missing OCR tools**: Install `poppler-utils` and `tesseract-ocr` if `/api/v1/schools/{id}/system/status` reports `ocr_pdftotext_available: false`.
