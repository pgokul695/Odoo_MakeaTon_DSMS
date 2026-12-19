# Engineering conventions

- Preserve existing behaviour, tests and unrelated files. Keep Phase 0 native. Obtain explicit approval before introducing Docker, queues, caches, process managers or unrelated infrastructure.
- Put versioned FastAPI transport and input models under backend/app/modules. Keep shared policy and authentication primitives in core, persistence in db and provider-specific calls in integrations. Keep the synthetic MoRTH service independent. Use snake_case for Python and SQL, PascalCase for models and React components and camelCase for TypeScript functions.
- Use uv and npm with their committed locks. Generate and inspect an Alembic migration for each schema change. Check upgrade, downgrade on disposable data and drift. Use UUIDs, UTC-aware timestamps, school timezone presentation and integer paise.
- Derive identity from the validated cookie and current account version. Require active verified users and active memberships. Scope each school query by school_id even when looking up UUIDs. Use composite foreign keys and test denial across schools, roles and guardian relationships. Restrict document permissions independently. Never trust client roles or frontend guards.
- Keep passwords hashed with Argon2id. Keep JWTs HTTP-only, check CSRF and origin on writes, rotate single-use tokens under lock. Never include credentials, link fragments or private documents in logs, public variables, fixtures or commits.
- Append audit events in the business transaction for security and administrative changes. Include a request ID, actor and school when available. Do not rewrite history. Track provider submission separately from delivery. Use bounded timeouts and synthetic test providers.
- Run both PostgreSQL-backed backend tests and mock tests per README, lint, typecheck, build and smoke-test affected flows. Use a separate local test role and database. Update docs when contracts or setup change.

## Authentication and workspace UI

- All operational frontend data must originate from backend APIs. Every operational action must work against its authoritative implementation. Never bypass backend authorization for frontend convenience.
- Preserve the visual identity documented in `docs/design-system.md` (authoritative portfolio source: `/home/gokul/Project/Portfolio`). Prefer reusable components and semantic Tailwind tokens. Test light, dark, system and reduced-motion modes. Design mobile and desktop separately where their workflows differ. Prioritize usability and completing real tasks.
- Derive actions from effective permissions and enabled school capabilities (`docs/extension-architecture.md`, `docs/frontend-architecture.md`). Keep `docs/implementation-status.md` accurate and never fabricate operational data for unimplemented modules.
- Keep authentication links in URL fragments until explicit POST confirmation. Never pass user-supplied return destinations to navigation APIs. Test against a disposable PostgreSQL database and local outbox. Do not introduce unrelated infrastructure without justification and developer approval.

