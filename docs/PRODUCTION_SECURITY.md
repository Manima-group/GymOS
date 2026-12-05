# Going live securely

A checklist for putting Gymozo on a server. Everything here is free except the server itself
(and, optionally, a managed database). Do it in order; each step takes minutes.

## 1. Server and firewall

- Ubuntu 24.04 VPS, 2 vCPU / 4 GB. Log in with an SSH key, then turn off password logins
  (`PasswordAuthentication no` in `/etc/ssh/sshd_config`).
- Firewall: only SSH and the web are open.
  ```bash
  ufw allow OpenSSH && ufw allow 80 && ufw allow 443 && ufw enable
  ```
  The database (5432), API (8000) and web app (3000) are bound to `127.0.0.1` in `docker-compose.yml`, so
  they are never reachable from the internet; Caddy is the only door.
- Automatic security updates: `apt install unattended-upgrades`.

## 2. Secrets (`backend/.env`)

| Setting | Value |
|---|---|
| `ENVIRONMENT` | `prod` (turns off `/docs`, `/redoc` and `/openapi.json` and dev OTP echo, requires admin two-step login) |
| `JWT_SECRET` | 64 random characters: `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `SECRETS_KEY` | another 64 random characters; never change it after gyms save Razorpay keys |
| `DB_PASSWORD` (root `.env`) | a long random password |
| `CORS_ORIGINS` / `PUBLIC_BASE_URL` | `https://app.yourdomain` |
| `PUBLIC_API_URL` | `https://api.yourdomain` |
| `TRUST_PROXY` | `true` (Caddy is in front) |
| `SENTRY_DSN` | from sentry.io (free), optional but recommended |

Never commit `.env` files. Keep a copy of the secrets in a password manager.

With `ENVIRONMENT=prod` the API **refuses to start** if `JWT_SECRET` is the default or under 32
characters, if the database password is still the default `gymos`, or if `CORS_ORIGINS` contains `*`.
Run the API with the Dockerfile's command (`uvicorn ... --workers 2`), never with `--reload`.
Errors reach users only as "Something went wrong" plus a reference number; the full stack trace is in
the API's log (`docker compose logs api`) and in Sentry under that number.

## 3. Start with HTTPS and backups

Root `.env`:
```
APP_DOMAIN=app.yourdomain.in
API_DOMAIN=api.yourdomain.in
DB_PASSWORD=...
PUBLIC_API_URL=https://api.yourdomain.in/api/v1
```
Point both DNS A records at the server, then:
```bash
docker compose --profile prod up -d --build
docker compose exec api python -m app.seed --admin-email you@manima.co.in --admin-password '...'
```
The `prod` profile adds **Caddy** (free HTTPS certificates, renewed automatically) and a **nightly backup**
container (`pg_dump`, last 14 days kept in the `backups` volume).

Copy backups off the server as well, or a dead disk takes them with it. For example with
[rclone](https://rclone.org) to Backblaze B2 or Google Drive, from cron once a day:
```bash
rclone copy /var/lib/docker/volumes/gymos_backups/_data remote:gymos-backups --max-age 48h
```
**Test a restore once a month** into a scratch database:
```bash
gunzip -c gymos-YYYYMMDD-HHMM.sql.gz | docker compose exec -T db psql -U gymos -d restore_test
```
A managed Postgres (DigitalOcean, AWS RDS, Neon, Supabase) replaces both steps with point-in-time recovery
for roughly ₹1,500–3,000 a month.

## 4. First login as Manima admin

In production the admin console stays locked until the admin account turns on **two-step login**
(Admin → My security): scan the QR with Google Authenticator / Microsoft Authenticator / Authy, type the
code, and **save the 8 backup codes** somewhere safe. Gym owners can turn it on too (Settings → Account).

## 5. Monitoring

- **Uptime:** add `https://api.yourdomain.in/health/ready` to UptimeRobot or Better Stack (free). It
  answers 503 when the database is unreachable.
- **Errors:** with `SENTRY_DSN` set, every server error reaches Sentry with its reference number (the
  same number the user sees). No personal data is sent.
- **Row-level security:** Admin → Integrations shows whether the database lock is on. It is installed
  by `alembic upgrade head`; if your database host refuses to create the role, ask for `CREATEROLE` and
  run `python -m app.core.rls_install`.

## 6. Every change

GitHub Actions (`.github/workflows/ci.yml`) runs all backend tests, including the tenant isolation
tests, plus a frontend type check, lint and build on every pull request. A `security` job scans the
whole git history for committed secrets (gitleaks) and fails on known-vulnerable Python packages or
high/critical npm advisories. Dependabot (`.github/dependabot.yml`) opens weekly update PRs. Don't
merge a red PR.

## If something goes wrong

- **A staff phone is lost or someone leaves:** Staff → Sign out (ends every session at once), then Disable.
- **Your own account:** Settings → Account → Sign out everywhere, then change the password.
- **Suspected breach:** rotate `JWT_SECRET` (logs everyone out), change the database password, check
  Admin → Activity log, and restore from the last good backup if data was changed.
