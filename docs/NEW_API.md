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

## Gymozo subscription (owner; works while suspended)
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

## Trainers & PT — feature `trainers`
| GET/POST/PATCH | /pt/packages, /pt/packages/{id} | name, sessions, validity_days, price | |
| POST | /members/{id}/pt | package_id, trainer_user_id, start_date?, discount?, payment? | sell PT |
| GET | /pt/subscriptions?trainer_user_id=&member_id=&status=active | | trainers only see their own clients |
| POST | /pt/subscriptions/{id}/sessions | notes? | mark one session done (trainer phone) |
| GET | /pt/subscriptions/{id}/sessions | | |
| POST | /pt/subscriptions/{id}/payments, /cancel | | |
| GET | /reports/trainers?month= | | sessions, active clients, PT sales/collected |
| GET | /trainers | | picker list (trainers, managers, owner) |

## Classes — feature `classes`
| POST | /classes | name, starts_at, duration_minutes, capacity, trainer_user_id?, repeat_weekly_until?, weekdays? | weekly repeats |
| GET | /classes?date_from&date_to&branch_id | | with booked / waitlisted / spots_left |
| GET | /classes/{id} | | bookings list |
| PATCH | /classes/{id}?apply_to_series= | | |
| POST | /classes/{id}/cancel?apply_to_series= | | messages booked members |
| POST | /classes/{id}/bookings | member_id | desk booking; waitlist when full |
| POST | /classes/{id}/bookings/{bid}/cancel, /mark | status: attended / no_show | |
| GET | /me/classes?days=7 | | member app timetable with `my_booking` |
| POST | /me/classes/{id}/book, /me/classes/{id}/cancel | | waitlist auto-promotes |

## Workouts & diet — feature `workouts`
| GET | /workout-templates?kind=workout\|diet | | library |
| POST | /workout-templates/starter | | adds 2 workouts + 2 Indian diet plans (idempotent) |
| POST/PATCH | /workout-templates, /workout-templates/{id} | kind, name, level, goal, description, content | |
| POST | /members/{id}/plans | template_id (or kind+title+content), notes, replace_current=true | |
| GET | /members/{id}/plans?include_old= | | |
| PATCH | /member-plans/{id} | title, content, notes, is_active | tweak member's copy |
| POST/GET | /members/{id}/measurements | weight_kg, height_cm, body_fat_percent, chest/waist/hips/arms_cm | GET has `progress` (start/latest/change) and BMI |
| DELETE | /measurements/{id} | | |
| GET | /me/plans | | member app: workout, diet, measurements, progress per gym |
Content shape: workout `{"days":[{"title","items":[{"name","sets","reps","rest","notes"}]}]}`,
diet `{"meals":[{"title","time","items":["…"]}]}`.

## Shop (POS / inventory) — feature `pos`
| GET | /pos/products?branch_id=&q= | | with `stock` (per branch) and `low_stock` |
| POST/PATCH | /pos/products, /pos/products/{id} | name, category, price, cost, track_stock, low_stock_at, opening_stock | owner/manager |
| POST | /pos/products/{id}/stock | qty, reason=purchase\|adjust, unit_cost?, notes | |
| GET | /pos/products/{id}/stock-history | | |
| POST | /pos/sales | items[{product_id, qty}], member_id?, customer_name?, method, discount | desk; refuses overselling |
| GET | /pos/sales?day= | | |
| GET | /pos/sales/{id}/receipt | | printable bill |
| POST | /pos/sales/{id}/void | reason | stock goes back |
| GET | /pos/summary?date_from&date_to | | sales, cost, gross profit, top products, low stock |
Shop sales also appear in `/reports/cash-summary` and `/reports/pnl` (`shop_sales`).

## Manima admin
| GET | /platform/integrations | | which providers are configured, missing templates, webhook URL |
New feature keys (all off in every plan): `online_payments`, `member_import`, `upi_qr`,
`whatsapp_click_to_chat`, `cash_summary`, `expenses`, `reports_advanced`, `trainers`, `classes`, `workouts`, `pos`. Descriptions are seeded into
`features.description`.

## Secure QR check-in — see docs/SECURE_CHECKIN.md
| PUT | /branches/{id}/checkin-settings | latitude, longitude, checkin_radius_m, checkin_min_gap_hours, checkin_location_required, opening_hours | owner, manager |
| POST | /me/checkin | branch_code, latitude, longitude, accuracy, token? | member; refusals carry `detail.code` |
| GET | /checkins/review | date_from, date_to, branch_id, status, reason | owner, manager (branch-scoped) |
| GET | /exports/checkin-review.xlsx | same | needs `data_export` |

