# Finance Architecture

- **Integer Paise**: All monetary amounts, tax rates (basis points `bps`), and ledger entries use integer paise (`INR`), never floating-point rupees.
- **Immutable Snapshot Billing**: Enrollment invoices (`POST /invoices/from-enrollment/{id}`) read `Enrollment.agreed_price_paise` and `course_snapshot` idempotently, separating `school_training_fee`, `licence_assistance_fee`, `government_fee`, `discount`, and configurable GST (`gst_enabled`).
- **Concurrency-Safe Numbering**: `_next_invoice_number` and `_next_receipt_number` lock `SchoolBillingConfig` with `SELECT ... FOR UPDATE`.
- **Balanced Double-Entry Journal**: `FinancialJournalEntry` + `FinancialJournalLine` enforce `sum(debit_paise) == sum(credit_paise)` on every posted invoice, payment, and refund.
