"""Tenant-owned gym models. Every table carries org_id; branch-level tables also carry branch_id."""
import enum
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON, Boolean, CheckConstraint, Date, DateTime, Enum, ForeignKey, Index, Integer, LargeBinary, Numeric, String, Text,
    UniqueConstraint, case,
)
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, TimestampMixin, utcnow


class Branch(Base, TimestampMixin):
    __tablename__ = "branches"
    __table_args__ = (
        CheckConstraint("checkin_radius_m BETWEEN 50 AND 1000", name="ck_branch_checkin_radius"),
        CheckConstraint("checkin_min_gap_hours BETWEEN 1 AND 24", name="ck_branch_checkin_gap"),
        CheckConstraint("latitude IS NULL OR latitude BETWEEN -90 AND 90", name="ck_branch_lat"),
        CheckConstraint("longitude IS NULL OR longitude BETWEEN -180 AND 180", name="ck_branch_lng"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    area: Mapped[str] = mapped_column(String(120))  # area tag shown on QR, e.g. "Kukatpally"
    code: Mapped[str] = mapped_column(String(16), unique=True, index=True)  # public QR code
    address: Mapped[str] = mapped_column(Text, default="")
    phone: Mapped[str | None] = mapped_column(String(20))
    latitude: Mapped[float | None] = mapped_column()
    longitude: Mapped[float | None] = mapped_column()
    # Check-in rules (see app/core/checkin.py). No coordinates = location check off for this branch.
    checkin_radius_m: Mapped[int] = mapped_column(Integer, default=150, server_default="150")
    checkin_min_gap_hours: Mapped[int] = mapped_column(Integer, default=4, server_default="4")
    checkin_location_required: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    # {"slots": [["05:00", "11:00"], ["16:00", "22:00"]], "closed_days": [6]} (0 = Monday). NULL = not set.
    opening_hours: Mapped[dict | None] = mapped_column(JSON)
    qr_secret: Mapped[str] = mapped_column(String(64))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class MemberStatus(str, enum.Enum):
    active = "active"
    inactive = "inactive"
    lead = "lead"


class Member(Base, TimestampMixin):
    __tablename__ = "members"
    __table_args__ = (
        UniqueConstraint("org_id", "phone", name="uq_member_org_phone"),
        UniqueConstraint("org_id", "member_code", name="uq_member_org_code"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    home_branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    member_code: Mapped[str] = mapped_column(String(20))
    full_name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(20))
    email: Mapped[str | None] = mapped_column(String(160))
    gender: Mapped[str | None] = mapped_column(String(10))
    dob: Mapped[date | None] = mapped_column(Date)
    joined_on: Mapped[date] = mapped_column(Date, default=date.today)
    emergency_contact: Mapped[str | None] = mapped_column(String(120))
    notes: Mapped[str] = mapped_column(Text, default="")
    # GST: a business member's GSTIN and state (2-digit GST state code). Another state = IGST on invoices.
    gstin: Mapped[str | None] = mapped_column(String(15))
    state_code: Mapped[str | None] = mapped_column(String(2))
    all_branch_access: Mapped[bool] = mapped_column(Boolean, default=False)
    weekly_goal: Mapped[int] = mapped_column(Integer, default=3, server_default="3")  # member app streak goal
    status: Mapped[MemberStatus] = mapped_column(Enum(MemberStatus, name="member_status"), default=MemberStatus.active)


class MembershipPlan(Base, TimestampMixin):
    """A gym's own plan sold to members (e.g. 'Quarterly - ₹4,500')."""
    __tablename__ = "membership_plans"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    duration_days: Mapped[int] = mapped_column(Integer)
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    all_branch_access: Mapped[bool] = mapped_column(Boolean, default=False)
    max_freeze_days: Mapped[int] = mapped_column(Integer, default=0)
    description: Mapped[str] = mapped_column(Text, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # One-time fee on a member's first membership (feature membership_tools).
    admission_fee: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=0, server_default="0")
    # Visit-based plan: number of check-ins allowed within duration_days (feature visit_plans). NULL = unlimited.
    visit_limit: Mapped[int | None] = mapped_column(Integer)
    # True: price already includes GST. False: GST is added on top when the plan is sold.
    tax_inclusive: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")


class PlanAddon(Base, TimestampMixin):
    """Extra sold with a membership, e.g. locker, towel service, steam room (feature membership_tools)."""
    __tablename__ = "plan_addons"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class SubscriptionStatus(str, enum.Enum):
    active = "active"
    frozen = "frozen"
    expired = "expired"
    cancelled = "cancelled"


class MemberSubscription(Base, TimestampMixin):
    __tablename__ = "member_subscriptions"
    __table_args__ = (Index("ix_sub_org_end", "org_id", "end_date"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id", ondelete="CASCADE"), index=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("membership_plans.id"))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    discount: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=0)
    amount_paid: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=0)
    status: Mapped[SubscriptionStatus] = mapped_column(
        Enum(SubscriptionStatus, name="subscription_status"), default=SubscriptionStatus.active
    )
    frozen_from: Mapped[date | None] = mapped_column(Date)
    freeze_days_used: Mapped[int] = mapped_column(Integer, default=0)
    # Part payments: when the remaining balance must be paid (feature dues_tracking). NULL = start date.
    balance_due_on: Mapped[date | None] = mapped_column(Date)
    # Visit-based plans: copied from the plan when sold; each accepted check-in uses one.
    visits_allowed: Mapped[int | None] = mapped_column(Integer)
    visits_used: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # What the price is made of (shown on receipts). price = plan + admission_fee + add-ons (+ GST if exclusive).
    admission_fee: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=0, server_default="0")
    addons: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")  # [{"id", "name", "price"}]
    # Plan change / transfer: money already paid on the old membership counts towards this one.
    credit: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=0, server_default="0")
    changed_from_id: Mapped[int | None] = mapped_column(ForeignKey("member_subscriptions.id", ondelete="SET NULL"))
    change_kind: Mapped[str | None] = mapped_column(String(20))  # change_plan | transfer
    notes: Mapped[str] = mapped_column(Text, default="", server_default="")

    plan: Mapped[MembershipPlan] = relationship(lazy="joined")

    @hybrid_property
    def amount_due(self) -> Decimal:
        return max(Decimal(0), self.price - self.discount - self.credit - self.amount_paid)

    @amount_due.expression
    def amount_due(cls):
        return cls.price - cls.discount - cls.credit - cls.amount_paid

    @property
    def visits_left(self) -> int | None:
        return None if self.visits_allowed is None else max(0, self.visits_allowed - self.visits_used)

    @property
    def due_date(self) -> date:
        return self.balance_due_on or self.start_date


class PaymentMethod(str, enum.Enum):
    cash = "cash"
    upi = "upi"
    card = "card"
    bank = "bank"
    online = "online"


class Payment(Base, TimestampMixin):
    """Member -> gym payment. Each payment gets an org-sequential invoice number."""
    __tablename__ = "payments"
    __table_args__ = (UniqueConstraint("org_id", "invoice_no", name="uq_payment_invoice"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id", ondelete="CASCADE"), index=True)
    subscription_id: Mapped[int | None] = mapped_column(ForeignKey("member_subscriptions.id", ondelete="SET NULL"))
    pt_subscription_id: Mapped[int | None] = mapped_column(ForeignKey("pt_subscriptions.id", ondelete="SET NULL"))
    invoice_no: Mapped[str] = mapped_column(String(30))
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))  # total collected, tax inclusive
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=0)
    # GST place of supply: False = CGST + SGST (same state), True = IGST (member in another state).
    igst: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    method: Mapped[PaymentMethod] = mapped_column(Enum(PaymentMethod, name="payment_method"))
    reference: Mapped[str | None] = mapped_column(String(120))
    notes: Mapped[str] = mapped_column(Text, default="")
    paid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    recorded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # paid | refunded (fully) | void (entered by mistake). Partial refunds keep "paid" with refunded_amount > 0.
    status: Mapped[str] = mapped_column(String(20), default="paid", server_default="paid", index=True)
    refunded_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=0, server_default="0")
    void_reason: Mapped[str] = mapped_column(Text, default="", server_default="")
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    voided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    @hybrid_property
    def net_amount(self) -> Decimal:
        """Money the gym actually kept: 0 for void, amount minus refunds otherwise. Use this for revenue."""
        if self.status == "void":
            return Decimal(0)
        return self.amount - (self.refunded_amount or Decimal(0))

    @net_amount.expression
    def net_amount(cls):
        return case((cls.status == "void", 0), else_=cls.amount - cls.refunded_amount)


