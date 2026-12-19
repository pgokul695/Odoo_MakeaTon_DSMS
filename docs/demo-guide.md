# FirstGear Demonstration Guide (Phase 9)

## Setup
Seed the full FirstGear scale (12 dual-control cars, 6 scooters, 10 instructors, mechanic, garage extension, courses, enquiries):
```sh
cd backend && uv run python -m app.demo_seed
```
Start the native stack:
```sh
EMAIL_PROVIDER=development python3 scripts/dev.py
```

## Demonstration Accounts (Password: `Gear-demo-2026!`)
- **Owner**: `firstgear.owner@example.com`
- **Admin**: `firstgear.admin@example.com`
- **Office**: `firstgear.office@example.com`
- **Instructors**: `firstgear.isha@example.com`, `firstgear.rahul@example.com`, `firstgear.instructor3@example.com`..`10`
- **Mechanic**: `firstgear.mechanic@example.com`
- **Students**: `firstgear.arya@example.com`, `firstgear.dev@example.com`
- **Parents**: `firstgear.maya@example.com`, `firstgear.sam@example.com`

## Six Problem-Statement Scenarios
1. **The nervous beginner**: Sign in as Office -> `/enquiries` -> create enquiry -> book trial -> convert to enrollment -> `/documents` upload & extract -> review & approve -> `/finance` generate invoice -> `/users` check invitation.
2. **The morning rush**: Sign in as Office -> `/schedule` -> inspect instructor/vehicle availability -> book lessons -> open `/route-preview` or `/reports` Optimization Benchmark to show naive vs greedy vs OR-Tools deadhead reduction.
3. **Instructor continuity**: Sign in as Instructor -> `/learning` -> review learner's competency profile & deterministic next-lesson recommendation -> complete lesson & record ordinal assessment.
4. **Licence lifecycle**: Sign in as Office -> `/licences` -> view approaching LL expiry & 30-day DL eligibility -> schedule RTO appointment with test-day vehicle reservation -> record failed test -> view recovery recommendation.
5. **Vehicle breakdown**: Sign in as Instructor -> `/fleet` -> report breakdown -> verify vehicle restriction -> `/schedule` run recovery -> sign in as Mechanic (`firstgear.mechanic@example.com`) -> `/garage` complete work order & post-repair inspection.
6. **Month-end financial review**: Sign in as Office/Owner -> `/finance` -> demonstrate Razorpay Test Mode order / partial cash payment / instructor cash handover -> `/reports` -> inspect BI metrics, capacity bottleneck, and CSV export.

> **Disclaimer**: MoRTH/VAHAN/SARATHI/eChallan lookups use the local synthetic `services/mock-morth` service, and Razorpay runs in Test Mode only.
