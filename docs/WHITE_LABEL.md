# White-label: the gym's own app

Feature key `white_label`. **Off for every gym by default** (it's in `OPT_IN`, and no plan includes it). Manima switches
it on per gym in the admin console: Gyms → the gym → **White-label** tab (or Features). Charging for it, or adding it to a
plan later, is Manima's decision; nothing in the app sets a price.

## What changes for a white-label gym

| Where | Normal gym | White-label gym |
|---|---|---|
| Staff login `/g/CODE` (and `/login` once the code is known) | Gym-OS layout with the gym name | Full screen: gym cover photo, big logo, name, tagline, welcome line, gym colours. No Gym-OS, no "start free trial" |
| Member app `/m/CODE` (and `/me`) | Gym-OS logo | Gym logo and name, greeting, rotating banners, photos, opening hours, contact buttons (WhatsApp, call, directions, Instagram, website) |
| Staff menu | Gym-OS logo, "Powered by Manima" | Gym logo and app name; tab title and icon are the gym's |
| Colours | Theme (or the custom-themes add-on) | The owner's brand colours win over themes |
| Phone home screen | Gym-OS | Gym's icon (made from the logo) and name; `/m/CODE` for members, `/g/CODE` for staff |
| Receipts, tax invoices, shop bills | "Powered by Gym-OS" | Gym logo on top, no Gym-OS line |
| QR poster | "Powered by Gym-OS • Manima AI Tech Solutions" | Gym logo, no footer |
| QR check-in page, website enquiry form | "Powered by Gym-OS" | Nothing from us |
| Emails to members | From "Gym-OS" | From the gym's name, replies go to the gym's email |
| OTP / password-reset email text and logs | "Your Gym-OS login OTP" | "Your <gym name> login OTP" (member of that gym, or staff of only that gym) |

The owner (and managers, read-only) edit everything in **Your gym → Your gym's app**: logo, cover photo, app name, short
name under the icon, tagline, welcome line, two colours, up to 8 photos, opening hours, contact, and up to 12 banners
(offer / event / news, optional picture and https link, start and end dates, order, pause).

## Images

Uploaded images are checked and re-encoded with Pillow (PNG for the logo, JPEG for the rest; at most 5 MB and 40
megapixels; SVG and other formats are refused), so what we serve is never the original file. They are stored in Postgres
(`brand_assets`, with row-level security) and served publicly at `/api/v1/public/brand/{id}-{hash}.{png|jpg}` with a
one-year cache: a changed image gets a new link. Two square app icons (192 and 512 px) are made from the logo.

## SMS and WhatsApp wording (important)

SMS (DLT) and WhatsApp templates are approved with fixed wording, so the gym's name can't be inserted into them, and
Gym-OS never sends a `brand` variable to MSG91 or Meta. To keep these messages free of our name, register the login and
reset templates with neutral wording, e.g. *"123456 is your login code. It is valid for 5 minutes."* WhatsApp
authentication templates already use Meta's fixed wording. The SMS sender ID and WhatsApp number stay Manima's unless a
gym registers its own (not built).

Gym messages (renewal, dues, birthday, receipts, class cancelled…) already use the gym's name.

## Own web address (custom domain)

Optional, for example `app.powerfitgym.in`.

1. Manima: gym → White-label tab → **Own web address** → save `app.powerfitgym.in`. Each address can belong to one gym.
2. The gym: in its domain's DNS, add a **CNAME** record `app` → our app address (`APP_DOMAIN`, e.g. `gymos.manima.co.in`).
3. That's it, if the server runs our production setup:
   - **Caddy** (`deploy/Caddyfile`) fetches an HTTPS certificate on the first visit (`on_demand_tls`), but only after
     asking the API (`/api/v1/public/domain-check?domain=`), which says yes only for a registered address of a gym with
     white-label on. Nobody can make us fetch certificates for random names.
   - **Web app** (`frontend/src/middleware.ts`): on an address that isn't in `APP_HOSTS`, `/` shows that gym's member
     app and `/login` its staff login. `docker-compose.yml` sets `APP_HOSTS` from `APP_DOMAIN`.
   - **API CORS** (`backend/app/core/cors.py`): `https://` origins of registered gym addresses are allowed, cached for a
     minute; switching white-label off or removing the address stops it.

Login tokens are kept per address, so people log in once on the gym's address. If the server is not behind our Caddy
(for example a managed host), the gym's address must be added there by hand and given a certificate.

## API

Owner (`X-Org-Id`, feature `white_label`; changes need the owner):

- `GET /branding` – everything for the settings screen (also says whether the feature is on)
- `PUT /branding` – app name, short name, tagline, welcome, `accent`, `menu`, `hours[]`, `contact{}`
- `POST /branding/upload?kind=logo|cover|photo|banner` (multipart `file`)
- `DELETE /branding/logo`, `DELETE /branding/cover`, `DELETE /branding/photo?asset_id=`
- `GET/POST /branding/banners`, `PUT/DELETE /branding/banners/{id}`

Public: `GET /public/gym/{code}` (now with white-label fields), `GET /public/brand/{file}`, `GET /public/domain/{host}`,
`GET /public/domain-check?domain=`. Member app: `GET /me/gyms` → `brand` (null for normal gyms). Staff: `GET /context`
→ `white_label`, `brand`.

Admin: `GET /platform/tenants/{id}` → `white_label`; `PUT /platform/tenants/{id}/white-label` `{custom_domain}`.

## Upgrade note

Migration `m5n6wl17` (after `l3m4grow16`) creates `brand_assets` and `gym_banners` (with RLS), adds
`organizations.custom_domain`, and makes `white_label` opt-in: it is removed from the Premium plan's defaults. Gyms that
had already set a logo link under the old Premium white-label keep it through a per-gym switch.
