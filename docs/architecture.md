# Architecture

## Running system

```mermaid
flowchart LR
  B[Browser] --> N[Next.js 3000]
  B -->|Credentialed JSON| A[FastAPI 8000]
  A --> D[(PostgreSQL 5432)]
  A --> E[Email adapter]
  E --> O[Private local outbox]
  E --> R[Resend when configured]
  E --> T[Test capture]
  P[Backend connectivity probe] --> M[Mock MoRTH 8001]
  M --> F[Synthetic fixtures]
```

The browser calls the API directly across ports. Use same-site hosts and identical schemes. The public API URL is baked into the frontend build. Only the configured frontend origin can send credentialed cross-origin requests. Mutations require that exact Origin and X-CSRF equal to 1, forcing browser preflight. A host-only SameSite=Lax HTTP-only cookie becomes Secure over HTTPS. Cookies span ports on localhost. Only run trusted local services. Avoid logging headers. Configure trusted proxies before deployment.

Pages redirect on missing sessions and backend 401 responses. Every protected operation checks current server state. The single-process write limit is 40 requests per client IP per minute. Restarting resets it. Multi-worker deployments will need shared enforcement. Marketing metrics, offline sync and service worker caching are absent.

## Relationships

```mermaid
erDiagram
  USER ||--o{ MEMBERSHIP : joins
  SCHOOL ||--o{ MEMBERSHIP : scopes
  MEMBERSHIP ||--o{ ROLE : holds
  MEMBERSHIP ||--o| LEARNER : studies
  MEMBERSHIP ||--o| INSTRUCTOR : teaches
  INSTRUCTOR o|--o{ LEARNER : assigned
  MEMBERSHIP ||--o{ GUARDIAN_LINK : sponsors
  LEARNER ||--o{ GUARDIAN_LINK : authorizes
  MEMBERSHIP ||--o{ INVITATION : issues
```

Owners may grant admin, office, instructor, student and parent roles. Admins grant the same operational roles except admin. Neither can modify self, a peer owner or a higher authority. Office staff invite students and parents. Instructors invite students. Learner reads allow managers, office, assigned instructors, self and active linked parents. A learner or manager can authorize and revoke a parent link. School administrators manage memberships through the UI. The API also supports profile display names and guardian links. Global suspension is operator-only.

## Authentication

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as API
  participant D as PostgreSQL
  B->>A: Register with school code and permitted role
  A->>D: Check policy and save pending identity and digest
  A-->>B: Verification email via provider
  B->>A: Confirm with POST
  A->>D: Consume and verify
  B->>A: Sign in
  A->>D: Check password, verification and status
  A-->>B: Expiring cookie
  B->>A: Protected operation
  A->>D: Check version, membership, roles and links
  A-->>B: Scoped result or denial
```

## Invitation

```mermaid
sequenceDiagram
  participant S as School
  participant A as API
  participant M as Mailbox
  participant B as Recipient
  S->>A: Request permitted role
  A->>A: Check authority and commit hashed token
  A->>M: Submit invitation
  M-->>B: Frontend URL with fragment
  B->>A: Explicit acceptance POST
  A->>A: Lock token and recheck inviter
  alt New address
    A->>A: Create verified identity with recipient password
  else Existing address
    A->>A: Require matching signed-in identity
  end
  A->>A: Join, consume and audit atomically
  A-->>B: Welcome message
```

## Password recovery

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as API
  participant D as PostgreSQL
  B->>A: Forgot password
  opt Active verified user outside cooldown
    A->>D: Store digest
    A-->>B: Send reset email
  end
  A-->>B: Generic response
  B->>A: POST fragment token and new password
  A->>D: Lock, consume, rehash, revoke and increment version
  A-->>B: Password changed confirmation
```

All private links open frontend pages. Fragments stay out of HTTP requests until submitted in JSON. GET never consumes a token. The default windows are 48 hours for invitations, 24 hours for verification and 30 minutes for resets.

## Future integration boundaries

```mermaid
flowchart LR
  Domains[Business modules] --> Ports[Backend adapters]
  Ports --> Simulator[Synthetic MoRTH]
  Ports -. approval required .-> NTR[Permitted government datasets]
  Ports -. planned .-> OCR[Local PDF and OCR]
  Ports -. planned .-> Pay[Razorpay Test Mode]
  Pay -. signed events .-> Ledger[Idempotent payment handler]
  Domains --> Notifications[Notification policies]
  Notifications --> Resend
  Notifications -. future .-> Channels[Other channels]
```

## Phase 1 routing and appearance

The [authentication guide](authentication.md) records the visual tokens, link handling and browser state policy. The protected dashboard renders its chooser inline, with the same session request used for authorization-aware navigation.

```mermaid
flowchart TD
  SignIn -->|Correct password, pending| Verify[Verification pending]
  SignIn -->|Valid session| Me[GET /auth/me]
  Me --> Theme[Apply saved theme or initialize from browser]
  Theme --> Count{Active schools}
  Count -->|None| Empty[Contact school or sign out]
  Count -->|One| Dashboard
  Count -->|Several| Prior{Valid saved membership}
  Prior -->|Yes| Dashboard
  Prior -->|No| Select[Choose school]
  Select --> Check[PATCH /auth/preferences]
  Check -->|Active membership| Dashboard
  Check -->|Denied| Select
```

The server returns per-school permissions, capabilities, and invitation grants. Phase 2 adds [frontend-architecture](frontend-architecture.md), [design-system](design-system.md), [extension-architecture](extension-architecture.md), [implementation-status](implementation-status.md), and [testing](testing.md). Each domain operation still validates its own membership, authority, capabilities, and relationships.
