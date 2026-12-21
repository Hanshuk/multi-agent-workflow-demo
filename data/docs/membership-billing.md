# Membership billing notes

Membership billing systems charge members on a recurring cycle and must handle
failed payments, retries, and refunds without double-charging anyone. Payment
webhooks from the gateway must be idempotent: processing the same webhook twice
must have exactly-once effects on the member's balance and status.

Invoices are generated at the start of each billing period. Dunning emails are
sent when a payment fails, and membership is suspended after the grace period
expires. Proration applies when a member upgrades or downgrades mid-cycle.
