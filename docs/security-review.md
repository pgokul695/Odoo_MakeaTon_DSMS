# Security Review (Phase 9)

## Verified Controls
- **Authentication & Sessions**: Argon2id password hashing (`argon2-cffi`), HTTP-only `SameSite=Lax` JWT session cookies (`Secure` when HTTPS), `session.version` server-side revocation on password reset or global deactivation.
- **CSRF & Origin Enforcement**: All non-GET/HEAD/OPTIONS mutations require exact `Origin == FRONTEND_URL` and `X-CSRF: 1`.
- **Multi-Tenant Isolation**: Every domain model inherits `Tenant` (`school_id`), uses composite foreign keys where applicable, and scopes queries by `m.school_id`. Cross-school denial is covered across all phase test suites (`test_foundation.py` through `test_phase9.py`).
- **Relationship & Role Authorization**: Parent-learner access requires active `Guardian` links; private instructor assessment notes are stripped for `parent` users; `garage` routes return 403/404 when the extension is disabled.
- **Payment & Webhook Security**: Razorpay signature verification uses raw request body HMAC-SHA256 (`payments.py`); webhook events are deduplicated idempotently.
- **Private Documents**: Stored outside web root, served via authorized `FileResponse` only after membership/guardian/permission checks.
- **Rate Limiting**: In-process 40 writes/min per client IP in `main.py` (single-process; multi-worker deployments require shared rate limiting at the reverse proxy).

## Deployment Hardening Requirements
- Keep `APP_ENV=production`, `EMAIL_PROVIDER=resend`, and `RAZORPAY_MODE=test` (until explicit live authorization).
- Do **not** expose `services/mock-morth` (port `8001`) or `/api/v1/simulation` to the public internet (see `deploy/nginx/firstgear.conf`).
- Never run `app.seed` or `app.demo_seed` in production (`demo_seed` enforces an explicit `APP_ENV != "production"` guard).
- External penetration testing has not been performed; this review reflects code inspection and automated authorization tests.
