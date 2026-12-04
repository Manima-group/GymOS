"""billing basics: part payments with due dates, GST split, plan change/transfer/extra days, admission fee,
add-ons, visit-based plans, check-in dues rule

- membership_plans: admission_fee, visit_limit, tax_inclusive.
- plan_addons: a gym's add-ons catalogue (locker, towel...). Row-level security like every org_id table.
- member_subscriptions: balance_due_on, visits_allowed/visits_used, admission_fee, addons, credit,
  changed_from_id/change_kind, notes.
- payments.igst (place of supply), members.gstin/state_code, organizations.billing_settings.
- Three opt-in features (membership_tools, visit_plans, dues_tracking), in no plan by default.

Revision ID: g3h4bill11
Revises: f2a3chk10
Create Date: 2026-12-04 12:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "g3h4bill11"
down_revision: Union[str, Sequence[str], None] = "f2a3chk10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FEATURES = [
    ("membership_tools", "Plan change, transfer, extra days, admission fee & add-ons", "core",
     "Change a member's plan with what they already paid counted, transfer a membership to someone else, add "
     "free days to one member or everyone (for example after a closure), a one-time admission fee, and add-ons "
     "such as a locker or towel service."),
    ("visit_plans", "Visit-based plans (e.g. 20 visits in 60 days)", "core",
     "Sell plans by number of visits (for example 20 visits in 60 days). Each QR check-in uses one visit and "
     "members see how many are left."),
    ("dues_tracking", "Part payments with due dates, overdue list & check-in dues rule", "payments",
     "Take part payments with a due date for the balance, see an overdue list, send reminders before and after "
     "the due date, and choose whether QR check-in warns or stops members with overdue balances."),
]


def upgrade() -> None:
    op.add_column("membership_plans", sa.Column("admission_fee", sa.Numeric(10, 2), server_default="0", nullable=False))
    op.add_column("membership_plans", sa.Column("visit_limit", sa.Integer()))
    op.add_column("membership_plans", sa.Column("tax_inclusive", sa.Boolean(), server_default="true", nullable=False))

    op.create_table(
        "plan_addons",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("org_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("price", sa.Numeric(10, 2), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_plan_addons_org_id", "plan_addons", ["org_id"])

    sub = "member_subscriptions"
    op.add_column(sub, sa.Column("balance_due_on", sa.Date()))
    op.add_column(sub, sa.Column("visits_allowed", sa.Integer()))
    op.add_column(sub, sa.Column("visits_used", sa.Integer(), server_default="0", nullable=False))
    op.add_column(sub, sa.Column("admission_fee", sa.Numeric(10, 2), server_default="0", nullable=False))
    op.add_column(sub, sa.Column("addons", sa.JSON(), server_default="[]", nullable=False))
    op.add_column(sub, sa.Column("credit", sa.Numeric(10, 2), server_default="0", nullable=False))
    op.add_column(sub, sa.Column("changed_from_id", sa.Integer(),
                                 sa.ForeignKey("member_subscriptions.id", ondelete="SET NULL")))
    op.add_column(sub, sa.Column("change_kind", sa.String(20)))
    op.add_column(sub, sa.Column("notes", sa.Text(), server_default="", nullable=False))

    op.add_column("payments", sa.Column("igst", sa.Boolean(), server_default="false", nullable=False))
    op.add_column("members", sa.Column("gstin", sa.String(15)))
    op.add_column("members", sa.Column("state_code", sa.String(2)))
    op.add_column("organizations", sa.Column("billing_settings", sa.JSON(), server_default="{}", nullable=False))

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
        print(f"WARNING: row-level security not installed for plan_addons ({e.__class__.__name__}: {e}). "
              "Run: python -m app.core.rls_install")


def downgrade() -> None:
    for key, *_ in FEATURES:
        op.execute(f"DELETE FROM org_feature_overrides WHERE feature_key = '{key}'")
        op.execute(f"DELETE FROM plan_features WHERE feature_key = '{key}'")
        op.execute(f"DELETE FROM features WHERE key = '{key}'")
    op.drop_column("organizations", "billing_settings")
    op.drop_column("members", "state_code")
    op.drop_column("members", "gstin")
    op.drop_column("payments", "igst")
    for c in ("notes", "change_kind", "changed_from_id", "credit", "addons", "admission_fee", "visits_used",
              "visits_allowed", "balance_due_on"):
        op.drop_column("member_subscriptions", c)
    op.drop_table("plan_addons")
    for c in ("tax_inclusive", "visit_limit", "admission_fee"):
        op.drop_column("membership_plans", c)
