import enum
from datetime import datetime

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, Enum, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, TimestampMixin


class StaffRole(str, enum.Enum):
    owner = "owner"
    manager = "manager"
    front_desk = "front_desk"
    trainer = "trainer"
    accountant = "accountant"


class User(Base, TimestampMixin):
    """Any human who logs in: Manima admin, gym staff, or gym member."""
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(160), unique=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(20), unique=True, index=True)
    password_hash: Mapped[str | None] = mapped_column(String(200))
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # tokens issued before this moment are rejected (password change/reset logs out other devices)
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # bumped by "sign out all devices": every token carrying an older number stops working
    token_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # two-step login (authenticator app). Secrets encrypted; backup codes hashed, each usable once.
    totp_secret_enc: Mapped[str | None] = mapped_column(String(300))
    totp_pending_enc: Mapped[str | None] = mapped_column(String(300))
    totp_enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    totp_last_step: Mapped[int | None] = mapped_column(BigInteger)
    backup_codes: Mapped[list | None] = mapped_column(JSON)

    @property
    def two_factor_enabled(self) -> bool:
        return bool(self.totp_secret_enc and self.totp_enabled_at)

    org_roles: Mapped[list["OrgUser"]] = relationship(back_populates="user", lazy="selectin")


class OrgUser(Base, TimestampMixin):
    """Staff membership of a user in an organization. branch_id NULL = all branches."""
    __tablename__ = "org_users"
    __table_args__ = (UniqueConstraint("org_id", "user_id", name="uq_org_user"),
                      UniqueConstraint("org_id", "staff_code", name="uq_org_user_staff_code"))
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id", ondelete="SET NULL"))
    role: Mapped[StaffRole] = mapped_column(Enum(StaffRole, name="staff_role"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    staff_code: Mapped[str | None] = mapped_column(String(12))  # S0001, shown as POWERFIT-S0001 on the staff card
    perm_grants: Mapped[list | None] = mapped_column(JSON)  # extra permissions for this person (staff_permissions)
    perm_revokes: Mapped[list | None] = mapped_column(JSON)  # role permissions taken away from this person

    user: Mapped[User] = relationship(back_populates="org_roles", lazy="joined")


class OtpCode(Base, TimestampMixin):
    __tablename__ = "otp_codes"
    id: Mapped[int] = mapped_column(primary_key=True)
    phone: Mapped[str] = mapped_column(String(20), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    used: Mapped[bool] = mapped_column(Boolean, default=False)


class PasswordReset(Base, TimestampMixin):
    """One-time code for 'forgot password'. Sent by email (or SMS when the user has no email)."""
    __tablename__ = "password_resets"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    used: Mapped[bool] = mapped_column(Boolean, default=False)


class RateLimitHit(Base):
    """Fixed-window counters shared by all API workers (Postgres upsert, no Redis needed)."""
    __tablename__ = "rate_limit_hits"
    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0)