## Billing basics (Dec 2026, alembic g3h4bill11)

Opt-in features: `membership_tools`, `visit_plans`, `dues_tracking` (off in every plan; Manima enables per gym).

| Method | Path | What |
|---|---|---|
| GET/POST/PATCH | `/plan-addons`, `/plan-addons/{id}` | Add-ons catalogue (locker, towel...) |
| POST | `/subscriptions/{id}/change-plan` | New plan, same start date, everything paid counts as credit |
| POST | `/subscriptions/{id}/transfer` | Remaining days (and visits) go to another member, optional fee |
| POST | `/subscriptions/{id}/extend` | Free days for one member |
| POST | `/subscriptions/extend-all` | Free days for every running membership (owner/manager) |
| PUT | `/subscriptions/{id}/due-date` | When the balance is due |
| GET | `/dues?kind=overdue\|upcoming\|all` | Balances to collect |
| GET/PUT | `/settings/billing` | GST state, dues rule (off/warn/block) and grace days |

Also: plans take `admission_fee`, `visit_limit`, `tax_inclusive`; selling takes `addon_ids`, `waive_admission`, `balance_due_on`; payments take `next_due_on`; members take `gstin`/`state_code`; payments return `cgst`/`sgst`/`igst`. Receipts become GST tax invoices (CGST+SGST or IGST, SAC 999723). QR check-in refuses `no_visits_left` and, under the block rule, `dues_overdue`.

## Owner insights — feature `owner_insights` (Dec 2026, alembic h5i6ins12, off by default)
- `GET /insights/today?branch_id=` — who to contact today, most urgent first. Kinds: `renew` (ends in 0–3 days), `lapsed` (ended in the last 7 days, not back), `dues` (balance past its due date), `dropoff`, `lead` (follow-up due, needs `crm`), `birthday`. Each item has `why`, a ready `message`, `whatsapp_url`, `value`. Also `done_today`, `by_kind`, `value_at_stake`.
- `POST /insights/today/done` `{kind, ref_id}` hides an item for today; `DELETE /insights/today/done?kind=&ref_id=` undoes it.
- `GET /insights/dropoffs?branch_id=` — regulars whose last 14 days fall well below their usual weekly visits, and new members who never came. Each has `reason`, `usual_per_week`, `recent_per_week`, `whatsapp_url`.
- `GET /insights/forecast?days=30&branch_id=` (7–90, needs `reports.read`) — renewals weighted by recent visits (likely / unsure / at risk) times the gym's own renewal rate (0.7 until there is history), plus dues due and overdue, split by week.
- `GET /insights/weekly?week_start=` (needs `reports.read`) — last Monday–Sunday: collected and change, check-ins, busiest hour, new members, renewals, top plan, going quiet, overdue, anomalies (cancelled or refunded payments by one staff member). `text` is the message sent to owners every Monday from 9 AM (email, plus WhatsApp when `reminders_whatsapp` is on).

## Member app pack — feature `member_engage` (Dec 2026, alembic i7j8mem13, off by default)
- `GET /me/boost` — per gym: weekly streak (`goal`, `this_week`, `week_days`, `current`, `best`), totals, earned `milestones` and `next_milestone`, `crowd` (people checked in during the last 90 min, level quiet/moderate/busy, usual check-ins per hour for this weekday over 4 weeks, quietest hour later today), `nudges`, today's `workout` (next plan day, one step per visit since the plan started; needs `workouts`), and `renew` (plans with the member's price, `pay_online`, open request, upcoming membership).
- `PUT /me/goal` `{member_id, weekly_goal 1–7}`.
- `POST /me/renew` `{member_id, plan_id}` — Razorpay connected: returns `{mode: "pay", link}`; the webhook creates the membership (starts after the current one) and records the payment. Otherwise `{mode: "request"}`: one open renewal request per member. `DELETE /me/renew/{request_id}` cancels it.
- Staff: `GET /renewal-requests?status=open`, `POST /renewal-requests/{id}/close` `{status: done|cancelled}`. Open requests also appear on the owner's to-do (`kind: "request"`).
- QR check-in returns `celebrate` when the visit earns a milestone or completes the weekly goal.
- Saturdays from 9 AM: members one or two workouts short of keeping a 2+ week streak get `streak_nudge` (once per week).

## White-label (feature `white_label`, opt-in)

See [WHITE_LABEL.md](WHITE_LABEL.md): `/branding`, `/branding/upload`, `/branding/banners`, `/public/brand/{file}`,
`/public/domain/{host}`, `/public/domain-check`, `PUT /platform/tenants/{id}/white-label`.