class Attendance(Base):
    __tablename__ = "attendance"
    __table_args__ = (Index("ix_att_org_branch_time", "org_id", "branch_id", "check_in_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"))
    member_id: Mapped[int | None] = mapped_column(ForeignKey("members.id", ondelete="CASCADE"), index=True)
    staff_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    check_in_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    check_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # the check-in's source: qr_location (member phone, server-checked) | manual (desk) | qr | qr_rotating (older rows)
    method: Mapped[str] = mapped_column(String(20), default="qr")
    recorded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))  # desk staff
    flags: Mapped[list | None] = mapped_column(JSON)  # suspicious-but-allowed marks, e.g. ["near_edge"]


class CheckinAttempt(Base):
    """Every member check-in try, accepted or refused, for the owner's Check-in review.

    Privacy (DPDP): the phone's latitude/longitude are never stored, only the distance to the branch and the
    accuracy the phone reported."""
    __tablename__ = "checkin_attempts"
    __table_args__ = (Index("ix_checkin_attempt_org_time", "org_id", "created_at"),
                      Index("ix_checkin_attempt_member_time", "member_id", "created_at"))
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id", ondelete="CASCADE"), index=True)
    member_id: Mapped[int | None] = mapped_column(ForeignKey("members.id", ondelete="SET NULL"))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    attendance_id: Mapped[int | None] = mapped_column(ForeignKey("attendance.id", ondelete="SET NULL"))
    source: Mapped[str] = mapped_column(String(20), default="qr_location")  # qr_location | manual
    status: Mapped[str] = mapped_column(String(10))  # accepted | refused
    reason: Mapped[str | None] = mapped_column(String(30))  # refusal reason code, e.g. too_far
    distance_m: Mapped[int | None] = mapped_column(Integer)
    accuracy_m: Mapped[int | None] = mapped_column(Integer)
    flags: Mapped[list] = mapped_column(JSON, default=list)
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Lead(Base, TimestampMixin):
    __tablename__ = "leads"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"))
    full_name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(20))
    interest: Mapped[str] = mapped_column(String(200), default="")
    source: Mapped[str] = mapped_column(String(30), default="qr")  # qr | walk_in | referral | ads
    status: Mapped[str] = mapped_column(String(20), default="new")  # new | contacted | trial | converted | lost
    follow_up_on: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str] = mapped_column(Text, default="")
    # leads board (feature leads_pro)
    assigned_to: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    lost_reason: Mapped[str | None] = mapped_column(String(120))
    last_contacted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    contact_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # invite a friend (feature referrals): the member whose link this enquiry came from
    referred_by_member_id: Mapped[int | None] = mapped_column(ForeignKey("members.id", ondelete="SET NULL"))


