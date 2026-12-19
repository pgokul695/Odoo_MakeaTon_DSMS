# Razorpay Integration (Test Mode)

- **Gateway Boundary (`backend/app/integrations/payments.py`)**: Uses Razorpay REST API v1 (`/v1/orders`, `/v1/payments/{id}`, `/v1/payments/{id}/refund`) with `RAZORPAY_MODE=test` default. Never exposes `RAZORPAY_KEY_SECRET` or `RAZORPAY_WEBHOOK_SECRET` to frontend clients.
- **Checkout Verification (`POST /payments/razorpay/verify`)**: Verifies HMAC-SHA256 `razorpay_order_id|razorpay_payment_id` signature, independently fetches gateway payment status (`captured`), validates amount and order ID, and allocates atomically.
- **Webhook Processing (`POST /webhooks/razorpay`)**: Verifies raw-body `X-Razorpay-Signature`, deduplicates by `event_id` in `payment_webhook_events` and `gateway_payment_id` on `payments`, and routes excess concurrent captures to `unapplied_paise`.
- **Test Mode Settlement Note**: Razorpay Test Mode does not generate real bank settlements; `GatewaySettlement` and `GatewaySettlementItem` support settlement import/reconciliation without fabricating bank deposit confirmations.
