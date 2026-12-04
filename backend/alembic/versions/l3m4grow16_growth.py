"""growth: message automation settings, bulk message campaigns, coupons, invite-a-friend rewards

Revision ID: l3m4grow16
Revises: k1l2lead15
Create Date: 2026-12-05 16:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "l3m4grow16"
down_revision: Union[str, Sequence[str], None] = "k1l2lead15"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FEATURES = [
    ("message_automation", "Message automation: choose and reword automatic reminders, win-back messages", "engagement",
     "The owner picks which automatic messages go out (renewal, membership ended, balance, birthday, we miss you, "
     "win back with an optional coupon, welcome), on which days, and in their own words. Uses the gym's "
     "WhatsApp/SMS reminder channel and message credits."),
    ("bulk_messages", "Bulk WhatsApp/SMS to member groups, with a message log", "engagement",
     "Send one WhatsApp/SMS to a group (live, ending soon, ended, not visiting, balance due, birthdays) after seeing "
     "who is in it, or get WhatsApp links to send free from the desk phone. Includes a message log with delivery "
     "status."),
    ("coupons", "Coupons and offers for memberships", "growth",
     "Discount codes (percent or rupees, dates, use limits, plans) applied when selling a membership, and shown as "
     "offers in the member app."),
    ("referrals", "Invite a friend: member referral links with free-day rewards", "growth",
     "Each member gets an invite link. When a friend enquires through it and joins, the member gets free days on "
     "their membership. Needs the leads (CRM) feature."),
]


def _ts():
    return [sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())]


def upgrade() -> None:
    op.add_column("organizations", sa.Column("growth_settings", sa.JSON(), nullable=False, server_default="{}"))
    op.create_table(
        "coupons",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("org_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("description", sa.String(200), nullable=False, server_default=""),
        sa.Column("kind", sa.String(10), nullable=False, server_default="percent"),
        sa.Column("value", sa.Numeric(10, 2), nullable=False),
        sa.Column("valid_from", sa.Date()), sa.Column("valid_to", sa.Date()),
        sa.Column("max_uses", sa.Integer()),
        sa.Column("once_per_member", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("plan_ids", sa.JSON()),
        sa.Column("show_in_app", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("used_count", sa.Integer(), nullable=False, server_default="0"),
        *_ts(),
        sa.UniqueConstraint("org_id", "code", name="uq_coupon_org_code"),
        sa.CheckConstraint("value > 0", name="ck_coupon_value"),
    )
    op.create_index("ix_coupons_org_id", "coupons", ["org_id"])
    op.create_table(
        "coupon_redemptions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("org_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("coupon_id", sa.Integer(), sa.ForeignKey("coupons.id", ondelete="CASCADE"), nullable=False),
        sa.Column("member_id", sa.Integer(), sa.ForeignKey("members.id", ondelete="CASCADE"), nullable=False),
        sa.Column("subscription_id", sa.Integer(), sa.ForeignKey("member_subscriptions.id", ondelete="SET NULL")),
        sa.Column("amount", sa.Numeric(10, 2), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_coupon_redemptions_org_id", "coupon_redemptions", ["org_id"])
    op.create_index("ix_coupon_redemptions_coupon_id", "coupon_redemptions", ["coupon_id"])
    op.create_table(
        "message_campaigns",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("org_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("audience", sa.String(30), nullable=False),
        sa.Column("filters", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("recipients", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("coupon_id", sa.Integer(), sa.ForeignKey("coupons.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_message_campaigns_org_id", "message_campaigns", ["org_id"])
    op.add_column("notifications", sa.Column("campaign_id", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_notifications_campaign_id", "notifications", "message_campaigns", ["campaign_id"], ["id"],
                          ondelete="SET NULL")
    op.create_index("ix_notifications_campaign_id", "notifications", ["campaign_id"])
    op.add_column("leads", sa.Column("referred_by_member_id", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_leads_referred_by_member_id", "leads", "members", ["referred_by_member_id"], ["id"],
                          ondelete="SET NULL")
    op.create_table(
        "referral_rewards",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("org_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("referrer_member_id", sa.Integer(), sa.ForeignKey("members.id", ondelete="CASCADE"), nullable=False),
        sa.Column("lead_id", sa.Integer(), sa.ForeignKey("leads.id", ondelete="SET NULL")),
        sa.Column("new_member_id", sa.Integer(), sa.ForeignKey("members.id", ondelete="SET NULL")),
        sa.Column("reward_days", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("subscription_id", sa.Integer(), sa.ForeignKey("member_subscriptions.id", ondelete="SET NULL")),
        sa.Column("status", sa.String(12), nullable=False, server_default="given"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("lead_id", name="uq_referral_reward_lead"),
    )
    op.create_index("ix_referral_rewards_org_id", "referral_rewards", ["org_id"])
    op.create_index("ix_referral_rewards_referrer_member_id", "referral_rewards", ["referrer_member_id"])
    conn = op.get_bind()
    for key, name, cat, desc in FEATURES:
        if not conn.execute(sa.text("SELECT 1 FROM features WHERE key = :k"), {"k": key}).first():
            conn.execute(sa.text("INSERT INTO features (key, name, category, description, is_globally_enabled) "
                                 "VALUES (:k, :n, :c, :d, true)"), {"k": key, "n": name, "c": cat, "d": desc})
    from app.core import rls
    conn.exec_driver_sql("SAVEPOINT rls_setup")
    try:
        rls.install(conn)
        conn.exec_driver_sql("RELEASE SAVEPOINT rls_setup")
    except Exception as e:  # noqa: BLE001
        conn.exec_driver_sql("ROLLBACK TO SAVEPOINT rls_setup")
        print(f"WARNING: row-level security not installed for the growth tables ({e.__class__.__name__}: {e}). "
              "Run: python -m app.core.rls_install")


def downgrade() -> None:
    for key, *_ in FEATURES:
        op.execute(f"DELETE FROM org_feature_overrides WHERE feature_key = '{key}'")
        op.execute(f"DELETE FROM plan_features WHERE feature_key = '{key}'")
        op.execute(f"DELETE FROM features WHERE key = '{key}'")
    op.drop_table("referral_rewards")
    op.drop_constraint("fk_leads_referred_by_member_id", "leads", type_="foreignkey")
    op.drop_column("leads", "referred_by_member_id")
    op.drop_index("ix_notifications_campaign_id", "notifications")
    op.drop_constraint("fk_notifications_campaign_id", "notifications", type_="foreignkey")
    op.drop_column("notifications", "campaign_id")
    op.drop_table("message_campaigns")
    op.drop_table("coupon_redemptions")
    op.drop_table("coupons")
    op.drop_column("organizations", "growth_settings")
