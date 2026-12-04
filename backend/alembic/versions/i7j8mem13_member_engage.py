"""member app pack: weekly goal, renewal requests, renewal payment links, member_engage feature

Revision ID: i7j8mem13
Revises: h5i6ins12
Create Date: 2026-12-04 18:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "i7j8mem13"
down_revision: Union[str, Sequence[str], None] = "h5i6ins12"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DESC = ("The member app shows a weekly workout streak with a goal the member picks, milestone badges, how busy the "
        "gym is right now and the quietest time later today, reminders that matter to them, today's workout from "
        "their plan, and a Renew button (pays online when Razorpay is connected, otherwise asks the desk).")


def upgrade() -> None:
    op.add_column("members", sa.Column("weekly_goal", sa.Integer(), nullable=False, server_default="3"))
    op.add_column("online_payment_links", sa.Column("plan_id", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_online_payment_links_plan_id", "online_payment_links", "membership_plans",
                          ["plan_id"], ["id"], ondelete="SET NULL")
    op.create_table(
        "renewal_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("org_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("member_id", sa.Integer(), sa.ForeignKey("members.id", ondelete="CASCADE"), nullable=False),
        sa.Column("plan_id", sa.Integer(), sa.ForeignKey("membership_plans.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="open"),
        sa.Column("closed_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_renewal_requests_org_id", "renewal_requests", ["org_id"])
    op.create_index("ix_renewal_requests_member_id", "renewal_requests", ["member_id"])
    conn = op.get_bind()
    if not conn.execute(sa.text("SELECT 1 FROM features WHERE key = 'member_engage'")).first():
        conn.execute(sa.text("INSERT INTO features (key, name, category, description, is_globally_enabled) VALUES "
                             "('member_engage', :n, 'engagement', :d, true)"),
                     {"n": "Member app: streaks, milestones, gym crowd level, nudges, today's workout & renew in app",
                      "d": DESC})
    from app.core import rls
    conn.exec_driver_sql("SAVEPOINT rls_setup")
    try:
        rls.install(conn)
        conn.exec_driver_sql("RELEASE SAVEPOINT rls_setup")
    except Exception as e:  # noqa: BLE001
        conn.exec_driver_sql("ROLLBACK TO SAVEPOINT rls_setup")
        print(f"WARNING: row-level security not installed for renewal_requests ({e.__class__.__name__}: {e}). "
              "Run: python -m app.core.rls_install")


def downgrade() -> None:
    op.execute("DELETE FROM org_feature_overrides WHERE feature_key = 'member_engage'")
    op.execute("DELETE FROM plan_features WHERE feature_key = 'member_engage'")
    op.execute("DELETE FROM features WHERE key = 'member_engage'")
    op.drop_table("renewal_requests")
    op.drop_constraint("fk_online_payment_links_plan_id", "online_payment_links", type_="foreignkey")
    op.drop_column("online_payment_links", "plan_id")
    op.drop_column("members", "weekly_goal")
