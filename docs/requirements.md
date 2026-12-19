# Product requirements

FirstGear should take a learner from first contact through enrollment, training, licensing and financial settlement within one driving school. Identity can span schools. All operational records belong to one school. Store timestamps in UTC, show school-local times (initially Asia/Kolkata), and store money as integer paise. Keep collection of government identifiers out of basic account creation.

## Implemented foundation

[Architecture](architecture.md) describes authentication, scoped access, email and current role checks. Phase 0 includes verified email/password sign-in, invitations, resets, school registration policy, global suspension, membership and role management, explicit revocable guardian links, profile records, a responsive shell and audited security events. Phase 1 adds [theme preferences, verified link previews and active school selection](authentication.md). The [schema](database.md) supports multiple roles and multiple linked learners. A separate synthetic vehicle fixture exercises the integration boundary. All other business requirements below are planned.

## Access and work queues

- Owners and administrators oversee operations and school-specific profiles within their grant limits. Office staff handle enquiries, enrollment, permitted operational data and authorized payment recording.
- Instructors initiate enquiries, student invitations and referrals. Only assigned learners are available for assessments and progress. Cash collection requires explicit permission.
- Students manage permitted personal details, lessons, progress, documents and payments. Support requests to invite parents and sponsors.
- Parents may act for multiple explicitly linked learners on permitted bookings, payments, progress and finances. Revocation must take effect on the next operation. Documents require separate authorisation.
- Navigation should reflect current roles. Overview, learners, enquiries, referrals, instructors, schedule, courses, licence management, fleet, finance, documents, reports and settings appear when available. Evaluate installation as a PWA without prematurely caching private data.

## CRM, referrals and enrollment

Capture calls, walk-ins and submissions from staff, instructors, students and parents. Attribute referral codes and links, track conversion and optionally apply configurable incentives. Book trials. Convert an enquiry into a learner without retyping shared data. Support digital forms, document collection and invitations for students and parents.

## Courses

| Initial offering | Fee | Included training |
| --- | --- | --- |
| Two-Wheeler | ₹3,500 | Ten 30-minute riding lessons and road signs training |
| Car Learner | ₹7,500 | Twenty 45-minute driving lessons, theory classes, home pick-up and four simulator sessions |
| Car + Licence | ₹10,500 | Car Learner plus licence assistance, RTO booking assistance and test vehicle allocation |
| Refresher | ₹700 per lesson | One hour per lesson |

Make definitions, prices, session requirements and cancellation rules configurable.

## Scheduling

Allocate learner, instructor and vehicle together. Enforce non-overlap in PostgreSQL under concurrent writes. Respect shifts, leave, availability, maintenance, breakdowns, duration, instructor preferences, home pick-up locations and travel buffers. Allow self-service booking and rescheduling and authorized parent assistance. Deduct credits automatically, apply configurable late cancellation penalties and sell extra lessons. Find affected sessions and repair the schedule after breakdowns or instructor absence. Start with deterministic selection and evaluate optimization against observed needs.

## Learning and licensing

Record structured assessments, competency progress, instructor feedback and training history that survives reassignment. Provide road signs and traffic rules practice, readiness assessment and student and parent dashboards. Track learner and driving licences, application stages, configurable eligibility and validity rules, RTO appointments, deadlines, expiries, test outcomes and extra training following failure. Generate regulatory forms, review documents and recommend further courses after successful completion.

## Fleet

Maintain registration and compliance data, insurance, PUC, fitness certificates, service and maintenance dates, fuel expenses and operating costs. Report breakdowns, identify affected lessons and reassign vehicles. Match traffic challans to historical assignments and flag potential responsibility for staff investigation.

## Finance

Support GST-ready course invoices separating government fees from school services, multiple payment methods per invoice, partial settlement, refunds, receipts and outstanding balances. Derive settlement from recorded transactions. Maintain append-only history with reversals and adjustments. Record cash and external transfers, track instructor collections and reconcile office handovers. Compute instructor compensation from completed teaching hours.

Later configure RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET and RAZORPAY_WEBHOOK_SECRET on the backend for Razorpay Test Mode. Support eligible UPI and card flows. Require server-side payment verification, webhook signatures and idempotent processing before crediting payments. No credentials are needed now.

## Document ingestion

Accept digital PDFs, scans, screenshots and images. Handle registration certificates, learner and driving licences, insurance, PUC, eChallan receipts, RTO application receipts and appointment slips, and required identity and address proofs. Use local PyMuPDF extraction first. Render pages with missing or unusable text and compare Tesseract with PaddleOCR Mobile on representative samples. Apply deterministic extraction and structured validation. Present proposed fields for human review before saving. Retain source and extraction provenance and keep independently verified government data distinguishable. No third-party AI uploads by default.

## Transport data and simulation

Use the [MoRTH National Transport Repository Data Sharing Policy, section 2 and Annexure VIII](https://www.morth.gov.in/sites/default/files/circulars_document/Data-Sharing-policy-20082025-merged.pdf#page=10) as the reference for shareable parameters. Registration and vehicle details are VAHAN categories. For each future field check the annexure, permitted purpose and required approvals. No entitlement to live data is implied. The mock identifiers, paths and payloads are local inventions. Use synthetic records exclusively. Never scrape or reverse-engineer restricted mParivahan endpoints.

| Contract | Status and intent |
| --- | --- |
| GET /health | Implemented service health |
| GET /vahan/vehicles/{registration_number} | Implemented synthetic ZZ00XX0001 with vehicle class. Missing keys return 404. |
| POST /sarathi/dl/lookup | Planned synthetic driving licence lookup |
| POST /sarathi/ll/lookup | Planned simulated learner licence lookup |
| GET /sarathi/applications/{application_id} | Planned application workflow simulation |
| GET /sarathi/appointments/{appointment_id} | Planned appointment workflow simulation |
| GET /echallan/vehicles/{registration_number} | Planned synthetic traffic violation list |
| GET /echallan/{challan_id} | Planned synthetic challan detail |

Licence application, learner licence and appointment state transitions are proposed simulator behaviour. The mock does not represent an official government API.

## Notifications and analytics

Extend the email adapter with enrollment and booking confirmations, lesson reminders, cancellation, rescheduling and breakdown changes, balance reminders, receipts, licence expiries, vehicle compliance and RTO reminders. Keep notification policies independent of channel providers.

Calculate daily, weekly and monthly results from authoritative operational records. Include enquiry and referral conversion, course revenue, outstanding balances, instructor utilization and compensation, vehicle utilization, costs and breakdown frequency, first-attempt pass rate and cancellation rate. Do not manually populate performance figures.
