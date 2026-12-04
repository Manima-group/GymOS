"""leads board: lead owner, lost reason, contact history (lead_notes), leads_pro feature

Revision ID: k1l2lead15
Revises: j9k0stf14
Create Date: 2026-12-05 12:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "k1l2lead15"
down_revision: Union[str, Sequence[str], None] = "j9k0stf14"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NAME = "Leads board: follow-ups, contact history, website enquiry form & conversion by source"
DESC = ("Enquiries become a sales board: who to follow up today, a contact history for each enquiry, an owner per "
        "enquiry, lost reasons, conversion by source, a website enquiry form at /e/GYMCODE, and Excel import and "
        "export of enquiries. Needs the leads (CRM) feature.")


def upgrade() -> None:
    op.add_column("leads", sa.Column("assigned_to", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"),
                                     nullable=True))
    op.add_column("leads", sa.Column("lost_reason", sa.String(120), nullable=True))
    op.add_column("leads", sa.Column("last_contacted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("leads", sa.Column("contact_count", sa.Integer(), nullable=False, server_default="0"))
    op.create_table(
        "lead_notes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("org_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("lead_id", sa.Integer(), sa.ForeignKey("leads.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("kind", sa.String(12), nullable=False, server_default="note"),
        sa.Column("text", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_lead_notes_org_id", "lead_notes", ["org_id"])
    op.create_index("ix_lead_notes_lead_id", "lead_notes", ["lead_id"])
    conn = op.get_bind()
    if not conn.execute(sa.text("SELECT 1 FROM features WHERE key = 'leads_pro'")).first():
        conn.execute(sa.text("INSERT INTO features (key, name, category, description, is_globally_enabled) VALUES "
                             "('leads_pro', :n, 'growth', :d, true)"), {"n": NAME, "d": DESC})
    from app.core import rls
    conn.exec_driver_sql("SAVEPOINT rls_setup")
    try:
        rls.install(conn)
        conn.exec_driver_sql("RELEASE SAVEPOINT rls_setup")
    except Exception as e:  # noqa: BLE001
        conn.exec_driver_sql("ROLLBACK TO SAVEPOINT rls_setup")
        print(f"WARNING: row-level security not installed for lead_notes ({e.__class__.__name__}: {e}). "
              "Run: python -m app.core.rls_install")


def downgrade() -> None:
    op.execute("DELETE FROM org_feature_overrides WHERE feature_key = 'leads_pro'")
    op.execute("DELETE FROM plan_features WHERE feature_key = 'leads_pro'")
    op.execute("DELETE FROM features WHERE key = 'leads_pro'")
    op.drop_table("lead_notes")
    op.drop_column("leads", "contact_count")
    op.drop_column("leads", "last_contacted_at")
    op.drop_column("leads", "lost_reason")
    op.drop_column("leads", "assigned_to")
