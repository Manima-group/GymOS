"""Single source of truth for feature keys and default plans. Seeded into DB; editable by Super Admin."""

FEATURES: dict[str, tuple[str, str]] = {
    # key: (name, category)
    "members": ("Member management", "core"),
    "memberships": ("Membership plans & renewals", "core"),
    "attendance_qr": ("QR check-in", "core"),
    "payments": ("Payment recording", "core"),
    "invoices": ("GST invoices & receipts", "core"),
    "reminders_email": ("Email reminders", "engagement"),
    "reminders_sms": ("SMS reminders", "engagement"),
    "reminders_whatsapp": ("WhatsApp reminders", "engagement"),
    "membership_freeze": ("Membership freeze/pause", "core"),
    "member_app": ("Member app (PWA)", "engagement"),
    "online_payments": ("Online payments (Razorpay)", "payments"),
    "crm": ("Leads & enquiry CRM", "growth"),
    "trainers": ("Trainers & PT packages", "growth"),
    "classes": ("Class scheduling & booking", "growth"),
    "staff_attendance": ("Staff attendance", "growth"),
    "multi_branch_dashboard": ("Consolidated multi-branch dashboard", "growth"),
    "reports_advanced": ("Advanced reports (revenue, renewals, plans, attendance)", "growth"),
    "data_export": ("CSV/Excel export", "growth"),
    "workouts": ("Workout & diet plans, body progress", "premium"),
    "expenses": ("Expenses & profit/loss", "premium"),
    "pos": ("Shop: POS billing & inventory", "premium"),
    "qr_rotating": ("Rotating anti-cheat QR", "premium"),
    "geofence": ("Geofenced check-in", "premium"),
    "white_label": ("White-label: the gym's own app (logo, banners, branded logins, no Gym-OS branding)", "premium"),
    "ai": ("AI features (coming soon)", "ai"),
    "member_import": ("Excel/CSV member import", "core"),
    "upi_qr": ("UPI QR for dues (receipts & desk)", "payments"),
    "whatsapp_click_to_chat": ("WhatsApp click-to-chat reminders", "engagement"),
    "cash_summary": ("Daily cash summary per staff", "payments"),
    "custom_themes": ("Custom themes (Plus & Premium add-on)", "premium"),
    "membership_tools": ("Plan change, transfer, extra days, admission fee & add-ons", "core"),
    "visit_plans": ("Visit-based plans (e.g. 20 visits in 60 days)", "core"),
    "dues_tracking": ("Part payments with due dates, overdue list & check-in dues rule", "payments"),
    "owner_insights": ("Today's to-do, drop-off alerts, money forecast & weekly report", "growth"),
    "member_engage": ("Member app: streaks, milestones, gym crowd level, nudges, today's workout & renew in app", "engagement"),
    "staff_permissions": ("Custom permissions for each staff member", "core"),
    "staff_scorecard": ("Staff scorecard", "growth"),
    "activity_log": ("Gym activity log (who did what)", "core"),
    "message_automation": ("Message automation: choose and reword automatic reminders, win-back messages", "engagement"),
    "bulk_messages": ("Bulk WhatsApp/SMS to member groups, with a message log", "engagement"),
    "coupons": ("Coupons and offers for memberships", "growth"),
    "referrals": ("Invite a friend: member referral links with free-day rewards", "growth"),
    "leads_pro": ("Leads board: follow-ups, contact history, website enquiry form & conversion by source", "growth"),
}

# Features that exist but are OFF in every plan by default; Manima enables them per gym
# (Admin → gym → Features), or adds them to a plan later.
OPT_IN = ["online_payments", "member_import", "upi_qr", "whatsapp_click_to_chat", "cash_summary", "expenses",
          "reports_advanced", "trainers", "classes", "workouts", "pos", "custom_themes",
          "membership_tools", "visit_plans", "dues_tracking", "owner_insights",
          "member_engage", "staff_permissions", "staff_scorecard", "activity_log", "leads_pro",
          "message_automation", "bulk_messages", "coupons", "referrals", "white_label"]

WHITE_LABEL_DESCRIPTION = (
    "Members and staff see the gym's own app, not Gym-OS: the gym's logo, colours, cover photo and welcome line on "
    "its own login pages (/g/GYMCODE for staff, /m/GYMCODE for members), rotating banners for offers and events, "
    "the gym's photos, opening hours, contact and WhatsApp buttons on the member home, an installable phone app "
    "with the gym's icon and name, and no Gym-OS or Manima branding on receipts, invoices, QR posters, emails and "
    "messages. Manima can also connect the gym's own web address (custom domain).")

