# Regulatory References (Phase 8)

## Central Motor Vehicles Rules (CMVR), 1989 (India)

The configurable defaults in Phase 8's `LicenceJourney` lifecycle are informed by standard Indian Learner Licence and Driving Licence rules under the Motor Vehicles Act, 1988 and CMVR, 1989:

1. **Learner Licence Validity**: Default `ll_validity_months = 6` (6 calendar months from date of issue, configurable per school/journey).
2. **Minimum LL Holding Period for Permanent DL**: Default `min_ll_holding_days = 30` (30 days from LL issue date before a learner is eligible to appear for the permanent DL test, configurable per school/journey).

## Disclaimer

- FirstGear does **not** connect to live Parivahan/SARATHI government portals, submit official applications, or issue government-recognized licences.
- Any SARATHI/VAHAN lookups in the system use the independent synthetic `services/mock-morth` service (Phase 4).
- `TrainingCertificate` records represent internal driving school training completion only.
