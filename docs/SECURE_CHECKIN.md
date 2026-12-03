# Secure QR check-in

The printed poster at each branch opens `/c/<branch code>`. A photo of the poster is useless at home: the
member's phone must be near the branch, inside opening hours, and only one check-in counts per gap.
No new hardware and no staff needed. Every decision is made on the server (`backend/app/core/checkin.py`).

## Branch settings (owner, or a manager of that branch)
`PUT /branches/{id}/checkin-settings` — the **Check-in location** button on *Branches & QR*.

| Field | Rule | Default |
|---|---|---|
| `latitude`, `longitude` | -90..90 / -180..180, both or neither | none (location check off, warning banner in /app) |
| `checkin_radius_m` | 50..1000 | 150 |
| `checkin_min_gap_hours` | 1..24 | 4 |
| `checkin_location_required` | bool | true |
| `opening_hours` | `{"slots": [["05:00","11:00"],["16:00","22:00"]], "closed_days": [6]}` (0 = Monday; a slot ending before it starts runs past midnight), or `null` = no hours check | null |

Bad values answer **422**. `geofence_meters` was renamed to `checkin_radius_m` (migration `f2a3chk10`).

## Member check-in
`POST /me/checkin` (member token, no X-Org-Id) — body `branch_code`, `latitude`, `longitude`, `accuracy` (metres), optional `token` (rotating reception QR).
Rate limited: 10 attempts / 10 min per member, 60 / 10 min per IP (429).

Checked in this order; refusals answer `{"detail": {"code": <reason>, "status": "refused", "message": "…"}}`:

1. Unknown / inactive branch code → 404
2. `not_a_member` (403) — the login has no member record in **that** gym
3. `wrong_branch` (403), `membership_inactive` (402)
4. `outside_hours` (403) — opening hours ± 30 min (IST)
5. `qr_expired` (400) — only for gyms with the rotating QR feature
6. Already checked in within the gap → **200** `duplicate: true`, "You already checked in at 6:42 AM", no new row. The member row is locked (`SELECT … FOR UPDATE`) so two fast taps create one check-in.
7. Location (branch has coordinates and location is required): `location_denied` (no coordinates sent), `location_inaccurate` (accuracy > 500 m), `too_far` (distance > radius + min(accuracy, 100 m); message "You seem to be 4.2 km away").
8. Accepted → `attendance` row, `method = 'qr_location'`, plus flags.

Flags on accepted check-ins (not blocking): `near_edge` (> 80% of radius), `low_accuracy` (100–500 m),
`no_branch_location`, `many_refusals` (3+ refused attempts in the previous 24 h).

Every attempt is stored in `checkin_attempts` (org_id, branch_id, member_id, user_id, source, status, reason,
distance_m, accuracy_m, flags, ip, user_agent, created_at). **The phone's latitude/longitude are never stored**,
only the distance and accuracy (DPDP data minimisation). Desk check-ins (`POST /attendance/checkin`) are
recorded too, with `source = 'manual'` and the staff user (`attendance.recorded_by`). The table has the same
row-level security policy as every other gym table.

## Check-in review (owner, manager)
- `GET /checkins/review?date_from&date_to&branch_id&status=all|refused|suspicious&reason=` — default last 7 days (IST), max 92 days. Returns `summary` (accepted, refused, suspicious, repeat scans, refused by reason, top members) and `items`. Branch managers see only their branch. Phones are masked to the last 4 digits for everyone except the owner.
- `GET /exports/checkin-review.xlsx` — same filters; needs the `data_export` feature; formula-safe cells.
- Screen: `/app/checkin-review`.

## Weekly digest
The hourly job (`python -m app.jobs.daily`) sends each owner an email on Mondays from 9:00 AM IST:
"Last week: 412 check-ins, 9 refused (6 too far, 3 location denied), 2 members to review" with a link to the
review screen. Gyms with no refused and no suspicious check-ins get nothing. Dedupe key
`checkin_digest:<org>:<week start>:<owner>` makes repeated runs safe.

## Testing by hand (Chrome DevTools)
1. Branches & QR → **Check-in location** → set the point (or type `17.4948, 78.3996`), save.
2. Open `/c/<code>` in Chrome, open DevTools → ⋮ → More tools → **Sensors** → Location → *Other…* and enter a latitude/longitude. Use the branch point for success, or add ~0.04 to the latitude (≈4.4 km) for "too far". Choose *Location unavailable* to simulate a refused permission.
3. Device toolbar (Ctrl+Shift+M) gives a phone-sized screen. Dev mode shows the OTP under the input.
4. Accuracy can't be set in the Sensors panel (it reports small values); test `location_inaccurate` with `curl`/Swagger by sending `"accuracy": 800`.