class LeadNote(Base):
    """One touch with an enquiry: a call, WhatsApp, visit, trial or a plain note (feature leads_pro)."""
    __tablename__ = "lead_notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(12), default="note")  # note | call | whatsapp | visit | trial
    text: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Notification(Base, TimestampMixin):
    """Outbox for reminders. A worker sends 'queued' rows; dedupe_key prevents duplicate reminders."""
    __tablename__ = "notifications"
    __table_args__ = (UniqueConstraint("dedupe_key", name="uq_notification_dedupe"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int | None] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    member_id: Mapped[int | None] = mapped_column(ForeignKey("members.id", ondelete="CASCADE"))
    recipient: Mapped[str] = mapped_column(String(160))  # phone or email
    channel: Mapped[str] = mapped_column(String(20))  # email | sms | whatsapp | in_app
    template: Mapped[str] = mapped_column(String(60))
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)  # queued|sent|failed|skipped
    error: Mapped[str] = mapped_column(Text, default="")
    dedupe_key: Mapped[str | None] = mapped_column(String(160))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    campaign_id: Mapped[int | None] = mapped_column(ForeignKey("message_campaigns.id", ondelete="SET NULL"), index=True)


class MessageCampaign(Base):
    """One bulk message sent to a group of members (feature bulk_messages)."""
    __tablename__ = "message_campaigns"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    audience: Mapped[str] = mapped_column(String(30))
    filters: Mapped[dict] = mapped_column(JSON, default=dict)
    channel: Mapped[str] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(Text)
    recipients: Mapped[int] = mapped_column(Integer, default=0)
    coupon_id: Mapped[int | None] = mapped_column(ForeignKey("coupons.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class MessageBlock(Base):
    """A gym-written WhatsApp/SMS message the content filter refused (core/message_safety.py)."""
    __tablename__ = "message_blocks"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    channel: Mapped[str] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(30))  # campaign | automation:<rule>
    text: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class Coupon(Base, TimestampMixin):
    """A discount code for memberships (feature coupons)."""
    __tablename__ = "coupons"
    __table_args__ = (UniqueConstraint("org_id", "code", name="uq_coupon_org_code"),
                      CheckConstraint("value > 0", name="ck_coupon_value"))
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(20))
    description: Mapped[str] = mapped_column(String(200), default="")
    kind: Mapped[str] = mapped_column(String(10), default="percent")  # percent | flat
    value: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    valid_from: Mapped[date | None] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date)
    max_uses: Mapped[int | None] = mapped_column(Integer)
    once_per_member: Mapped[bool] = mapped_column(Boolean, default=True)
    plan_ids: Mapped[list | None] = mapped_column(JSON)  # None = every plan
    show_in_app: Mapped[bool] = mapped_column(Boolean, default=False)  # listed as an offer in the member app
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    used_count: Mapped[int] = mapped_column(Integer, default=0)


