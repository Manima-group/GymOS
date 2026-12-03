# New API endpoints (backend features & integrations)

All gym endpoints need `Authorization: Bearer …` and `X-Org-Id`. A feature that's off returns
**402** `{"code": "feature_not_in_plan", "feature": "<key>"}` — hide or show "Ask Manima to enable" for it.
Use `GET /context` → `features` to decide what to show. Rate limits return **429**
`{"code": "rate_limited", "retry_after": <seconds>, "message": "…"}` with a `Retry-After` header.

## Accounts (everyone)
| Method | Path | Body | Notes |
|---|---|---|---|
| POST | /auth/password/change | current_password, new_password | returns fresh tokens; other devices are signed out |
| POST | /auth/password/forgot | login (email or phone) | always `{sent: true}`; code goes to email, else SMS |
| POST | /auth/password/reset | login, code, new_password | returns tokens (log the user straight in) |

## Payments corrections (owner, manager, accountant)
| POST | /payments/{id}/void | reason | mistake entry; due goes back up; receipt shows VOID |
| POST | /payments/{id}/refund | amount, reason | partial or full; status `refunded` when full |
Payments now include `status` (paid/refunded/void), `refunded_amount`, `net_amount`. `GET /payments?status=`.

## Integrations & online payments — feature `online_payments` (off by default)
| GET | /integrations | | Razorpay connected?, webhook URL, SMS/WhatsApp/email readiness, credits |
| PUT | /integrations/razorpay | key_id, key_secret, webhook_secret | owner only |
| DELETE | /integrations/razorpay | | |
| POST | /subscriptions/{id}/payment-link | amount? , send=true | sends link to member by WhatsApp/SMS/email |
| GET | /payment-links?status=&member_id= | | |
| POST | /payment-links/{id}/cancel | | |
| POST | /me/subscriptions/{id}/pay | | member app "Pay now" → `short_url` |

## Gym-OS subscription (owner; works while suspended)
| GET | /billing/saas | | plan, status, amount per period, `pay_online_available`, invoices |
| POST | /billing/saas/pay-link | periods | returns `short_url` to open |

## Desk tools (each off by default)
| feature | Method | Path | Notes |
|---|---|---|---|
| member_import | GET | /members/import/template.xlsx | |
| member_import | POST | /members/import?dry_run=true\|false | multipart `file` (.xlsx/.csv); per-row `ok/skipped/error` |
| upi_qr | GET/PUT | /settings/upi | vpa, payee_name |
| upi_qr | GET | /upi-qr.png?subscription_id=&amount= | PNG; receipts embed it for the balance |
| whatsapp_click_to_chat | GET | /reminders/whatsapp?kind=expiring\|expired\|dues\|birthday\|inactive&days= | items with `whatsapp_url` |
| whatsapp_click_to_chat | GET | /members/{id}/whatsapp?message= | one-tap chat |
| cash_summary | GET | /reports/cash-summary?day=&branch_id= | per staff & method; front desk sees own |

## Finance & reports
| expenses | GET | /expenses?month=YYYY-MM&category=&branch_id= | |
| expenses | POST/PATCH/DELETE | /expenses, /expenses/{id} | category, amount, spent_on, method, vendor, notes |
| expenses | GET | /expenses/categories | |
| expenses | GET | /reports/pnl?month=&months=6 | revenue, expenses, profit, by category, trend |
| reports_advanced | GET | /reports/revenue?date_from&date_to&group=day\|week\|month | |
| reports_advanced | GET | /reports/renewals?months=6&grace_days=15 | |
| reports_advanced | GET | /reports/plans?date_from&date_to | |
| reports_advanced | GET | /reports/attendance?date_from&date_to | |
| data_export | GET | /exports/members.xlsx, /exports/payments.xlsx?date_from&date_to | |

## Manima admin
| GET | /platform/integrations | | which providers are configured, missing templates, webhook URL |
New feature keys (all off in every plan): `online_payments`, `member_import`, `upi_qr`,
`whatsapp_click_to_chat`, `cash_summary`, `expenses`, `reports_advanced`. Descriptions are seeded into
`features.description`.
