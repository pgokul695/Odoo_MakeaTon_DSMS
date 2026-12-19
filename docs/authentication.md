# Authentication and visual foundation

## Phase 0 review

Reuse the existing membership graph, Argon2id hashes, JWT cookies, provider interface, token digests and locking. The original pages asked invitees to guess the correct account flow, exposed no preflight status or cooldown, kept passwords after errors and selected the first school by array index. The API client assumed JSON on every response. Theme preference and persisted school selection were absent.

## Visual reference

Compared [gokulp.in](https://gokulp.in/) and its [deployed CSS](https://gokulp.in/_next/static/chunks/0ef2di0w8pie3.css) with the portfolio source globals, layout, buttons and collection controls. The application serves variable Outfit headings and Inter UI text locally. Cards use 16px corners, inputs 12px and primary buttons a pill shape. Focus outlines are 2px with 2px offset. Color transitions use cubic-bezier(.22,1,.36,1) and respect reduced motion.

| Semantic token | Light | Dark |
| --- | --- | --- |
| Background | #eef2f7 | #07162b |
| Foreground | #0c2a4d | #e4ecf7 |
| Surface and input | #ffffff | #0c2140 |
| Secondary | #f4f8fc | #10294d |
| Border | #cbd6e4 | #1c3558 |
| Muted | #4f6280 | #8fa5c4 |
| Primary, information and focus | #1d56b8 | #6fa8f0 |
| Hover | #164696 | #8cbbf5 |
| Accent and success | #007956 | #00d294 |
| Warning | #a84a00 | #fcbb00 |
| Error | #c8284f | #ff6b8a |

Use stronger mixed control outlines for contrast. Keep portfolio gradients, glow effects and personal branding out of task screens.

## Contracts and states

All routes below use /api/v1/auth. Browser writes send the exact configured Origin and X-CSRF with value 1. Responses are private and uncached. See [architecture](architecture.md) for the login, invitation and reset diagrams.

- POST register accepts a school slug with registration enabled and student or parent only. This is an account request. No relationship to an existing learner is inferred. Wrong address? Start a new request for the correct address. No unauthenticated endpoint rewrites an identity.
- POST login checks Argon2id against a real or dummy hash. Incorrect credentials return a generic 401. A correct password for a suspended user leads to contact guidance. A correct password for an unverified user returns verification_required and redirects to /pending. No session is granted in either case. Successful login sets a host-only HTTP-only SameSite=Lax JWT cookie, Secure on HTTPS, default 60 minutes. Logout clears it. Account suspension and reset bump the version checked on every protected request. Reset clears the submitting browser cookie too. The operator activation command is separate from mailbox activation.
- POST links/preview accepts a token and kind (invite, verify or reset). The public page reads the email URL fragment, performs a read-only preview and waits for explicit confirmation. Token values are never persisted to browser storage. Successful and permanently invalid links are scrubbed from the URL. Only internal fixed paths are navigation destinations.
- POST invitations requires current grants. /invite displays the locked school, role and email returned by preview. New users set a password and acceptance verifies the address. Existing users sign in to the invited identity, either previously or inline, and POST invitations/accept with the token. The server rechecks the inviter and target. Reissue replaces outstanding links for the same school, role and recipient. Revoked, expired and used links require a fresh invitation or sign-in.
- /pending stores the submitted email and countdown deadline in tab session storage, displays a masked address and allows resending. POST verify-email consumes a verification token. POST forgot-password and resend-verification return generic replies with a conservative 60-second retry interval regardless of eligibility. The interval hides whether a message was generated. The backend enforces recipient cooldowns. Verification and recovery submissions run after the HTTP response using FastAPI background tasks. A process interruption can require manual resending. Inspect email.pending, email.failed and email.submitted in audit_log. Local submissions are private JSON files. Provider IDs only indicate submission.
- /reset-password requires matching entries and at least 12 characters. Length feedback cannot guarantee password strength. POST reset-password consumes once, revokes outstanding resets and issues a change notice before the user signs in again.
- GET me returns account details, active schools, effective grants and permissions, theme and validated school_id. PATCH preferences accepts theme and/or school_id. Selection is audited and can be changed from the header. No active school shows contact guidance. Login failures on known identities, successful logins and blocked attempts are audited without credentials.

## Precedence

The pre-login preference comes from the local theme key, falling back to system. A head script resolves it before first paint. System mode follows OS changes. On authenticated load the stored server preference wins. An unset account adopts the browser choice. Authenticated theme changes save to the server and browser. A valid previously selected school wins over a fresh picker. Otherwise a single membership opens directly and multiple memberships require explicit choice. The cookie carries no authorization grants.

## Operational limits

The in-process IP limit is shared by writes on one worker. An interrupted background submission has no durable retry queue. Public confirmation messages do not guarantee delivery. Session expiry is detected on the next protected API request. Production verification should cover HTTPS, trusted proxy configuration and a controlled sending domain. No live provider is required for the [local walkthrough](../README.md#email-walkthrough).
