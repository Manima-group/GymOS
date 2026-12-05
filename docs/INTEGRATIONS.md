# Integrations

Everything here is **off until configured**. Without credentials, Gymozo keeps working: messages are
logged in dev and marked `skipped` in production (never charged), and online payment buttons stay hidden.
Check what's ready in **Admin → Integrations** (`GET /api/v1/platform/integrations`).

## SMS — MSG91 (India, DLT)
1. Register your sender ID and templates on DLT, then create one **Flow** per template in MSG91.
2. Flow variables can be named like the Gymozo placeholders (`##name##`, `##gym##`) or positional
   (`##VAR1##`, `##VAR2##` in the order placeholders appear in `notify.TEMPLATES`). Both are sent.
3. `.env`:
   ```
   SMS_PROVIDER=msg91
   MSG91_AUTH_KEY=...
   MSG91_TEMPLATES={"otp":"<flow id>","password_reset":"<flow id>","renewal_due":"<flow id>", ...}
   ```
Login OTPs and password-reset codes need `otp` and `password_reset` mapped.

## WhatsApp — Meta Cloud API
1. Create approved templates in WhatsApp Manager. Body variables `{{1}}, {{2}}…` follow the order of
   placeholders in the Gymozo template text (e.g. `renewal_due`: name, plan, gym, end_date).
2. `otp`/`password_reset` should be **Authentication** templates (copy-code button). Meta fixes their wording
   (`{{1}} is your verification code.`), so Gymozo sends only the code, in the body and on the button. Set
   `WHATSAPP_OTP_COPY_BUTTON=false` if you use plain utility templates.
   Create every template in the language **English** (`en`), or set `WHATSAPP_LANGUAGE` to the code you used.
   The API version defaults to `v24.0` (`WHATSAPP_API_VERSION`); Meta switches off v21.0 on 21 Jan 2027.
3. `.env`:
   ```
   WHATSAPP_PROVIDER=meta
   WHATSAPP_TOKEN=<permanent system-user token>
   WHATSAPP_PHONE_NUMBER_ID=...
   WHATSAPP_TEMPLATES={"renewal_due":"gym_renewal_due","otp":"gym_login_code", ...}
   ```
If SMS isn't ready but WhatsApp has an `otp` template, login OTPs go over WhatsApp.

### Growth messages (Phase 5)
Bulk messages and automatic messages a gym has re-worded are sent through one general template,
`gym_message`, whose body is a single variable `{{1}}` (the gym's own text). Register it on WhatsApp
(Utility/Marketing) and on DLT/MSG91, and map it in `WHATSAPP_TEMPLATES` / the MSG91 flows. Until it is
mapped, re-worded automatic messages fall back to the standard wording, and bulk WhatsApp/SMS sends
return 400 (the "From the desk phone" option still works). Also map `win_back`, `welcome` and
`referral_reward` like the other templates.

Gyms still need the `reminders_sms` / `reminders_whatsapp` feature and message credits.

## Razorpay — gyms paying Gymozo (Manima's account)
```
RAZORPAY_KEY_ID=rzp_live_...
RAZORPAY_KEY_SECRET=...
RAZORPAY_WEBHOOK_SECRET=...
PUBLIC_API_URL=https://api.gymos.manima.co.in
```
Webhook URL: `{PUBLIC_API_URL}/api/v1/webhooks/razorpay/platform`, events `payment_link.paid`,
`payment_link.cancelled`, `payment_link.expired`. Owners see **Pay online** on their billing page
(`GET /billing/saas`, `POST /billing/saas/pay-link`), even while suspended; payment reactivates the gym.

## Razorpay — members paying their gym (gym's own account)
1. Server: set `SECRETS_KEY` (long random string, never change it) so gym keys are stored encrypted.
2. Manima enables the `online_payments` feature for the gym (off by default).
3. Gym owner: Settings → Integrations → connect Razorpay (key id, key secret, webhook secret), and adds
   the webhook URL shown there (`/api/v1/webhooks/razorpay/gym/{org_id}`) in their Razorpay dashboard.
4. Desk: **Send payment link** on a membership with dues (`POST /subscriptions/{id}/payment-link`);
   member app: **Pay now** (`POST /me/subscriptions/{id}/pay`). Paid links are recorded automatically
   with an invoice number and receipt.
