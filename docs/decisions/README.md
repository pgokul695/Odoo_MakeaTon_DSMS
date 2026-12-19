# Accepted Phase 0 decisions

| ADR | Decision and rationale | Consequence |
| --- | --- | --- |
| 001 | A modular monolith keeps account, school and audit writes transactional. | Add domains under app/modules, extract services only for a proven boundary. |
| 002 | Native PostgreSQL, uv and npm allow ordinary breakpoints, direct logs and database tools on Linux. | Developers install runtimes and manage ports. No container setup. |
| 003 | PostgreSQL supports composite references, row locks, advisory locks and future range exclusion constraints. | Tests need PostgreSQL. Review Alembic SQL before applying changes. |
| 004 | Argon2id and an expiring HTTP-only signed cookie keep browser authentication simple. | Logout clears the browser cookie. A copied JWT remains usable until expiry or account version change. No refresh tokens. Exact origin and custom header protect writes. |
| 005 | Resend provides transactional submissions. A private disk outbox and in-memory test provider make credentials optional locally. | Synchronous submission has an eight-second SDK timeout setting. Operators investigate failures and reissue manually. |
| 006 | A shared schema separates global identity from school roles and explicit relationships. | Scope all queries and enforce same-school keys. School managers cannot disable global accounts. |
| 007 | An independent synthetic MoRTH API gives the integration a realistic network boundary without access to restricted systems. | Contracts are provisional. Confirm approvals and field mappings before any real integration. |
| 008 | A non-consuming POST preview validates fragment links and returns the school, intended role and mailbox only to an invitation holder. | Confirmation repeats validation under lock. Invalid or stale links have explicit recovery actions. |
| 009 | A user preference row stores the theme and last selected school. | Membership keys ensure the school belongs to that user. The server rechecks active status. A preference never grants access. |
| 010 | Local variable fonts and semantic CSS tokens reproduce the portfolio's typography and color pairs. | Theme initialization precedes hydration. No remote font request is needed on private link pages. |
| 011 | Global preferences (`preferences`) and school-membership preferences (`workspace_preferences`) are stored separately, with action/widget IDs validated against controlled registries. | A user's layout adapts per school and never grants access to disabled or unauthorized features. |
| 012 | First-party optional extensions use a static backend registry (`app/core/extensions.py`) and `school_extensions` table without runtime plugin loading. | Planned extensions cannot be enabled until their operational modules exist. |
