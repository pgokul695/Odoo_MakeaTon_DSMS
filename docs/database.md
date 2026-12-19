# Database contract

Revision b28105241888 creates nine PostgreSQL tables. SQLAlchemy generates UUID primary keys and PostgreSQL supplies creation timestamps. The application session uses UTC and timestamptz. School timezones are IANA names. Future amounts use integer paise.

| Table | Keys and purpose |
| --- | --- |
| users | Unique lowercase email, name, optional phone, Argon2id hash, verified and active flags, session version, updated and last_login |
| schools | Unique slug, name, timezone, registration switch defaulting off |
| memberships | Unique school/user pair and school/id key, independent active flag |
| roles | Unique school/member/role triple with six allowed values |
| instructors | One profile per school/member, optional display name |
| learners | One profile per school/member, optional display name and assigned instructor membership |
| guardian_links | Unique school/parent/learner membership triple, active flag, no self-link |
| tokens | Unique SHA-256 digest of 32 random bytes encoded as URL-safe text, purpose, email, expiry, consumed timestamp and revocation flag. Reset and verification point at users. Invitations include school, inviter membership and constrained intended role. |
| audit_log | Append-only application events with actor user, school, event, target type and UUID, request UUID, timestamp and non-sensitive JSON details |

School/member composite references prevent mismatched profiles, assignments, guardian links and invitations. API learner and parent path IDs refer to membership IDs. Profile records survive role changes. Permission checks read current roles and active links. Global user lookups serve authentication and membership joins. The authenticated user's own membership list is the school picker. A mailbox token resolves its own context by digest rather than accepting a caller-selected school.

PostgreSQL transaction advisory locks serialize issuance and consumption by recipient. Redemption also locks the token row and checks purpose, expiry, revocation and consumption. Replacing a link invalidates the prior outstanding link. A reset commits password, session version, token invalidation and audit together. Email submission follows commit to keep database locks away from network I/O. A crash can leave email.pending without a final event. Investigate before resending.

Audit is append-only in application code. Database owners retain administrative access. There is no database row-level security policy. Every new school query must enforce scope and every new relationship must have a negative isolation test.

## Phase 1

Revision 73b66f6123e3 adds preferences with a unique user_id, nullable theme constrained to light, dark or system, and nullable school_id. The composite reference to memberships(school_id, user_id) blocks a saved preference for an unrelated membership. An inactive membership can remain referenced for history, but /auth/me excludes it from both the active list and the selected value. The first authenticated preference write creates the row lazily. Future presentation settings can extend this table through migrations. Downgrading to b28105241888 drops only preferences and discards the stored choices.

## Phase 2

Revision c8f4a21e9b01 extends `preferences` and adds three tables:

| Table | Keys and purpose |
| --- | --- |
| preferences (extended) | Adds `density` (`comfortable` \| `compact`) and `reduced_motion` (`system` \| `reduce` \| `no-preference`) |
| workspace_preferences | Composite FK to `memberships(school_id, id)` with unique `(school_id, member_id)`; stores `pinned_actions`, `widget_order`, `hidden_widgets`, `sidebar_collapsed`, `default_destination`, `recent_destinations` |
| school_extensions | Unique `(school_id, extension_id)`; stores `enabled`, `config` JSON, and `config_version` |
| notifications | Indexed by `user_id` and nullable `school_id`; stores `kind`, `title`, `body`, `route`, `entity_type`, `entity_id`, and `read_at` |

## Phase 3

Revision `abf459a91c48` extends `instructors`, `learners`, and `guardian_links` and adds:
- `referral_codes` (unique `(school_id, code)`)
- `courses` (integer `base_price_paise`, `version` for immutable enrollment snapshots)
- `enquiries` & `enquiry_status_history` (normalized phone index for duplicate detection, validated status transitions)
- `follow_ups` & `trial_requests`
- `enrollments`, `enrollment_status_history`, & `enrollment_agreements` (unique `(school_id, enquiry_id)` to prevent duplicate enquiry conversion)
- `learner_documents` & `document_reviews` (private `storage_key`, review provenance)

## Phase 4

Revision `635c5953b52e` adds:
- `document_processing_jobs` (unique `(school_id, document_id)` preventing duplicate concurrent jobs)
- `document_extractions` (raw extracted text, `source_type`, `document_type`, `extracted_fields` JSON with per-field approval state)
- `transport_records` (unique `(school_id, record_type, external_key)`, `source_type`, `synthetic` flag, `normalized_data`, `response_hash`, `review_status`)
- `transport_sync_events` (idempotent sync outcome history with `changed_fields` and `previous_snapshot`)