class CouponRedemption(Base):
    __tablename__ = "coupon_redemptions"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    coupon_id: Mapped[int] = mapped_column(ForeignKey("coupons.id", ondelete="CASCADE"), index=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id", ondelete="CASCADE"))
    subscription_id: Mapped[int | None] = mapped_column(ForeignKey("member_subscriptions.id", ondelete="SET NULL"))
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ReferralReward(Base):
    """A member's friend joined through their invite link; the member got free days (feature referrals)."""
    __tablename__ = "referral_rewards"
    __table_args__ = (UniqueConstraint("lead_id", name="uq_referral_reward_lead"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    referrer_member_id: Mapped[int] = mapped_column(ForeignKey("members.id", ondelete="CASCADE"), index=True)
    lead_id: Mapped[int | None] = mapped_column(ForeignKey("leads.id", ondelete="SET NULL"))
    new_member_id: Mapped[int | None] = mapped_column(ForeignKey("members.id", ondelete="SET NULL"))
    reward_days: Mapped[int] = mapped_column(Integer, default=0)
    subscription_id: Mapped[int | None] = mapped_column(ForeignKey("member_subscriptions.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(12), default="given")  # given | pending (no live membership yet)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class OnlinePaymentLink(Base, TimestampMixin):
    """A Razorpay payment link. purpose=member: a member paying the gym (gym's own Razorpay account).
    purpose=saas: a gym paying Manima for its Gymozo subscription (Manima's Razorpay account)."""
    __tablename__ = "online_payment_links"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = mapped_column(String(20), default="member")  # member | saas
    member_id: Mapped[int | None] = mapped_column(ForeignKey("members.id", ondelete="CASCADE"))
    subscription_id: Mapped[int | None] = mapped_column(ForeignKey("member_subscriptions.id", ondelete="SET NULL"))
    periods: Mapped[int] = mapped_column(Integer, default=1)  # saas: months/years being paid for
    plan_id: Mapped[int | None] = mapped_column(ForeignKey("membership_plans.id", ondelete="SET NULL"))  # renewal
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    provider: Mapped[str] = mapped_column(String(20), default="razorpay")
    provider_link_id: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    short_url: Mapped[str] = mapped_column(String(300), default="")
    status: Mapped[str] = mapped_column(String(20), default="created")  # created | paid | cancelled | expired
    provider_payment_id: Mapped[str | None] = mapped_column(String(60))
    payment_id: Mapped[int | None] = mapped_column(ForeignKey("payments.id", ondelete="SET NULL"))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RenewalRequest(Base, TimestampMixin):
    """A member asked in the app to renew (gym without online payments): the desk follows up."""
    __tablename__ = "renewal_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id", ondelete="CASCADE"), index=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("membership_plans.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(10), default="open")  # open | done | cancelled
    closed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Expense(Base, TimestampMixin):
    """Money the gym spent (rent, salaries, electricity...). Feeds the profit & loss report."""
    __tablename__ = "expenses"
    __table_args__ = (Index("ix_expense_org_day", "org_id", "spent_on"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    category: Mapped[str] = mapped_column(String(30))
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    spent_on: Mapped[date] = mapped_column(Date)
    method: Mapped[str] = mapped_column(String(20), default="cash")
    vendor: Mapped[str] = mapped_column(String(120), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    recorded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class TodoDone(Base):
    """An owner's 'Today' to-do item marked done (it disappears for the rest of the day)."""
    __tablename__ = "todo_done"
    __table_args__ = (UniqueConstraint("org_id", "day", "kind", "ref_id", name="uq_todo_done"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    day: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(20))  # renew | lapsed | dues | dropoff | lead | birthday
    ref_id: Mapped[int] = mapped_column(Integer)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class BrandAsset(Base):
    """An image the gym uploaded for its own app (feature white_label): logo, cover, photo, banner, app icon.
    Stored re-encoded (never the original file) so it can be served publicly and safely."""
    __tablename__ = "brand_assets"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(12))  # logo | cover | photo | banner | icon192 | icon512
    content_type: Mapped[str] = mapped_column(String(20))  # image/png | image/jpeg
    data: Mapped[bytes] = mapped_column(LargeBinary)
    sha: Mapped[str] = mapped_column(String(16))  # part of the public URL, so links change when the image does
    width: Mapped[int] = mapped_column(Integer, default=0)
    height: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class GymBanner(Base, TimestampMixin):
    """An offer, event or announcement that rotates at the top of the member home (feature white_label)."""
    __tablename__ = "gym_banners"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(14), default="offer")  # offer | event | announcement
    title: Mapped[str] = mapped_column(String(80))
    body: Mapped[str] = mapped_column(String(200), default="")
    asset_id: Mapped[int | None] = mapped_column(ForeignKey("brand_assets.id", ondelete="SET NULL"))
    link_url: Mapped[str] = mapped_column(String(300), default="")
    starts_on: Mapped[date | None] = mapped_column(Date)
    ends_on: Mapped[date | None] = mapped_column(Date)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
