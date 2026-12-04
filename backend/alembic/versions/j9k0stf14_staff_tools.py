"""staff tools: per-staff permissions, scorecard and activity log features

Revision ID: j9k0stf14
Revises: i7j8mem13
Create Date: 2026-12-05 10:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "j9k0stf14"
down_revision: Union[str, Sequence[str], None] = "i7j8mem13"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FEATURES = [
    ("staff_permissions", "Custom permissions for each staff member", "core",
     "The owner can switch individual permissions on or off for each staff member, on top of their role "
     "(for example, let one front-desk person cancel payments)."),
    ("staff_scorecard", "Staff scorecard", "growth",
     "What each staff member did over a period: payments taken and amount, members added, memberships sold and "
     "renewed, desk check-ins, enquiries converted, cancellations, to-dos done."),
    ("activity_log", "Gym activity log (who did what)", "core",
     "A searchable log of who did what in the gym (members, payments, plans, staff, settings), visible to the owner."),
]


def upgrade() -> None:
    op.add_column("org_users", sa.Column("perm_grants", sa.JSON(), nullable=True))
    op.add_column("org_users", sa.Column("perm_revokes", sa.JSON(), nullable=True))
    conn = op.get_bind()
    for key, name, cat, desc in FEATURES:
        if not conn.execute(sa.text("SELECT 1 FROM features WHERE key = :k"), {"k": key}).first():
            conn.execute(sa.text("INSERT INTO features (key, name, category, description, is_globally_enabled) "
                                 "VALUES (:k, :n, :c, :d, true)"), {"k": key, "n": name, "c": cat, "d": desc})


def downgrade() -> None:
    for key, *_ in FEATURES:
        op.execute(f"DELETE FROM org_feature_overrides WHERE feature_key = '{key}'")
        op.execute(f"DELETE FROM plan_features WHERE feature_key = '{key}'")
        op.execute(f"DELETE FROM features WHERE key = '{key}'")
    op.drop_column("org_users", "perm_revokes")
    op.drop_column("org_users", "perm_grants")