FEATURE_DESCRIPTIONS: dict[str, str] = {
    "online_payments": "Members pay dues online through the gym's own Razorpay account (payment links, "
                       "auto-recorded with a receipt). The gym connects its keys in Settings → Integrations.",
    "member_import": "Bring existing members in from Excel or CSV, with their current membership and amount "
                     "paid. Shows a row-by-row check before importing.",
    "upi_qr": "The gym adds its UPI ID once; receipts and the desk show a scan-to-pay QR for the exact due "
              "amount. No gateway fees.",
    "whatsapp_click_to_chat": "Daily lists of members to remind (expiring, expired, dues, birthdays, inactive) "
                              "with one-tap WhatsApp links from the gym phone. No WhatsApp API needed.",
    "expenses": "Record rent, salaries, electricity and other spends per branch; monthly profit & loss "
                "against collections.",
    "reports_advanced": "Revenue by day/week/month and payment method, renewal rate, sales by plan, "
                        "attendance trends.",
    "trainers": "Sell personal-training packages (e.g. 12 sessions in 45 days) with a trainer; trainers mark "
                "sessions from their phone; per-trainer sessions and PT revenue.",
    "classes": "Schedule classes (one-off or weekly), members book from the app with a waitlist; desk marks "
               "attendance; cancelled classes message everyone booked.",
    "workouts": "Library of workout and Indian diet plans (starter set included); trainers assign and tweak "
                "a plan per member; weight/inches progress; members see it all in the app.",
    "pos": "Sell supplements, water, shakes and merchandise at the desk with a GST bill; stock per branch, "
           "low-stock alerts, margins; shop sales flow into the cash summary and P&L.",
    "data_export": "Download members and payments as Excel.",
    "custom_themes": "Paid add-on for Plus and Premium gyms: five premium themes with their own animations, or "
                     "three custom colors set by Manima. Applies to every staff screen and the member app.",
    "membership_tools": "Change a member's plan with what they already paid counted, transfer a membership to "
                        "someone else, add free days to one member or everyone (for example after a closure), a "
                        "one-time admission fee, and add-ons such as a locker or towel service.",
    "visit_plans": "Sell plans by number of visits (for example 20 visits in 60 days). Each QR check-in uses one "
                   "visit and members see how many are left.",
    "dues_tracking": "Take part payments with a due date for the balance, see an overdue list, send reminders "
                     "before and after the due date, and choose whether QR check-in warns or stops members "
                     "with overdue balances.",
    "owner_insights": "Home shows who to call today (renewals, win-backs, dues, members going quiet, enquiries, "
                      "birthdays) with a ready WhatsApp message; drop-off alerts; the money expected in the next "
                      "30 days; and a Monday report of last week sent to the owner.",
    "member_engage": "The member app shows a weekly workout streak with a goal the member picks, milestone "
                     "badges, how busy the gym is right now and the quietest time later today, reminders "
                     "that matter to them, today's workout from their plan, and a Renew button (pays online "
                     "when Razorpay is connected, otherwise asks the desk).",
    "staff_permissions": "The owner can switch individual permissions on or off for each staff member, on top of "
                         "their role (for example, let one front-desk person cancel payments).",
    "staff_scorecard": "What each staff member did over a period: payments taken and amount, members added, "
                       "memberships sold and renewed, desk check-ins, enquiries converted, cancellations, to-dos done.",
    "activity_log": "A searchable log of who did what in the gym (members, payments, plans, staff, settings), "
                    "visible to the owner.",
    "message_automation": "The owner picks which automatic messages go out (renewal, membership ended, balance, "
                          "birthday, we miss you, win back with an optional coupon, welcome), on which days, and "
                          "in their own words. Uses the gym's WhatsApp/SMS reminder channel and message credits.",
    "bulk_messages": "Send one WhatsApp/SMS to a group (live, ending soon, ended, not visiting, balance due, "
                     "birthdays) after seeing who is in it, or get WhatsApp links to send free from the desk phone. "
                     "Includes a message log with delivery status.",
    "coupons": "Discount codes (percent or rupees, dates, use limits, plans) applied when selling a membership, "
               "and shown as offers in the member app.",
    "referrals": "Each member gets an invite link. When a friend enquires through it and joins, the member gets free "
                 "days on their membership. Needs the leads (CRM) feature.",
    "leads_pro": "Enquiries become a sales board: who to follow up today, a contact history for each enquiry, "
                 "an owner per enquiry, lost reasons, conversion by source, a website enquiry form at /e/GYMCODE, "
                 "and Excel import and export of enquiries. Needs the leads (CRM) feature.",
    "white_label": WHITE_LABEL_DESCRIPTION,
    "cash_summary": "End-of-day collection per staff member and payment method, after voids and refunds, "
                    "for cash hand-over.",
}

_BASIC = ["members", "memberships", "attendance_qr", "payments", "invoices", "reminders_email", "member_app"]
_PLUS = _BASIC + [
    "reminders_sms", "membership_freeze", "crm",
    "staff_attendance", "multi_branch_dashboard", "data_export",
]
_PREMIUM = _PLUS + ["reminders_whatsapp", "qr_rotating", "geofence"]

DEFAULT_PLANS = [
    {
        "code": "basic", "name": "Basic", "price_monthly": 999, "price_yearly": 9990, "sort_order": 1,
        "limits": {"max_branches": 1, "max_members": 300, "max_staff": 3, "monthly_message_credits": 0},
        "features": _BASIC,
    },
    {
        "code": "plus", "name": "Plus", "price_monthly": 2499, "price_yearly": 24990, "sort_order": 2,
        "limits": {"max_branches": 3, "max_members": 1500, "max_staff": 15, "monthly_message_credits": 300},
        "features": _PLUS,
    },
    {
        "code": "premium", "name": "Premium", "price_monthly": 4999, "price_yearly": 49990, "sort_order": 3,
        "limits": {"max_branches": -1, "max_members": -1, "max_staff": -1, "monthly_message_credits": 1000},
        "features": _PREMIUM,
    },
]

# Message credit cost per channel (Manima resells credits => recurring income)
CHANNEL_CREDIT_COST = {"email": 0, "in_app": 0, "sms": 1, "whatsapp": 1}
CREDIT_PACKS = {"500": 299, "2000": 999, "5000": 2199}  # credits: price INR
