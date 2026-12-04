"""owner insights: today's to-do (done marks) and the owner_insights feature

Revision ID: h5i6ins12
Revises: g3h4bill11
Create Date: 2026-12-04 15:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "h5i6ins12"
down_revision: Union[str, Sequence[str], None] = "g3h4bill11"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DESC = ("Home shows who to call today (renewals, win-backs, dues, members going quiet, enquiries, birthdays) with "
        "a ready WhatsApp message; drop-off alerts; the money expected in the next 30 days; and a Monday report "
        "of last week sent to the owner.")


def upgrade() -> None:
    op.create_table(
        "todo_done",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("org_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("ref_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("org_id", "day", "kind", "ref_id", name="uq_todo_done"),
    )
    op.create_index("ix_todo_done_org_id", "todo_done", ["org_id"])
    conn = op.get_bind()
    if not conn.execute(sa.text("SELECT 1 FROM features WHERE key = 'owner_insights'")).first():
        conn.execute(sa.text("INSERT INTO features (key, name, category, description, is_globally_enabled) VALUES "
                             "('owner_insights', :n, 'growth', :d, true)"),
                     {"n": "Today's to-do, drop-off alerts, money forecast & weekly report", "d": DESC})
    from app.core import rls
    conn.exec_driver_sql("SAVEPOINT rls_setup")
    try:
        rls.install(conn)
        conn.exec_driver_sql("RELEASE SAVEPOINT rls_setup")
    except Exception as e:  # noqa: BLE001
        conn.exec_driver_sql("ROLLBACK TO SAVEPOINT rls_setup")
        print(f"WARNING: row-level security not installed for todo_done ({e.__class__.__name__}: {e}). "
              "Run: python -m app.core.rls_install")


def downgrade() -> None:
    op.execute("DELETE FROM org_feature_overrides WHERE feature_key = 'owner_insights'")
    op.execute("DELETE FROM plan_features WHERE feature_key = 'owner_insights'")
    op.execute("DELETE FROM features WHERE key = 'owner_insights'")
    op.drop_table("todo_done")
