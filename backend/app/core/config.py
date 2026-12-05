from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Gymozo"
    environment: str = "dev"  # dev | test | prod
    database_url: str = "postgresql+psycopg://gymos:gymos@localhost:5432/gymos"

    jwt_secret: str = "dev-only-insecure-secret-change-me-0000"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60
    refresh_token_days: int = 30

    # Business timezone: DB session + server TZ. Day boundaries, peak hours, reports use this.
    timezone: str = "Asia/Kolkata"

    public_base_url: str = "https://gymos.manima.co.in"
    cors_origins: str = "http://localhost:3000"

    # SaaS billing
    trial_days: int = 14
    grace_days: int = 5

    # OTP
    otp_ttl_minutes: int = 5
    otp_dev_echo: bool = True  # return OTP in API response (dev only)

    # Notification providers: "log" (no-op, prints) or real provider names
    email_provider: str = "log"
    sms_provider: str = "log"
    whatsapp_provider: str = "log"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "Gymozo <no-reply@manima.co.in>"

    # SMS via MSG91 (SMS_PROVIDER=msg91). India needs DLT-approved templates: map each Gymozo template
    # name to its MSG91 Flow template id, e.g. MSG91_TEMPLATES={"otp":"64f0...","renewal_due":"64f1..."}
    msg91_auth_key: str = ""
    msg91_templates: dict[str, str] = {}
    msg91_base_url: str = "https://control.msg91.com/api/v5"

    # WhatsApp Cloud API (WHATSAPP_PROVIDER=meta). Map Gymozo template names to approved WhatsApp template
    # names, e.g. WHATSAPP_TEMPLATES={"renewal_due":"gym_renewal_due"}. Parameters are sent in the order
    # the placeholders appear in the Gymozo template text.
    whatsapp_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_api_version: str = "v24.0"  # v21.0 stops working on 21 Jan 2027
    whatsapp_language: str = "en"
    whatsapp_templates: dict[str, str] = {}
    whatsapp_otp_copy_button: bool = True  # OTP/reset templates are "authentication" templates with a copy-code button

    # Razorpay for Manima's own SaaS billing (gyms paying their Gymozo subscription online).
    # Gyms' member payments use each gym's own Razorpay keys, stored encrypted with SECRETS_KEY.
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""
    razorpay_base_url: str = "https://api.razorpay.com/v1"

    # Encrypts per-gym secrets at rest. Any long random string; don't change it once gyms have saved keys.
    secrets_key: str = ""

    # Base URL of this API, used for webhook URLs shown to gyms (e.g. https://api.gymos.manima.co.in)
    public_api_url: str = "http://localhost:8000"

    rotating_qr_window_seconds: int = 30

    # Password reset codes
    password_reset_ttl_minutes: int = 15

    # Rate limiting (auth, OTP, public forms). TRUST_PROXY=true when behind Nginx/Caddy so the
    # client IP is read from X-Forwarded-For.
    rate_limit_enabled: bool = True
    trust_proxy: bool = False
    trusted_proxy_hops: int = 1  # proxies in front of the API that append to X-Forwarded-For (Caddy/Nginx = 1)

    # Manima admin accounts must use two-step login (authenticator app). Always on in production.
    require_admin_2fa: bool = False

    # Error tracking (optional): Sentry DSN. No personal data is sent.
    sentry_dsn: str = ""

    # Largest request body accepted (bytes). Member import uploads get their own 6 MB allowance.
    max_body_bytes: int = 1_000_000

    @property
    def is_prod(self) -> bool:
        return self.environment == "prod"


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if s.is_prod:
        if s.jwt_secret.startswith("dev-only") or len(s.jwt_secret) < 32:
            raise RuntimeError("Set a strong JWT_SECRET (32+ chars) in production")
        if ":gymos@" in s.database_url:
            raise RuntimeError("Set a strong database password (DB_PASSWORD) in production, not the default")
        s.otp_dev_echo = False
        s.require_admin_2fa = True
        if "*" in s.cors_origins:
            raise RuntimeError("CORS_ORIGINS must list your web app's exact address in production, not *")
    return s
