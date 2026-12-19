# Cash Collection & Office Reconciliation

- **Collector Identity**: `POST /payments/manual` derives `collector_member_id` strictly from the authenticated session (`m.id`). Instructors may collect cash only from assigned learners.
- **Custody Separation**: Learner invoice balance updates on confirmed collection, while physical custody is tracked separately via `CashHandover` (`SUBMITTED` -> `RECONCILED` or `DISCREPANCY`) and `CashHandoverItem` (unique per `payment_id`).
- **Discrepancy Handling**: Office/admin staff confirm `actual_paise`; mismatches record `difference_paise` and surface in Action Centre without automatically deducting from instructor compensation.
